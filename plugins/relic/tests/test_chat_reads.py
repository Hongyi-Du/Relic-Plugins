"""Opening a chat reads little: the App's chat, contact list and unread counts give exactly what reading and going through
every message in full gave (the plain way, written out below), over a store with every kind of message in it."""
import itertools
import json
import os
import random
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import views  # noqa: E402
from relic_core.store import HUMAN, Store  # noqa: E402

MEMBERS = ["lead", "ana", "ben", "小周"]
START = datetime(2026, 12, 1, 8)


def every_message(store, org_id):
    return [views._message(row) for row in
            views._rows(store, "SELECT %s FROM messages WHERE org_id=? ORDER BY id DESC" % views._columns(store), (org_id,))]


def plain_chat(store, org_id, key, limit, before=None):
    """The chat's messages and whether there are older ones, from every message read in full."""
    messages = [m for m in every_message(store, org_id) if not before or m["id"] < before]
    where = views.classify(reversed(messages), views.group_sent(store, org_id))
    mine = [m for m in messages if where[m["id"]] == key]
    replies = {}
    for m in reversed(mine):
        if m["reply_to"]:
            replies.setdefault(m["reply_to"], []).append(m)
    roots = [m for m in mine if not m["reply_to"]]
    shown = list(reversed(roots[:limit]))
    for m in shown:
        thread = replies.get(m["id"])
        if thread:
            m["thread"] = {"count": len(thread), "last_at": thread[-1]["at"],
                           "people": list(dict.fromkeys(r["from"] for r in thread))[:5]}
    views._add_reads(store, org_id, shown)
    return shown, len(roots) > limit


def plain_heads(store, org_id, depth):
    messages = every_message(store, org_id)[:depth]
    where = views.classify(reversed(messages), views.group_sent(store, org_id))
    heads = {}
    for m in messages:
        head = heads.setdefault(where[m["id"]], {"last": {"id": m["id"], "from": m["from"], "body": m["body"][:140],
                                                          "at": m["at"], "type": m["type"]}, "ids": []})
        if len(head["ids"]) < 99:
            head["ids"].append([m["id"], m["from"]])
    return heads


class ChatReads(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.saved = dict(os.environ)
        os.environ["RELIC_HOME"] = str(Path(cls.tmp.name) / "relic")
        os.environ["CLAUDE_CONFIG_DIR"] = str(Path(cls.tmp.name) / "claude")
        # three things a second, however fast the machine is
        ticks = itertools.count()
        clock = mock.patch("relic_core.store.now", lambda: (START + timedelta(seconds=next(ticks) // 3)).strftime("%Y-%m-%dT%H:%M:%SZ"))
        clock.start()
        cls.addClassCleanup(clock.stop)
        cls.store = store = Store()
        cls.oid = store.create("s-lead", "Lab", "ship it", "lead")["id"]
        for member in MEMBERS[1:]:
            store.join("s-" + member, cls.oid, member)
        cls.other = store.create("s-elsewhere", "Next door", "its own messages", "lead")["id"]
        rng = random.Random(7)
        ids = []
        for index in range(420):
            sender = rng.choice(MEMBERS + [HUMAN])
            people = [m for m in MEMBERS + [HUMAN] if m != sender]
            reply_to = rng.choice(ids) if ids and rng.random() < .2 else None
            body = rng.choice([views.RECEIPT + " %d" % index, "message %d " % index + "长正文" * rng.randrange(80)])
            to = rng.sample(people, rng.choice([1, 1, 1, 2, len(people)]))
            if sender == HUMAN:
                to = [m for m in to if m != HUMAN]
                sent = store.send_from_human(cls.oid, to, body, channel=rng.choice(["group", "private", "private"]))
            else:
                sent = store.send_as(cls.oid, sender, to, body, reply_to=reply_to)
            ids = (ids + [sent["id"] if isinstance(sent, dict) else sent])[-30:]
            if index % 5 == 0:
                store.send("s-elsewhere", [HUMAN], "another organization's message")
            if index % 20 == 0:  # a blocked task is a notice in the group chat
                task = store.work("s-lead", "task", {"title": "task %d" % index, "owner": "ana"})
                store.work("s-lead", "task", {"task_id": task["id"], "status": "blocked"})
        for member in MEMBERS:
            unread = [m["id"] for m in store.unread_by_member(cls.oid).get(member, [])]
            store.mark_read(cls.oid, member, rng.sample(unread, len(unread) // 2))
        store.mark_read(cls.oid, "ana", ids)  # among them messages nobody wrote to ana
        clock.stop()

    @classmethod
    def tearDownClass(cls):
        os.environ.clear()
        os.environ.update(cls.saved)
        cls.tmp.cleanup()

    def test_every_chat_page_is_what_reading_everything_gives(self):
        keys = [("group", None, "group", 25)] + [("private", m, "member:" + m, 3) for m in MEMBERS]
        seen = []
        for kind, member, key, limit in keys:
            before, pages = None, 0
            while True:
                page = views.chat(self.store, self.oid, kind, member, limit=limit, before=before, lang="en-US")
                items = [i for i in page["items"] if i["type"] != "notice"]
                expected, more = plain_chat(self.store, self.oid, key, limit, before)
                self.assertEqual((items, page["more"]), (expected, more), (key, before))
                pages, seen = pages + 1, seen + items
                if not more:
                    break
                before = items[0]["id"]
            self.assertGreater(pages, 1, key)
        # the store does hold what could go wrong: threads, receipts, read marks, Chinese names
        self.assertTrue(any(i.get("thread") for i in seen))
        self.assertEqual({i["type"] for i in seen}, {"message", "receipt"})
        self.assertTrue(any(i.get("read_by") for i in seen))
        self.assertTrue(any("小周" in i["to"] for i in seen))

    def test_every_notice_is_on_exactly_one_page_of_the_group_chat(self):
        org, before, pages = self.store.get(self.oid), None, []
        while True:
            page = views.chat(self.store, self.oid, "group", limit=25, before=before, lang="en-US")
            self.assertEqual([i["at"] for i in page["items"]], sorted(i["at"] for i in page["items"]))
            pages.insert(0, [(i["id"], i["text"], i["at"]) for i in page["items"] if i["type"] == "notice"])
            if not page["more"]:
                break
            before = next(i["id"] for i in page["items"] if i["type"] != "notice")
        every = []
        for e in self.store.events(self.oid):
            text = views.notice_text(org, e, "en-US", self.store) if e["kind"] in views.NOTICE_KINDS else None
            if text:
                every.append(("e%d" % e["seq"], text, e["at"]))
        self.assertEqual([notice for page in pages for notice in page], every)
        self.assertGreater(sum(1 for page in pages if page), 5)  # they are spread over the history
        whole = views.chat(self.store, self.oid, "group", limit=5000, lang="en-US")  # and one long page has the same
        self.assertEqual([(i["id"], i["text"], i["at"]) for i in whole["items"] if i["type"] == "notice"], every)

    def test_the_contact_list_is_what_reading_everything_gives(self):
        self.assertEqual(views.chat_heads(self.store, self.oid), plain_heads(self.store, self.oid, 600))
        self.assertEqual(views.chat_heads(self.store, self.oid, depth=50), plain_heads(self.store, self.oid, 50))

    def test_unread_counts_are_the_lengths_of_the_unread_lists(self):
        lengths = {member: len(rows) for member, rows in self.store.unread_by_member(self.oid).items()}
        self.assertEqual(self.store.unread_counts(self.oid), lengths)
        self.assertEqual(set(lengths), set(MEMBERS + [HUMAN]))

    def test_only_the_messages_shown_are_read_with_their_bodies(self):
        seen = []
        real = views._rows
        def watch(store, sql, args=()):
            rows = real(store, sql, args)
            if "body" in sql.split("FROM")[0] and "FROM messages" in sql:
                seen.append(len(rows))
            return rows
        with mock.patch.object(views, "_rows", watch):
            views.chat(self.store, self.oid, "group", limit=25)
            self.assertEqual(sum(seen), 25)
            seen.clear()
            heads = views.chat_heads(self.store, self.oid)
            self.assertEqual(sum(seen), len(heads))

    def test_the_seats_of_several_sessions_are_each_sessions_seats(self):
        self.store.join("s-ana", self.other, "ana")  # a second seat, in another organization
        actors = ["s-lead", "s-ana", "s-ben", "s-elsewhere", "s-nobody", "s-ana#" + self.other]
        plain = {actor: self.store.seats_of(actor) for actor in actors}
        self.assertEqual(self.store.seats_of_all(actors), plain)
        self.assertEqual(len(plain["s-ana"]), 2)
        self.assertEqual(self.store.seats_of_all([]), {})
        with mock.patch.object(Store, "_load", autospec=True, side_effect=Store._load) as load:
            self.store.seats_of_all(actors)
            self.assertEqual(load.call_count, 2)  # each organization once, however many of its members ask
        card = next(m for m in views.snapshot(self.store, self.oid, lang="en-US")["members"] if m["name"] == "ana")
        self.assertEqual([(x["org"], x["member"]) for x in card["also_in"]], [(self.other, "ana")])


if __name__ == "__main__":
    unittest.main()
