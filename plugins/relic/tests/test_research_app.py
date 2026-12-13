"""The research workbench in the Relic App: each seat's duties, where it runs, the model asked for and the one that
answered (unknown when the client did not say), its state and errors, and an unavailable member with its reason; the
person's actions (trust a verifier, pause and resume, reveal a round, write the report); templates previewed and
imported from the App."""
import json
import os
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import research_views, web  # noqa: E402
from relic_core import api, research, research_budget, research_calls, wake  # noqa: E402
from relic_core.store import HUMAN, Store  # noqa: E402

LEAD, PROVER = "s-lead", "s-prover"
GOLDBACH = ROOT / "templates" / "goldbach-campaign"


class Workbench(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.saved = dict(os.environ)
        os.environ["RELIC_HOME"] = str(Path(self.tmp.name) / "relic")
        os.environ["RELIC_LANG"] = "zh-CN"
        os.environ["RELIC_RESEARCH_INLINE"] = "1"
        os.environ["CLAUDE_CONFIG_DIR"] = str(Path(self.tmp.name) / "claude")
        self.store = Store()
        self.oid = self.store.create(LEAD, "Lab", "prove it", "lead")["id"]
        self.store.join(PROVER, self.oid, "prover")
        self.store.add_seat(self.oid, "skeptic", "反例搜索")
        self.retry = mock.patch.object(wake, "schedule_retry", lambda org_id, delay: None)
        self.retry.start()
        self.app, self.server = web.serve(0, store=self.store, write_info=True)
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True).start()
        self.base = "http://127.0.0.1:%d" % self.app.port

    def tearDown(self):
        self.app.stopping.set()
        self.app.hub.shutdown()
        self.server.shutdown()
        self.server.server_close()
        self.retry.stop()
        os.environ.clear()
        os.environ.update(self.saved)
        self.tmp.cleanup()

    def call(self, path, body=None):
        headers = {"Content-Type": "application/json", "X-Relic-Token": self.app.token}
        data = json.dumps(body).encode("utf-8") if body is not None else None
        request = urllib.request.Request(self.base + path, data=data, headers=headers, method="POST" if data else "GET")
        try:
            with urllib.request.urlopen(request, timeout=20) as reply:
                return reply.status, json.loads(reply.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            with error:
                return error.code, json.loads(error.read().decode("utf-8"))

    def r(self, actor, op, **a):
        return api.call(self.store, "research", dict(a, op=op, actor=actor))

    def test_an_organization_without_research_says_how_it_starts(self):
        code, out = self.call("/api/org/%s/research" % self.oid)
        self.assertEqual(code, 200)
        self.assertTrue(out["empty"])
        self.assertIn("research op=submit", out["text"])

    def test_each_seat_shows_where_it_runs_which_model_answered_and_why_one_cannot_work(self):
        self.r(LEAD, "project", seats={"prover": {"harness": "claude-code", "model": "claude-fable-5-2",
                                                  "duties": "一次只推进一个引理"}})
        seat = research_calls.seat_config(research.get_project(self.store, self.oid), "prover")
        done = research_calls.open_call(self.store, self.oid, "main", "prover", seat, 1)
        research_calls._update(self.store, self.oid, done, status="returned", started_at=time.time() - 60,
                               ended_at=time.time(), returned_model=None)
        running = research_calls.open_call(self.store, self.oid, "main", "prover", seat, 2)
        research_calls._update(self.store, self.oid, running, status="started", started_at=time.time() - 4000,
                               last_activity=time.time() - 3700, activity_source="output", pid=os.getpid())
        with mock.patch("relic_core.platform_support.find_executable", return_value=None):
            code, out = self.call("/api/org/%s/research" % self.oid)
        self.assertEqual(code, 200)
        seats = {s["member"]: s for s in out["seats"]}
        prover = seats["prover"]
        self.assertEqual((prover["surface"], prover["surface_label"], prover["duties"]),
                         ("calls", "一次性调用", "一次只推进一个引理"))
        self.assertEqual((prover["requested_model"], prover["state"], prover["state_label"]),
                         ("claude-fable-5-2", "started", "已启动"))
        self.assertTrue(prover["quiet"] and prover["maybe_stalled"])
        self.assertEqual(prover["activity_source"], "output")
        self.assertIn("没有 Claude Code 的客户端", prover["unavailable"])  # an unavailable member and why
        self.assertEqual((seats["skeptic"]["surface"], seats["skeptic"]["state"]), ("unstarted", "unstarted"))
        self.assertIn("还没有会话", seats["skeptic"]["unavailable"])
        # no transcript tells where the lead's session runs: unknown, never a guess
        self.assertEqual((seats["lead"]["surface"], seats["lead"]["surface_label"]), ("unknown", "未知"))
        research_calls._update(self.store, self.oid, running, status="returned", ended_at=time.time(),
                               returned_model=None)
        code, out = self.call("/api/org/%s/research" % self.oid)
        prover = {s["member"]: s for s in out["seats"]}["prover"]
        self.assertEqual((prover["state_label"], prover["returned_model_label"]), ("已返回", "未知"))

    def test_results_rounds_checks_and_budget_are_listed_with_their_words(self):
        week_end = int(time.time()) + 86400
        self.r(LEAD, "project", review={"mode": "blind", "reveal": "leader"},
               budget={"accounts": {"claude": {"ceiling": 40, "reset": week_end}}},
               verifiers={"lean": {"kind": "lean", "command": ["lean", "{file}"]}})
        self.r(PROVER, "submit", title="Base", statement="for all N")
        self.r(LEAD, "submit", kind="counterexample", title="N = 3", statement="4 > 3")
        self.r(LEAD, "review", ref="F1", verdict="refute", counterexample="F2", body="fails at N = 3")
        self.r(LEAD, "round", action="open", members=["prover"], reveal="leader")
        self.r(PROVER, "submit", title="Sealed answer", statement="x")
        research_budget.record(self.store, "claude", "week", 45, week_end, "manual")
        code, out = self.call("/api/org/%s/research" % self.oid)
        items = {i["ref"].partition("@")[0]: i for i in out["items"]}
        self.assertEqual((items["F1"]["state_label"], items["F2"]["kind_label"]), ("被反驳", "反例"))
        self.assertTrue(items["F3"]["sealed"])  # the person sees sealed results, marked
        self.assertEqual(out["chains"][0]["original"]["ref"], "F1@1")
        self.assertEqual(out["counts"]["untrusted"], 1)
        [claude] = [b for b in out["budget"] if b["account"] == "claude"]
        self.assertEqual((claude["gate_ok"], claude["gate_reason"]), (False, "ceiling"))
        code, out = self.call("/api/org/%s/research/item?ref=F1" % self.oid)
        self.assertEqual(out["reviews"][0]["verdict_label"], "反驳")

    def test_the_persons_actions(self):
        self.r(LEAD, "project", verifiers={"lean": {"kind": "lean", "command": ["lean", "{file}"]}})
        code, out = self.call("/api/org/%s/research/trust" % self.oid, {"verifier": "lean"})
        self.assertEqual((code, out["trusted"]), (200, True))
        code, out = self.call("/api/org/%s/research/pause" % self.oid, {"scope": "project", "reason": "我在用电脑"})
        self.assertEqual(code, 200)
        self.assertEqual(self.r(LEAD, "resume")["lifted"], [])  # a member never lifts the person's pause
        code, out = self.call("/api/org/%s/research/resume" % self.oid, {})
        self.assertEqual(len(out["lifted"]), 1)
        self.r(LEAD, "round", action="open", members=["prover"], reveal="leader")
        code, out = self.call("/api/org/%s/research/reveal" % self.oid, {"round": "B1"})
        self.assertEqual(out["round"]["status"], "revealed")
        code, out = self.call("/api/org/%s/research/report" % self.oid, {})
        self.assertTrue(Path(out["report"]).is_file())

    def test_templates_are_previewed_and_imported_from_the_app(self):
        code, out = self.call("/api/templates")
        self.assertIn("goldbach-campaign", [t["id"] for t in out["templates"]])
        answers = json.loads((GOLDBACH / "examples" / "offline" / "answers.json").read_text(encoding="utf-8"))
        answers.update(workspace=str(Path(self.tmp.name) / "ws"),
                       statement_lean=(GOLDBACH / "examples" / "offline" / "target.lean").read_text(encoding="utf-8"))
        code, preview = self.call("/api/templates/preview", {"id": "goldbach-campaign", "answers": answers})
        self.assertEqual((code, preview["problems"]), (200, []))
        before = len(self.store.list_orgs())
        code, made = self.call("/api/templates/import", {"id": "goldbach-campaign", "answers": answers})
        self.assertEqual(code, 200, made)
        self.assertEqual(len(self.store.list_orgs()), before + 1)
        code, out = self.call("/api/org/%s/research" % made["org_id"])
        self.assertEqual(out["project"]["review"], "blind")


if __name__ == "__main__":
    unittest.main()
