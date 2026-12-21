# Native responsiveness contract

The current Amendment 9 contract is
[docs/native-responsiveness.md](../../docs/native-responsiveness.md).
`--profile large|person-shape` selects either synthetic data set. With no
`--phase`, all six independent phases run in priority order and produce an
aggregate `responsiveness-report.json`, plus one full report per phase.
A failed phase does not prevent later phases from running. `--phase` is useful
for focused iteration, but a single-phase report is not full acceptance.

This harness runs only in GitHub Actions. It creates its own synthetic store;
it never reads or copies `~/.relic`, and never launches a provider/member session.
Diagnostic runs additionally resolve retained DWrite/Direct2D/WinUI native
frames after the measured process has exited. `resolve_symbols.py` reads the
actual DLL's CodeView GUID and age, downloads that exact PDB from Microsoft's
public symbol server, and runs the helper in offline resolution mode. Original
snapshots are retained unchanged; large downloaded PDBs are excluded from the
artifact. Resolution failures are recorded, never guessed from nearby exports.
Symbol work cannot change the measured responsiveness result or make a
diagnostic run eligible for acceptance.
Use `python scripts/performance/run.py --client windows|macos --exe ... --output ...`.
The driver exports `RELIC_PERF_MANIFEST`, `RELIC_PERF_OUTPUT`, `RELIC_HOME`,
`RELIC_ENGINE_ROOT`, `RELIC_PYTHON`, and isolated native-state/config directories.

The manifest is JSON, version 2:

```
{version:2, phase:"open-every-chat", client:"windows", output:"...", seconds:180, seed:1729,
 max_ui_stall_ms:250, fixture:{home,port,token,instance,pid,workspace,
 orgs:[{id,members:["secretary",...],group_messages:5500}],counts:{...}},
 plan:[{id,kind,...}], monkey:[{id,kind,...},...]}
```

`plan` is the selected phase's deterministic action list. The client must execute every row
through the same production controls/commands as ordinary interaction, recording
the actual result. `monkey` is a seeded repeating action deck; run it for at least
`seconds` in the `monkey` phase, not for a fixed small number of actions.
Other phases do not run the monkey deck. `switch-chats` includes a complete
warm-up tour followed by exactly 200 measured switches. `idle` pauses only the
fixture's synthetic producer; real app background work remains measured.
Kinds and fields:

- `group`: `org`; select the organization's group conversation.
- `private`: `org`, `member`; select that member's private conversation.
- `pane`: `pane` is `overview`, `workspace`, or `files`.
- `resize`: `width`, `height` are logical DIP/point sizes; the normal minimum
  applies. Sizes cross the 1180 inspector breakpoint (1440, 1180, 1024, 960).
- `menu`: `name` is `file`, `edit`, `view`, or `help`; open and dismiss it.
- `dialog`: `name` is `settings`, `about`, `neworg`, `member`, `tasks`, or
  `protocols`; open and dismiss it without committing changes or starting
  sessions. The deck returns to the largest organization for these dialogs.
- `scroll-history`: `org`; repeatedly scroll upward and fetch older pages until
  the actual first historical message is reachable, then return to the latest.
  The result must include `pages_loaded`, `oldest_message_id`, and
  `history_complete`. Merely scrolling the first page is not completion.
  On Windows, first passively verify the initial final row, send an actual
  upward wheel, and drive the real scroll control to request earlier pages.
  Layout while reading history must not enable automatic following. Return
  with an actual End key on the focused conversation, require its routed key
  event, then passively verify the final row. Every boundary must be realized,
  visible and within 1 DIP; the driver never invokes paging/follow business
  methods or repairs the bottom with repeated numeric offsets.

Native monitoring starts as soon as the UI dispatcher/window exists, before
initial organization rendering. A single background worker posts at most one UI
probe at a time, approximately every 50 ms. It must continue publishing even if
the UI is stuck. Write files atomically into `output`:

- `performance-ready.json`: `{pid,unix_ms,phases_version:2}`; identifies the real process and phase support.
- `heartbeat.json`: `{unix_ms,sequence,pings,max_ui_stall_ms,
  pending_since_unix_ms,action}`. Use epoch milliseconds; pending is 0 when no
  probe awaits dispatch. The max measures actual UI probe round-trip latency.
- `performance-complete.json`: `{actions:[{id,kind,target,elapsed_ms,passed,...}],
  errors:[],max_ui_stall_ms,random_seconds,random_actions,seed}`. Include every
  exhaustive plan id; do not record synthetic successes or bypass production
  rendering in performance mode. `random_actions` is a count.

Every monkey action has a unique `id:"monkey-<index>"` and must also include
`pointer_target:"<actual control identity>"` and `click_events:<integer >= 1>`.
`click_events` is the number observed by the actual target control's native
click/action event handler during that action. It is not a count of requested
input injections or a constant assigned after changing the model. Dispatch real
pointer input (Windows pointer injection; macOS NSWindow mouse events or CGEvent)
and wait for the actual control to handle it. Keep the production action outcome
and native click receipt together. Use stable target identities, such as
`sidebar`, `files`, or `help-menu`, rather than per-action unique labels.
The count of individual monkey receipts must equal `random_actions`; each must
have a nonempty target and an observed click, and the full 180-second phase must
click at least two distinct targets. Pure model navigation does not satisfy this
requirement. These click checks supplement the unchanged exhaustive action,
duration, 250 ms UI latency, and resource-growth gates.

The driver samples RSS, CPU seconds, and thread count using psutil. On Windows it
also records `IsHungAppWindow` and a bounded WM_NULL response probe against the
owned process's top-level window. It fails on any UI probe over 250 ms, a native
error, incomplete action coverage, fewer than 180 random seconds, a hung window,
or an unresponsive watchdog. A first failure retains at least two additional
seconds of observations before the owned process is stopped, giving a failed
baseline actual stall/resource numbers rather than just a missing-file error.

On Windows, the shared JSON snapshot reader opens with `CreateFileW` and
`FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE`. It then transfers the
handle to Python's managed file object and closes it after reading. This lets
native heartbeat/completion writers and the synthetic `live-updates.json`
producer atomically replace snapshots while the watchdog holds the old snapshot
open; ordinary read opens can block replacement because rename requires delete
sharing. This is reader/writer coordination, not a heartbeat grace-period change.
The share flags and handle ownership have mock-only CI regressions. See the
[Microsoft CreateFile sharing contract](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-createfilew).
Windows atomic replacement can still briefly leave the path pending deletion:
run 41165740664 recorded `PermissionError` reading `heartbeat.json`. Only that
Windows read error is retried, at most ten attempts with 2 ms between attempts
(18 ms of scheduled waiting). Persistent denial still raises and fails the run;
missing/incomplete snapshots keep their existing behavior. Mock regressions
cover transient success, persistent failure, and the unchanged non-Windows path.

Resource gates are fixed before the baseline: peak RSS <= 1 GiB, peak threads
<= 160. After exhaustive actions have warmed the content, three consecutive
30-second windows must not grow by more than 32 MiB each (the lowest RSS of
each) or 4 threads each (their medians). These limits detect sustained growth
rather than a single normal cache allocation: loading a chat of 5,485 messages
takes 100 to 200 MiB for some seconds and gives them back, and where that fell
between two windows their medians rose without a leak. In `switch-chats`, the medians of the four
50-switch blocks may not rise by more than 32 MiB (RSS) or two threads from any
block to a later one, also after a fall. A fall alone does not fail: Windows
retires idle loader and RPC threads about a minute after startup, and .NET
returns unused memory to the system (decided by the person on 2026-11-03).
All raw samples and computed medians are kept.
The main process and owned descendants are sampled separately; native process
values are the gate, and child-process values remain diagnostic evidence.

The fixture contains 13 organizations, 42 members in its busiest organization,
four members in each of the other 12, a 5,500-message group, three 1,250-message
groups, long Markdown messages, private messages for every seat, 420 tasks,
hundreds of notices, and protocol/episode records. It exercises the real server
and store, including SSE hints at a bounded 10 Hz burst rate during exhaustive
actions. Once heartbeat `action` starts with `random` or `monkey`, the same one
producer switches to continuous 10 Hz hints and inserts one genuine synthetic
message every two seconds. `live_updates` retains actual published/stored counts.
This monkey-phase addition was fixed before the first passing candidate and
does not affect the initial-load baseline. The driver removes its trigger on
cleanup; no thread is created per message. A fixed random seed controls content
and action order.

`native-responsiveness.yml` runs candidate measurements as a required job.
Its `mode=baseline` workflow-dispatch input labels a pre-fix measurement but does
not weaken the gate or turn failures green. Run it on the instrumented pre-fix
commit to compare the same fixture and policy with the candidate. Artifacts
contain synthetic data and receipts only. Product packaging remains in the
existing `Native apps` workflow.

An explicit `--diagnostic` option (workflow-dispatch `diagnostic: true`, default
false) keeps observing a failed native process for up to **30 seconds** after
the first violation, instead of the normal two seconds. This can expose a later
crash and preserve its stack after an initial UI stall. It changes only that
post-failure observation window: all violations remain in the report and every
250 ms violation still fails. Process exit or a completed native receipt ends
observation earlier. Automatic push runs never enable it.

Diagnostic reports always include `diagnostic: true`, `acceptance_eligible: false`,
`failure_observation_seconds: 30`, and `passed: false`; the command exits with
failure even if it observed no product violations. Their workflow/artifact names
are marked diagnostic. A diagnostic result is never acceptance evidence and its
longer-window memory/thread peaks cannot be compared directly with the normal
two-second failure baseline. Ordinary candidate and baseline measurements keep
`diagnostic: false`, a two-second failure window, and all original strict gates.

Only explicit Windows diagnostic runs build the C++ native UI-thread helper
from `native/windows/Relic.Diagnostics` using the runner's CMake/MSVC/SDK, and
install Microsoft's `dotnet-stack` 8.x into `native-build/diagnostics`. Nothing
is installed, built or run on the person's machine. The first UI probe pending
for at least 250 ms (measured using the heartbeat worker's own timestamp),
failed completed UI probe, or failed Windows window-response probe starts
sampling. Only in enabled Windows CI diagnostics, when the actual heartbeat
action begins exactly with `dialog:`, the pending-probe sampling threshold is
100 ms so the collector can reach short modal layout stalls before they end.
This early sample does not append a product error or start the post-failure
observation timer. The acceptance limit remains 250 ms; ordinary runs and
other action names keep their existing behavior. `monkey dialog:` is not an
early-modal match. `trigger_details` separately records the action, observed
pending duration, `sampling_threshold_ms`, `acceptance_ui_limit_ms:250`, and
`early_modal_sample`. A 100 ms trigger is diagnostic evidence, not a recorded
250 ms violation, and diagnostic runs remain ineligible for acceptance.

The diagnostic order is two native snapshots followed by one managed
`dotnet-stack report -p <owned native pid>` report. Each helper is windowless;
at most one is in flight, with at most three reports, a five-second deadline
per report, and a fifteen-second total sampling window. Native reports are
separated by at least 100 ms after completion. The watchdog continues polling
and never waits for a report while its loop runs; timed-out collectors are
killed and the owned collector is cleaned up when measurement ends.

The native helper validates the window/thread PID, briefly suspends the UI
thread to copy the SDK CONTEXT and up to 256 KiB of stack, then resumes through
RAII before using standard DbgHelp callbacks to unwind the copy. Symbol lookup
is local-only, without a symbol-server path or downloads. JSON Lines explicitly
report truncation, unavailable frames, resumption and timings; incomplete
unwinding is not labeled complete. See the helper README for SDK references.

Outputs are separated as `stacks/native-stack-NN.stdout.txt` (JSON Lines),
`stacks/managed-stack-NN.stdout.txt`, and corresponding `.stderr.txt` files.
`stacks/sampling.json` and the final report's
`diagnostic_stacks` retain the trigger, process IDs, command, timings, exit code,
and any collector errors. Native or managed collection can suspend or otherwise
perturb the target, so these captures are diagnostic-only
and can never count toward acceptance. Ordinary runs never install or start
the collector; their scope, observation window and thresholds are unchanged.
See Microsoft's [dotnet-stack report documentation](https://learn.microsoft.com/en-us/dotnet/core/diagnostics/dotnet-stack)
and [tool-path installation documentation](https://learn.microsoft.com/en-us/dotnet/core/tools/dotnet-tool-install).
