"""Execute a single model proposal against an operator-selected, read-only database."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
import sqlite3
import time

PREVIEW_ROWS = 25
MAX_TEXT = 240


def connect(path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=1)
    connection.execute("PRAGMA query_only = ON")
    connection.execute("PRAGMA trusted_schema = OFF")
    return connection


@lru_cache(maxsize=32)
def schema_for(path: Path) -> str:
    con = connect(path)
    try:
        definitions = con.execute(
            "SELECT sql FROM sqlite_schema WHERE type='table' "
            "AND name NOT GLOB 'sqlite_*' ORDER BY name"
        )
        return "\n".join(r[0] + ";" for r in definitions if r[0])
    finally:
        con.close()


def authorize(action, name, detail, db, source):
    allowed = (sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_RECURSIVE)
    if action in allowed:
        return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_FUNCTION and str(detail).lower() not in {
        "load_extension", "readfile", "writefile", "fts3_tokenizer"
    }:
        return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY


def cell(value):
    if isinstance(value, bytes):
        return f"[{len(value)} bytes]"
    if isinstance(value, str) and len(value) > MAX_TEXT:
        return value[:MAX_TEXT] + "…"
    return value


def execute(path: Path, sql: str, timeout: float = 3.0) -> dict:
    result = {"ok": False, "columns": [], "rows": [], "error": None, "truncated": False}
    con = connect(path)
    try:
        con.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 4_000_000)
        con.setlimit(sqlite3.SQLITE_LIMIT_SQL_LENGTH, 32_768)
        con.setlimit(sqlite3.SQLITE_LIMIT_ATTACHED, 0)
        con.setlimit(sqlite3.SQLITE_LIMIT_COLUMN, 256)
        con.set_authorizer(authorize)
        deadline = time.monotonic() + timeout
        con.set_progress_handler(lambda: int(time.monotonic() >= deadline), 1000)
        cur = con.execute(sql)
        if not cur.description:
            raise ValueError("A single read-only query returning a table is required.")
        rows = cur.fetchmany(PREVIEW_ROWS + 1)
        return dict(ok=True, columns=[c[0] for c in cur.description],
                    rows=[[cell(v) for v in row] for row in rows[:PREVIEW_ROWS]],
                    truncated=len(rows) > PREVIEW_ROWS, error=None)
    except (sqlite3.Error, ValueError, OverflowError) as error:
        result["error"] = str(error)[:500]
        return result
    finally:
        con.close()
