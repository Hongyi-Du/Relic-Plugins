"""The person's protocol lock (2026-12-18, the person: 「给那个 Relic 的插件增加一个锁定 Protocol 的功能，就不让他们自己再去
造新的 Protocol 了」): while an organization's protocols are locked its members neither propose nor vote, no organization
above issues protocols into it, the protocols in effect keep binding and their use is still recorded; inherit locks
the organizations below too; only the person locks and unlocks, and the person still issues and retires."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from relic_core import context, runner  # noqa: E402
from relic_core.store import OrgError, Store  # noqa: E402

LEAD, ANA, BOB, CAT = "lead-session", "sess-ana", "sess-bob", "sess-cat"
WEAK = {"title": "Announce interface changes", "rationale": "bob broke the client", "guidance": "message owners first",
        "trigger": "editing a shared API", "evidence": ["msg 1"]}


class Lock(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.saved = dict(os.environ)
        os.environ["RELIC_HOME"] = str(Path(self.tmp.name) / "relic")
        os.environ["RELIC_LANG"] = "en-US"
        self.store = Store()
        self.oid = self.store.create(LEAD, "Lab", "run the lab", "lead")["id"]
        self.store.add_seat(self.oid, "ana", "api", runner.default_config("claude-code"))
        self.store.join(ANA, self.oid, "ana")
        self.child = self.store.found("Learning", "learn things")["id"]
        self.store.set_parent(self.child, self.oid)
        self.store.add_seat(self.child, "bob", "coordinator", runner.default_config("claude-code"))
        self.store.join(BOB, self.child, "bob")
        self.store.add_seat(self.child, "cat", "worker", runner.default_config("claude-code"))
        self.store.join(CAT, self.child, "cat")

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self.saved)
        self.tmp.cleanup()

    def active_protocol(self):
        p = self.store.protocol(ANA, "propose", dict(WEAK))
        return self.store.protocol(LEAD, "vote", {"protocol_id": p["id"], "vote": "approve", "reason": "ok"})

    def test_locked_members_neither_propose_nor_vote(self):
        active = self.active_protocol()
        self.assertEqual(active["status"], "active")
        pending = self.store.protocol(ANA, "propose", dict(WEAK, title="Second"))
        self.assertEqual(pending["status"], "proposed")
        result = self.store.lock_protocols_by_person(self.oid, True, "frozen for the evaluation")
        self.assertEqual(result["own"]["reason"], "frozen for the evaluation")
        self.assertEqual(result["in_effect"]["org"], self.oid)
        for actor, op, a in ((ANA, "propose", dict(WEAK, title="Third")),
                             (LEAD, "vote", {"protocol_id": pending["id"], "vote": "approve", "reason": "ok"}),
                             (ANA, "propose", dict(WEAK, title="Retire it", retire_target=active["id"]))):
            with self.subTest(op=op, title=a.get("title")):
                with self.assertRaises(OrgError) as caught:
                    self.store.protocol(actor, op, a)
                self.assertIn("locked the protocols of Lab", str(caught.exception))
                self.assertIn("frozen for the evaluation", str(caught.exception))
        # the protocols in effect keep binding; use and list still work
        used = self.store.protocol(ANA, "use", {"protocol_id": active["id"], "outcome": "followed", "note": "did"})
        self.assertEqual(used["uses"], 1)
        listed = self.store.protocol(ANA, "list", {})
        self.assertEqual(listed[active["id"]]["status"], "active")
        self.assertEqual(self.store.get(self.oid)["protocols"][pending["id"]]["status"], "proposed")
        # members read the lock, and no vote is asked of them while it holds
        text = context.render(self.store, self.store.get(self.oid), "lead")
        self.assertIn("The person has locked the protocols of Lab", text)
        self.assertNotIn("Proposal awaiting your vote", text)
        # unlocked: the held proposal takes its vote again
        self.store.lock_protocols_by_person(self.oid, False)
        self.assertIsNone(self.store.protocol_lock(self.store.get(self.oid)))
        voted = self.store.protocol(LEAD, "vote", {"protocol_id": pending["id"], "vote": "approve", "reason": "ok"})
        self.assertEqual(voted["status"], "active")
        self.assertNotIn("has locked the protocols", context.render(self.store, self.store.get(self.oid), "lead"))

    def test_inherit_locks_the_organizations_below(self):
        self.store.lock_protocols_by_person(self.oid, True)
        # without inherit the organization below is free
        p = self.store.protocol(BOB, "propose", dict(WEAK, title="Below"))
        self.assertEqual(p["status"], "proposed")
        self.store.lock_protocols_by_person(self.oid, True, "", inherit=True)
        with self.assertRaises(OrgError) as caught:
            self.store.protocol(BOB, "propose", dict(WEAK, title="Below, again"))
        self.assertIn("and every organization below it", str(caught.exception))
        lock = self.store.protocol_lock(self.store.get(self.child))
        self.assertEqual((lock["org"], lock["inherit"]), (self.oid, True))
        self.assertIn("The person has locked the protocols of Lab and every organization below it",
                      context.render(self.store, self.store.get(self.child), "bob"))

    def test_a_subgroup_is_no_way_around_the_lock(self):
        self.store.lock_protocols_by_person(self.child, True)   # no inherit: the subgroups are locked all the same
        group = self.store.create_group(BOB, "Sprint", "one piece of work", "bob")["id"]
        inner = self.store.create_group("%s#%s" % (BOB, group), "Inner", "", "cat")["id"]
        for where in (group, inner):
            with self.subTest(where=where):
                with self.assertRaises(OrgError) as caught:
                    self.store.protocol("%s#%s" % (BOB, where), "propose", dict(WEAK, title="Our own rule"))
                self.assertIn("locked the protocols of Learning and its subgroups", str(caught.exception))
        # a formal organization below the locked one is not locked without inherit
        below = self.store.found("Below", "a department below")["id"]
        self.store.set_parent(below, self.child)
        self.store.add_seat(below, "dan", "worker", runner.default_config("claude-code"))
        self.store.join("sess-dan", below, "dan")
        self.assertEqual(self.store.protocol("sess-dan", "propose", dict(WEAK, title="Free"))["status"], "active")

    def test_no_protocol_is_issued_from_above_into_a_locked_organization(self):
        self.store.lock_protocols_by_person(self.child, True, "the learning group's rules are frozen")
        with self.assertRaises(OrgError) as caught:
            self.store.protocol(ANA, "propose", dict(WEAK, title="From above", org=self.child))
        self.assertIn("locked the protocols of Learning", str(caught.exception))
        # the organization above is not locked itself
        self.assertEqual(self.store.protocol(ANA, "propose", dict(WEAK, title="Our own"))["status"], "proposed")

    def test_the_person_still_issues_and_retires(self):
        active = self.active_protocol()
        self.store.lock_protocols_by_person(self.oid, True, "", inherit=True)
        issued = self.store.issue_by_person(self.child, {"title": "Person's rule", "rationale": "asked",
                                                          "guidance": "do it", "trigger": "always"})
        self.assertEqual(issued["status"], "active")
        retired = self.store.retire_by_person(self.oid, active["id"])
        self.assertEqual(retired["status"], "retired")

    def test_reflection_does_not_ask_for_a_protocol_under_a_lock(self):
        self.store.lock_protocols_by_person(self.oid, True)
        ep = self.store.episode(ANA, "open", {"title": "integration"})
        self.store.episode(ANA, "close", {"episode_id": ep["id"], "outcome": "failure", "summary": "x broke y"})
        out = self.store.episode(ANA, "reflect", {"episode_id": ep["id"], "body": "y edited x's files"})
        self.assertIn("locked this organization's protocols", out["hint"])
        self.assertNotIn("propose a protocol", out["hint"])

    def test_events_record_who_locked(self):
        self.store.lock_protocols_by_person(self.oid, True, "why")
        self.store.lock_protocols_by_person(self.oid, False)
        self.store.lock_protocols_by_person(self.oid, False)   # unlocking twice records nothing more
        with self.store.db() as db:
            kinds = [r[0] for r in db.execute("SELECT kind FROM events WHERE org_id=? AND kind LIKE 'protocol.%lock%' "
                                              "ORDER BY rowid", (self.oid,))]
        self.assertEqual(kinds, ["protocol.locked", "protocol.unlocked"])

    def test_the_script(self):
        script = ROOT / "scripts" / "relic_protocol_lock.py"

        def run(*args):
            done = subprocess.run([sys.executable, "-X", "utf8", str(script)] + list(args), capture_output=True,
                                  text=True, encoding="utf-8", env=os.environ.copy())
            return done.returncode, done.stdout, done.stderr

        code, out, _ = run("lock", "--org", "Lab", "--inherit", "--reason", "evaluation")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)[0]["locked"], True)
        code, out, _ = run("status")
        state = {row["name"]: row for row in json.loads(out)}
        self.assertTrue(state["Learning"]["locked"])
        self.assertEqual(state["Learning"]["locked_at_name"], "Lab")
        code, out, err = run("unlock", "--org", "Learning")
        self.assertEqual(code, 0, err)
        self.assertIn("still locked by Lab", json.loads(out)[0]["note"])
        code, out, _ = run("unlock", "--org", self.oid)
        self.assertFalse(json.loads(out)[0]["locked"])
        code, _, err = run("lock", "--org", "Nowhere")
        self.assertEqual(code, 1)
        self.assertIn("No organization Nowhere", err)


if __name__ == "__main__":
    unittest.main()
