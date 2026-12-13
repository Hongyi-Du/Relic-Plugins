"""The research workbench fixture both native clients are tested against.

Runs a small research project on the real kernel in a temporary Relic folder (a refutation and its revision, a blind
round, a call seat with a failed call, a pause, an untrusted verifier, budget readings), takes the workbench view the
App serves (GET /api/org/<org>/research, its "view"), and writes two files under native/fixtures:

- research-workbench.<lang>.json: the view, as the clients receive it;
- research-workbench.<lang>.plan.json: the elements a client draws from it, in order (plan(view) below).

The Windows client (Relic.Core ResearchWorkbench.Plan) and the macOS client (RelicCore ResearchWorkbench.plan) must
turn the view into exactly this list: same elements, same order, same ids, same texts. Regenerate after changing the
view or the plan, and update both clients with it:

    python -X utf8 scripts/research_workbench_fixture.py
"""
import json
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugins" / "relic"
OUT = ROOT / "native" / "fixtures"
FIXED_NOW = 1797152400.0  # 2026-12-13 09:00 UTC: the fixture's clock, so it comes out the same every time


def plan(view):
    """The elements a client draws, in order: what both clients' Plan functions return for a view."""
    out = [{"kind": "subtitle", "id": "research-subtitle", "text": view["subtitle"]}]
    for n, line in enumerate(view["summary"]):
        out.append({"kind": "summary", "id": "research-summary-%d" % n, "text": line})
    for action in view["actions"]:
        out.append({"kind": "action", "id": "research-action-" + action["id"], "text": action["label"]})
    for section in view["sections"]:
        out.append({"kind": "section", "id": "research-section-" + section["id"], "text": section["title"]})
        if not section["rows"]:
            out.append({"kind": "empty", "id": "research-empty-" + section["id"], "text": section["empty"]})
        for row in section["rows"]:
            rid = "research-row-" + row["id"]
            out.append({"kind": "row", "id": rid, "text": row["title"], "dot": row["dot"]})
            for n, badge in enumerate(row["badges"]):
                out.append({"kind": "badge", "id": "%s-badge-%d" % (rid, n), "text": badge})
            for n, line in enumerate(row["lines"]):
                out.append({"kind": "line", "id": "%s-line-%d" % (rid, n), "text": line})
            if row["warn"]:
                out.append({"kind": "warn", "id": rid + "-warn", "text": row["warn"]})
            for action in row["actions"]:
                out.append({"kind": "row-action", "id": "%s-action-%s" % (rid, action["id"]), "text": action["label"]})
            if row["more"] or row.get("detail"):  # a result's own lines are loaded when its row is opened
                out.append({"kind": "more-toggle", "id": rid + "-more", "text": "more"})
                for n, line in enumerate(row["more"]):
                    out.append({"kind": "more", "id": "%s-more-%d" % (rid, n), "text": line})
    return out


def build(lang):
    sys.path.insert(0, str(PLUGIN))
    from app import research_views
    from relic_core import api, research_budget, research_calls
    from relic_core.store import Store

    store = Store()
    lead, prover = "s-lead", "s-prover"
    oid = store.create(lead, "哥德巴赫样例", "fixture", "lead")["id"]
    store.join(prover, oid, "prover")
    store.add_seat(oid, "skeptic", "反例搜索")

    def r(actor, op, **a):
        return api.call(store, "research", dict(a, op=op, actor=actor))

    r(lead, "project", title="小偶数验证", problem="小偶数的哥德巴赫验证", statement_text="每个大于 2 的偶数 N ≤ 60 都是两个素数之和",
      review={"mode": "blind", "reveal": "leader"},
      seats={"skeptic": {"harness": "fake", "model": "fake-model", "duties": "找反例", "max_output": 12000}},
      verifiers={"lean": {"kind": "lean", "command": ["lean", "{file}"]}},
      budget={"accounts": {"fake": {"ceiling": 60, "reset": int(FIXED_NOW) + 3 * 86400}}})
    r(prover, "submit", title="辅助估计", statement="D(N)^2 ≤ N", body="对所有 N 成立")
    r(lead, "submit", kind="counterexample", title="N = 3", statement="D(3)=2，D(3)^2=4>3")
    r(lead, "review", ref="F1", verdict="refute", counterexample="F2", body="N = 3 时不成立")
    r(prover, "revise", ref="F1", statement="D(N)^2 ≤ 8 log N / log 3 + 1", note="修正上界")
    r(lead, "round", action="open", members=["prover"], reveal="leader")
    r(lead, "pause", scope="member", member="skeptic", reason="样例：先停这个成员")
    seat = research_calls.seat_config(__import__("relic_core").research.get_project(store, oid), "skeptic")
    c = research_calls.open_call(store, oid, "main", "skeptic", seat, 1)
    research_calls._update(store, oid, c, status="failed", started_at=FIXED_NOW - 600, ended_at=FIXED_NOW - 540,
                           error="API Error: Claude's response exceeded the 12000 output token maximum.",
                           error_kind="max_output", recovery={"kind": "split", "why": "下一次只证一个引理"},
                           returned_model=None)
    research_budget.record(store, "fake", "week", 41.5, int(FIXED_NOW) + 3 * 86400, "manual")
    return research_views.snapshot(store, oid, lang)["view"]


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for lang in ("zh-CN", "en-US"):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            os.environ.update(RELIC_HOME=str(Path(tmp) / "relic"), RELIC_LANG=lang, RELIC_RESEARCH_INLINE="1",
                              TZ="UTC")
            if hasattr(time, "tzset"):
                time.tzset()
            for name in [m for m in sys.modules if m.startswith(("relic_core", "app"))]:
                del sys.modules[name]
            real_time, real_gmtime = time.time, time.gmtime
            time.time = lambda: FIXED_NOW
            time.gmtime = lambda secs=None: real_gmtime(FIXED_NOW if secs is None else secs)
            try:
                view = build(lang)
            finally:
                time.time, time.gmtime = real_time, real_gmtime
        text = json.dumps(view, ensure_ascii=False, indent=1) + "\n"
        (OUT / ("research-workbench.%s.json" % lang)).write_text(text, encoding="utf-8", newline="\n")
        (OUT / ("research-workbench.%s.plan.json" % lang)).write_text(
            json.dumps(plan(view), ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
        print(lang, len(plan(view)), "elements")


if __name__ == "__main__":
    main()
