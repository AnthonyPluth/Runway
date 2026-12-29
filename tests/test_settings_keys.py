"""Settings keys are named once, in runway/storage/settings_keys.py: a key typed out at a call site could be misspelled, and a
misspelled key reads as never set rather than failing."""
import ast
import os
import re
import unittest

from runway.storage import settings_keys as sk

RUNWAY = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "runway")
SQL_KEY = re.compile(r"\bsettings\b.*\bkey\s*(=|LIKE|IN)\s*\(?\s*'", re.I | re.S)


def sources():
    """runway/**/*.py, parsed. Migrations are left out: they're history, and use the names of their day."""
    for root, dirs, files in os.walk(RUNWAY):
        dirs[:] = sorted(d for d in dirs if d not in ("migrations", "static", "__pycache__"))
        for name in sorted(files):
            path = os.path.join(root, name)
            rel = os.path.relpath(path, RUNWAY)
            if name.endswith(".py") and rel != os.path.join("storage", "settings_keys.py"):
                with open(path) as f:
                    src = f.read()
                yield rel, src, ast.parse(src, path)


def literal(node) -> bool:
    """A string written out in the code: "x", f"x{y}" or "x" + y."""
    if isinstance(node, ast.Constant):
        return isinstance(node.value, str)
    if isinstance(node, ast.JoinedStr):
        return True
    if isinstance(node, ast.BinOp):
        return literal(node.left) or literal(node.right)
    return False


def constants() -> dict[str, str]:
    return {k: v for k, v in vars(sk).items() if k.isupper() and isinstance(v, str)}


class SettingsKeysTest(unittest.TestCase):
    def test_no_literal_keys_at_call_sites(self):
        found = []
        for name, _src, tree in sources():
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                fn = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", None)
                if fn not in ("get_setting", "set_setting"):
                    continue
                key = node.args[1] if len(node.args) > 1 else next((k.value for k in node.keywords if k.arg == "key"), None)
                if key is not None and literal(key):
                    found.append(f"{name}:{node.lineno}")
        self.assertEqual(found, [], "use a name from runway/storage/settings_keys.py for the settings key")

    def test_no_literal_keys_in_sql(self):
        found = []
        for name, _src, tree in sources():
            for node in ast.walk(tree):
                if isinstance(node, ast.Constant) and isinstance(node.value, str) and SQL_KEY.search(node.value):
                    found.append(f"{name}:{node.lineno}")
        self.assertEqual(found, [], "pass the settings key as a parameter, from runway/storage/settings_keys.py")

    def test_keys_are_distinct(self):
        values = [v for k, v in constants().items() if not k.endswith("_PREFIX")]
        self.assertEqual(len(values), len(set(values)), "two names for the same settings key")

    def test_secrets_are_known_keys(self):
        self.assertLessEqual(set(sk.SECRETS), set(constants().values()))

    def test_the_keys_set_as_environment_variables(self):
        """runway/storage/env_keys.py reads each of these; docs/…/reference/configuration.md and .env.example list them."""
        self.assertEqual([k.upper() for k in sk.SERVICE_KEYS],
                         ["SIMPLEFIN_ACCESS_URL", "PLAID_CLIENT_ID", "PLAID_SECRET", "REALIE_API_KEY", "FINNHUB_API_KEY", "LOGODEV_TOKEN",
                          "LOGODEV_SECRET", "GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "MAPKIT_TEAM_ID", "MAPKIT_KEY_ID",
                          "MAPKIT_PRIVATE_KEY", "CARTA_CLIENT_ID", "CARTA_CLIENT_SECRET"])
        self.assertEqual(set(sk.ENV_KEYS) - set(sk.SERVICE_KEYS), {sk.PLAID_ENV})
        root = os.path.dirname(RUNWAY)
        for name in (".env.example", os.path.join("docs", "src", "content", "docs", "reference", "configuration.md")):
            with open(os.path.join(root, name), encoding="utf-8") as f:
                listed = f.read()
            self.assertEqual([k for k in sk.ENV_KEYS if not re.search(rf"\b{k.upper()}\b", listed)], [], name)

    def test_the_google_client_secret_is_kept_encrypted_and_its_id_is_not(self):
        self.assertIn(sk.GOOGLE_CLIENT_SECRET, sk.SECRETS)
        self.assertNotIn(sk.GOOGLE_CLIENT_ID, sk.SECRETS)
        self.assertEqual((sk.GOOGLE_CLIENT_ID, sk.GOOGLE_CLIENT_SECRET), ("google_client_id", "google_client_secret"))

    def test_every_key_is_used(self):
        code = "\n".join(src for _name, src, _tree in sources())
        unused = [k for k in constants() if not re.search(rf"\bsk\.{k}\b", code)]
        self.assertEqual(unused, [])


if __name__ == "__main__":
    unittest.main()
