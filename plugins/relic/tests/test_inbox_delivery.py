"""A Claude Desktop seat is woken through its live session's own inbox (no CLI login, no model call); the CLI router
is only the fallback when no live session can be reached."""
import hashlib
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
sys.path.insert(0, str(ROOT / "hooks"))

import relic_hook  # noqa: E402
from relic_core import claude_desktop as gui, desktop, monitor, runner, wake
from relic_core.store import Store

NAME = "SCOPE development and pilot 2026-10-19 · claude-reviewer"
SID = "99bb1e11-21c6-437f-9933-f07432b1a7f7"
PIPE = "\\\\.\\pipe\\LOCAL\\cc-msg-1a2B3c"
RELAY_PIPE = "\\\\.\\pipe\\LOCAL\\cc-msg-relay"
TOKEN = "0123456789abcdef0123456789abcdef"


class InboxDelivery(unittest.TestCase):
    def setUp(self):
        native = mock.patch.object(gui, "sys", SimpleNamespace(platform="win32", executable=sys.executable))
        native.start()
        self.addCleanup(native.stop)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.config_dir = Path(self.tmp.name) / "claude-config"
        (self.config_dir / "sessions").mkdir(parents=True)
        env = mock.patch.dict(os.environ, {"RELIC_HOME": str(Path(self.tmp.name) / "relic"),
                                           "CLAUDE_CONFIG_DIR": str(self.config_dir),
                                           "CLAUDE_CODE_ENTRYPOINT": "claude-desktop"})
        env.start()
        self.addCleanup(env.stop)
        self.store = Store()
        self.oid = self.store.create("lead", "SCOPE development and pilot 2026-10-19", "transport", "lead")["id"]
        self.config = dict(runner.default_config("claude-code"), surface="gui", model="sonnet", effort="high")
        self.store.add_seat(self.oid, "claude-reviewer", config=self.config)
        self.store.join(SID, self.oid, "claude-reviewer")
        self.org = self.store.get(self.oid)
        self.folder = Path(self.tmp.name) / "request"
        self.folder.mkdir()
        self.request = {"org_id": self.oid, "member": "claude-reviewer", "carrier": SID, "expected": NAME,
                        "nonce": "abc123", "prompt": "Exact\n payload 中文", "created": time.time()}
        self.writes = []

    def register(self, pid=None, session=SID, name=NAME, pipe=PIPE, key=True, token=TOKEN, **extra):
        pid = os.getpid() if pid is None else pid
        record = {"pid": pid, "sessionId": session, "name": name, "messagingSocketPath": pipe, "kind": "interactive"}
        record.update(extra)
        (self.config_dir / "sessions" / ("%d.json" % pid)).write_text(json.dumps(record), encoding="utf-8")
        if key:
            (self.config_dir / "sessions" / gui.key_name(pid, pipe)).write_text(
                json.dumps({"peerToken": token, "procStart": "x", "pidDomain": "win"}), encoding="utf-8")
        return record

    def writer(self, socket_path, data):
        self.writes.append((socket_path, data))

    def frames(self):
        self.assertEqual(len(self.writes), 1)
        path, data = self.writes[0]
        return path, [json.loads(line) for line in data.decode("utf-8").splitlines()]

    def test_peer_key_name_follows_the_canonical_pipe_path(self):
        canonical = "\\\\.\\pipe\\local\\cc-msg-1a2b3c"
        expected = "7.%s.key" % hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        self.assertEqual(gui.key_name(7, PIPE), expected)
        self.assertEqual(gui.key_name(7, "//?/pipe/local/CC-MSG-1A2B3C"), expected)
        self.assertNotEqual(gui.key_name(8, PIPE), expected)

    def test_one_auth_line_then_the_exact_request_as_a_user_message(self):
        self.register()
        self.assertEqual(gui.inbox_route(self.request, self.config, self.folder, writer=self.writer), "sent")
        path, frames = self.frames()
        self.assertEqual(path, PIPE)
        self.assertEqual(frames[0], {"type": "auth", "token": TOKEN})
        self.assertEqual(frames[1], {"type": "user", "message": {"role": "user", "content": gui.payload(self.request)}})
        self.assertIn(gui.marker(self.request), frames[1]["message"]["content"])
        delivery = gui._read(self.folder / "delivery.json")
        self.assertEqual((delivery["outcome"], delivery["via"], delivery["pid"]), ("sent", "inbox", os.getpid()))

    def test_session_found_by_its_title_when_its_id_changed(self):
        self.register(session="another-session-id")
        self.assertEqual(gui.inbox_route(self.request, self.config, self.folder, writer=self.writer), "sent")
        self.assertEqual(self.frames()[1][0]["token"], TOKEN)

    def test_the_only_key_of_the_process_is_used_when_the_path_hash_differs(self):
        record = self.register(key=False)
        (self.config_dir / "sessions" / ("%d.%s.key" % (record["pid"], "f" * 64))).write_text(
            json.dumps({"peerToken": TOKEN}), encoding="utf-8")
        self.assertEqual(gui.inbox_route(self.request, self.config, self.folder, writer=self.writer), "sent")

    def test_nothing_is_sent_without_one_live_session_and_its_key(self):
        cases = {
            "no session": lambda: None,
            "dead process": lambda: self.register(pid=2 ** 22 + 7),
            "no key": lambda: self.register(key=False),
            "malformed key": lambda: self.register(token="not-a-token"),
            "two sessions with the title": lambda: (self.register(session="a"),
                                                    self.register(pid=os.getppid(), session="b")),
        }
        for label, arrange in cases.items():
            with self.subTest(label):
                for path in (self.config_dir / "sessions").iterdir():
                    path.unlink()
                arrange()
                with self.assertRaises(gui.TransportError) as caught:
                    gui.inbox_route(self.request, self.config, self.folder, writer=self.writer)
                self.assertEqual(caught.exception.outcome, "unavailable")
                self.assertFalse(caught.exception.possible)
                self.assertEqual(self.writes, [])

    def test_a_busy_session_waits_without_interjecting_or_the_cli_router(self):
        record = self.register()
        record["status"] = "busy"
        (self.config_dir / "sessions" / ("%d.json" % record["pid"])).write_text(json.dumps(record), encoding="utf-8")
        route = mock.Mock()
        with mock.patch.object(gui, "write_inbox", self.writer), mock.patch.object(gui, "route", route),                 self.assertRaises(gui.TransportError) as caught:
            gui.run_turn(self.store, self.org, "claude-reviewer", self.config, "do exact task", False, self.tmp.name,
                         timeout=0)
        self.assertEqual(caught.exception.outcome, "unavailable")
        self.assertTrue(wake.no_turn(caught.exception))  # the wake-up waits a gap and tries again, quietly
        route.assert_not_called()
        self.assertEqual(self.writes, [])
        self.assertEqual(gui.blocking(self.store, SID), [])  # nothing was sent: the session is not held
        record["status"] = "idle"
        (self.config_dir / "sessions" / ("%d.json" % record["pid"])).write_text(json.dumps(record), encoding="utf-8")
        with mock.patch.object(gui, "write_inbox", self.writer), self.assertRaises(gui.TransportError) as sent:
            gui.run_turn(self.store, self.org, "claude-reviewer", self.config, "do exact task", False, self.tmp.name,
                         timeout=0)
        self.assertEqual(sent.exception.outcome, "sent")
        self.assertEqual(len(self.writes), 1)

    def test_an_unreachable_inbox_falls_back_to_the_cli_router_once(self):
        route = mock.Mock(return_value="sent")
        with mock.patch.object(gui, "route", route):
            self.assertEqual(gui.deliver(self.request, self.config, self.folder), "sent")
        route.assert_called_once_with(self.request, self.config, self.folder)

    def test_both_routes_unavailable_says_why_for_each(self):
        route = mock.Mock(side_effect=gui.TransportError("unavailable", "the CLI is not signed in"))
        with mock.patch.object(gui, "route", route), self.assertRaises(gui.TransportError) as caught:
            gui.deliver(self.request, self.config, self.folder)
        self.assertEqual(caught.exception.outcome, "unavailable")
        self.assertIn("no live Claude Code session", str(caught.exception))
        self.assertIn("the CLI is not signed in", str(caught.exception))

    def test_a_write_that_may_have_reached_the_session_is_never_sent_again(self):
        self.register()
        failing = mock.Mock(side_effect=gui.TransportError("unknown", "broken pipe", True))
        route = mock.Mock()
        with mock.patch.object(gui, "write_inbox", failing), mock.patch.object(gui, "route", route):
            with self.assertRaises(gui.TransportError) as caught:
                gui.deliver(self.request, self.config, self.folder)
        self.assertEqual(caught.exception.outcome, "unknown")
        self.assertTrue(caught.exception.possible)
        route.assert_not_called()

    def test_an_inbox_that_is_gone_fails_at_once_and_a_busy_one_is_tried_again(self):
        sleeps = []
        with self.assertRaises(gui.TransportError) as caught:
            gui.write_inbox(str(Path(self.tmp.name) / "missing" / "socket"), b"x", attempts=3, sleep=sleeps.append)
        self.assertEqual(caught.exception.outcome, "unavailable")
        self.assertEqual(sleeps, [])

        class Busy(OSError):
            winerror = 231
        stream = mock.Mock(spec=["write", "close"])
        opened = mock.Mock(side_effect=[Busy("busy"), Busy("busy"), stream])
        with mock.patch.object(gui, "_open_inbox", opened):
            gui.write_inbox(PIPE, b"frames", attempts=3, sleep=sleeps.append)
        stream.write.assert_called_once_with(b"frames")
        stream.close.assert_called_once_with()
        self.assertEqual(len(sleeps), 2)
        with mock.patch.object(gui, "_open_inbox", mock.Mock(side_effect=Busy("busy"))),                 self.assertRaises(gui.TransportError) as caught:
            gui.write_inbox(PIPE, b"frames", attempts=2, sleep=sleeps.append)
        self.assertEqual(caught.exception.outcome, "unavailable")
        self.assertFalse(caught.exception.possible)

    def test_a_failed_write_may_have_delivered_and_still_closes_the_inbox(self):
        stream = mock.Mock(spec=["write", "close"])
        stream.write.side_effect = BrokenPipeError("gone")
        with mock.patch.object(gui, "_open_inbox", return_value=stream),                 self.assertRaises(gui.TransportError) as caught:
            gui.write_inbox(PIPE, b"frames")
        self.assertEqual(caught.exception.outcome, "unknown")
        self.assertTrue(caught.exception.possible)
        stream.close.assert_called_once_with()

    def test_a_test_run_never_reads_the_persons_own_registry(self):
        with mock.patch.dict(os.environ):
            os.environ.pop("CLAUDE_CONFIG_DIR")
            self.assertIsNone(gui.sessions_dir())
            with self.assertRaises(gui.TransportError) as caught:
                gui.inbox_route(self.request, self.config, self.folder, writer=self.writer)
            self.assertEqual(caught.exception.outcome, "unavailable")
            os.environ["CLAUDE_CONFIG_DIR"] = str(Path.home() / ".claude")
            self.assertIsNone(gui.sessions_dir())
        self.assertEqual(self.writes, [])

    def test_a_wake_goes_through_the_inbox_and_waits_for_the_sessions_stop(self):
        self.register()
        with mock.patch.object(gui, "write_inbox", self.writer), \
                mock.patch.object(gui, "route", side_effect=AssertionError("the CLI router must not run")):
            with self.assertRaises(gui.TransportError) as caught:
                gui.run_turn(self.store, self.org, "claude-reviewer", self.config, "do exact task", False,
                             self.tmp.name, timeout=0)
        # Delivered, but not complete until the session's own Stop receipt: never sent twice.
        self.assertEqual(caught.exception.outcome, "sent")
        self.assertTrue(caught.exception.possible)
        content = self.frames()[1][1]["message"]["content"]
        self.assertIn("do exact task", content)
        with self.assertRaises(gui.TransportError) as again:
            gui.run_turn(self.store, self.org, "claude-reviewer", self.config, "do exact task", False,
                         self.tmp.name, timeout=0)
        self.assertEqual(again.exception.outcome, "blocked")
        self.assertEqual(len(self.writes), 1)

    # ---- a seat whose session is not running: started through a live Desktop session of a member ----

    def relay(self, **extra):
        """The session 'lead' (it holds the organization's lead seat), live and idle in the Claude desktop app."""
        return self.register(pid=os.getppid(), session="lead", name="SCOPE · lead", pipe=RELAY_PIPE,
                             entrypoint="claude-desktop", status="idle", **extra)

    def test_a_session_that_is_not_running_is_started_by_a_members_desktop_session(self):
        self.relay()
        clock = [0.0]

        def sleep(seconds):
            clock[0] += seconds
            # As on 2026-12-28 (research-dev): the app has the seat's process up and idle at once, gives it the short
            # message 12 s later, and that turn takes a few seconds. The wake-up went in during the quiet before it.
            self.register(entrypoint="claude-desktop", status="busy" if 14 <= clock[0] < 20 else "idle")

        self.assertEqual(gui.relay_route(self.store, self.request, self.config, self.folder, writer=self.writer,
                                         sleep=sleep, clock=lambda: clock[0]), "sent")
        self.assertEqual([path for path, _ in self.writes], [RELAY_PIPE, PIPE])
        ask = json.loads(self.writes[0][1].decode("utf-8").splitlines()[1])["message"]["content"]
        self.assertIn('titled exactly "%s"' % NAME, ask)
        self.assertNotIn("session_id local_", ask)  # Relic never saw it running in the app: its title is all it has
        start = gui.start_text(self.request)
        self.assertIn(start, ask)
        self.assertIn("word for word", ask)
        self.assertIn(gui.gui_receipt.start_marker(self.request), start)  # its turn is seen by the session's hooks
        # it ends only a turn it started itself, never one already at work on the wake-up or anything else
        self.assertIn("If this message alone started this turn", start)
        self.assertIn("ignore this message and carry on", start)
        self.assertNotIn(gui.marker(self.request), ask)  # the wake-up itself never passes through another session
        self.assertTrue(monitor.automatic(ask) and monitor.automatic(start))  # nobody typed these
        frames = [json.loads(line) for line in self.writes[1][1].decode("utf-8").splitlines()]
        self.assertEqual(frames, [{"type": "auth", "token": TOKEN},
                                  {"type": "user", "message": {"role": "user", "content": gui.payload(self.request)}}])
        self.assertGreaterEqual(clock[0], 20 + gui.RELAY_SETTLE)  # only once the start turn had ended
        self.assertLess(clock[0], gui.RELAY_QUIET)
        self.assertEqual(gui._read(self.folder / "relay.json")["via"], "lead")
        self.assertEqual(gui._read(self.folder / "delivery.json")["outcome"], "sent")
        with self.store.db() as db:
            kinds = [row[0] for row in db.execute("SELECT kind FROM events WHERE member='claude-reviewer'")]
        self.assertIn("member.desktop_relayed", kinds)

    # ---- a seat's session titled otherwise (2026-12-20, research-dev): started by the app's own id for it ----

    def test_a_start_turn_seen_only_by_its_stop_and_one_never_seen_wait_less_and_more(self):
        self.relay()
        for case in ("stop", "nothing"):
            with self.subTest(case):
                self.writes.clear()
                clock = [0.0]
                (self.config_dir / "sessions" / ("%d.json" % os.getpid())).unlink(missing_ok=True)
                (self.folder / "start-ended.json").unlink(missing_ok=True)

                def sleep(seconds):
                    clock[0] += seconds
                    self.register(entrypoint="claude-desktop", status="idle")
                    if case == "stop" and clock[0] >= 14:  # a start turn shorter than one look: only its Stop shows
                        gui._write(self.folder / "start-ended.json", {"at": time.time()})

                self.assertEqual(gui.relay_route(self.store, self.request, self.config, self.folder,
                                                 writer=self.writer, sleep=sleep, clock=lambda: clock[0]), "sent")
                self.assertEqual([path for path, _ in self.writes], [RELAY_PIPE, PIPE])
                if case == "stop":
                    self.assertGreaterEqual(clock[0], 14 + gui.RELAY_SETTLE)
                    self.assertLess(clock[0], gui.RELAY_QUIET)
                else:  # the short message never came: the wake-up goes in after a quiet minute, and the session's
                    # own hooks would see it end no turn of the wake-up's if it came after all (start_text)
                    self.assertGreaterEqual(clock[0], gui.RELAY_QUIET)
                    self.assertLess(clock[0], gui.RELAY_WAIT)

    def test_a_running_desktop_session_keeps_the_apps_own_id_for_itself(self):
        self.register(name="Prototype the parser", entrypoint="claude-desktop", status="idle",
                      hostSessionId="local_reviewer")
        self.register(pid=os.getpid() + 1, session="cli-session", name="x", hostSessionId="local_cli")
        event = {"hook_event_name": "UserPromptSubmit", "session_id": SID, "prompt": "[Relic auto-wake] go on"}
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_ENTRYPOINT": "cli"}):
            relic_hook.respond(event, self.store)
        self.assertIsNone(self.store.desktop_host(SID))  # a CLI session has no id in the app
        relic_hook.respond(event, self.store)
        self.assertEqual(self.store.desktop_host(SID), "local_reviewer")
        self.assertIsNone(gui.note_own_host(self.store, "cli-session"))  # its record is not a Desktop session's
        self.assertIsNone(gui.note_own_host(self.store, "nobody"))
        self.store.note_desktop_hosts([(SID, "local_reviewer")])  # the same id again writes nothing new
        self.assertEqual(self.store.desktop_host(SID), "local_reviewer")

    def test_a_session_titled_otherwise_that_is_not_running_is_started_by_the_apps_id_for_it(self):
        self.register(name="Prototype the parser", entrypoint="claude-desktop", status="idle",
                      hostSessionId="local_reviewer")
        self.assertEqual(gui.note_own_host(self.store, SID), "local_reviewer")
        (self.config_dir / "sessions" / ("%d.json" % os.getpid())).unlink()  # then it stopped running
        self.relay(hostSessionId="local_lead")
        clock, started = [0.0], []

        def sleep(seconds):
            clock[0] += seconds
            if not started:  # the app starts it by that id, and it comes up still titled for its task
                started.append(self.register(name="Prototype the parser", entrypoint="claude-desktop",
                                             status="idle", hostSessionId="local_reviewer"))

        self.assertEqual(gui.relay_route(self.store, self.request, self.config, self.folder, writer=self.writer,
                                         sleep=sleep, clock=lambda: clock[0]), "sent")
        self.assertEqual([path for path, _ in self.writes], [RELAY_PIPE, PIPE])
        ask = json.loads(self.writes[0][1].decode("utf-8").splitlines()[1])["message"]["content"]
        self.assertIn("session_id local_reviewer", ask)
        self.assertIn('titled exactly "%s"' % NAME, ask)  # only if no session has that id
        self.assertIn(gui.start_text(self.request), ask)
        self.assertNotIn(gui.marker(self.request), ask)
        self.assertTrue(monitor.automatic(ask))
        self.assertEqual(gui._read(self.folder / "relay.json")["desktop_id"], "local_reviewer")
        self.assertEqual(gui._read(self.folder / "delivery.json")["outcome"], "sent")
        self.assertEqual(self.store.desktop_host("lead"), "local_lead")  # every seat's live session is kept on the way

    def test_who_starts_it_the_secretary_generals_session_first_never_a_chat_without_a_seat(self):
        cabinet_id = self.store.create("cab", "秘书处", "cabinet", "relic-head")["id"]
        self.store.set_cabinet(cabinet_id)
        self.store.add_seat(cabinet_id, "study-head")
        self.store.join("dept", cabinet_id, "study-head")  # a department head's own session, in the cabinet too
        phd_id = self.store.create("phd", "27Fall", "list", "claude")["id"]  # its leader sits in the cabinet ex officio
        self.store.add_seat(phd_id, "worker")
        self.store.join("member", phd_id, "worker")  # a member's session outside the cabinet
        self.store.create("pbz", "Mod", "mod", "claude")

        def record(pid, sid, updated, **extra):
            return dict({"pid": pid, "sessionId": sid, "name": sid, "messagingSocketPath": PIPE,
                         "entrypoint": "claude-desktop", "status": "idle", "updatedAt": updated}, **extra)
        chat = record(1, "chat", 9)                   # holds no seat: one of the person's own chats
        head = record(3, "cab", 1)                    # the secretary-general's session
        dept = record(8, "dept", 5)
        phd = record(2, "phd", 8)
        member = record(9, "member", 9)
        pbz = record(6, "pbz", 3)
        cli = record(4, "lead", 7, entrypoint="cli")  # a CLI session cannot start a Desktop one
        own = record(5, SID, 10)                      # the seat's own session never starts itself

        def pick(*records):
            return gui.relay_session(self.store, self.request, list(records))

        def waits(*records):
            with self.assertRaises(gui.TransportError) as caught:
                pick(*records)
            self.assertTrue(wake.no_turn(caught.exception))  # it waits quietly, as for a busy seat

        with mock.patch.object(gui, "peer_token", side_effect=lambda r: None if r["sessionId"] == "pbz" else TOKEN):
            self.assertIs(pick(chat, member, phd, dept, head, cli, own), head)
            self.assertIs(pick(chat, member, phd, dept, cli, own), phd)  # else the cabinet's most recently active
            self.assertIs(pick(member, dict(phd, updatedAt=1), dept), dept)
            self.assertIs(pick(chat, member, cli, own), member)  # no cabinet session is live: any member's
            self.assertIsNone(pick(chat, cli, own, pbz))  # pbz published no inbox key: it cannot be asked
            waits(member, phd, dept, dict(head, status="busy"))  # the secretary-general's is in a turn: wait for it
            with mock.patch.object(gui, "hold", side_effect=lambda store, sid, now=None: 60 if sid == "cab" else 0):
                waits(dept, head)  # it owes a Relic request its Stop: wait for that, too
            waits(chat, dict(member, status="busy"))
            waits(chat, dict(member, status="waiting"))  # its turn stopped on an approval: it cannot start one either
            # the preferred session has been in its turn for too long: an idle one of the next tier does it
            working = dict(head, status="busy")
            with mock.patch.object(gui, "waited", return_value=gui.RELAY_PATIENCE):
                self.assertIs(pick(chat, member, phd, dept, head), head)  # still the first choice while it is idle
                self.assertIs(pick(chat, member, phd, dept, working), phd)
                away = [dict(phd, status="busy"), dict(dept, status="waiting"), working]
                self.assertIs(pick(chat, member, *away), member)
                waits(chat, dict(member, status="busy"), *away)
                self.assertIsNone(pick(chat, cli, own, pbz))
            with mock.patch.object(gui, "waited", return_value=gui.RELAY_PATIENCE - 1):
                waits(chat, member, phd, dept, working)
        self.assertEqual(self.writes, [])

    def test_how_long_a_wake_up_has_waited_counts_from_its_first_message(self):
        self.assertEqual(gui.waited(self.store, self.request), 0)  # no run recorded
        org_id, member = self.request["org_id"], self.request["member"]
        older, first, second = (self.store.send("lead", [member], text)["message_id"] for text in ("a", "b", "c"))
        with self.store.db() as db:
            for at, mid in (("2026-12-20T20:00:00Z", older), ("2026-12-20T23:24:57Z", first),
                            ("2026-12-20T23:40:00Z", second)):
                db.execute("UPDATE messages SET at=? WHERE org_id=? AND id=?", (at, org_id, mid))
        gui.runner.write_state(org_id, member, {"status": "running", "wake_message_ids": [first, second]})
        self.assertEqual(gui.waited(self.store, self.request, now=1797809398), 301)
        self.assertEqual(gui.waited(self.store, self.request, now=0), 0)
        gui.runner.write_state(org_id, member, {"status": "running", "wake_message_ids": []})  # the person's own task
        self.assertEqual(gui.waited(self.store, self.request), 0)

    def test_only_a_seat_with_no_process_is_started_and_the_cli_router_stays_the_last_resort(self):
        relay = mock.Mock(return_value="sent")
        route = mock.Mock(side_effect=gui.TransportError("unavailable", "the CLI is not signed in"))
        with mock.patch.object(gui, "relay_route", relay), mock.patch.object(gui, "route", route):
            self.assertEqual(gui.deliver(self.request, self.config, self.folder, self.store), "sent")
            relay.assert_called_once_with(self.store, self.request, self.config, self.folder)
            route.assert_not_called()

            relay.side_effect = gui.TransportError("unavailable", "no live Claude Desktop session of a member")
            with self.assertRaises(gui.TransportError) as caught:
                gui.deliver(self.request, self.config, self.folder, self.store)
            for reason in ("no live Claude Code session", "no live Claude Desktop session of a member",
                           "the CLI is not signed in"):
                self.assertIn(reason, str(caught.exception))

            busy = gui.TransportError("unavailable", "the Desktop session that would start it %s" % gui.gui_receipt.DESKTOP_BUSY)
            busy.busy = True
            relay.side_effect = busy
            route.reset_mock()
            with self.assertRaises(gui.TransportError) as caught:
                gui.deliver(self.request, self.config, self.folder, self.store)
            self.assertTrue(wake.no_turn(caught.exception))
            route.assert_not_called()

            relay.reset_mock()
            self.register(key=False)  # a live process without an inbox key: nothing to start
            with self.assertRaises(gui.TransportError):
                gui.deliver(self.request, self.config, self.folder, self.store)
            relay.assert_not_called()
            route.assert_called_once()

    def test_after_the_start_one_that_never_comes_up_fails_and_one_still_in_its_turn_waits(self):
        self.relay()
        clock = [0.0]

        def sleep(seconds):
            clock[0] += seconds

        def attempt():
            with self.assertRaises(gui.TransportError) as caught:
                gui.relay_route(self.store, self.request, self.config, self.folder, writer=self.writer,
                                sleep=sleep, clock=lambda: clock[0])
            return caught.exception

        failed = attempt()
        self.assertEqual(failed.outcome, "unavailable")
        self.assertFalse(wake.no_turn(failed))  # a failure: the wake-up backs off and tries again later
        self.assertIn("did not come up", str(failed))
        self.assertGreaterEqual(clock[0], gui.RELAY_WAIT)
        self.assertEqual([path for path, _ in self.writes], [RELAY_PIPE])  # the wake-up itself was not sent

        for status in ("busy", "waiting"):
            with self.subTest(status):
                self.writes.clear()
                clock[0] = 0.0
                self.register(entrypoint="claude-desktop", status=status)
                waiting = attempt()
                self.assertTrue(wake.no_turn(waiting))  # up, but still in the turn that started it: wait quietly
                self.assertEqual([path for path, _ in self.writes], [RELAY_PIPE])

    def test_a_session_that_waits_for_the_person_takes_nothing_and_says_what_for(self):
        """Claude Code's registry says "waiting", not "busy", while a turn has stopped on an approval or a question
        (2026-12-21): a wake-up was written in behind the prompt, and nobody told the person."""
        def refused(**extra):
            self.register(status="waiting", **extra)
            with self.assertRaises(gui.TransportError) as caught:
                gui.inbox_route(self.request, self.config, self.folder, writer=self.writer)
            self.assertTrue(wake.no_turn(caught.exception))  # it waits quietly, as for a busy seat
            return desktop.WAITS.search(str(caught.exception))

        since = int(time.time()) - 300
        when = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(since))
        for reason, flag in (("permission prompt", "waitingOnApproval"), ("input needed", "waitingOnUserInput"),
                             (None, "waitingOnUserInput")):
            with self.subTest(reason):
                found = refused(waitingFor=reason, statusUpdatedAt=since * 1000)
                self.assertEqual(found.groups(), (flag, when, NAME))
        # not yet: the person may be about to answer it
        self.assertIsNone(refused(waitingFor="permission prompt", statusUpdatedAt=(time.time() - 5) * 1000))
        self.assertIsNone(refused(waitingFor="permission prompt"))  # an older Claude Code gives no time
        self.assertEqual(self.writes, [])

    def test_the_person_hears_once_that_a_turn_relic_started_waits_for_them(self):
        """While that turn runs, the seat's next wake-up waits for it and never looks at the session, so only the runner
        that follows the turn can tell."""
        clock, looks = [0.0], []

        def told():
            with self.store.db() as db:
                return [r[0] for r in db.execute("SELECT body FROM messages WHERE sender='relic' AND recipients=?",
                                                 ('["human"]',))]

        def sleep(seconds):
            clock[0] += seconds
            looks.append(len(told()))
            if clock[0] == 5 * gui.WAITS_POLL:  # the person answers it, and the turn goes on and ends
                self.register(status="busy", statusUpdatedAt=time.time() * 1000)
            if clock[0] == 7 * gui.WAITS_POLL:
                [folder] = runner.runs_dir().glob("claude-gui-*")
                request = gui._read(folder / "request.json")
                gui._write(folder / "receipt.json", dict(
                    {k: request[k] for k in ("org_id", "member", "carrier", "nonce")}, session_id=SID, event="Stop",
                    entrypoint="claude-desktop", matched_by="prompt", last_assistant_message="done", at=time.time()))

        self.register(status="waiting", waitingFor="permission prompt", statusUpdatedAt=(time.time() - 300) * 1000)
        with mock.patch.dict(os.environ, {"RELIC_LANG": "zh-CN"}):
            session, reply, failed, _ = gui.run_turn(
                self.store, self.org, "claude-reviewer", self.config, "do exact task", False, self.tmp.name,
                route_message=lambda *_: "sent", sleep=sleep, clock=lambda: clock[0])
        self.assertEqual((session, reply, failed), (SID, "done", False))
        [note] = told()  # looked at every WAITS_POLL seconds, told once
        self.assertIn("claude-reviewer 的 Claude 会话「%s」" % NAME, note)
        self.assertIn("等你审批", note)
        self.assertEqual(looks[int(gui.WAITS_POLL) - 1], 0)  # not before the first look
        self.assertEqual(looks[-1], 1)

    def test_a_wake_of_a_seat_with_no_process_can_be_relayed(self):
        relay = mock.Mock(return_value="sent")
        with mock.patch.object(gui, "relay_route", relay), self.assertRaises(gui.TransportError) as caught:
            gui.run_turn(self.store, self.org, "claude-reviewer", self.config, "do exact task", False,
                         self.tmp.name, timeout=0)
        self.assertEqual(caught.exception.outcome, "sent")  # delivered; complete only with the seat's own Stop
        self.assertIs(relay.call_args[0][0], self.store)


if __name__ == "__main__":
    unittest.main()
