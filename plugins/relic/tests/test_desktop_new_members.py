"""New Claude Code and Codex members start in the desktop app wherever Relic can start them there (2026-12-14, the
person: a user could not find members started on the command line in Claude or Codex); existing seats keep theirs.
A new Claude Desktop session starts on the CLI, titled with the seat's address, and the app takes it over through
claude://resume; a Desktop process the app has not started yet (a spare) is started through a member's live Desktop
session before a wake-up goes into its inbox. Synthetic records only: no live session, model or app is touched."""
import importlib.util
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import web  # noqa: E402
from relic_core import claude_desktop as gui, platform_support, runner, template, wake  # noqa: E402
from relic_core.store import Store  # noqa: E402


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


relic_run = load("relic_run_new_members_test", "scripts/relic_run.py")
relic_template = load("relic_template_new_members_test", "scripts/relic_template.py")

SID = "84323307-9ad6-482c-8e7b-11b2ced373a9"
GOLDBACH = ROOT / "templates" / "goldbach-campaign"


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        env = mock.patch.dict(os.environ, {"RELIC_HOME": str(Path(self.tmp.name) / "relic")})
        env.start()
        self.addCleanup(env.stop)
        self.store = Store()
        self.oid = self.store.create("lead", "Desk", "desktop members", "lead")["id"]


class WhereNewMembersRun(Base):
    def test_the_desktop_app_only_where_relic_can_start_and_wake_members_there(self):
        wakes = {"claude_desktop_wake": True, "codex_desktop_wake": True}
        with mock.patch.object(platform_support, "desktop_app_installed", return_value=True):
            self.assertEqual(platform_support.new_member_surface("claude-code", wakes), "gui")
            self.assertEqual(platform_support.new_member_surface("codex", wakes), "gui")
            self.assertEqual(platform_support.new_member_surface("antigravity", wakes), "cli")
            self.assertEqual(platform_support.new_member_surface("codex", dict(wakes, codex_desktop_wake=False)), "cli")
        with mock.patch.object(platform_support, "desktop_app_installed", return_value=False):  # the app is not there
            self.assertEqual(platform_support.new_member_surface("claude-code", wakes), "cli")
        with mock.patch.object(platform_support, "gui_bootstrap", return_value=False):  # macOS: no new desktop members
            self.assertFalse(platform_support.desktop_app_installed("claude-code"))
        self.assertEqual(set(platform_support.new_member_surfaces(wakes)), {"claude-code", "codex"})
        # can_auto_deliver asks capabilities on every wake-up: no registry or folder reads there
        with mock.patch.object(platform_support, "_desktop_app_installed",
                               side_effect=AssertionError("not on the hot path")):
            self.assertNotIn("new_member_surface", platform_support.capabilities())
            platform_support.can_auto_deliver("codex", "gui")

    def test_add_member_defaults_to_the_desktop_app_and_keeps_what_the_person_or_the_seat_chose(self):
        app = web.App(store=self.store)
        with mock.patch.object(platform_support, "new_member_surface", return_value="gui"):
            self.assertEqual(app.add_seat(self.oid, {"name": "ana", "harness": "claude-code"})["config"]["surface"],
                             "gui")
            self.assertEqual(app.add_seat(self.oid, {"name": "bob", "harness": "codex", "surface": "cli"})
                             ["config"]["surface"], "cli")
            # an edit that names no surface keeps the seat's own, even where new members go to the desktop app
            self.assertEqual(app.add_seat(self.oid, {"name": "bob", "harness": "codex", "edit": True})
                             ["config"]["surface"], "cli")
        with mock.patch.object(platform_support, "new_member_surface", return_value="cli"):
            self.assertEqual(app.add_seat(self.oid, {"name": "cara", "harness": "codex"})["config"]["surface"], "cli")
        # a seat with no configuration (from a template, say) is never switched by runner.default_config
        self.assertEqual(runner.default_config("claude-code")["surface"], "cli")

    def test_a_template_gives_its_session_seats_the_default_and_its_call_seats_no_session(self):
        answers = json.loads((GOLDBACH / "examples" / "offline" / "answers.json").read_text(encoding="utf-8"))
        answers["workspace"] = str(Path(self.tmp.name) / "ws")
        with mock.patch.object(platform_support, "new_member_surface", return_value="gui"), \
                mock.patch("relic_core.runner.start_turn") as turn:
            made = template.import_template(self.store, GOLDBACH, answers)
        turn.assert_not_called()  # import still starts nothing
        org = self.store.get(made["org_id"])
        modes = {s["member"]: s["mode"] for s in made["seats"]}
        for member, seat in org["members"].items():
            config = seat.get("config")
            if modes[member] == "calls":
                self.assertIsNone(config, member)
            else:
                self.assertEqual(config["surface"], "gui")
                self.assertEqual(config["folder"], str(Path(self.tmp.name) / "ws" / member))
        self.assertIn("session", modes.values())
        self.assertIn("relic_template.py start", made["next"])


class StartingThem(Base):
    def setUp(self):
        super().setUp()
        self.config = dict(runner.default_config("claude-code"), surface="gui")
        self.store.add_seat(self.oid, "ana", "writer", self.config)

    def test_a_new_claude_desktop_session_starts_where_relic_can_hand_it_to_the_app(self):
        started = SimpleNamespace(pid=4242)
        with mock.patch.object(platform_support, "gui_bootstrap", return_value=True), \
                mock.patch.object(platform_support, "can_auto_deliver", return_value=True), \
                mock.patch.object(runner.subprocess, "Popen", return_value=started) as popen:
            runner.start_turn(self.oid, "ana", "intro", new_session=True, open_after=True)
        args = popen.call_args[0][0]
        self.assertIn("--new", args)
        self.assertIn("--open", args)
        runner.write_state(self.oid, "ana", {"status": "done"})
        with mock.patch.object(platform_support, "gui_bootstrap", return_value=False), \
                mock.patch.object(runner.subprocess, "Popen") as popen:
            with self.assertRaisesRegex(RuntimeError, "bootstrap"):
                runner.start_turn(self.oid, "ana", "intro", new_session=True)
            with self.assertRaisesRegex(RuntimeError, "existing main Desktop seat"):  # a wake needs its session
                runner.start_turn(self.oid, "ana", "task")
            popen.assert_not_called()

    def test_opening_a_claude_desktop_session_needs_no_cli(self):
        with mock.patch.object(runner, "find_claude", side_effect=AssertionError("no CLI for the desktop app")):
            self.assertEqual(runner.open_command(self.config, SID, "claude-code", self.tmp.name),
                             ["claude-url", "claude://resume?session=" + SID])
            with mock.patch.object(platform_support, "open_external") as opened:
                shown = runner.open_session(self.config, SID, "claude-code", self.tmp.name)
        opened.assert_called_once_with("claude://resume?session=" + SID)
        self.assertEqual(shown["status"], "launch_requested")

    def run_new(self, cli, live, turn=None):
        def run_claude(store, org, member, config, prompt, new, cwd, name=None):
            self.names.append(name)
            store.join(SID, org["id"], member)
            return cli
        self.names, clock = [], [0.0]

        def sleep(seconds):
            clock[0] += seconds
        turns = {"side_effect": turn} if isinstance(turn, list) else {"return_value": turn}
        with mock.patch.object(relic_run, "run_claude", side_effect=run_claude), \
                mock.patch.object(runner, "open_session") as opened, \
                mock.patch.object(gui, "live_session", side_effect=live), \
                mock.patch.object(gui, "run_turn", **turns) as run_turn:
            result = relic_run.run_desktop_new(self.store, self.store.get(self.oid), "ana", self.config, "intro",
                                               True, self.tmp.name, sleep=sleep, clock=lambda: clock[0])
        return result, opened, run_turn

    def test_the_cli_turn_names_the_session_with_the_seat_address_and_main_hands_it_over(self):
        result, opened, run_turn = self.run_new((SID, "I see the organization.", False, None), live=[])
        self.assertEqual(result, (SID, "I see the organization.", False, None))
        self.assertEqual(self.names, ["Desk · ana"])  # the Desktop title wake-ups find it by
        opened.assert_not_called()
        run_turn.assert_not_called()

    def test_when_the_cli_turn_fails_the_app_takes_the_session_and_the_turn_goes_there(self):
        live = [None, None, {"pid": 1, "sessionId": SID}]
        result, opened, run_turn = self.run_new((SID, "API Error: 403", True, None), live=live,
                                                turn=(SID, "seated", False, None))
        self.assertEqual(result, (SID, "seated", False, None))
        opened.assert_called_once_with(self.config, SID, "claude-code", self.tmp.name)
        args = run_turn.call_args[0]
        self.assertEqual((args[2], args[4], args[5]), ("ana", "intro", False))  # a turn of the existing session
        self.assertEqual(args[1]["members"]["ana"]["carrier"], SID)
        with self.assertRaisesRegex(RuntimeError, "did not take the new session over"):
            self.run_new((SID, "API Error: 403", True, None), live=lambda *_: None)
        # the member session that would start it is in a turn (nothing was sent): asked again a little later
        busy = gui.TransportError("unavailable", "the Desktop session that would start it is in a turn")
        busy.busy = True
        result, _, run_turn = self.run_new((SID, "API Error: 403", True, None), live=lambda *_: {"pid": 1},
                                           turn=[busy, (SID, "seated", False, None)])
        self.assertEqual((result[1], run_turn.call_count), ("seated", 2))
        unknown = gui.TransportError("unknown", "may have been sent", True)
        with self.assertRaises(gui.TransportError):  # possibly delivered: never sent twice
            self.run_new((SID, "API Error: 403", True, None), live=lambda *_: {"pid": 1}, turn=[unknown])

    def main(self, member, new, run):
        prompt = Path(self.tmp.name) / "prompt.txt"
        prompt.write_text("intro", encoding="utf-8")
        args = ["relic_run.py", "--org", self.oid, "--member", member, "--prompt-file", str(prompt), "--open"]
        if new:
            args.append("--new")
        with mock.patch.object(sys, "argv", args), mock.patch.object(runner, "workspace", return_value=self.tmp.name), \
                mock.patch.object(relic_run, "sys", SimpleNamespace(platform="win32")), \
                mock.patch.object(relic_run, "run_codex", side_effect=run), \
                mock.patch.object(relic_run, "run_desktop_new", side_effect=run), \
                mock.patch.object(gui, "run_turn", side_effect=run), \
                mock.patch.object(runner, "open_session") as opened, \
                mock.patch.object(wake, "dispatch"), mock.patch.object(wake, "finish"):
            relic_run.main()
        return runner.run_state(self.oid, member), opened

    def test_a_new_desktop_session_is_handed_to_its_app_and_a_wake_never_opens_anything(self):
        self.store.add_seat(self.oid, "cody", "", dict(runner.default_config("codex"), surface="gui"))
        state, opened = self.main("cody", True, lambda *a: ("codex:thread-1", "seated", False, None))
        self.assertEqual(state["status"], "done")
        opened.assert_called_once_with(mock.ANY, "thread-1", "codex", self.tmp.name)
        state, opened = self.main("ana", True, lambda *a: (SID, "seated", False, None))
        opened.assert_called_once_with(mock.ANY, SID, "claude-code", self.tmp.name)
        state, opened = self.main("ana", False, lambda *a: (SID, "done", False, None))
        opened.assert_not_called()
        state, opened = self.main("ana", True, lambda *a: (SID, "failed", True, None))
        opened.assert_not_called()  # nothing to show the person but the failure


class TheAppsSpare(unittest.TestCase):
    """A Desktop process the app holds for a session it has not started (registry "spare") queues its inbox and starts
    no turn: a member's live Desktop session starts it through the app first."""

    def test_a_spare_is_started_through_the_relay_and_never_written_to_first(self):
        request = {"carrier": SID, "expected": "Desk · ana", "org_id": "org_x", "member": "ana", "nonce": "n"}
        spare = {"pid": 7, "sessionId": SID, "name": "Desk · ana", "status": "idle", "spare": True,
                 "entrypoint": "claude-desktop", "messagingSocketPath": "\\\\.\\pipe\\x"}
        writer = mock.Mock()
        with mock.patch.object(gui, "live_session", return_value=spare):
            with self.assertRaises(gui.TransportError) as caught:
                gui.inbox_route(request, {}, Path("."), writer=writer)
        self.assertTrue(getattr(caught.exception, "absent", False))  # deliver() goes to relay_route
        writer.assert_not_called()
        self.assertTrue(gui.not_started(spare))
        self.assertFalse(gui.not_started(dict(spare, spare=None)))  # cleared at its first turn
        self.assertFalse(gui.not_started(dict(spare, entrypoint="sdk-cli")))

    def test_the_relay_waits_until_the_app_has_started_it_and_never_asks_a_spare_to_relay(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = mock.patch.dict(os.environ, {"RELIC_HOME": str(Path(tmp.name) / "relic")})
        env.start()
        self.addCleanup(env.stop)
        store = Store()
        oid = store.create("lead-session", "Desk", "desktop members", "lead")["id"]
        store.add_seat(oid, "ana")
        request = {"carrier": SID, "expected": "Desk · ana", "org_id": oid, "member": "ana", "nonce": "n",
                   "created": time.time(), "prompt": "task"}
        relay = {"pid": 8, "sessionId": "lead-session", "name": "Desk · lead", "status": "idle",
                 "entrypoint": "claude-desktop", "messagingSocketPath": "\\\\.\\pipe\\y", "updatedAt": 2}
        spare_relay = dict(relay, sessionId="other", spare=True)
        store.join("other", oid, "bob")
        with mock.patch.object(gui, "peer_token", return_value="0" * 32):
            self.assertEqual(gui.relay_session(store, request, [spare_relay, relay])["sessionId"], "lead-session")
            self.assertIsNone(gui.relay_session(store, request, [spare_relay]))
        seat = {"pid": 7, "sessionId": SID, "name": "Desk · ana", "status": "idle", "entrypoint": "claude-desktop",
                "messagingSocketPath": "\\\\.\\pipe\\x"}
        states = [dict(seat, spare=True)] * 3 + [dict(seat, status="busy")] + [seat] * 10
        clock = [0.0]
        sent = []
        with mock.patch.object(gui, "live_records", return_value=[relay]), \
                mock.patch.object(gui, "peer_token", return_value="0" * 32), \
                mock.patch.object(gui, "send_user", side_effect=lambda record, *a, **k: sent.append(record["pid"])), \
                mock.patch.object(gui, "live_session", side_effect=states), \
                mock.patch.object(gui, "inbox_route", return_value="sent") as inbox:
            folder = Path(tmp.name) / "req"
            folder.mkdir()
            outcome = gui.relay_route(store, request, {}, folder, sleep=lambda s: clock.__setitem__(0, clock[0] + s),
                                      clock=lambda: clock[0])
        self.assertEqual(outcome, "sent")
        self.assertEqual(sent, [8])  # only the relay was asked; the wake-up went through inbox_route afterwards
        inbox.assert_called_once()
        self.assertGreaterEqual(clock[0], gui.RELAY_SETTLE + 3 * gui.RELAY_POLL)  # not while it was a spare


class TemplateStart(Base):
    def test_start_opens_the_session_seats_and_leaves_call_seats_and_seated_ones(self):
        answers = json.loads((GOLDBACH / "examples" / "offline" / "answers.json").read_text(encoding="utf-8"))
        answers["workspace"] = str(Path(self.tmp.name) / "ws")
        with mock.patch.object(platform_support, "new_member_surface", return_value="gui"):
            made = template.import_template(self.store, GOLDBACH, answers)
        oid = made["org_id"]
        sessions = sorted(s["member"] for s in made["seats"] if s["mode"] == "session")
        with mock.patch.object(runner, "start_turn") as turn, mock.patch("builtins.print"):
            self.assertEqual(relic_template.main(["start", "--org", oid, "--json"]), 0)
        self.assertEqual(sorted(c[0][1] for c in turn.call_args_list), sessions)
        for call in turn.call_args_list:
            self.assertEqual(call[1], {"new_session": True, "open_after": True})
        self.store.join("s-1", oid, sessions[0])
        with mock.patch.object(runner, "start_turn") as turn, mock.patch("builtins.print"):
            relic_template.main(["start", "--org", oid, "--member", sessions[0]])
            turn.assert_not_called()  # it has a session
            relic_template.main(["start", "--org", oid, "--member", sessions[0], "--new"])
            turn.assert_called_once()


if __name__ == "__main__":
    unittest.main()
