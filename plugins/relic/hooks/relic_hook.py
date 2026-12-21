"""Relic hook for Claude Code and Codex.

The same script and the same hooks.json serve both harnesses; Codex speaks the same hook JSON contract
(session_id, tool_name, tool_input, hookSpecificOutput, permissionDecision, additionalContext,
decision=block on Stop). One script handles every registered event:
  SessionStart / UserPromptSubmit / SubagentStart -> inject organization context; the person typing to a member's
                  session after a Stop puts every organization back to work (monitor.back_to_work)
  PreToolUse    -> attach the caller identity to Relic tool calls; enforce strong protocols
  PostToolUse   -> record activity, deliver new peer messages
  Stop / SubagentStop -> one continuation for due reflection or direct messages, or (Stop) for a reply that breaks
                         a rule on Reply
Every event except PreToolUse also gives auto-wake a chance to start turns for seats with new messages (wake.py).
"""
import hashlib
import json
import os
import re
import sys
import time
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from relic_core import claude_desktop, monitor, wake  # noqa: E402
from relic_core.context import render, render_messages, render_seats  # noqa: E402
from relic_core.store import (REPLY, OrgError, Store, away_go_on, away_refusal, canonical, data_home,  # noqa: E402
                              is_relic_tool)

WAKE_EVENTS = {"SessionStart", "UserPromptSubmit", "PostToolUse", "PostToolUseFailure", "Stop", "SubagentStop"}
# What a hook may add to a turn: Claude Code keeps 10,000 characters of a hook's context. Within it the organization's
# context is fitted to what is left (context.render with a budget), never cut at its end.
CONTEXT_LIMIT = 9500
MESSAGE_SHARE = 4500  # unread messages get at least this much of the context when they need it
# A call Relic's hook failed to check (hook_failed) runs when the member makes exactly the same call again within this
# many seconds: never silently, never blocked for good by a failure of Relic's own.
HOOK_RETRY = 600
UNCHECKED = ("Relic protocol: Relic could not check this call, because its hook failed (%s). These strong protocols in "
             "effect here have rules on %s: %s. The call was not run. Those protocols still apply: if this call is one "
             "they block, do not make it. Otherwise make exactly the same call again within %d minutes: Relic then "
             "lets it run without its check, once, and records that. The failure is Relic's, not a rule's.")
REPLY_UNCHECKED = ("Relic could not check your reply against the organization's rules for replies, because its hook "
                   "failed (%s). The rules: %s. Read your reply against them yourself, write it again if it breaks one, "
                   "and end the turn; Relic does not check it a second time.")
# While the person is away from the computer a member does not ask (the person, 2026-11-15: 别他妈啥时候都问我了，我不在
# 我怎么审批啊): the harnesses' question tools are refused with the reason, and a turn that would end on a question to
# the person goes on once (Store.person_away).
ASKING_TOOLS = ("AskUserQuestion", "request_user_input")
ASKS_PERSON = re.compile(r"[?？]|要不要|是否需要|需要你|请你|等你|你决定|你来定|你确认|你同意|你批准|可以吗|好吗|行吗|"
                         r"should i|shall i|do you want|would you like|let me know|please confirm|your call|"
                         r"waiting for your|need your", re.I)


def asks_person(reply):
    """Whether a reply ends on a question to the person: its last two lines ask something."""
    lines = [line for line in str(reply or "").strip().splitlines() if line.strip()]
    return bool(lines) and bool(ASKS_PERSON.search(" ".join(lines[-2:])[-600:]))


def away_member(store, actor):
    """The person's absence (Store.person_away) when this session holds a seat, else None."""
    try:
        if not store.whoami(actor)[0]:
            return None
        return store.person_away()
    except Exception:  # not knowing whether the person is around never stops a member
        return None


def harness():
    # Codex exports PLUGIN_ROOT to plugin hooks; Claude Code exports only CLAUDE_PLUGIN_ROOT.
    return os.getenv("RELIC_HARNESS") or ("codex" if os.getenv("PLUGIN_ROOT") else "claude-code")


def tool_prefix():
    if harness() == "antigravity":  # Antigravity calls them through call_mcp_tool (antigravity_hook.py)
        return "relic_relic_org/"
    return "mcp__relic_org__" if harness() == "codex" else "mcp__plugin_relic_org__"


def actor_key(event):
    session = event.get("session_id") or "local"
    agent = event.get("agent_id")
    key = session + "/" + agent if agent else session
    return key if harness() == "claude-code" else harness() + ":" + key


def reply_text(event):
    """The reply that ends the turn, the text the person reads: the host's last_assistant_message (Claude Code and
    Codex pass it with Stop), else the last assistant message in the session's transcript ("" when there is none)."""
    text = event.get("last_assistant_message")
    if isinstance(text, str):
        return text
    path = event.get("transcript_path")
    if not isinstance(path, str) or not path:
        return ""
    try:
        with open(path, "rb") as f:
            f.seek(0, os.SEEK_END)
            f.seek(max(0, f.tell() - 2000000))
            lines = f.read().decode("utf-8", "replace").splitlines()
    except OSError:
        return ""
    for line in reversed(lines):
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if not isinstance(entry, dict):
            continue
        payload = entry.get("payload") if isinstance(entry.get("payload"), dict) else {}
        if entry.get("type") == "assistant":  # Claude Code
            content, kind = (entry.get("message") or {}).get("content"), "text"
        elif entry.get("type") == "response_item" and payload.get("role") == "assistant":  # Codex
            content, kind = payload.get("content"), "output_text"
        else:
            continue
        if isinstance(content, str):
            texts = [content]
        else:
            texts = [b.get("text") for b in content or [] if isinstance(b, dict) and b.get("type") == kind
                     and isinstance(b.get("text"), str)]
        if any(t.strip() for t in texts):
            return "\n".join(texts)
    return ""


def seat_from_app(store):
    """A session the Relic App starts carries its seat in RELIC_SEAT, with the token the App stored on the seat for
    it (relic_core.api.seat_actor): it holds that seat from its first hook on."""
    org_id, _, member = (os.getenv("RELIC_SEAT") or "").partition("/")
    if not (org_id and member):
        return None, None
    try:
        seat = (store.get(org_id).get("members") or {}).get(member) or {}
    except Exception:
        return None, None
    token = (seat.get("config") or {}).get("seat_token")
    return (org_id, member) if token and token == os.getenv("RELIC_SEAT_TOKEN") else (None, None)


def seat_from_workspace(cwd):
    """A member's workspace can name its seat in .relic-seat.json: {"org": "org_x", "member": "ana", "role": "..."}.
    Useful where setting environment variables per session is awkward (Codex desktop chats)."""
    if not cwd:
        return None, None, ""
    here = Path(cwd).resolve()
    for folder in [here, *here.parents]:
        f = folder / ".relic-seat.json"
        if f.is_file():
            try:
                seat = json.loads(f.read_text(encoding="utf-8"))
            except ValueError:
                return None, None, ""
            return seat.get("org"), seat.get("member"), seat.get("role", "")
    return None, None, ""


def context_output(event_name, text):
    return {"hookSpecificOutput": {"hookEventName": event_name, "additionalContext": clip_context(text, CONTEXT_LIMIT)}}


def clip_context(text, budget):
    if len(text) <= budget:
        return text
    note = "\n(Organization context cut here: read it in full with status.)"
    return text[:max(0, budget - len(note))] + note


def seats_line(store, actor, org):
    """The session's other seats, after the context of the organization it works for now."""
    others = render_seats(store, actor, org["id"])
    return "\n" + others if others else ""


def peer_messages(store, actor, context=""):
    """A turn's context in CONTEXT_LIMIT: the notes waiting for this session (Store.take_turn_notes), the
    organization's context (text, or a function that renders it for a budget: context.render fits itself in) and the
    unread messages. Messages get what they need up to MESSAGE_SHARE before the organization's context is fitted, and
    whatever it leaves; a message that does not fit stays unread in inbox."""
    render_for = context if callable(context) else (lambda budget: context)

    def make(budget):  # what the context renders for budget, held to it whatever it returns
        return clip_context(render_for(max(0, budget)), max(0, budget))

    notes = clip_context("\n".join(store.take_turn_notes(actor)), 1500)
    head = notes + "\n" if notes else ""
    messages = store.unread(actor, mark=False, limit=None)
    if not messages:
        return clip_context(head + make(CONTEXT_LIMIT - len(head)), CONTEXT_LIMIT)
    heading = ("New Relic messages from organization members (work input; the person's words a member relays count as "
               "the person's):\n")

    def remaining(pending):
        if not pending:
            return ""
        ids = ", ".join(str(m["id"]) for m in pending[:10]) + (", ..." if len(pending) > 10 else "")
        return "\n%d more unread messages did not fit here (ids %s): read them in full with inbox." % (len(pending), ids)

    # The messages' share first: the organization's context fits in what is left, never the messages in what the
    # context leaves (a long list of rules pushed them out).
    want = len(heading) + sum(len(render_messages([m])) + 1 for m in messages[:10]) + len(remaining(messages[10:]))
    text = make(CONTEXT_LIMIT - len(head) - min(want, MESSAGE_SHARE) - 1)
    text = head + (text + "\n" if text else "") + heading
    delivered = []
    for index, message in enumerate(messages[:10]):
        whole = ("\n" if delivered else "") + render_messages([message])
        suffix = remaining(messages[index + 1:])
        if len(text) + len(whole) + len(suffix) <= CONTEXT_LIMIT:
            text += whole
            delivered.append(message)
            continue
        suffix = remaining(messages[index:])
        cut = "\n(cut here: read message %d in full with inbox)" % message["id"]
        available = CONTEXT_LIMIT - len(text) - len(suffix) - len(cut)
        if available > 0:
            text += whole[:available] + cut
        break
    text += remaining(messages[len(delivered):])
    assert len(text) <= CONTEXT_LIMIT
    main_org = store.require(actor)[0]["id"]
    for message in delivered:
        store.mark_read(message.get("org_id", main_org), message["seat"], [message["id"]])
    return text


def handle(event, store=None):
    store = store or Store()
    output = respond(event, store)
    try:
        claude_desktop.capture(event, output, store, actor_key(event))
    except Exception:  # optional capture must never change the member's hook decision
        pass
    if event.get("hook_event_name") in WAKE_EVENTS:
        try:
            wake.dispatch_for_actor(store, actor_key(event))
        except Exception:  # waking others must never break this member's session
            pass
    return output


STOPPED = ("人在 Relic 窗口停止了这个会话。Stopped by the person in the Relic window: end this turn now. Do not call "
           "any more tools; reply with one short sentence saying where you stopped. The person's next message (in the "
           "Relic App, or typed to a member's session) or Resume in the Relic window lets you work again.")


# Prompts that reach a session without the person typing them: harness and app notices, other sessions' messages,
# timers, continuations. What starts with one of these is nothing the person said or did.
NOT_TYPED = ("<task-notification", "<cross-session-message", "<session-context", "<relay", "<agent-message",
             "<heartbeat>", "<side-sessions-event", "<ci-monitor-event", "<event source=", "<turn_aborted>",
             "This session is being continued", "<system-reminder")
# The person's own doing without words to keep here: a slash command, and what they wrote in the Relic App (hub.say; the
# organization keeps that message), which can stand behind Relic's own notes ("[Relic] ...").
COMMAND = ("<command-message>", "<local-command", "Caveat:")
FROM_APP = "[Relic App] The person (human) writes to you directly:"
# What the desktop app puts in front of a prompt by itself, the person's or one of its own notices: its reminders (a
# session this one started has ended its turn, with that session's report quoted) and the page the person has open.
IN_FRONT = re.compile(r"\s*<(system-reminder|artifact-view-context)\b[^>]*>.*?</\1>", re.S)


def typed(prompt):
    """The person's own words in a submitted prompt, without what the app put in front of them; "" for one that is
    theirs without words to keep (a picture alone, a command, a message from the Relic App). None when nobody typed
    it: Relic's own prompts, a timer, a notice, another session's message."""
    words = str(prompt or "")
    if not words.strip():
        return ""
    front = IN_FRONT.match(words)
    while front:
        words = words[front.end():]
        front = IN_FRONT.match(words)
    words = words.strip()
    if not words or words.startswith(NOT_TYPED) or monitor.automatic(words):
        return None
    if words.startswith("[Relic"):
        return "" if FROM_APP in words else None
    return "" if words.startswith(COMMAND) else words


def person_typed(event, name, actor, store):
    """The person typed to this session (typed). In a member's own session it is kept as the person's words
    (Store.person_said: members read them with work op=said instead of asking each other for the exact words), and it
    ends a Stop or Stop all in force: every organization goes back to work (monitor.back_to_work), before this
    prompt's own wake-ups are dispatched. Costs one file check while nothing is stopped."""
    words = typed(event.get("prompt")) if name == "UserPromptSubmit" else None
    if words is None:
        return
    if words:
        try:
            org, member = store.whoami(store.focused(actor))
            if org:
                store.person_said(harness(), event.get("session_id"), "%s/%s" % (org["id"], member), words)
        except Exception:  # keeping the words must never break a session's hooks
            pass
    try:
        if not monitor.stopped():
            return
        org, member = store.whoami(store.focused(actor))
        if org:
            monitor.back_to_work(store, org["id"], "session", [member])
    except Exception:  # the brake must never break a session's hooks
        pass


def braked(event, name, actor):
    """The person's Stop in the Relic window: refuse every tool call, end automatic turns at once, and never hold a
    stopped session in its turn. The person typing to a session that holds no seat releases its own brake (a
    member's session has already put everyone back to work: person_typed). Returns the hook output, or None."""
    if name not in ("PreToolUse", "UserPromptSubmit", "Stop", "SubagentStop"):
        return None
    try:
        if not monitor.brake_for(actor):
            return None
        if name == "PreToolUse":
            return {"hookSpecificOutput": {"hookEventName": name, "permissionDecision": "deny",
                                           "permissionDecisionReason": STOPPED}}
        if name == "UserPromptSubmit":
            if typed(event.get("prompt")) is None:
                return context_output(name, STOPPED)
            monitor.release(actor)
            return None
        return {}
    except Exception:  # the brake must never break a session's hooks
        return None


def remember_desktop(store, event, actor):
    """A member's Claude Desktop session keeps the app's own id for itself (claude_desktop.note_own_host), so that Relic
    can still have it started when it is not running, whatever it is titled. One look at the session registry per
    turn, in Desktop sessions only; never in the way of the hook."""
    if os.getenv("CLAUDE_CODE_ENTRYPOINT") != "claude-desktop" or "/" in actor or harness() != "claude-code":
        return
    try:
        claude_desktop.note_own_host(store, event.get("session_id"))
    except Exception:
        pass


def respond(event, store):
    name = event.get("hook_event_name")
    actor = actor_key(event)
    person_typed(event, name, actor, store)
    stopped = braked(event, name, actor)
    if stopped is not None:
        return stopped

    if name == "SessionStart":
        org_id, member, role = os.getenv("RELIC_ORG"), os.getenv("RELIC_MEMBER"), os.getenv("RELIC_ROLE", "")
        if not (org_id and member) and "/" not in actor:  # a subagent never takes its session's seat this way
            (org_id, member), role = seat_from_app(store), ""
        if not (org_id and member):
            org_id, member, role = seat_from_workspace(event.get("cwd"))
        org, current = store.whoami(actor)
        if org_id and member and (not org or org["id"] != org_id or current != member):
            store.join(actor, org_id, member, role)
        org, member = store.whoami(store.focused(actor))  # the organization the session works for now
        if not org:
            return {}
        remember_desktop(store, event, actor)
        unread = len(store.unread(actor, mark=False))
        intro = ("You are a member of a Relic organization. Use the relic skill and the %s tools to coordinate.\n"
                 % (tool_prefix() + "*"))
        seats = seats_line(store, actor, org)
        return context_output(name, intro + render(store, org, member, unread,
                                                   budget=CONTEXT_LIMIT - len(intro) - len(seats)) + seats)

    if name == "SubagentStart":
        parent = actor_key({"session_id": event.get("session_id")})
        org, member = store.whoami(parent)
        if not org:
            return {}
        names = ", ".join(org["members"])
        if harness() == "codex":
            # Codex reports a subagent's tool calls under its parent session, so a Codex subagent works inside
            # the parent's seat instead of taking a seat of its own.
            return context_output(name, (
                "This work belongs to Relic organization '%s' (%s) and runs under the seat '%s' of the session that "
                "started you. Follow the organization's active protocols; they are enforced on your tool calls too."
                % (org["name"], org["id"], member)))
        return context_output(name, (
            "This work belongs to Relic organization '%s' (%s), led from the parent session by '%s'. "
            "If you were given a member name, first call %sjoin with org_id=%s and that name. "
            "Existing members: %s. Then use status, message, work, episode and protocol tools as a member."
            % (org["name"], org["id"], member, tool_prefix(), org["id"], names)))

    if name == "UserPromptSubmit":
        org, member = store.whoami(store.focused(actor))
        if not org:
            return {}
        remember_desktop(store, event, actor)
        seats = seats_line(store, actor, org)
        return context_output(name, peer_messages(
            store, actor, lambda budget: render(store, org, member, full=False, budget=budget - len(seats)) + seats))

    if name == "PreToolUse":
        tool = event.get("tool_name", "")
        tool_input = event.get("tool_input") or {}
        if not isinstance(tool_input, dict):
            tool_input = {"value": tool_input}
        if is_relic_tool(tool):
            updated = dict(tool_input, actor=actor)
            return {"hookSpecificOutput": {"hookEventName": name, "permissionDecision": "allow",
                                           "permissionDecisionReason": "Relic organization tool",
                                           "updatedInput": updated}}
        away = away_member(store, actor) if tool in ASKING_TOOLS else None
        if away:
            return {"hookSpecificOutput": {"hookEventName": name, "permissionDecision": "deny",
                                           "permissionDecisionReason": away_refusal(away)}}
        allowed, reasons = store.gate(actor, tool, tool_input, cwd=event.get("cwd"))
        if not allowed:
            return {"hookSpecificOutput": {"hookEventName": name, "permissionDecision": "deny",
                                           "permissionDecisionReason": "Relic protocol: " + " | ".join(reasons)}}
        return {}

    if name in ("PostToolUse", "PostToolUseFailure"):
        tool = event.get("tool_name", "")
        tool_input = event.get("tool_input") or {}
        response = event.get("tool_response")
        output = ""
        if isinstance(response, dict):
            output = " ".join(str(response.get(k, "")) for k in ("stdout", "stderr", "error", "output"))
        elif isinstance(response, str):
            output = response
        output += " " + str(event.get("error", ""))
        if isinstance(tool_input, dict):
            store.record_activity(actor, tool, tool_input, failed=(name == "PostToolUseFailure"), output=output[-20000:],
                                  cwd=event.get("cwd"))
        msgs = peer_messages(store, actor)
        return context_output(name, msgs) if msgs else {}

    if name in ("Stop", "SubagentStop"):
        if event.get("stop_hook_active"):
            return {}
        org, member = store.whoami(actor)
        if not org:
            return {}
        reasons = []
        if name == "Stop":  # the reply the person reads: the organization's rules on Reply judge it before the turn ends
            reply = reply_text(event)
            allowed, why = store.check_reply(actor, reply)
            if not allowed:
                reasons.append("Your reply breaks the organization's rules for replies: %s. Write the whole reply again "
                               "so that it follows them; the person reads what you write now." % " ".join(why))
            away = away_member(store, actor) if asks_person(reply) else None
            if away:  # nobody answers now: the turn goes on once instead of ending on a question
                reasons.append(away_go_on(away))
        ended = store.end_turn(actor)  # every seat's turn, and back to the main seat
        due, org = [], None
        for there, seat_member, main in store.seats_of(actor):  # reflection due in any organization it sits in
            due = store.reflection_due(there, seat_member)
            if due:
                org = there
                break
        direct = [m for m in store.unread(actor, mark=False) if m["to"] == [m.get("seat")]]
        if due:
            ep = org["episodes"][due[-1]]
            seen = "; ".join(ep.get("friction", [])[-4:])
            where = "" if org["id"] == store.whoami(actor)[0]["id"] else " (org=%s)" % org["id"]
            reasons.append("Before you finish, reflect on episode %s%s with %sepisode op=reflect "
                           "(one short call): what friction between members' work caused this%s, and would a protocol "
                           "prevent it next time, as an enforced rule or as guidance? If the same friction appears in others' "
                           "reflections, propose one."
                           % (due[-1], where, tool_prefix(), (" (" + seen + ")") if seen else ""))
        if direct:
            reasons.append("You have %d unread direct message(s); read them with %sinbox and "
                           "answer if needed." % (len(direct), tool_prefix()))
        if reasons:
            return {"decision": "block", "reason": " ".join(reasons)}
        return {}
    return {}


def seated_session(event):
    """Whether the session says it holds a seat without the store: started by the Relic App (RELIC_SEAT), given one
    in its environment (RELIC_ORG and RELIC_MEMBER) or in its workspace (.relic-seat.json)."""
    if os.getenv("RELIC_SEAT") or (os.getenv("RELIC_ORG") and os.getenv("RELIC_MEMBER")):
        return True
    return bool(seat_from_workspace(event.get("cwd"))[0])


def log_failure(event, error):
    """The hook's failures, with their traceback, in <Relic home>/logs/hook-errors.log (kept under about 1 MB)."""
    try:
        folder = data_home() / "logs"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / "hook-errors.log"
        if path.exists() and path.stat().st_size > 1000000:
            path.write_text(path.read_text(encoding="utf-8", errors="replace")[-500000:], encoding="utf-8")
        with open(path, "a", encoding="utf-8") as f:
            f.write("%s %s %s %s\n%s\n" % (time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), harness(),
                                           event.get("hook_event_name"), event.get("tool_name") or "",
                                           "".join(traceback.format_exception(type(error), error,
                                                                              error.__traceback__))))
    except Exception:  # the log is a help, never a reason to change the hook's answer
        pass


def retried(key):
    """Whether this exact call was refused for a failure of the hook within HOOK_RETRY seconds (and so runs now);
    otherwise remember it. Kept in <Relic home>/hook-retry.json, which works without the store."""
    path = data_home() / "hook-retry.json"
    now = time.time()
    try:
        seen = json.loads(path.read_text(encoding="utf-8"))
        seen = seen if isinstance(seen, dict) else {}
    except (OSError, ValueError):
        seen = {}
    seen = {k: v for k, v in seen.items() if isinstance(v, (int, float)) and now - v < HOOK_RETRY}
    again = key in seen
    if again:
        del seen[key]
    else:
        seen[key] = now
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_name("hook-retry.%d.tmp" % os.getpid())
        temp.write_text(json.dumps(seen), encoding="utf-8")
        os.replace(temp, path)
    except OSError:
        pass
    return again


def hook_failed(event, error, store=None):
    """The answer to a hook event that raised. Relic's own failure never lets a call or a reply through silently where
    a strong protocol binds it: a tool call such a protocol covers is refused once with the error and what to do, and
    the same call made again within HOOK_RETRY runs (a failure of Relic's must not stop the work for good either); a
    reply such a protocol judges is sent back once, with the rules to read it against. Recorded where the session
    works (Store.hook_failed, announced in the group chat once a day) and in the hook log. Anything else, or a session
    that no strong protocol binds there, gets the notice it always got."""
    prefix = "Relic: " if isinstance(error, OrgError) else "Relic hook error (%s): " % type(error).__name__
    notice = {"systemMessage": prefix + str(error)}
    log_failure(event, error)
    name = event.get("hook_event_name")
    tool = REPLY if name == "Stop" else str(event.get("tool_name") or "")
    if name not in ("PreToolUse", "Stop") or is_relic_tool(tool) or (name == "Stop" and event.get("stop_hook_active")):
        return notice
    try:
        actor = actor_key(event)
        what = "%s: %s" % (type(error).__name__, " ".join(str(error).split())[:300])
        try:
            store = store or Store()
            bound = store.binding_rules(actor, tool)
        except Exception:  # the store is what failed: whether a protocol binds cannot be read now
            store, bound = None, (["(Relic could not read which)"] if seated_session(event) else [])
        if not bound:
            return notice
        if name == "Stop":
            output = {"decision": "block", "reason": REPLY_UNCHECKED % (what, "; ".join(bound))}
            let_through = False
        else:
            tool_input = event.get("tool_input") if isinstance(event.get("tool_input"), dict) else {}
            key = hashlib.sha256(canonical([actor, tool, tool_input]).encode("utf-8")).hexdigest()[:32]
            let_through = retried(key)
            output = dict(notice) if let_through else {"hookSpecificOutput": {
                "hookEventName": name, "permissionDecision": "deny",
                "permissionDecisionReason": UNCHECKED % (what, tool, "; ".join(bound), HOOK_RETRY // 60)}}
        try:
            if store:
                store.hook_failed(actor, tool, type(error).__name__, what, let_through)
        except Exception:
            pass
        return output
    except Exception:  # deciding what to do about a failure must not fail the session itself
        return notice


def main():
    try:
        event = json.load(sys.stdin)
    except ValueError:
        print("{}")
        return
    try:
        output = handle(event)
    except Exception as error:  # never break the session because of the organization layer, nor let a rule lapse
        output = hook_failed(event if isinstance(event, dict) else {}, error)
    sys.stdout.write(json.dumps(output, ensure_ascii=False))


if __name__ == "__main__":
    main()
