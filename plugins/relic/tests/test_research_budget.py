"""Budgets for research calls, with readings made up for each case: too little left, the weekly reset passing, calls
already running on the account, a stale reading, a five-hour wait, extra billing, and pauses that the person set or a
member set, lifted by scope."""
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from relic_core import api, research_budget as budget  # noqa: E402
from relic_core.store import HUMAN, OrgError, Store, iso  # noqa: E402

LEAD, PROVER = "s-lead", "s-prover"
NOW = 1_800_000_000.0
RESET = NOW + 3 * 86400


def reading(used, at=NOW, resets=RESET, raw=None):
    return {"used": used, "at": at, "resets_at": resets, "raw": raw or {}}


class Gate(unittest.TestCase):
    rule = budget.rule_for({"budget": {"accounts": {"claude": {"baseline": 11, "allow": 50, "reset": iso(RESET)}}}},
                           "claude")

    def test_the_rule_takes_the_baseline_plus_what_the_project_may_add(self):
        self.assertEqual(self.rule["ceiling"], 61)
        self.assertTrue(self.rule["require_reading"])
        self.assertTrue(self.rule["stop_at_reset"])

    def test_the_tighter_of_what_is_left_and_what_is_allowed(self):
        ok = budget.gate(self.rule, reading(40), None, NOW)
        self.assertTrue(ok["ok"])
        self.assertEqual(ok["left"], 21.0)  # min(100 - 40, 61 - 40)
        loose = budget.rule_for({"budget": {"accounts": {"claude": {"ceiling": 120}}}}, "claude")
        self.assertEqual(budget.gate(loose, reading(95), None, NOW)["left"], 5.0)  # the account's own limit is tighter

    def test_too_little_left_stops_calls(self):
        out = budget.gate(self.rule, reading(61.2), None, NOW)
        self.assertEqual((out["ok"], out["reason"]), (False, "ceiling"))

    def test_no_call_runs_into_the_next_week(self):
        out = budget.gate(self.rule, reading(30), None, RESET + 10)
        self.assertEqual((out["ok"], out["reason"]), (False, "reset_boundary"))
        rolled = budget.gate(self.rule, reading(2, resets=RESET + 7 * 86400), None, NOW)  # the window rolled over
        self.assertEqual(rolled["reason"], "reset_boundary")
        keep_going = budget.rule_for({"budget": {"accounts": {"claude": {"ceiling": 61, "reset": iso(RESET),
                                                                         "stop_at_reset": False}}}}, "claude")
        self.assertTrue(budget.gate(keep_going, reading(2, resets=RESET + 7 * 86400), None, NOW)["ok"])

    def test_a_stale_reading_holds_the_calls_a_limit_protects(self):
        out = budget.gate(self.rule, reading(30, at=NOW - 2 * 3600), None, NOW)
        self.assertEqual((out["ok"], out["reason"]), (False, "unknown"))
        self.assertIn("not enforced", out["detail"])
        free = budget.rule_for({}, "claude")  # no limit set: the call may start, its use is unknown
        unknown = budget.gate(free, None, None, NOW)
        self.assertEqual((unknown["ok"], unknown["reason"]), (True, "unknown"))

    def test_the_five_hour_window_and_concurrency_make_calls_wait(self):
        floor = dict(self.rule, five_hour_floor=10)
        out = budget.gate(floor, reading(30), reading(95, resets=NOW + 1800), NOW)
        self.assertEqual((out["ok"], out["reason"], out["wait_until"]), (False, "five_hour", NOW + 1800))
        busy = budget.gate(self.rule, reading(30), None, NOW, running=1)
        self.assertEqual((busy["ok"], busy["reason"]), (False, "concurrency"))
        self.assertTrue(budget.gate(dict(self.rule, max_concurrent=2), reading(30), None, NOW, running=1)["ok"])

    def test_extra_billing_keeps_subscription_calls_stopped(self):
        out = budget.gate(self.rule, reading(30, raw={"extra_usage_enabled": True}), None, NOW)
        self.assertEqual((out["ok"], out["reason"]), (False, "extra_billing"))


class KeptReset(unittest.TestCase):
    """A budget that names no reset ({} included) is made for the week it first runs in."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.saved = dict(os.environ)
        os.environ["RELIC_HOME"] = str(Path(self.tmp.name) / "relic")
        self.store = Store()
        self.oid = self.store.create(LEAD, "Lab", "prove it", "lead")["id"]
        api.call(self.store, "research", {"op": "project", "actor": LEAD, "budget": {}})

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self.saved)
        self.tmp.cleanup()

    def rule(self, account="codex"):
        from relic_core import research
        proj = research.get_project(self.store, self.oid, "main")
        return budget.rule_for(proj, account), proj

    def keep(self, rule, week, account="codex"):
        return budget.pin_reset(self.store, self.oid, "main", account, rule, week, now_ts=NOW)

    def test_the_first_fresh_reading_gives_the_reset_and_the_next_week_stops_the_calls(self):
        rule, _ = self.rule()
        self.assertIsNone(rule.get("reset"))
        self.assertEqual(self.keep(rule, reading(30))["reset"], iso(RESET))
        kept, proj = self.rule()
        self.assertEqual((kept["reset"], proj["budget"]["accounts"]["codex"]["reset_from"]), (iso(RESET), "reading"))
        self.assertFalse(kept["require_reading"])  # still no limit of its own
        self.assertTrue(budget.gate(kept, reading(30), None, NOW)["ok"])
        self.assertEqual(budget.gate(kept, reading(2, resets=RESET + 7 * 86400), None, NOW)["reason"], "reset_boundary")
        self.assertEqual(budget.gate(kept, reading(30), None, RESET + 10)["reason"], "reset_boundary")
        later = self.keep(kept, reading(2, resets=RESET + 7 * 86400))  # a later week never moves the kept reset
        self.assertEqual(later["reset"], iso(RESET))

    def test_nothing_is_kept_without_a_fresh_reading_of_this_week_or_when_the_person_set_it(self):
        rule, _ = self.rule()
        for week in (None, reading(30, at=NOW - 7 * 3600), reading(30, resets=NOW - 60), reading(30, resets=None)):
            self.assertIsNone(self.keep(rule, week).get("reset"))
        self.assertIsNone(self.keep(dict(rule, stop_at_reset=False), reading(30)).get("reset"))
        named = dict(rule, reset=iso(RESET + 3600))
        self.assertEqual(self.keep(named, reading(30))["reset"], iso(RESET + 3600))
        self.assertNotIn("accounts", self.rule()[1]["budget"])  # the project's budget is unchanged

    def test_each_account_keeps_its_own_week_and_the_rest_of_its_rule(self):
        api.call(self.store, "research", {"op": "project", "actor": LEAD,
                                          "budget": {"accounts": {"claude": {"ceiling": 80, "reader": "oauth"}}}})
        rule, _ = self.rule("claude")
        self.keep(rule, reading(30, resets=RESET + 600), account="claude")
        self.keep(self.rule()[0], reading(30))
        _, proj = self.rule()
        accounts = proj["budget"]["accounts"]
        self.assertEqual(accounts["claude"], {"ceiling": 80, "reader": "oauth", "reset": iso(RESET + 600),
                                              "reset_from": "reading"})
        self.assertEqual(accounts["codex"]["reset"], iso(RESET))


class Readers(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.saved = dict(os.environ)
        os.environ["RELIC_HOME"] = str(Path(self.tmp.name) / "relic")
        os.environ["CLAUDE_CONFIG_DIR"] = str(Path(self.tmp.name) / "claude")
        self.store = Store()

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self.saved)
        self.tmp.cleanup()

    def test_antigravity_quotas_by_model_group(self):
        answer = {"command": {"data": {"groups": [
            {"name": "Gemini Models", "buckets": [
                {"id": "gemini-weekly", "window": "weekly", "remaining_fraction": 0.73, "reset_time": "2026-12-19T22:17:34Z"},
                {"id": "gemini-5h", "window": "5h", "remaining_fraction": 0.9, "reset_time": "2026-12-13T13:31:46Z"}]},
            {"name": "Claude and GPT models", "buckets": [
                {"id": "3p-weekly", "window": "weekly", "remaining_fraction": 0.5, "reset_time": "2026-12-19T19:26:25Z"}]}]}}}

        class Done:
            stdout = json.dumps(answer)

        from unittest import mock
        with mock.patch("relic_core.platform_support.find_executable", return_value="agy"):
            found = budget.read_antigravity(self.store, run=lambda *a, **k: Done())
        self.assertEqual(sorted(found), [("antigravity:3p", "week", 50.0), ("antigravity:gemini", "5h", 10.0),
                                         ("antigravity:gemini", "week", 27.0)])
        self.assertEqual(budget.latest(self.store, "antigravity:gemini", "week")["used"], 27.0)

    def test_claude_is_read_only_with_its_own_login_and_the_token_goes_nowhere_else(self):
        home = Path(os.environ["CLAUDE_CONFIG_DIR"])
        home.mkdir()
        (home / ".credentials.json").write_text(json.dumps({"claudeAiOauth": {"accessToken": "tok-123"}}))
        seen = {}

        class Reply:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read(self):
                return json.dumps({"seven_day": {"utilization": 42.5, "resets_at": "2026-12-18T23:00:00Z"},
                                   "five_hour": {"utilization": 3}, "extra_usage": {"is_enabled": False}}).encode()

        def opener(request, timeout):
            seen["url"] = request.full_url
            seen["auth"] = request.get_header("Authorization")
            return Reply()

        found = budget.read_claude(self.store, opener=opener)
        self.assertEqual(seen["url"], budget.USAGE_URL)
        self.assertEqual(seen["auth"], "Bearer tok-123")
        self.assertIn(("claude", "week", 42.5), found)
        stored = budget.latest(self.store, "claude", "week")
        self.assertNotIn("tok-123", json.dumps(stored))
        self.assertIs(stored["raw"]["extra_usage_enabled"], False)

    def test_refresh_uses_a_reader_only_where_the_rule_allows_it(self):
        calls = []
        budget.READERS["oauth"], saved = (lambda store: calls.append("oauth")), budget.READERS["oauth"]
        try:
            budget.refresh(self.store, "claude", {})
            self.assertEqual(calls, [])  # Claude's login is used only with the person's consent (reader: oauth)
            budget.refresh(self.store, "claude", {"reader": "oauth"})
            self.assertEqual(calls, ["oauth"])
        finally:
            budget.READERS["oauth"] = saved


class Pauses(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.saved = dict(os.environ)
        os.environ["RELIC_HOME"] = str(Path(self.tmp.name) / "relic")
        self.store = Store()
        self.oid = self.store.create(LEAD, "Lab", "prove it", "lead")["id"]
        self.store.join(PROVER, self.oid, "prover")

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self.saved)
        self.tmp.cleanup()

    def r(self, actor, op, **args):
        return api.call(self.store, "research", dict(args, op=op, actor=actor))

    def holds(self, member="prover", account="claude"):
        return budget.holds(self.store, self.store.get(self.oid), "main", member, account)

    def test_a_pause_holds_its_scope_only(self):
        self.r(LEAD, "pause", scope="member", member="prover", reason="rewrite the plan first")
        self.assertTrue(self.holds())
        self.assertEqual(self.holds(member="lead"), [])
        self.r(LEAD, "pause", scope="account", account="codex", reason="codex week nearly used")
        self.assertTrue(self.holds(member="lead", account="codex"))
        self.assertEqual(self.holds(member="lead"), [])
        with self.assertRaisesRegex(OrgError, "reason"):
            self.r(LEAD, "pause", scope="project")

    def test_members_never_lift_the_persons_pause(self):
        org = self.store.get(self.oid)
        budget.pause(self.store, org, HUMAN, {"scope": "project", "reason": "I am using the computer"})
        out = self.r(LEAD, "resume")
        self.assertEqual(out["lifted"], [])
        self.assertIn("the person set them", out["note"])
        self.assertTrue(self.holds())
        budget.resume(self.store, org, HUMAN, {})
        self.assertEqual(self.holds(), [])

    def test_a_member_pauses_and_resumes_its_own_calls_but_not_others(self):
        self.r(PROVER, "pause", scope="member", member="prover", reason="stuck on a lemma")
        with self.assertRaisesRegex(OrgError, "leader pauses"):
            self.r(PROVER, "pause", scope="member", member="lead", reason="no")
        self.r(PROVER, "resume", scope="member", member="prover")
        self.assertEqual(self.holds(), [])

    def test_a_pause_with_an_end_ends_by_itself(self):
        org = self.store.get(self.oid)
        budget.pause(self.store, org, LEAD and "lead", {"scope": "project", "reason": "five-hour window",
                                                         "until": "90m"})
        self.assertTrue(self.holds())
        self.assertEqual(budget.holds(self.store, org, "main", "prover", "claude", time.time() + 91 * 60), [])

    def test_stop_all_and_the_persons_stop_hold_calls_too(self):
        self.store.set_auto_wake(self.oid, False, reason="Stop all")
        self.assertTrue(any("auto-wake is off" in h for h in self.holds()))


if __name__ == "__main__":
    unittest.main()
