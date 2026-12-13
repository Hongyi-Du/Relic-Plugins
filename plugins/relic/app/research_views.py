"""What the research workbench shows (GET /api/research): one organization's research project as the person reads it.

For each seat: its duties, where it runs (a desktop or terminal session, the App, or one-shot calls), the model asked
for and the model that last answered (unknown when the client did not say), the state of its last call (pending,
started, returned, failed, stopped ...) and of its runner, its latest activity and where it came from, how long a
running call has been quiet, the output limit, the last error as the client gave it, the recovery chosen, and links to
what it produced. Then the results with their state and level, the correction chains, the blind rounds, the
verification runs, the budget per account (readings, limits, reset, what the gate says now, unknowns), the pauses and
what waits for the person (verifiers to trust). Words come from the word lists (findings.*); nothing here writes.
"""
import time

from relic_core import i18n, research, research_budget, research_calls, research_report, research_verify
from relic_core.store import HUMAN

from . import views

QUIET = research_calls.QUIET_AFTER


def label(kind, value, lang):
    return research_report.label(kind, value, lang)


def seat_rows(store, org, proj, lang, now):
    calls = research_calls.calls(store, org["id"], proj.get("id"), None, limit=400)
    last = {}
    for c in calls:
        last.setdefault(c["member"], c)
    out = []
    seats = proj.get("seats") or {}
    for member, seat in org["members"].items():
        config = seat.get("config") or {}
        call_seat = member in seats
        harness = (seats.get(member) or {}).get("harness") if call_seat else (seat.get("harness") or config.get("harness"))
        c = last.get(member)
        runner = research_calls.runner_row(store, org["id"], proj.get("id"), member) if call_seat else None
        if call_seat:
            surface = "calls"
        else:
            meta = views.session_meta(seat.get("carrier") or "") if seat.get("carrier") else {}
            surface = views.surface_of(seat, meta) if seat.get("carrier") else "unstarted"
        state = c["status"] if c else ("unstarted" if not seat.get("carrier") and not call_seat else "idle")
        quiet = None
        if c and c["status"] == "started":
            quiet = int(now - (c["last_activity"] or c["started_at"] or now))
        stall_after = float((seats.get(member) or {}).get("stall_after") or research_calls.STALL_AFTER)
        out.append({
            "member": member, "display": views.naming.display(seat, member, lang), "role": seat.get("role") or "",
            "duties": (seats.get(member) or {}).get("duties") or "", "harness": harness or "",
            "harness_label": views.harness_label(harness, lang) if harness and harness != "fake" else (harness or ""),
            "surface": surface, "surface_label": i18n.t(SURFACES.get(surface, "findings.surface.unknown"), lang),
            "requested_model": (c or {}).get("requested_model") or (seats.get(member) or {}).get("model") or "",
            "returned_model": (c or {}).get("returned_model") or "",
            "returned_model_label": (c or {}).get("returned_model") or (i18n.t("findings.unknown", lang) if c and
                                                                         c["status"] == "returned" else ""),
            "state": state, "state_label": label("call", state, lang) if state in research_report.LABELS["call"] else
            i18n.t(SEAT_STATES.get(state, "findings.seat.idle"), lang),
            "call": (c or {}).get("id"), "iteration": (c or {}).get("iteration"),
            "started_at": (c or {}).get("started_at"), "ended_at": (c or {}).get("ended_at"),
            "last_activity": (c or {}).get("last_activity"), "activity_source": (c or {}).get("activity_source") or "",
            "quiet_seconds": quiet, "quiet": quiet is not None and quiet >= QUIET,
            "maybe_stalled": quiet is not None and quiet >= stall_after,
            "max_output": (c or {}).get("max_output") or (seats.get(member) or {}).get("max_output") or 0,
            "error": ((c or {}).get("error") or "")[:400], "error_kind": (c or {}).get("error_kind") or "",
            "recovery": ((c or {}).get("recovery") or {}).get("why") or "",
            "answer": (c or {}).get("answer_path") or "", "output": (c or {}).get("output_path") or "",
            "result": (c or {}).get("result") or "",
            "runner": {"state": runner["state"], "alive": runner["alive"], "reason": runner["reason"] or "",
                       "calls": runner["calls"]} if runner else None,
            "unavailable": _unavailable(seat, call_seat, harness, lang)})
    return out


SURFACES = {"calls": "findings.surface.calls", "desktop": "findings.surface.desktop", "cli": "findings.surface.cli",
            "acp": "findings.surface.app", "chat": "findings.surface.chat", "subagent": "findings.surface.subagent",
            "unstarted": "findings.surface.unstarted", "unknown": "findings.surface.unknown",
            "sdk": "findings.surface.unknown"}
SEAT_STATES = {"unstarted": "findings.seat.unstarted", "idle": "findings.seat.idle"}


def _unavailable(seat, call_seat, harness, lang):
    """Why a seat cannot work now, in the person's words, or "": its client is missing, or it has no session yet."""
    from relic_core import platform_support
    if call_seat:
        if harness == "fake":
            return ""
        exe = {"claude-code": "claude", "codex": "codex", "antigravity": "agy"}.get(harness)
        if exe and not platform_support.find_executable(exe):
            return i18n.t("findings.missing_client", lang, client=views.harness_label(harness, lang))
        return ""
    if not seat.get("carrier") and (seat.get("config") or {}).get("surface") != "acp":
        return i18n.t("findings.no_session", lang)
    return ""


def budget_rows(store, proj, lang, now):
    accounts = set((proj.get("budget") or {}).get("accounts") or {})
    for name in (proj.get("seats") or {}):
        try:
            accounts.add(research_calls.seat_config(proj, name)["account"])
        except Exception:
            pass
    rows = []
    for account in sorted(accounts):
        rule = research_budget.rule_for(proj, account)
        week = research_budget.latest(store, account, "week")
        five = research_budget.latest(store, account, "5h")
        gate = research_budget.gate(rule, week, five, now, research_calls.running_on(store, account))
        rows.append({"account": account, "week_used": (week or {}).get("used"),
                     "week_resets": (week or {}).get("resets_at"), "week_read_at": (week or {}).get("at"),
                     "week_source": (week or {}).get("source") or "", "five_hour_used": (five or {}).get("used"),
                     "ceiling": rule.get("ceiling"), "reset": rule.get("reset"), "stop_at_reset": rule.get("stop_at_reset"),
                     "max_concurrent": rule.get("max_concurrent"), "reader": rule.get("reader") or "",
                     "gate_ok": gate["ok"], "gate_reason": gate["reason"], "gate_detail": gate["detail"],
                     "left": gate["left"], "unknown": week is None or gate["reason"] == "unknown",
                     "reader_failure": (research_budget.reader_failure(account) or {}).get("error") or ""})
    return rows


def snapshot(store, org_id, lang=None, project=None):
    """The workbench of one organization's research project (the first project when none is named)."""
    now = time.time()
    org = store.get(org_id)
    projects = research.projects(store, org_id)
    if not projects:
        return {"org": org_id, "name": org["name"], "projects": [], "empty": True,
                "text": i18n.t("findings.empty", lang)}
    proj = next((p for p in projects if p["id"] == project), projects[0])
    listing = research.items(store, org, HUMAN, {"project": proj["id"], "limit": 500})["items"]
    data = research_report.collect(store, org, proj["id"])
    chains = research_report.chains(data)
    checks = [c for c in research_verify.checks(store, org_id, limit=200)
              if c["target"].partition("@")[0] in {i["ref"].partition("@")[0] for i in listing}]
    with research.connect(store) as db:
        rounds = [dict(r, done=research._round_progress(db, org_id, r)) for r in research.rounds(db, org_id)
                  if r["project"] == proj["id"]]
    verifiers = [{"name": name, "kind": spec.get("kind"), "command": " ".join(spec.get("command") or []),
                  "cwd": spec.get("cwd") or "", "trusted": research_verify.is_trusted(spec)}
                 for name, spec in (proj.get("verifiers") or {}).items()]
    items = [dict(i, state_label=label("state", i["state"], lang), level_label=label("level", i["level"], lang),
                  kind_label=i18n.t(KINDS.get(i["kind"], "findings.kind.note"), lang),
                  rereview=bool(i["flags"].get("rereview")), rereview_cause=(i["flags"].get("rereview") or {}).get("cause")
                  or "") for i in listing]
    counts = {"results": len(items), "verified": len([i for i in items if i["level"] in ("partial", "target",
                                                                                         "external")]),
              "refuted": len([i for i in items if i["state"] == "refuted"]),
              "rereview": len([i for i in items if i["rereview"]]),
              "sealed": len([i for i in items if i["sealed"]]),
              "open_rounds": len([r for r in rounds if r["status"] == "open"]),
              "untrusted": len([v for v in verifiers if not v["trusted"]])}
    return {"org": org_id, "name": org["name"], "projects": [{"id": p["id"], "title": p.get("title") or p["id"]}
                                                           for p in projects],
            "project": {"id": proj["id"], "title": proj.get("title") or "", "problem": proj.get("problem") or "",
                        "statement": (proj.get("statement") or {}).get("text") or "",
                        "statement_digest": (proj.get("statement") or {}).get("digest") or "",
                        "review": (proj.get("review") or {}).get("mode") or "open", "status": proj.get("status") or "active",
                        "workspace": proj.get("workspace") or ""},
            "counts": counts, "seats": seat_rows(store, org, proj, lang, now), "items": items,
            "edges": [e for e in data["links"] if e["dst"].partition("@")[0] in {i["ref"].partition("@")[0] for i in items}],
            "chains": chains, "rounds": rounds, "checks": checks, "verifiers": verifiers,
            "budget": budget_rows(store, proj, lang, now),
            "pauses": research_budget.active_pauses(store, org_id, proj["id"], now), "at": now}


KINDS = {"claim": "findings.kind.claim", "counterexample": "findings.kind.counterexample", "gap": "findings.kind.gap",
         "failure": "findings.kind.failure", "candidate": "findings.kind.candidate", "note": "findings.kind.note"}


def item(store, org_id, ref, lang=None):
    """One result as the person reads it (sealed ones too, marked)."""
    org = store.get(org_id)
    detail = research.read(store, org, HUMAN, {"ref": ref})
    detail["state_label"] = label("state", detail["state"], lang)
    detail["level_label"] = label("level", detail["level"], lang)
    detail["kind_label"] = i18n.t(KINDS.get(detail["kind"], "findings.kind.note"), lang)
    for r in detail["reviews"]:
        r["verdict_label"] = label("verdict", r["verdict"], lang)
    return detail
