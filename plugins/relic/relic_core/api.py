"""The Relic tools: their schemas and what each call does. server.py serves them over MCP stdio and reloads this module
(and the rest of relic_core) when the plugin is updated, so a session that stays open keeps up with the plugin.

The caller's identity ("actor") is filled in by the plugin's PreToolUse hook, which knows the Claude Code session and
subagent making the call. Agents never need to pass it themselves.
"""
import os
import time

from . import alpha, slack, wake
from .context import render, render_above, render_below, render_messages, render_seats
from .store import OrgError

S = {"type": "string"}
SL = {"type": "array", "items": {"type": "string"}}
ORG = {"type": "string", "description": "Another organization, by id or exact name: one you hold a seat in (you act "
                                        "there as its member and follow its protocols), one below yours, where you "
                                        "can act, or one above it, which you report to and can read."}
SEAT = {"type": "string", "description": "An organization you hold a seat in, by id or exact name: act there as its "
                                         "member (default: your main seat)."}
ACTOR = {"type": "string", "description": "Filled in automatically by the Relic hook. Leave it out."}
MAX_WAIT = 600  # seconds an inbox call may wait for a reply (Codex: tool_timeout_sec in codex.mcp.json is above it)


def max_wait():
    """RELIC_MAX_WAIT lowers the limit for a client that gives tools less time (the Claude desktop app's chat)."""
    try:
        return max(0, min(MAX_WAIT, int(os.getenv("RELIC_MAX_WAIT") or MAX_WAIT)))
    except ValueError:
        return MAX_WAIT


def tool(name, description, props, required=()):
    props = dict(props, actor=ACTOR)
    return {"name": name, "description": description,
            "inputSchema": {"type": "object", "properties": props, "required": list(required)}}


RULE = {"type": "object", "description": (
    "effect: deny | require_review | require_before | check. tools: tool-name globs such as Bash, Edit, Write "
    "(never Relic's own tools: Relic does not gate them, so such a rule is refused). "
    "Optional: input_contains [substrings of the tool input], path_glob (file path pattern), members/roles it applies to, "
    "except_members/except_roles (e.g. the owner), before {tools, input_contains} for require_before, reason. "
    "check runs a judgment program of yours on the calls the rule covers, for what the other effects cannot express: "
    "tools must name the tools it judges (not every tool); code: Python, standard library only, defining check(call) "
    "that returns {decision: allow|deny|review, reason} (review: another member approves the exact action; deny and "
    "review need a reason, which the member reads). call: tool and input (Bash for shell commands, PowerShell too; "
    "Edit for patches), "
    "member, role, harness, org_id, org_name, protocol_id, protocol_title, recent (the member's latest 20 tool calls "
    "here, newest first: tool, kind edit|run|other, summary, failed, at, ts), last_edit_at/last_edit_ts (its latest "
    "edit, or null), now/now_ts (times are ISO UTC text and seconds; use now_ts, not the clock, so examples hold). "
    "examples: 2-12 {call, expect, note?}, calls the rule covers (fields left out get defaults), at least one allow and "
    "one deny or review; all run when you propose and must come out as expected. on_error: allow (default) or deny, "
    "for a program that fails (timeout 3 s, an exception, an answer that is not a decision) or whose code changed "
    "after it was proposed. A rule on Reply (tools [\"Reply\"], effect check or deny) judges the reply that ends a "
    "member's turn, the text the person reads, when the turn ends: call.input is {text}; a deny sends the member back "
    "once to write the reply again (a program on Reply answers allow or deny).")}

TOOLS = [
    tool("create", "Create a new Relic organization and join it as its first member. Use when the human asks for an "
         "organization or team. governance 'leader' makes you leader; 'peer' means decisions by majority. Bring "
         "the other members up where the person can see them: sessions in the Claude or Codex desktop app (the "
         "Relic App's Add member starts them there by default where Relic can), never terminal or headless sessions "
         "of your own (claude -p, codex exec), which the person cannot find in Claude or Codex.",
         {"name": S, "purpose": S, "member": S, "role": S, "governance": {"enum": ["leader", "peer"]}},
         ["name", "purpose", "member"]),
    tool("join", "Join an organization as a member (a seat). Joining an existing seat makes you its new carrier: you "
         "inherit its role, tasks and the organization's protocols, but not the previous carrier's private notes. A "
         "session in a desktop app (Antigravity, Codex, Claude) can be woken there by members' messages from then on.",
         {"org_id": S, "member": S, "role": S}, ["org_id", "member"]),
    tool("status", "Your view of the organization: members and roles, active protocols, proposals to vote on, review "
         "requests, tasks, documents, reflection due, unread messages. With org: an organization below yours as seen "
         "from above, or one above yours, read-only.",
         {"org": dict(ORG, description="Another organization, by id or exact name: one you hold a seat in (your view "
                                       "there as its member), one below yours (that organization as seen from "
                                       "above) or one above yours, at any depth (read-only: its purpose, members and "
                                       "roles, the titles of its protocols, its open tasks and its documents' "
                                       "index).")}),
    tool("message", "Send a message to members (list of names, or ['all']); write to ['human'] to reach the person, who "
         "reads and answers it in the Relic App. Messages persist and are delivered to "
         "recipients at their next tool call. With auto-wake on (the default), a recipient whose seat has a configured "
         "session gets a turn automatically to handle it (a Codex chat open in the Codex desktop app gets it there). "
         "When no turn starts for a recipient, the result says not_woken with the reason (auto-wake is off there, a "
         "session Relic cannot start): tell the person when you need that answer soon, instead of waiting. "
         "A message sent in the last automatically started turn of an exchange is kept but wakes nobody (its result "
         "says wakes_nobody): the recipient reads it at its next turn, and keep-going, where it is on, hands it over "
         "once the organization has been quiet. "
         "A ChatGPT chat member gets your message's full text in its chat; the ChatGPT app keeps the reply's text "
         "from plugins, so the person forwards it in the Relic App and it comes back to you as its message. "
         "When you need the answer in this turn, call inbox with wait afterwards. A message that reached one of your "
         "other seats is answered with org=<that organization>. The person's words you relay get Relic's check under "
         "them when Relic finds them in the person's own typing. While the person is away from the computer, a "
         "message to human says so in its result: do not wait for an answer.",
         {"to": dict(SL, description="Member names, ['all'] or ['human']. Leave it out only with reply_to."), "body": S,
          "episode_id": S,
          "reply_to": {"type": "integer", "description": "Reply inside the thread of message #id, like a Slack thread; "
                                                         "without `to`, the thread's participants receive it."},
          "recommend": dict(S, description="With to=['human']: a question to the person, once, with the answer you "
                                           "recommend. The message says until when (an hour, or within); if the person "
                                           "has not written to you by then, the executor gets one notice to go ahead "
                                           "with it. While the person is away from the computer it does not wait: "
                                           "the result tells you to go ahead now. Keep working on the rest "
                                           "meanwhile."),
          "within": {"type": "integer", "description": "With recommend: minutes until the recommendation goes ahead "
                                                       "(at most 60, the default)."},
          "executor": dict(S, description="With recommend: the member who goes ahead when the time is up (default: "
                                          "you)."),
          "ask_key": dict(S, description="With recommend: the decision's own name, the same for whoever asks it; a "
                                         "question with the same key that is still open is not asked again and keeps "
                                         "its first deadline (default: the question and the recommendation)."),
          "org": dict(ORG, description="An organization you hold a seat in always selects that seat, even above "
                                       "your main organization. Otherwise write to one below yours, or one above it "
                                       "to report: the one right above yours first; past it only when it cannot wait "
                                       "(the result says so). A sender named <org id>/<member> is answered with "
                                       "to=['<org id>/<member>'] or with org=<org id>, to=[member].")},
         ["body"]),
    tool("inbox", "Read your unread messages (marks them read), in every organization you hold a seat in; one that "
         "reached another seat than your main one names its organization. wait (seconds; the longest this client "
         "allows is applied): when nothing is unread yet, wait that long for the first message to arrive; use it after "
         "messaging a member whose answer you need in this turn, and call it again if the answer has not come yet. "
         "org: only that seat's messages. message_id: read one message addressed to your seats in full, even if "
         "already read (ignores wait). When nothing is unread, lists your open assigned tasks; an empty inbox "
         "is not an empty task list: check status.",
         {"wait": {"type": "integer"}, "org": SEAT,
          "message_id": {"type": "integer", "description": "Read or reread this message id, addressed to one of "
                         "your seats (or only the seat selected by org). Returns its full text and marks it read."}}),
    tool("work", "Shared work. op=doc_write {key, body, expected_revision} | doc_read {key?} (with org: also of an "
         "organization above or below yours) | "
         "task {task_id?, title?, owner?, status?: open|working|blocked|done|dropped, evidence?, report?, job?} | "
         "role {member?, role} | note {body} (private to you; not inherited by a replacement) | "
         "said {query?, limit?, hours?}: what the person typed lately into the sessions of seats in your "
         "organization and the ones below it, with where and when: read it yourself instead of asking members for "
         "the person's exact words | "
         "drive {on, goal?, driver?, reason?, until?}: keep-going, switched by the leader or from an organization "
         "above, on the person's word: while on, when this organization and the ones below it have had nobody working "
         "for 10 minutes and work is unfinished, the driver (default: the leader) gets a notice with the goal to "
         "decide the next step. goal: the person's standing instruction, in their words; switching it off needs a "
         "reason, which the person is told. "
         "purpose {purpose, reason}: bring the organization's purpose up to date (the whole new text), e.g. after the "
         "person changed a rule it states; the leader, or from an organization above. The person is told, with the "
         "text it replaces. "
         "The person reads the tasks: write task titles in the person's language, and mark a task done with evidence "
         "and a short report (at most 1000 characters, Markdown) of what it achieved and how it turned out, in the "
         "person's language too.",
         {"op": {"enum": ["doc_write", "doc_read", "task", "role", "note", "drive", "purpose", "said"]}, "key": S,
          "body": S, "on": {"type": "boolean"}, "goal": S, "driver": S, "reason": S, "purpose": S,
          "until": dict(S, description="drive off: when the pause ends by itself: a time (2026-11-16T15:13:00Z), 6h, "
                                       "90m, quota:codex (once the Codex limit has really reset) or idle (once the "
                                       "person has left the computer). Without it, Relic asks you every 2 hours "
                                       "whether the reason is still there."),
          "query": dict(S, description="said: only what contains this text."),
          "limit": {"type": "integer", "description": "said: how many (default 10, at most 50)."},
          "hours": {"type": "integer", "description": "said: how far back (default 72)."},
          "expected_revision": {"type": "integer"}, "task_id": S, "title": S, "owner": S, "status": S,
          "evidence": SL,
          "job": {"type": "integer", "description": "task: the process id of a background job the task waits on (a "
                  "controller, an experiment, a build) that runs on this computer; 0 detaches it. While it runs, "
                  "keep-going counts the organization as working; when it exits, the task's owner gets a message "
                  "saying so (it wakes them), keep-going looks again and its next notice says the job ended. Attach "
                  "the job again when a new process takes over."},
          "report": dict(S, description="Required when a task becomes done; a done task's report can also be added "
                                        "or replaced later. A short report of what the task achieved and how it "
                                        "turned out, in the person's language: Markdown, at most 1000 characters."),
          "member": S, "role": S,
          "org": dict(ORG, description="An organization below yours: read its documents (doc_read), assign or "
                                       "update its tasks (task; a new task needs an owner, one of its members), "
                                       "switch its keep-going (drive) and bring its purpose up to date (purpose). "
                                       "An organization above yours, at any depth: read its documents (doc_read; "
                                       "with key one document, without key their index); the rest of its work "
                                       "belongs to its members.")},
         ["op"]),
    tool("episode", "Episodes bound a piece of work so the organization can learn from it. op=open {title, participants?} | "
         "close {episode_id, outcome: success|failure|partial|cancelled, summary, evidence?} | reflect {episode_id, body}. "
         "Reflect on friction you saw: what went wrong between members, what would prevent it next time.",
         {"op": {"enum": ["open", "close", "reflect"]}, "title": S, "participants": SL, "episode_id": S,
          "outcome": S, "summary": S, "evidence": SL, "body": S, "org": SEAT}, ["op"]),
    tool("protocol", alpha.tool_description("Organization protocols. op=propose: weak {title, rationale, guidance, trigger, scope?, evidence} is "
         "shared guidance; strong {title, rationale, episode_id (closed, reflected), rules: [rule]} is enforced on tool "
         "calls by the hook. A strong protocol with a check rule (a judgment program of yours) also needs "
         "summary_for_person; it takes effect by the organization's vote alone and is then copied to the person, who "
         "can retire it at once. Revise with supersedes, retire with retire_target. A proposal becomes active when the "
         "organization's approval threshold is reached; one version of a protocol is in effect, so once one revision "
         "or retirement of it passes, the other proposals naming it close. A protocol binds its own organization only, unless inherit is "
         "true: then the organizations below inherit it, like a class, and each can override one (supersedes="
         "<org id>/<P#>) or stop it for itself and those below (retire_target=<org id>/<P#>) by its own vote; one "
         "issued from above stays as issued. Say in trigger when it applies (e.g. when reporting to the person). "
         "op=vote {protocol_id, vote: approve|reject, reason}: before voting on a check rule, read its code and "
         "examples and say what you checked. "
         "op=use {protocol_id, outcome: followed|deviated|inapplicable, note} reports actual use. op=list; with "
         "protocol_id (P3, or <org id>/P3 from above), that protocol in full: its rules' code and examples, its note "
         "for the person, votes. Where the person has locked the protocols, propose and vote are refused (use and list "
         "still work)."),
         {"op": {"enum": ["propose", "vote", "use", "list"]}, "title": S, "rationale": S,
          "strength": {"enum": ["weak", "strong"]}, "guidance": S, "trigger": S, "scope": S, "evidence": SL,
          "episode_id": S, "rules": {"type": "array", "items": RULE},
          "summary_for_person": dict(S, description="Needed with a check rule: a short note for the person, in the "
                                                    "person's language (your context names it), on what the protocol "
                                                    "is for, what its check program judges and when it blocks or sends "
                                                    "a call for review. It is copied to the person when the protocol "
                                                    "takes effect."),
          "supersedes": S, "retire_target": S,
          "protocol_id": S, "vote": {"enum": ["approve", "reject"]}, "reason": S, "outcome": S, "note": S,
          "inherit": {"type": "boolean", "description": "The organizations below this protocol's organization "
                                                        "inherit it too (default: it binds its own organization only)."},
          "downward": {"type": "boolean", "description": "Older name of inherit."},
          "org": dict(ORG, description="An organization below yours: propose there issues the protocol and it takes "
                                       "effect directly (only an organization above can revise or retire it); "
                                       "list shows its protocols. From below: op=use records your use of a "
                                       "protocol that binds you from that organization above.")},
         ["op"]),
    tool("trajectory", "Another member's trajectory (what they said and every tool call, from their Claude Code or Codex "
         "transcript) and memory (what their harness remembers about that session: Codex memory summaries of the "
         "thread, Claude Code project memory files) are theirs: reading them needs their consent. op=request {member, "
         "reason, carrier?, memory?} asks them (carrier 0 = their current session, 1 = the carrier before, ...; your own "
         "seat's earlier carriers are approved by the human; memory defaults to true). op=answer {request_id, decision: "
         "approve|deny, note?, redact?} answers a request made to you. Approval writes the files and messages the "
         "requester their paths; nothing is put into anyone's context. API keys, tokens and passwords are masked in "
         "the exported copies unless redact=false (your own transcript is never changed). op=list shows requests "
         "waiting on you and your own requests.",
         {"op": {"enum": ["request", "answer", "list"]}, "member": S, "reason": S, "carrier": {"type": "integer"},
          "memory": {"type": "boolean"}, "request_id": S, "decision": {"enum": ["approve", "deny"]}, "note": S,
          "redact": {"type": "boolean"}, "org": SEAT}, ["op"]),
    tool("group", "Subgroups and changes to formal (standing) organizations. op=create {name, purpose, leader, parent?, "
         "members?} makes a subgroup for one piece of work under parent (default: the organization you act in), which "
         "it inherits protocols from; its members (default: every member of the formal organization at or above "
         "parent) each get a seat in it with their own session and name, and leader (one of them) leads it. No "
         "approval needed. op=close {org} closes a subgroup (its leader). op=reparent {parent, org?, reason} | leader "
         "{member, org?, reason} | dissolve {org?, reason} change a formal organization (yours, or one below it): the "
         "secretary-general (the cabinet's leader, or co-leader) or, without a cabinet, the person approves; you get a "
         "message when "
         "it is decided. op=approve | deny {request_id, note}: the secretary-general decides a request. op=list: "
         "requests waiting on you, your own requests and the subgroups of your organization.",
         {"op": {"enum": ["create", "close", "reparent", "leader", "dissolve", "approve", "deny", "list"]},
          "name": S, "purpose": S, "leader": S, "parent": S, "members": SL, "member": S, "reason": S,
          "request_id": S, "note": S,
          "org": dict(SEAT, description="The organization to act in or on: one you hold a seat in, or (reparent, "
                                        "leader, dissolve) one below yours.")}, ["op"]),
    tool("panel", "Open the Relic App on the person's screen: the group chat and private chats with every member, where "
         "they found organizations, add members (run in the App, or in Claude Code or Codex: in the desktop app, the "
         "default where Relic can start them there, or on the command line, with model, effort, folder or worktree, "
         "permission and environment variables), seat existing sessions and chats, start or replace "
         "members' sessions, answer decisions and trajectory requests and message members. Call it when the person "
         "asks for the Relic App, window, panel or UI.", {}),
    tool("review", "Calls strong protocols send to review: a rule stops one call, never the work. Relic asks the "
         "members who can approve a new request at once (the leader, otherwise the others), and the blocked member "
         "goes on with the rest meanwhile. op=list shows pending requests; op=approve {request_id, note} lets another "
         "member's exact call through once after you checked it (note: what you checked). Nobody approves their own "
         "call, and a call a rule denies has no request: it is done another way.",
         {"op": {"enum": ["list", "approve"]}, "request_id": S, "note": S, "org": SEAT},
         ["op"]),
    tool("research", "Research projects: versioned results with their scope and evidence, how they relate (depends, "
         "cites, revises, refutes, verifies, adopts), blind rounds (submit or review independently, then reveal and "
         "cross-review), verification Relic runs itself (Lean and other checkers), seats that run as one-shot model "
         "calls with budgets and recovery, and the project's memory for new sessions. Start with op=brief (what holds, "
         "what was refuted or failed and why, open gaps, what waits for you); op=help explains every op.",
         {"op": {"enum": ["help", "brief", "submit", "revise", "withdraw", "read", "list", "graph", "link", "review",
                          "adopt", "round", "verify", "checks", "project", "run", "stop", "calls", "pause", "resume",
                          "budget", "report", "export"]},
          "project": S, "ref": S, "kind": S, "title": S, "statement": S, "scope": S,
          "body": S, "evidence": SL, "gaps": SL, "depends_on": SL, "cites": SL, "revises": S, "files": SL, "note": S,
          "to": S, "verdict": {"enum": ["accept", "return", "refute", "comment"]}, "counterexample": S,
          "into": S, "action": S, "members": SL, "targets": SL, "reveal": S, "round": S, "task": S, "verifier": S,
          "member": S, "account": S, "once": {"type": "boolean"}, "max_calls": {"type": "integer"},
          "stop_running": {"type": "boolean"}, "reason": S, "until": S, "retract": {"type": "boolean"},
          "reading": {"type": "object"}, "refresh": {"type": "boolean"}, "path": S, "state": S, "level": S,
          "owner": S, "around": S, "depth": {"type": "integer"}, "limit": {"type": "integer"},
          "problem": S, "statement_text": S, "statement_lean": S, "rules": S, "review": {"type": "object"},
          "access": {"type": "object"},
          "verifiers": {"type": "object"}, "seats": {"type": "object"}, "budget": {"type": "object"},
          "workspace": S, "status": S, "org": SEAT},
         ["op"]),
    tool("slack", "Read the person's Slack, read-only, once the person has connected it in the Relic App (Settings, "
         "Slack): the background the person would otherwise have to explain. op=search {query, limit?, cursor?} finds "
         "messages (a question in plain words, or key words; at most 20 a call, cursor pages on); op=history {channel, "
         "limit?, oldest?, latest?} reads a conversation, oldest first (channel: an id like C0123ABCD, #name, or "
         "@person for a direct message; oldest and latest: a Slack ts or a date like 2026-11-05); op=thread {channel, "
         "ts} reads a thread; op=channels {query?} lists the conversations your organization may read. The person "
         "decides what each organization may read, and every read is logged with your seat. You cannot post to Slack; "
         "do not repeat what you read to anyone outside this work.",
         {"op": {"enum": ["search", "history", "thread", "channels"]}, "query": S, "channel": S, "ts": S,
          "limit": {"type": "integer"}, "cursor": S, "oldest": S, "latest": S, "org": SEAT}, ["op"]),
]
# [Alpha rules] Advertise only the single team's tools, with the actual operations for this phase.
if alpha.on():
    TOOLS = [t for t in TOOLS if t["name"] in ("status", "message", "inbox", "work", "episode", "protocol", "review")]
    for entry in TOOLS:
        fields = entry["inputSchema"]["properties"]
        fields.pop("org", None)
        if entry["name"] == "status":
            entry["description"] = alpha.replace_once(
                entry["description"], " With org: an organization below yours as seen from above, or one above yours, read-only.", "")
            if alpha.frozen():
                entry["description"] = alpha.replace_once(entry["description"], " proposals to vote on,", "")
                entry["description"] = alpha.replace_once(entry["description"], " reflection due,", "")
        elif entry["name"] == "review":
            entry["description"] = alpha.replace_once(entry["description"], "Calls strong protocols", "Calls protocols")
        elif entry["name"] == "protocol":
            fields.pop("inherit")
            fields.pop("downward")
            fields["rules"]["items"] = dict(RULE, description=alpha.rule_description(RULE["description"]))
            summary = fields["summary_for_person"]
            summary["description"] = alpha.replace_once(summary["description"], "when it blocks or sends a call for review.",
                                                        "when it returns deny or review.")
            if alpha.frozen():
                fields["op"] = {"enum": ["use", "list"]}
                entry["inputSchema"]["properties"] = {k: fields[k] for k in ("op", "protocol_id", "outcome", "note", "actor")}

SEATED_ONLY = {"inbox", "episode", "review", "trajectory", "slack", "research"}  # org names a seat of the caller
KNOWN = {t["name"] for t in TOOLS}


def seat_actor(store):
    """The carrier of the seat this server was started for. The Relic App gives every session it runs a Relic MCP
    server of its own (app/harness.py relic_server) whose environment names the seat (RELIC_SEAT=<org id>/<member>)
    and carries the token the App stored on the seat when it started that session (RELIC_SEAT_TOKEN). Calls from that
    session then come from the seat's carrier, in any harness, with or without Relic hooks. Once the seat has moved on
    to another session (another token), this server speaks for nobody."""
    org_id, _, member = (os.getenv("RELIC_SEAT") or "").partition("/")
    if not (org_id and member and store is not None):
        return None
    try:
        seat = (store.get(org_id).get("members") or {}).get(member) or {}
    except Exception:
        return None
    token = (seat.get("config") or {}).get("seat_token")
    if not token or token != os.getenv("RELIC_SEAT_TOKEN"):
        return None
    return seat.get("carrier") or None


def actor_of(args, meta=None, store=None):
    """The hook stamps the actor on every Relic call (Claude Code and Codex both pass PreToolUse updatedInput).
    Without trusted hooks, a Codex call still names its thread in _meta; a session the Relic App runs is named by its
    seat (seat_actor); RELIC_ACTOR is the last resort."""
    stamped = args.pop("actor", None)
    if stamped:
        return stamped
    meta = meta or {}
    thread = meta.get("openai/threadId") or meta.get("openai/thread_id") or meta.get("codexThreadId") or meta.get("threadId")
    thread = thread or os.getenv("CODEX_THREAD_ID")  # Codex desktop names the thread in the server's environment
    if thread:
        return "codex:" + str(thread)
    return seat_actor(store) or env_seat_actor(store) or os.getenv("RELIC_ACTOR") or "local"


def env_seat_actor(store):
    """[OrgBench integration] A host that starts each member with its own Relic server names the seat in that server's
    environment (RELIC_ORG, RELIC_MEMBER, as for the hooks): a call that comes without the hook's actor stamp is then
    the seat's current carrier's. Only with RELIC_ENV_SEAT_ACTOR=1."""
    if os.getenv("RELIC_ENV_SEAT_ACTOR") != "1" or store is None:
        return None
    org_id, member = os.getenv("RELIC_ORG"), os.getenv("RELIC_MEMBER")
    if not (org_id and member):
        return None
    try:
        return ((store.get(org_id).get("members") or {}).get(member) or {}).get("carrier") or None
    except Exception:
        return None


def call(store, name, args, meta=None):
    if name not in KNOWN:
        raise OrgError("Unknown tool " + str(name))
    actor = actor_of(args, meta, store)
    result = handle_call(store, name, args, actor)
    if name in ("message", "trajectory", "group", "create", "research"):
        try:
            wake.dispatch_for_actor(store, actor)  # recipients with an idle configured session get a turn now
            if isinstance(result, dict) and result.get("org_id"):  # written in another organization
                wake.dispatch(store, result["org_id"])
            if name == "message" and isinstance(result, dict):
                for org_id in result.get("delivered_orgs", []):
                    wake.dispatch(store, org_id)
            cab = store.cabinet() if name in ("group", "create") else None
            if cab:  # a request for the secretary-general
                wake.dispatch(store, cab["id"])
        except Exception:
            pass
    return result


def inbox(store, actor, wait=0, poll=2.0, sleep=time.sleep, clock=time.time, message_id=None, *, mark=True):
    """Unread messages, marked read; with wait, first wait up to that many seconds for one to arrive."""
    store.require(actor)
    if message_id is not None:
        messages = store.unread(actor, message_id=message_id, mark=mark)
        if not messages:
            raise OrgError("No message #%s is addressed to your selected seats." % message_id)
        return {"messages": messages, "text": render_messages(messages)}
    deadline = clock() + max(0, min(int(wait or 0), max_wait()))
    while not store.unread(actor, mark=False, limit=1) and clock() < deadline:
        sleep(min(poll, max(0.0, deadline - clock())))
    messages = store.unread(actor, mark=mark)
    if messages:
        return {"messages": messages, "text": render_messages(messages)}
    tasks = [dict(id=t["id"], title=t["title"], status=t["status"], org_id=org["id"], org_name=org["name"],
                  owner=member) for org, member, _ in store.seats_of(actor) for t in org["tasks"].values()
             if t["owner"] == member and t["status"] not in ("done", "dropped")]
    text = "No unread messages. An empty inbox is not an empty task list: check status."
    if tasks:
        text += "\nYour open assigned tasks:\n" + "\n".join(
            "- %s: %s [%s] — %s (%s)" % (t["id"], t["title"], t["status"], t["org_name"], t["org_id"]) for t in tasks)
    return {"messages": [], "tasks": tasks, "text": text}


def seated(store, name, args, actor):
    """With org naming an organization the session holds a seat in, the call acts as that seat's member
    ("<actor>#<org id>") and the session works for that organization now (its protocols bind its tool calls)."""
    if name in ("create", "join", "panel") or not args.get("org"):
        return actor
    scoped = store.scoped(actor, args["org"])
    if scoped:
        args.pop("org")
        store.set_focus(actor, store.split_actor(scoped)[1])
        return scoped
    if name in SEATED_ONLY:
        raise OrgError("You hold no seat in %s; org names an organization you are a member of." % args["org"])
    return actor


def handle_call(store, name, args, actor):
    if alpha.on():  # [Alpha rules]
        if os.getenv("RELIC_SEAT") or name in ("panel", "group") or args.get("org"):
            raise OrgError("This experiment supports a single team without the Relic App or hierarchy.")
        store.experiment_seat(actor)
    actor = seated(store, name, args, actor)
    if name == "create":
        if store.approval_needed(actor, "create"):
            return store.file_request(actor, "create", {k: args.get(k, "") for k in
                                                        ("name", "purpose", "member", "role", "governance")},
                                      args.get("purpose", ""))
        org = store.create(actor, args["name"], args.get("purpose", ""), args["member"], args.get("role", ""),
                           args.get("governance", "leader"))
        return {"org_id": org["id"], "member": args["member"], "context": render(store, org, args["member"])}
    if name == "join":
        info = store.join(actor, args["org_id"], args["member"], args.get("role", ""))
        org = store.get(args["org_id"])
        return dict(info, context=render(store, org, args["member"]))
    if name == "status":
        if args.get("org"):
            own, member, target, way = store.reach_to_read(actor, args["org"])
            if way == "up":
                return {"org_id": target["id"], "context": render_above(store, target, own, member)}
            if way:
                return {"org_id": target["id"], "context": render_below(store, target, own, member)}
        org, member = store.require(actor)
        unread = len(store.unread(actor, mark=False))
        text = render(store, org, member, unread)
        others = render_seats(store, actor, org["id"])
        return {"org_id": org["id"], "member": member, "context": text + ("\n" + others if others else "")}
    if name == "group":
        return group(store, actor, args.pop("op", None), args)
    if name == "message":
        return store.send(actor, args.get("to"), args.get("body", ""), args.get("episode_id"),
                          reply_to=args.get("reply_to"), org=args.get("org"), recommend=args.get("recommend"),
                          within=args.get("within"), executor=args.get("executor"), ask_key=args.get("ask_key"))
    if name == "inbox":
        return inbox(store, actor, args.get("wait") or 0, message_id=args.get("message_id"))
    if name == "work":
        return store.work(actor, args.pop("op"), args)
    if name == "episode":
        return store.episode(actor, args.pop("op"), args)
    if name == "protocol":
        return store.protocol(actor, args.pop("op"), args)
    if name == "review":
        return store.review(actor, args.pop("op"), args)
    if name == "panel":
        from .runner import open_window
        return {"text": "The Relic App is opening on the person's screen.", "script": open_window()}
    if name == "trajectory":
        op = args.get("op")
        if op == "request":
            return store.request_trajectory(actor, args["member"], args.get("carrier", 0), args.get("reason", ""),
                                            args.get("memory", True) is not False)
        if op == "answer":
            return store.answer_trajectory(actor, args["request_id"], args.get("decision"), args.get("note", ""),
                                           args.get("redact", True) is not False)
        if op == "list":
            return store.trajectory_requests(actor)
        raise OrgError("trajectory ops: request, answer, list.")
    if name == "slack":
        return slack.tool_call(store, actor, args)
    if name == "research":
        from . import research_tool
        return research_tool.call(store, actor, args)
    raise OrgError("Unknown tool " + name)


def group(store, actor, op, a):
    if op == "create":
        g = store.create_group(actor, a.get("name", ""), a.get("purpose", ""), a.get("leader"), a.get("parent"),
                               a.get("members"))
        return {"org_id": g["id"], "name": g["name"], "parent": g["parent"], "leader": g["leader"],
                "members": list(g["members"]),
                "text": "Subgroup '%s' (%s) is open under %s; each member holds a seat in it. Work there with org=%s; "
                        "its leader closes it with group op=close when the work is done."
                        % (g["name"], g["id"], g["parent"], g["id"])}
    if op == "close":
        return store.close_group(actor, a.get("org"))
    if op in ("reparent", "leader", "dissolve"):
        return store.change_formal(actor, "parent" if op == "reparent" else op, a)
    if op in ("approve", "deny"):
        return store.decide_request(actor, a.get("request_id"), op, a.get("note", ""))
    if op == "list":
        base = store.split_actor(actor)[0]
        org, member = store.require(actor)
        mine = [r for r in store.requests() if (r.get("requester") or {}).get("actor") == base]
        waiting = [r for r in store.requests((store.cabinet() or {}).get("id")) if r["status"] == "pending"] \
            if store.is_secretary_general(actor) else []
        groups = [{"id": o["id"], "name": o["name"], "status": o.get("status"), "leader": o.get("leader")}
                  for o in store.list_orgs() if o.get("kind") == "subgroup" and o.get("parent") == org["id"]]
        return {"to_decide": waiting, "mine": mine[:10], "subgroups": groups}
    raise OrgError("group ops: create, close, reparent, leader, dissolve, approve, deny, list.")
