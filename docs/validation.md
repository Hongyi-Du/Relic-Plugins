# Validation / 验证记录

## v0.9.1-beta.1 — 2026-12-14

PR #55 on `main` `e1c4cd9` (the release of v0.9.0-beta.1) plus the release commit (guides, changelog, this record).
Plugin 0.20.1-beta.1: `scripts/relic_template.py research` and `replay`, the kept weekly reset for a budget that names
none, and the Goldbach template 1.0.1 with a quick start an agent follows.

| Check | Result |
| --- | --- |
| PR #55 Validate and Native apps | Validate (run 49210995043): `scripts/check.py` on windows-2025 with Python 3.11 and 3.13, macos-15 with 3.11, macos-26 with 3.13. Native apps (runs 49210995157 and 49210989016): WinUI and SwiftUI builds and tests, element contracts, reference parity. All passed on the head `c28883c` |
| Local suite | `scripts/check.py --suite relic` on `c28883c` on Windows: 926 tests passed (45 skipped); the packaging suite passed on `511961b` |
| Agent trial before the fix | A fresh Claude Code subagent with no Relic tools, no model calls and its own `RELIC_HOME`, given only the quick start link and the installed 0.9.0-beta.1 package, finished the offline example (the six verdicts as documented) and the N=3 case, but only by writing three scripts against `relic_core.research_tool.handle`: 45 tool calls, about 9 minutes. The person's own Relic data was the same before and after (16 organizations, no research results) |
| The agent path after the fix | From `c28883c` in a sandbox with the real Lean 4.36 toolchain: preview, import, `trust --yes`, `replay goldbach-campaign/offline --wait` (six of six as expected, 38 s), `replay goldbach-campaign/case-n3 --wait` (original refuted, counterexample verified, revision unverified; 6 s), then `research` submit, `verify --wait` (target), a self-review refused, `graph` and `report --json` |
| Native Apps | No change since v0.9.0-beta.1 apart from the version |
| Clean-environment acceptance | `scripts/research_acceptance.py --lean` on `f4d1b53` with the real Lean 4.36 toolchain and simulated members: 24 steps, 0 failed |
| A fresh agent with the published page | A fresh Claude Code subagent (no Relic tools, no model calls, its own `RELIC_HOME`) given only the published quick start and a package built from `f4d1b53` (engine identical to the release's) ran all seven steps with the page's commands: six of six verdicts, the N = 3 case as expected, the report. It did not read Relic's code or call its internals; 20 tool calls, about 4.5 minutes, against 45 calls and three scripts of its own before PR #55. The wording it still had to guess (where the data goes, the preview's line of missing answers, the levels in replay's summary, JSON followed by text) is clarified on `main` after the release |

本版让 agent 能在命令行里把哥德巴赫模板跑完：`research` 和 `replay` 两个子命令、没写重置时间的预算按第一次读到的本周重置停、
模板 1.0.1 的快速上手改成 agent 照着做的步骤。CI 两端全过；本机 926 个测试全过。修复前，一个只拿到链接的新 agent 靠自己写
脚本调内部接口才做完两个示例（45 次工具调用）；修复后在沙箱里用真 Lean 照页面命令跑：离线示例六项全对（38 秒），纠错案例对
（6 秒）。原生 App 除版本号外没有变化。发布后：干净环境验收 24 项全过；再让一个全新 agent 只拿发布的页面和同一提交打的安装包照做，它只用页面上的命令就做完了七步（20 次工具调用、约 4.5 分钟），没读源码、没调内部接口。

## v0.9.0-beta.1 — 2026-12-13

PR #53 on `main` `17d3018` (the release of v0.8.2-beta.1) plus the release commit (guides, changelog, this record).
Plugin 0.20.0-beta.1: the `research` tool, organization templates with the bundled Goldbach joint campaign template,
and the research workbench in the native App on Windows and macOS.

| Check | Result |
| --- | --- |
| PR #53 Validate and Native apps | Validate (run 49114532620): `scripts/check.py` on windows-2025 with Python 3.11 and 3.13, macos-15 with 3.11, macos-26 with 3.13. Native apps (run 49114532701): WinUI build, tests and unsigned installer; SwiftUI build, tests and app bundle; element contracts; reference parity. Both workbenches are tested against the plan the server's view gives for zh-CN and en-US (`native/fixtures/research-workbench.<lang>.plan.json`). All passed, and again on the merge commit `8be7248` (runs 49115577555 and 49115577662) |
| Responsiveness, workflows phase | Run 49113827982 on `c43e38c` (the next commit changes only the server's view of the budget, its words and the fixtures), Windows: the large fixture at 100% and the person-shape fixture at 100% and 150%, each opening the research workbench over 240 seeded results among the other dialogs. No UI stall exceeds 250 ms; the worst was 171 ms |
| Clean-environment acceptance | `scripts/research_acceptance.py` on `c43e38c`, on a Windows computer with its own `RELIC_HOME` and `HOME`: user A imports the Goldbach template, works a project and exports it; user B imports the copy, merged roles and independence warnings included. With simulated members and the real Lean 4.36 toolchain (copied into the run's own folder): 24 steps, 0 failed. Then with a very small number of real one-shot calls (Claude Code with claude-haiku-5-5, Antigravity with gemini-4-hydrogen-low, Codex with gpt-6-luna at low effort): 28 steps, 0 failed; the real reviewers answered `REVIEW F1@1 accept` with their reasons. Simulated and real evidence are recorded apart |
| Local suite | `scripts/check.py` on `1b3100c` (the head of PR #53) on Windows: passed |
| Windows native App | Clicked with UI Automation at 150% (DPI 144) on a sandbox store with 240 results: the toolbar button opens the workbench with its seven sections, a result opens its details, trusting a verifier changes its badge, and the budget line is shown |
| macOS native App | Built and unit-tested in CI only; not yet run on a real Mac. Published as a preview |

本版把科研协作做成 Relic 自带的能力：`research` 工具、组织模板（自带「哥德巴赫联合攻关」）和原生 App 里的科研工作台。CI 两端的
构建、测试、元素契约和一致性检查都过；Windows 响应速度测试三组配置都过，最长卡顿 171 毫秒。干净环境验收：模拟成员加真实
Lean 24 项全过；再加极少量真实模型调用 28 项全过，模拟和真实证据分开记。Windows 版在 150% 缩放下用 UI 自动化真点过科研工作台。
macOS App 只在 CI 里构建和跑过单元测试，还没在真实 Mac 上运行过。

## v0.8.2-beta.1 — 2026-12-13

PR #50 on `main` `8887295` (the release of v0.8.1-beta.1) plus the release commit (guides, changelog, this record).
Plugin 0.19.2-beta.1. The Monitor names a bounded list of sessions; the Windows and macOS panels show the rest as one
line, and the Windows panel builds its rows a few at a time.

| Check | Result |
| --- | --- |
| The failure itself | On 2026-12-13 the Windows App stopped answering when the person opened the Monitor (Windows Application Hang event 1002 at 10:44:59Z). The live view listed 642 sessions (36 with a seat, 606 without) and drew them all again every 5 seconds. Replayed on a copy of that computer's stores: `/api/monitor` was 412 KB with 642 rows before the change and 48 KB with 36 + 20 rows and one line for the other 581 after it |
| PR #50 Validate and Native apps | Validate (run 49104798093): `scripts/check.py` on windows-2025 with Python 3.11 and 3.13, macos-15 with 3.11, macos-26 with 3.13. Native apps (run 49104798162): WinUI build, tests and unsigned installer; SwiftUI build, tests and app bundle; element contracts; reference parity. All passed |
| Responsiveness, workflows phase | Run 49104717161 on `bc4f82e` (this release's code; the next commit changes only versions), Windows: the large fixture at 100% and the person-shape fixture at 100% and 150% each open the Monitor over 650 seeded sessions without a seat and stay for one 5-second refresh; 20 are named and 630 come as one line, and no UI stall exceeds 250 ms. The first attempt of person-shape at 150% stalled 261 ms while loading its first organization, before reaching the Monitor; its rerun passed (88 of 88 actions, worst UI stall 126 ms), and `main` without this change passed the same phase (run 49105859694) |
| Windows native App | Not clicked through before the release: the person was using the App. It is to be clicked on the person's computer after the install |
| macOS native App | Built and unit-tested in CI only; not yet run on a real Mac. Published as a preview |

本版修好了「运行监控」打开后把 Windows 版 App 卡死的问题。在出问题的那台电脑的数据副本上重放过：改之前面板一次收到 642 行，
改之后是 36 + 20 行加一行汇总。CI 的响应速度测试新增：在 650 个没有席位的会话上打开运行监控并停留一次 5 秒刷新，界面每次
卡顿不超过 250 毫秒。macOS App 只在 CI 里构建和跑过单元测试，还没在真实 Mac 上运行过。

## v0.8.1-beta.1 — 2026-12-13

PR #48 on `main` `b2e18d7` (the release of v0.8.0-beta.1) plus the release commit (guides, changelog, this record).
Plugin 0.19.1-beta.1; the native clients are unchanged except for the version.

| Check | Result |
| --- | --- |
| PR #48 Validate and Native apps | Validate (run 49069615455): `scripts/check.py` on windows-2025 with Python 3.11 and 3.13, macos-15 with 3.11, macos-26 with 3.13. Native apps (run 49069586424): WinUI build, tests and unsigned installer; SwiftUI build, tests and app bundle; element contracts; reference parity. All passed |
| The failure itself | Replayed with the new code on a copy of the store taken before the repair: with the organization's auto-wake off, the sender is told so and why; with it on, the Antigravity member that had joined by itself is woken, and its answer wakes the Codex desktop chat that had joined by itself |
| Live, on Windows | v0.8.0 repaired by hand with the settings the new version records: a Codex desktop chat's message woke the Antigravity member in 12 seconds, its answer woke the chat, and a message from a Claude desktop session was answered too. With this version installed the member woke in 13 seconds |
| Windows native App | Not clicked through for this release: its code is the one of v0.8.0 |
| macOS native App | Built and unit-tested in CI only; not yet run on a real Mac. Published as a preview |

本版只改了引擎。用出问题之前的真实数据副本重演过：开关关着时，发消息的人当场看到原因；开关打开后，自己加入的 Antigravity
成员会被叫醒，它的回复也能叫醒自己加入的 Codex 桌面聊天。本机先用同样的设置手工修好 v0.8.0 并实测了双向唤醒。原生界面代码
和 v0.8.0 相同，这次没有再点检；macOS App 还没在真实 Mac 上运行过。

## v0.8.0-beta.1 — 2026-11-27

`main` at `b0d05e0` (PR #2, Moonstring's Kimi Code and DeepSeek Harness merged with main `56ecd2b`) plus the release
commit (versions, guides, changelog). Plugin 0.19.0-beta.1 from `plugins/relic`; the native clients are WinUI 3 on
Windows and SwiftUI on macOS Apple silicon.

| Check | Result |
| --- | --- |
| PR #2 Validate (push run 46087870873) | `scripts/check.py` on windows-2025 with Python 3.11 and 3.13, macos-15 with 3.11, macos-26 with 3.13: all passed |
| PR #2 Native apps (runs 46087847420, 46087869789) | WinUI build, Core and Capture tests, unsigned installer; SwiftUI build and tests, app bundle; element contracts; reference parity (no missing keys, routes or flows on either platform): all passed |
| Release PR | The same Validate and Native apps workflows on the release commit; the published assets are that Native apps run's artifacts |
| Windows native App on this computer | Installed at `56ecd2b` on 2026-11-27 and clicked through at 150% scaling in a sandbox for the Antigravity flows (add member, existing sessions, settings card, member chat header) at `a3dfac6`. The Kimi Code and DeepSeek Harness changes after that were not clicked locally |
| Kimi Code and DeepSeek Harness | Fixtures with fake agents cover discovery, launch, model and effort options, MCP seat identity, permissions, cancellation and resume. Moonstring's live acceptance on Windows preceded the merge; no live Kimi or DSH session was run after it |
| macOS native App | Built and unit-tested in CI only; not yet run on a real Mac. Published as a preview |

Not run for this release, at the person's word: local fixture runs and local UI checks of the release build.

本版本发布前没有在本机跑测试，也没有在本机点检发布包（本人说不用）。依据是上表 CI 的结果：两个平台的 Python 测试、
原生构建、元素契约和对等检查全部通过。Windows 原生 App 在 11-27 装过 `56ecd2b` 并在 150% 缩放下点过 Antigravity
相关界面；Kimi Code、DeepSeek Harness 只有替身程序测试，合并后没跑过真实会话；macOS App 还没在真实 Mac 上运行过。

## v0.7.0-beta.1 merged candidate — 2026-10-28

HaochenGu's `release/macos-v0.4.1-beta.1` at `2d790de` is the integration base. `origin/main` at `76f0517`
(v0.6.0-beta.1) is merged into it without rebasing or squashing `ca5a2f3`, `6d637d4` or `2d790de`. Both platforms
use plugin 0.18.0-beta.1 from `plugins/relic`. The historical macOS evidence is retained below as a separate section;
it is not acceptance of this merged candidate. Published v0.6.0 and older changelog entries are unchanged.

### Local Windows checks

Windows, Python 3.14.4. Every fixture run used a temporary data/config/home directory and removed the invoking
agent's Relic, Claude and Codex session identity; it did not use the live App, user store or installed plugin.

| Check | Result |
| --- | --- |
| Full `scripts/check.py` | Packaging: 15 discovered, 13 passed, 2 macOS skips. Relic: 442 discovered, 404 passed, 38 platform skips; no failures |
| Direct `python -X utf8 -m unittest discover -s tests` in `plugins/relic` | 442 discovered, 404 passed, 38 platform skips; no failures (323.004 s) |
| Final packaging regression | Checks Windows ZIP plus macOS ZIP/tar.gz, extraction, installer configuration, permissions, LF launcher, checksums, platform README and identical plugin source outside OS launch templates |
| API export | `scripts/export_api.py`: 12 tools; exported schemas match v0.6.0 (no new MCP schema in this merge) |
| Upgrade behavior | Existing fixtures cover `activity.paths` addition and retained rows; changelog/guides warn that Relic has no automatic schema downgrade and rollback requires a pre-upgrade backup |

### Cross-platform audit and integration fixes

Audited `git diff v0.4.1-beta.1 origin/release/macos-v0.4.1-beta.1 -- plugins scripts install.command` (54 files).
The port has one shared implementation, not a second feature tree. The resulting boundaries and changes are:

| File group | Disposition |
| --- | --- |
| `relic_core/platform_support.py`, `runner.py`, `wake.py`, `scripts/relic_run.py`, installer/launcher scripts | Keep shared executable discovery and clean session environments. Native architecture, Finder/Terminal, Windows console flags and desktop gates branch on the platform |
| `relic_core/desktop.py`, `claude_desktop.py`, `gui_receipt.py` | Keep Windows named pipes and existing native messaging. Unix sockets and Mac capability gates use explicit Darwin checks; receipt validation and frame limits are common |
| `relic_core/paths.py`, `store.py`, `app/files.py`, hooks/ACP activity | Keep cwd, Unicode/volume-aware paths and exact activity records. Windows matching remains in its explicit Windows branch. Combine main's `activity_kind`, check/Reply rules and person-issued protocols with these records. Bind check-generated reviews to cwd/resolved targets just like ordinary reviews; add two regressions |
| `app/acp.py`, `hub.py`, `processes.py`, `web.py`, `scripts/relic_app.py` | Retain lifecycle and owned-child cleanup on both systems; POSIX groups and Windows taskkill/locking remain behind OS checks. Fix the observed Windows concurrent-start race: acquire the byte lock before writing an empty lock file; add an empty-owned-file regression |
| `app/harness.py`, `adapters/`, naming/explanations | Retain pinned ACP dependencies and managed jobs as common improvements. Node.js 22+ is required on both systems, documented in both guides; no adapters were installed during this integration |
| `app/static/`, locale JSON | Keep Mac shortcuts, file links and browser capability adaptation behind the server's platform/capability values or native CSS environment values. Main's Copies, subtree folding and movable organization chart remain common |
| Source hook/Claude launch templates, `scripts/package.py`, packaging fixtures | Revert the port's unconditional `python3` change for Windows Claude/hooks. Mac archives use `python3`; Windows preserves `python` (Codex keeps its existing `python3` template). Mac-only README and `scripts/macos_app.py` are selected during packaging; `install.command` keeps executable metadata. Verify other plugin bytes match across all archives |
| `release/`, release metadata and docs | Remove the superseded independent v0.4.1-macos publication plan/notes/README patch. Move installation content to normal docs and the single macOS package README, retain attributed historical validation, and use one 0.7.0-beta.1 / 0.18.0-beta.1 version pair |

During this integration, the remote advanced: HaochenGu published the existing v0.4.1-macos prerelease at
2026-10-29 03:00 UTC, added its CI evidence in `e1170f4`, and linked it from main in `d2aaed6`. Both documentation
commits are also merged without rewriting their history. Their existing release/tag/assets are retained as historical
downloads; this task creates no Release. The unified v0.7.0 candidate replaces the separate development plan.
The follow-up documentation conflicts retain unified candidate instructions, preserve the historical download links,
and place the port's final CI table alongside its earlier observations; the superseded `release/` plan stays removed.

Ten files conflicted in the initial merge: `server.py` (load checker plus paths/platform support), `store.py` (combine both runtime paths),
`docs/validation.md` (published records first, separate attributed port evidence), the two root READMEs and
`CHANGELOG.md` (unified candidate while preserving published entries), and four version files (`release.json`, both
plugin manifests, `relic_core/__init__.py`) set to the unified versions.

### CI and real-Mac boundary

The validation workflow runs Windows 2025 / Python 3.11 and 3.13, macOS 15 / Python 3.11 and macOS 26 / Python 3.13,
with Node.js 22. Both Mac jobs assert native arm64 Python and Node and run the real POSIX/macOS fixtures, not only
mocked platform branches.

All four jobs passed in [run 40811184226](https://github.com/Hongyi-Du/Relic-Plugins/actions/runs/40811184226)
on runtime commit `b38eaabb031c5a0b5fa7ed8cfff03eadf152caf5`; the following merges of `e1170f4` and `d2aaed6`
change documentation only. The final PR head is also checked before merge; its checks are linked from
[PR #1](https://github.com/Hongyi-Du/Relic-Plugins/pull/1).

| CI environment | Packaging | Relic | Overall |
| --- | --- | --- | --- |
| Windows 2025, Python 3.11 | 13 passed, 2 skipped | 404 passed, 38 skipped | 417 passed, 40 skipped |
| Windows 2025, Python 3.13 | 13 passed, 2 skipped | 404 passed, 38 skipped | 417 passed, 40 skipped |
| macOS 15 arm64, Python 3.11 | 15 passed | 439 passed, 3 skipped | 454 passed, 3 skipped |
| macOS 26 arm64, Python 3.13 | 15 passed | 439 passed, 3 skipped | 454 passed, 3 skipped |

All jobs also passed archive verification. The three Mac skips are Windows-specific fixtures; per-test reasons,
suite logs and results are retained in the workflow artifacts. / 四个作业与归档检查全部通过；两个 Windows 作业
各通过 417 项、跳过 40 项，两个 Mac 作业各通过 454 项、跳过 3 项 Windows 专用测试。

HaochenGu's signed-in pre-merge writer/reviewer workflow and isolated Mac installation/lifecycle are historical
evidence. The merged version still needs signed-in real-Mac acceptance for its new check/Reply/person-issued rules,
native desktop delivery, full browser/Finder/Terminal interaction and cancellation/resume/sleep. CI does not replace
those observations. No GitHub Release, website deployment or installation is part of this integration.

本合并以 HaochenGu 的原始分支为基础，保留三条原始提交及作者，合入 v0.6.0，统一为 v0.7.0-beta.1。
Windows 本地全套检查：打包 15 项中 13 通过、2 项 Mac 平台跳过；Relic 442 项中 404 通过、38 项平台跳过，无失败。修复 Windows
锁文件并发写入，并让 check 产生的审核绑定工作目录与解析路径；Windows 启动模板恢复为原有默认值。
移除独立 macOS 发布计划，保留移植者的历史真机证据。合并版真实宿主验收尚未完成；CI 与历史观察分开记录。

## v0.6.0-beta.1

Release: **v0.6.0-beta.1**, prepared 2026-10-28. Relic plugin 0.17.0-beta.1: a strong protocol's rule can judge the reply that ends a member's turn (`Reply`), checked by the Stop hook, and a protocol the person issues takes effect at once, with no vote. The store, the hook, the Relic App's server and page and the `protocol` tool's description changed.

| Check / 检查 | Result / 结果 |
| --- | --- |
| Relic fixtures (`--suite relic`) on Windows 11, Python 3.14.4 | 299 tests passed / 299 个通过 |
| Packaging (`--suite packaging`): installer and both archives | 4 tests passed / 4 个通过 |
| Rules on Reply and protocols the person issues in those fixtures (10 new tests) | A reply that breaks a rule on Reply sends the member back once, with the program's reason; the second stop of the turn goes through; a very short reply is not judged; a subagent's reply is not judged; a rule on Reply judges no tool call; a deny rule on Reply works with input_contains; a rule on Reply that names another tool, is require_review, has a path_glob or expects review is refused; the reply comes from the host's `last_assistant_message`, else from a Claude Code or Codex transcript. A protocol the person issues is active at once with no votes, binds the organization below when inherited, is not copied back to the person, and only the person can retire it; the App's server takes it with its token and refuses it without. / Reply 规则：回复不合格时成员带着程序给的原因被打回一次；同一轮第二次结束直接放行；很短的回复不判断；子代理的回复不判断；Reply 规则不管工具调用；deny 规则配 input_contains 可用；写了别的工具、用 require_review、带 path_glob 或例子期望 review 的 Reply 规则会被拒绝；回复取自宿主的 `last_assistant_message`，没有时取自 Claude Code 或 Codex 的会话记录。人下发的协议：立即生效、没有投票，带继承时约束下级组织，不抄送回给人，只有人能废除；App 服务带口令时接收、不带口令时拒绝。 |
| Real machine: the Claude Code CLI (Claude Haiku), with this plugin, seated in an organization on a temporary store where the person issued "reports in Simplified Chinese" (a check rule on Reply), asked for one short English sentence | Its first reply was sent back once by the Stop hook (one `protocol.blocked` event on Reply, one deny counted); its final reply was in Chinese ("您好，有什么我可以帮助您的吗？"). / 第一次回复被 Stop hook 打回一次（一条 Reply 的 `protocol.blocked` 事件，计一次拦下）；最终回复是中文（「您好，有什么我可以帮助您的吗？」）。 |
| Windows CI, Python 3.11 | 303 passed: packaging 4 + relic 299 / 303 个通过：packaging 4 + relic 299 |
| macOS arm64 CI, Python 3.11 | 300 passed, 3 skipped: packaging 4 + relic 296; the three skipped fixtures are Windows-only / 300 个通过、3 个跳过：packaging 4 + relic 296；跳过的三个只在 Windows 上有意义 |

CI: both platform jobs passed in [run 40791426995](https://github.com/Hongyi-Du/Relic-Plugins/actions/runs/40791426995) on source commit `d3dca5688f729cf3551f9ab99d140f24de2eb853`. The published package is built from the next commit, which only records this result. / 两个平台任务都在 [CI 40791426995](https://github.com/Hongyi-Du/Relic-Plugins/actions/runs/40791426995) 通过，受测源码提交为 `d3dca5688f729cf3551f9ab99d140f24de2eb853`；发布的下载包由下一个提交构建，该提交只记录这次结果。

`check.py` makes no model calls. macOS results remain development evidence only; macOS is not released.

**v0.6.0-beta.1** 于 2026-10-28 准备发布。Relic 插件 0.17.0-beta.1：强协议的规则可以检查成员每轮最后给人的回复（`Reply`），由 Stop hook 执行；人下发的协议立即生效，不需要表决。数据库层、hook、Relic App 的服务和页面、`protocol` 工具的说明都有改动。

`check.py` 不调用模型。macOS 结果仍只作开发验证，macOS 尚未发布。

## v0.5.1-beta.1

Release: **v0.5.1-beta.1**, prepared 2026-10-28. Relic plugin 0.16.1-beta.1, a front-end update to v0.5.0-beta.1: folding an organization in the sidebar hides everything under it, the organizations below it included, and the folding is kept across a reload. No server, hook, tool or store code changed, so the real-machine run of v0.5.0-beta.1 still describes how members run.

| Check / 检查 | Result / 结果 |
| --- | --- |
| Relic fixtures (`--suite relic`) on Windows 11, Python 3.14.4 | 289 tests passed / 289 个通过 |
| Packaging (`--suite packaging`): installer and both archives | 4 tests passed / 4 个通过 |
| Sidebar folding in headless Edge with real mouse input, in English and in Chinese, on a store shaped like a secretariat with eight organizations under it and subgroups below those | At first every organization shows; the secretariat's arrow hides every organization below it and marks it folded; the folding survives a reload; the arrow unfolds the tree as it was; a name opens its organization with its chats, and the open organization's name folds and unfolds its chats and the organizations below it; a leaf's arrow opens it; opening an organization by its address unfolds the secretariat above it; a search shows matches under a folded organization, and clearing it folds them away again; no console errors. / 一开始所有组织都显示；点秘书处的箭头，它下面的组织全部收起，并标为已折叠；刷新后仍是折叠的；再点箭头，树恢复原样；点组织名打开那个组织并显示它的会话，已打开组织的名字再点一下，会话和下面的组织一起折叠、展开；叶子组织的箭头直接打开它；通过地址打开一个组织时，它上面的秘书处自动展开；搜索时折叠组织下面的匹配项也显示，清空搜索后恢复折叠；控制台无报错。 |
| Windows CI, Python 3.11 | 293 passed: packaging 4 + relic 289 / 293 个通过：packaging 4 + relic 289 |
| macOS arm64 CI, Python 3.11 | 290 passed, 3 skipped: packaging 4 + relic 286; the three skipped fixtures are Windows-only / 290 个通过、3 个跳过：packaging 4 + relic 286；跳过的三个只在 Windows 上有意义 |

CI: both platform jobs passed in [run 40785955157](https://github.com/Hongyi-Du/Relic-Plugins/actions/runs/40785955157) on source commit `248288aabec8a28a963553a7f5c7704fe95f2bd8`. The published package is built from the next commit, which only records this result. / 两个平台任务都在 [CI 40785955157](https://github.com/Hongyi-Du/Relic-Plugins/actions/runs/40785955157) 通过，受测源码提交为 `248288aabec8a28a963553a7f5c7704fe95f2bd8`；发布的下载包由下一个提交构建，该提交只记录这次结果。

`check.py` makes no model calls. macOS results remain development evidence only; macOS is not released.

**v0.5.1-beta.1** 于 2026-10-28 准备发布。Relic 插件 0.16.1-beta.1，是 v0.5.0-beta.1 的前端更新：侧栏里折叠一个组织时，它下面的所有东西（包括下级组织）一起收起，刷新后保持折叠。服务端、hooks、工具和数据库的代码都没有改，所以 v0.5.0-beta.1 的实机运行仍然说明成员怎样运行。

`check.py` 不调用模型。macOS 结果仍只作开发验证，macOS 尚未发布。

## v0.5.0-beta.1

Release: **v0.5.0-beta.1**, prepared 2026-10-28. Relic plugin 0.16.0-beta.1: a strong protocol can carry a check rule, a program its members wrote, and a protocol with one is copied to the person when it takes effect; the person can retire it from the Relic App. The hook gate, the store (tables `cc`, `check_counts`, `check_alerts`), the `protocol` tool and the App changed.

| Check / 检查 | Result / 结果 |
| --- | --- |
| Relic fixtures (`--suite relic`) on Windows 11, Python 3.14.4 | 289 tests passed / 289 个通过 |
| Packaging (`--suite packaging`): installer and both archives | 4 tests passed / 4 个通过 |
| Check rules in those fixtures (25 new tests) | A proposal is refused when its code does not load, imports outside the standard library, has examples outside the rule or without an allow and a deny or review, gets an example wrong, or lacks `summary_for_person`; members read the full proposal before voting. Allow, deny and review work through the hook, with the program's reason. A timeout, an exception and code changed after the vote follow `on_error` and are announced once a day. Several programs run side by side; what a program starts ends with it, and its memory is capped. A copy is made when a protocol, its revision or one issued from above takes effect; the person's retirement stops it here and below. / 提案在这些情况下被拒：代码加载不了、import 了标准库以外的模块、例子不在规则范围里或缺少放行和拦下（或送审）、例子结果不对、缺 `summary_for_person`；成员投票前能读到完整提案。放行、拦下、送审都经 hook 生效，并带程序给的原因。超时、抛异常、投票后代码被改，都按 `on_error` 处理，一天提示一次。几个程序并行运行；程序启动的进程随它结束，内存有上限。协议、它的修订版、上级下发的协议生效时都会抄送；人废除后，本组织和下级都不再执行。 |
| Copies in headless Edge with real input, in English and in Chinese, on a store with three check protocols (one replaced by its revision, one whose program failed once) | The Copies button sits right after the bell and shows 3 unread; the panel lists the cards newest first, with the description, who proposed and approved it, when it took effect and its counts; the code is folded until opened, with its examples and scope; Got it lowers the unread count; Retire this protocol asks once, retires it, and the gate stops blocking for members here and below; both group chats show a notice; the protocol's details say the person retired it; at 480 px wide the button and the panel fit the window. / 「抄送」按钮紧挨铃铛，显示 3 条未读；面板按时间倒序列出卡片，写明说明、谁提的、谁投票通过、何时生效和计数；代码默认折叠，展开后有例子和适用范围；点「知道了」后未读数减少；「废除这条协议」先确认一次，废除后本组织和下级成员的调用都不再被拦；两个组织的群聊都有通知；协议详情写明是你废除的；480 像素宽时按钮和面板都在窗口内。 |
| Real machine: the Relic App's server from this plugin, on a temporary store, starts a Claude Code member and a Codex member through the installed ACP adapters | Both took their seats, answered their first turn and called `status`; each has the 12 Relic tools (`mcp__plugin_relic_org__*` in Claude Code, `mcp__relic_org__*` in Codex); no decision was left waiting. / 两个成员都入座、完成第一轮并调用了 `status`；各自都有 12 个 Relic 工具（Claude Code 里是 `mcp__plugin_relic_org__*`，Codex 里是 `mcp__relic_org__*`）；没有遗留待决定的事。 |
| Windows CI, Python 3.11 | 293 passed: packaging 4 + relic 289 / 293 个通过：packaging 4 + relic 289 |
| macOS arm64 CI, Python 3.11 | 290 passed, 3 skipped: packaging 4 + relic 286; the three skipped fixtures are Windows-only (the memory cap is a Windows job object) / 290 个通过、3 个跳过：packaging 4 + relic 286；跳过的三个只在 Windows 上有意义（内存上限用的是 Windows 的 job object） |

CI: both platform jobs passed in [run 40783713511](https://github.com/Hongyi-Du/Relic-Plugins/actions/runs/40783713511) on source commit `f8687b8e4116bc3795ffa4cfc4c709e6501c41cf`. The first push (`eed68b1`) failed one fixture on macOS: the test of a check program's environment did not allow `LC_CTYPE` and `__CF_USER_TEXT_ENCODING`, which Python and macOS give every process; `f8687b8` allows them and changes nothing else. The published package is built from the next commit, which only records this result. / 两个平台任务都在 [CI 40783713511](https://github.com/Hongyi-Du/Relic-Plugins/actions/runs/40783713511) 通过，受测源码提交为 `f8687b8e4116bc3795ffa4cfc4c709e6501c41cf`。第一次推送（`eed68b1`）在 macOS 上有一个测试没过：检查判断程序环境变量的测试没有放过 Python 和 macOS 给每个进程自带的 `LC_CTYPE`、`__CF_USER_TEXT_ENCODING`；`f8687b8` 只改了这一处。发布的下载包由下一个提交构建，该提交只记录这次结果。

`check.py` makes no model calls. macOS results remain development evidence only; macOS is not released.

**v0.5.0-beta.1** 于 2026-10-28 准备发布。Relic 插件 0.16.0-beta.1：强协议可以带 check 规则，也就是成员自己写的判断程序；带判断程序的协议生效时抄送给人，人可以在 Relic App 里直接废除。hooks 的判断、数据库（新表 `cc`、`check_counts`、`check_alerts`）、`protocol` 工具和 App 都有改动。

`check.py` 不调用模型。macOS 结果仍只作开发验证，macOS 尚未发布。

## v0.4.1-beta.1

Release: **v0.4.1-beta.1**, prepared 2026-10-28. Relic plugin 0.15.1-beta.1, a front-end update to v0.4.0-beta.1: the organization chart is moved, zoomed and fitted to the window and opens from an organization's right-click menu, and the English Organization details button wraps instead of widening the Overview. No server, hook, tool or store code changed, so the real-machine run of v0.4.0-beta.1 still describes how members run.

| Check / 检查 | Result / 结果 |
| --- | --- |
| Relic fixtures (`--suite relic`) on Windows 11, Python 3.14.4 | 264 tests passed / 264 个通过 |
| Packaging (`--suite packaging`): installer and both archives | 4 tests passed / 4 个通过 |
| Organization chart in headless Edge with real mouse input, in English and in Chinese, on a store shaped like a secretariat with eight organizations under it, subgroups and shared seats, at 1400×900 and 2400×1300 | The right-click menu opens the chart; fitted, every organization is inside the window (63% at 1400 wide, 100% at 2400); the wheel zooms; dragging moves the view and a drag that starts on an organization does not open it; double-click and Fit to window fit it again; the percentage sets 100%; a plain click opens the organization; from a single organization it opens at 100%, centered; a narrow window lists them; no console errors. / 右键菜单能打开关系图；适应窗口后所有组织都在窗口里（1400 宽时 63%，2400 宽时 100%）；滚轮能缩放；拖动能移动，从组织上开始拖不会打开它；双击和「适应窗口」能重新适应；点百分比回到 100%；直接点组织能打开它；从单个组织打开时按 100% 居中；窄窗口按列表显示；控制台无报错。 |
| Windows CI, Python 3.11 | 268 passed: packaging 4 + relic 264 / 268 个通过：packaging 4 + relic 264 |
| macOS arm64 CI, Python 3.11 | 266 passed, 2 skipped: packaging 4 + relic 262; the two skipped fixtures are Windows-only / 266 个通过、2 个跳过：packaging 4 + relic 262；跳过的两个只在 Windows 上有意义 |

CI: both platform jobs passed in [run 40747446616](https://github.com/Hongyi-Du/Relic-Plugins/actions/runs/40747446616) on source commit `adadae3ee66784b137d6aaf4ec7a550ff63a748c`. The published package is built from the next commit, which only records this result. / 两个平台任务都在 [CI 40747446616](https://github.com/Hongyi-Du/Relic-Plugins/actions/runs/40747446616) 通过，受测源码提交为 `adadae3ee66784b137d6aaf4ec7a550ff63a748c`；发布的下载包由下一个提交构建，该提交只记录这次结果。

`check.py` makes no model calls. macOS results remain development evidence only; macOS is not released.

**v0.4.1-beta.1** 于 2026-10-28 准备发布。Relic 插件 0.15.1-beta.1，是 v0.4.0-beta.1 的前端更新：组织关系图可以拖动、缩放、默认适应窗口，并能从组织的右键菜单打开；英文界面里的组织详情按钮改为换行，不再把「概况」撑宽。服务端、hooks、工具和数据库的代码都没有改，所以 v0.4.0-beta.1 的实机运行仍然说明成员怎样运行。

`check.py` 不调用模型。macOS 结果仍只作开发验证，macOS 尚未发布。

## v0.4.0-beta.1

Release: **v0.4.0-beta.1**, prepared 2026-10-27. Relic plugin 0.15.0-beta.1: the Relic App in English as well as Chinese, organizations above and below, and the organization model (one session in several seats, protocols that bind in their own organization and can be inherited downward, subgroups, a secretariat whose secretary-general approves changes to formal organizations, ex officio seats, the organization chart). The plugin has 12 tools; `group` is new.

`scripts/check.py` runs the same two suites as in v0.3.0-beta.1, each in its own process with a temporary `RELIC_HOME`, `CODEX_HOME` and temp folder and without the invoking session's `RELIC_*` and `CODEX_*` variables. The relic suite now also covers the word lists and the language choice (`test_i18n.py`), organizations above and below (`test_hierarchy.py`) and the organization model (`test_org_model.py`).

| Check / 检查 | Result / 结果 |
| --- | --- |
| Relic fixtures (`--suite relic`) on Windows 11, Python 3.14.4 | 264 tests passed / 264 个通过 |
| Packaging (`--suite packaging`): installer and both archives | 4 tests passed / 4 个通过 |
| Real-machine App run: an App server on a temporary `RELIC_HOME` started one Claude Code and one Codex member through the installed ACP adapters (claude-agent-acp 0.97.0, codex-acp 2.3.0) | Both called the Relic status tool and were answered as their own seats. The Claude Code session had one set of Relic tools, 12 including `group`, from the App's plugin folder. The Codex session used Codex's own Relic plugin and the App added no server; on this machine that plugin is the maintainer's development install, so this shows the new tools reaching a Codex member, not the packaged Codex install. / 两个成员调用 Relic status 都以自己的席位作答。Claude Code 会话只有一套 Relic 工具，共 12 个（含 `group`），来自 App 的插件目录。Codex 会话用 Codex 自己的 Relic 插件，App 没有另加服务；这台机器上的那份插件是维护者的开发安装，所以这一项说明新工具能到达 Codex 成员，不代表打包后的 Codex 安装。 |
| App page in headless Edge, in English and in Chinese, on an example store with a secretariat, departments, subgroups and requests waiting for approval | The organization chart (wide and narrow windows), the approval cards, "Also in" on a name card, the Hierarchy block and inherited protocols show as designed; no console errors; no Chinese left on the English screen. At 480 px the chat header's buttons still run past the window edge, as in v0.3.0-beta.1. / 组织关系图（宽窗口和窄窗口）、审批卡片、名片上的「也在」、「上下级」一栏和继承来的协议都按设计显示；控制台无报错；英文界面没有残留中文。480 像素宽时聊天顶栏的按钮仍会超出窗口，v0.3.0-beta.1 也是这样。 |
| Windows CI, Python 3.11 | 268 passed: packaging 4 + relic 264 / 268 个通过：packaging 4 + relic 264 |
| macOS arm64 CI, Python 3.11 | 266 passed, 2 skipped: packaging 4 + relic 262; the two skipped fixtures are Windows-only (Codex's sandbox override, finding the installed Edge app) / 266 个通过、2 个跳过：packaging 4 + relic 262；跳过的两个只在 Windows 上有意义（Codex 的沙箱覆盖、查找已安装的 Edge 应用） |

CI: both platform jobs passed in [run 40630184056](https://github.com/Hongyi-Du/Relic-Plugins/actions/runs/40630184056) on source commit `81dd950e26bbb2bd40bbfcaf18fa553d86b10f31`. The published package is built from the next commit, which only records this result; the run's artifacts keep the per-suite logs. / 两个平台任务都在 [CI 40630184056](https://github.com/Hongyi-Du/Relic-Plugins/actions/runs/40630184056) 通过，受测源码提交为 `81dd950e26bbb2bd40bbfcaf18fa553d86b10f31`；发布的下载包由下一个提交构建，该提交只记录这次结果；CI 附件保存逐套日志。

`check.py` makes no model calls. The real-machine run used the maintainer's signed-in Claude Code and Codex (two short turns per member) on a temporary store; no real organization was involved. macOS results remain development evidence only; macOS is not released.

**v0.4.0-beta.1** 于 2026-10-27 准备发布。Relic 插件 0.15.0-beta.1：Relic App 除中文外有了英文界面；组织可以分上下级；组织模型改版（一个会话坐多个席位，协议在本组织生效并可向下继承，子组，秘书处的秘书长审批正式组织的调整，当然席位，组织关系图）。插件有 12 个工具，`group` 是新加的。

`scripts/check.py` 运行与 v0.3.0-beta.1 相同的两套测试，每套在独立进程中运行，使用临时的 `RELIC_HOME`、`CODEX_HOME` 和临时目录，并去掉调用会话的 `RELIC_*`、`CODEX_*` 变量。relic 这套测试新增了语言包和语言选择（`test_i18n.py`）、上下级组织（`test_hierarchy.py`）和组织模型（`test_org_model.py`）。

`check.py` 不调用模型。实机运行用了维护者已登录的 Claude Code 和 Codex（每个成员两轮简短对话），数据在临时目录里，没有涉及任何真实组织。macOS 结果仍只作开发验证，macOS 尚未发布。

## v0.3.0-beta.1

Release: **v0.3.0-beta.1**, prepared 2026-10-27. One product, Relic (plugin 0.14.0-beta.1): the three editions of v0.2.0-beta.1 are merged, so the checks cover one plugin and one archive per platform.

`scripts/check.py` runs two suites, each in its own process with a temporary `RELIC_HOME`, `CODEX_HOME` and temp folder and without the invoking session's `RELIC_*` and `CODEX_*` variables:

- **relic** (`plugins/relic/tests`): the plugin's tools, MCP server, hooks, store, wake-ups, runner, desktop transport, chat members, trajectories, task reports and threads, the Relic App and its panes, and how the App brings Relic into the sessions it runs.
- **packaging** (`tests`): the installer configures a folder whose path has spaces and Chinese characters, then starts the MCP server and a hook from it; it installs into the hosts it finds, disables the earlier Claude Code editions, stops when a named host is missing, and needs no host with `--host none`. The package test builds both archives, extracts each into a path with spaces and Chinese characters and runs `install.py --configure-only` there; the App and the marketplace must be present, `scripts/open_panel.py` absent, and `install.command` must keep LF line endings and mode 755.

`scripts/package.py` builds one archive per platform, `relic-windows-v0.3.0-beta.1.zip` and `relic-macos-v0.3.0-beta.1.tar.gz`, plus `SHA256SUMS.txt` and `release-manifest.json`; only the Windows archive is published. CI runs the same two commands as before on Windows and macOS with Python 3.11.

| Check / 检查 | Result / 结果 |
| --- | --- |
| Relic fixtures (`--suite relic`) on Windows 11, Python 3.14.4 | 216 tests passed / 216 个通过 |
| Packaging (`--suite packaging`): installer and both archives | 4 tests passed / 4 个通过 |
| Real-machine App run: an App server on a temporary `RELIC_HOME` started one Claude Code and one Codex member through the installed ACP adapters | Both called the Relic status tool and were answered as their own seats. The Claude Code session had one set of Relic tools (11, from the App's plugin folder; the installed copy was switched off). The Codex session used Codex's own Relic plugin; the App added no server. / 两个成员调用 Relic status 都以自己的席位作答；Claude Code 会话只有一套 Relic 工具（11 个，来自 App 的插件目录，已装的那份在会话里关掉）；Codex 会话用 Codex 自己的 Relic 插件，App 没有另加服务。 |
| App page in headless Edge | The add-member dialog switches between its three ways, a member card shows its seat buttons, the input box is empty after sending; no console errors. / 添加成员对话框三种方式能切换，名片显示席位按钮，发送后输入框为空；控制台无报错。 |
| Windows CI, Python 3.11 | 220 passed: packaging 4 + relic 216 / 220 个通过：packaging 4 + relic 216 |
| macOS arm64 CI, Python 3.11 | 218 passed, 2 skipped: packaging 4 + relic 214; the two skipped fixtures are Windows-only (Codex's sandbox override, finding the installed Edge app) / 218 个通过、2 个跳过：packaging 4 + relic 214；跳过的两个只在 Windows 上有意义（Codex 的沙箱覆盖、查找已安装的 Edge 应用） |

CI: both platform jobs passed in [run 40553955238](https://github.com/Hongyi-Du/Relic-Plugins/actions/runs/40553955238) on source commit `ddf07be188f6ec1e403a20f8e08cced01223e270`. The published package is built from the next commit, which only records this result; the run's artifacts keep the per-suite logs. / 两个平台任务都在 [CI 40553955238](https://github.com/Hongyi-Du/Relic-Plugins/actions/runs/40553955238) 通过，受测源码提交为 `ddf07be188f6ec1e403a20f8e08cced01223e270`；发布的下载包由下一个提交构建，该提交只记录这次结果；CI 附件保存逐套日志。

The release checks make no model calls. macOS results remain development evidence only; macOS is not released.

**v0.3.0-beta.1** 于 2026-10-27 准备发布。一个产品 Relic（插件 0.14.0-beta.1）：v0.2.0-beta.1 的三个版本已经合并，检查覆盖一个插件和每个系统一个下载包。

`scripts/check.py` 运行两套测试，每套在独立进程中运行，使用临时的 `RELIC_HOME`、`CODEX_HOME` 和临时目录，并去掉调用会话的 `RELIC_*`、`CODEX_*` 变量：

- **relic**（`plugins/relic/tests`）：插件的工具、MCP 服务、hooks、数据库、自动唤醒、runner、桌面通信、聊天成员、轨迹、任务报告和话题，Relic App 及其面板，以及 App 怎样把 Relic 带进它运行的会话。
- **packaging**（`tests`）：安装器配置一个路径含空格和中文的目录，再从中启动 MCP 服务和一个 hook；它安装到找得到的宿主，停用较早的 Claude Code 版本，指定的宿主不存在时报错停止，`--host none` 时不需要任何宿主。打包测试构建两个下载包，分别解压到含空格和中文的路径并在那里运行 `install.py --configure-only`；App 和 marketplace 必须存在，`scripts/open_panel.py` 必须不存在，`install.command` 必须保持 LF 换行和 755 权限。

`scripts/package.py` 为每个系统生成一个下载包：`relic-windows-v0.3.0-beta.1.zip` 和 `relic-macos-v0.3.0-beta.1.tar.gz`，外加 `SHA256SUMS.txt` 和 `release-manifest.json`；只发布 Windows 包。CI 仍在 Windows 和 macOS 上用 Python 3.11 运行同样的两条命令。

发布检查不调用模型。macOS 结果仍只作开发验证，macOS 尚未发布。

## v0.2.0-beta.1

Release: **v0.2.0-beta.1**, prepared 2026-10-27. Relic Bridge 0.13.0-beta.1 adds the Relic App; Claude and Codex are unchanged.

| Check / 检查 | Result / 结果 |
| --- | --- |
| Claude unit fixtures | 20 passed on Windows, Python 3.14 |
| Codex unit fixtures | 307 passed on Windows, Python 3.14 |
| Bridge isolated unit fixtures | 210 passed on Windows, Python 3.14 (156 in v0.1.0-beta.1; the new fixtures cover the Relic App, threads, task reports and concurrent MCP calls) |
| Installer, hook launch, MCP initialization and six extracted archives | 4 passed; Bridge archives contain `scripts/open_app.py` and the App, the others do not |
| Relic App end to end, headless Microsoft Edge | 47 checks passed, no page errors: sending, mentions, quotes, threads, private chats, renaming, workspace and file preview, task reports, menus, shortcuts, back/forward, settings, installed-app mode, 人话 and 解读 from kept results |
| Windows CI, Python 3.11 | 541 passed: packaging 4 + claude 20 + codex 307 + bridge 210 |
| macOS arm64 CI, Python 3.11 | 541 passed: packaging 4 + claude 20 + codex 307 + bridge 210 |

CI: [run 40458319380](https://github.com/Hongyi-Du/Relic-Plugins/actions/runs/40458319380) on source commit `7127e06477e5cef368d9bd08d0ad25fd7ac0b1c2`.

The end-to-end run used a copy of a real organization store with auto-wake off, plus an example organization whose members have no sessions; no live member was messaged and no session was renamed. Separately, 人话 and 解读 were tried once on a real organization's messages, which called the maintainer's Claude Code (`claude -p`, Sonnet). The release checks themselves make no model calls. macOS results remain development evidence only; macOS is not released.

端到端测试使用真实组织存储的一份副本（自动唤醒关闭），外加一个成员都没有会话的示例组织；没有给真实成员发消息，也没有改任何会话的名字。另外在一个真实组织的消息上试过一次「人话」和「解读」，调用了维护者的 Claude Code（`claude -p`，Sonnet）。发布检查本身不调用模型。macOS 结果仍只作开发验证，macOS 尚未发布。

## v0.1.0-beta.1

Release: **v0.1.0-beta.1**, prepared 2026-10-24.

**Publication scope: Windows only.** macOS CI evidence below is retained as development history; macOS is not released and requires real Mac testing before publication.

**发布范围：仅 Windows。**下方 macOS CI 结果保留为开发验证历史；macOS 尚未发布，需完成真实 Mac 测试后再发布。

| Check / 检查 | Result / 结果 |
| --- | --- |
| Claude unit fixtures | 20 passed on Windows, Python 3.14 |
| Codex unit fixtures | 307 passed on Windows, Python 3.14 |
| Bridge isolated unit fixtures | 156 passed on Windows, Python 3.14 |
| Installer, hook launch, MCP initialization and six extracted archives | 4 passed, including spaces and Chinese characters in extracted paths |
| Windows CI, Python 3.11 | 487 passed: installer/archives 4 + Claude 20 + Codex 307 + Bridge 156 |
| macOS arm64 CI, Python 3.11 | 487 passed, same suite counts; no skipped tests |

Both platform jobs passed in [CI run 40135273111](https://github.com/Hongyi-Du/Relic-Plugins/actions/runs/40135273111) on source commit `785d47c5b97715c0ee2962814a255f5dd4ceabef`. The release includes subsequent documentation-only updates. The run's artifacts retain per-suite logs and exit-code summaries. Earlier cancelled or failed diagnostic runs are not counted as passes.

两个平台任务均在 [CI 40135273111](https://github.com/Hongyi-Du/Relic-Plugins/actions/runs/40135273111) 通过，受测源码提交为 `785d47c5b97715c0ee2962814a255f5dd4ceabef`；发行版随后仅更新文档。CI 附件保存逐套日志及退出码汇总，之前取消或失败的排查运行不计作通过。

The first Bridge suite run inherited `CODEX_THREAD_ID` from the publishing session and failed one Claude-chat identity fixture. Re-running with `scripts/check.py` isolated host identity and data roots; all 156 passed without weakening runtime identity checks. Some existing mocked runner tests emit subprocess resource warnings during cleanup; their assertions pass. This is a known test-harness cleanup limitation.

首次 Bridge 测试继承了发布会话的 `CODEX_THREAD_ID`，导致一个 Claude-chat 身份测试失败。使用 `scripts/check.py` 隔离宿主身份与数据目录后，156 项全部通过，没有放宽运行时身份校验。部分已有 runner 替身测试在退出清理时产生 subprocess resource warning；断言通过，测试进程清理仍有改进空间。

Release preparation also fixed a non-Windows Bridge panel font initialization error. Installer checks compare resolved Python paths so macOS interpreter symlinks are accepted. On the macOS CI image, repeatedly creating hidden Tk interpreters stalled the GUI event loop. `scripts/run_fixture_suite.py` therefore invokes each macOS GUI fixture in a fresh process, retaining its assertions and reporting failures or skips explicitly. Windows runs these fixtures in-process. This follows the [Python Tkinter threading guidance](https://docs.python.org/3/library/tkinter.html#threading-model) and does not certify a signed-in host desktop session.

发布准备还修复了 Bridge 面板在非 Windows 平台的字体初始化错误；安装器测试按 Python 的实际路径比较，支持 macOS 的解释器符号链接。macOS CI 中反复创建隐藏 Tk 解释器会卡住事件循环，因此 `scripts/run_fixture_suite.py` 将每项 macOS GUI 测试放进独立进程，保留断言并明确报告失败或跳过；Windows 仍在同一测试进程中执行。这遵循 [Python Tkinter 的线程与事件循环说明](https://docs.python.org/3/library/tkinter.html#threading-model)，不等于已登录宿主桌面会话的验收。

Tests establish fixture behavior, launchable MCP endpoints, and package structure. They do **not** establish scientific superiority, guaranteed protocol coverage for every host tool, live desktop delivery in all host versions, or real macOS desktop acceptance. No real organization was enrolled, no live member was messaged, and no model call was made by release checks.

这些检查证明受控测试行为、MCP 可启动与包结构，不证明研究优势、所有宿主工具均受协议约束、所有版本的真实桌面投递，或 macOS 桌面验收。发布检查没有组建真实组织、没有向实际成员发消息，也没有调用模型。

## HaochenGu macOS port: historical validation before the v0.6.0 merge

The following evidence was recorded by HaochenGu for the v0.4.1-based port. It is retained as historical evidence, not a validation of the merged v0.7.0 candidate. The separate macOS release plan is superseded by the unified version.

以下为 HaochenGu 对 v0.4.1 基础移植记录的历史验证，不代表合并后 v0.7.0 的验证结果；独立 macOS 发布计划已由统一版本取代。

### v0.4.1-macos-beta.1 final CI — 2026-10-28

All four jobs passed in [CI run 40808895809](https://github.com/Hongyi-Du/Relic-Plugins/actions/runs/40808895809)
on runtime commit [`2d790de6777454fc04013ff1ba2830c567da7108`](https://github.com/Hongyi-Du/Relic-Plugins/commit/2d790de6777454fc04013ff1ba2830c567da7108).
The release uses a documentation-only descendant of that commit; this passing result belongs to the named runtime
commit, not a separate CI run on the documentation update. The final archive's `release-manifest.json` records its
source commit and hashes. Publication is approved from the pushed `release/macos-v0.4.1-beta.1` branch; `main` and
the newer Windows release remain unchanged.

| CI job | Packaging | Relic | Total |
| --- | --- | --- | --- |
| macOS 15 arm64, Python 3.11 | 15 passed | 402 passed, 2 skipped / 404 discovered | 417 passed, 2 skipped |
| macOS 26 arm64, Python 3.13 | 15 passed | 402 passed, 2 skipped / 404 discovered | 417 passed, 2 skipped |
| Windows 2025, Python 3.11 | 13 passed, 2 skipped / 15 discovered | 366 passed, 38 skipped / 404 discovered | 379 passed, 40 skipped |
| Windows 2025, Python 3.13 | 13 passed, 2 skipped / 15 discovered | 366 passed, 38 skipped / 404 discovered | 379 passed, 40 skipped |

The Mac jobs verified native arm64 Python and Node.js 22. Each job also passed the release-content packaging step.
The two Mac skips are Windows-only fixtures. Windows skips cover POSIX process groups and signals, Unix sockets,
Mac filesystem/launcher behavior and fixtures requiring POSIX filenames or symlink privileges. The run's artifacts
retain individual skip reasons, per-suite logs and exit-code summaries. Earlier failed diagnostic runs are not counted
as passes. CI preparation corrected portable fixtures and Chinese locale mapping, subprocess cleanup, and App startup
behavior; the final run covers those fixes.

CI uses temporary stores and fake hosts and makes no model calls. The separate signed-in Claude Code/Codex
organization smoke test and local archive installation checks are recorded in the preparation section below. Neither
the passing CI nor that smoke test establishes full browser interaction, native desktop delivery, all live governance
cases or host sleep/wake acceptance. The package and generated Finder launcher remain unsigned and not notarized.

[CI 40808895809](https://github.com/Hongyi-Du/Relic-Plugins/actions/runs/40808895809) 的四个任务全部通过，
受测运行时代码提交为 `2d790de6777454fc04013ff1ba2830c567da7108`。发行版在该提交之后仅更新文档；
这里记录的是该运行时代码提交的 CI，不代表文档更新后另跑了一次 CI。最终压缩包的 `release-manifest.json`
记录打包源码提交及校验值。用户已批准从已推送的 `release/macos-v0.4.1-beta.1` 分支发布；`main` 和较新的
Windows 发行版保持不变。

两个 Mac 任务各通过 417 项、跳过 2 项 Windows 专用测试；两个 Windows 任务各通过 379 项、跳过 40 项
POSIX/macOS 或依赖平台权限的测试。各套数量见上表，具体跳过原因、日志和退出码保存在该 CI 的附件中；
此前失败的排查运行不计作通过。两个 Mac 任务确认了原生 arm64 Python 与 Node.js 22，四个任务的发布包
内容检查也均通过。CI 使用临时数据和宿主替身，不调用模型。此前已登录组织实测及本地压缩包安装检查
继续单独记录，不将其扩大为完整浏览器、原生桌面投递、全部真实治理或休眠唤醒验收；安装包及生成的
Finder 启动器仍未经签名或公证。

The preparation and implementation sections below are unchanged historical records; their approval and CI status
describe those earlier stages. / 下方准备与实现各节原样保留；其中的批准和 CI 状态描述对应的历史阶段。

### v0.4.1-macos-beta.1 prerelease preparation — 2026-10-28

Unsigned Apple silicon candidate based on the tested v0.4.1-beta.1 migration, prepared locally and awaiting approval
to publish. The later upstream v0.6.0-beta.1 changes are not included. The observations below supplement the earlier
implementation records; they do not turn the older browser or native-desktop attempts into passing results.

| Check | Result |
| --- | --- |
| Full isolated Python 3.11 and 3.13 suites | Rerun in the isolated versioned release checkout on native arm64 macOS 26.5.1: each 406 passed, 2 Windows-only skips; packaging 15 + Relic 391 passed / 393 discovered |
| Packaging regression rerun | 15 passed, including ZIP/tar extraction, portable launch configurations, executable metadata, checksums and installation configuration; live launch files stayed unchanged |
| Final local ZIP | Native macOS `ditto` extraction; isolated installation, diagnostics, generated launcher execution, server status, authenticated restart and stop passed |
| Signed-in runtime detection | Native Node.js 22.17.1, Claude Code 2.1.286 and Codex 0.163.0-alpha.11.2 were detected; Codex used the explicitly selected working executable |
| Signed-in organization workflow | A coordinator created a test organization with a Claude Code writer and Codex reviewer running through the App's ACP adapters; both assigned tasks reached done with reports |
| Messages and shared document | Writer sent a draft for review, reviewer returned a correction, writer saved revision 2, and reviewer accepted it; both directions of member messaging were observed |
| Revision guard | A separate write with a stale expected revision was rejected and the existing document remained unchanged |
| Startup behavior | The initial wait instruction needed explicit human task prompts before collaboration continued; the episode recorded that intervention, so autonomous startup is not claimed |
| Native desktop routes | Not accepted: the Codex host closed the earlier handshake; the newer Claude CLI meets the numeric minimum, but Desktop enablement, public Stop observations and exact completion receipts were not validated |
| Browser and broader host acceptance | Incomplete: earlier browser attempts did not pass; live hierarchy/governance, all hook-enforcement cases and host cancellation/resume/sleep were outside this smoke test |
| Publication | No push or GitHub release yet; package is unsigned and not notarized; updated Windows CI has not run |

The organization run used the user's existing signed-in hosts and a dedicated test organization. It was separate
from the archive installation/lifecycle checks, which used an isolated home and data directory. No private
conversation contents, session identifiers, account credentials or local installation paths are included as release
evidence. Final assets are built from the local release commit; the manifest records that commit and archive checksums.
The release rerun logs are in local `test-results/release-py311` and `test-results/release-py313`.

本候选版基于已测试的 v0.4.1-beta.1 macOS 迁移，不包含上游 v0.6.0-beta.1，等待批准后再推送和发布。
在独立的版本化发布目录中重跑 Python 3.11/3.13，各通过 406 项、跳过 2 项 Windows 专用测试；安装打包测试 15 项
通过，最终本地 ZIP 经 macOS 原生解压后完成隔离安装、诊断、启动、状态、重启和停止。
真实已登录 Claude Code 写作者与 Codex 审阅者完成了任务、双向消息和共享文档第 2 次修订，过期修订号
写入也被正确拒绝。启动等待指令之后需要明确的人类任务提示，因此不宣称完全自主启动，也不将该测试
扩大为全部治理、上下级、浏览器或原生桌面验收。Claude Code 后来使用 2.1.286，较早 2.1.92 的版本限制
仅属于历史检查；Desktop 条件和回执仍未验证。此包未经签名或公证，更新后的 Windows CI 尚未运行。

The following sections are historical records of their respective runs. / 以下各节保留为对应阶段的历史记录。

### Full macOS implementation pass — 2026-10-28

Development implementation on native arm64 macOS 26.5.1, based on v0.4.1-beta.1. This evidence supersedes the
foundation counts below. The working tree is not a published or release-certified macOS build.

| Check | Result |
| --- | --- |
| Python 3.11 full isolated matrix | 406 passed, 2 Windows-only skips: packaging 15 + Relic 391 passed / 393 discovered |
| Python 3.13 full isolated matrix | 406 passed, 2 Windows-only skips: packaging 15 + Relic 391 passed / 393 discovered |
| Final archive installation | Extracted into a space/Chinese/apostrophe path; installed into a temporary home; configured MCP paths and arm64 runtime diagnostics passed |
| Generated Finder launcher executable | Started the isolated server without a window; status, authenticated restart, port reuse and stop passed; launcher removal preserved the data sentinel |
| Filesystem/governance | Structured activity-path upgrade, case/Unicode/symlink matching, cwd-bound review approvals, APFS case-alias preview authorization, failed-edit denial and NUL Git paths covered |
| Process/lifecycle | Concurrent start/stop/restart, owned descendants, stalled ACP input, dead-adapter replacement, permission waits, auxiliary model/npm processes and server signals covered |
| Locked ACP installation | Real npm ci completed for the committed dependency graph in a temporary directory; both pinned adapter entrypoints/versions validated |
| Real Claude ACP 0.97.0 | initialize and session/new passed using an empty temporary home and selected Claude Code 2.1.92; no model prompt sent |
| Real Codex ACP 2.3.0 | initialize passed with Codex 0.159.0-alpha.12.1; session/new returned Authentication required in the empty temporary home; no model prompt sent |
| macOS desktop transport | Unix framing confirmed from installed host code and exercised against private local fixture sockets; the real supplied endpoint closed the read-only handshake, so its capability stayed disabled |
| Claude Desktop capability | Synthetic activation/version/public Stop/receipt contract fixtures passed; selected real CLI 2.1.92 is below the 2.1.224 native-messaging minimum |
| Browser interaction | Incomplete: Chrome automation unavailable, in-app webview attach timed out, Safari automation stalled and was interrupted |
| Windows CI / signed-in model turns / release signing | Not executed; remain acceptance/release gates |

The full suite used fake hosts and temporary stores. The separate real-adapter checks performed initialization and
session creation only, with no model prompts. No existing conversations were read or messaged, no global host
installation was upgraded, and no user plugin configuration was installed. The isolated browser-test server was
stopped through its authenticated endpoint. Final local logs are under test-results/full-py311, full-py313 and
archive-smoke.json; they are development artifacts, not published evidence.

完整实现验证：原生 arm64 macOS 26.5.1。Python 3.11 与 3.13 各通过 406 项、跳过 2 项 Windows 专用测试。
最终下载包在临时 home 中完成安装、诊断、启动、状态、重启、端口复用、停止和移除启动器，组织数据保留。
真实 ACP 适配器只进行初始化/创建会话，没有发送模型提示；Codex 在空白 home 中要求登录。
真实桌面通信握手被宿主关闭，所选 Claude CLI 2.1.92 低于 2.1.224；浏览器交互验证未完成。
Windows CI、已登录模型回合和正式发布签名仍待完成。未读取或发送已有聊天，未升级全局宿主，也未安装用户插件配置。

### macOS arm64 development branch — 2026-10-28

Local development evidence on macOS 26.5.1, native arm64. This is an uncommitted development build based on
v0.4.1-beta.1; it is not a published macOS release or signed-in desktop acceptance.

| Check | Result |
| --- | --- |
| Python 3.11 isolated suites | 319 passed, 2 Windows-only skips: packaging 5 + Relic 314 passed / 316 discovered |
| Python 3.13 isolated suites | 319 passed, 2 Windows-only skips: packaging 5 + Relic 314 passed / 316 discovered |
| macOS archive | Built, extracted into a path containing spaces and Chinese characters, configured through install.command with an isolated home/minimal PATH, doctor verified arm64 Python and configured MCP paths |
| Native integration fixtures | Fake native launch effects, Terminal quoting/environment/private-file cleanup, sparse PATH and Node preflight, real local ACP child/grandchild cleanup, desktop refusal without focus mutation/retry, browser helper behavior |
| Static checks | Python/JavaScript/shell syntax, JSON parsing and git diff whitespace passed |
| Windows CI | Matrix updated; not executed in this local run |
| Signed-in hosts and browser/Terminal interaction | Not executed; required before publication |

All suites used temporary stores and fake hosts. No model turns, live organization changes or user host
configuration writes were performed. The tests cover process groups belonging to the spawned adapter; descendants
that deliberately detach into another session are outside that ownership boundary.

本地开发验证：macOS 26.5.1，原生 arm64；基于 v0.4.1-beta.1 的未提交开发版本。Python 3.11 与 3.13
各通过 319 项、跳过 2 项 Windows 专用测试。macOS 包已构建，在包含空格和中文的目录解压，通过隔离
home 与最小 PATH 执行配置及诊断。测试使用临时数据和宿主替身，没有模型调用、真实组织变更或用户宿主
配置写入。Windows CI、已登录宿主及浏览器/Terminal 交互验收尚未执行，macOS 仍未发布。

### v0.4.1-beta.1

Release: **v0.4.1-beta.1**, prepared 2026-10-28. Relic plugin 0.15.1-beta.1, a front-end update to v0.4.0-beta.1: the organization chart is moved, zoomed and fitted to the window and opens from an organization's right-click menu, and the English Organization details button wraps instead of widening the Overview. No server, hook, tool or store code changed, so the real-machine run of v0.4.0-beta.1 still describes how members run.

| Check / 检查 | Result / 结果 |
| --- | --- |
| Relic fixtures (`--suite relic`) on Windows 11, Python 3.14.4 | 264 tests passed / 264 个通过 |
| Packaging (`--suite packaging`): installer and both archives | 4 tests passed / 4 个通过 |
| Organization chart in headless Edge with real mouse input, in English and in Chinese, on a store shaped like a secretariat with eight organizations under it, subgroups and shared seats, at 1400×900 and 2400×1300 | The right-click menu opens the chart; fitted, every organization is inside the window (63% at 1400 wide, 100% at 2400); the wheel zooms; dragging moves the view and a drag that starts on an organization does not open it; double-click and Fit to window fit it again; the percentage sets 100%; a plain click opens the organization; from a single organization it opens at 100%, centered; a narrow window lists them; no console errors. / 右键菜单能打开关系图；适应窗口后所有组织都在窗口里（1400 宽时 63%，2400 宽时 100%）；滚轮能缩放；拖动能移动，从组织上开始拖不会打开它；双击和「适应窗口」能重新适应；点百分比回到 100%；直接点组织能打开它；从单个组织打开时按 100% 居中；窄窗口按列表显示；控制台无报错。 |
| Windows CI, Python 3.11 | 268 passed: packaging 4 + relic 264 / 268 个通过：packaging 4 + relic 264 |
| macOS arm64 CI, Python 3.11 | 266 passed, 2 skipped: packaging 4 + relic 262; the two skipped fixtures are Windows-only / 266 个通过、2 个跳过：packaging 4 + relic 262；跳过的两个只在 Windows 上有意义 |

CI: both platform jobs passed in [run 40747446616](https://github.com/Hongyi-Du/Relic-Plugins/actions/runs/40747446616) on source commit `adadae3ee66784b137d6aaf4ec7a550ff63a748c`. The published package is built from the next commit, which only records this result. / 两个平台任务都在 [CI 40747446616](https://github.com/Hongyi-Du/Relic-Plugins/actions/runs/40747446616) 通过，受测源码提交为 `adadae3ee66784b137d6aaf4ec7a550ff63a748c`；发布的下载包由下一个提交构建，该提交只记录这次结果。

`check.py` makes no model calls. macOS results remain development evidence only; macOS is not released.

**v0.4.1-beta.1** 于 2026-10-28 准备发布。Relic 插件 0.15.1-beta.1，是 v0.4.0-beta.1 的前端更新：组织关系图可以拖动、缩放、默认适应窗口，并能从组织的右键菜单打开；英文界面里的组织详情按钮改为换行，不再把「概况」撑宽。服务端、hooks、工具和数据库的代码都没有改，所以 v0.4.0-beta.1 的实机运行仍然说明成员怎样运行。

`check.py` 不调用模型。macOS 结果仍只作开发验证，macOS 尚未发布。

### v0.4.0-beta.1

Release: **v0.4.0-beta.1**, prepared 2026-10-27. Relic plugin 0.15.0-beta.1: the Relic App in English as well as Chinese, organizations above and below, and the organization model (one session in several seats, protocols that bind in their own organization and can be inherited downward, subgroups, a secretariat whose secretary-general approves changes to formal organizations, ex officio seats, the organization chart). The plugin has 12 tools; `group` is new.

`scripts/check.py` runs the same two suites as in v0.3.0-beta.1, each in its own process with a temporary `RELIC_HOME`, `CODEX_HOME` and temp folder and without the invoking session's `RELIC_*` and `CODEX_*` variables. The relic suite now also covers the word lists and the language choice (`test_i18n.py`), organizations above and below (`test_hierarchy.py`) and the organization model (`test_org_model.py`).

| Check / 检查 | Result / 结果 |
| --- | --- |
| Relic fixtures (`--suite relic`) on Windows 11, Python 3.14.4 | 264 tests passed / 264 个通过 |
| Packaging (`--suite packaging`): installer and both archives | 4 tests passed / 4 个通过 |
| Real-machine App run: an App server on a temporary `RELIC_HOME` started one Claude Code and one Codex member through the installed ACP adapters (claude-agent-acp 0.97.0, codex-acp 2.3.0) | Both called the Relic status tool and were answered as their own seats. The Claude Code session had one set of Relic tools, 12 including `group`, from the App's plugin folder. The Codex session used Codex's own Relic plugin and the App added no server; on this machine that plugin is the maintainer's development install, so this shows the new tools reaching a Codex member, not the packaged Codex install. / 两个成员调用 Relic status 都以自己的席位作答。Claude Code 会话只有一套 Relic 工具，共 12 个（含 `group`），来自 App 的插件目录。Codex 会话用 Codex 自己的 Relic 插件，App 没有另加服务；这台机器上的那份插件是维护者的开发安装，所以这一项说明新工具能到达 Codex 成员，不代表打包后的 Codex 安装。 |
| App page in headless Edge, in English and in Chinese, on an example store with a secretariat, departments, subgroups and requests waiting for approval | The organization chart (wide and narrow windows), the approval cards, "Also in" on a name card, the Hierarchy block and inherited protocols show as designed; no console errors; no Chinese left on the English screen. At 480 px the chat header's buttons still run past the window edge, as in v0.3.0-beta.1. / 组织关系图（宽窗口和窄窗口）、审批卡片、名片上的「也在」、「上下级」一栏和继承来的协议都按设计显示；控制台无报错；英文界面没有残留中文。480 像素宽时聊天顶栏的按钮仍会超出窗口，v0.3.0-beta.1 也是这样。 |
| Windows CI, Python 3.11 | 268 passed: packaging 4 + relic 264 / 268 个通过：packaging 4 + relic 264 |
| macOS arm64 CI, Python 3.11 | 266 passed, 2 skipped: packaging 4 + relic 262; the two skipped fixtures are Windows-only (Codex's sandbox override, finding the installed Edge app) / 266 个通过、2 个跳过：packaging 4 + relic 262；跳过的两个只在 Windows 上有意义（Codex 的沙箱覆盖、查找已安装的 Edge 应用） |

CI: both platform jobs passed in [run 40630184056](https://github.com/Hongyi-Du/Relic-Plugins/actions/runs/40630184056) on source commit `81dd950e26bbb2bd40bbfcaf18fa553d86b10f31`. The published package is built from the next commit, which only records this result; the run's artifacts keep the per-suite logs. / 两个平台任务都在 [CI 40630184056](https://github.com/Hongyi-Du/Relic-Plugins/actions/runs/40630184056) 通过，受测源码提交为 `81dd950e26bbb2bd40bbfcaf18fa553d86b10f31`；发布的下载包由下一个提交构建，该提交只记录这次结果；CI 附件保存逐套日志。

`check.py` makes no model calls. The real-machine run used the maintainer's signed-in Claude Code and Codex (two short turns per member) on a temporary store; no real organization was involved. macOS results remain development evidence only; macOS is not released.

**v0.4.0-beta.1** 于 2026-10-27 准备发布。Relic 插件 0.15.0-beta.1：Relic App 除中文外有了英文界面；组织可以分上下级；组织模型改版（一个会话坐多个席位，协议在本组织生效并可向下继承，子组，秘书处的秘书长审批正式组织的调整，当然席位，组织关系图）。插件有 12 个工具，`group` 是新加的。

`scripts/check.py` 运行与 v0.3.0-beta.1 相同的两套测试，每套在独立进程中运行，使用临时的 `RELIC_HOME`、`CODEX_HOME` 和临时目录，并去掉调用会话的 `RELIC_*`、`CODEX_*` 变量。relic 这套测试新增了语言包和语言选择（`test_i18n.py`）、上下级组织（`test_hierarchy.py`）和组织模型（`test_org_model.py`）。

`check.py` 不调用模型。实机运行用了维护者已登录的 Claude Code 和 Codex（每个成员两轮简短对话），数据在临时目录里，没有涉及任何真实组织。macOS 结果仍只作开发验证，macOS 尚未发布。

### v0.3.0-beta.1

Release: **v0.3.0-beta.1**, prepared 2026-10-27. One product, Relic (plugin 0.14.0-beta.1): the three editions of v0.2.0-beta.1 are merged, so the checks cover one plugin and one archive per platform.

`scripts/check.py` runs two suites, each in its own process with a temporary `RELIC_HOME`, `CODEX_HOME` and temp folder and without the invoking session's `RELIC_*` and `CODEX_*` variables:

- **relic** (`plugins/relic/tests`): the plugin's tools, MCP server, hooks, store, wake-ups, runner, desktop transport, chat members, trajectories, task reports and threads, the Relic App and its panes, and how the App brings Relic into the sessions it runs.
- **packaging** (`tests`): the installer configures a folder whose path has spaces and Chinese characters, then starts the MCP server and a hook from it; it installs into the hosts it finds, disables the earlier Claude Code editions, stops when a named host is missing, and needs no host with `--host none`. The package test builds both archives, extracts each into a path with spaces and Chinese characters and runs `install.py --configure-only` there; the App and the marketplace must be present, `scripts/open_panel.py` absent, and `install.command` must keep LF line endings and mode 755.

`scripts/package.py` builds one archive per platform, `relic-windows-v0.3.0-beta.1.zip` and `relic-macos-v0.3.0-beta.1.tar.gz`, plus `SHA256SUMS.txt` and `release-manifest.json`; only the Windows archive is published. CI runs the same two commands as before on Windows and macOS with Python 3.11.

| Check / 检查 | Result / 结果 |
| --- | --- |
| Relic fixtures (`--suite relic`) on Windows 11, Python 3.14.4 | 216 tests passed / 216 个通过 |
| Packaging (`--suite packaging`): installer and both archives | 4 tests passed / 4 个通过 |
| Real-machine App run: an App server on a temporary `RELIC_HOME` started one Claude Code and one Codex member through the installed ACP adapters | Both called the Relic status tool and were answered as their own seats. The Claude Code session had one set of Relic tools (11, from the App's plugin folder; the installed copy was switched off). The Codex session used Codex's own Relic plugin; the App added no server. / 两个成员调用 Relic status 都以自己的席位作答；Claude Code 会话只有一套 Relic 工具（11 个，来自 App 的插件目录，已装的那份在会话里关掉）；Codex 会话用 Codex 自己的 Relic 插件，App 没有另加服务。 |
| App page in headless Edge | The add-member dialog switches between its three ways, a member card shows its seat buttons, the input box is empty after sending; no console errors. / 添加成员对话框三种方式能切换，名片显示席位按钮，发送后输入框为空；控制台无报错。 |
| Windows CI, Python 3.11 | 220 passed: packaging 4 + relic 216 / 220 个通过：packaging 4 + relic 216 |
| macOS arm64 CI, Python 3.11 | 218 passed, 2 skipped: packaging 4 + relic 214; the two skipped fixtures are Windows-only (Codex's sandbox override, finding the installed Edge app) / 218 个通过、2 个跳过：packaging 4 + relic 214；跳过的两个只在 Windows 上有意义（Codex 的沙箱覆盖、查找已安装的 Edge 应用） |

CI: both platform jobs passed in [run 40553955238](https://github.com/Hongyi-Du/Relic-Plugins/actions/runs/40553955238) on source commit `ddf07be188f6ec1e403a20f8e08cced01223e270`. The published package is built from the next commit, which only records this result; the run's artifacts keep the per-suite logs. / 两个平台任务都在 [CI 40553955238](https://github.com/Hongyi-Du/Relic-Plugins/actions/runs/40553955238) 通过，受测源码提交为 `ddf07be188f6ec1e403a20f8e08cced01223e270`；发布的下载包由下一个提交构建，该提交只记录这次结果；CI 附件保存逐套日志。

The release checks make no model calls. macOS results remain development evidence only; macOS is not released.

**v0.3.0-beta.1** 于 2026-10-27 准备发布。一个产品 Relic（插件 0.14.0-beta.1）：v0.2.0-beta.1 的三个版本已经合并，检查覆盖一个插件和每个系统一个下载包。

`scripts/check.py` 运行两套测试，每套在独立进程中运行，使用临时的 `RELIC_HOME`、`CODEX_HOME` 和临时目录，并去掉调用会话的 `RELIC_*`、`CODEX_*` 变量：

- **relic**（`plugins/relic/tests`）：插件的工具、MCP 服务、hooks、数据库、自动唤醒、runner、桌面通信、聊天成员、轨迹、任务报告和话题，Relic App 及其面板，以及 App 怎样把 Relic 带进它运行的会话。
- **packaging**（`tests`）：安装器配置一个路径含空格和中文的目录，再从中启动 MCP 服务和一个 hook；它安装到找得到的宿主，停用较早的 Claude Code 版本，指定的宿主不存在时报错停止，`--host none` 时不需要任何宿主。打包测试构建两个下载包，分别解压到含空格和中文的路径并在那里运行 `install.py --configure-only`；App 和 marketplace 必须存在，`scripts/open_panel.py` 必须不存在，`install.command` 必须保持 LF 换行和 755 权限。

`scripts/package.py` 为每个系统生成一个下载包：`relic-windows-v0.3.0-beta.1.zip` 和 `relic-macos-v0.3.0-beta.1.tar.gz`，外加 `SHA256SUMS.txt` 和 `release-manifest.json`；只发布 Windows 包。CI 仍在 Windows 和 macOS 上用 Python 3.11 运行同样的两条命令。

发布检查不调用模型。macOS 结果仍只作开发验证，macOS 尚未发布。

### v0.2.0-beta.1

Release: **v0.2.0-beta.1**, prepared 2026-10-27. Relic Bridge 0.13.0-beta.1 adds the Relic App; Claude and Codex are unchanged.

| Check / 检查 | Result / 结果 |
| --- | --- |
| Claude unit fixtures | 20 passed on Windows, Python 3.14 |
| Codex unit fixtures | 307 passed on Windows, Python 3.14 |
| Bridge isolated unit fixtures | 210 passed on Windows, Python 3.14 (156 in v0.1.0-beta.1; the new fixtures cover the Relic App, threads, task reports and concurrent MCP calls) |
| Installer, hook launch, MCP initialization and six extracted archives | 4 passed; Bridge archives contain `scripts/open_app.py` and the App, the others do not |
| Relic App end to end, headless Microsoft Edge | 47 checks passed, no page errors: sending, mentions, quotes, threads, private chats, renaming, workspace and file preview, task reports, menus, shortcuts, back/forward, settings, installed-app mode, 人话 and 解读 from kept results |
| Windows CI, Python 3.11 | 541 passed: packaging 4 + claude 20 + codex 307 + bridge 210 |
| macOS arm64 CI, Python 3.11 | 541 passed: packaging 4 + claude 20 + codex 307 + bridge 210 |

CI: [run 40458319380](https://github.com/Hongyi-Du/Relic-Plugins/actions/runs/40458319380) on source commit `7127e06477e5cef368d9bd08d0ad25fd7ac0b1c2`.

The end-to-end run used a copy of a real organization store with auto-wake off, plus an example organization whose members have no sessions; no live member was messaged and no session was renamed. Separately, 人话 and 解读 were tried once on a real organization's messages, which called the maintainer's Claude Code (`claude -p`, Sonnet). The release checks themselves make no model calls. macOS results remain development evidence only; macOS is not released.

端到端测试使用真实组织存储的一份副本（自动唤醒关闭），外加一个成员都没有会话的示例组织；没有给真实成员发消息，也没有改任何会话的名字。另外在一个真实组织的消息上试过一次「人话」和「解读」，调用了维护者的 Claude Code（`claude -p`，Sonnet）。发布检查本身不调用模型。macOS 结果仍只作开发验证，macOS 尚未发布。

### v0.1.0-beta.1

Release: **v0.1.0-beta.1**, prepared 2026-10-24.

**Publication scope: Windows only.** macOS CI evidence below is retained as development history; macOS is not released and requires real Mac testing before publication.

**发布范围：仅 Windows。**下方 macOS CI 结果保留为开发验证历史；macOS 尚未发布，需完成真实 Mac 测试后再发布。

| Check / 检查 | Result / 结果 |
| --- | --- |
| Claude unit fixtures | 20 passed on Windows, Python 3.14 |
| Codex unit fixtures | 307 passed on Windows, Python 3.14 |
| Bridge isolated unit fixtures | 156 passed on Windows, Python 3.14 |
| Installer, hook launch, MCP initialization and six extracted archives | 4 passed, including spaces and Chinese characters in extracted paths |
| Windows CI, Python 3.11 | 487 passed: installer/archives 4 + Claude 20 + Codex 307 + Bridge 156 |
| macOS arm64 CI, Python 3.11 | 487 passed, same suite counts; no skipped tests |

Both platform jobs passed in [CI run 40135273111](https://github.com/Hongyi-Du/Relic-Plugins/actions/runs/40135273111) on source commit `785d47c5b97715c0ee2962814a255f5dd4ceabef`. The release includes subsequent documentation-only updates. The run's artifacts retain per-suite logs and exit-code summaries. Earlier cancelled or failed diagnostic runs are not counted as passes.

两个平台任务均在 [CI 40135273111](https://github.com/Hongyi-Du/Relic-Plugins/actions/runs/40135273111) 通过，受测源码提交为 `785d47c5b97715c0ee2962814a255f5dd4ceabef`；发行版随后仅更新文档。CI 附件保存逐套日志及退出码汇总，之前取消或失败的排查运行不计作通过。

The first Bridge suite run inherited `CODEX_THREAD_ID` from the publishing session and failed one Claude-chat identity fixture. Re-running with `scripts/check.py` isolated host identity and data roots; all 156 passed without weakening runtime identity checks. Some existing mocked runner tests emit subprocess resource warnings during cleanup; their assertions pass. This is a known test-harness cleanup limitation.

首次 Bridge 测试继承了发布会话的 `CODEX_THREAD_ID`，导致一个 Claude-chat 身份测试失败。使用 `scripts/check.py` 隔离宿主身份与数据目录后，156 项全部通过，没有放宽运行时身份校验。部分已有 runner 替身测试在退出清理时产生 subprocess resource warning；断言通过，测试进程清理仍有改进空间。

Release preparation also fixed a non-Windows Bridge panel font initialization error. Installer checks compare resolved Python paths so macOS interpreter symlinks are accepted. On the macOS CI image, repeatedly creating hidden Tk interpreters stalled the GUI event loop. `scripts/run_fixture_suite.py` therefore invokes each macOS GUI fixture in a fresh process, retaining its assertions and reporting failures or skips explicitly. Windows runs these fixtures in-process. This follows the [Python Tkinter threading guidance](https://docs.python.org/3/library/tkinter.html#threading-model) and does not certify a signed-in host desktop session.

发布准备还修复了 Bridge 面板在非 Windows 平台的字体初始化错误；安装器测试按 Python 的实际路径比较，支持 macOS 的解释器符号链接。macOS CI 中反复创建隐藏 Tk 解释器会卡住事件循环，因此 `scripts/run_fixture_suite.py` 将每项 macOS GUI 测试放进独立进程，保留断言并明确报告失败或跳过；Windows 仍在同一测试进程中执行。这遵循 [Python Tkinter 的线程与事件循环说明](https://docs.python.org/3/library/tkinter.html#threading-model)，不等于已登录宿主桌面会话的验收。

Tests establish fixture behavior, launchable MCP endpoints, and package structure. They do **not** establish scientific superiority, guaranteed protocol coverage for every host tool, live desktop delivery in all host versions, or real macOS desktop acceptance. No real organization was enrolled, no live member was messaged, and no model call was made by release checks.

这些检查证明受控测试行为、MCP 可启动与包结构，不证明研究优势、所有宿主工具均受协议约束、所有版本的真实桌面投递，或 macOS 桌面验收。发布检查没有组建真实组织、没有向实际成员发消息，也没有调用模型。
