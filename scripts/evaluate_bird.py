"""Run the three paired policies on frozen BIRD IDs. Gold is used only by the scorer."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import platform
import sqlite3
import time

from sql_assistant.benchmark import (
    MAX_ROWS, POLICIES, TIMEOUT, annotations, db_file, outer_ordered,
    reference_rows, score_result, sha256_file, summarize,
)

ROOT = Path(__file__).resolve().parents[1]


def write_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(obj, indent=2, allow_nan=False) + "\n")
    temp.replace(path)


def evaluate_row(item, record, db, model, trace_dir):
    from sql_assistant.service import compare_policies

    outputs = compare_policies(db, record["question"], record.get("evidence") or "", model)
    # Local traces are kept outside the publishable experiment report. They let a
    # reviewer audit a raw prediction without querying the model again.
    write_json(trace_dir / f"{item['question_id']}.json", {
        **item,
        "initial_sql": outputs["single"]["sql"],
        "initial_execution_ok": outputs["single"]["execution"]["ok"],
        "review_sql": outputs["always"]["sql"],
        "review_execution_ok": outputs["always"]["execution"]["ok"],
    })
    # The reference is deliberately accessed only after both model requests.
    gold_sql = record["SQL"]
    gold = reference_rows(db, gold_sql)
    ordered = outer_ordered(gold_sql)
    evaluations = {}
    by_candidate = {}
    for policy in POLICIES:
        output = outputs[policy]
        ok = output["execution"]["ok"]
        sql = output["sql"]
        if sql not in by_candidate:
            by_candidate[sql] = reference_rows(db, sql) if ok else ("service_error", None)
        candidate = by_candidate[sql]
        evaluations[policy] = {
            "execution_ok": ok,
            "outcome": score_result(gold, candidate, ordered),
            "calls": output["calls"],
            "prompt_tokens": output["prompt_tokens"],
            "completion_tokens": output["completion_tokens"],
            "changed": output["changed"],
        }
    return {
        **item, "model": outputs["single"]["model"], "difficulty": record["difficulty"],
        "ordered_reference": ordered, "policies": evaluations,
    }


def main():
    from sql_assistant.model import SQLModel

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--annotations", type=Path, required=True)
    parser.add_argument("--databases", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, default=ROOT / "experiments" / "manifest.json")
    parser.add_argument("--split", choices=("pilot", "final"), required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--trace-dir", type=Path, help="Local directory for candidate SQL audit files")
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--run-label", required=True, help="Identify weights, quantization and inference runtime")
    args = parser.parse_args()
    if args.workers < 1:
        parser.error("--workers must be positive")
    records = annotations(args.annotations)
    manifest = json.loads(args.manifest.read_text())
    sample = manifest[args.split]
    cases = {i["question_id"]: i for i in sample}
    paths = {i["db_id"]: db_file(args.databases, i["db_id"]) for i in sample}
    for db_id, db in paths.items():
        if sha256_file(db) != manifest["database_sha256"][db_id]:
            raise SystemExit(f"Database fingerprint differs for {db_id}.")
    for i in sample:
        if records[i["question_id"]]["db_id"] != i["db_id"]:
            raise SystemExit("Manifest annotation identity mismatch")
    modules = ("benchmark", "database", "model", "service")
    signature = {
        "manifest_sha256": sha256_file(args.manifest),
        "code_sha256": {m: sha256_file(ROOT / "sql_assistant" / f"{m}.py") for m in modules},
        "evaluator_sha256": sha256_file(Path(__file__)),
        "split": args.split, "run_label": args.run_label,
        "requested_model": os.environ.get("SQL_MODEL_NAME"),
        "python": platform.python_version(), "sqlite": sqlite3.sqlite_version,
        "offline_timeout_seconds": TIMEOUT, "offline_row_limit": MAX_ROWS,
    }
    previous = {}
    if args.output.exists():
        report = json.loads(args.output.read_text())
        if report["protocol"] != signature:
            raise SystemExit("Saved run has different input, code or model settings. Choose a new output.")
        previous = {r["question_id"]: r for r in report["items"]}
        if not previous.keys() <= cases.keys():
            raise SystemExit("Output contains unexpected question IDs.")
    pending = [i for i in sample if i["question_id"] not in previous]
    model = SQLModel()
    trace_dir = args.trace_dir or ROOT / ".runtime" / "traces" / args.output.stem

    def process(i):
        return evaluate_row(i, records[i["question_id"]], paths[i["db_id"]], model, trace_dir)

    start = time.monotonic()
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        for n, result in enumerate(pool.map(process, pending), 1):
            previous[result["question_id"]] = result
            rows = [previous[i["question_id"]] for i in sample if i["question_id"] in previous]
            write_json(args.output, {
                "protocol": signature, "planned": len(sample), "completed": len(rows),
                "summary": summarize(rows), "items": rows,
            })
            elapsed = time.monotonic() - start
            print(f"{args.split} {len(rows)}/{len(sample)}; {elapsed/n:.1f}s/item; "
                  f"ETA {(len(pending)-n)*elapsed/n/60:.1f} min", flush=True)


if __name__ == "__main__":
    main()
