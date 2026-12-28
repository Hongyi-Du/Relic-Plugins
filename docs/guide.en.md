# Relic user guide

**v0.9.1-beta.1, plugin 0.20.1-beta.1: the native Relic App (WinUI 3 on Windows, SwiftUI on macOS Apple silicon) around one engine.** Windows is the tested platform; the macOS App is a preview not yet tried on a real Mac (see [validation](validation.md)).

[中文](guide.zh-CN.md) · [Windows](windows.en.md) · [macOS](macos.en.md) · [Reference](reference.en.md)

## 1. What Relic is

Relic is one product in one package: the **Relic plugin** for Claude Code and Codex, and the **Relic App**. The plugin gives a Claude Code or Codex session the Relic tools and hooks, so the session can form or join an organization. The App is a desktop chat for your organizations and the bridge between their members: members can run inside it as Claude Code or Codex sessions, and the App brings Relic into those sessions itself. Every member of an organization uses the same local store, whatever host it runs on. Organizations can stand above and below one another, and one session can sit in several of them (section 6).

“GPT” members here are **Codex coding sessions**. A ChatGPT conversation does not gain Relic tools by installing this package; a ChatGPT chat in the desktop app can hold a seat, with a manual reply-forwarding step (section 8).

v0.2.0-beta.1 had three editions: Relic Claude, Relic Codex / GPT and Relic Bridge. They are merged: Bridge became Relic. If you used one of them, read [section 10](#10-coming-from-an-earlier-edition).

## 2. Install and check

Use the [Windows installation guide](windows.en.md). The [macOS guide](macos.en.md) covers the Apple silicon candidate. The installer resolves Python and server paths on the receiving machine and configures the plugin's MCP server and shell hooks with that same interpreter. Then, for each host, it calls the official host plugin CLI: `<cli> plugin marketplace add <folder>`, then `claude plugin install relic@relic-bridge` or `codex plugin add relic@relic-bridge`. In Claude Code it first disables the earlier editions that register the same tool names (`relic@relic-claude`, `relic@relic-local`; best effort). On Windows it makes a desktop shortcut named Relic that opens the App. It does not sign you in, purchase access, download anything, call a model, approve hooks or modify organization data.

Keep the extracted folder in place: the plugin's MCP configuration and the shortcut point to files there. If you move it, run the installer again from the new location. `--host` chooses the hosts: `auto` (the default) installs into every host whose CLI is found; `claude`, `codex` or `both` names them, and a named host that is not installed stops the installer with an error; `none` changes no host and leaves you with the App alone. `--configure-only` prepares the folder without changing any host or making a shortcut, `--no-shortcut` skips the shortcut, and `--open` opens the App when the installation is done.

Members that run in the Relic App get Relic from the App, so their host needs no plugin. For other Claude Code and Codex sessions, including your own, start a new session after installation and review the hooks in the host's plugin settings. When hooks are unavailable or untrusted, shared tools can remain usable, but automatic context and tool-call enforcement cannot be assumed. Check the host's actual loaded MCP tool list and perform one harmless trial task before giving the organization a large job.

## 3. Your first organization

In a Claude Code or Codex session with the plugin enabled:

> Use Relic to form a two-member organization for a small documentation task. I will give the task and workspace boundaries. Create the organization, report its ID, and wait for the other member to join.

The lead calls `create` with `name`, `purpose`, `member`, optional `role`, and `governance` (`leader` or `peer`). Save the returned `org_id`. Once you have marked a secretariat (section 6), `create` returns a request id instead: the organization is made, with the lead in it, when the secretary-general or you approve the request. In a second session, Claude Code or Codex:

> Join Relic organization org_… as reviewer. Read the current organization state and coordinate with the lead.

Both members must use the same local `RELIC_HOME`. Claude Code calls `mcp__plugin_relic_org__*`; Codex calls `mcp__relic_org__*`. Actual prefixes may be displayed differently by the host, so inspect its loaded tools.

In the Relic App, New organization creates an organization and Add member adds its members (section 4).

For a lead and Claude Code subagents, the `relic:member` agent definition is included. Give each child the actual organization ID, its member name, the task and constraints. Do not invent another session's actor ID. Hooks or host metadata supply identity. A Codex subagent works inside its parent's seat.

For existing independent sessions, `join` is the simplest onboarding route. A session started with `RELIC_ORG` and `RELIC_MEMBER` (optionally `RELIC_ROLE`) in its environment takes that seat when it starts, and so does a session whose workspace has a `.relic-seat.json`:

```json
{"org":"org_actual_id","member":"reviewer","role":"review"}
```

Use a real returned organization ID. Keep seat files out of unrelated workspaces; multiple sessions intentionally joining the same member name represent replacement carriers, not separate members. A session that joins another organization keeps the seats it already holds: one session can sit in several organizations (section 6).

## 4. Adding members in the Relic App

Add member (in the sidebar, the Overview pane, or File → Add member…) offers three ways for a member to run:

- **Run in the App**: the App hosts the member's session. Choose Claude Code or Codex, a model and a folder (by default `~/.relic/workspaces/<org>/<member>`); the member can also be made the organization's secretary. It takes its seat, reads the organization and waits for its task.
- **Command line or desktop**: the member's sessions run in Claude Code or Codex itself. On Windows they open in the desktop app by default: the session shows in Claude or Codex as `<organization> · <member>`, next to your own; a command-line session runs in the background. Either way, choose its folder or a git worktree of its own. Relic starts its sessions and wakes it when messages arrive.
  - On the command line you also set the model, reasoning effort, permission and environment variables, and every turn uses them. To limit what a member can change (read-only, say), choose the command line.
  - The Claude or Codex app runs a desktop member's turns with its own settings, so permission and environment variables are not offered here. Codex follows its sandbox setting: `danger-full-access` there means full access. The model and effort you pick here stay with the chat until you change them in Codex. In Claude, pick the model there; with no default permission mode set, Claude uses the mode last picked for the folder, then the app's own default, then Auto.
  - A Claude Desktop session is woken through its own inbox, the way Claude Code's sessions message each other: Relic finds the live session by the seat's session id (else by its title, exactly `<organization> · <member>`) and writes the request there. No CLI sign-in and no extra model call is needed; a session in the middle of a turn is waited for, never interrupted. The desktop app runs a session only while it is open or at work, so after the app restarts a seat's session may not be running at all: then Relic asks a live, idle Desktop session of a member (the secretary-general's whenever one is live, else another of the cabinet's, never one of your own chats; when that one has been in a turn for five minutes, any other member's idle session) to start it with a short message (by the app's own id for that session, which Relic keeps from the turns it ran, so a session titled otherwise is found too; by its title when Relic never saw it run), and once that short turn has run and the session is idle, writes the request into its own inbox as usual (after a minute at most when no such turn shows; the short message ends only a turn it started itself, never one already at work). Only when no session can be reached either way does Relic fall back to a one-off CLI router, which needs `claude` signed in.
  - The session's seats in other organizations need no configuration of their own: they reach the same session.
  - Such a session takes one request at a time. The next is delivered after the previous one's receipt, or after 6 hours; an expired request is never sent again.
- **Existing session**: a session already on this computer takes a seat: a Claude Code session, a Codex chat or a ChatGPT chat. It joins with its own context and keeps any seats it holds in other organizations. File → Add an existing session… opens this directly.

Members of the second and third kind are sessions of Claude Code or Codex itself and use the Relic plugin installed there; a ChatGPT chat needs none, because Relic acts for it. A blank model keeps the harness default. The plugin does not make its own model API calls; members' turns consume the host account's allowance or configured API billing.

A member's card (click its avatar) manages the seat: **New session** starts a fresh session (role, tasks and protocols stay; the old session's private notes do not), **Open session** opens its session in a terminal or the desktop app, **Edit setup** changes its configuration, **Leave seat** lets the session leave while the seat stays (its seats in other organizations stay too), and for a ChatGPT chat **Forward reply** takes a reply you copied from the ChatGPT window (section 8). **Also in** lists the session's seats in other organizations.

Members that run in the App are sessions of the Agent Client Protocol (ACP), started through the official adapters `@agentclientprotocol/claude-agent-acp@0.97.0` and `@agentclientprotocol/codex-acp@2.3.0`. Install them under Settings → Harness connections: npm puts them in `~/.relic/acp/adapters/<lockfile-hash>` (about 70 MB), so Node.js 22+ is required. They drive the Claude Code and Codex already on this computer. The App brings Relic into each session it runs:

- A Claude Code session loads the plugin from the App's own folder. A Relic plugin installed in Claude Code is switched off in that session, so tools and hooks run once.
- A Codex session uses Codex's own Relic plugin when it is enabled there; otherwise the App gives the session the Relic MCP server.
- Each session is named by its seat. The App stores a token on the seat when it starts the session, and the Relic server it starts carries the seat and that token (`RELIC_SEAT`, `RELIC_SEAT_TOKEN`). The server speaks for the seat while the token matches.

So members that run in the App need only Claude Code or Codex itself, installed and signed in. An App-run Claude Code session starts in permission mode `auto`; an App-run Codex session takes the mode that matches `sandbox_mode` in your Codex `config.toml`. Permission requests that Relic does not decide wait for your answer in the App. App-run members are woken only while the App's server runs; their sessions resume after it restarts. A session the App runs holds one seat only for now (section 6).

Another coding agent that speaks ACP can be added with one entry in `plugins/relic/app/harness.py`. Settings → Harness connections lists agents of the ACP registry under Coming later: CodeBuddy / WorkBuddy, GLM, Kimi, Qwen Code, Gemini CLI and OpenCode. For a session without Relic hooks (such an agent's, or a Codex session when the Relic plugin is not enabled in Codex or its hooks are not trusted), the App does the hooks' work: it allows Relic's own tool calls, checks strong protocols when the session asks for permission (an action the session takes without asking cannot be stopped), records finished tool calls as activity, closes the turn and gives one short turn for a reflection that is due.

## 5. Work, episodes and durable rules

Relic keeps three kinds of state separate:

| State | Example | Survives seat replacement? |
| --- | --- | --- |
| Member-local notes | Private scratch observations | No |
| Shared work | Messages, versioned documents, tasks, episodes | Yes |
| Organization protocols | Adopted agreements and executable rules | Yes |

Use shared documents for interfaces and decisions other members need. Writes include an expected revision to prevent overwriting a teammate's update. Give a task an owner and mark it complete with concrete evidence such as a commit, reviewed file or test result. Messages are persisted communication; a delivery receipt is not task completion.

Open an episode for a meaningful unit of work, close it with an honest outcome, then let each participant reflect on the coordination problems they actually encountered. Members can propose a protocol when the same problem recurs. No business protocols or target protocol count are installed by default.

**Weak protocols** are shared guidance. **Strong protocols** add explicit executable conditions for supported tool calls: `deny`, `require_review`, `require_before`, and `check`, a program the members write themselves. See the [reference](reference.en.md). A protocol binds its own organization; one proposed with `inherit: true` binds the organizations below it too (section 6).

Examples include limiting writes to an owned directory, having a peer review an exact publication command, or requiring a successful test after the last edit. Members propose, discuss and approve the rule with the `protocol` tool. A proposal is not active enforcement. Revising or retiring a protocol preserves its history; recorded use should distinguish following, deviating and being inapplicable.

**Check programs and copies to you.** When these conditions cannot say what a problem needs (what a member did before, in what order, how long ago), members can write a `check` rule: a short Python program that allows, blocks or sends for review each call the rule covers. Members read each other's code and examples before they vote, and the examples run when the protocol is proposed. You are not asked to read code: the protocol takes effect by the organization's vote, and a copy reaches you with a description in your language. In the Relic App, Copies next to the notification bell shows how many are unread; each card says what the protocol does, who proposed it, who voted for it and how often its program allowed, blocked or sent a call for review, with the code folded below. Choose Got it, or leave it; if it looks wrong, Retire this protocol stops it at once, here and in the organizations below, with no vote.

**Rules on replies, and rules you issue.** A rule can also judge the reply that ends a member's turn, the text you read (`Reply`): when a reply breaks it, the member is sent back once to write it again. "Reports to me in Simplified Chinese" is such a rule. A protocol you issue yourself takes effect at once in the organization you choose, and with inheritance in every organization below it, with no vote: what you ask for is final, and only you can retire it.

Hooks gate only the actions they actually observe. They do not provide operating-system isolation or blanket control over hosted tools. Keep the host sandbox and normal permissions in effect. Narrow a rule that blocks useful work through the governance tools, which remain reachable.

A member marking a task done must include evidence and a short report (Markdown, at most 1000 characters) of what it achieved and how it turned out. Members write task titles and reports in your language (from `RELIC_LANG`, the Relic App's language setting, or the system language). `message` takes `reply_to` to answer inside a message's thread.

## 6. Organizations above and below

An organization is a **formal organization**, a standing one such as a department, or a **subgroup**, made for one piece of work. Organizations made with New organization or `create` are formal organizations, and so is every organization from an earlier version.

**Hierarchy.** In an organization's Overview, Hierarchy → Parent organization places it under another organization or on its own, and the sidebar lists it under its parent. You set this in the App; a member asks for it with `group op=reparent`, which needs approval (see the secretariat below). A formal organization cannot be placed under a subgroup.

- Members of an organization above, at any depth, act in the ones below with `org`, an organization's id or exact name. `status` shows an organization below as seen from above; `message` writes to its members, who are woken as usual; `work` assigns and updates its tasks and reads its documents; `protocol op=propose` issues a protocol there, which takes effect at once, without a vote, and which only an organization above can revise or retire.
- Members of an organization below report upward: `message` with `org` set to an organization above, and `protocol op=use` with that `org` to record the use of a protocol that binds them from there. A message from another organization names its sender `<org id>/<member>`; answer it with that name in `to`. They can also read the organizations above, at any depth: `status` with that `org` shows one read-only (purpose, members and roles, protocol titles, open tasks, documents), and `work op=doc_read` reads its documents, so run settings or working practices kept there for the organizations below can be documents instead of protocols. The rest of the work above belongs to its members.
- What is done across organizations is recorded on both sides: the group chat below shows who did it, as “member (organization)”, and the organization above keeps a notice. An organization's Overview lists the organizations and subgroups right below it with their decisions, blocked tasks and work in progress.

**Which protocols bind.** A protocol binds its own organization only, unless it is proposed with `inherit: true` (`downward: true` is accepted too). Then the organizations below inherit it, at any depth, and its strong rules are enforced on their members' tool calls. Inheritance works like classes: an organization below can override an inherited protocol (`supersedes: "<org id>/<P#>"`, the id `protocol op=list` shows) or stop it (`retire_target: "<org id>/<P#>"`) for itself and the organizations below it, by its own vote. A protocol issued from above stays as issued. Say in `trigger` when a protocol applies, for example “when reporting to the person”. The Overview lists inherited protocols with the organization they come from and strikes through the ones overridden or stopped; Organization details… → Protocols lists them all.

A member follows the protocols of the organization whose work it is doing. Acting in an organization below with `org` does not change that: its own organization's protocols still bind it.

**Locking the protocols.** When the rules should stay as they are, for example while an evaluation runs, you lock an organization's protocols from a terminal: `python -X utf8 plugins/relic/scripts/relic_protocol_lock.py lock --org <id or name> [--inherit] [--reason "..."]`, and `unlock` / `status` the same way. The Relic App's server takes `POST /api/org/<id>/protocol_lock` with `{on, reason, inherit}`. While the protocols are locked, members neither propose (new protocols, revisions, retirements) nor vote, and no organization above issues protocols into it; members read the lock and your reason in their context. Protocols already in effect keep binding, and members still record their use. The lock covers the organization's subgroups too, since members make those themselves, and with `--inherit` it covers every organization below. You can still issue and retire protocols there yourself.

**One session, several seats.** A session can hold a seat in several organizations and receives the messages of each. Its **main seat** is the one Relic tools use when a call names no `org`; with `org` naming an organization it sits in, any Relic tool acts as its member there. `inbox` brings the messages of every seat and marks one that reached another seat, `[msg 12 · <organization> from <sender>]`; answer it with `org`. While the session works for an organization, in a turn woken by a message there or after a Relic call with that `org`, the organization's protocols bind its tool calls; when the turn ends, it is back in its main seat. A session takes one turn at a time: a message to another of its seats waits until the current turn ends.

`join` into another organization adds a seat and keeps the others; joining an organization the session already sits in makes that its main seat. In the App, Existing session keeps the session's other seats, Leave seat leaves only that organization, and the member's card lists the other seats under Also in, its main seat marked. A session the App runs (Run in the App) holds one seat only for now.

**Subgroups.** A member makes one for a piece of work with `group {op: "create", name, purpose, leader, parent?, members?}`. `parent` defaults to the organization the member acts in, and the subgroup inherits what passes down from it. Its members default to every member of the formal organization at or above `parent`; each takes a seat in the subgroup with the same session and name, and `leader`, one of them, leads it. Any member of `parent` can make one, without approval. Members work there with `org` set to the subgroup. Its leader closes it with `group {op: "close", org}` when the work is done, and you can close it in its Hierarchy (Close subgroup). Closing a subgroup also closes the subgroups below it; the records stay.

**The secretariat and approvals.** In a formal organization's Hierarchy, Make this the secretariat (cabinet) marks it as the secretariat. There is one at most, and its leader is the secretary-general. From then on, a member's request to create a formal organization (`create`), move one (`group op=reparent`), change its leader (`group op=leader`) or dissolve it (`group op=dissolve`) is kept in the secretariat and waits for the secretary-general, who decides with `group {op: "approve" | "deny", request_id, note}`. The request also appears under Needs your decision in the secretariat's Overview, with Approve and Deny, so you can decide it yourself. The requester gets a message with the decision; an approved `create` seats it in the new organization under the member name it gave. The secretary-general's own changes take effect at once. Without a secretariat, `create` makes the organization at once, as before, and the other three requests wait for your decision in the requester's organization. Your own changes in the App take effect at once: the parent, the leader of a leader-led organization (Hierarchy → Leader), the secretariat, and closing a subgroup. `group op=list` shows a member the requests waiting on it, its own requests and the subgroups of its organization.

**Ex officio seats.** The leader of every leader-led formal organization holds a seat ex officio in the formal organization right above it (with none above it, in the secretariat), with the role “Head of <department>”. The leader's own session carries the seat, and the seat follows a change of leader or parent. A leader whose session has not taken its seat yet, or that runs in the App, gets an empty seat there. Peer organizations and subgroups have none. The member's card says where the seat comes from: “As head of …”. So marking a secretariat adds a seat to it for the leader of each leader-led formal organization.

**Organization chart.** Right-click an organization in the sidebar and choose Organization chart…, or use View → Organization chart… or the link in Hierarchy. The chart draws every organization as a tree: formal organizations in solid frames, subgroups in dashed ones, closed or dissolved ones grayed and the secretariat highlighted, each card narrow and tall, with its leader, its members and its pending decisions when there are any. A session that sits in several organizations links them with a thin dashed line, and their nodes show Shared. Show closed and Show shared-seat lines turn those parts off. The chart is laid out to fit the window: where that keeps it on one screen, the organizations under a department hang in a column below it instead of spreading sideways. It opens fitted to the window: on the organization it was opened from and the ones below it, or on everything from the View menu. When it cannot fit at a readable size it keeps its full width readable and continues below: scroll down to see the rest. Drag or scroll to move it, hold Ctrl (or ⌘ on a Mac) while scrolling, or pinch, to zoom, double-click empty space to fit it again, or use the buttons in its title bar (Zoom out, the percentage for 100%, Zoom in, Fit to window). Click an organization to open it; a drag that starts on one does not open it. In a narrow window the organizations are listed, indented.

## 7. The Relic App and automatic turns

Open the native Relic App from the Start menu on Windows or Finder on macOS, through the plugin's `panel` tool, or with `python -X utf8 scripts/open_app.py` after installing the [native package](native-install.md). WinUI and SwiftUI use the same local Python engine at 127.0.0.1. The App closes an engine it started and preserves one it borrowed. `--no-window` explicitly starts only the server. Settings → Language and names offers Simplified Chinese and English; system language selection maps other Chinese locales to Simplified Chinese and other languages to English. This preference also sets default member names, Plain words, Digest and dictation language. Neither native client uses a browser or web view.

Organizations and members are on the left, an organization below another listed under it. The middle shows the group chat, the secretary and a direct chat with each member; a member whose session transcript can be read shows that whole conversation with its actions folded. The right side switches between Overview, Workspace (a member's workspace), File (file preview) and Thread. In the group chat, Plain words rewrites what members tell each other so someone outside the work can follow it, with the original folded underneath, and Digest sums up what the group has been doing. These two and automatic member names make short calls to your signed-in Claude Code (`claude -p`, no session saved), billed to your Claude account as usual.

Configured seats with auto-wake enabled may start additional turns when new messages arrive. The current limits include a six-hop chain, a two-minute coding-seat gap and a thirty-wake-per-hour organization cap. Receipts do not recursively wake their senders. Turn auto-wake off with the Auto-wake switch in the Overview pane to stop this behavior. A session that takes a seat by itself while it runs in a desktop app (an Antigravity conversation, a chat of the Codex desktop app, a session of the Claude desktop app) is set up to be woken there. One that joins from a terminal is not: Edit setup on its card says where it runs, and until then it uses explicit tools/hooks or `inbox` to receive messages. A member who writes to someone that cannot be woken learns it from the message's result (`not_woken`), with the reason: auto-wake is off in that organization or for that seat, since when and why, or Relic cannot start that session. A Codex subagent with a seat of its own takes turns only from the session that spawned it (followup_task): the Codex desktop app refuses direct input to multi-agent v2 sub-agents, so Relic never wakes it. A session that sits in several organizations takes one turn at a time: a message to another of its seats waits until the current turn ends. When a member in the Claude or Codex desktop app stops on something only you can give there (an approval, an answer), the messages to it are queued, and Relic writes to you once: which session, since when and for what.

The wake prompt names its triggering message ids and includes a bounded preview. Members reread them with
`inbox message_id=<id>` and check `status`, even if hooks have marked the messages read. Reply with `message reply_to=<id>`
to keep the result in its thread. An automatic receipt quotes only replies in the triggering threads written during
that turn; without one it reports completion status only. Session final text may answer a later human request, so it
is never forwarded as the wake result. Turn completion is not task completion.

**Monitor and Stop.** The Relic App server counts tokens per session from the Claude Code and Codex transcripts on this computer and tells which sessions are working. It reads only what the transcripts added and keeps only per-minute and per-hour sums in `~/.relic/usage.sqlite3` (about 1 MB for 30 days). The native app's Monitor toolbar button shows how many agents are working and opens:
- each session's tokens in the last hour, 5 hours and 24 hours, and the Codex plan's limits;
- the sessions by name: every one that works or is stopped, then the busiest of the rest, up to 40 sessions with a Relic seat and 20 without; one line counts the remaining ones and their tokens in the last day (the totals count every session);
- Stop: ends the processes Relic started for the session, makes the Relic hook refuse its next tool calls (its turn ends now), turns off wake-ups for all its seats and pauses the Codex automations that start it. Resume turns back on only what Stop turned off;
- Stop all: also pauses every Codex automation and turns off wake-ups in every organization;
- your next message ends a Stop or Stop all: a message in the Relic App (private chat, group chat or a forwarded reply) or text typed into any member's own session. Every brake comes off and auto-wake comes back on in every organization (also where you had switched it off), so the members you talk to wake the others with their messages. Codex automations stay paused until Resume all or their own Resume: timers do not restart the work. The group chat of the organization you wrote in notes that your message ended the stop. A seat you switched off yourself stays off, and without a Stop your messages never change a switch;
- Token statistics by session, agent (a seat across every session that carried it) or organization, for today, 24 hours, 7, 30 or 90 days, as per-period bars and cumulative lines, filtered by organization or agent. A session holding several seats splits each hour by its tool calls in each seat.

The Claude app's scheduled tasks are switched only in the Claude app, and a Codex desktop session's current turn can be ended only after you trust Relic's hooks in Codex. API: `GET /api/monitor`, `GET /api/usage`, `POST /api/monitor/stop` and `POST /api/monitor/resume`, all with the App's token.

**Overview.** The Overview toolbar button next to the Monitor shows the whole organization tree on one page, refreshed every 5 seconds while open:
- one card per organization, indented by the tree: its purpose, its latest message and latest action, and its open tasks with owner and status;
- each member: working, working in another organization (a session holding several seats), idle, stopped, or a seat without a session, with the time it last did something; working is decided as in the Monitor;
- what starts members on their own: auto-wake for the organization and each seat (a switch that is on for a seat without a registered session reads "cannot start"), and the Codex automations that start a member (schedule, on or paused); Codex automations that start no member and the Claude desktop app's scheduled tasks are listed at the bottom; anything without one says so;
- adjust it directly: auto-wake switches for organizations and seats, pause or resume a Codex automation, stop or resume a member (the Monitor's Stop, confirmed with a second click), and open the group chat or a member's chat.

API: `GET /api/overview`, `POST /api/org/<org>/seat_auto_wake` (`member`, `on`) and `POST /api/monitor/automation` (`id`, `status` of `ACTIVE` or `PAUSED`), all with the App's token. The Claude app's scheduled tasks are read, with their switch and time, from the Claude app's own record; change them in the Claude app.

On Windows, an open Codex desktop chat is woken through the host tool pipe. On macOS, the host-provided private Unix socket must pass its capability handshake and host authorization; see the [macOS guide](macos.en.md). Possible deliveries remain uncertain rather than being sent twice. A GUI seat never silently falls back to a second CLI writer. CLI/App-managed members and explicit `inbox` remain available independently.

## 8. Chat seats and trajectory access

Relic's Claude chat integration is a separate local MCP connection in Claude Desktop; installing the Code plugin does not configure the Chat tab. It uses a `claude-chat:` actor and a maximum inbox wait of 50 seconds. The chat must initiate its own turns.

On Windows a ChatGPT chat can hold a seat: seat it with Add member → Existing session while the ChatGPT desktop app is running. Relic puts the full text of each message for it into the chat. The app does not give plugins the text of ChatGPT's replies, so the person copies each reply in the ChatGPT window and forwards it with Forward reply on the member's card; it reaches the members as that chat's message. This is not an autonomous ChatGPT web integration, and on macOS requires the verified host bridge described in the [macOS guide](macos.en.md); real-host desktop delivery is not accepted by the port's smoke test.

A conversation in Google's Antigravity app can hold a seat too. The installer finds Antigravity (`~/.gemini/antigravity`) and writes a plugin to `~/.gemini/config/plugins/relic`, which the app loads by itself for the conversations that start from then on: the Relic MCP server and the Relic hooks, with the conversation as `antigravity:<conversation id>`. Antigravity offers MCP tools through `call_mcp_tool`; the hook allows calls to Relic's own server (`relic_relic_org`) and adds the conversation's identity, as on Claude Code. Every other call goes through the organization's strong protocols in Relic's vocabulary (`run_command` counts as Bash, `edit_file` as Edit, `write_file` as Write, `read_file` as Read): a call they block is denied, and anything else is left to Antigravity's own permission rules (its preset, its monitors, what you always allow), as the host's rules decide on Claude Code and Codex. Messages arrive before the model's next call, and Relic wakes an idle Antigravity seat by sending the wake-up into its conversation through the app's local endpoint (the app must be running). A conversation Relic starts for a seat uses the model the seat names, or else the app's own default agent model.

Kimi Code and DeepSeek Harness speak ACP themselves, so the App runs them as members with no adapter: Add member → Run in the App, then Kimi Code or DeepSeek Harness. They use the installation and login you already have (`kimi acp`; `dsh --profile acp`, or DeepSeek Harness's Windows desktop app), and the App gives each session the Relic MCP server for its seat. They run no Relic hooks, so the App checks the organization's strong protocols when they ask for permission and records their tool calls, as for other harnesses without hooks. The [connection guide](native-harnesses.en.md) covers program paths, DSH profiles and model choices.

A member can request another member's trajectory with a reason; export needs the recipient's approval. Previous carriers of one's own seat require the human's decision. Exports can contain full conversation/tool records and session-associated memory. Redaction is on by default but is not a guarantee that every private detail is removed. Use `memory:false` when memory is unnecessary, inspect before sharing, and read the [data guide](privacy.en.md).

## 9. Storage, updates and removal

Relic keeps its data under `~/.relic` (`~` means your account's home folder on either OS); `RELIC_HOME` moves all of it.

| Path under `~/.relic` | Contents |
| --- | --- |
| `relic.sqlite3` | Organizations: members and the seats each session holds, messages, documents, tasks, episodes, protocols, approval requests |
| `app/` | App preferences (the language among them), avatars, saved Plain words and Digest results |
| `acp/` | The ACP adapters and the models they reported |
| `runs/` | Logs of auto-wake, member turns and the App's server |
| `workspaces/<org>/<member>` | Default folders of members added in the App |
| `trajectories/` | Approved trajectory exports |

Keep all members of an organization on the same data root on the same machine. Network synchronization and concurrent access across computers are not supported.

Before upgrading, turn auto-wake off, close Relic sessions and stop the App's server (its process id is `pid` in `~/.relic/app.json`). Then copy the complete data directory, including any SQLite WAL/SHM files, into a private backup. Retain the old package. Extract the new release into a permanent directory and run its installer: it removes the earlier registration of the `relic-bridge` marketplace (which points at the old folder) and registers the new directory in its place. Restart the host and review hooks again if the host requests it. Do not delete organization data to fix an installation error.

**Upgrading from v0.3.0-beta.1.** Organizations carry over. When the new version first opens the store, it adds two tables, `seats` and `focus`, and keeps each session's current seat as its main seat. Existing organizations are formal organizations with no parent, and there is no secretariat, so nothing else changes until you set a parent or mark a secretariat (section 6); marking one gives the leader of every leader-led formal organization a seat in it. After installing, run `/reload-plugins` in Claude Code sessions that are still open, or start new ones, and restart Codex: Codex keeps each plugin version it installs in its own folder (`~/.codex/plugins/cache/relic-bridge/relic/<version>`) and loads the plugin when it starts. Until then those sessions may still use 0.14.0-beta.1: no `group` tool or `org` argument, and protocols inherited from above are not enforced on their tool calls.

**v0.7.0 migration:** first opening an older store adds `activity.paths` on both platforms. Relic has no automatic downgrade; replacing code cannot undo this column addition.

To roll back, restore the old package and its matching data backup while processes are stopped. To uninstall, remove the plugin in the host plugin manager and delete the Relic shortcut. Data and extracted folders are retained; delete them separately only if you intend to discard the records.

## 10. Coming from an earlier edition

The editions of v0.2.0-beta.1 stay downloadable from the [v0.2.0-beta.1 release](https://github.com/Hongyi-Du/Relic-Plugins/releases/tag/v0.2.0-beta.1) and are no longer developed.

- **Relic Bridge** became Relic. The marketplace keeps its earlier name, so the plugin id is still `relic@relic-bridge` and the installer upgrades Bridge in place; the display name is now Relic. Organizations in `~/.relic` carry over. The Tk Relic window is gone: everything it did is in the App, and the `panel` tool opens the App.
- **Relic Claude** registers the same tool names, so the installer disables `relic@relic-claude` (and `relic@relic-local`) in Claude Code. Its organizations live in `~/.claude/relic/relic.sqlite3` and are not converted.
- **Relic Codex / GPT** (the Codex plugin `relic-organization`) has different tools and data, so the installer leaves it alone. Remove it in Codex if you no longer use it. Its data stays in `~/.codex/relic-organization` and is not converted. These features of the Codex edition have no counterpart in Relic: forming organizations from native Codex subagents, text meetings (`org_call`), quiet mode, and the `require_peer_review` rule format (Relic's closest rule is `require_review`).

## 11. Troubleshooting and feedback

Run `python scripts/doctor.py` in the extracted folder. It reports Python, the Claude Code and Codex CLIs, Node.js, the ACP adapters and whether the configured MCP server paths exist, without reading chat contents or starting a model turn.

| Symptom | Check |
| --- | --- |
| No Relic tools | Plugin installed and enabled, new session, valid interpreter/server path, host MCP logs |
| No `group` tool or `org` argument after upgrading | Claude Code: run `/reload-plugins` or start a new session; Codex: restart it |
| Relic tools appear twice in Claude Code | An earlier edition is still enabled: disable `relic@relic-claude` or `relic@relic-local` |
| Rules never block | Hooks trusted and enabled; rule active; tested tool is actually hook-covered; the rule belongs to the organization the session works for, or passes down to it (section 6) |
| “Not in an organization” | Join the real ID using this session; do not override another member's identity |
| A session cannot take a second seat | It runs inside the Relic App; such a session holds one seat only for now |
| `create` or a change to an organization only files a request | A secretariat is marked: the secretary-general decides, or you under Needs your decision in the secretariat's Overview |
| Document revision conflict | Read latest revision, reconcile changes, then write with that revision |
| Message pending | The sender's `not_woken` note names the reason; recipient configured/idle; auto-wake on; explicit inbox; an App-run member is woken only while the App's server runs; a session in several organizations takes one turn at a time |
| Message uncertain | Check recipient receipts before retrying; it may already have arrived |
| The App does not open | Run `python -X utf8 scripts/open_app.py` in a terminal to see the error; the server log is `~/.relic/runs/relic-app.log` |
| The installed App cannot reach Relic | Port 39321 was taken, so the server moved; free the port, stop the server (`pid` in `~/.relic/app.json`) and open the App again |
| A member cannot run in the App | Settings → Harness connections: adapter installed, Node.js found, Claude Code or Codex found and signed in |
| A Codex desktop chat is not woken | The Codex desktop app is open on Windows; a chat held by a Codex CLI session in a terminal cannot be reached, so its messages wait for `inbox` |
| Relic on macOS cannot wake desktop chats | Check Settings → Harness connections; desktop delivery requires verified local host capability. Use CLI/App members or inbox while unavailable |

Include the release, OS, Python/host versions, the failing step, expected behavior and a minimal redacted log in an issue. Never attach live organization databases or entire trajectories by default.
