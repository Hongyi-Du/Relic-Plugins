"""Four bugs of the released protocols (the person, 2026-12-20: 「把这些 bug 修一下」):

1. hook 出错就放行: when Relic's hook failed, a call went through with one notice and the rule silently lapsed. Now a
   call a strong protocol covers is refused once with the error, the same call made again runs, and a reply a rule on
   Reply judges is sent back once; it is recorded and announced. A check program that fails under on_error allow tells
   the member that its call ran unchecked.
2. 规则可以针对 Relic 自己的工具: a rule on Relic's own tools was accepted and never ran. Now it is refused (so is a
   require_before that counts them and a check example that calls them); the research tool counts as Relic's.
3. 规则本太长会挤掉别的内容: the context was cut at its end, so a long list of rules pushed out tasks, messages and the
   general instructions. Now it is fitted: protocols shorten, nothing else is cut.
4. 同一条规则可能同时生效两个新版本: two revisions of one protocol both took effect (OrgBench P4: P7 and P8). Now the
   first one to pass wins and the others close; a revised override keeps overriding."""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "hooks"))

import antigravity_hook  # noqa: E402
import relic_hook  # noqa: E402
from app import views  # noqa: E402
from relic_core import api, runner  # noqa: E402
from relic_core.context import SHORTENED, render  # noqa: E402
from relic_core.store import HUMAN, RELIC_TOOLS, OrgError, Store, validate_rules  # noqa: E402

LEAD, ANA, BOB = "lead-s", "ana-s", "bob-s"
WEAK = {"title": "Announce interface changes", "rationale": "bob broke the client", "guidance": "message owners first",
        "trigger": "editing a shared API", "evidence": ["msg 1"]}
DENY_RM = {"effect": "deny", "tools": ["Bash"], "input_contains": ["rm -rf"], "reason": "never delete the data"}
REPLY_CODE = '''
def check(call):
    text = call["input"].get("text", "")
    if "hang" in text:
        while True:
            pass
    if "English only" in text:
        return {"decision": "deny", "reason": "write to the person in Chinese"}
    return {"decision": "allow", "reason": "fine"}
'''
BASH_CODE = '''
def check(call):
    command = call["input"].get("command", "")
    if "crash" in command:
        raise RuntimeError("cannot judge this one")
    if "docker run" in command:
        return {"decision": "deny", "reason": "check the disk first"}
    return {"decision": "allow", "reason": "fine"}
'''


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.saved = dict(os.environ)
        os.environ["RELIC_HOME"] = str(Path(self.tmp.name) / "relic")
        os.environ["RELIC_LANG"] = "en-US"
        for name in ("RELIC_SEAT", "RELIC_ORG", "RELIC_MEMBER", "RELIC_HARNESS", "PLUGIN_ROOT"):
            os.environ.pop(name, None)
        self.store = s = Store()
        self.oid = s.create(LEAD, "Team", "ship the site", "lead", "lead")["id"]
        s.join(ANA, self.oid, "ana", "dev")
        s.join(BOB, self.oid, "bob", "qa")
        self.ep = self.episode(LEAD)

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self.saved)
        self.tmp.cleanup()

    def episode(self, actor):
        ep = self.store.episode(actor, "open", {"title": "a mistake"})
        self.store.episode(actor, "close", {"episode_id": ep["id"], "outcome": "failure", "summary": "it broke"})
        self.store.episode(actor, "reflect", {"episode_id": ep["id"], "body": "a rule would have caught it"})
        return ep["id"]

    def strong(self, rules, actor=LEAD, **extra):
        return self.store.protocol(actor, "propose", dict({
            "title": "Guard", "rationale": "it broke", "strength": "strong", "episode_id": self.ep, "rules": rules,
            "summary_for_person": "成员的调用由判断程序检查，出错时按规则处理。"}, **extra))

    def adopt(self, rules, **extra):
        p = self.strong(rules, **extra)
        if p["status"] == "proposed":
            p = self.store.protocol(ANA, "vote", {"protocol_id": p["id"], "vote": "approve", "reason": "read it"})
        self.assertEqual(p["status"], "active")
        return p

    def events(self, kind, org_id=None):
        return [e["body"] for e in self.store.events(org_id or self.oid) if e["kind"] == kind]


# --------------------------------------------------------------------------- 1
class HookFailures(Base):
    def pre(self, command, session=ANA):
        return {"hook_event_name": "PreToolUse", "session_id": session, "tool_name": "Bash",
                "tool_input": {"command": command}}

    def break_gate(self):
        """A rule the gate cannot read (as a bug in Relic would): the hook raises on every Bash call."""
        self.adopt([dict(DENY_RM)])
        with self.store.change(self.oid) as (org, db):
            p = next(p for p in org["protocols"].values() if p["status"] == "active")
            p["rules"].append({"effect": "require_before", "tools": ["Bash"], "before": "the tests"})

    def run_hook(self, event):
        done = subprocess.run([sys.executable, "-I", str(ROOT / "hooks" / "relic_hook.py")], input=json.dumps(event),
                              capture_output=True, text=True, encoding="utf-8", env=dict(os.environ), timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def test_a_failing_hook_refuses_a_covered_call_once_and_the_same_call_again_runs(self):
        self.break_gate()
        first = self.run_hook(self.pre("ls data"))
        decision = first["hookSpecificOutput"]
        self.assertEqual(decision["permissionDecision"], "deny")
        reason = decision["permissionDecisionReason"]
        self.assertIn("Relic could not check this call, because its hook failed (AttributeError", reason)
        self.assertIn("P1 Guard", reason)
        self.assertIn("make exactly the same call again within 10 minutes", reason)
        again = self.run_hook(self.pre("ls data"))
        self.assertNotIn("hookSpecificOutput", again)  # it runs, with the notice
        self.assertIn("Relic hook error (AttributeError)", again["systemMessage"])
        other = self.run_hook(self.pre("ls other"))  # another call is refused once in its turn
        self.assertEqual(other["hookSpecificOutput"]["permissionDecision"], "deny")
        failed = self.events("protocol.hook_failed")
        self.assertEqual([(f["tool"], f["let_through"]) for f in failed], [("Bash", False), ("Bash", True),
                                                                           ("Bash", False)])
        self.assertEqual(len(self.events("protocol.hook_alert")), 1)  # announced once a day
        log = Path(os.environ["RELIC_HOME"]) / "logs" / "hook-errors.log"
        self.assertIn("AttributeError", log.read_text(encoding="utf-8"))

    def test_a_call_no_strong_rule_covers_and_a_session_without_a_seat_go_on_as_before(self):
        self.break_gate()
        boom = RuntimeError("boom")
        read = {"hook_event_name": "PreToolUse", "session_id": ANA, "tool_name": "Read",
                "tool_input": {"file_path": "a.txt"}}
        self.assertEqual(relic_hook.hook_failed(read, boom, self.store), {"systemMessage": "Relic hook error "
                                                                                          "(RuntimeError): boom"})
        stranger = self.pre("ls", session="nobody-s")
        self.assertNotIn("hookSpecificOutput", relic_hook.hook_failed(stranger, boom, self.store))
        relic = {"hook_event_name": "PreToolUse", "session_id": ANA, "tool_name": "mcp__plugin_relic_org__status",
                 "tool_input": {}}
        self.assertNotIn("hookSpecificOutput", relic_hook.hook_failed(relic, boom, self.store))
        self.assertEqual(self.events("protocol.hook_failed"), [])

    def test_when_the_store_cannot_be_read_a_seat_the_app_started_is_still_refused_once(self):
        def broken():
            raise OSError("disk I/O error")
        self.store.binding_rules = lambda actor, tool: broken()
        self.assertNotIn("hookSpecificOutput", relic_hook.hook_failed(self.pre("ls"), OSError("x"), self.store))
        os.environ["RELIC_SEAT"] = "%s/ana" % self.oid
        out = relic_hook.hook_failed(self.pre("ls"), OSError("x"), self.store)
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertIn("(Relic could not read which)", out["hookSpecificOutput"]["permissionDecisionReason"])

    def test_a_reply_relic_could_not_check_is_sent_back_once(self):
        self.adopt([{"effect": "deny", "tools": ["Reply"], "input_contains": ["English only"],
                     "reason": "write to the person in Chinese"}], title="Chinese replies")
        stop = {"hook_event_name": "Stop", "session_id": ANA, "last_assistant_message": "done"}
        out = relic_hook.hook_failed(stop, ValueError("bad"), self.store)
        self.assertEqual(out["decision"], "block")
        self.assertIn("Relic could not check your reply against the organization's rules for replies", out["reason"])
        self.assertIn("P1 Chinese replies", out["reason"])
        self.assertNotIn("decision", relic_hook.hook_failed(dict(stop, stop_hook_active=True), ValueError("bad"),
                                                            self.store))
        self.assertEqual(self.events("protocol.hook_alert")[0]["tool"], "Reply")
        self.assertIn("checking a reply by ana", views.notice_text(
            self.store.get(self.oid), {"kind": "protocol.hook_alert", "member": "ana",
                                       "body": self.events("protocol.hook_alert")[0]}, "en-US"))

    def test_antigravity_gets_the_same_answer(self):
        self.break_gate()
        relic = {"hook_event_name": "PreToolUse", "session_id": ANA, "tool_name": "Bash",
                 "tool_input": {"command": "ls"}}
        os.environ["RELIC_HARNESS"] = "antigravity"
        actor = relic_hook.actor_key(relic)
        self.store.join(actor, self.oid, "ana")
        out = antigravity_hook.failed(relic, AttributeError("x"), True)
        self.assertEqual(out["decision"], "deny")
        self.assertIn("Relic could not check this call", out["reason"])
        self.assertEqual(antigravity_hook.failed(None, AttributeError("x"), True), {"decision": "ask"})

    def test_a_call_that_ran_unchecked_because_its_program_failed_is_told_to_the_member(self):
        self.adopt([{"effect": "check", "tools": ["Bash"], "code": BASH_CODE, "on_error": "allow",
                     "examples": [{"call": {"tool": "Bash", "input": {"command": "ls"}}, "expect": "allow"},
                                  {"call": {"tool": "Bash", "input": {"command": "docker run x"}}, "expect": "deny"}]}],
                   title="Disk gate")
        allowed, _ = self.store.gate(ANA, "Bash", {"command": "crash now"})
        self.assertTrue(allowed)  # on_error allow, as the protocol says
        text = relic_hook.peer_messages(self.store, ANA)
        self.assertIn("Relic: your last call ran without the check of P1 Disk gate. Its program failed (raised", text)
        self.assertIn("keep that protocol yourself", text)
        self.assertEqual(self.store.take_turn_notes(ANA), [])  # told once
        allowed, _ = self.store.gate(ANA, "Bash", {"command": "ls"})
        self.assertTrue(allowed)
        self.assertEqual(self.store.take_turn_notes(ANA), [])  # a checked call leaves no note


# --------------------------------------------------------------------------- 2
class RelicOwnTools(Base):
    def refused(self, rules):
        with self.assertRaises(OrgError) as caught:
            validate_rules(rules)
        return str(caught.exception)

    def test_every_tool_of_relic_counts_as_its_own(self):
        self.assertEqual(RELIC_TOOLS, api.KNOWN)
        out = relic_hook.handle({"hook_event_name": "PreToolUse", "session_id": ANA,
                                 "tool_name": "mcp__plugin_relic_org__research", "tool_input": {"op": "brief"}},
                                self.store)
        self.assertEqual(out["hookSpecificOutput"]["updatedInput"]["actor"], ANA)  # the caller is named

    def test_a_rule_on_relic_s_own_tools_is_refused(self):
        for tools in (["message"], ["mcp__plugin_relic_org__message"], ["mcp__relic_org__work"], ["research"],
                      ["mcp__plugin_relic*"], ["*relic_org*"], ["Bash", "protocol"], ["inbox", "status"]):
            with self.subTest(tools=tools):
                text = self.refused([{"effect": "deny", "tools": tools}])
                self.assertIn("name Relic's own tools", text)
                self.assertIn("would look complete and never stop a call", text)
        for tools in (["Bash"], ["*message*"], ["mcp__*"], ["mcp__github__*"], ["Edit", "Write"]):
            with self.subTest(tools=tools):
                validate_rules([{"effect": "deny", "tools": tools, "input_contains": ["x"]}])

    def test_a_requirement_only_relic_s_own_calls_could_meet_is_refused(self):
        text = self.refused([{"effect": "require_before", "tools": ["Bash"], "input_contains": ["git push"],
                              "before": {"tools": ["mcp__plugin_relic_org__message"]}}])
        self.assertIn("Relic does not count their calls", text)
        self.assertIn("before.tools must be a list", self.refused([{"effect": "require_before", "tools": ["Bash"],
                                                                    "before": {"tools": "Bash"}}]))

    def test_a_check_example_that_calls_relic_s_own_tool_is_refused(self):
        with self.assertRaises(OrgError) as caught:
            self.strong([{"effect": "check", "tools": ["mcp__*"], "code": BASH_CODE, "on_error": "allow",
                          "examples": [{"call": {"tool": "mcp__plugin_relic_org__message", "input": {}},
                                        "expect": "allow"},
                                       {"call": {"tool": "mcp__x__y", "input": {"command": "docker run"}},
                                        "expect": "deny"}]}])
        self.assertIn("example 1 calls mcp__plugin_relic_org__message, one of Relic's own tools", str(caught.exception))

    def test_a_rule_kept_from_before_says_it_is_not_enforced_and_blocks_nothing(self):
        p = self.adopt([dict(DENY_RM)])
        with self.store.change(self.oid) as (org, db):  # as an older Relic accepted them
            org["protocols"][p["id"]]["rules"] += [
                {"effect": "deny", "tools": ["message"]},
                {"effect": "require_before", "tools": ["Bash"], "before": {"tools": ["mcp__plugin_relic_org__inbox"]}}]
        text = render(self.store, self.store.get(self.oid), "ana")
        self.assertIn("message (never enforced: Relic does not run rules on its own tools)", text)
        self.assertIn("Bash requires mcp__plugin_relic_org__inbox (not enforced", text)
        self.assertEqual(self.store.gate(ANA, "Bash", {"command": "ls"}), (True, []))
        self.assertFalse(self.store.gate(ANA, "Bash", {"command": "rm -rf data"})[0])


# --------------------------------------------------------------------------- 3
class ContextBudget(Base):
    def long_org(self):
        """Many long protocols, here and above, tasks, a review, a pending vote and long unread messages."""
        s = self.store
        above = s.create("chief-s", "Secretariat", "run the departments", "chief")["id"]
        for n in range(6):  # in effect before Team joins below it (its leader then holds a seat there too)
            p = s.protocol("chief-s", "propose", dict(WEAK, title="Above rule %d" % n, inherit=True,
                                                      guidance="Above guidance %d: " % n + "do it with care. " * 60))
            self.assertEqual(p["status"], "active")
        s.set_parent(self.oid, above)
        for n in range(8):
            p = s.protocol(ANA, "propose", dict(WEAK, title="Team rule %d" % n,
                                                guidance="Team guidance %d: " % n + "check before you edit. " * 50))
            s.protocol(LEAD, "vote", {"protocol_id": p["id"], "vote": "approve", "reason": "ok"})
        self.adopt([dict(DENY_RM)], title="No deleting")
        s.protocol(BOB, "propose", dict(WEAK, title="Pending rule"))
        s.work(ANA, "task", {"title": "Fix the login page", "owner": "ana"})
        s.gate(ANA, "Bash", {"command": "rm -rf data"})  # refused: no review, it is a deny
        for n in range(3):
            s.send(LEAD, ["ana"], "Message %d: " % n + "please look at the login page today. " * 40)
        return self.store.get(self.oid)

    def test_a_long_rule_list_no_longer_pushes_out_tasks_messages_or_the_general_instructions(self):
        org = self.long_org()
        full = render(self.store, org, "ana", 0)
        self.assertGreater(len(full), relic_hook.CONTEXT_LIMIT)  # the case this is about
        out = relic_hook.handle({"hook_event_name": "UserPromptSubmit", "session_id": ANA, "prompt": "go on"},
                                self.store)
        text = out["hookSpecificOutput"]["additionalContext"]
        self.assertLessEqual(len(text), relic_hook.CONTEXT_LIMIT)
        for kept in ("You are member 'ana'", "Above this organization: Secretariat", "Your open tasks: T1 Fix the login",
                     "Proposal awaiting your vote", "A strong rule stops one call, never the work",
                     "New Relic messages from organization members", "[msg 1 from lead] Message 0: please look",
                     "When one of these shaped your work", SHORTENED):
            self.assertIn(kept, text)
        self.assertNotIn("Organization context cut here", text)
        for n in range(8):  # every protocol keeps its title, and says where the rest is
            self.assertIn("Team rule %d." % n, text)
        for n in range(6):
            self.assertIn("Above rule %d." % n, text)
        self.assertIn("... (in full: protocol op=list protocol_id=P1)", text)
        self.assertIn("rm -rf is blocked", text)  # a short strong rule stays whole

    def test_the_session_start_context_fits_with_the_seats_line(self):
        org = self.long_org()
        other = self.store.create("x-s", "Other", "elsewhere", "x")["id"]
        self.store.add_seat(other, "ana2", "helper", runner.default_config("claude-code"))
        self.store.join(ANA, other, "ana2")
        out = relic_hook.handle({"hook_event_name": "SessionStart", "session_id": ANA}, self.store)
        text = out["hookSpecificOutput"]["additionalContext"]
        self.assertLessEqual(len(text), relic_hook.CONTEXT_LIMIT)
        self.assertTrue(text.rstrip().endswith("while you do an organization's work you follow its protocols."))
        self.assertIn("Your open tasks", text)
        self.assertEqual(render(self.store, org, "ana", 0, budget=None), render(self.store, org, "ana", 0))

    def test_short_of_room_protocols_keep_their_titles_and_the_strong_ones_stay_first(self):
        org = self.long_org()
        titles = render(self.store, org, "ana", 0, full=False, budget=4000)
        self.assertLessEqual(len(titles), 4000)
        self.assertIn("- P1 v1 [weak] Team rule 0.\n", titles)  # too little room for a useful part of the text
        self.assertIn("- P9 v1 [strong, enforced] No deleting: Bash containing rm -rf is blocked", titles)  # short
        self.assertNotIn("not listed for lack of room", titles)
        fewer = render(self.store, org, "ana", 0, full=False, budget=len(titles) - 100)
        self.assertLessEqual(len(fewer), len(titles) - 100)
        self.assertIn("No deleting", fewer)
        self.assertIn("more protocols in effect here are not listed for lack of room: protocol op=list lists them",
                      fewer)
        for kept in ("Your open tasks", "Proposal awaiting your vote", "A strong rule stops one call", SHORTENED):
            self.assertIn(kept, fewer)


# --------------------------------------------------------------------------- 4
class OneVersion(Base):
    def vote(self, pid, actor=LEAD):
        return self.store.protocol(actor, "vote", {"protocol_id": pid, "vote": "approve", "reason": "ok"})

    def first(self):
        p = self.store.protocol(ANA, "propose", dict(WEAK))
        return self.vote(p["id"])

    def test_two_revisions_proposed_side_by_side_do_not_both_take_effect(self):
        base = self.first()
        a = self.store.protocol(ANA, "propose", dict(WEAK, title="Revision A", supersedes=base["id"]))
        b = self.store.protocol(BOB, "propose", dict(WEAK, title="Revision B", supersedes=base["id"]))
        self.assertEqual((a["version"], b["version"]), (2, 2))
        self.assertEqual(self.vote(a["id"])["status"], "active")
        protocols = self.store.get(self.oid)["protocols"]
        self.assertEqual(protocols[base["id"]]["status"], "superseded")
        closed = protocols[b["id"]]
        self.assertEqual(closed["status"], "rejected")
        self.assertEqual((closed["closed"]["how"], closed["closed"]["by"]), ("revised", a["id"]))
        self.assertEqual([p["id"] for p in protocols.values() if p["status"] == "active"], [a["id"]])
        with self.assertRaises(OrgError) as caught:
            self.vote(b["id"])
        self.assertIn("closed without taking effect: P1 was revised by %s first" % a["id"], str(caught.exception))
        self.assertIn("closed", self.store.protocol(ANA, "list", {})[b["id"]])
        notice = views.notice_text(self.store.get(self.oid), {"kind": "protocol.closed", "member": "bob",
                                                               "body": self.events("protocol.closed")[0]}, "zh-CN")
        self.assertEqual(notice, "提案 %s「Revision B」作废，没有生效：P1 已先被 %s 改版，同一条协议只能有一个版本生效"
                         % (b["id"], a["id"]))
        self.assertNotIn("Proposal awaiting your vote: %s" % b["id"], render(self.store, self.store.get(self.oid), "lead"))

    def test_a_revision_does_not_bring_back_a_retired_protocol(self):
        base = self.first()
        revision = self.store.protocol(ANA, "propose", dict(WEAK, title="Revision", supersedes=base["id"]))
        retire = self.store.protocol(BOB, "propose", dict(WEAK, title="Retire it", retire_target=base["id"]))
        self.assertEqual(self.vote(retire["id"])["status"], "enacted")
        protocols = self.store.get(self.oid)["protocols"]
        self.assertEqual(protocols[base["id"]]["status"], "retired")
        self.assertEqual(protocols[revision["id"]]["closed"]["how"], "retired")
        self.assertFalse([p for p in protocols.values() if p["status"] == "active"])

    def test_the_person_s_retirement_closes_what_would_revise_or_override_it(self):
        s = self.store
        below = s.found("Learning", "learn things")["id"]
        s.set_parent(below, self.oid)
        for name in ("cat", "dan"):  # two members: a proposal there waits for the second vote
            s.add_seat(below, name, "worker", runner.default_config("claude-code"))
            s.join(name + "-s", below, name)
        base = self.store.protocol(ANA, "propose", dict(WEAK, inherit=True))
        base = self.vote(base["id"])
        revision = s.protocol(ANA, "propose", dict(WEAK, title="Revision", supersedes=base["id"]))
        override = s.protocol("cat-s", "propose", dict(WEAK, title="Our way", supersedes="%s/%s" % (self.oid,
                                                                                                    base["id"])))
        self.assertEqual(override["status"], "proposed")
        s.retire_by_person(self.oid, base["id"])
        self.assertEqual(s.get(self.oid)["protocols"][revision["id"]]["closed"]["by"], HUMAN)
        self.assertEqual(s.get(below)["protocols"][override["id"]]["status"], "rejected")
        notice = views.notice_text(s.get(self.oid), {"kind": "protocol.closed", "member": "ana",
                                                      "body": self.events("protocol.closed")[0]}, "zh-CN")
        self.assertIn("P1 已被你废除", notice)

    def test_an_override_that_lost_its_target_above_closes_when_it_passes(self):
        s = self.store
        below = s.found("Learning", "learn things")["id"]
        s.set_parent(below, self.oid)
        s.add_seat(below, "cat", "worker", runner.default_config("claude-code"))
        s.join("cat-s", below, "cat")
        s.add_seat(below, "dan", "worker", runner.default_config("claude-code"))
        s.join("dan-s", below, "dan")
        base = self.vote(s.protocol(ANA, "propose", dict(WEAK, inherit=True))["id"])
        override = s.protocol("cat-s", "propose", dict(WEAK, title="Our way", supersedes="%s/%s" % (self.oid,
                                                                                                    base["id"])))
        newer = s.protocol(ANA, "propose", dict(WEAK, title="Newer", inherit=True, supersedes=base["id"]))
        self.vote(newer["id"])  # revised above: what the override names is no longer in effect below
        passed = s.protocol("dan-s", "vote", {"protocol_id": override["id"], "vote": "approve", "reason": "ok"})
        self.assertEqual(passed["status"], "rejected")
        self.assertEqual(passed["closed"]["how"], "revised")
        self.assertEqual(passed["closed"]["by"], "%s/%s" % (self.oid, newer["id"]))
        inherited = ["%s/%s" % (o["id"], p["id"]) for o, p in s.inherited_protocols(s.get(below))]
        self.assertEqual(inherited, ["%s/%s" % (self.oid, newer["id"])])

    def test_a_revised_override_keeps_overriding(self):
        s = self.store
        below = s.found("Learning", "learn things")["id"]
        s.set_parent(below, self.oid)
        for name in ("cat", "dan"):
            s.add_seat(below, name, "worker", runner.default_config("claude-code"))
            s.join(name + "-s", below, name)
        base = self.vote(s.protocol(ANA, "propose", dict(WEAK, inherit=True))["id"])
        ref = "%s/%s" % (self.oid, base["id"])

        def passed(p):
            return s.protocol("dan-s", "vote", {"protocol_id": p["id"], "vote": "approve", "reason": "ok"})

        first = passed(s.protocol("cat-s", "propose", dict(WEAK, title="Our way", supersedes=ref)))
        self.assertEqual(first["status"], "active")
        second = passed(s.protocol("cat-s", "propose", dict(WEAK, title="Our better way", supersedes=first["id"])))
        self.assertEqual((second["status"], second["version"]), ("active", 3))
        org = s.get(below)
        self.assertEqual(s.inherited_protocols(org), [])  # P1 from above does not come back beside it
        self.assertEqual([p["title"] for _, p in s.effective_protocols(org)], ["Our better way"])
        self.assertIn("is overridden by Learning %s" % second["id"], render(s, org, "cat"))


# ----------------------------------------------------------------- a fifth one
class ShellToolsAreBash(Base):
    """Claude Code on Windows runs commands with its PowerShell tool: a rule on Bash did not see them (the same kind of
    bug as 2: a rule that looks complete and does not run). PowerShell counts as Bash now, and a rule written with a
    harness's own name for its shell (PowerShell, exec_command) keeps holding for every member's shell commands."""

    def test_a_rule_on_bash_stops_the_same_command_run_with_powershell(self):
        self.adopt([dict(DENY_RM)])
        allowed, reasons = self.store.gate(ANA, "PowerShell", {"command": "rm -rf data", "description": "clean up"})
        self.assertFalse(allowed)
        self.assertIn("never delete the data", " ".join(reasons))
        self.assertTrue(self.store.gate(ANA, "PowerShell", {"command": "Get-ChildItem data"})[0])
        self.assertEqual(self.store.binding_rules(ANA, "PowerShell"), ["P1 Guard"])

    def test_a_rule_written_with_a_harness_s_own_shell_name_holds_for_every_shell(self):
        self.adopt([{"effect": "deny", "tools": ["PowerShell"], "input_contains": ["docker run"],
                     "reason": "check the disk first"}])
        for tool in ("PowerShell", "Bash", "exec_command"):
            with self.subTest(tool=tool):
                self.assertFalse(self.store.gate(ANA, tool, {"command": "docker run big-image"})[0])
        self.assertTrue(self.store.gate(ANA, "Read", {"file_path": "docker run.txt"})[0])

    def test_tests_run_with_powershell_meet_a_requirement_on_bash(self):
        self.adopt([{"effect": "require_before", "tools": ["Bash"], "input_contains": ["git commit"],
                     "before": {"tools": ["Bash"], "input_contains": ["pytest"]},
                     "reason": "run the tests after your last edit before committing"}])
        self.store.record_activity(ANA, "Edit", {"file_path": "src/app.py", "old_string": "a", "new_string": "b"})
        time.sleep(0.01)
        self.assertFalse(self.store.gate(ANA, "PowerShell", {"command": "git commit -m fix"})[0])
        self.store.record_activity(ANA, "PowerShell", {"command": "python -m pytest -q"})
        self.assertTrue(self.store.gate(ANA, "PowerShell", {"command": "git commit -m fix"})[0])


if __name__ == "__main__":
    unittest.main()
