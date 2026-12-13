"""The research tool: what members call (research op=...), and its help.

The tool's description in api.py stays short, because every member of every organization carries it; op=help gives
the whole of it, and the relic skill points to it.
"""
from . import research, research_budget, research_calls, research_verify
from .research import connect
from .store import HUMAN, OrgError, leads, leaders

OPS = ("help", "brief", "submit", "revise", "withdraw", "read", "list", "graph", "link", "review", "adopt", "round",
       "verify", "checks", "project", "run", "stop", "calls", "pause", "resume", "budget", "report", "export")

HELP = """Research tool (research op=...). Results live in a project (default "main"); cite them by version (F3@2).

Memory and reading
- brief {project?}: start here. The problem and frozen statement, the rules, what holds (verified), what was refuted
  or failed and why (do not repeat it), open gaps, what waits for you, the blind rounds you are in.
- list {project?, kind?, state?, level?, owner?}; read {ref}: a version with its statement, scope, body, evidence,
  files and digests, where it came from, its history, links, reviews and verification runs.
- graph {project?, around?, depth?}: results and their links (depends_on, cites, revises, refutes, verifies, adopts).

Submitting
- submit {kind: claim|counterexample|gap|failure|candidate|note, title, statement, scope, body?, evidence?, gaps?,
  depends_on?, cites?, revises?, files?, project?}. scope says where the result holds (for which N, under which
  hypotheses). A failure records an approach that does not work and why, so nobody tries it again blindly. In an open
  blind round you take part in, a submission is sealed until the round is revealed.
- revise {ref, note, statement?, scope?, body?, evidence?, files?}: a new version of your own result (the old one is
  superseded; whatever built on it is marked for re-review). Correcting someone else's result: submit revises=F#.
- withdraw {ref, note}.
- link {ref, to, kind: depends_on|cites|revises, note?, retract?}.

Judging and using
- review {ref, verdict: accept|return|refute|comment, body, counterexample?: F#, evidence?}. Nobody judges their own
  result. refute marks the version refuted, links the counterexample, and marks everything built on it for re-review.
- adopt {ref, into: F#|T#|project, note?}: record that a result is used (into=project: the leader adopts it as a
  conclusion of the project). Adopting records use, not truth: check its level.
- round {action: open|reveal|close|list, kind: solve|review, members?, targets?, title?, task?, reveal: all|leader}:
  blind rounds (the leader). solve: members submit independently; review: members review the targets independently.
  Until it is revealed (when everyone is done, or by the leader), nobody else reads what is sealed in it through Relic.
  Relic cannot stop a member from reading files on disk or being told by message: keep members' work folders apart
  (the template gives each seat its own) for a real separation.

Verification (only Relic raises a result's level)
- verify {ref, verifier?: lean (default)|<name>|external, files?, evidence?, note?}: Relic runs the project's verifier
  on the result's files in the background and records the target statement, versions, file digests, command, return
  code, unresolved items (sorry, admit, axioms ...) and its verdict (failed, rejected, statement_changed, partial,
  target, counterexample, timeout). Levels: none < counterexample < partial < target < external. A verifier's command
  runs only after the person trusted it. external records a confirmation by an outside platform (the leader).
- checks {ref?}: verification runs.

Calls (seats that run as one-shot model calls) and budget
- project {title?, problem?, statement_text?, statement_lean? (the frozen target theorem, proof left out), rules?,
  review?: {mode: open|blind, reveal}, access?: {read, write}, verifiers?: {name: {kind: lean|command, command: [..., "{file}"], cwd?, timeout?}}, seats?: {member:
  {harness: claude-code|codex|antigravity, model, effort, max_output, max_chars, duties, split: [lemma tasks],
  stall_after, hard_timeout}}, budget?: {accounts: {claude|codex|antigravity:gemini|antigravity:3p: {ceiling |
  baseline+allow, reset, stop_at_reset, five_hour_floor, max_concurrent, reader, require_reading}}}, workspace?,
  status?}: show (no arguments) or change the project (the leader).
- run {member?, once?, max_calls?}: start a seat's runner: call after call from the project's memory, each answer
  becoming the member's result, until it needs a person, the budget ends or it is stopped. stop {member?,
  stop_running?}. calls {member?}: the ledger (model asked for and the one that answered, status, activity, errors,
  recovery, result).
- pause {scope: project|member|account, member?, account?, reason, until?, stop_running?}; resume {scope?, member?,
  account?}: the person's pauses are lifted only by the person.
- budget {account?, reading?: {window: week|5h, used, resets_at}}: readings and the gate per account; a reading by
  hand when no reader can give one.

Reports and templates
- report {project?}: writes a report (Markdown and JSON) for the person: verified and adopted results, correction
  chains, duplicates, failures and recoveries, human interventions and resources (management overhead included).
- export {path}: this organization as a template package (an allow-list: no accounts, credentials, sessions, private
  results, local paths or used quota).
"""


def call(store, actor, args):
    op = args.pop("op", None)
    if op not in OPS:
        raise OrgError("research ops: %s." % ", ".join(OPS))
    if op == "help":
        return {"text": HELP}
    org, member = store.require(actor)
    return handle(store, org, member, op, args)


def handle(store, org, member, op, a):
    """One op, by a member of org (or the person, member HUMAN, from the Relic App)."""
    if op == "brief":
        return research.brief(store, org, member, a)
    if op == "submit":
        return research.submit(store, org, member, a)
    if op == "revise":
        return research.revise(store, org, member, a)
    if op == "withdraw":
        return research.withdraw(store, org, member, a)
    if op == "read":
        return research.read(store, org, member, a)
    if op == "list":
        return research.items(store, org, member, a)
    if op == "graph":
        g = research.graph(store, org, member, a)
        return dict(g, text=research.graph_text(g))
    if op == "link":
        return research.link(store, org, member, a)
    if op == "review":
        return research.review(store, org, member, a)
    if op == "adopt":
        return research.adopt(store, org, member, a)
    if op == "round":
        return research.round_op(store, org, member, a)
    if op == "verify":
        return research_verify.request(store, org, member, a)
    if op == "checks":
        return {"checks": research_verify.checks(store, org["id"], a.get("ref"))}
    if op == "project":
        return project(store, org, member, a)
    if op == "run":
        return research_calls.start(store, org, member, a, member)
    if op == "stop":
        return research_calls.stop(store, org, member, a)
    if op == "calls":
        return {"calls": research_calls.calls(store, org["id"], a.get("project"), a.get("member"),
                                              int(a.get("limit") or 30))}
    if op == "pause":
        return research_budget.pause(store, org, member, a)
    if op == "resume":
        return research_budget.resume(store, org, member, a)
    if op == "budget":
        return budget(store, org, member, a)
    if op == "report":
        from . import research_report
        return research_report.write(store, org, a.get("project"))
    if op == "export":
        from . import template
        return template.export(store, org["id"], a.get("path"), by=member)
    raise OrgError("Unknown research op " + str(op))


PROJECT_FIELDS = ("title", "problem", "statement", "rules", "review", "access", "verifiers", "seats", "budget",
                  "workspace", "status")


def project(store, org, member, a):
    """Show a project's settings, or change them (the leader, a member of an organization above, or the person)."""
    pid = a.get("project") or research.DEFAULT_PROJECT
    if "statement_text" in a or "statement_lean" in a:
        a = dict(a, statement={"text": a.get("statement_text") or "", "lean": a.get("statement_lean") or ""})
    changes = {k: a[k] for k in PROJECT_FIELDS if k in a and not (k == "statement" and isinstance(a[k], str))}
    with connect(store) as db:
        if not changes:
            body = research.project_body(db, org["id"], pid)
            if body is None:
                return {"project": pid, "exists": False, "projects": [p["id"] for p in research.projects(store, org["id"])]}
            return {"project": pid, "settings": _shown(body)}
        if member != HUMAN and "/" not in member and org.get("governance") == "leader" and not leads(org, member):
            raise OrgError("A project's settings are changed by the leader (%s)." % ", ".join(leaders(org)))
        db.execute("BEGIN IMMEDIATE")
        body = research.ensure_project(db, org["id"], pid)
        for key, value in changes.items():
            body[key] = _checked(key, value, body.get(key), org)
        research.save_project(db, org["id"], pid, body)
        store._event(db, org["id"], member, "research.project_set", {"project": pid, "fields": sorted(changes)})
    return {"project": pid, "settings": _shown(body), "note": _trust_note(body)}


def _shown(body):
    out = dict(body)
    out["verifiers"] = {name: dict(spec, trusted=research_verify.is_trusted(spec))
                        for name, spec in (body.get("verifiers") or {}).items()}
    return out


def _trust_note(body):
    waiting = [n for n, s in (body.get("verifiers") or {}).items() if not research_verify.is_trusted(s)]
    return ("Verifier command(s) %s run only after the person trusts them (Relic App research workbench, or "
            "scripts/relic_template.py trust)." % ", ".join(waiting)) if waiting else ""


def _checked(key, value, old, org):
    if key in ("title", "problem", "rules", "workspace"):
        if not isinstance(value, str):
            raise OrgError("%s is text." % key)
        return value.strip()[:20000]
    if key == "status":
        if value not in ("active", "paused", "closed"):
            raise OrgError("status: active, paused or closed.")
        return value
    if key == "statement":
        if not isinstance(value, dict):
            raise OrgError("statement is {text, lean}: the original problem in words and, for Lean, the frozen target "
                           "theorem (its statement, the proof left out).")
        return {"text": str(value.get("text") or "")[:20000], "lean": str(value.get("lean") or "")[:20000]}
    if key == "review":
        mode, reveal = (value or {}).get("mode", "open"), (value or {}).get("reveal", "all")
        if mode not in ("open", "blind") or reveal not in ("all", "leader"):
            raise OrgError("review is {mode: open|blind, reveal: all|leader}.")
        return {"mode": mode, "reveal": reveal}
    if key == "access":
        out = {}
        for side in ("read", "write"):
            rule = (value or {}).get(side, ["*"])
            if not isinstance(rule, list) or not all(isinstance(x, str) for x in rule):
                raise OrgError("access.%s is a list: \"*\", member names or roles." % side)
            out[side] = rule or ["*"]
        return out
    if key == "verifiers":
        if not isinstance(value, dict):
            raise OrgError("verifiers is {name: {kind, command, cwd?, timeout?}}.")
        out = {}
        for name, spec in value.items():
            if spec is None:
                continue
            checked = research_verify.checked_spec(name, spec)
            kept = (old or {}).get(name) or {}
            if kept.get("trusted") and research_verify.spec_digest(checked) == research_verify.spec_digest(kept):
                checked["trusted"] = kept["trusted"]  # unchanged: still trusted
            else:
                checked.pop("trusted", None)  # a member never brings trust; the person gives it
            out[name] = checked
        merged = dict(old or {})
        merged.update(out)
        for name, spec in value.items():
            if spec is None:
                merged.pop(name, None)
        return merged
    if key == "seats":
        if not isinstance(value, dict):
            raise OrgError("seats is {member: {harness, model, effort, max_output, ...}}.")
        merged = dict(old or {})
        for name, spec in value.items():
            if name not in org["members"]:
                raise OrgError("Unknown member " + name)
            if spec is None:
                merged.pop(name, None)
                continue
            if not isinstance(spec, dict):
                raise OrgError("A seat's call settings are an object.")
            if spec.get("command"):
                raise OrgError("A call seat runs its harness's own client; it takes no command.")
            merged[name] = dict(spec)
            research_calls.seat_config({"seats": merged}, name)  # validates the harness
        return merged
    if key == "budget":
        if not isinstance(value, dict):
            raise OrgError("budget is {accounts: {account: {ceiling, reset, ...}}}.")
        return value
    return value


def budget(store, org, member, a):
    """The accounts this organization's call seats use: their latest readings and what the gate says now."""
    import time
    if a.get("reading"):
        if member != HUMAN and org.get("governance") == "leader" and not leads(org, member):
            raise OrgError("Readings by hand are written by the leader or the person.")
        r = a["reading"]
        account = a.get("account") or r.get("account")
        if not account:
            raise OrgError("Name the account of the reading.")
        research_budget.record(store, account, r.get("window") or "week", r.get("used"), r.get("resets_at"),
                               "manual:%s" % member, {"note": str(r.get("note") or "")[:200]})
    pid = a.get("project") or research.DEFAULT_PROJECT
    proj = research.get_project(store, org["id"], pid) or {}
    accounts = set((proj.get("budget") or {}).get("accounts") or {})
    for name in (proj.get("seats") or {}):
        try:
            accounts.add(research_calls.seat_config(proj, name)["account"])
        except OrgError:
            pass
    if a.get("account"):
        accounts = {a["account"]}
    out = []
    now_ts = time.time()
    for account in sorted(accounts):
        rule = research_budget.rule_for(proj, account)
        week, five = research_budget.refresh(store, account, rule, now_ts) if a.get("refresh") else (
            research_budget.latest(store, account, "week"), research_budget.latest(store, account, "5h"))
        verdict = research_budget.gate(rule, week, five, now_ts, research_calls.running_on(store, account))
        out.append({"account": account, "rule": rule, "week": week, "five_hour": five, "gate": verdict,
                    "reader_failure": research_budget.reader_failure(account)})
    return {"project": pid, "accounts": out}
