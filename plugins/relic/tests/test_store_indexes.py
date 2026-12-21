"""The three tables that only grow (messages, events, tool calls) are looked up, not gone through: a store from before the
indexes gets them when it is opened, the hot queries use them, and what the App reads stays the same."""
import os
import re
import sqlite3
import sys
import tempfile
import time
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import views, web  # noqa: E402
from relic_core import wake  # noqa: E402
from relic_core.store import HUMAN, Store  # noqa: E402

INDEXES = {"activity_by_member", "events_by_time", "events_by_kind", "messages_by_org"}
GROWING = ("activity", "events", "messages")


def indexes(store):
    with store.db() as db:
        return {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='index' AND sql IS NOT NULL")}


class StoreIndexes(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        env = mock.patch.dict(os.environ, {"RELIC_HOME": str(Path(tmp.name) / "relic"),
                                           "CLAUDE_CONFIG_DIR": str(Path(tmp.name) / "claude")})
        env.start()
        self.addCleanup(env.stop)
        self.store = store = Store()
        self.oid = store.create("s-lead", "Lab", "ship it", "lead")["id"]
        store.join("s-ana", self.oid, "ana")
        self.other = store.create("s-other", "Next door", "its own work", "lead")["id"]
        for n in range(30):
            store.send("s-lead", ["ana"], "message %d" % n)
            store.send("s-other", [HUMAN], "elsewhere %d" % n)
            store.send_from_human(self.oid, ["lead"], "from the person %d" % n, channel="group")
        with store.db() as db:
            for n in range(40):
                for org, member in ((self.oid, "ana"), (self.other, "lead")):
                    db.execute("INSERT INTO activity(org_id,member,tool,kind,summary,failed,at) VALUES(?,?,?,?,?,?,?)",
                               (org, member, "Bash", "edit" if n % 4 == 0 else "run", "step %d" % n, 0, time.time() - 40 + n))

    def test_a_store_from_before_the_indexes_gets_them_when_opened(self):
        with self.store.db() as db:
            for name in INDEXES:
                db.execute("DROP INDEX " + name)
            before = {t: db.execute("SELECT * FROM %s" % t).fetchall() for t in GROWING}
        self.assertFalse(INDEXES & indexes(self.store))
        again = Store(self.store.path)
        self.assertLessEqual(INDEXES, indexes(again))
        with again.db() as db:
            self.assertEqual({t: db.execute("SELECT * FROM %s" % t).fetchall() for t in GROWING}, before)

    def test_the_hot_queries_look_up_one_organization(self):
        """Every statement these run is planned again; none may go through a whole growing table, and the two that group
        by organization or seat must find all they need in the index (fetching the rows one by one is slower than no
        index at all)."""
        store, real, seen = self.store, Store.db, []

        @contextmanager
        def traced(self_):
            with real(self_) as db:
                db.set_trace_callback(seen.append)
                try:
                    yield db
                finally:
                    db.set_trace_callback(None)

        looker = web.App.__new__(web.App)
        looker._tops = {}
        with real(store) as db:
            looker.changed(db)

        def look():
            with store.db() as db:
                looker.changed(db)
        hot = {"overview": lambda: views.snapshot(store, self.oid), "chat": lambda: views.chat(store, self.oid, limit=5),
               "organizations": lambda: views.org_list(store), "changed": look, "unread": lambda: store.unread("s-ana"),
               "waiting": lambda: store.pending_count(self.oid, "ana"),
               "last edit": lambda: store._last_activity(self.oid, "ana", "edit"),
               "recent calls": lambda: store._recent_calls(self.oid, "ana"),
               "since": lambda: store._has_activity_since(self.oid, "ana", {"tools": ["Bash"]}, 0),
               "seats' tools": lambda: wake._drive_tools(store, {(self.oid, "ana"): 1, (self.other, "lead"): 1})}
        for name, call in hot.items():
            seen.clear()
            with mock.patch.object(Store, "db", traced):
                call()
            statements = [s for s in dict.fromkeys(seen) if re.match(r"\s*SELECT", s) and
                          re.search(r"FROM (%s)\b" % "|".join(GROWING), s)]
            self.assertTrue(statements, name)
            for statement in statements:
                with real(store) as db:
                    plan = [r[3] for r in db.execute("EXPLAIN QUERY PLAN " + statement)]
                for step in plan:
                    whole = re.match(r"SCAN (TABLE )?(%s|m)\b" % "|".join(GROWING), step)
                    self.assertFalse(whole and "COVERING INDEX" not in step, "%s: %s\n%s" % (name, step, statement))
                if name in ("organizations", "seats' tools"):
                    self.assertTrue(any("COVERING INDEX" in step for step in plan), "%s: %s" % (name, plan))

    def test_the_organization_list_shows_each_latest_event(self):
        with self.store.db() as db:
            latest = {}
            for org, at in db.execute("SELECT org_id, at FROM events"):
                latest[org] = max(latest.get(org, ""), at)
        self.assertEqual({o["id"]: o["last_at"] for o in views.org_list(self.store)}, latest)

    def test_what_changed_since_the_last_look(self):
        looker = web.App.__new__(web.App)
        looker._tops = {}

        def look():
            with self.store.db() as db:
                return looker.changed(db)
        self.assertEqual(look(), [])  # the first look only notes where the tables end
        self.assertEqual(look(), [])
        self.store.send("s-ana", ["lead"], "new")
        self.assertEqual(look(), [self.oid])
        self.assertEqual(look(), [])
        with self.store.db() as db:
            db.execute("INSERT INTO activity(org_id,member,tool,kind,summary,failed,at) VALUES(?,?,?,?,?,?,?)",
                       (self.other, "lead", "Bash", "run", "ls", 0, time.time()))
        self.assertEqual(look(), [self.other])
        self.store.send("s-other", [HUMAN], "both")
        self.store.send("s-ana", ["lead"], "both")
        self.assertEqual(sorted(look()), sorted([self.oid, self.other]))
        self.assertEqual(look(), [])


if __name__ == "__main__":
    unittest.main()
