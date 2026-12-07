"""Check enforcement and paired cost accounting independently of inference quality."""
from pathlib import Path
from types import SimpleNamespace
import sqlite3
import tempfile
import unittest

from sql_assistant.database import execute
from sql_assistant.service import compare_policies, run_policy


class Model:
    def __init__(self, sql):
        self.sql = sql
        self.n = 0

    def generate(self, **kwargs):
        self.n += 1
        return SimpleNamespace(sql=self.sql, model="test", prompt_tokens=10, completion_tokens=4, elapsed_ms=1)

    def review(self, **kwargs):
        assert "feedback" in kwargs and "gold" not in kwargs
        self.n += 1
        return SimpleNamespace(sql="select n from items", model="test", prompt_tokens=20, completion_tokens=4, elapsed_ms=2)


class Integration(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name) / "demo.sqlite"
        con = sqlite3.connect(self.db)
        con.executescript("create table items(n); insert into items values (3);")
        con.close()

    def test_error_and_always_share_one_revision(self):
        model = Model("select absent from items")
        r = compare_policies(self.db, "list", "", model)
        self.assertFalse(r["single"]["execution"]["ok"])
        self.assertEqual([r[p]["calls"] for p in ("single","on_error","always")], [1,2,2])
        self.assertEqual(r["on_error"]["execution"]["rows"], [[3]])
        self.assertEqual(r["always"]["prompt_tokens"], 30)
        self.assertEqual(model.n, 2)

    def test_executable_query_skips_conditional_review(self):
        model = Model("select 0 from items")
        r = run_policy(self.db, "list", "", model, "on_error")
        self.assertEqual(r["execution"]["rows"], [[0]])
        self.assertEqual(model.n, 1)
        r = compare_policies(self.db, "list", "", model)
        self.assertEqual(r["on_error"]["calls"], 1)
        self.assertEqual(r["always"]["execution"]["rows"], [[3]])

    def test_readonly_and_single_statement_enforced(self):
        self.assertFalse(execute(self.db, "delete from items")["ok"])
        self.assertFalse(execute(self.db, "select n from items; select 2")["ok"])
        self.assertEqual(execute(self.db, "select n from items")["rows"], [[3]])
