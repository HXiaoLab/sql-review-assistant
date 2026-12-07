"""Run a chosen policy or compare three policies from one shared initial proposal."""
from pathlib import Path
from .database import execute, schema_for

POLICIES = ("single", "on_error", "always")


def _feedback(execution):
    return {"ok": execution["ok"], "error": execution["error"],
            "columns": execution["columns"], "preview": execution["rows"][:3],
            "preview_truncated": execution["truncated"] or len(execution["rows"]) > 3}


def _result(first, initial, review=None, final=None):
    replies = [first] if review is None else [first, review]
    return {
        "initial_sql": first.sql, "initial_execution": initial,
        "sql": replies[-1].sql, "execution": initial if review is None else final,
        "reviewed": review is not None, "changed": first.sql != replies[-1].sql,
        "calls": len(replies), "model": first.model,
        "prompt_tokens": sum(r.prompt_tokens for r in replies),
        "completion_tokens": sum(r.completion_tokens for r in replies),
        "elapsed_ms": sum(r.elapsed_ms for r in replies),
    }


def _run(db_path, question, evidence, model, policies):
    schema = schema_for(Path(db_path))
    first = model.generate(question=question, schema=schema, evidence=evidence)
    initial = execute(db_path, first.sql)
    original = _result(first, initial)
    reviewed = None
    if "always" in policies or ("on_error" in policies and not initial["ok"]):
        review = model.review(question=question, schema=schema, candidate_sql=first.sql,
                              feedback=_feedback(initial), evidence=evidence)
        reviewed = _result(first, initial, review, execute(db_path, review.sql))
    return {policy: reviewed if policy == "always" or
            (policy == "on_error" and not initial["ok"]) else original for policy in policies}


def compare_policies(db_path: Path, question: str, evidence: str, model) -> dict:
    return _run(db_path, question, evidence, model, POLICIES)


def run_policy(db_path: Path, question: str, evidence: str, model, policy: str) -> dict:
    if policy not in POLICIES:
        raise ValueError("Unknown review policy")
    return _run(db_path, question, evidence, model, (policy,))[policy]
