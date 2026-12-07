"""Registered SQLite databases. The bundled library is original synthetic demo data."""
import json
import os
from pathlib import Path
import sqlite3
from tempfile import NamedTemporaryFile

ROOT = Path(__file__).resolve().parents[1]


def databases():
    root = Path(os.getenv("SQL_DEMO_DIR", str(ROOT / ".local"))).resolve()
    root.mkdir(parents=True, exist_ok=True)
    demo = root / "library-v1.sqlite"
    if not demo.exists():
        with NamedTemporaryFile(dir=root, delete=False) as temp:
            tmp = Path(temp.name)
        try:
            con = sqlite3.connect(tmp)
            try:
                con.executescript((ROOT / "demo/library.sql").read_text())
                con.commit()
            finally:
                con.close()
            tmp.replace(demo)
        finally:
            tmp.unlink(missing_ok=True)
    registered = {"library": demo}
    for key, filename in json.loads(os.getenv("SQL_DATABASES_JSON", "{}")).items():
        p = Path(filename)
        if key != "library" and p.is_file():
            registered[key] = p.resolve()
    return registered
