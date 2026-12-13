"""Sessions that take a seat by themselves are woken where they run, and whoever writes to a member that cannot be woken
is told so (the person, 2026-12-12: a GPT chat wrote to an Antigravity member and the two waited three hours for an
answer). Two things had kept it asleep: the conversation had joined with the join tool, and only the Relic App's
"existing session" recorded how to start its turns; and its organization's auto-wake had been off for two weeks, since
a stop that was meant for Codex. The message's result said only "sent"."""
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import overview  # noqa: E402
from relic_core import runner, sessions, wake  # noqa: E402
from relic_core.context import render  # noqa: E402
from relic_core.store import HUMAN, Store  # noqa: E402

LEAD = "lead-session"
AGY = "antigravity:2a84dff7-c2d8-4207-9f01-971db73fe376"


class SelfJoined(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.saved = dict(os.environ)
        self.codex, self.claude = Path(self.tmp.name) / "codex", Path(self.tmp.name) / "claude"
        os.environ.update(RELIC_HOME=str(Path(self.tmp.name) / "relic"), CODEX_HOME=str(self.codex),
                          CLAUDE_CONFIG_DIR=str(self.claude), RELIC_GEMINI_DIR=str(Path(self.tmp.name) / ".gemini"),
                          RELIC_LANG="en-US")
        self.store = Store()
        self.oid = self.store.create(LEAD, "Learning", "find out", "lead")["id"]
        self.settle, wake.SETTLE = wake.SETTLE, 0
        self.started = []

    def tearDown(self):
        wake.SETTLE = self.settle
        os.environ.clear()
        os.environ.update(self.saved)
        self.tmp.cleanup()

    def codex_chat(self, thread, originator, cwd="C:\\work"):
        folder = self.codex / "sessions" / "2026" / "12" / "12"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / ("rollout-2026-12-12T19-38-28-%s.jsonl" % thread)).write_text(json.dumps(
            {"type": "session_meta", "payload": {"id": thread, "originator": originator, "source": "vscode",
                                                 "cwd": cwd}}) + "\n" + '{"type": "turn_context"}\n', encoding="utf-8")
        return "codex:" + thread

    def claude_session(self, session, *entrypoints):
        folder = self.claude / "projects" / "C--work"
        folder.mkdir(parents=True, exist_ok=True)
        lines = [{"type": "user", "entrypoint": e, "cwd": "C:\\work", "message": {"content": "hi"}} for e in entrypoints]
        (folder / (session + ".jsonl")).write_text("\n".join(map(json.dumps, lines)) + "\n", encoding="utf-8")
        return session

    def seat(self, member, org=None):
        return self.store.get(org or self.oid)["members"][member]

    def wakeable(self, member, org=None):
        org = self.store.get(org or self.oid)
        return wake.wakeable(org["members"][member], self.store.seat_config(org["id"], member, org))

    def dispatch(self, org=None):
        return wake.dispatch(self.store, org or self.oid, start=lambda o, m, *a, **k: self.started.append(m),
                             age=lambda seat: None, retry=lambda o, delay: None)

    # ------------------------------------------------------------------ how its turns start
    def test_an_antigravity_conversation_that_joins_by_itself_is_woken(self):
        self.store.join(AGY, self.oid, "hajimi", "takes the project over")
        self.assertEqual(self.seat("hajimi")["config"], runner.default_config("antigravity"))
        self.assertEqual(self.store.events(self.oid, ["member.configured"])[-1]["body"],
                         {"harness": "antigravity", "surface": "app", "model": ""})
        self.assertNotIn("not_woken", self.store.send(LEAD, ["hajimi"], "Can you explain line 2727?"))
        self.assertEqual(self.dispatch(), ["hajimi"])

    def test_one_that_joined_under_an_older_relic_is_woken_too(self):
        self.store.join(AGY, self.oid, "hajimi")
        self.store.set_config(self.oid, "hajimi", {})  # what an older Relic left
        self.assertEqual(self.store.seat_config(self.oid, "hajimi"), runner.default_config("antigravity"))
        self.store.send(LEAD, ["hajimi"], "Are you there?")
        self.assertEqual(self.dispatch(), ["hajimi"])
        org = self.store.get(self.oid)  # the Overview says the same
        self.assertEqual(overview._configs([org], {})[(self.oid, "hajimi")], runner.default_config("antigravity"))

    def test_the_first_message_looks_where_an_older_seats_session_runs(self):
        for member, actor, write in (("cody", "codex:01a2-old", lambda: self.codex_chat("01a2-old", "Codex Desktop")),
                                     ("ana", "sess-old", lambda: self.claude_session("sess-old", "claude-desktop"))):
            self.store.join(actor, self.oid, member)  # nothing said where it runs, as under an older Relic
            self.assertNotIn("config", self.seat(member))
            write()
        result = self.store.send(LEAD, ["cody"], "Please end keep-going.")
        self.assertEqual(self.seat("cody")["config"]["surface"], "gui")
        self.store.send_from_human(self.oid, ["ana"], "Please look at this.")
        self.assertEqual(self.seat("ana")["config"]["surface"], "gui")
        if sys.platform != "darwin":
            self.assertNotIn("not_woken", result)
            self.assertEqual(sorted(self.dispatch()), ["ana", "cody"])

    def test_chats_of_the_desktop_apps_are_woken_there(self):
        self.store.join(self.codex_chat("01a26d0d", "Codex Desktop"), self.oid, "liaison")
        self.assertEqual(self.seat("liaison")["config"],
                         dict(runner.default_config("codex"), surface="gui", folder="C:\\work"))
        self.store.join(self.claude_session("sess-desk", "claude-desktop"), self.oid, "ana")
        self.assertEqual(self.seat("ana")["config"],
                         dict(runner.default_config("claude-code"), surface="gui", folder="C:\\work"))
        for member in ("liaison", "ana"):
            self.assertEqual(self.wakeable(member), sys.platform != "darwin")  # a Mac proves its desktop route first

    def test_terminals_subagents_and_sessions_nobody_knows_are_not(self):
        for actor, member in ((self.codex_chat("01a2-cli", "codex_cli_rs"), "codex-cli"),
                              (self.codex_chat("01a2-ide", "codex_vscode"), "codex-ide"),
                              (self.codex_chat("01a2-sub", "Codex Desktop") + "/01a2-child", "codex-sub"),
                              (self.claude_session("sess-cli", "cli"), "claude-cli"),
                              (self.claude_session("sess-sdk", "sdk-cli"), "claude-sdk"),
                              ("sess-desk/agent1", "claude-sub"), ("codex:gone", "codex-gone"), ("sess-gone", "gone"),
                              ("kimi:s1", "kimi"), ("claude-chat:desktop", "chat")):
            self.store.join(actor, self.oid, member)
            self.assertNotIn("config", self.seat(member), member)
            self.assertFalse(self.wakeable(member), member)

    def test_a_claude_session_counts_for_the_app_it_ran_in_last(self):
        self.assertEqual(sessions.start_config(self.claude_session("moved", "cli", "claude-desktop"))["surface"], "gui")
        self.assertIsNone(sessions.start_config(self.claude_session("back", "claude-desktop", "cli")))
        path = self.claude / "projects" / "C--work" / "moved.jsonl"
        with path.open("a", encoding="utf-8") as f:  # one long entry fills the end of the transcript
            f.write(json.dumps({"type": "user", "toolUseResult": "x" * 400000}) + "\n")
        self.assertEqual(sessions.start_config("moved")["surface"], "gui")

    def test_what_the_person_set_stays(self):
        cli = dict(runner.default_config("codex"), model="gpt-6.1-sol")
        self.store.add_seat(self.oid, "cody", "ui", cli)
        self.store.join(self.codex_chat("01a2-desk", "Codex Desktop"), self.oid, "cody")
        self.assertEqual(self.seat("cody")["config"], cli)
        # settings for another harness start nothing in the session that has the seat now
        self.store.join(AGY, self.oid, "cody")
        self.assertEqual(self.seat("cody")["config"], runner.default_config("antigravity"))
        # a model chosen on the card of a seat that has no harness yet is kept
        self.store.add_seat(self.oid, "ana", "api", {"model": "opus"})
        self.store.join(self.claude_session("sess-ana", "claude-desktop"), self.oid, "ana")
        self.assertEqual((self.seat("ana")["config"]["surface"], self.seat("ana")["config"]["model"]), ("gui", "opus"))

    def test_a_second_seat_starts_like_the_first(self):
        self.store.join(AGY, self.oid, "hajimi")
        other = self.store.create("other-session", "Research", "", "head")["id"]
        self.store.join(AGY, other, "hajimi")
        self.assertNotIn("config", self.seat("hajimi", other))
        self.assertTrue(self.wakeable("hajimi", other))

    # ------------------------------------------------------------------ the sender learns that nobody is woken
    def test_the_sender_learns_that_auto_wake_is_off_there_and_why(self):
        self.store.join(AGY, self.oid, "hajimi")
        reason = "stopped at the explicit request of the person to conserve Codex quota; manual resume only."
        self.store.set_auto_wake(self.oid, False, reason=reason)
        at = self.store.events(self.oid, ["organization.auto_wake"])[-1]["at"]
        result = self.store.send(LEAD, ["hajimi"], "Can you explain line 2727?")
        self.assertIn("hajimi: auto-wake is off in Learning since %s (reason given: %s)" % (at, reason),
                      result["not_woken"])
        self.assertEqual(self.dispatch(), [])
        os.environ["RELIC_LANG"] = "zh-CN"
        self.assertIn("hajimi：「Learning」的自动唤醒关着，从 %s 起（当时写的原因：%s）" % (at, reason),
                      self.store.send(LEAD, ["hajimi"], "还在吗？")["not_woken"])
        os.environ["RELIC_LANG"] = "en-US"
        self.assertNotIn("not_woken", self.store.send(LEAD, [HUMAN], "A report."))  # the person is never woken
        context = render(self.store, self.store.get(self.oid), "hajimi")
        self.assertIn("Auto-wake is off in this organization since %s (reason given: %s)" % (at, reason), context)
        self.assertNotIn("Auto-wake is on", context)
        self.store.set_auto_wake(self.oid, True)
        self.assertNotIn("not_woken", self.store.send(LEAD, ["hajimi"], "And line 1107?"))
        self.assertIn("Auto-wake is on", render(self.store, self.store.get(self.oid), "hajimi"))

    def test_a_pause_of_a_member_is_told_once(self):
        self.store.join(AGY, self.oid, "hajimi")
        self.store.set_auto_wake(self.oid, False, reason="the person is gaming", until="6h", by=self.oid + "/lead")
        self.assertIn("(reason given: the person is gaming)", self.store.send(LEAD, ["hajimi"], "Hello?")["not_woken"])
        context = render(self.store, self.store.get(self.oid), "hajimi")
        self.assertIn("Auto-wake in this organization is paused by %s/lead" % self.oid, context)
        self.assertNotIn("Auto-wake is off in this organization", context)

    def test_the_sender_learns_why_one_of_several_is_not_woken(self):
        self.store.join(AGY, self.oid, "hajimi")
        self.store.join("codex:gone", self.oid, "cody")
        self.store.join("sess-gone", self.oid, "ana")
        self.store.join("codex:th-1/th-2", self.oid, "sub")
        self.store.add_seat(self.oid, "later", "")
        note = self.store.send(LEAD, ["all"], "The plan for today.")["not_woken"]
        self.assertIn("cody, ana: its session is not in a desktop app Relic can reach", note)
        self.assertIn("sub: a subagent; only the session that started it gives it turns", note)
        self.assertIn("later: no session sits in this seat yet", note)
        self.assertNotIn("hajimi", note)
        self.store.set_seat_auto_wake(self.oid, "hajimi", False, reason="stopped by the person in the Relic window")
        self.assertIn("hajimi: its auto-wake is off since", self.store.send(LEAD, ["hajimi"], "Hello?")["not_woken"])
        self.assertIn("Your own seat's auto-wake is off since", render(self.store, self.store.get(self.oid), "hajimi"))

    def test_a_message_to_another_organization_says_it_too(self):
        below = self.store.create("below-session", "Below", "", "head")["id"]
        self.store.set_parent(below, self.oid)
        self.store.join(AGY, below, "hajimi")
        self.assertNotIn("not_woken", self.store.send(LEAD, ["hajimi"], "Hello", org=below))
        self.store.set_auto_wake(below, False)
        note = self.store.send(LEAD, ["hajimi"], "Hello", org=below)["not_woken"]
        self.assertIn("hajimi: auto-wake is off in Below since", note)
        self.assertNotIn("reason given", note)  # the person's switch in the App gives none

    def test_the_last_turn_of_an_exchange_says_only_that_it_wakes_nobody(self):
        self.store.join(AGY, self.oid, "hajimi")
        self.store.join("sess-gone", self.oid, "ana")
        runner.write_state(self.oid, "hajimi", {"status": "running", "started": time.time(), "pid": os.getpid(),
                                                "wake_hop": wake.MAX_HOPS})
        result = self.store.send(AGY, ["ana"], "Step 7 is yours.")
        self.assertIn("wakes nobody", result["wakes_nobody"])
        self.assertNotIn("not_woken", result)


if __name__ == "__main__":
    unittest.main()
