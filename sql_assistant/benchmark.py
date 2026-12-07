"""Frozen BIRD sampling and reference-based offline scoring for the course study."""
from __future__ import annotations

from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import time

ANNOTATION_URL = (
    "https://huggingface.co/datasets/birdsql/bird_sql_dev_20251106/resolve/"
    "3c11fb193e5439b338e23677fa0aae11e8b85db9/data/dev_20251106-00000-of-00001.json"
)
ANNOTATION_SHA = "ffd8018378ddb1a8794753e0a31cfc81862ff7318a5184c22f3dc4ce03a03feb"
SEED = "budgeted-review-course-v1"
PILOT_DATABASES = {"california_schools", "formula_1"}
POLICIES = ("single", "on_error", "always")
MAX_ROWS = 10_000
TIMEOUT = 10.0


def sha256_file(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def annotations(path):
    if sha256_file(path) != ANNOTATION_SHA:
        raise ValueError("Annotation checksum differs from the pinned BIRD release.")
    rows = json.loads(Path(path).read_text())
    return {row["question_id"]: row for row in rows}


def db_file(root, name):
    for candidate in (root / name / (name + ".sqlite"), root / (name + ".sqlite")):
        if candidate.is_file():
            return candidate
    raise FileNotFoundError(f"Missing {name}.sqlite under {root}")


def rank(value):
    return hashlib.sha256(f"{SEED}|{value}".encode()).hexdigest()


def manifest_for(records, db_root):
    groups = defaultdict(list)
    for row in records.values():
        groups[row["db_id"]].append(row["question_id"])
    if len(groups) != 11 or len(records) != 1534:
        raise ValueError("Expected the 11-database, 1,534-question BIRD development set.")
    for ids in groups.values():
        ids.sort(key=rank)

    def select(databases, count):
        names = sorted(databases, key=rank)
        selected = []
        for index in range(count):
            name = names[index % len(names)]
            case_id = groups[name][index // len(names)]
            selected.append({"db_id": name, "question_id": case_id})
        return selected

    return {
        "source": "BIRD-SQL development, 2025-11-06 annotations",
        "annotations_sha256": ANNOTATION_SHA,
        "database_sha256": {k: sha256_file(db_file(db_root, k)) for k in sorted(groups)},
        "seed": SEED,
        "pilot": select(PILOT_DATABASES, 4),
        "final": select(set(groups) - PILOT_DATABASES, 100),
    }


# Each match consumes an entire comment, quoted token, word or symbol. ORDER BY
# in a window, CTE, subquery, quoted identifier or comment is not outer ordering.
_TOKENS = re.compile(
    r"""--[^\n]*|/\*.*?\*/|'(?:''|[^'])*'|"(?:""|[^"])*"|`(?:``|[^`])*`|\[[^\]]*\]|[\w]+|[^\s]""",
    re.S,
)


def outer_ordered(sql):
    depth = 0
    previous = ""
    for t in _TOKENS.findall(sql):
        if t.startswith(("--", "/*")):
            continue
        if depth == 0 and previous == "ORDER" and t.upper() == "BY":
            return True
        previous = t.upper() if depth == 0 else ""
        if t == "(":
            depth += 1
        elif t == ")":
            depth -= 1
    return False


def reference_rows(db, sql):
    """Bound the output and VM runtime of local reference or candidate execution."""
    deadline = time.monotonic() + TIMEOUT
    con = sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True, timeout=1)
    try:
        con.execute("PRAGMA query_only=ON")
        con.execute("PRAGMA trusted_schema=OFF")
        allowed = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION,
                   sqlite3.SQLITE_RECURSIVE}

        def authorize(action, arg1, arg2, database, trigger):
            if action not in allowed or (action == sqlite3.SQLITE_FUNCTION and
                                         (arg2 or "").lower() in {"load_extension", "readfile", "writefile"}):
                return sqlite3.SQLITE_DENY
            return sqlite3.SQLITE_OK

        con.set_authorizer(authorize)
        con.set_progress_handler(lambda: int(time.monotonic() >= deadline), 2000)
        cur = con.execute(sql)
        width = len(cur.description)
        rows = cur.fetchmany(MAX_ROWS + 1)
        if len(rows) > MAX_ROWS:
            return "row_limit", None
        return "ok", (width, rows)
    except (sqlite3.Error, ValueError, OverflowError):
        return ("timeout" if time.monotonic() >= deadline else "sql_error"), None
    finally:
        con.close()


def score_result(expected, candidate, ordered):
    gold_state, gold = expected
    if gold_state != "ok":
        return "reference_" + gold_state
    cand_state, rows = candidate
    if cand_state != "ok":
        return "candidate_" + cand_state
    gold_width, gold_rows = gold
    width, result_rows = rows
    equal = gold_width == width and (gold_rows == result_rows if ordered else
                                     Counter(gold_rows) == Counter(result_rows))
    return "match" if equal else "mismatch"


def summarize(rows):
    totals = {}
    for policy in POLICIES:
        candidates = [r["policies"][policy] for r in rows]
        counts = Counter(c["outcome"] for c in candidates)
        comparable = sum(n for k, n in counts.items() if not k.startswith("reference_"))
        fixes = sum(r["policies"]["single"]["outcome"] != "match" and
                    r["policies"][policy]["outcome"] == "match" for r in rows)
        harms = sum(r["policies"]["single"]["outcome"] == "match" and
                    r["policies"][policy]["outcome"] != "match" for r in rows)
        totals[policy] = {
            "questions": len(rows), "reference_scorable": comparable,
            "matches": counts["match"], "outcomes": dict(sorted(counts.items())),
            "execution_successes": sum(c["execution_ok"] for c in candidates),
            "calls": sum(c["calls"] for c in candidates),
            "prompt_tokens": sum(c["prompt_tokens"] for c in candidates),
            "completion_tokens": sum(c["completion_tokens"] for c in candidates),
            "fixes_vs_single": fixes, "regressions_vs_single": harms,
        }
    return totals
