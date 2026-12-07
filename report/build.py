"""Fill the report from the recorded final run. Optionally print with Chromium."""
from argparse import ArgumentParser
from collections import defaultdict
from html import escape
import json
from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
POLICIES = {"single": "Generate once", "on_error": "After an error", "always": "Every query"}
DATABASES = {"european_football_2": "European football", "debit_card_specializing": "Debit cards",
             "codebase_community": "Codebase community", "toxicology": "Toxicology",
             "thrombosis_prediction": "Thrombosis prediction", "card_games": "Card games",
             "financial": "Financial", "student_club": "Student club", "superhero": "Superhero"}


def table_row(cells):
    return "<tr>" + "".join(f"<td>{escape(str(cell))}</td>" for cell in cells) + "</tr>"


def render(run):
    stats = run["summary"]
    base, conditional, unconditional = (stats[p] for p in POLICIES)
    items = run["items"]
    denom = base["reference_scorable"]
    tokens = {p: s["prompt_tokens"] + s["completion_tokens"] for p, s in stats.items()}
    policy_rows = [table_row([name, stats[p]["matches"], stats[p]["execution_successes"],
                             stats[p]["calls"], f"{tokens[p]:,}"]) for p, name in POLICIES.items()]
    groups = defaultdict(list)
    for item in items:
        groups[item["db_id"]].append(item["policies"])
    database_rows = []
    for db_id in sorted(groups, key=lambda db: DATABASES.get(db, db).lower()):
        rows = groups[db_id]
        scorable = sum(not r["single"]["outcome"].startswith("reference_") for r in rows)
        matches = [sum(r[p]["outcome"] == "match" for r in rows) for p in POLICIES]
        database_rows.append(table_row([DATABASES.get(db_id, db_id), f"{scorable} / {len(rows)}", *matches]))
    delta = unconditional["matches"] - conditional["matches"]
    more = unconditional["calls"] - conditional["calls"]
    extra = conditional["calls"] - base["calls"]
    random_matches = base["matches"] + extra / len(items) * (unconditional["matches"] - base["matches"])
    caps = base["outcomes"]
    values = dict(
        scorable=denom, single_matches=base["matches"], on_error_matches=conditional["matches"],
        always_matches=unconditional["matches"], policy_rows="".join(policy_rows),
        database_rows="".join(database_rows), on_error_fixes=conditional["fixes_vs_single"],
        on_error_harms=conditional["regressions_vs_single"], always_fixes=unconditional["fixes_vs_single"],
        always_harms=unconditional["regressions_vs_single"],
        summary_cost=f"Across all 100 questions, those policies used {base['calls']}, "
                     f"{conditional['calls']} and {unconditional['calls']} model calls, respectively.",
        summary_scope=f"{100-denom} reference results fell outside the evaluation limits.",
        incremental=f"Moving from error-triggered to universal review cost {more} additional calls "
                    f"and changed total matches by {delta:+d}.",
        policy_choice=f"Giving a second call to the {conditional['calls'] - base['calls']} failed drafts "
                      f"recovered {conditional['fixes_vs_single']} reference matches. A team choosing a "
                      "review policy can weigh that gain against the cost of also checking executable queries.",
        excess_tokens=f"{tokens['always']-tokens['single']:,}",
        exclusions=f"Reference exclusions: {caps.get('reference_timeout', 0)} timed out, "
                   f"{caps.get('reference_row_limit', 0)} exceeded 10,000 rows, and "
                   f"{caps.get('reference_sql_error', 0)} failed to execute.",
        equal_calls=f"Uniformly choosing {extra} of the 100 drafts for review would yield "
                    f"{random_matches:.2f} matches in expectation: {base['matches']} + "
                    f"({extra}/100) × ({unconditional['matches']} − {base['matches']}). "
                    f"Error-triggered review achieved {conditional['matches']} at that call count.",
        third_title="A review that lost a correct answer · Codebase community, question 592",
        third_case="The draft counted users who had earned more than five badges and returned 2,875, "
                   "matching the reference. The reviewer grouped by badge name and counted users with "
                   "a globally common badge. The new result was 25,078. Both queries ran successfully. "
                   "An analyst inspecting this answer would need to check which entity was being counted.",
        next_step="Present the SQL and its draft even when a review succeeds. In question 592 the "
                  "grouping column reveals the change in meaning, while a table containing a single "
                  "number gives the analyst little basis for spotting it."
    )
    template = (ROOT / "report/template.html").read_text()
    return re.sub(r"{{(\w+)}}", lambda m: str(values[m[1]]), template)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--browser", type=Path, help="Path to the chrome-headless-shell executable")
    args = parser.parse_args()
    run = json.loads((ROOT / "experiments/final.json").read_text())
    manifest = json.loads((ROOT / "experiments/manifest.json").read_text())
    expected = [(item["db_id"], item["question_id"]) for item in manifest["final"]]
    actual = [(item["db_id"], item["question_id"]) for item in run["items"]]
    if run["completed"] != 100 or actual != expected:
        raise SystemExit("The final report requires the complete 100-question manifest in order.")
    html_path = ROOT / "report/final_report.html"
    html_path.write_text(render(run))
    if args.browser:
        with tempfile.TemporaryDirectory() as scratch:
            tmp = Path(scratch)
            pdf = tmp / "report.pdf"
            subprocess.run([str(args.browser), "--disable-gpu",
                            f"--user-data-dir={tmp / 'profile'}", "--no-pdf-header-footer",
                            f"--print-to-pdf={pdf}", html_path.as_uri()], check=True, timeout=60)
            if not pdf.is_file():
                raise SystemExit("Chromium did not produce the PDF.")
            (ROOT / "deliverables/Final_Report.pdf").write_bytes(pdf.read_bytes())


if __name__ == "__main__":
    main()
