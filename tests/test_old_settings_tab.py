"""Settings no longer has an Accounts tab: the bank connections (and the cards', loans' and Plaid matching's settings
with them) are Accounts › Connections (#accounts/connections), and the optional services (Ollama, Logo.dev, the store
imports) are Settings → Services. No string the backend can show or send (an error, a warning, a push notification,
a link) names the old tab or links to it; docstrings and comments, which nobody using Runway reads, may still say
where something used to be. The web app's own strings are held by ESLint's oldAccountsTab rule
(frontend/eslint.config.js)."""
import ast
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OLD_NAME = re.compile(r"Settings\s*(→|›|>|->)\s*Accounts")
OLD_RECONNECT = re.compile(r"Reconnect in Settings\b(?!\s*(→|›|>|->)\s*Services)")
OLD_LINK = re.compile(r"#setup/(accounts|connections)\b")
# Where an old link is still right, and why.
OLD_LINK_ALLOWED = {
    # The return from connecting Gmail: the web app sends /?gmail=…#setup/accounts to Settings → Services, where
    # Email receipts is (frontend/src/lib/app.svelte.ts), and Google's redirect is pinned by tests/test_routes.py.
    "runway/server/api/mailboxes.py",
}

# Tables of old wordings, which name the old tab on purpose: state.REWORDED_WARNINGS reads an alert put away under its old
# message as put away under its new one.
OLD_WORDING_TABLES = {"REWORDED_WARNINGS"}


def old_wordings(tree: ast.AST) -> set[int]:
    """The ids of the string constants inside an assignment to one of OLD_WORDING_TABLES."""
    return {id(n) for node in ast.walk(tree) if isinstance(node, ast.Assign)
            and any(isinstance(t, ast.Name) and t.id in OLD_WORDING_TABLES for t in node.targets)
            for n in ast.walk(node.value)}


def docstrings(tree: ast.AST) -> set[int]:
    """The ids of the string constants that are a module's, class's or function's docstring, or stand alone as a
    statement (read like a comment)."""
    out = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
            out.add(id(node.value))
    return out


def strings(source: str) -> list[tuple[int, str]]:
    """(line, text) for every string literal that isn't a docstring; an f-string's literal parts are read together."""
    tree = ast.parse(source)
    skip = docstrings(tree) | old_wordings(tree)
    inside_f = {id(v) for n in ast.walk(tree) if isinstance(n, ast.JoinedStr) for v in n.values}
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.JoinedStr):
            out.append((node.lineno, "".join(v.value for v in node.values
                                             if isinstance(v, ast.Constant) and isinstance(v.value, str))))
        elif (isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in skip
              and id(node) not in inside_f):
            out.append((node.lineno, node.value))
    return sorted(out)


def findings(path: str, source: str) -> list[str]:
    out = []
    for line, text in strings(source):
        if OLD_NAME.search(text):
            out.append(f"{path}:{line}: names Settings' old Accounts tab: {text[:80]!r}")
        if OLD_LINK.search(text) and path not in OLD_LINK_ALLOWED:
            out.append(f"{path}:{line}: links to Settings' old Accounts tab: {text[:80]!r}")
    return out


def reference_findings(path: str, text: str) -> list[str]:
    """The lines of a skill's Markdown that name the old tab, or quote the reconnect message it used to give."""
    return [f"{path}:{i}: names Settings' old Accounts tab: {line.strip()[:80]!r}"
            for i, line in enumerate(text.splitlines(), 1) if OLD_NAME.search(line) or OLD_RECONNECT.search(line)]


class OldSettingsTabTests(unittest.TestCase):
    def test_no_backend_string_sends_people_to_the_old_tab(self):
        found = []
        for p in sorted((ROOT / "runway").rglob("*.py")):
            rel = p.relative_to(ROOT).as_posix()
            if rel.startswith(("runway/storage/migrations/", "runway/static/")):
                continue        # a migration describes the app as it was when it ran
            found += findings(rel, p.read_text())
        self.assertEqual(found, [], "\n".join(found))

    def test_no_verify_runway_recipe_looks_for_the_old_place(self):
        """The verify-runway skill's recipes quote what the app shows; one quoting an old place sends an agent looking
        for text that is no longer there."""
        found = []
        for p in sorted((ROOT / ".claude/skills/verify-runway").rglob("*.md")):
            found += reference_findings(p.relative_to(ROOT).as_posix(), p.read_text())
        self.assertEqual(found, [], "\n".join(found))

    def test_finds_the_old_place_in_a_recipe(self):
        src = ('tools/control goto \'#accounts/connections\'\n'
               'tools/control snapshot --text   # Details has "Reconnect in Settings."\n'
               '- Cards are matched in Settings → Accounts.\n'
               '- Details has "Reconnect in Accounts › Connections."; Ollama is in Settings → Services.\n')
        self.assertEqual([f.split(": ", 1)[0] for f in reference_findings("x.md", src)], ["x.md:2", "x.md:3"])

    def test_finds_the_old_name_and_link_in_what_people_read(self):
        src = ('def f(label):\n'
               '    """Set in Settings → Accounts."""\n'
               '    raise ValueError("Add a key in Settings → Accounts first")\n'
               'W = f"{W}: match them in Settings → "  "Accounts, under New from Plaid."\n'
               'U = {"url": "/#setup/connections"}\n'
               'H = "#setup/accounts?account=" + "x"\n'
               'S = "Settings -> Accounts"\n')
        self.assertEqual([f.split(": ", 1)[0] for f in findings("runway/x.py", src)],
                         ["runway/x.py:3", "runway/x.py:4", "runway/x.py:5", "runway/x.py:6", "runway/x.py:7"])

    def test_leaves_the_new_places_comments_and_docstrings_alone(self):
        src = ('"""It was in Settings → Accounts (#setup/accounts)."""\n'
               '# It was in Settings → Accounts.\n'
               'def f():\n'
               '    """Matched in Settings → Accounts."""\n'
               '    return ("Reconnect in Accounts › Connections.", "#accounts/connections",\n'
               '            "Add an Ollama address in Settings → Services first", "#setup/services")\n')
        self.assertEqual(findings("runway/x.py", src), [])

    def test_a_table_of_old_wordings_may_name_the_old_tab(self):
        src = ('REWORDED_WARNINGS = (("in Settings → Accounts, choose", "in Accounts › Connections, choose"),)\n'
               'OTHER = ("in Settings → Accounts, choose",)\n')
        self.assertEqual([f.split(": ", 1)[0] for f in findings("runway/x.py", src)], ["runway/x.py:2"])

    def test_the_gmail_return_may_keep_its_link(self):
        self.assertEqual(findings("runway/server/api/mailboxes.py", 'L = "/?gmail=ok#setup/accounts"\n'), [])


if __name__ == "__main__":
    unittest.main()
