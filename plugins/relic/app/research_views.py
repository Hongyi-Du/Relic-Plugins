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
from relic_core.store import HUMAN, person_language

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
        meta = {}
        if call_seat:
            surface = "calls"
        else:
            meta = views.session_meta(seat.get("carrier") or "") if seat.get("carrier") else {}
            surface = views.surface_of(seat, meta) if seat.get("carrier") else "unstarted"
        asked = (c or {}).get("requested_model") or (seats.get(member) or {}).get("model") or config.get("model") or ""
        answered = (c or {}).get("returned_model") or meta.get("model") or ""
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
            "requested_model": asked, "returned_model": answered,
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


def budget_rows(store, proj, lang, now, used=None):
    """Per account: the real readings and the limit, what the gate says now, and what this project used there
    (used: research_report.resources' by_account, reviews, coordination and retries included)."""
    used = used or {}
    accounts = set((proj.get("budget") or {}).get("accounts") or {}) | set(used)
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
                     "project_calls": (used.get(account) or {}).get("calls", 0),
                     "project_tokens": (used.get(account) or {}).get("tokens", 0),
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
    spent = research_report.resources(data)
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
    snap = {"org": org_id, "name": org["name"], "projects": [{"id": p["id"], "title": p.get("title") or p["id"]}
                                                           for p in projects],
            "project": {"id": proj["id"], "title": proj.get("title") or "", "problem": proj.get("problem") or "",
                        "statement": (proj.get("statement") or {}).get("text") or "",
                        "statement_digest": (proj.get("statement") or {}).get("digest") or "",
                        "review": (proj.get("review") or {}).get("mode") or "open", "status": proj.get("status") or "active",
                        "workspace": proj.get("workspace") or ""},
            "counts": counts, "seats": seat_rows(store, org, proj, lang, now), "items": items,
            "edges": [e for e in data["links"] if e["dst"].partition("@")[0] in {i["ref"].partition("@")[0] for i in items}],
            "chains": chains, "rounds": rounds, "checks": checks, "verifiers": verifiers,
            "budget": budget_rows(store, proj, lang, now, spent["by_account"]),
            "overhead_share": spent["overhead_share"], "verification_seconds": spent["verification_seconds"],
            "pauses": research_budget.active_pauses(store, org_id, proj["id"], now), "at": now}
    snap["view"] = view(store, org, snap, lang or person_language(), now)
    return snap


KINDS = {"claim": "findings.kind.claim", "counterexample": "findings.kind.counterexample", "gap": "findings.kind.gap",
         "failure": "findings.kind.failure", "candidate": "findings.kind.candidate", "note": "findings.kind.note"}


# ---------------------------------------------------------------- the view both clients draw
# The workbench as rows the Windows and macOS clients draw the same way: sections in a fixed order, each row with a
# state dot, a title, badges, lines of text, a warning, buttons (each one a POST to /api/org/<org>/research/<action>)
# and lines shown when the row is opened. All text is in the person's language, so the two clients cannot differ.
DOTS = ("working", "idle", "done", "warn", "error", "stopped", "none")
SEAT_DOT = {"started": "working", "pending": "working", "returned": "idle", "idle": "idle", "failed": "error",
            "lost": "error", "empty": "warn", "stopped": "stopped", "blocked": "stopped", "unstarted": "none"}
ITEM_DOT = {"submitted": "idle", "accepted": "done", "returned": "warn", "refuted": "error", "superseded": "none",
            "withdrawn": "none"}
CHECK_DOT = {"queued": "working", "running": "working", "untrusted": "warn", "error": "error"}
GOOD_VERDICTS = ("target", "partial", "counterexample")
LINK_OUT = {"depends_on": "wb.link.out.depends_on", "cites": "wb.link.out.cites", "revises": "wb.link.out.revises",
            "refutes": "wb.link.out.refutes", "verifies": "wb.link.out.verifies", "adopts": "wb.link.out.adopts"}
LINK_IN = {"depends_on": "wb.link.in.depends_on", "cites": "wb.link.in.cites", "revises": "wb.link.in.revises",
           "refutes": "wb.link.in.refutes", "verifies": "wb.link.in.verifies", "adopts": "wb.link.in.adopts"}
RUNNER_WORDS = {"starting": "wb.runner.starting", "running": "wb.runner.running", "waiting": "wb.runner.waiting",
                "stopping": "wb.runner.stopping", "stopping-now": "wb.runner.stopping_now", "ended": "wb.runner.ended"}
VERDICT_WORDS = {"queued": "wb.verdict.queued", "running": "wb.verdict.running", "done": "wb.verdict.done",
                 "untrusted": "wb.verdict.untrusted", "error": "wb.verdict.error", "failed": "wb.verdict.failed",
                 "rejected": "wb.verdict.rejected", "statement_changed": "wb.verdict.statement_changed",
                 "partial": "wb.verdict.partial", "target": "wb.verdict.target",
                 "counterexample": "wb.verdict.counterexample", "timeout": "wb.verdict.timeout",
                 "external": "wb.verdict.external"}
ROUND_KINDS = {"solve": "wb.round.kind.solve", "review": "wb.round.kind.review"}
ROUND_STATUS = {"open": "wb.round.status.open", "revealed": "wb.round.status.revealed",
                "closed": "wb.round.status.closed"}


def _table(table, value, lang):
    return i18n.t(table[value], lang) if value in table else str(value or "")


def ago(value, lang, now):
    """When, as the monitor says it: just now, minutes or hours ago, else the local date and time."""
    ts = _epoch(value)
    if ts is None:
        return ""
    seconds = max(0, now - ts)
    if seconds < 60:
        return i18n.t("time.just_now", lang)
    if seconds < 3600:
        return i18n.t("time.minutes_ago", lang, n=int(seconds // 60))
    if seconds < 86400:
        return i18n.t("time.hours_ago", lang, n=int(seconds // 3600))
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(ts))


def _epoch(value):
    if value in (None, ""):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    try:
        from datetime import datetime
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def _w(word, lang, /, **args):
    return i18n.t(word, lang, **args)


def _row(rid, title, dot="none", badges=(), lines=(), warn="", actions=(), more=(), detail=""):
    """detail: a result's reference whose lines (versions, links, reviews, checks) the client asks for when the person
    opens the row (GET research/item?ref=...&view=1), so the list itself stays small."""
    return {"id": rid, "dot": dot if dot in DOTS else "none", "title": title, "badges": [b for b in badges if b],
            "lines": [l for l in lines if l], "warn": warn or "", "actions": list(actions),
            "more": [m for m in more if m], "detail": detail}


def _action(aid, label, body=None):
    return {"id": aid, "label": label, "path": aid if aid in ("trust", "pause", "resume", "run", "stop", "reveal",
                                                               "report") else aid.split("-", 1)[0], "body": body or {}}


def _clip(text, n=600):
    text = " ".join(str(text or "").split())
    return text if len(text) <= n else text[:n - 1] + "…"


def view(store, org, snap, lang, now):
    proj = snap["project"]
    pid = proj["id"]
    counts = snap["counts"]
    summary = [_w("wb.problem", lang, text=proj["problem"] or proj["title"] or pid)]
    if proj["statement"]:
        summary.append(_w("wb.statement", lang, digest=(proj["statement_digest"] or "")[:12],
                          text=_clip(proj["statement"], 300)))
    summary.append(_w("wb.review_mode.blind" if proj["review"] == "blind" else "wb.review_mode.open", lang))
    summary.append(_w("wb.counts", lang, results=counts["results"], verified=counts["verified"],
                      refuted=counts["refuted"], rereview=counts["rereview"], sealed=counts["sealed"],
                      rounds=counts["open_rounds"], untrusted=counts["untrusted"]))
    if snap.get("overhead_share") is not None:  # the management overhead, as the report counts it
        summary.append(_w("findings.report.overhead", lang, share="%d%%" % round(100 * snap["overhead_share"]),
                          seconds=snap.get("verification_seconds") or 0))
    reason = _w("wb.paused_by_person", lang)
    actions = [_action("pause", _w("wb.pause_new", lang), {"project": pid, "scope": "project", "reason": reason}),
               _action("pause-now", _w("wb.pause_now", lang), {"project": pid, "scope": "project", "reason": reason,
                                                                "stop_running": True}),
               _action("report", _w("wb.report", lang), {"project": pid})]
    sections = [
        {"id": "pauses", "title": _w("wb.section.pauses", lang), "rows": _pause_rows(snap, lang, now)},
        {"id": "seats", "title": _w("wb.section.seats", lang), "rows": _seat_rows(snap, lang, now, pid)},
        {"id": "items", "title": _w("wb.section.items", lang), "rows": _item_rows(store, org, snap, lang, now)},
        {"id": "chains", "title": _w("wb.section.chains", lang), "rows": _chain_rows(snap, lang)},
        {"id": "rounds", "title": _w("wb.section.rounds", lang), "rows": _round_rows(snap, lang, now, pid)},
        {"id": "checks", "title": _w("wb.section.checks", lang), "rows": _check_rows(snap, lang, now, pid)},
        {"id": "budget", "title": _w("wb.section.budget", lang), "rows": _budget_rows(snap, lang, now)}]
    for section in sections:
        section["empty"] = _w("wb.none", lang)
    return {"title": _w("wb.title", lang), "subtitle": "%s · %s" % (snap["name"], proj["title"] or pid),
            "summary": summary, "actions": actions, "sections": sections}


def _who(name, lang):
    return _w("wb.person", lang) if name == HUMAN else name


def _pause_rows(snap, lang, now):
    rows = []
    for p in snap["pauses"]:
        scope = {"project": _w("wb.scope.project", lang), "member": _w("wb.scope.member", lang, name=p["key"]),
                 "account": _w("wb.scope.account", lang, name=p["key"])}.get(p["scope"], p["scope"])
        rows.append(_row("pause-%s" % p["id"], scope, "stopped", lines=[
            _w("wb.pause.by", lang, who=_who(p["by"], lang), when=ago(p["at"], lang, now), reason=p["reason"]),
            _w("wb.pause.until", lang, until=p["until"]) if p["until"] else "",
            _w("wb.pause.stop_running", lang) if p["stop_running"] else ""],
            actions=[_action("resume", _w("wb.resume", lang), _resume_body(snap["project"]["id"], p))]))
    return rows


def _resume_body(pid, pause):
    body = {"project": pid, "scope": pause["scope"]}
    if pause["scope"] in ("member", "account"):
        body[pause["scope"]] = pause["key"]
    return body


def _seat_rows(snap, lang, now, pid):
    rows = []
    for s in snap["seats"]:
        state = s["state"]
        lines = []
        if s["duties"]:
            lines.append(_w("wb.seat.duties", lang, text=_clip(s["duties"], 300)))
        lines.append(_w("wb.seat.model", lang, asked=s["requested_model"] or _w("findings.unknown", lang),
                        returned=s["returned_model"] or _w("findings.unknown", lang)))
        if s["call"]:
            when = ago(s["ended_at"] or s["started_at"], lang, now)
            lines.append(_w("wb.seat.call", lang, call=s["call"], iteration=s["iteration"] or 0, state=s["state_label"],
                            when=when) if when else
                         _w("wb.seat.call_untimed", lang, call=s["call"], iteration=s["iteration"] or 0,
                            state=s["state_label"]))
        if s["runner"]:
            lines.append(_w("wb.seat.runner", lang, state=_table(RUNNER_WORDS, s["runner"]["state"], lang), reason=(" · " + s["runner"]["reason"]) if s["runner"]["reason"]
                            and not s["runner"]["reason"].startswith("starting:") else ""))
        if s["last_activity"]:
            lines.append(_w("wb.seat.activity", lang, when=ago(s["last_activity"], lang, now),
                            source=s["activity_source"] or _w("findings.unknown", lang)))
        if s["maybe_stalled"]:
            lines.append(_w("wb.seat.stalled", lang, n=int((s["quiet_seconds"] or 0) // 60)))
        elif s["quiet"]:
            lines.append(_w("wb.seat.quiet", lang, n=int((s["quiet_seconds"] or 0) // 60)))
        if s["max_output"]:
            lines.append(_w("wb.seat.max_output", lang, n=s["max_output"]))
        if s["error"]:
            lines.append(_w("wb.seat.error", lang, kind=s["error_kind"] or "error", text=_clip(s["error"], 300)))
        if s["recovery"]:
            lines.append(_w("wb.seat.recovery", lang, text=s["recovery"]))
        if s["result"]:
            lines.append(_w("wb.seat.result", lang, ref=s["result"]))
        if s["answer"]:
            lines.append(_w("wb.seat.answer", lang, path=s["answer"]))
        if s["output"]:
            lines.append(_w("wb.seat.output", lang, path=s["output"]))
        actions = []
        if s["surface"] == "calls":
            running = bool(s["runner"] and s["runner"]["alive"])
            actions.append(_action("stop", _w("wb.stop", lang), {"project": pid, "member": s["member"],
                                                                 "stop_running": True}) if running else
                           _action("run", _w("wb.run_once", lang), {"project": pid, "member": s["member"],
                                                                     "once": True, "max_calls": 1}))
        title = s["display"] + ((" · " + s["role"]) if s["role"] and s["role"] != s["display"] else "")
        rows.append(_row("seat-" + s["member"], title, SEAT_DOT.get(state, "none"),
                         badges=[s["surface_label"], s["harness_label"]], lines=lines,
                         warn=s["unavailable"], actions=actions))
    return rows


ITEM_ROWS = 100  # the newest results listed; the report has them all


def _item_rows(store, org, snap, lang, now):
    rows = []
    for i in snap["items"][:ITEM_ROWS]:
        flags = i.get("flags") or {}
        lines = [_w("wb.item.meta", lang, kind=i["kind_label"], state=i["state_label"], level=i["level_label"],
                    author=_who(i["author"], lang), when=ago(i["at"], lang, now))]
        if flags.get("rereview"):
            lines.append(_w("wb.item.rereview", lang, cause=(flags["rereview"] or {}).get("cause") or ""))
        if flags.get("cited_invalid"):
            lines.append(_w("wb.item.cited_invalid", lang, cause=(flags["cited_invalid"] or {}).get("cause") or ""))
        if i["sealed"]:
            lines.append(_w("wb.item.sealed", lang))
        dot = "warn" if flags.get("rereview") else ITEM_DOT.get(i["state"], "none")
        if i["level"] in ("target", "external") and i["state"] != "refuted":
            dot = "done"
        rows.append(_row("item-" + i["ref"].partition("@")[0], "%s  %s" % (i["ref"], i["title"]), dot,
                         badges=[i["kind_label"], i["level_label"]], lines=lines, detail=i["ref"]))
    hidden = len(snap["items"]) - ITEM_ROWS
    if hidden > 0:
        rows.append(_row("items-older", _w("wb.items_hidden", lang, n=hidden), "none"))
    return rows


def item_view(store, org_id, ref, lang=None):
    """The lines shown when the person opens a result's row."""
    return {"ref": ref, "more": _item_more(store, store.get(org_id), ref, lang or person_language(), time.time())}


def _item_more(store, org, ref, lang, now):
    try:
        d = research.read(store, org, HUMAN, {"ref": ref})
    except Exception:
        return []
    more = []
    if d.get("statement"):
        more.append(_w("wb.item.statement", lang, text=_clip(d["statement"], 400)))
    if d.get("body"):
        more.append(_w("wb.item.body", lang, text=_clip(d["body"], 600)))
    if d.get("gaps"):
        more.append(_w("wb.item.gaps", lang, text=_clip(", ".join(map(str, d["gaps"])), 300)))
    for f in d.get("files") or []:
        more.append(_w("wb.item.file", lang, path=f.get("path") if isinstance(f, dict) else str(f)))
    for v in d.get("versions") or []:
        more.append(_w("wb.item.version", lang, ref=v["ref"], author=_who(v["author"], lang),
                       when=ago(v["at"], lang, now), state=label("state", v["state"], lang),
                       level=label("level", v["level"], lang), note=(" · " + v["note"]) if v.get("note") else ""))
    for link in d.get("links_out") or []:
        if link["kind"] in LINK_OUT and not link.get("retracted_at"):
            more.append(_w(LINK_OUT[link["kind"]], lang, ref=link["dst"]))
    for link in d.get("links_in") or []:
        if link["kind"] in LINK_IN and not link.get("retracted_at"):
            more.append(_w(LINK_IN[link["kind"]], lang, ref=link["src"]))
    for r in d.get("reviews") or []:
        more.append(_w("wb.item.review", lang, reviewer=_who(r["reviewer"], lang),
                       verdict=label("verdict", r["verdict"], lang), id=r["id"], body=_clip(r["body"], 300)))
    for c in d.get("checks") or []:
        more.append(_w("wb.item.check", lang, id=c["id"], verifier=c["verifier"],
                       verdict=_table(VERDICT_WORDS, c["verdict"] or c["status"], lang),
                       level=label("level", c["level"] or "none", lang)))
    return more


def _chain_rows(snap, lang):
    rows = []
    for n, ch in enumerate(snap["chains"]):
        o = ch["original"]
        judged = "、".join("%s %s（%s）" % (j["reviewer"], label("verdict", j["verdict"], lang), j["review"])
                          for j in ch["judged_by"]) if lang.startswith("zh") else ", ".join(
            "%s %s (%s)" % (j["reviewer"], label("verdict", j["verdict"], lang), j["review"]) for j in ch["judged_by"])
        revisions = [_w("wb.chain.revision", lang, ref=r["ref"], author=r["author"],
                        state=label("state", r["state"], lang), level=label("level", r["level"], lang))
                     for r in ch["revisions"]]
        verdicts = {j["verdict"] for j in ch["judged_by"]}
        # the judgement is what the chain is about; that the version was superseded later is in its revisions
        state = "refuted" if "refute" in verdicts else "returned" if "return" in verdicts else o["state"]
        rows.append(_row("chain-%d" % (n + 1), "%s  %s" % (o["ref"], o["title"]), ITEM_DOT.get(state, "none"),
                         lines=[_w("wb.chain.judged", lang, state=label("state", state, lang),
                                   by=judged or _w("findings.unknown", lang))] + (revisions or [
                             _w("wb.chain.no_revision", lang)])))
    return rows


def _round_rows(snap, lang, now, pid):
    rows = []
    for r in snap["rounds"]:
        done = r.get("done") or []
        lines = [_w("wb.round.progress", lang, done=len(done), total=len(r["members"]),
                    members=", ".join(done) or _w("findings.report.none", lang)),
                 _w("wb.round.opened", lang, who=_who(r["opened_by"], lang), when=ago(r["opened_at"], lang, now))]
        actions = [_action("reveal", _w("wb.reveal", lang), {"project": pid, "round": r["id"]})] \
            if r["status"] == "open" else []
        kind = _table(ROUND_KINDS, r["kind"], lang)
        rows.append(_row("round-" + r["id"], "%s  %s" % (r["id"], r.get("title") or kind),
                         "working" if r["status"] == "open" else "done",
                         badges=[kind, _table(ROUND_STATUS, r["status"], lang)],
                         lines=lines, actions=actions))
    return rows


def _check_rows(snap, lang, now, pid):
    rows = []
    for v in snap["verifiers"]:
        rows.append(_row("verifier-" + v["name"], _w("wb.verifier.row", lang, name=v["name"]),
                         "done" if v["trusted"] else "warn",
                         badges=[_w("wb.trusted", lang) if v["trusted"] else _w("wb.untrusted", lang)],
                         lines=[_w("wb.verifier.command", lang, command=v["command"]),
                                _w("wb.verifier.cwd", lang, cwd=v["cwd"]) if v["cwd"] else "",
                                "" if v["trusted"] else _w("wb.untrusted_hint", lang)],
                         actions=[] if v["trusted"] else [_action("trust", _w("wb.trust", lang),
                                                                  {"project": pid, "verifier": v["name"]})]))
    for c in snap["checks"]:
        rec = c.get("record") or {}
        verdict = c["verdict"] or c["status"]
        dot = CHECK_DOT.get(c["status"]) or ("done" if c["verdict"] in GOOD_VERDICTS else "error")
        lines = [_w("wb.check.result", lang, verdict=_table(VERDICT_WORDS, verdict, lang),
                    level=label("level", c["level"] or "none", lang),
                    seconds=round(float(rec.get("seconds") or 0), 1), when=ago(c["ended_at"] or c["at"], lang, now))]
        if rec.get("unresolved"):
            lines.append(_w("wb.check.unresolved", lang, items=_clip("; ".join(map(str, rec["unresolved"])), 300)))
        axioms = sorted({a for names in (rec.get("axioms") or {}).values() for a in (names or [])})
        if rec.get("axioms") is not None:
            lines.append(_w("wb.check.axioms", lang, items=", ".join(axioms) or _w("findings.report.none", lang)))
        if rec.get("statement_digest"):
            lines.append(_w("wb.check.statement", lang, digest=rec["statement_digest"][:12]))
        rows.append(_row("check-" + c["id"], "%s  %s · %s" % (c["id"], c["target"], c["verifier"]), dot,
                         badges=[_table(VERDICT_WORDS, verdict, lang)], lines=lines))
    return rows


def _budget_rows(snap, lang, now):
    rows = []
    for b in snap["budget"]:
        lines = []
        if b["week_used"] is None:
            lines.append(_w("wb.budget.week_unknown", lang))
        else:
            used = round(float(b["week_used"]), 1)
            lines.append(_w("wb.budget.week", lang, used=used, reset=_reset_text(b["week_resets"]))
                         if _epoch(b["week_resets"]) else _w("wb.budget.week_no_reset", lang, used=used))
            lines.append(_w("wb.budget.read", lang, source=b["week_source"] or _w("findings.unknown", lang),
                            when=ago(b["week_read_at"], lang, now)))
        if b["five_hour_used"] is not None:
            lines.append(_w("wb.budget.five", lang, used=round(float(b["five_hour_used"]), 1)))
        lines.append(_w("wb.budget.ceiling", lang, ceiling=b["ceiling"]) if b["ceiling"] is not None
                     else _w("wb.budget.no_ceiling", lang))
        lines.append(_w("wb.budget.concurrency", lang, n=b["max_concurrent"] or 1))
        lines.append(_w("wb.budget.project", lang, calls=b["project_calls"], tokens="{:,}".format(b["project_tokens"])))
        if b["gate_ok"]:
            lines.append(_w("wb.budget.ok", lang) + ((" · " + _w("wb.budget.left", lang, left=round(float(b["left"]), 1)))
                                                     if b["left"] is not None else ""))
        else:
            lines.append(_w("wb.budget.no", lang, detail=b["gate_detail"] or b["gate_reason"]))
        rows.append(_row("budget-" + b["account"].replace(":", "-"), _w("wb.budget.row", lang, account=b["account"]),
                         "done" if b["gate_ok"] else "warn", lines=lines,
                         warn=_w("wb.budget.reader_failed", lang, error=b["reader_failure"]) if b["reader_failure"] else ""))
    return rows


def _reset_text(value):
    ts = _epoch(value)
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(ts)) if ts else "?"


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
