import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CALLER = ROOT / ".github/workflows/agent-task.yml"

# The caller's own filter: only the repository owner's `agent:start` label gets a runner, the write token and the
# Anthropic secrets. Fleet's workflow applies the same filter; this one holds even if a pin bump widened fleet's.
OWNER_FILTER = "github.event.label.name == 'agent:start' && github.event.sender.login == github.repository_owner"


class AgentTaskCallerTests(unittest.TestCase):
    def setUp(self):
        self.workflow = CALLER.read_text()

    def test_only_a_label_event_on_an_issue_starts_it(self):
        on = self.workflow[self.workflow.index("\non:\n") : self.workflow.index("\npermissions:")]
        self.assertEqual(re.findall(r"^  (\w+):", on, re.M), ["issues"])
        self.assertIn("types: [labeled]", on)

    def test_only_the_owner_s_start_label_runs_the_job(self):
        self.assertEqual(re.findall(r"^    if: (.+)$", self.workflow, re.M), [OWNER_FILTER])

    def test_the_workflow_grants_nothing_and_the_job_only_what_fleet_asks(self):
        self.assertIn("\npermissions: {}\n", self.workflow)
        job = self.workflow[self.workflow.index("\n    permissions:\n") : self.workflow.index("\n    uses: ")]
        self.assertEqual(
            sorted(re.findall(r"^      ([a-z-]+): (\w+)", job, re.M)),
            [("contents", "write"), ("issues", "write"), ("pull-requests", "write")],
        )

    def test_the_secrets_are_passed_by_name_never_inherited(self):
        self.assertNotIn("secrets: inherit", self.workflow)
        secrets = self.workflow[self.workflow.index("\n    secrets:\n") :]
        self.assertEqual(
            re.findall(r"^      ([A-Z_]+): ", secrets, re.M), ["ANTHROPIC_API_KEY", "CLAUDE_CODE_OAUTH_TOKEN"]
        )


if __name__ == "__main__":
    unittest.main()
