"""The person's report on a research project, and the raw export for later comparisons.

What the report shows, in the person's language: what holds and is used (verified and adopted results), how errors
were corrected (an original, the review or counterexample that refuted or returned it, its revisions and where they
stand now), duplicated work, failed calls and how they recovered, where the person stepped in, and what it cost: calls
by account and by purpose, so that coordination, reviews, retries and verification (the organization's overhead) are
counted next to the work itself. The JSON beside it holds every row (results and versions, links, reviews, rounds,
checks, calls, pauses), so that a later experiment can compare one model alone, independent runs, free exchange,
an organization's division of labour and its memory at the same budget; this module starts no experiment.
"""
import json
import time
from pathlib import Path

from . import i18n, research, research_budget, research_calls, research_verify
from .research import connect
from .store import HUMAN, data_home, person_language

# The words for states, levels, verdicts, call outcomes and purposes, as keys the word lists hold.
LABELS = {
    "state": {"submitted": "findings.state.submitted", "accepted": "findings.state.accepted",
              "returned": "findings.state.returned", "refuted": "findings.state.refuted",
              "superseded": "findings.state.superseded", "withdrawn": "findings.state.withdrawn"},
    "level": {"none": "findings.level.none", "counterexample": "findings.level.counterexample",
              "partial": "findings.level.partial", "target": "findings.level.target",
              "external": "findings.level.external"},
    "verdict": {"accept": "findings.verdict.accept", "return": "findings.verdict.return",
                "refute": "findings.verdict.refute", "comment": "findings.verdict.comment"},
    "call": {"pending": "findings.call.pending", "started": "findings.call.started",
             "returned": "findings.call.returned", "failed": "findings.call.failed", "empty": "findings.call.empty",
             "stopped": "findings.call.stopped", "lost": "findings.call.lost", "blocked": "findings.call.blocked"},
    "purpose": {"work": "findings.purpose.work", "review": "findings.purpose.review",
                "coordination": "findings.purpose.coordination", "retry": "findings.purpose.retry",
                "verification": "findings.purpose.verification"},
}


def label(kind, value, lang=None):
    key = LABELS[kind].get(value)
    return i18n.t(key, lang) if key else str(value)


def _rows(db, sql, args):
    try:
        return db.execute(sql, args).fetchall()
    except Exception:
        return []


def collect(store, org, project=None):
    """Everything the report and the export read, for one project (all of them without project)."""
    org_id = org["id"]
    research_verify.ensure(store)
    research_calls.ensure(store)
    with connect(store) as db:
        items = [research._item_row(db, org_id, r[0]) for r in db.execute(
            "SELECT id FROM research_items WHERE org_id=?" + (" AND project=?" if project else "") +
            " ORDER BY CAST(SUBSTR(id, 2) AS INTEGER)", (org_id, project) if project else (org_id,))]
        versions = {i["id"]: research.versions(db, org_id, i["id"]) for i in items}
        links = research._links(db, org_id)
        reviews = [r for i in items for r in research._reviews(db, org_id, i["id"])]
        rounds = [r for r in research.rounds(db, org_id) if not project or r["project"] == project]
        human = _rows(db, "SELECT id, recipients, body, at FROM messages WHERE org_id=? AND sender=? ORDER BY id",
                      (org_id, HUMAN))
        events = _rows(db, "SELECT kind, member, body, at FROM events WHERE org_id=? AND kind LIKE 'research.%' "
                           "ORDER BY seq", (org_id,))
    checks = research_verify.checks(store, org_id, limit=10000)
    calls = research_calls.calls(store, org_id, project, limit=10000)
    pauses = []
    with store.db() as db:
        for row in _rows(db, "SELECT id, project, scope, key, reason, by, at, until, ended_at, ended_by FROM "
                             "research_pauses WHERE org_id=? ORDER BY id", (org_id,)):
            pauses.append(dict(zip(("id", "project", "scope", "key", "reason", "by", "at", "until", "ended_at",
                                    "ended_by"), row)))
    item_ids = {i["id"] for i in items}
    checks = [c for c in checks if c["target"].partition("@")[0] in item_ids]
    return {"org": {"id": org_id, "name": org["name"]}, "project": project, "items": items, "versions": versions,
            "links": links, "reviews": reviews, "rounds": rounds, "checks": checks, "calls": calls, "pauses": pauses,
            "human_messages": [{"id": m[0], "to": json.loads(m[1]), "at": m[3], "chars": len(m[2] or "")}
                               for m in human],
            "events": [{"kind": e[0], "member": e[1], "body": research._loads(e[2], {}), "at": e[3]} for e in events]}


def chains(data):
    """Correction chains: each version that was refuted, returned or replaced, what did it, and what came after."""
    by_target = {}
    for r in data["reviews"]:
        by_target.setdefault(r["target"], []).append(r)
    revisers = {}
    for link in data["links"]:
        if link["kind"] == "revises" and not link["retracted_at"]:
            revisers.setdefault(link["dst"].partition("@")[0], []).append(link["src"])
    out = []
    for item in data["items"]:
        for v in data["versions"][item["id"]]:
            judged = [r for r in by_target.get(v["ref"], []) if r["verdict"] in ("refute", "return") and r["applied"]]
            if not judged and v["state"] not in ("refuted", "returned"):
                continue
            later = [x for x in data["versions"][item["id"]] if x["version"] > v["version"]]
            followers = []
            for other in revisers.get(item["id"], []):
                vs = data["versions"].get(other) or []
                if vs:
                    followers.append({"ref": vs[-1]["ref"], "state": vs[-1]["state"], "level": vs[-1]["level"],
                                      "author": vs[-1]["author"]})
            out.append({"original": {"ref": v["ref"], "title": item["title"], "author": v["author"], "at": v["at"],
                                     "state": v["state"]},
                        "judged_by": [{"review": r["id"], "reviewer": r["reviewer"], "verdict": r["verdict"],
                                       "evidence": r["evidence"], "at": r["at"]} for r in judged],
                        "revisions": [{"ref": x["ref"], "state": x["state"], "level": x["level"], "author": x["author"]}
                                      for x in later] + followers})
    return out


def resources(data):
    """Calls and their tokens by account and by purpose; overhead is everything that is not work."""
    totals = {}
    for c in data["calls"]:
        if c["status"] == "blocked":
            continue
        u = c["usage"] or {}
        tokens = sum(int(u.get(k) or 0) for k in ("input_tokens", "output_tokens", "cache_creation_input_tokens",
                                                  "cache_read_input_tokens", "cached_input_tokens", "thinking_tokens"))
        seconds = max(0.0, (c["ended_at"] or c["started_at"] or 0) - (c["started_at"] or 0)) if c["started_at"] else 0
        for key in (("account", c["account"]), ("purpose", c["purpose"] or "work")):
            row = totals.setdefault(key, {"calls": 0, "tokens": 0, "seconds": 0.0})
            row["calls"] += 1
            row["tokens"] += tokens
            row["seconds"] += seconds
    checks_seconds = sum(float((c["record"] or {}).get("seconds") or 0) for c in data["checks"])
    work = totals.get(("purpose", "work"), {"tokens": 0})["tokens"]
    every = sum(v["tokens"] for (kind, _), v in totals.items() if kind == "purpose")
    return {"by_account": {k: v for (kind, k), v in totals.items() if kind == "account"},
            "by_purpose": {k: v for (kind, k), v in totals.items() if kind == "purpose"},
            "verification_seconds": round(checks_seconds, 1),
            "overhead_share": round(1 - work / every, 3) if every else None}


def write(store, org, project=None):
    """Write the report (Markdown, the person's language) and the export (JSON) under the Relic data folder."""
    data = collect(store, org, project)
    lang = person_language()
    t = lambda key, **kw: i18n.t(key, lang, **kw)  # noqa: E731
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    folder = data_home() / "research" / org["id"] / "reports"
    folder.mkdir(parents=True, exist_ok=True)
    md_path, json_path = folder / ("report-%s.md" % stamp), folder / ("export-%s.json" % stamp)
    latest = {i["id"]: data["versions"][i["id"]][-1] for i in data["items"] if data["versions"][i["id"]]}
    adopted = {}
    for link in data["links"]:
        if link["kind"] == "adopts" and not link["retracted_at"]:
            adopted.setdefault(link["dst"], []).append(link["src"])
    lines = ["# " + t("findings.report.title", org=org["name"], project=project or t("findings.report.all_projects")),
             "", t("findings.report.generated", at=time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime())), ""]
    counts = {}
    for v in latest.values():
        counts[v["state"]] = counts.get(v["state"], 0) + 1
    levels = {}
    for v in latest.values():
        levels[v["level"]] = levels.get(v["level"], 0) + 1
    lines += ["## " + t("findings.report.overview"), "",
              t("findings.report.counts", results=len(data["items"]), states=", ".join(
                  "%s %d" % (label("state", k, lang), n) for k, n in sorted(counts.items())) or "-",
                levels=", ".join("%s %d" % (label("level", k, lang), n) for k, n in sorted(levels.items())) or "-",
                calls=len([c for c in data["calls"] if c["status"] != "blocked"]), checks=len(data["checks"]),
                rounds=len(data["rounds"])), ""]
    lines += ["## " + t("findings.report.verified"), ""]
    good = [(i, latest[i["id"]]) for i in data["items"] if i["id"] in latest
            and latest[i["id"]]["level"] in ("partial", "target", "external") and latest[i["id"]]["state"] not in (
                "refuted", "withdrawn")]
    for item, v in good:
        uses = sorted({u for ref, srcs in adopted.items() if ref.partition("@")[0] == item["id"] for u in srcs})
        lines.append("- **%s** %s — %s, %s%s" % (v["ref"], item["title"], label("level", v["level"], lang),
                                                 v["author"], ("; " + t("findings.report.adopted_into",
                                                                         into=", ".join(uses))) if uses else ""))
    if not good:
        lines.append(t("findings.report.none"))
    lines += ["", "## " + t("findings.report.chains"), ""]
    for chain in chains(data):
        o = chain["original"]
        steps = ["%s %s (%s, %s)" % (o["ref"], o["title"], o["author"], label("state", o["state"], lang))]
        for j in chain["judged_by"]:
            steps.append(t("findings.report.judged", review=j["review"], reviewer=j["reviewer"],
                           verdict=label("verdict", j["verdict"], lang),
                           evidence=", ".join(j["evidence"]) or "-"))
        for r in chain["revisions"]:
            steps.append(t("findings.report.revision", ref=r["ref"], author=r["author"],
                           state=label("state", r["state"], lang), level=label("level", r["level"], lang)))
        lines.append("- " + " → ".join(steps))
    if not chains(data):
        lines.append(t("findings.report.none"))
    dupes = [(i, i["flags"]["duplicate_of"]) for i in data["items"] if i["flags"].get("duplicate_of")]
    repeated = [c for c in data["calls"] if c["status"] == "returned" and c["result"] and any(
        d[0]["id"] == c["result"].partition("@")[0] for d in dupes)]
    lines += ["", "## " + t("findings.report.duplicates"), ""]
    for item, of in dupes:
        lines.append("- %s %s = %s" % (item["id"], item["title"], ", ".join(of)))
    if not dupes:
        lines.append(t("findings.report.none"))
    lines += ["", "## " + t("findings.report.failures"), ""]
    failed = [c for c in data["calls"] if c["status"] in ("failed", "lost", "empty", "stopped", "blocked")]
    for c in failed:
        after = [x for x in data["calls"] if x["member"] == c["member"] and x["status"] == "returned"
                 and int(x["id"][1:]) > int(c["id"][1:])]
        lines.append("- %s %s (%s): %s — %s%s" % (
            c["id"], c["member"], label("call", c["status"], lang), (c["error"] or "")[:200],
            c["recovery"].get("why") or "-",
            ("; " + t("findings.report.recovered_by", call=after[-1]["id"])) if after else ""))
    if not failed:
        lines.append(t("findings.report.none"))
    lines += ["", "## " + t("findings.report.human"), ""]
    human_events = [e for e in data["events"] if e["member"] == HUMAN]
    lines.append(t("findings.report.human_counts", messages=len(data["human_messages"]), actions=len(human_events),
                   pauses=len([p for p in data["pauses"] if p["by"] == HUMAN])))
    for e in human_events[-20:]:
        lines.append("- %s %s %s" % (e["at"], e["kind"], json.dumps(e["body"], ensure_ascii=False)[:160]))
    res = resources(data)
    lines += ["", "## " + t("findings.report.resources"), ""]
    for name, row in sorted(res["by_account"].items()):
        lines.append("- %s: %s" % (name, t("findings.report.resource_row", calls=row["calls"], tokens=row["tokens"],
                                           minutes=round(row["seconds"] / 60, 1))))
    for name, row in sorted(res["by_purpose"].items()):
        lines.append("- %s: %s" % (label("purpose", name, lang),
                                   t("findings.report.resource_row", calls=row["calls"], tokens=row["tokens"],
                                     minutes=round(row["seconds"] / 60, 1))))
    lines.append(t("findings.report.overhead", share="-" if res["overhead_share"] is None else
                   "%.0f%%" % (100 * res["overhead_share"]), seconds=res["verification_seconds"]))
    lines += ["", t("findings.report.export", path=json_path.name), ""]
    md_path.write_text("\n".join(lines), encoding="utf-8")
    json_path.write_text(json.dumps(dict(data, chains=chains(data), resources=res), ensure_ascii=False, indent=1),
                         encoding="utf-8")
    with store.db() as db:
        store._event(db, org["id"], "relic", "research.report", {"report": str(md_path), "export": str(json_path)})
    return {"report": str(md_path), "export": str(json_path), "resources": res,
            "text": "Report written: %s (export %s)." % (md_path, json_path)}

