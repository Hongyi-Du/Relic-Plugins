# Responsiveness acceptance, Amendment 9

All execution is CI-only, with synthetic stores. The existing large fixture is
retained; `person-shape` adds the reported 14-organization store distribution.
On Windows, `person-shape` also runs at 150% display scale, the person's laptop
setting: layout rounding differs at a fractional scale, and a layout cycle that
ended the app there (2026-11-04) never happened at 100%.
No human message content is read into a fixture or artifact.

## Focused CI feedback

`Native responsiveness` can be dispatched with `phase` set to `all` (default)
or one of `open-every-chat`, `switch-chats`, `idle`, `workflows`, `history`,
`monkey`; `client` can be `both` (default), `windows`, or `macos`. Both synthetic
profiles remain in the selected platform's matrix. Contract tests always run.
For example, to check the Windows history change on the branch:

```powershell
gh workflow run native-responsiveness.yml --ref native-apps -f phase=history -f client=windows
```

A selected phase passes the existing `--phase` option to `run.py`. Its aggregate
report has `acceptance_eligible: false` and `complete_matrix: false`, even when
that phase passes. `all` omits `--phase` and keeps the complete six-phase run.
A platform-only dispatch proves only that platform, not cross-platform delivery.
The concurrency key includes the phase, so focused feedback cannot replace a
pending complete run. Pushes still run both platforms, both profiles and all
six phases: four measurement jobs plus the unchanged contracts job. Final
acceptance requires that complete matrix on the final commit. No measurement
threshold, deadline, receipt or success condition changes for focused runs.

With `scale` left at 100, `large` runs at 100 percent and `person-shape` at 100
and 150; 125 and 150 run every set at that one scale. After a change to the
conversation list run `history` at 125 and at 150 too. A fault that lost the
message being read came in three of four runs at 125 percent, but at 100 in one of
a hundred (runs 50750636149 and 50755270501).

## Installed 1e1fc14 findings

The sidebar's ItemClick handler wrongly required ClickedItem to be a
ListViewItem. WinUI returns the Content of an explicitly supplied item
container, so the actual Grid payload never invoked its Select action. This
is the direct navigation defect; there is no intentional restriction to the
current organization. The observer must likewise match the real row.Content
payload, and still prove actual selection, visible body and one-second timing.
MainWindow.cs:204 returned
immediately when Refresh was busy, so Select's await (:262) did not mean the
requested chat had rendered. It then forced root.UpdateLayout on the old tree.
Refresh :244 rebuilt every region for any successful event refresh. The chat
was a plain StackPanel (MainWindow.cs:31): Conversation.cs:327–357 constructed
the complete 1,000-message page on the UI thread. NativeLabel.cs:283–288 and
:495–502 also queued repeated drawing on root changes and every Arrange.
Those are verified source defects; the person's missing dump does not identify
a unique cause for all 209 threads or the 2.5 GB working set. Current bounded
preparation, dirty checks, virtualized rows and navigation completion checks
must be proven by the actual click/idle/switch gates below.

## Shared native manifest v2

The runner starts a fresh native process for each phase, always in this order:
`open-every-chat`, `switch-chats`, `idle`, `workflows`, `history`, `monkey`.
Each phase produces its own `responsiveness-report.json`, including failures;
the aggregate fails if any phase fails or is absent. An earlier functional
failure must not suppress later phases. A native crash is recorded explicitly.

The manifest retains `output`, `fixture`, `seconds`, `seed`, `plan`, `monkey`,
and `max_ui_stall_ms`; it adds `version: 2` and `phase`. Native completion must
echo `phase` and `seed`. Only `monkey` runs the randomized deck for `seconds`
(at least 180). Other phases finish after `plan` without starting that deck.
`performance-ready.json` also includes `phases_version: 2`; the driver rejects
an older client before it accidentally repeats the entire legacy monkey run
for each independent phase. This is an explicit failure, never a skipped pass.

| Phase | Native behavior / receipt |
| --- | --- |
| `open-every-chat` | A reverse tour of every organization header (`kind: "organization"`), then every separate group and private chat row. Actual sidebar clicks; no direct model-selection substitution. Each action records `click_events >= 1`, `latest_visible: true`, and `open_ms <= 1000`, from actual input to real latest content drawn in the selected chat. A genuinely empty chat requires the actual empty state. Sidebar realization/positioning is reported separately. |
| `switch-chats` | One complete warm-up tour (`warmup: true`), then exactly 200 switches (`warmup: false`, `switch_index: 0..199`). Same real-click/content/one-second assertions. Heartbeats identify `switch:<index>` while each measured switch runs, so the external process monitor measures resource plateaus. |
| `idle` | Wait for real conversation readiness, then set heartbeat action to `idle-measure` and leave it untouched for at least 12 seconds. Completion includes an action with `idle_seconds >= 10`. The external runner measures actual process CPU over a full ten seconds, not a self-reported percentage. |
| `workflows` | Existing pane, resize, menu and dialog coverage, with group selections preserving the original context. Three `quick-member` actions open an organization and at once one of its members; the overview in the right panel must name that organization within three seconds. The monitor, the research workbench and the organization chart stay open until they have drawn the synthetic sessions, results and organizations; the monitor stays for one more of its 5 s reads. At the end full collections must free what every closed dialog showed (Windows). |
| `history` | Existing production-input paging and actual first/last message checks. Original page sizes, reading-anchor checks and deadlines remain. The first jump to the top is asked for in the middle of a redraw (Windows): a message that arrives must not take a scroll back. Before it, 15 fast notches of the wheel up through messages not drawn yet must move the text on the screen at least 80 percent as far as 15 single notches do, and never replace every message there (Windows). At the end, in a window made up to a third lower, the row below a long message must go to its place while the text of that message is drawn (Windows). |
| `monkey` | Existing seeded real-pointer randomized deck for at least 180 seconds, with live synthetic messages and SSE events. Original distinct-target/input receipts remain. |

All phases retain the 250 ms main-thread limit, 1 GiB RSS and 160-thread limits.
Idle CPU must be below 2 percent of **one core** over ten seconds. Resource
reports retain raw samples and medians, including idle and successive blocks
of the 200 switches, so startup cache allocation is distinguished from growth.
After a complete warm-up tour, the four 50-switch RSS medians must stay within
32 MiB and thread medians within two threads. The App runs with a fixed .NET
collection budget of 16 MB (`DOTNET_GCgen0size`), because .NET sizes it by the
processor's cache: on machines with 260 MB of cache the same switches took 35 to
51 MB more memory with its own budget, with this one 10 to 19 MB on every machine
(run 50725730277). During idle, the ending median
may grow by no more than 1 MiB and no threads over the beginning median. Raw
values remain available for review. The fixture pauses only its own synthetic
event producer during idle; the app's background behavior remains active.
These are additional checks; they do not replace the complete history or
monkey requirements. Missing native v2 support fails explicitly.

The Windows probe still dispatches at 40 ms. Healthy heartbeat file writes
are batched within 200 ms; pending requests, new maxima and action changes
publish without that batching, and exit flushes the last record. `sequence`
counts published records while `pings` counts actual UI replies. No CPU time
is subtracted, and no responsiveness or resource limit is adjusted.

## Long sessions of the Windows App

The App does not get slower the longer it runs. The largest chat of `large` read
back ten times in a row, with another organization opened in between, took 26 to
29 s the first time and 26 to 30 s the last on three machines, and the working set
fell from 357-376 to 299-307 MB (run 50731444646). Rows that cost twice as much
late in a `monkey` run (50729009152) came with every request to the local server
taking twice as long too: that machine had slowed down.

## Garbage collections of the Windows App

`timings.jsonl` has one `gc.collection` line for each, with its pauses. The call
stacks of run 50716441843 (`large`) show who asks for them:

- The App's own allocations.
- C#/WinRT: each managed reference to a native object reports 1,000 bytes of
  memory pressure, and .NET collects the whole heap after about 4,200 of them,
  however small it is ([CsWinRT issue 2594](https://github.com/microsoft/CsWinRT/issues/2594)).
  That is one collection for every other click. Their pauses are 1.3 to 3.7
  percent of the time chats take to open, at most 74 ms in one opening (run
  50710809630), so the App does nothing about them.
- XAML looks at the process's memory every 50 frames and forces a blocking
  collection when it has grown by 50 MiB (`CCoreServices::TrackMemory`). In
  `history` those took 129 ms (median) and up to 254 ms, because every page of
  older messages made tens of megabytes of garbage. `ChatItem` is why it no
  longer does: a page may cost what it adds, not what is already loaded.

Two ways to shorten them were measured and left alone. One build ran with either
setting, in turn on the same machine:

- One pause for each full collection instead of one in the background
  (`System.GC.Concurrent` off). It looked right, because WinUI holds every thread
  that touches its objects from the start of a collection to its end
  ([ReferenceTrackingStarted](https://learn.microsoft.com/windows/windows-app-sdk/api/win32/microsoft.ui.xaml.hosting.referencetracker/nf-microsoft-ui-xaml-hosting-referencetracker-ireferencetrackermanager-referencetrackingstarted)),
  so the window waits longer for a background collection than `pauses_ms` says. But
  a collection in the background keeps the next one from starting, and without it
  there were 41 to 98 percent more. Nine phases on one machine each had half the
  stalls over 100 ms (run 50734549025); five of them on nine machines had 70
  percent more, 3.6 against 6.2 for one run of each, and the longest pause while
  older messages load doubled, from 62 to 120 ms (run 50741300125).
- Fewer of them, with 32 or 96 MB nobody uses in the heap: .NET waits until the
  heap has grown by a share of its size. Instead of 647 full collections there
  were 238 and 181, and chats opened 4 to 6 percent faster. But each had more to
  clean at once, and stalls over 100 ms went from 0.5 to 4.7 and 17.1 (run
  50737930191).

They are most of what is left of long stalls. Six full Windows runs (50718817878,
50722322017, 50724144281, 50729009152, 50730184806 and 50731632184) had 70 stalls
over 100 ms, the longest 202 ms; in 45 of them a collection took at least a
quarter of the time. 14 of the others drew long messages while paging back, and
three opened the monitor before it filled a few rows in each frame.

## Cold starts of the Windows App

After a restart of the computer the code of the App and of Windows is read from
the disk when it first runs, a few pages at a time, and the thread that runs it
waits. It shows on a slow disk and in the first start of a new version; on a fast
SSD, with a program Windows has seen start before and reads ahead for itself
(SysMain, the first ten seconds of a start), hardly at all. `StartupPrefetch` has
whole files read on a background thread instead, also those that the window's
thread asks for only later: `ninput.dll` when a wheel first turns or a menu first
opens, the input method's modules at the first key, WinUI's own late modules and
Segoe UI Variable in the first chat, the time zones when .NET first writes a date.

Measured with the files of the App and of Windows out of memory before each
start, the versions in turn on the same machines:

| Run 50731328225, 5 machines | 04d667b, 20 starts | This change, 20 starts |
| --- | --- | --- |
| Waiting for files of the App and of Windows once the window is up, mean / longest | 236 / 2563 ms | 6 / 36 ms |
| Waiting for the page file and the font cache, mean / longest | 32 / 135 ms | 45 / 336 ms |
| Starts with a stall over 100 ms / over 200 ms | 9 / 2 | 7 / 1 |
| Longest stall | 1409 ms | 352 ms |
| Stalls over 100 ms spent on the page file or the font cache, not counted above | 0 | 2 |
| From the start to the window being ready, median | 14.5 s | 14.3 s |

The page file and the font cache are out of memory only because the test empties
it: a restart leaves the page file unused, and Windows itself has read the font
cache long before anyone starts the App.

The new version's two longest stalls in this run, 352 and 168 ms, and half of one
of 123 ms were reads by other threads of the App, for whose locks the window's
thread waited: `d3d10warp.dll`, the software renderer of computers without a
graphics card, and `UIAnimation.dll` in the first scroll. Both are read ahead
since.

- Files that nothing has loaded yet have to be on its lists. With only the loaded
  modules read ahead, the window's thread once waited 2.5 s for `ninput.dll` in
  the first menu (run 50724377005).
- The reads need the normal priority. In background mode Windows holds them back
  while anything else reads, so they were still going on when the first chat was
  drawn: 5 of 13 starts had a stall over 250 ms, at normal priority none of 13
  (the same run).
- Asking for everything the start loads from the first managed line on did not
  make the start shorter (11 starts each, median 19.1 s against 16.9 s, run
  50726115207): until the window is up it mostly waits for Windows's own modules.

## Changes for the clients

- 2026-11-02: Optional manual CI `phase`/`client` selectors provide smaller
  feedback runs. This is workflow routing only; both clients consume the same
  existing v2 manifest and all complete push gates remain required.
- 2026-11-02: `latest_item_id` / `latest_item_kind` identify the independent
  chronological tail from the actual server chat page, including a `notice`.
  `latest_message_id` still identifies the last numeric message and must be in
  the loaded page; it must not be mistaken for the page tail when a later event
  follows it. Opening requires the actual tail's visible drawn body, the correct
  selected chat and native input receipt. Fixture organization metadata adds
  `latest_group_item_id`, `latest_group_item_kind`, `latest_private_item_ids`
  and `latest_private_item_kinds`. Both clients must consume these fields.
  This corrects an expectation error; no events, timestamps, page sizes or
  acceptance deadlines are changed. Tests derive both identities independently
  through `app.views.chat` and verify the event rows are untouched.
- 2026-11-02: Both clients must consume `phase`, echo it in their completion,
  implement the real-click open/switch phase and idle marker/receipt above.
  The Windows/shared session owns the manifest, aggregation and external
  process measurements; the macOS session owns its native input/readiness.
  No shared HTTP route or payload change is required.
- The chosen name is `switch-chats` (the Mac request called it `switch-200`).
  Chosen action timing is `open_ms`; include the independent expected and
  actual visible IDs in the action receipt. `fixture.profile` identifies the
  data set. Idle is a single `kind: "idle", seconds: 12` plan action, with
  `idle_seconds` in its result. Extra platform diagnostics are welcome, but
  these shared field names are required. Each chat plan includes independently
  generated `latest_message_id` and `expected_empty`; the fixture also exposes
  `latest_group_message_id` / `latest_private_message_ids` for organization
  clicks needed to reveal a private chat. These expectations are not copied
  from the client's currently displayed model.
