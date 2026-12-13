"""Find the human-facing sessions of both harnesses on this machine, read-only.

Codex (desktop app and CLI) keeps its thread index in ~/.codex/state_*.sqlite; Claude Code (desktop Code tab and
CLI) keeps one transcript per session in ~/.claude/projects/<project>/<session-id>.jsonl. The ids found here are
the same ids the harnesses report to hooks, so binding a seat to one makes that chat a member on its next turn.
ChatGPT chats live in the cloud; while the ChatGPT desktop app runs, its tool pipe lists them (desktop.py), and a
seated one becomes a chat member (chat.py).
"""
import contextlib
import json
import os
import sqlite3
from pathlib import Path

CODEX_SOURCES = ("cli", "vscode", "appServer", "exec", "unknown")
# Where a session ran: Codex threads record a source, Claude Code transcripts an entrypoint.
CODEX_SURFACE = {"cli": "cli", "exec": "cli", "vscode": "gui", "appServer": "gui"}
CLAUDE_SURFACE = {"cli": "cli", "claude-desktop": "gui", "claude-vscode": "gui", "sdk-cli": "cli"}


def actor_for(session):
    prefix = {"codex": "codex:", "chatgpt": "chatgpt:"}.get(session["harness"], "")
    return prefix + session["id"]


def _clean_path(path):
    path = path or ""
    if path.startswith("\\\\?\\UNC\\"):
        return "\\\\" + path[8:]
    return path[4:] if path.startswith("\\\\?\\") else path


def _epoch(value):
    if isinstance(value, (int, float)):
        return value / 1000 if value > 1e12 else value
    try:
        from datetime import datetime
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0


def codex_sessions(home=None, include_archived=False):
    root = Path(home or os.getenv("CODEX_HOME") or Path.home() / ".codex")
    dbs = sorted(root.glob("state_*.sqlite"),
                 key=lambda p: int(p.stem.rsplit("_", 1)[-1]) if p.stem.rsplit("_", 1)[-1].isdigit() else -1,
                 reverse=True)
    if not dbs:
        return []
    with contextlib.closing(sqlite3.connect(dbs[0].resolve().as_uri() + "?mode=ro", uri=True, timeout=5)) as db:
        columns = {r[1] for r in db.execute("PRAGMA table_info(threads)")}
        if not {"id", "cwd", "updated_at"} <= columns:
            return []
        wanted = [c for c in ("id", "cwd", "updated_at", "archived", "source", "thread_source", "name", "title",
                              "preview", "first_user_message") if c in columns]
        rows = [dict(zip(wanted, r)) for r in db.execute("SELECT %s FROM threads" % ",".join(wanted))]
    out = []
    for row in rows:
        source = str(row.get("source") or "unknown").strip('"')
        if source not in CODEX_SOURCES or "subagent" in str(row.get("thread_source") or ""):
            continue  # spawned subagents and internal threads are not chats a human picks
        if row.get("archived") and not include_archived:
            continue
        title = next((str(row[k]) for k in ("name", "title", "preview", "first_user_message") if row.get(k)), row["id"])
        out.append({"harness": "codex", "id": row["id"], "title": " ".join(title.split())[:120],
                    "surface": CODEX_SURFACE.get(source, source),
                    "cwd": _clean_path(row.get("cwd")), "updated": _epoch(row.get("updated_at"))})
    return sorted(out, key=lambda s: s["updated"], reverse=True)


def _user_text(entry):
    message = entry.get("message") or {}
    content = message.get("content")
    if isinstance(content, list):
        content = " ".join(part.get("text", "") for part in content if isinstance(part, dict) and part.get("type") == "text")
    if not isinstance(content, str) or entry.get("isMeta"):
        return ""
    text = content.strip()
    # slash-command wrappers and harness notices are not what the person typed
    return "" if not text or text.startswith("<") or text.startswith("Caveat:") else text


def _latest_titles(path, tail=131072):
    """Claude Code appends custom-title (set by the person) and ai-title entries as a session goes; read the newest."""
    found = {}
    try:
        with path.open("rb") as handle:
            handle.seek(max(0, path.stat().st_size - tail))
            lines = handle.read().decode("utf-8", "replace").splitlines()
    except OSError:
        return found
    for line in lines:
        if '"custom-title"' in line or '"ai-title"' in line:
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            value = entry.get("customTitle") or entry.get("aiTitle")
            if value:
                found[entry.get("type")] = value
    return found


def claude_sessions(home=None, limit_lines=400):
    root = Path(home or os.getenv("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "projects"
    out = []
    for f in root.glob("*/*.jsonl"):
        cwd, title, custom, entry_point = "", "", "", ""
        try:
            with f.open(encoding="utf-8", errors="replace") as handle:
                for n, line in enumerate(handle):
                    if n >= limit_lines and cwd and title:
                        break
                    try:
                        entry = json.loads(line)
                    except ValueError:
                        continue
                    if entry.get("isSidechain"):
                        continue
                    cwd = cwd or entry.get("cwd", "")
                    entry_point = entry_point or entry.get("entrypoint", "")
                    if entry.get("type") == "custom-title" and entry.get("customTitle"):
                        custom = entry["customTitle"]
                    elif entry.get("type") == "summary" and entry.get("summary") and not title:
                        title = entry["summary"]
                    elif entry.get("type") == "user" and not title:
                        title = _user_text(entry)
        except OSError:
            continue
        named = _latest_titles(f)
        custom = named.get("custom-title") or custom
        title = named.get("ai-title") or title
        if not cwd and not title and not custom:
            continue
        out.append({"harness": "claude-code", "id": f.stem, "title": " ".join((custom or title or f.stem).split())[:120],
                    "surface": CLAUDE_SURFACE.get(entry_point, entry_point or "cli"),
                    "cwd": cwd, "updated": f.stat().st_mtime})
    return sorted(out, key=lambda s: s["updated"], reverse=True)


def chatgpt_sessions(connect=None, caller=None):
    """ChatGPT chats the running ChatGPT desktop app lists; none when the app is not running."""
    from . import desktop
    app = (connect or desktop.connect)()
    calling = (caller or (lambda found: found.find_caller()))(app) if app else None
    if not calling:
        return []
    out = []
    for t in app.threads(calling):
        if t.get("kind") != "chatgpt":
            continue
        title = " ".join(str(t.get("title") or t.get("summary") or t["id"]).split())[:120]
        out.append({"harness": "chatgpt", "id": t["id"], "title": title, "surface": "chat", "cwd": "",
                    "updated": _epoch(t.get("updatedAt") or 0)})
    return out


def all_sessions(codex_home=None, claude_home=None, include_archived=False):
    found, problems = [], []
    for name, read in (("Codex", lambda: codex_sessions(codex_home, include_archived)),
                       ("Claude Code", lambda: claude_sessions(claude_home)),
                       ("ChatGPT", chatgpt_sessions)):
        try:
            found += read()
        except (OSError, sqlite3.Error, RuntimeError) as error:  # desktop.DesktopError is a RuntimeError
            problems.append("%s: %s" % (name, error))
    return sorted(found, key=lambda s: s["updated"], reverse=True), problems


# ---------------- how a session that takes a seat by itself is woken ----------------

def _projects():
    """Claude Code's transcripts folder, in the form that reads paths past 260 characters on Windows."""
    root = Path(os.getenv("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "projects"
    return Path("\\\\?\\" + str(root.resolve())) if os.name == "nt" and root.is_dir() else root


def _claude_app(session, window=262144):
    """(entrypoint, folder) a Claude Code session's transcript names last (a session resumed in another app writes that
    one from then on); from its start when the end holds one long entry."""
    path = next(iter(_projects().glob("*/%s.jsonl" % session)), None)
    entry_point = folder = ""
    for at in (max(0, path.stat().st_size - window), 0) if path else ():
        with path.open("rb") as handle:
            handle.seek(at)
            lines = handle.read(window).decode("utf-8", "replace").splitlines()
        for line in lines:
            if '"entrypoint"' not in line:
                continue
            try:
                entry = json.loads(line)
            except ValueError:  # cut off at the edge of the window
                continue
            if isinstance(entry, dict) and entry.get("entrypoint") and not entry.get("isSidechain"):
                entry_point, folder = entry["entrypoint"], entry.get("cwd") or folder
        if entry_point:
            break
    return entry_point, folder


def _codex_app(actor):
    """(originator, folder) of a Codex thread, from the first line of its rollout file."""
    from . import trajectory
    _, _, path = trajectory.locate(actor)
    if path is None:
        return "", ""
    with open(path, encoding="utf-8", errors="replace") as handle:
        try:
            meta = json.loads(handle.readline())
        except ValueError:
            return "", ""
    payload = (meta.get("payload") if isinstance(meta, dict) else None) or {}
    return str(payload.get("originator") or ""), _clean_path(payload.get("cwd"))


def start_config(actor):
    """The start settings of a session that takes a seat by itself while it runs in a desktop app where Relic can
    give it a message: an Antigravity conversation, a chat of the Codex desktop app, a session of the Claude desktop
    app. None for a session in a terminal (a second process would write its transcript behind the open one), for a
    subagent (its session drives it), and when nothing on this computer says where it runs: such a seat reads its
    messages itself until the person sets on its card where it runs.

    Until 2026-12-12 only the Relic App set these: an Antigravity conversation that had joined with the join tool
    never woke, a message of the person's GPT chat waited three hours for it, and nobody was told."""
    from . import runner
    actor = str(actor or "")
    if actor.startswith("antigravity:"):
        return runner.default_config("antigravity")
    if not actor or "/" in actor:
        return None
    if actor.startswith("codex:"):
        app, folder = _codex_app(actor)
        harness, desktop = "codex", app.lower() == "codex desktop"
    elif ":" in actor:  # a chat member, or a harness the Relic App runs
        return None
    else:
        app, folder = _claude_app(actor)
        harness, desktop = "claude-code", app == "claude-desktop"
    if not desktop:
        return None
    config = dict(runner.default_config(harness), surface="gui")
    return dict(config, folder=folder) if folder else config
