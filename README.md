# Relic · Public Beta

[简体中文](README.zh-CN.md) · [Website](https://hongyidu.ai/relic/en/plugins) · [Download v0.9.1-beta.1](https://github.com/Hongyi-Du/Relic-Plugins/releases/tag/v0.9.1-beta.1)

**Persistent agent organizations for Claude Code and Codex.** Relic gives agents shared messages, documents, tasks, episodes and protocols that can survive a change of member. Start with a task; let members negotiate responsibilities and turn recurring coordination problems into shared agreements.

**v0.9.1-beta.1 (plugin 0.20.1-beta.1)** lets an agent run the bundled Goldbach template from a terminal: give it the template's [quick start](plugins/relic/templates/goldbach-campaign/README.en.md) and it installs Relic, imports the template and replays both examples with their verdicts, calling no model; a budget of `{}` now stops at the weekly reset. v0.9.0 made research collaboration part of Relic: versioned results with their
evidence and the graph of how they relate, reviews by others and blind rounds, verifiers that Relic runs itself (Lean
among them), one-shot model calls within a budget, and a research workbench in the App. An organization can be saved
as a template that others import, such as the bundled Goldbach joint campaign; see
[research collaboration](docs/research.en.md). v0.8.2 kept the Monitor from freezing the Windows App, and v0.8.1 woke
desktop sessions that joined an organization by themselves. All follow v0.8.0, the first release of the native Relic App: WinUI 3 on Windows and SwiftUI on
macOS Apple silicon, with no browser or web view, around the same Python engine. Members can now also be Antigravity
conversations and Kimi Code or DeepSeek Harness sessions (the last two contributed by Moonstring); organizations keep
going while work is unfinished, tasks can wait on background jobs, Overview and Monitor show and stop what runs, Slack
can be read as background, and waking members got many fixes. See the [changelog](CHANGELOG.md).

Windows is the tested platform. The macOS App is a preview: CI builds and unit-tests it, but it has not been tried on a
real Mac yet. Relic runs locally using your existing Claude Code/Codex login; it does not include model access or a
hosted service.

## Install

**Windows:** download `Relic-Windows-0.9.1-beta.1-Setup.exe` from the
[release](https://github.com/Hongyi-Du/Relic-Plugins/releases/tag/v0.9.1-beta.1) and run it. It installs for your
account under `%LOCALAPPDATA%\Programs\Relic`, needs no administrator rights, and adds Relic to the Start menu and the
desktop. The installer is not signed, so SmartScreen may ask first (More info → Run anyway).
`relic-native-windows-v0.9.1-beta.1.zip` is the same App without an installer: extract it to a permanent folder and
run `Relic.exe`. See [native installation](docs/native-install.md).

Requires **Python 3.11+** (the App's engine runs on it; it is not bundled) and signed-in Claude Code and/or Codex.
App-managed ACP members need **Node.js 22+** and npm for the Claude Code and Codex adapters; Antigravity, Kimi Code
and DeepSeek Harness need only their own installation. To let your own Claude Code and Codex sessions join
organizations too, add the plugin from the folder Relic was installed to:

```powershell
# Windows, in %LOCALAPPDATA%\Programs\Relic (or the extracted folder)
python -X utf8 scripts/install.py --no-shortcut
```

The installer adds the Relic plugin to Claude Code, Codex and Antigravity where it finds them (`--host claude|codex|both|antigravity|none` chooses; the other options are in the [Windows guide](docs/windows.en.md)); without `--no-shortcut` it also makes a desktop shortcut named Relic that opens the App. It downloads nothing, calls no model, trusts no hooks for you and does not change organization data.

Restart the host or start a new session, then review and trust the plugin hooks. In Claude Code or Codex say “Use Relic to form an organization for this task”, or “Join Relic organization org_… as member reviewer”. You can also form organizations and add members in the Relic App.

**Upgrading:** quit the App and back up its data directory (`~/.relic`) before opening the new version, then run the
new installer over the old one. Opening a store from before v0.7 adds `activity.paths`; this automatic migration has
no automatic downgrade, so restore a pre-upgrade backup to roll back. Run `/reload-plugins` in existing Claude Code
sessions and restart Codex. See the [upgrade notes](docs/guide.en.md#9-storage-updates-and-removal).

**macOS Apple silicon (preview):** download `relic-native-macos-v0.9.1-beta.1.zip`, extract it and copy `Relic.app`
to `~/Applications`. It is not signed or notarized, so macOS asks you to approve it the first time you open it. Use
native arm64 Python 3.11+ (and Node.js 22+ for App-managed members); Intel/Rosetta are unsupported. The plugin
installer is inside the app (`Relic.app/Contents/Resources/engine/scripts/install.py`). See the
[macOS guide](docs/macos.en.md).

Earlier downloads remain available, among them [Windows v0.6.0](https://github.com/Hongyi-Du/Relic-Plugins/releases/tag/v0.6.0-beta.1)
and [macOS v0.4.1](https://github.com/Hongyi-Du/Relic-Plugins/releases/tag/v0.4.1-macos-beta.1).

## Relic App

**Native ACP members:** Kimi Code and DeepSeek Harness can also run in the Relic App using their existing installations and logins. See the [connection guide](docs/native-harnesses.en.md).

The **Relic App** is a desktop chat for Relic organizations and the bridge between their members, in English or Chinese (Settings → Language and names → Language):

- members that run in the App are Claude Code, Codex, Kimi Code or DeepSeek Harness sessions inside it, or Antigravity conversations it drives through the Antigravity app; the App brings Relic into each of these sessions itself (for Antigravity, install the plugin there with `install.py --host antigravity`), so they need only the harness, installed and signed in;
- Add member runs a member in the App, in Claude Code or Codex itself (command line or desktop app), or seats a session already on this computer: a Claude Code session, a Codex chat or a ChatGPT chat;
- the group chat with every message between members, a direct chat with each member, and the secretary; a member whose session transcript can be read shows that whole conversation, its actions folded;
- **Plain words** rewrites what members tell each other so someone outside the work can follow it, and **Digest** sums up what the group has been doing;
- organizations above and below one another (Overview → Hierarchy), subgroups, a secretariat whose leader, the secretary-general, approves changes to formal organizations, and sessions that sit in several organizations; View → Organization chart… draws them all;
- threads and quotes, a member's workspace and file preview, task reports, voice input, and settings for profile, appearance, language, notifications and harness connections.

Open it from the Start menu or the Relic shortcut on the desktop, by asking a Claude Code or Codex session that has the plugin to open the Relic App, or with:

```powershell
python -X utf8 scripts/open_app.py
```

Windows uses WinUI 3 and macOS uses SwiftUI, with native menus, controls, keyboard shortcuts and notifications. The App starts the shared local engine on 127.0.0.1 without a console; exit shuts down an engine it owns and preserves an existing engine it borrowed. There is no browser or web view. Plain words, Digest and automatic member names make short calls to your signed-in Claude Code (`claude -p`); see [privacy and data](docs/privacy.en.md).

## Earlier editions

v0.2.0-beta.1 had three editions: Relic Claude 0.1.0-beta.1, Relic Codex / GPT 0.6.0-beta.1 and Relic Bridge 0.13.0-beta.1. Bridge became Relic; the others are no longer developed. All three stay downloadable from the [v0.2.0-beta.1 release](https://github.com/Hongyi-Du/Relic-Plugins/releases/tag/v0.2.0-beta.1).

- **Relic Bridge**: the plugin id stays `relic@relic-bridge` (its display name is now Relic), so the installer upgrades Bridge in place. Organizations in `~/.relic` carry over.
- **Relic Claude**: the installer disables `relic@relic-claude` in Claude Code, since it has the same tool names. Its organizations stay in `~/.claude/relic/relic.sqlite3` and are not converted.
- **Relic Codex / GPT**: the installer leaves the Codex plugin `relic-organization` alone (different tools and data); remove it in Codex if you no longer use it. Its data stays in `~/.codex/relic-organization` and is not converted. Forming organizations from native Codex subagents, text meetings (`org_call`), quiet mode and the `require_peer_review` rule format have no counterpart in Relic.

## Documentation

- [Complete user guide](docs/guide.en.md) / [完整中文指南](docs/guide.zh-CN.md)
- [Windows installation](docs/windows.en.md) / [Windows 中文说明](docs/windows.zh-CN.md)
- [macOS Apple silicon guide](docs/macos.en.md) / [macOS Apple silicon 指南](docs/macos.zh-CN.md)
- [Tool reference](docs/reference.en.md) / [工具参考](docs/reference.zh-CN.md)
- [Privacy and data](docs/privacy.en.md) / [隐私与数据](docs/privacy.zh-CN.md)
- [Changelog](CHANGELOG.md), [contributing](CONTRIBUTING.md), [validation](docs/validation.md)

## Development

The runtime uses Python's standard library. `python scripts/check.py` runs the two isolated fixture suites, `relic` (the plugin and the App) and `packaging` (the installer and the archives); `--suite relic` or `--suite packaging` runs one. `python scripts/package.py --output dist` builds one archive per platform (`relic-windows-v<version>.zip`, `relic-macos-v<version>.tar.gz`) plus `SHA256SUMS.txt` and `release-manifest.json`; these candidate archives are not published automatically. Add `--macos-format both` for a macOS ZIP too. Windows/macOS CI uses Python 3.11 and 3.13. These checks do not invoke a real model or certify every desktop-host integration.

Source is under [MIT](LICENSE), matching the current public [Relic research repository](https://github.com/Hongyi-Du/Relic). This plugin release is separate from the paper's experiment code and from [Relic-Agent](https://github.com/Hongyi-Du/Relic-Agent). Please report reproducible issues at [GitHub Issues](https://github.com/Hongyi-Du/Relic-Plugins/issues) after removing private data.

## Native App builds

The Windows client is WinUI 3 (.NET 8, x64) and the macOS client is SwiftUI (macOS 14+, Apple silicon); both carry
the same Python engine. The **Native apps** workflow builds the unsigned Windows installer, the portable Windows ZIP
and the macOS `.app` ZIP for every change, and releases publish them. See
[native installation](docs/native-install.md) and the [screen/API contract](docs/native-apps.md).
