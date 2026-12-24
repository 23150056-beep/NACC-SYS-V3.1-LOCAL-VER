"""PostgreSQL refuses FOR UPDATE on the nullable side of an outer join, and
SQLite ignores the lock altogether, so no other test here can show it."""
import ast
from pathlib import Path

from django.apps import apps
from django.test import SimpleTestCase

ACCOUNTS = Path(__file__).resolve().parents[1]


def _nullable_relations():
    """Names `select_related` would follow through an outer join."""
    names = set()
    for model in apps.get_app_config("accounts").get_models():
        for field in model._meta.get_fields():
            if not field.is_relation or field.many_to_many or field.one_to_many:
                continue
            # A reverse one-to-one may always be missing.
            if field.auto_created or field.null:
                names.add(field.name)
    return names


def offending(source, nullable):
    """Functions that lock without `of=` and also join something nullable,
    whether in one chain or over several statements."""
    found = []
    for func in ast.walk(ast.parse(source)):
        if not isinstance(func, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        bare_lock = joins = False
        for node in ast.walk(func):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
                continue
            if node.func.attr == "select_for_update":
                bare_lock |= not any(k.arg == "of" for k in node.keywords)
            elif node.func.attr == "select_related":
                joins |= not node.args or any(
                    isinstance(a, ast.Constant) and str(a.value).split("__")[0] in nullable
                    for a in node.args)
        if bare_lock and joins:
            found.append(func.name)
    return found


class RowLockTest(SimpleTestCase):
    def test_the_guard_sees_both_shapes(self):
        nullable = _nullable_relations()
        self.assertIn("role", nullable)
        chain = "def a():\n User.objects.select_for_update().select_related('role')"
        split = "def b():\n q = User.objects.select_related('role')\n q.select_for_update()"
        fine = "def c():\n User.objects.select_for_update(of=('self',)).select_related('role')"
        self.assertEqual(offending(chain, nullable), ["a"])
        self.assertEqual(offending(split, nullable), ["b"])
        self.assertEqual(offending(fine, nullable), [])

    def test_no_lock_in_accounts_reaches_a_nullable_join(self):
        nullable = _nullable_relations()
        bad = [f"{path.name}:{name}"
               for path in ACCOUNTS.rglob("*.py")
               if not {"tests", "migrations"} & set(path.parts)
               for name in offending(path.read_text(encoding="utf-8"), nullable)]
        self.assertEqual(bad, [])
