"""Research calls with a stand-in client (tests/fake_research_harness.py, in Claude Code's stream-json shape): an
answer becomes the member's result, an output-limit failure is kept and the next call asks for one lemma, sign-in and
billing failures stop without a retry, a lost call is retried once, an empty answer is not retried blindly, nothing is
replayed or started twice, the budget is checked before and during a call, and a quiet call is never ended for it."""
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from relic_core import api, research, research_budget, research_calls, runner  # noqa: E402
from relic_core.store import HUMAN, OrgError, Store, iso  # noqa: E402

LEAD, PROVER = "s-lead", "s-prover"
HARNESS = Path(__file__).resolve().parent / "fake_research_harness.py"


class Calls(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.saved = dict(os.environ)
        self.saved_consts = (research_calls.POLL, research_calls.BUDGET_EVERY, research_calls.BUDGET_NEAR)
        os.environ["RELIC_HOME"] = str(Path(self.tmp.name) / "relic")
        os.environ["RELIC_LANG"] = "zh-CN"
        os.environ["RELIC_RESEARCH_INLINE"] = "1"
        os.environ["RELIC_RESEARCH_FAKE_HARNESS"] = str(HARNESS)
        os.environ["ANTHROPIC_API_KEY"] = "sk-TEST-must-not-reach-the-client"
        os.environ.update(RELIC_ORG="org_x", RELIC_MEMBER="lead")  # the starting session's seat, never the call's
        research_calls.POLL = 0.1
        self.store = Store()
        self.oid = self.store.create(LEAD, "Lab", "prove it", "lead")["id"]
        self.store.join(PROVER, self.oid, "prover")
        self.scenario = Path(self.tmp.name) / "scenario.json"
        os.environ["RELIC_FAKE_SCENARIO"] = str(self.scenario)
        self.r(LEAD, "project", title="Toy", problem="Goldbach below 60", workspace=str(Path(self.tmp.name) / "ws"),
               seats={"prover": {"harness": "fake", "model": "m-asked", "max_output": 12000,
                                 "duties": "one lemma per call", "split": ["lemma A", "lemma B"]}})

    def tearDown(self):
        research_calls.POLL, research_calls.BUDGET_EVERY, research_calls.BUDGET_NEAR = self.saved_consts
        os.environ.clear()
        os.environ.update(self.saved)
        self.tmp.cleanup()

    def r(self, actor, op, **args):
        return api.call(self.store, "research", dict(args, op=op, actor=actor))

    def plan(self, *outcomes):
        self.scenario.write_text(json.dumps(list(outcomes)), encoding="utf-8")
        nxt = self.scenario.with_suffix(".next")
        if nxt.exists():
            nxt.unlink()

    def prompts(self):
        path = self.scenario.with_suffix(".prompts")
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []

    def calls(self):
        return list(reversed(research_calls.calls(self.store, self.oid, "main", "prover")))

    def run_once(self, max_calls=1):
        return self.r(LEAD, "run", member="prover", once=True, max_calls=max_calls)

    def messages(self, member):
        with self.store.db() as db:
            rows = db.execute("SELECT recipients, body FROM messages WHERE org_id=? ORDER BY id", (self.oid,))
            return [b for r, b in rows if member in json.loads(r)]

    def test_an_answer_becomes_the_members_result_with_its_call_on_record(self):
        self.plan({"kind": "ok", "model": "m-answered",
                   "text": "Lemma A holds\nproof ...\n```lean\ntheorem a : True := trivial\n```"})
        self.run_once()
        [c] = self.calls()
        self.assertEqual((c["status"], c["requested_model"], c["returned_model"], c["max_output"], c["iteration"],
                          c["attempt"]), ("returned", "m-asked", "m-answered", 12000, 1, 1))
        self.assertEqual(c["usage"]["output_tokens"], 200)
        item = self.r(LEAD, "read", ref=c["result"])
        self.assertEqual((item["kind"], item["title"], item["author"]), ("claim", "Lemma A holds", "prover"))
        self.assertEqual(item["source"]["call"], c["id"])
        self.assertEqual(item["source"]["returned_model"], "m-answered")
        self.assertTrue(any(f["path"].endswith(".lean") for f in item["files"]))
        sent = self.prompts()[0]
        self.assertIn("Goldbach below 60", sent["prompt"])
        self.assertIn("Rules of this call", sent["prompt"])
        self.assertIn("one lemma per call", sent["prompt"])
        self.assertNotIn("ANTHROPIC_API_KEY", sent["env_keys"])  # a key never reaches the client
        self.assertFalse({"RELIC_ORG", "RELIC_MEMBER"} & set(sent["env_keys"]))
        self.assertIn("CLAUDE_CODE_MAX_OUTPUT_TOKENS", sent["env_keys"])

    def test_an_output_limit_failure_is_kept_and_the_next_call_proves_one_lemma(self):
        self.plan({"kind": "max_output"}, {"kind": "ok", "text": "Lemma A\nproof"})
        self.run_once()
        [first] = self.calls()
        self.assertEqual((first["status"], first["error_kind"], first["recovery"]["kind"]),
                         ("failed", "max_output", "split"))
        self.assertIn("exceeded the 12000 output token maximum", first["error"])  # the client's own words
        self.run_once()
        second = self.calls()[1]
        self.assertEqual(second["status"], "returned")
        prompt = self.prompts()[1]["prompt"]
        self.assertIn("exactly ONE lemma: lemma A", prompt)
        queue = research.get_project(self.store, self.oid)["seats"]["prover"]["split"]
        self.assertEqual(queue, ["lemma B"])  # lemma A was done

    def test_output_limit_failures_in_a_row_pause_the_member(self):
        self.plan(*[{"kind": "max_output"}] * 4)
        for _ in range(4):  # three failures in a row; the fourth runner pauses the member instead of a fourth call
            self.run_once()
        self.assertTrue(research_budget.holds(self.store, self.store.get(self.oid), "main", "prover", "fake"))
        self.assertTrue(any("paused" in m for m in self.messages("lead")))
        with self.assertRaisesRegex(OrgError, "held: .*Nothing was started"):  # a held seat starts no runner
            self.run_once()
        self.assertEqual(len(self.calls()), 3)

    def test_a_started_runner_holds_the_seat_before_it_runs(self):
        # op=run reserves the seat's slot for the runner it starts; the slot belongs to that runner alone
        sleeper = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        self.addCleanup(sleeper.kill)
        alive, began = runner.process_start(sleeper.pid)
        research_calls.ensure(self.store)
        with self.store.db() as db:
            db.execute("INSERT OR REPLACE INTO research_runners(org_id, project, member, pid, pid_started, mode, state, "
                       "reason, started_at, heartbeat, calls, max_calls, ended_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                       (self.oid, "main", "prover", sleeper.pid, began, "once", "starting", "starting:abc",
                        time.time(), time.time(), 0, 1, None))
        self.assertTrue(research_calls.runner_row(self.store, self.oid, "main", "prover")["alive"])
        with self.assertRaisesRegex(OrgError, "already has a runner"):
            self.run_once()
        with self.assertRaisesRegex(OrgError, "already has a runner"):
            research_calls.claim_runner(self.store, self.oid, "main", "prover", "once", 1, claim="other")
        research_calls.claim_runner(self.store, self.oid, "main", "prover", "once", 1, claim="abc")
        row = research_calls.runner_row(self.store, self.oid, "main", "prover")
        self.assertEqual((row["pid"], row["state"]), (os.getpid(), "running"))

    def test_sign_in_or_billing_refusals_stop_without_a_retry(self):
        self.plan({"kind": "auth"}, {"kind": "ok", "text": "never"})
        self.run_once()
        out = self.run_once()
        self.assertIn("not retried", out["reason"])
        self.assertEqual(len(self.calls()), 1)
        self.assertTrue(any("Failed to authenticate" in m for m in self.messages(HUMAN)))

    def test_a_lost_call_is_retried_once_and_named_as_the_retry(self):
        self.plan({"kind": "crash"}, {"kind": "crash"}, {"kind": "ok", "text": "never"})
        self.run_once()
        self.run_once()
        out = self.run_once()
        first, second = self.calls()
        self.assertEqual((first["status"], second["status"]), ("lost", "lost"))
        self.assertEqual((second["iteration"], second["attempt"], second["parent"], second["purpose"]),
                         (first["iteration"], 2, first["id"], "retry"))
        self.assertIn("twice", out["reason"])

    def test_an_empty_answer_is_not_retried_blindly(self):
        self.plan({"kind": "empty"}, {"kind": "ok", "text": "never"})
        self.run_once()
        out = self.run_once()
        self.assertEqual(self.calls()[0]["status"], "empty")
        self.assertIn("waited for new input", out["reason"])
        self.assertEqual(len(self.calls()), 1)

    def test_a_full_candidate_stops_the_runner_and_asks_for_independent_checks(self):
        self.plan({"kind": "ok", "text": "FULL_CANDIDATE: the whole statement\n..."})
        out = self.run_once()
        item = self.r(LEAD, "read", ref=self.calls()[0]["result"])
        self.assertEqual(item["kind"], "candidate")
        self.assertIn("candidate", out["reason"])
        self.assertTrue(any("full-proof candidate" in m for m in self.messages(HUMAN)))

    def test_a_call_gets_what_it_is_to_judge_and_its_review_is_recorded_as_one(self):
        lean = Path(self.tmp.name) / "whole.lean"
        lean.write_text("theorem whole : True := trivial -- step 2 uses D(N)^2 <= N\n", encoding="utf-8")
        self.r(LEAD, "submit", kind="candidate", title="Whole proof", statement="for all even N > 2",
               body="Step 1 ... Step 2 bounds D(N)^2 by N.", files=[str(lean)])
        self.plan({"kind": "ok", "text": "REVIEW F1@1 refute\nStep 2 fails at N = 3: D(3) = 2, so D(3)^2 = 4 > 3."})
        self.run_once()
        prompt = self.prompts()[0]["prompt"]
        self.assertIn("Results of others you have not judged yet", prompt)
        self.assertIn("Step 2 bounds D(N)^2 by N.", prompt)  # the text itself, not only its title
        self.assertIn("step 2 uses D(N)^2 <= N", prompt)  # and its Lean file: a call cannot open files
        [review] = research.read(self.store, self.store.get(self.oid), LEAD, {"ref": "F1"})["reviews"]
        self.assertEqual((review["reviewer"], review["verdict"]), ("prover", "refute"))
        self.assertIn("D(3)^2 = 4 > 3", review["body"])
        self.assertEqual(research.read(self.store, self.store.get(self.oid), LEAD, {"ref": "F1"})["state"], "refuted")
        self.assertEqual(self.calls()[0]["result"], review["id"])
        self.plan({"kind": "ok", "text": "Lemma B\nproof"})
        self.run_once()
        self.assertNotIn("Whole proof", self.prompts()[-1]["prompt"].split("Results of others")[-1]
                         if "Results of others" in self.prompts()[-1]["prompt"] else "")

    def test_a_candidate_one_reviewer_accepted_still_goes_to_the_others(self):
        self.store.join("s-third", self.oid, "third")
        self.r("s-third", "submit", kind="candidate", title="Whole proof", statement="all N", body="the full argument")
        self.r(LEAD, "review", ref="F1", verdict="accept", body="checked every step")
        self.plan({"kind": "ok", "text": "REVIEW F1@1 accept\nre-did step 2 by hand"})
        self.run_once()
        self.assertIn("the full argument", self.prompts()[0]["prompt"])
        reviews = research.read(self.store, self.store.get(self.oid), LEAD, {"ref": "F1"})["reviews"]
        self.assertEqual([(r["reviewer"], r["verdict"]) for r in reviews], [("lead", "accept"), ("prover", "accept")])

    def test_blocked_becomes_an_open_gap(self):
        self.plan({"kind": "ok", "text": "BLOCKED: need the sieve bound for squares\n..."})
        out = self.run_once()
        item = self.r(LEAD, "read", ref=self.calls()[0]["result"])
        self.assertEqual((item["kind"], item["title"]), ("gap", "BLOCKED: need the sieve bound for squares"))
        self.assertIn("new input", out["reason"])

    def test_a_call_is_never_replayed_and_a_seat_has_one_runner(self):
        seat = research_calls.seat_config(research.get_project(self.store, self.oid), "prover")
        research_calls.open_call(self.store, self.oid, "main", "prover", seat, 7)
        with self.assertRaisesRegex(OrgError, "never replayed"):
            research_calls.open_call(self.store, self.oid, "main", "prover", seat, 7)
        research_calls.open_call(self.store, self.oid, "main", "prover", seat, 7, attempt=2, parent="C1")
        sleeper = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
        try:
            from relic_core import runner
            alive, began = runner.process_start(sleeper.pid)
            with self.store.db() as db:
                db.execute("INSERT OR REPLACE INTO research_runners(org_id, project, member, pid, pid_started, mode, "
                           "state, started_at, heartbeat) VALUES(?,?,?,?,?,?,?,?,?)",
                           (self.oid, "main", "prover", sleeper.pid, began, "continuous", "running", time.time(),
                            time.time()))
            with self.assertRaisesRegex(OrgError, "already has a runner"):
                self.run_once()
        finally:
            sleeper.kill()

    def test_the_budget_holds_a_call_before_it_starts_and_writes_it_down_once(self):
        self.r(LEAD, "project", budget={"accounts": {"fake": {"ceiling": 50, "reader": "manual"}}})
        research_budget.record(self.store, "fake", "week", 55, time.time() + 86400, "test")
        self.plan({"kind": "ok", "text": "never"})
        out = self.run_once()
        self.assertIn("ceiling", out["reason"])
        self.run_once()
        blocked = [c for c in self.calls() if c["status"] == "blocked"]
        self.assertEqual(len(blocked), 1)
        self.assertEqual(blocked[0]["error_kind"], "ceiling")
        self.assertEqual(self.prompts(), [])  # no client was started
        budget = self.r(LEAD, "budget")["accounts"][0]
        self.assertEqual((budget["account"], budget["gate"]["reason"]), ("fake", "ceiling"))

    def test_a_budget_without_a_reset_stops_at_the_reset_of_the_week_it_runs_in(self):
        self.r(LEAD, "project", budget={})  # no limit of its own: the quick start's first budget
        resets = time.time() + 86400
        research_budget.record(self.store, "fake", "week", 10, resets, "test")
        self.plan({"kind": "ok", "text": "引理 A：D(3)=2\n证明：3 的唯一奇素因子是 3。"})
        first = self.run_once()
        self.assertNotIn("budget", first["reason"])
        kept = self.r(LEAD, "project")["settings"]["budget"]["accounts"]["fake"]
        self.assertEqual((kept["reset"], kept["reset_from"]), (iso(resets), "reading"))
        research_budget.record(self.store, "fake", "week", 1, resets + 7 * 86400, "test")  # the window rolled over
        self.plan({"kind": "ok", "text": "never"})
        out = self.run_once()
        self.assertIn("reset_boundary", out["reason"])
        self.assertEqual(len([c for c in self.calls() if c["status"] != "blocked"]), 1)  # no call in the new week

    def test_a_running_call_stops_when_the_budget_runs_out(self):
        research_calls.BUDGET_EVERY = research_calls.BUDGET_NEAR = 0.3
        self.r(LEAD, "project", budget={"accounts": {"fake": {"ceiling": 50, "reader": "manual"}}})
        research_budget.record(self.store, "fake", "week", 40, time.time() + 86400, "test")
        self.plan({"kind": "sleep", "seconds": 8, "text": "too late"})
        timer = threading.Timer(1.5, lambda: research_budget.record(self.store, "fake", "week", 51,
                                                                   time.time() + 86400, "test"))
        timer.start()
        out = self.run_once()
        [c] = self.calls()
        self.assertEqual(c["status"], "stopped")
        self.assertIn("budget (ceiling)", c["error"])
        self.assertIn("budget", out["reason"])

    def test_a_pause_that_ends_running_calls_stops_the_call_now(self):
        self.plan({"kind": "sleep", "seconds": 8, "text": "too late"})
        timer = threading.Timer(1.0, lambda: research_budget.pause(
            self.store, self.store.get(self.oid), HUMAN,
            {"scope": "project", "reason": "I need the machine", "stop_running": True}))
        timer.start()
        self.run_once()
        [c] = self.calls()
        self.assertEqual(c["status"], "stopped")
        self.assertIn("pause", c["error"])

    def test_a_quiet_call_is_reported_once_and_never_ended_for_it(self):
        self.r(LEAD, "project", seats={"prover": {"harness": "fake", "stall_after": 1}})
        self.plan({"kind": "quiet", "seconds": 3, "text": "slow but fine"})
        self.run_once()
        [c] = self.calls()
        self.assertEqual(c["status"], "returned")
        told = [m for m in self.messages("lead") if "no activity" in m]
        self.assertEqual(len(told), 1)

    def test_a_call_left_by_a_dead_runner_is_finished_from_its_output_not_started_again(self):
        seat = research_calls.seat_config(research.get_project(self.store, self.oid), "prover")
        cid = research_calls.open_call(self.store, self.oid, "main", "prover", seat, 1)
        out_path = Path(self.tmp.name) / "orphan.jsonl"
        out_path.write_text(json.dumps({"type": "result", "is_error": False, "result": "Orphan lemma\nproof",
                                        "usage": {}, "modelUsage": {"m-answered": {}}}) + "\n", encoding="utf-8")
        research_calls._update(self.store, self.oid, cid, status="started", pid=999999, started_at=time.time(),
                               output_path=str(out_path))
        self.plan({"kind": "ok", "text": "next"})
        self.run_once()
        calls = self.calls()
        self.assertEqual(calls[0]["status"], "returned")
        self.assertEqual(self.r(LEAD, "read", ref=calls[0]["result"])["title"], "Orphan lemma")
        self.assertEqual(calls[1]["iteration"], 2)  # the next iteration, never the orphan's again


class Clients(unittest.TestCase):
    def test_each_client_runs_once_without_tools_sessions_or_extra_routes(self):
        tmp = Path(tempfile.mkdtemp())
        prompt = tmp / "p.md"
        prompt.write_text("the task", encoding="utf-8")
        with mock.patch("relic_core.platform_support.find_executable", side_effect=lambda name: name + ".exe"):
            claude, stdin = research_calls.command_for({"harness": "claude-code", "model": "claude-fable-5-2",
                                                        "effort": "max"}, tmp, prompt)
            self.assertEqual(stdin, "the task")
            for flag in ("--print", "stream-json", "--include-partial-messages", "--strict-mcp-config",
                         "--no-session-persistence", "dontAsk"):
                self.assertIn(flag, claude)
            self.assertEqual(claude[claude.index("--tools") + 1], "")
            codex, stdin = research_calls.command_for({"harness": "codex", "model": "gpt-6.1-sol", "effort": "xhigh"},
                                                      tmp, prompt)
            self.assertEqual(codex[:3], ["codex.exe", "exec", "--json"])
            self.assertIn("read-only", codex)
            self.assertIn("model_reasoning_effort=xhigh", codex)
            agy, stdin = research_calls.command_for({"harness": "antigravity", "model": "gemini-4-neon-xhigh",
                                                     "effort": "xhigh"}, tmp, prompt)
            self.assertIsNone(stdin)
            self.assertEqual((tmp / "task.md").read_text(encoding="utf-8"), "the task")
            self.assertIn("plan", agy)
        env = research_calls.client_env({"harness": "claude-code", "max_output": 12000})
        self.assertEqual(env["CLAUDE_CODE_MAX_OUTPUT_TOKENS"], "12000")

    def test_what_each_client_wrote_is_read_back(self):
        tmp = Path(tempfile.mkdtemp())
        codex = tmp / "codex.jsonl"
        codex.write_text("\n".join(json.dumps(e) for e in [
            {"type": "thread.started", "thread_id": "t-1"}, {"type": "turn.started"},
            {"type": "item.completed", "item": {"type": "agent_message", "text": "A lemma"}},
            {"type": "turn.completed", "usage": {"input_tokens": 5, "output_tokens": 7}}]), encoding="utf-8")
        out = research_calls.parse_output("codex", codex)
        self.assertEqual((out["text"], out["session"], out["usage"]["output_tokens"]), ("A lemma", "t-1", 7))
        agy = tmp / "agy.jsonl"
        agy.write_text(json.dumps({"conversation_id": "c-1", "status": "SUCCESS", "response": "An answer",
                                   "usage": {"output_tokens": 9}}), encoding="utf-8")
        out = research_calls.parse_output("antigravity", agy)
        self.assertEqual((out["text"], out["session"], out["returned_model"]), ("An answer", "c-1", None))
        # agy 1.5 wraps each event (recorded 2026-12-13 from agy 1.5.30, text shortened)
        agy.write_text("\n".join(json.dumps(e) for e in [
            {"event": "init", "conversation_id": "c-2", "init": {"model": "gemini-4-hydrogen-low"}},
            {"event": "step_update", "step_update": {"conversation_id": "c-2", "step_index": 3, "state": "ACTIVE",
                                                     "step_type": "agent_response", "text_delta": "No counter"}},
            {"event": "result", "result": {"conversation_id": "c-2", "status": "SUCCESS",
                                           "response": "No counterexample exists.\n", "usage": {"output_tokens": 729}}}]),
            encoding="utf-8")
        out = research_calls.parse_output("antigravity", agy)
        self.assertEqual((out["text"], out["session"], out["usage"]["output_tokens"], out["error"]),
                         ("No counterexample exists.\n", "c-2", 729, ""))
        self.assertEqual(research_calls.error_kind("API Error: Claude's response exceeded the 12000 output token "
                                                   "maximum."), "max_output")
        self.assertEqual(research_calls.error_kind("Failed to authenticate. API Error: 403 预扣费额度失败"), "auth")


if __name__ == "__main__":
    unittest.main()
