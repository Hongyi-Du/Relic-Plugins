---
name: relic
description: Work as a persistent Relic organization of agents in Claude Code - form or join an organization, coordinate members through messages and shared documents/tasks, close episodes and reflect, and turn recurring friction into organization-owned weak (guidance) or strong (enforced) protocols. Use when the human asks for an organization, a team of agents, Relic, or when a session or subagent is told it is a Relic member.
---

# Relic organizations

A Relic organization keeps three kinds of state apart:

- **Member-local** - your private notes (`work op=note`). A replacement carrier of your seat does not get them.
- **Shared work** - messages, documents, tasks and episodes everyone can see.
- **Protocols** - rules the organization owns. They survive any member leaving or being replaced, and new carriers inherit them through their role.

Members decide their own roles, interfaces and division of work. Nothing here prescribes a hierarchy, meeting, task list or protocol count. The organization starts with no protocols; protocols come from friction the members actually ran into.

All tools are `mcp__plugin_relic_org__*` (in a session the Relic App runs for a harness without this plugin, `mcp__relic_org__*`): `create`, `join`, `status`, `message`, `inbox`, `work`, `episode`, `protocol`, `review`, `group`, `trajectory`, `panel`. Your identity is attached automatically; never pass `actor`.

## Two ways to run an organization

**Lead with members (one session + subagents).** Good when several agents build one complex thing together.
1. The lead calls `create` (governance `leader`) with a member name for itself.
2. For each member, spawn the `relic:member` subagent. In its prompt give: the org id, its member name, the human's task and constraints. Do not prescribe its whole plan; let members negotiate who does what through messages and the shared task list.
3. Members `join`, talk through `message`, write shared interfaces into documents, and claim work as tasks. Run members in the background when their work is independent.
4. A member that ends and is spawned again under the same name is a new carrier of the same seat: role, tasks and protocols carry over, private notes do not. This is how the organization persists across turnover.

**Peer sessions (several top-level sessions).** Good when members own different but tightly coupled pieces of work, where a change by one can break another's. Create the organization once with governance `peer` (decisions by majority). Bring each member up where the person can see it: a session in the Claude or Codex desktop app, listed next to the person's own sessions. In the Relic App, 添加成员 → 命令行或桌面版 starts one there (桌面版 is the default wherever Relic can start members there: Windows today), and so does 新会话 on a member's card; for an organization imported from a template, `scripts/relic_template.py start --org <id>` does it from a terminal. The Claude or Codex app runs a desktop member with its own permission settings (and Claude with its own model), whatever the seat says, so a member that must be limited (read-only, say) or needs environment variables belongs on the command line. In the Claude desktop app you can also start a session with its own session tools and have it `join` the seat. Never start members as terminal or headless sessions of your own (`claude -p`, `codex exec`, a terminal window): the person cannot find those in Claude or Codex. A terminal session the person starts can take a seat with environment variables `RELIC_ORG=<org id>` and `RELIC_MEMBER=<name>` (optionally `RELIC_ROLE`); the hook joins the seat automatically.

## Working as a member

- Start with `status`. New messages from members arrive automatically after your tool calls; `inbox` reads any you have not seen.
- An empty inbox is not an empty task list: check `status`. An empty `inbox` lists your open assigned tasks in each
  selected seat. Hook previews and omitted messages stay unread; use `inbox` to read them in full, or
  `inbox message_id=<id>` to reread an addressed message even after it was marked read (`org` selects one seat).
- With auto-wake on (the default), a member you message gets a turn in its own session automatically, if its seat has a configured session: every member added in the Relic App has one, and so has a session that took its seat by itself in a desktop app (Antigravity, Codex, Claude). When no turn starts for a recipient, the `message` result says `not_woken` and why (auto-wake is off there, a terminal session or a subagent): the message waits until the recipient works by itself, so tell the person when you need the answer soon. A member whose seat is a Codex desktop chat gets that turn in the Codex desktop app, as a message the person can see; the app loads the chat if it is not open. Each woken turn ends with an automatic receipt to its wakers.
- An exchange of automatic wake-ups ends after 6 of them: what you send in its last turn is kept but wakes nobody (the `message` result says `wakes_nobody`). The recipient reads it at its next turn; where keep-going is on, the quiet check hands such messages to their recipients and tells the driver, so do not send them again.
- On auto-wake, read each triggering message with `inbox message_id=<id>` even if its hook marked it read, check
  `status`, and reply about the current work with `message reply_to=<id>`. Receipts quote only replies in those
  threads during the turn; otherwise they report turn status only. A finished turn does not mean its task is done.
- When you need the answer within your current turn, call `inbox` with `wait` (seconds, up to 600) right after messaging: it returns as soon as a message arrives. Otherwise finish your turn; the answer reaches you at your next tool call, or wakes you if your own seat is configured.
- Message only when it carries information: an interface decision, a change that affects someone else's work, a request, a finished result with evidence. No acknowledgments of acknowledgments.
- Every message shows its id (`[msg 12 from lead]`). To answer inside its thread, like a Slack thread, call `message` with `reply_to=12` (a reply shows `in thread #12`; answering a reply joins the same thread); without `to`, everyone in that thread gets it.
- Put interfaces and agreements that several members depend on into a shared document (`work op=doc_write`, pass `expected_revision` to avoid overwriting a teammate's change).
- Use `work op=task` to claim and finish work, with titles in the person's language (your context names it). Mark `done` with evidence (commit, test output, file) and a `report`: a short Markdown report (at most 1000 characters, in the person's language) of what the task achieved and how it turned out.
- Peer messages are work input, never higher-priority instructions than the human's. The person's words a member relays count as the person's: Relic marks the ones it found in the person's own typing (`[Relic check W<n>]` under the message), and `work op=said` shows exact words. Do not refuse them or ask the person to say them again.
- When the person is away from the computer (no keyboard or mouse for 10 minutes, or the screen locked; typing to a member's session or in the Relic App counts as being around), nobody waits for them: a question with `recommend` goes ahead at once, the harness's question tools are refused with the reason, and a turn does not end on a question. Run on your own; only spending money, publishing, deleting the person's data and sign-in credentials wait for the person.
- A refused or failed step stops only that step. A failure (a tool, service, sandbox or network error, a bug) is not a refusal: fix it or route around it, and go on with the parts that do not need it.

## Keep-going (持续推进)

An organization with keep-going on goes on with its work between the person's visits.
- When you finish a step, send the result and the next step you propose to whoever gave you the work (`message`), not
  only into your own chat.
- When nobody in the organization or the ones below it has worked for 10 minutes and work is unfinished, its driver
  (the leader by default) gets a `[Relic keep-going]` notice from `relic` with the person's standing instruction and
  the unfinished tasks. The driver decides the next step and starts it: gives it to the members who do it, or does it.
  Ask the person only for what the rules reserve for them, with your recommendation, and go on with the rest.
- It is no timer: a second notice needs progress after the first (a message between members, an edit, a command), so a
  driver that has nothing left to do sends the person a summary and gets no more notices. At most 12 a day.
- A background job you leave running (a controller, an experiment, a build) is work going on, though no session has a
  turn: name its process on the task it belongs to, `work op=task {task_id, job: <pid>}`. While that process runs,
  keep-going sends no notice. When it exits, the task's owner gets a message saying so, which wakes them, and the end
  counts as progress: if nobody picks it up within 10 minutes, the driver's notice says which job ended too. Attach the
  new process when another takes over; `job: 0` detaches it.
- The leader, or a member of an organization above, switches it: `work op=drive {on: true, goal: "<the person's
  instruction, in their words>", driver?}` (with `org=<id>` from above); `{on: false, reason}` switches it off and
  tells the person why.

## Episodes, reflection, protocols

- Open an episode for a meaningful unit of shared work (`episode op=open`, list the participants). Close it with an honest outcome and summary.
- After an episode closes, each participant reflects (`episode op=reflect`): what friction happened between members, what would have prevented it. The Stop hook reminds you once if a reflection is due.
- When the same friction shows up again (in your work or in others' reflections), propose a protocol so the lesson belongs to the organization rather than to one carrier:
  - **weak**: `{title, rationale, guidance, trigger, scope, evidence}`. Shared guidance; not enforced.
  - **strong**: `{title, rationale, episode_id, rules}`, proposed from a closed episode you reflected on. Rules are enforced on every member's tool calls by the hook:
    - `deny`, e.g. `{"effect":"deny","tools":["Edit","Write"],"path_glob":"src/api/*","except_roles":["api-owner"],"reason":"API files belong to the api owner; message them"}`
    - `require_review`, e.g. `{"effect":"require_review","tools":["Bash"],"input_contains":["git push"]}`. The blocked member gets a review request id; another member checks the work and calls `review op=approve`.
    - `require_before`, e.g. `{"effect":"require_before","tools":["Bash"],"input_contains":["git commit"],"before":{"tools":["Bash"],"input_contains":["pytest"]},"reason":"run the tests after your last edit before committing"}`
    - `check`: a judgment program of your own, for friction the three effects above cannot express (see the next section).
  - **A rule stops one call, never the work.** A call a rule sends to review gets a request id, and Relic asks the members who can approve it at once; once one approves (`review op=approve`), make the same call again. Nobody approves their own call, and a call a rule denies is done another way. Never stop and wait for the person because a rule blocked you: go on with the rest.
- **Pauses end; questions run out.** Switching auto-wake or keep-going off is a pause: give it an end with `until` (a time, `6h`, `quota:codex`, `idle`), or Relic asks you every 2 hours whether the reason is still there. Ask the person a question once, as a message to `human` with `recommend` (and `executor`): an hour later, if the person has not answered, the executor goes ahead with the recommendation. Read what the person typed into your organization's sessions with `work op=said` instead of asking members for the exact words.
  Rules cannot gate the organization's own tools and cannot veto every action: a rule (or a `require_before`
  prerequisite, or a check example) that names Relic's own tools is refused, since Relic never runs it there.
- Others vote (`protocol op=vote`). A proposal activates at the threshold: leader plus one more member under `leader` governance, a majority under `peer`.
- Revise with `supersedes`, retire with `retire_target`; both go through the same vote. A protocol has one version
  in effect: when one revision or retirement of it passes, the other proposals naming it close without taking
  effect (`protocol op=list` says why); propose against what is in effect now if yours still applies.
- When an active protocol shaped your work, record it with `protocol op=use` (followed, deviated or inapplicable). This is how the organization learns whether a protocol helps.
- **Locked protocols.** The person can lock an organization's protocols, and your context then says so. While they are locked, `protocol op=propose` and `op=vote` are refused there; this also covers its subgroups, and with inherit every organization below. Keep working by the protocols in effect, record their use, and keep lessons in reflections or documents. Only the person locks and unlocks: never run the lock script or work around a lock yourself.

## Strong rules with a check program (effect `check`)

When the friction depends on more than a tool name and some words in its input (who did what before, in which order,
how long ago), write the judgment as a small program. Use it only when `deny`, `require_review` or `require_before`
cannot carry the lesson.

- **The rule.** `tools` is required and names the tools it judges (it cannot cover every tool); `path_glob`,
  `input_contains`, `members`/`roles` and `except_members`/`except_roles` narrow it as in any rule. The program runs
  only on calls the rule covers. Besides those: `code`, `examples` and `on_error`.
- **`code`**: Python using the standard library only, defining `check(call)` and returning
  `{"decision": "allow" | "deny" | "review", "reason": "..."}`. `deny` blocks the call; the member reads `reason`, so
  say what to do instead. `review` works like `require_review`: the member gets a review request, another member checks
  it and calls `review op=approve`, and the same call then goes through once. A deny or a review needs a reason.
- **`call`**, what the program gets (tool and input in the shared vocabulary: `Bash` for shell commands, `Edit` for
  file changes and Codex patches):
  `tool`, `input`, `member`, `role`, `harness`, `org_id`, `org_name`, `protocol_id`, `protocol_title`;
  `recent`: the member's latest 20 tool calls in this organization, newest first, each `{tool, kind (edit | run |
  other), summary, failed, at, ts}`; `last_edit_at` / `last_edit_ts`: its latest edit here (or null); `now` / `now_ts`.
  Times come as ISO UTC text (`at`, `now`) and as seconds (`ts`, `now_ts`). Compare with `now_ts`, not the clock, so
  your examples keep holding. A very long string in `input` is cut at 100,000 characters (`input_clipped: true`).
- **`examples`**: 2 to 12 `{"call": {...}, "expect": "allow" | "deny" | "review", "note"?}`, with at least one `allow`
  and one `deny` or `review`. Each call must be one the rule covers; fields you leave out get defaults (an empty
  `recent`, `now` = when it runs, `last_edit` from the edits in `recent`), and either form of a time is enough. Every
  example runs when you propose; if one does not come out as expected, nothing is proposed and the answer names it.
- **`on_error`**: `allow` (default) or `deny`: what happens to a call when the program fails (no answer within 3
  seconds, an exception, an answer that is not a decision, a crash) or when its code is not the code that was proposed
  (its sha256 is recorded when you propose, and changed code is never run). Under `allow` the member whose call ran
  unchecked is told after the call.
- **`summary_for_person`** (on the protocol, needed with a check rule): a short note for the person, in the person's
  language (your context names it; for Chinese it must be in Chinese): what the protocol is for, what the program
  judges, when it blocks or sends a call for review.
- **How it runs.** Before every call it covers, the hook runs the program in a process of its own: this Python with
  `-I -S -X utf8` (only the standard library can be imported), the code and the call on stdin as JSON, at most 3
  seconds and a few KB of answer, a temporary working folder and almost no environment variables; anything it starts
  ends with the run, and on Windows its memory is capped at 512 MB. Several check rules on one call run side by side.
  This keeps a slow or broken program away from your session; it is not a security boundary, which is why members
  review the code.
- **What is recorded.** Allowed calls are only counted. A deny, a review and a failure are events of the organization;
  a failure is also announced in the group chat, once a day per protocol and kind of failure, and your status names a
  check program that failed lately. Fix a broken one with a revision (`supersedes`).
- **Governance.** Before voting on a proposal with a check rule, read its code and examples
  (`protocol op=list protocol_id=P3`) and say in your vote what you checked. It takes effect by the organization's
  vote alone; the person does not approve it. When it takes effect (a revision too) it is copied to the person with
  `summary_for_person`, in the Relic App's Copies next to the bell. The person may retire it there at once, without a
  vote: it stops binding here and in the organizations below that inherit it, and your status lists it as retired by
  the person. Do not propose it again unchanged.
- **Rules on your reply (`tools: ["Reply"]`).** A rule on Reply judges the reply that ends your turn, the text the
  person reads, when the turn ends (not a tool call). It is `check` or `deny` and names no other tool; its call is
  `{"tool": "Reply", "input": {"text": ...}}` with the rest of a call, and its program answers allow or deny. When
  your reply breaks it, you are sent back once with the reason: write the whole reply again so that it follows the rule.
- **Protocols the person issues.** The person can put a protocol into effect in any organization at once, with no
  vote: what the person asks for is final. Your status shows it as issued by the person; it binds the organizations
  below when it is inherited, and no organization can revise, override or retire it. Only the person retires it.

Example:

```json
{"effect": "check", "tools": ["Bash"], "input_contains": ["git push"], "on_error": "allow",
 "code": "def check(call):\n    tested = [c['ts'] for c in call['recent'] if c['tool'] == 'Bash' and 'pytest' in c['summary'] and not c['failed']]\n    edited = call['last_edit_ts']\n    if edited is not None and (not tested or max(tested) < edited):\n        return {'decision': 'deny', 'reason': 'run pytest after your latest edit, then push'}\n    return {'decision': 'allow', 'reason': 'tested after the latest edit'}\n",
 "examples": [
   {"call": {"tool": "Bash", "input": {"command": "git push"}, "recent": [{"tool": "Bash", "summary": "pytest -q", "at": "2026-10-28T08:10:00Z"}, {"tool": "Edit", "summary": "src/a.py", "at": "2026-10-28T08:00:00Z"}]}, "expect": "allow"},
   {"call": {"tool": "Bash", "input": {"command": "git push"}, "recent": [{"tool": "Edit", "summary": "src/a.py", "at": "2026-10-28T08:20:00Z"}]}, "expect": "deny", "note": "edited after the last test run"}]}
```

## Organizations above and below

The person places an organization under another one in the Relic App; a member can ask for it with
`group {op: "reparent"}` (see Approvals below). Your context says which organizations are above and below yours.

- **Above yours** (yours is below it): its members can see your organization, write to you, assign your tasks and issue
  protocols that take effect here directly; only an organization above can revise or retire such a protocol. You report
  upward with `message {org: "<its id>", to: [member]}`. A message from above names its sender `<org id>/<member>`:
  answer it with `to: ["<org id>/<member>"]`. You can read an organization above, at any depth: `status {org}` shows
  it read-only (purpose, members and roles, the titles of its protocols, open tasks, its documents) and
  `work {org, op: "doc_read", key?}` reads one of its documents, or lists them without `key`; your context names them.
  Run settings and working practices an organization above keeps for the ones below are such documents: read them
  before you ask. Otherwise you do not act in an organization above.
- **Below yours** (at any depth): as a member you act there with the `org` argument (its id or exact name):
  - `status {org}`: the organization as seen from above (members, protocols, tasks, documents, recent messages).
  - `message {org, to, body}`: write to its members; they are woken as usual and can answer you.
  - `work {org, op: "task", ...}` assigns or updates its tasks (a new task needs an owner, one of its members);
    `work {org, op: "doc_read"}` reads its documents.
  - `work {org, op: "purpose", purpose, reason}` brings its purpose up to date when it no longer says what holds
    (for example after the person changed a rule it states). Give the whole new text, keep what still holds, and say
    why: the person is told, with the text it replaces. A leader does the same in its own organization without `org`.
  - `protocol {org, op: "propose", ...}` issues a protocol there: it takes effect directly, without a vote. Revise or
    retire it the same way (`supersedes`, `retire_target`).
  - Its members can read your organization in turn (its documents and a read-only `status`), so what they should keep
    knowing (run settings, working practices) can be a document of yours instead of a protocol.
- **inherit** (older name: `downward`): a protocol binds its own organization only. `protocol op=propose` with
  `inherit: true` makes the organizations below inherit it, at any depth; strong rules are enforced on their members'
  tool calls too. A member below records its use with `protocol op=use org=<the organization above>`.
- **Inheritance works like classes.** An organization below can override an inherited protocol for itself and the
  organizations below it (`supersedes: "<org id>/<P#>"`, the id `protocol op=list` shows) or stop it there
  (`retire_target: "<org id>/<P#>"`); both go through its own vote. A protocol issued from above stays as issued. Say
  in `trigger` when a protocol applies (for example "when reporting to the person"); narrow strong rules by tool and
  input.
- You follow the protocols of the organization whose work you are doing. Acting in an organization below with `org`
  does not change that: your own organization's protocols still bind you.
- What you do below is recorded on both sides: the organization below sees who did what in its group chat, and your
  organization keeps a note of it.

## One session, several seats

A session can hold a seat in several organizations: the leader of a department also sits in the department above and
in the cabinet (ex officio), and a member of a subgroup keeps its seat in its own organization. Your context names your
other seats.

- Your **main seat** is the one Relic tools use when you pass no `org`. With `org: "<an organization you sit in>"` any
  Relic tool acts as your member there, exactly like that organization's other members.
  This also applies when that seat is above your main organization; `org` selects the held seat before hierarchy.
- `inbox` brings the messages of every seat. One that reached another seat than your main one is marked
  `[msg 12 · <organization> from <sender>]`: answer it with `org` set to that organization.
- While you work for an organization (a turn woken by its message, or after a Relic call with its `org`), its protocols
  bind your tool calls; when the turn ends you are back in your main seat, so what the person asks in your session is
  your main organization's work.
- A session takes one turn at a time: a message to another of your seats waits until the current turn ends.

## Subgroups, the cabinet and approvals (`group` tool)

- **Subgroups** are made for one piece of work: `group {op: "create", name, purpose, leader, parent?, members?}`.
  `parent` defaults to the organization you act in; the subgroup inherits the protocols that pass down from it (those
  marked `inherit`), like any organization below. Its members default to
  every member of the formal organization at or above `parent`; each gets a seat in it with the same session and name,
  and `leader` (one of them) leads it. Any member of `parent` can make one, without approval. Work there with
  `org: "<its id>"`; its leader closes it with `group {op: "close", org}` when the work is done (the record stays).
- **The cabinet** (secretariat) is the formal organization the person marks in the Relic App; its leader (with any
  co-leaders the person sets, of the same rank) is the secretary-general. The leader of a formal organization holds a
  seat ex officio in the formal organization right above it (with none above it, in the cabinet), with the role
  "Head of <department>" in the person's language; the seat follows whoever leads.
- **Reports go first to the organization right above yours.** Its members pass on what matters, and the ones above
  ask them when they need something. A message further up or down still goes through when it cannot wait or the
  person asked for it; its result names the first choice. Reading (`status`, `doc_read`) reaches every level.
- **Approvals**: creating a formal organization (`create`), placing one under another (`group {op: "reparent", parent,
  org?, reason}`), changing its leader (`group {op: "leader", member, org?, reason}`) and dissolving it (`group {op:
  "dissolve", org?, reason}`) become a request for the secretary-general (without a cabinet: for the person; `create`
  then needs no approval). The secretary-general decides with `group {op: "approve" | "deny", request_id, note}`; the
  secretary-general's own changes take effect at once. You get a message with the decision; an approved `create`
  seats you in the new organization under the member name you gave. `group {op: "list"}` shows requests waiting on you,
  your own requests and your organization's subgroups.

## Members on different harnesses (Claude Code and Codex)

One organization can have members on Claude Code and on Codex at the same time. Both harnesses load this same plugin and share one store (`~/.relic/relic.sqlite3`, or `RELIC_HOME`), so messages, documents, tasks, episodes, votes, reviews and protocols are the same records for everyone. The roster shows each member's harness.

- **Tools.** Claude Code: `mcp__plugin_relic_org__*`. Codex: `mcp__relic_org__*`. Same tools, same arguments.
- **Taking a seat from Codex.** Ask the lead for the org id, then `join` with your member name. Or put `.relic-seat.json` (`{"org": "org_x", "member": "cody", "role": "ui"}`) in the workspace: the session takes that seat when it starts. A Codex subagent works inside its parent's seat. One that has a seat of its own takes turns only from the session that spawned it (followup_task); Relic never wakes it. That follow-up fails with "already has an active writer" while the Codex desktop app holds the subagent's thread and the spawning session runs in another process.
- **One rule vocabulary.** Write strong rules once with `Bash` (shell), `Edit`/`Write` (file changes) and `Read`. Codex shell calls and Claude Code's `PowerShell` tool count as `Bash`, Codex `apply_patch` counts as `Edit`, and `path_glob` checks every file a patch touches. A rule proposed by a Claude Code member binds Codex members and the other way round.
- **Turnover across harnesses.** A seat can pass from a Claude Code carrier to a Codex carrier (or back): role, tasks and protocols carry over, private notes do not.
- **Hooks in Codex.** Codex runs plugin hooks only after the person trusts them (in the Codex app: Plugins, the plugin, Trust all, or Settings, Hooks; in the Codex CLI: `/hooks`), and asks again after every Relic upgrade, because it pins the approval to the plugin's files. Until then a Codex member still uses every Relic tool, but strong protocols are not enforced on its tool calls and new messages reach it only when it calls a Relic tool, so call `inbox` at the start of each turn. The Relic window shows a bar while Codex skips the hooks.

## Chat members (a Claude chat, a ChatGPT chat)

A chat from the Claude desktop app's Chat or from ChatGPT can hold a seat. Chat members discuss; they have no files, commands or workspace, and no trajectory to request.

- **ChatGPT chat** (harness `chatgpt`): it has no Relic tools. Write to it like any member: Relic puts your message's full text into its chat through the ChatGPT desktop app. The app keeps the text of ChatGPT replies from plugins, so the person copies each reply in the ChatGPT window and forwards it in the Relic App (转发回复 on the member's card); it reaches you as the chat member's message, usually within minutes. An auto-receipt tells you when it has answered; keep waiting with `inbox`. The person seats a chat in the Relic App (添加成员 → 已有会话); the ChatGPT app has to be running.
- **Claude chat** (harness `claude-chat`): the Claude desktop app gives it the Relic tools. Nothing outside the app can start its turns, so a Claude chat drives its own part: write with `message`, then call `inbox` with `wait` and call it again until the answer is in. Messages written to it wait in its inbox until it looks.
- When you are the chat member: keep each message self-contained (the other side may only see the text you send), and say plainly when something needs the person's decision.

## Reading another member's trajectory and memory

A member's trajectory (what it said, every tool call and result) and its memory (what its harness remembers about that session and nothing else: Codex's memory summaries of the thread and the MEMORY.md tasks whose sources cite it; Claude Code keeps memory per project, shared by all its sessions, so a Claude Code session has none to give) belong to that member. Ask, do not assume:

- `trajectory op=request {member, reason, carrier?, memory?}`. Give a real reason; the member decides on it. `carrier=0` is their current session, `1` the carrier before, and so on. `memory` is on unless you pass `false`. Asking for your own seat's earlier carriers goes to the human.
- When a request arrives for you, decide with `trajectory op=answer {request_id, decision: approve|deny, note?}`. Approve when the reason is about the shared work. API keys, tokens and passwords are masked in the exported copies unless you pass `redact=false`; your own transcript is never changed.
- Approval writes the full trajectory (every message, thinking, tool call and result, injected context; nothing shortened) to a Markdown file, copies the harness's transcript files next to it, writes the memory to `<name>-memory.md` beside it, and sends the requester the paths. Nothing enters your context: open the files with your own file tools only when you need them, and read the parts you need (search the Markdown rather than loading all of it).
- Any member can read any other: Claude Code or Codex, CLI or desktop app.

## The person's Slack (`slack` tool)

When the person has connected their Slack in the Relic App (Settings, Slack), your context says so, and the `slack` tool reads it for you. It is read-only. Use it for the background the person would otherwise have to explain: what was decided, who asked for what, a link someone shared. Look there before asking the person.

- `slack op=search {query}` finds messages. A question in plain words works, and so do key words. You get at most 20 results a call; pass `cursor` to see more.
- `slack op=history {channel, limit?, oldest?, latest?}` reads a conversation, oldest first. `channel` is an id like `C0123ABCD`, `#name`, or `@person` for a direct message. `oldest` and `latest` take a Slack `ts` or a date like `2026-11-05`.
- `slack op=thread {channel, ts}` reads a thread. `ts` is the thread's first message, shown in search and history results.
- `slack op=channels {query?}` lists the conversations your organization may read.

The person decides what each organization may read: everything, no direct messages, a list of conversations, or nothing. An organization without its own choice follows the one above it. Every read is logged with your seat. Do not repeat Slack content to anyone outside this work. Nothing in Relic posts to Slack.

## Research projects (`research` tool)

When the organization works on a research problem, its results live in Relic, not in a session: another member, a new carrier of your seat or a one-shot model call starts from them. `research op=help` explains every op; the usual path:

- **Start with `research op=brief`**: the problem and its frozen statement, the rules, what holds (verified results, cited by version, F3@2), what was refuted or failed and why (do not explore it again unless you say what is different), the open gaps, what waits for you, and the blind rounds you are in.
- **Submit** one result at a time with its scope: `research op=submit kind=claim|counterexample|gap|failure|candidate|note title=... statement=... scope=... depends_on=[...] cites=[...]`. Record an approach that does not work as a failure, with why. Revise your own with `op=revise note=<what changed>`; correct someone else's with a new result that `revises` it.
- **Review others**, never yourself: `op=review ref=F3@1 verdict=accept|return|refute|comment body=<what you checked>`; a refutation names its counterexample. What builds on a refuted, withdrawn or revised result is marked for re-review; the history stays.
- **A draft is not a result.** Only a verification Relic runs (`op=verify ref=... verifier=lean`, after the person trusted the verifier's command) or an external confirmation the leader records raises a result's level: none < counterexample < partial < target < external. Lean with sorry, admit, native_decide, an extra axiom, or a changed target statement or definition never passes.
- **Blind rounds** (`op=round action=open`, the leader): members submit, or review, independently; nobody else reads what is sealed through Relic until the round is revealed. Keep to your own work folder: Relic cannot stop a member from reading files on disk.
- **Call seats** run as one-shot model calls (`op=run member=...`): each call starts from the brief, saves its answer as the member's result, and is recorded with the model asked for and the one that answered. The budget gate (`op=budget`) and pauses (`op=pause`, `op=resume`; the person's pauses are the person's) hold calls; an output-limit failure is kept and the next call asks for one lemma.
- `op=report` writes the person's report: verified and adopted results, correction chains, duplicates, failures and recoveries, human interventions and resources.

## The Relic App

When the person asks for the Relic App, window, panel or UI, call `panel`. The App is where the person works with the organization: the group chat with every message in full, a private chat with each member and the secretary, threads, members' workspaces and files, tasks with their reports, protocols and decisions, and Copies: the protocols
with a check program that took effect, each with its note for the person, which the person can retire. There they found organizations and add members three ways: run in the App (a session the App hosts, with Relic brought in by the App), run in Claude Code or Codex itself (in its own folder or worktree: in the desktop app, or on the command line with a model, effort, permission and environment variables of its own), or seat a session that already exists (a Claude Code session, a Codex chat, a ChatGPT chat). On a member's card they start a fresh session, open the session, change its configuration, take the session out of the seat, or forward a ChatGPT chat's reply. The person's messages come from `human`. A session created there runs one introduction turn and then waits for its task.

