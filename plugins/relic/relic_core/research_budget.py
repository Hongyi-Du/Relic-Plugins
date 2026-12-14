"""Budgets for research calls: what each account really has left, the limits the person set, and the gate every call
passes before it starts (and while it runs).

An account is where a call's tokens are counted: claude (the Claude Code login), codex (the ChatGPT login behind Codex),
antigravity:gemini and antigravity:3p (Antigravity counts its Gemini models and its Claude and GPT models apart).
Readings come from the account itself where Relic can ask it without touching a credential (agy usage --json; Codex's
own session files), from Claude's usage endpoint only when the person allows Relic to ask it with Claude Code's login
(reader "oauth"), or by hand (research op=budget). A reading older than its account's max_age is stale.

A project's budget (research op=project budget=...) holds, per account:
  ceiling          the weekly use, in percent, at which calls stop (or baseline + allow: what this project may add)
  reset            the weekly reset the budget was made for; with stop_at_reset (the default) no call starts once the
                   window rolls over, so a campaign never runs into the next week on its own (nor spends a reset card).
                   Left out, it is the reset of the week the account is first read in for the project (pin_reset): a
                   budget of {} stops at the weekly reset too, wherever Relic can read the account
  five_hour_floor  the five-hour allowance, in percent, kept free (calls wait for the five-hour reset below it)
  max_concurrent   calls on the account at once (default 1)
  require_reading  without a fresh reading no call starts (default: true when a ceiling is set: a limit Relic cannot
                   check is not a limit, so the calls it protects wait and the workbench says why)
  billing          subscription (default): a call never runs while the account would bill beyond the subscription
The gate takes the tighter of what the account has left and what the person allows. Pauses (research op=pause) stop
new calls in their scope: the project, a member or an account; the person's own pauses are lifted only by the person.
Stop and Stop all in the Relic App (monitor.py brakes) and an organization whose auto-wake is off hold calls too.
"""
import json
import os
import subprocess
import time
import urllib.request
from pathlib import Path

from . import research
from .research import connect
from .store import HUMAN, OrgError, epoch, iso, leads, now

SCHEMA = """
CREATE TABLE IF NOT EXISTS research_readings(id INTEGER PRIMARY KEY AUTOINCREMENT, account TEXT, window TEXT,
    used REAL, resets_at REAL, at REAL, source TEXT, raw TEXT NOT NULL DEFAULT '{}');
CREATE INDEX IF NOT EXISTS research_readings_by_account ON research_readings(account, window, at);
CREATE TABLE IF NOT EXISTS research_pauses(id INTEGER PRIMARY KEY AUTOINCREMENT, org_id TEXT, project TEXT,
    scope TEXT, key TEXT, reason TEXT, by TEXT, at REAL, until REAL, stop_running INTEGER NOT NULL DEFAULT 0,
    ended_at REAL, ended_by TEXT);
"""
WINDOWS = ("week", "5h")
MAX_AGE = 900  # seconds a reading stays fresh
# Codex writes its limits only when a Codex session runs on this computer, and every one of them does: an older reading
# is still the newest there is, unless the account is used elsewhere too (then lower it in the budget rule).
ACCOUNT_MAX_AGE = {"codex": 6 * 3600}
_READY = set()


def ensure(store):
    key = str(store.path)
    if key in _READY:
        return
    with store.db() as db:
        db.executescript(SCHEMA)
    _READY.add(key)


def account_for(harness, model=""):
    """The account a call on this harness and model is counted in."""
    model = str(model or "").lower()
    if harness == "antigravity":
        return "antigravity:gemini" if not model or "gemini" in model or model in ("flash", "pro", "flash_lite") \
            else "antigravity:3p"
    if harness == "codex":
        return "codex"
    if harness == "fake":
        return "fake"
    return "claude"


# ---------------------------------------------------------------- readings
def record(store, account, window, used, resets_at, source, raw=None, at=None):
    """Keep one reading: used percent of the window, when the window resets (epoch seconds or ISO), from where."""
    ensure(store)
    if window not in WINDOWS:
        raise OrgError("window: week or 5h.")
    resets = epoch(resets_at) if isinstance(resets_at, str) else resets_at
    with store.db() as db:
        db.execute("INSERT INTO research_readings(account, window, used, resets_at, at, source, raw) VALUES(?,?,?,?,?,?,?)",
                   (account, window, None if used is None else float(used), resets, at or time.time(), source,
                    json.dumps(raw or {}, ensure_ascii=False)))


def latest(store, account, window):
    ensure(store)
    with store.db() as db:
        row = db.execute("SELECT used, resets_at, at, source, raw FROM research_readings WHERE account=? AND window=? "
                         "ORDER BY at DESC, id DESC LIMIT 1", (account, window)).fetchone()
    if not row:
        return None
    return {"account": account, "window": window, "used": row[0], "resets_at": row[1], "at": row[2], "source": row[3],
            "raw": research._loads(row[4], {})}


def read_antigravity(store, run=subprocess.run):
    """agy usage --json: the weekly and five-hour allowance of each of Antigravity's model groups."""
    from . import platform_support
    exe = platform_support.find_executable("agy")
    if not exe:
        return []
    out = run([exe, "usage", "--json"], capture_output=True, text=True, encoding="utf-8", errors="replace",
              timeout=60, stdin=subprocess.DEVNULL, creationflags=platform_support.creation_flags())
    data = json.loads(out.stdout or "{}")
    found = []
    for group in ((data.get("command") or {}).get("data") or {}).get("groups") or []:
        account = "antigravity:gemini" if "gemini" in str(group.get("name", "")).lower() else "antigravity:3p"
        for bucket in group.get("buckets") or []:
            window = "week" if bucket.get("window") == "weekly" else "5h" if bucket.get("window") == "5h" else None
            if not window or bucket.get("remaining_fraction") is None:
                continue
            used = round(100 * (1 - float(bucket["remaining_fraction"])), 3)
            record(store, account, window, used, bucket.get("reset_time") or None, "agy",
                   {"bucket": bucket.get("id"), "group": group.get("name")})
            found.append((account, window, used))
    return found


def _codex_blocks():
    """Codex's rate-limit windows as Codex last wrote them: the Relic App's usage reader keeps both (primary and
    secondary), the newest session file the primary one. [(block, observed at)]."""
    import sqlite3
    import contextlib
    from .store import data_home, _rollout_limits
    blocks = []
    try:
        with contextlib.closing(sqlite3.connect(data_home() / "usage.sqlite3", timeout=2)) as db:
            row = db.execute("SELECT value FROM meta WHERE key='codex_limits'").fetchone()
        kept = json.loads(row[0]) if row else {}
        for name in ("primary", "secondary"):
            block = (kept.get("value") or {}).get(name)
            if block:
                blocks.append((block, float(kept.get("at") or 0)))
    except Exception:
        pass
    rollout = _rollout_limits()
    if rollout:
        blocks.append((rollout, float(rollout.get("at") or 0)))
    return blocks


def read_codex(store):
    """Codex's weekly and five-hour limits as Codex itself last wrote them; never a request to OpenAI."""
    newest = {}
    for block, at in _codex_blocks():
        minutes = int(block.get("window_minutes") or 0)
        window = "5h" if minutes and minutes <= 6 * 60 else "week"
        if at >= newest.get(window, ({}, -1))[1]:
            newest[window] = (block, at)
    found = []
    for window, (block, at) in newest.items():
        if block.get("used_percent") is None:
            continue
        record(store, "codex", window, block.get("used_percent"), block.get("resets_at"), "codex",
               {"window_minutes": block.get("window_minutes")}, at=at or time.time())
        found.append(("codex", window, block.get("used_percent")))
    return found


USAGE_URL = "https://api.anthropic.com/api/oauth/usage"


def read_claude(store, opener=urllib.request.urlopen):
    """Claude's weekly and five-hour use from Anthropic's usage endpoint, asked with Claude Code's own login. Only for
    an account whose budget sets reader "oauth": the person allowed it. The token is read, sent to that endpoint and
    nowhere else, and never kept."""
    home = Path(os.getenv("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    try:
        token = json.loads((home / ".credentials.json").read_text(encoding="utf-8-sig"))["claudeAiOauth"]["accessToken"]
    except (OSError, ValueError, KeyError, TypeError):
        return []
    request = urllib.request.Request(USAGE_URL, headers={"Authorization": "Bearer " + token,
                                                         "anthropic-beta": "oauth-2025-04-20",
                                                         "User-Agent": "relic-research"})
    with opener(request, timeout=15) as reply:
        data = json.load(reply)
    token = None
    found = []
    extra = (data.get("extra_usage") or {}).get("is_enabled")
    for key, window in (("seven_day", "week"), ("five_hour", "5h")):
        block = data.get(key) or {}
        if block.get("utilization") is None and block.get("utilization_precise") is None:
            continue
        used = float(block.get("utilization_precise") or block.get("utilization") or 0)
        record(store, "claude", window, used, block.get("resets_at"), "oauth",
               {"extra_usage_enabled": extra, "models": sorted(k for k in data if k.startswith("seven_day_"))})
        found.append(("claude", window, used))
    return found


READERS = {"agy": read_antigravity, "codex": read_codex, "oauth": read_claude}
DEFAULT_READER = {"antigravity:gemini": "agy", "antigravity:3p": "agy", "codex": "codex", "claude": "none"}


def refresh(store, account, rule, now_ts=None):
    """A fresh reading for an account when its own reader can give one; the latest reading either way."""
    now_ts = now_ts or time.time()
    reader = (rule or {}).get("reader") or DEFAULT_READER.get(account, "none")
    week = latest(store, account, "week")
    max_age = float((rule or {}).get("max_age") or MAX_AGE)
    if (not week or now_ts - week["at"] > max_age) and reader in READERS:
        try:
            READERS[reader](store)
        except Exception as error:  # a reader that fails leaves the reading stale; the gate says so
            record_failure(store, account, reader, error)
    return latest(store, account, "week"), latest(store, account, "5h")


def pin_reset(store, org_id, project, account, rule, week, now_ts=None, by=HUMAN):
    """A budget that names no reset is made for the week it first runs in: the reset of the first fresh reading of the
    account is kept in the project's budget, so stop_at_reset holds without the person looking the date up (a budget of
    {} included). An account Relic cannot read gets no reset this way. Returns the rule with the reset filled in."""
    now_ts = time.time() if now_ts is None else now_ts
    if rule.get("reset") or not rule.get("stop_at_reset") or not week or not week.get("resets_at"):
        return rule
    if now_ts - float(week["at"]) > float(rule.get("max_age") or MAX_AGE) or float(week["resets_at"]) <= now_ts:
        return rule  # a stale reading, or one of a window that has ended: not the week this budget runs in
    stamp = iso(float(week["resets_at"]))
    with connect(store) as db:
        db.execute("BEGIN IMMEDIATE")
        body = research.project_body(db, org_id, project)
        if body is None:
            return rule
        budget = body.get("budget") if isinstance(body.get("budget"), dict) else {}
        accounts = budget.get("accounts") if isinstance(budget.get("accounts"), dict) else {}
        entry = dict(accounts.get(account) or {})
        if entry.get("reset"):  # another runner kept one first
            return dict(rule, reset=entry["reset"])
        entry.update(reset=stamp, reset_from="reading")
        accounts[account] = entry
        body["budget"] = dict(budget, accounts=accounts)
        research.save_project(db, org_id, project, body)
        store._event(db, org_id, by, "research.reset_kept", {"project": project, "account": account, "reset": stamp})
    return dict(rule, reset=stamp)


_FAILURES = {}


def record_failure(store, account, reader, error):
    _FAILURES[account] = {"reader": reader, "error": "%s: %s" % (type(error).__name__, str(error)[:300]),
                          "at": time.time()}


def reader_failure(account):
    return _FAILURES.get(account)


# ---------------------------------------------------------------- the rule and the gate
def rule_for(project_body, account):
    """The budget rule of an account in a project, with its defaults filled in."""
    budget = (project_body or {}).get("budget") or {}
    rule = dict((budget.get("accounts") or {}).get(account) or {})
    if rule.get("ceiling") is None and rule.get("baseline") is not None and rule.get("allow") is not None:
        rule["ceiling"] = float(rule["baseline"]) + float(rule["allow"])
    rule.setdefault("stop_at_reset", True)
    rule.setdefault("max_concurrent", 1)
    rule.setdefault("five_hour_floor", 0)
    rule.setdefault("billing", "subscription")
    rule.setdefault("require_reading", rule.get("ceiling") is not None)
    rule.setdefault("max_age", ACCOUNT_MAX_AGE.get(account, MAX_AGE))
    return rule


def gate(rule, week, five, now_ts, running=0):
    """Whether a call on this account may start now: {"ok", "reason", "wait_until", "left", "detail"}. reason:
    unknown (no fresh reading; blocks only where the rule requires one), reset_boundary, ceiling, extra_billing,
    five_hour (wait until its reset), concurrency (wait for the running call)."""
    max_age = float(rule.get("max_age") or MAX_AGE)
    fresh = bool(week) and week.get("used") is not None and now_ts - float(week["at"]) <= max_age and not (
        week.get("resets_at") and float(week["resets_at"]) <= now_ts)  # a window that has reset since is not read
    out = {"ok": True, "reason": "", "wait_until": None, "left": None, "detail": ""}
    if rule.get("reset") and rule.get("stop_at_reset"):
        planned = epoch(rule["reset"]) if isinstance(rule["reset"], str) else float(rule["reset"])
        rolled = fresh and week.get("resets_at") and planned and abs(float(week["resets_at"]) - planned) > 120
        if (planned and now_ts >= planned) or rolled:
            return dict(out, ok=False, reason="reset_boundary",
                        detail="the weekly window this budget was made for has ended (reset %s); no call starts in a "
                               "new week until the person sets a budget for it" % (iso(planned) if planned else "?"))
    if not fresh:
        if rule.get("require_reading"):
            return dict(out, ok=False, reason="unknown",
                        detail="no fresh reading of this account (%s): a limit Relic cannot check is not enforced, so "
                               "the calls it protects wait" % ("last %s" % iso(week["at"]) if week else "none yet"))
        out.update(reason="unknown", detail="no fresh reading of this account: its use is unknown")
    if fresh and (week.get("raw") or {}).get("extra_usage_enabled") and rule.get("billing") == "subscription":
        return dict(out, ok=False, reason="extra_billing",
                    detail="the account would bill beyond its subscription (extra usage is on): calls stay stopped")
    if fresh:
        used = float(week["used"])
        left = 100.0 - used
        if rule.get("ceiling") is not None:
            left = min(left, float(rule["ceiling"]) - used)
        out["left"] = round(left, 3)
        if left <= 0:
            return dict(out, ok=False, reason="ceiling",
                        detail="week used %.1f%% has reached %s" % (used, "the limit set for this project (%.1f%%)" %
                                                                    float(rule["ceiling"]) if rule.get("ceiling") is not None
                                                                    and float(rule["ceiling"]) < 100 else "the account's limit"))
    if five and five.get("used") is not None and now_ts - float(five["at"]) <= max_age:
        remaining = 100.0 - float(five["used"])
        if remaining <= float(rule.get("five_hour_floor") or 0):
            until = float(five["resets_at"]) if five.get("resets_at") else now_ts + 900
            return dict(out, ok=False, reason="five_hour", wait_until=max(until, now_ts + 120),
                        detail="five-hour allowance %.0f%% left (floor %s%%): waiting for its reset" % (
                            remaining, rule.get("five_hour_floor") or 0))
    if running >= int(rule.get("max_concurrent") or 1):
        return dict(out, ok=False, reason="concurrency", wait_until=now_ts + 30,
                    detail="%d call(s) already run on this account (at most %s at once)" % (running,
                                                                                             rule.get("max_concurrent")))
    return out


def near_ceiling(rule, week):
    """Within 4 points of the ceiling: readings are refreshed every 15 seconds instead of every 90."""
    if not week or week.get("used") is None or rule.get("ceiling") is None:
        return False
    return float(rule["ceiling"]) - float(week["used"]) <= 4


# ---------------------------------------------------------------- pauses
SCOPES = ("project", "member", "account")


def pause(store, org, by, a):
    """research op=pause: stop new calls in a scope (the project, a member or an account of the project), until a time
    or until resumed; stop_running also ends the calls running in it now. The person's pause is lifted only by the
    person."""
    ensure(store)
    scope = a.get("scope") or "project"
    if scope not in SCOPES:
        raise OrgError("scope: project, member or account.")
    project = a.get("project") or research.DEFAULT_PROJECT
    key = a.get("member") if scope == "member" else a.get("account") if scope == "account" else project
    if not key:
        raise OrgError("Name the %s to pause." % scope)
    if scope == "member" and key not in org["members"]:
        raise OrgError("Unknown member " + key)
    if by != HUMAN and org.get("governance") == "leader" and not leads(org, by) and not (scope == "member" and key == by):
        raise OrgError("The leader pauses the project, other members and accounts; you can pause your own calls.")
    reason = " ".join(str(a.get("reason") or "").split())[:300]
    if not reason:
        raise OrgError("Say why (reason): the pause and its end are written down.")
    until = None
    if a.get("until"):
        from .store import pause_end
        until = pause_end(a["until"], time.time())
    with store.db() as db:
        cur = db.execute("INSERT INTO research_pauses(org_id, project, scope, key, reason, by, at, until, stop_running) "
                         "VALUES(?,?,?,?,?,?,?,?,?)", (org["id"], project, scope, key, reason, by, time.time(), until,
                                                       int(bool(a.get("stop_running")))))
        store._event(db, org["id"], by, "research.paused", {"scope": scope, "key": key, "reason": reason,
                                                            "until": iso(until) if until else None})
        pid = cur.lastrowid
    stopped = []
    if a.get("stop_running"):
        from . import research_calls
        stopped = research_calls.stop_running(store, org["id"], project, scope, key, "paused by %s: %s" % (by, reason))
    return {"pause": pid, "scope": scope, "key": key, "until": iso(until) if until else None, "stopped": stopped}


def resume(store, org, by, a):
    """research op=resume: lift the pauses in a scope (all of the project's, without scope). A member never lifts
    the person's pause, so resuming honours what the person stopped."""
    ensure(store)
    project = a.get("project") or research.DEFAULT_PROJECT
    scope = a.get("scope")
    key = a.get("member") if scope == "member" else a.get("account") if scope == "account" else (
        project if scope == "project" else None)
    lifted, kept = [], []
    with store.db() as db:
        rows = db.execute("SELECT id, scope, key, by FROM research_pauses WHERE org_id=? AND project=? AND ended_at IS "
                          "NULL", (org["id"], project)).fetchall()
        for pid, s, k, who in rows:
            if scope and (s != scope or (key and k != key)):
                continue
            if who == HUMAN and by != HUMAN:
                kept.append(pid)
                continue
            if by != HUMAN and org.get("governance") == "leader" and not leads(org, by) and not (s == "member" and k == by):
                kept.append(pid)
                continue
            db.execute("UPDATE research_pauses SET ended_at=?, ended_by=? WHERE id=?", (time.time(), by, pid))
            lifted.append(pid)
        if lifted:
            store._event(db, org["id"], by, "research.resumed", {"pauses": lifted})
    out = {"lifted": lifted}
    if kept:
        out["kept"] = kept
        out["note"] = ("%d pause(s) stay: the person set them, or they are the leader's to lift." % len(kept))
    return out


def active_pauses(store, org_id, project, now_ts=None):
    ensure(store)
    now_ts = now_ts or time.time()
    with store.db() as db:
        rows = db.execute("SELECT id, scope, key, reason, by, at, until, stop_running FROM research_pauses WHERE org_id=? "
                          "AND project=? AND ended_at IS NULL", (org_id, project)).fetchall()
        out = []
        for pid, scope, key, reason, by, at, until, stop in rows:
            if until and now_ts >= until:
                db.execute("UPDATE research_pauses SET ended_at=?, ended_by='relic' WHERE id=?", (now_ts, pid))
                continue
            out.append({"id": pid, "scope": scope, "key": key, "reason": reason, "by": by, "at": iso(at),
                        "until": iso(until) if until else None, "stop_running": bool(stop)})
    return out


def holds(store, org, project, member, account, now_ts=None):
    """What holds a member's next call: [reason texts]. A pause in its scope, the person's Stop on the member's
    session, Stop all (the organization's auto-wake off), or the project not active."""
    found = []
    for p in active_pauses(store, org["id"], project, now_ts):
        if (p["scope"] == "project" or (p["scope"] == "member" and p["key"] == member)
                or (p["scope"] == "account" and p["key"] == account)):
            found.append("paused (%s %s) by %s: %s%s" % (p["scope"], p["key"], p["by"], p["reason"],
                                                         (" until %s" % p["until"]) if p["until"] else ""))
    if not org.get("auto_wake", True):
        found.append("auto-wake is off in this organization (Stop all, or the person switched it off)")
    seat = org["members"].get(member) or {}
    if seat.get("carrier"):
        try:
            from . import monitor
            if monitor.brake_for(seat["carrier"]):
                found.append("the person stopped this member's session in the Relic App")
        except Exception:
            pass
    proj = research.get_project(store, org["id"], project) or {}
    if proj.get("status") not in (None, "active"):
        found.append("the project is %s" % proj.get("status"))
    return found
