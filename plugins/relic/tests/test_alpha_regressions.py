"""Offline regression tests for task-scoped alpha rules and the OrgBench hooks."""
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from hooks import relic_hook as hook
from relic_core import alpha, context, runner, template
from relic_core.store import OrgError, Store

LEAD, WORKER = "lead-session", "worker-session"
CALL = {"command": "git push"}
TEXT = {"title": "Review changes", "rationale": "Coordinate releases", "trigger": "Before publishing",
        "guidance": "Check the release first.", "evidence": ["release notes"]}


class AlphaRegressions(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        environment = dict(os.environ)
        for key in environment.copy():
            if key.startswith("RELIC_"):
                del environment[key]
        environment.update(RELIC_HOME=tmp.name, RELIC_LANG="en-US")
        env = patch.dict(os.environ, environment, clear=True)
        env.start()
        self.addCleanup(env.stop)
        self.store = Store()
        self.oid = self.store.create(LEAD, "Team", "Release changes", "lead")["id"]
        self.store.add_seat(self.oid, "worker", "", runner.default_config("claude-code"))
        self.store.join(WORKER, self.oid, "worker")

    def install(self, effect, strength="strong", rules=None, **fields):
        os.environ["RELIC_ALPHA_RULES"] = "1"
        self.store = Store()
        if rules is None:
            rules = [{"effect": effect, "tools": ["Bash"], "input_contains": ["git push"],
                      "reason": "Check the release."}]
        p = self.store.protocol(LEAD, "propose", dict(TEXT, strength=strength, rules=rules, **fields))
        return self.store.protocol(WORKER, "vote", {"protocol_id": p["id"], "vote": "approve", "reason": "Reviewed"})

    def test_task_boundary_expires_approved_and_pending_reviews(self):
        self.install("require_review")
        self.store.start_orgbench_task(self.oid)
        for call in (CALL, {"command": "git push --tags"}):
            self.assertFalse(self.store.gate(WORKER, "Bash", call)[0])
        approved, pending = self.store.review(LEAD, "list", {})
        self.store.review(LEAD, "approve", {"request_id": approved["id"], "note": "Checked"})
        self.store.start_orgbench_task(self.oid)
        self.assertFalse(self.store.gate(WORKER, "Bash", CALL)[0])
        with self.assertRaises(OrgError):
            self.store.review(LEAD, "approve", {"request_id": pending["id"], "note": "Too late"})
        [fresh] = self.store.review(LEAD, "list", {})
        self.assertNotIn(fresh["id"], (approved["id"], pending["id"]))
        self.store.review(LEAD, "approve", {"request_id": fresh["id"], "note": "Checked again"})
        self.assertTrue(self.store.gate(WORKER, "Bash", CALL)[0])
        self.assertFalse(self.store.gate(WORKER, "Bash", CALL)[0])

    def test_frozen_book_rejects_writes_before_cross_org_routing(self):
        child = self.store.create("child-session", "Child", "Release changes", "child")["id"]
        self.store.set_parent(child, self.oid)
        issued = self.store.issue_by_person(self.oid, dict(TEXT, inherit=True))
        local = self.store.protocol(LEAD, "propose", dict(TEXT))
        os.environ["RELIC_FROZEN"] = "1"
        from relic_core.api import handle_call
        for write in (
            lambda: handle_call(self.store, "protocol", dict(TEXT, op="propose", org=child), LEAD),
            lambda: self.store.import_book(self.store.get(self.oid)),
            lambda: self.store.create_group(LEAD, "Group", "Release changes", "lead"),
            lambda: template.import_template(self.store, "template", {}),
            lambda: self.store.protocol(LEAD, "propose", dict(TEXT, org=child)),
            lambda: self.store.protocol(LEAD, "propose", dict(TEXT, inherit=True)),
            lambda: self.store.protocol(LEAD, "vote", {"protocol_id": local["id"], "vote": "approve", "reason": "OK"}),
            lambda: self.store.protocol("child-session", "propose", dict(TEXT, supersedes=self.oid + "/" + issued["id"])),
            lambda: self.store.protocol("child-session", "propose", dict(TEXT, retire_target=self.oid + "/" + issued["id"])),
            lambda: self.store.issue_by_person(child, dict(TEXT)),
            lambda: self.store.retire_by_person(self.oid, issued["id"]),
            lambda: self.store.lock_protocols_by_person(self.oid),
            lambda: self.store.set_parent(child, None),
        ):
            with self.subTest(write=write.__code__.co_firstlineno), self.assertRaisesRegex(OrgError, "fixed"):
                write()
        lock_script = ROOT / "scripts" / "relic_protocol_lock.py"
        for command, code in (("status", 0), ("lock", 1), ("unlock", 1)):
            result = subprocess.run([sys.executable, str(lock_script), command, "--org", self.oid],
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, code, result.stderr)
            if code:
                self.assertIn("fixed", result.stderr)
        self.assertIn(issued["id"], self.store.protocol(LEAD, "list", {}))
        self.assertEqual(self.store.protocol("child-session", "use", {
            "org": self.oid, "protocol_id": issued["id"], "outcome": "followed", "note": "Checked"})["uses"], 1)

    def test_fail_closed_logs_and_denies_org_errors(self):
        path = Path(os.environ["RELIC_HOME"]) / "errors.jsonl"
        os.environ.update(RELIC_FAIL_CLOSED="1", RELIC_HOOK_ERRORS=str(path))
        for tool in ("Bash", "mcp__relic_org__protocol"):
            for error in (OrgError("seat lookup failed"), RuntimeError("store unavailable")):
                event = {"hook_event_name": "PreToolUse", "tool_name": tool}
                with self.subTest(tool=tool, error=error):
                    stdout = io.StringIO()
                    with patch.object(sys, "stdin", io.StringIO(json.dumps(event))), patch.object(sys, "stdout", stdout):
                        with patch.object(hook, "handle", side_effect=error):
                            hook.main()
                    self.assertEqual(json.loads(stdout.getvalue())["hookSpecificOutput"]["permissionDecision"], "deny")
        with patch.object(sys, "stdin", io.StringIO(json.dumps({"hook_event_name": "PreToolUse",
                                                               "tool_name": "Bash", "session_id": WORKER}))):
            with patch.object(sys, "stdout", io.StringIO()) as stdout:
                with patch.object(hook.monitor, "brake_for", side_effect=RuntimeError("brake unavailable")):
                    hook.main()
                self.assertEqual(json.loads(stdout.getvalue())["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertEqual([json.loads(line)["tool"] for line in path.read_text().splitlines()],
                         ["Bash", "Bash", "mcp__relic_org__protocol", "mcp__relic_org__protocol", "Bash"])

    def test_draw_uses_successful_edit_count_and_stable_organization(self):
        self.install("deny")
        os.environ["RELIC_ALPHA"] = "0.5"
        self.store.start_orgbench_task(self.oid)
        def draw():
            allowed = self.store.gate(WORKER, "Bash", CALL)[0]
            return allowed, self.store.events(self.oid, ["protocol.violated"])[-1]["body"]["drawn"]
        before = draw()
        self.assertEqual(before, draw())
        self.store.record_activity(WORKER, "Edit", {"file_path": "app.py"}, failed=True)
        self.assertEqual(before, draw())
        self.store.record_activity(WORKER, "Edit", {"file_path": "app.py"})
        after = draw()
        self.assertNotEqual(before[1], after[1])
        with self.store.db() as db:
            db.execute("UPDATE activity SET at = at - 200 WHERE org_id=? AND kind='edit'", (self.oid,))
        self.assertEqual(after, draw())
        with tempfile.TemporaryDirectory() as second_home, patch.dict(os.environ, {"RELIC_HOME": second_home}):
            original_store, original_oid = self.store, self.oid
            try:
                self.store = Store()
                self.oid = self.store.create(LEAD, "Team", "Release changes", "lead")["id"]
                self.store.add_seat(self.oid, "worker", "", runner.default_config("claude-code"))
                self.store.join(WORKER, self.oid, "worker")
                self.install("deny")
                self.store.start_orgbench_task(self.oid)
                self.store.record_activity(WORKER, "Edit", {"file_path": "app.py"})
                self.assertEqual(after, draw())
            finally:
                self.store, self.oid = original_store, original_oid

    def test_default_hook_keeps_git_conflicts_from_main_response_fields(self):
        hook.handle({"hook_event_name": "PostToolUse", "session_id": WORKER, "tool_name": "Bash",
                     "tool_input": {"command": "git merge branch"},
                     "tool_response": {"stdout": "CONFLICT (content): Merge conflict", "content": []}}, self.store)
        org = self.store.get(self.oid)
        episode = org["episodes"][org["members"]["worker"]["turn_episode"]]
        self.assertIn("CONFLICT", " ".join(episode["friction"]))

    def test_alpha_endpoints_check_compliance_and_render_the_same_book(self):
        p = self.install("deny", "weak")
        self.assertEqual(p["alpha"], 0)
        self.assertTrue(self.store.gate(WORKER, "Bash", CALL)[0])
        self.assertEqual(len(self.store.events(self.oid, ["protocol.violated"])), 1)
        os.environ.update(RELIC_FROZEN="1", RELIC_ALPHA="0")
        org = self.store.get(self.oid)
        weak_text = context.render(self.store, org, "worker")
        weak_book = self.store.protocol(WORKER, "list", {})
        self.assertTrue(self.store.gate(WORKER, "Bash", CALL)[0])
        os.environ["RELIC_ALPHA"] = "1"
        self.assertEqual(context.render(self.store, self.store.get(self.oid), "worker"), weak_text)
        self.assertEqual(self.store.protocol(WORKER, "list", {}), weak_book)
        for _ in range(2):
            self.assertFalse(self.store.gate(WORKER, "Bash", CALL)[0])
        self.assertTrue(self.store.gate(WORKER, "Bash", {"command": "git status"})[0])
        self.assertEqual(len(self.store.events(self.oid, ["protocol.violated"])), 4)

    def test_check_program_runs_at_both_endpoints_and_transfers_unchanged(self):
        rule = {"effect": "check", "tools": ["Bash"],
                "code": "def check(call):\n    if call['input']['command'] == 'git push':\n"
                        "        return {'decision': 'deny', 'reason': 'Review first'}\n"
                        "    return {'decision': 'allow', 'reason': 'No release'}",
                "examples": [{"call": {"tool": "Bash", "input": CALL}, "expect": "deny"},
                             {"call": {"tool": "Bash", "input": {"command": "git status"}}, "expect": "allow"}]}
        proposed = self.install("check", "strong", rules=[rule], summary_for_person="Check releases before publishing.")
        self.assertEqual(proposed["alpha"], 1)
        book = self.store.get(self.oid)
        with tempfile.TemporaryDirectory() as target, patch.dict(os.environ, {"RELIC_HOME": target}):
            trial = Store()
            loaded = trial.import_book(book)
            self.assertEqual(loaded["protocols"], book["protocols"])
            trial.join(WORKER, self.oid, "worker")
            self.assertEqual(trial.book_sha256(loaded), self.store.book_sha256(book))
            with patch.dict(os.environ, {"RELIC_FROZEN": "1"}):
                for probability, allowed in (("0", True), ("1", False)):
                    os.environ["RELIC_ALPHA"] = probability
                    self.assertEqual(trial.gate(WORKER, "Bash", CALL)[0], allowed)
                    self.assertTrue(trial.gate(WORKER, "Bash", {"command": "git status"})[0])
            self.assertEqual(len(trial.events(self.oid, ["protocol.violated"])), 2)
            self.assertEqual(len(trial.events(self.oid, ["protocol.complied"])), 2)

    def test_alpha_one_records_violations_after_the_reply_rewrite_limit(self):
        self.install("deny", rules=[{"effect": "deny", "tools": ["Reply"], "input_contains": ["unverified"]}])
        allowed = [self.store.check_reply(WORKER, "unverified", continuing=attempt > 0)[0]
                   for attempt in range(4)]
        self.assertEqual(allowed, [False, False, False, True])
        self.assertEqual(len(self.store.events(self.oid, ["protocol.violated"])), 4)
        self.assertEqual(len(self.store.events(self.oid, ["protocol.reply_unresolved"])), 1)
        self.assertFalse(self.store.check_reply(WORKER, "unverified")[0])
        self.assertTrue(self.store.check_reply(WORKER, "verified", continuing=True)[0])

    def test_main_instruction_templates_in_learning_and_frozen_modes(self):
        skill = (ROOT / "skills" / "relic" / "SKILL.md").read_text()
        self.assertEqual(alpha.skill(skill), skill)
        self.assertIn("**Locked protocols.**", alpha.skill(skill, testing=False))
        self.assertIn(alpha.FIXED, alpha.skill(skill, testing=True))
        for frozen in ("0", "1"):
            env = dict(os.environ, RELIC_ALPHA_RULES="1", RELIC_FROZEN=frozen)
            probe = subprocess.run([sys.executable, "-c", "from relic_core.api import TOOLS"], cwd=ROOT,
                                   env=env, capture_output=True, text=True)
            self.assertEqual(probe.returncode, 0, probe.stderr)


if __name__ == "__main__":
    unittest.main()
