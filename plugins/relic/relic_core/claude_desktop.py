"""Native Claude Desktop delivery and opt-in public Stop receipts.

A wake-up goes into the seat's live session through that session's own inbox (inbox_route: no CLI login, no model
call). When no process carries the seat's session at all, or the app has not started the process it holds for it (a
spare), a live Desktop session of a member starts it first (relay_route). Only when neither can reach it does a fresh
message router use the CLI. It never resumes the member's carrier.
The router's local hooks gate the exact target/payload and reserve one send before
it can happen; stream-json tool records, never helper prose, establish delivery.
"""
import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
import time
import uuid
from pathlib import Path

from . import gui_receipt, runner
from .desktop import WAITS_AFTER, waits_note
from .gui_receipt import capture, marker, payload, receipt_matches, start_marker


class TransportError(RuntimeError):
    def __init__(self, outcome, message, possible=False):
        super().__init__("Claude Desktop %s: %s" % (outcome, message))
        self.outcome, self.possible = outcome, possible


MINIMUM_MAC_CLI = (2, 1, 224)


def capability_path():
    return runner.runs_dir() / "claude-desktop-capability.json"


def _capability_settings():
    value = _read(capability_path())
    return value if isinstance(value, dict) else {}


def set_enabled(enabled):
    """Explicit user activation only; it never starts a host or fabricates validation evidence."""
    if not isinstance(enabled, bool):
        raise ValueError("Desktop transport activation must be true or false")
    _write(capability_path(), dict(_capability_settings(), enabled=enabled))
    return transport_capability()


def reset_transport_verification():
    _write(capability_path(), dict(_capability_settings(), cli={}))


def _executable_identity(executable):
    try:
        path = Path(executable).resolve(strict=True)
        info = path.stat()
        if not path.is_file() or not os.access(path, os.X_OK):
            return None
        return {"path": str(path), "device": info.st_dev, "inode": info.st_ino,
                "size": info.st_size, "mtime_ns": info.st_mtime_ns}
    except (OSError, TypeError, ValueError):
        return None


def transport_capability(probe=False):
    """Eligibility for the native peer-message route; only explicit probes execute `claude --version`.

    macOS requires user activation, a supported CLI, and a recent public Desktop Stop from a configured existing
    GUI seat. Per-request peer discovery and nonce receipts remain mandatory even after these checks pass.
    """
    if sys.platform != "darwin":
        return {"available": True, "enabled": True, "transport": "claude-native-messaging",
                "reason": "Native peer messaging; exact Desktop target and Stop receipt required"}
    settings = _capability_settings()
    enabled = settings["enabled"] if isinstance(settings.get("enabled"), bool) else os.getenv("RELIC_CLAUDE_DESKTOP_ENABLED") == "1"
    executable = runner.find_claude()
    identity = _executable_identity(executable)
    proof = settings.get("cli") or {}
    if not isinstance(proof, dict):
        proof = {}
    if probe and identity:
        proof = {"identity": identity, "checked_at": time.time(), "supported": False}
        try:
            done = subprocess.run([executable, "--version"], capture_output=True, text=True, encoding="utf-8",
                                  errors="replace", timeout=5, creationflags=runner.NO_WINDOW,
                                  env=runner.session_env({}))
            found = re.search(r"\b(\d+)\.(\d+)\.(\d+)\b", done.stdout) if done.returncode == 0 else None
            if found:
                version = tuple(map(int, found.groups()))
                proof.update(version=".".join(found.groups()), supported=version >= MINIMUM_MAC_CLI)
        except (OSError, subprocess.TimeoutExpired):
            pass
        _write(capability_path(), dict(settings, cli=proof))
    valid_cli = bool(identity and proof.get("identity") == identity and proof.get("supported") is True)
    observed = gui_receipt.observed_count()
    missing = []
    if not enabled:
        missing.append("Enable Claude Desktop delivery explicitly in Relic settings")
    if not valid_cli:
        missing.append("Choose Claude Code 2.1.224+ and run the desktop capability probe" +
                       (" (observed %s)" % proof["version"] if proof.get("version") else ""))
    if not observed:
        missing.append("In an existing GUI-configured seat, complete a manual Desktop turn with the Relic hooks loaded")
    return {"available": not missing, "enabled": enabled, "transport": "claude-native-messaging",
            "reason": "; ".join(missing) if missing else "Native route prerequisites verified; delivery requires its exact peer and Stop receipt",
            "cli_path": executable, "cli_version": proof.get("version") if proof.get("identity") == identity else None,
            "cli_supported": valid_cli, "checked_at": proof.get("checked_at"), "validated_sessions": observed}


def _require_mac_transport(carrier):
    if sys.platform != "darwin":
        return
    capability = transport_capability()
    if not capability["available"]:
        raise TransportError("unavailable", capability["reason"])
    if not carrier or not gui_receipt.observed_carrier(carrier):
        raise TransportError("unavailable", "this GUI seat needs a recent manual Desktop turn with its Relic Stop hook loaded")


def request_path(org_id, member):
    return runner.run_path(org_id, member).with_suffix(".claude-gui.json")


def _read(path, strict=False):
    try:
        return json.loads(runner._retry_locked(lambda: path.read_text(encoding="utf-8")))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        if strict:
            raise TransportError("unknown", "pending request cannot be read; not sent again", True) from None
        return {}


def _write(path, value):
    tmp = path.with_suffix(".%s.tmp" % uuid.uuid4().hex)
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=1), encoding="utf-8")
    runner._retry_locked(lambda: tmp.replace(path))






def _text(value):
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return "\n".join(v.get("text", "") for v in value if isinstance(v, dict) and v.get("type") == "text")
    if isinstance(value, dict):
        return _text(value.get("listing", value.get("content", "")))
    return ""


def match_peer(result, expected):
    """Fail closed on unrecognised listings. A UUID or a fuzzy title is never an address."""
    if not isinstance(result, dict) or "agents" not in result:
        try:
            structured = json.loads(_text(result))
            if isinstance(structured, dict) and "agents" in structured:
                result = structured
        except ValueError:
            pass
    if isinstance(result, dict) and isinstance(result.get("agents"), list):
        rows = []
        for peer in result["agents"]:
            if peer.get("name") == expected:
                ref = peer.get("ref", "")
                rows.append((peer.get("surface"), ref, peer.get("status")))
    else:
        rows = []
        # Native human-readable listings: the display name plus the returned short
        # ref, followed by explicit Desktop and live status in that same row.
        pattern = re.compile(r'^\s*(?:[-*]\s+)?"?' + re.escape(expected) +
                             r'"?\s+\[([0-9a-f]{6,12})\](?=\s|[|:,(·—-]|$)(.*)$')
        for line in _text(result).splitlines():
            found = pattern.match(line)
            if found:
                rest = found[2].lower()
                surface = "desktop" if re.search(r"\b(?:claude-desktop|desktop)\b", rest) else ""
                status = next((s for s in ("offline", "idle", "busy", "active")
                               if re.search(r"\b" + s + r"\b", rest)), "")
                rows.append((surface, found[1], status))
    if len(rows) != 1:
        raise TransportError("unavailable", "expected one exact live peer named %r; found %d" % (expected, len(rows)))
    surface, ref, status = rows[0]
    if surface not in ("desktop", "claude-desktop") or status not in ("idle", "busy", "active") or not re.fullmatch(r"[0-9a-f]{6,12}", ref):
        raise TransportError("unavailable", "target must have an explicit Desktop surface, live status and short ref")
    return "%s [%s]" % (expected, ref)


def exact_send_input(data, target, request):
    if not isinstance(data, dict) or data.get("to") != target or data.get("message") != payload(request):
        return False
    if set(data) - {"to", "message", "summary", "type", "recipient", "recipient_kind", "content"}:
        return False
    if data.get("type", "message") != "message" or data.get("recipient", target) != target or data.get("recipient_kind", "name") != "name":
        return False
    # Current native CLI adds a shortened display-only content alias to its
    # stream record; the complete message remains the checked message field.
    alias = data.get("content")
    return alias is None or alias == payload(request) or (isinstance(alias, str) and alias.endswith("…") and payload(request).startswith(alias[:-1]))


def router_hook(event, folder):
    """Command-local hooks, installed only in the fresh auxiliary router."""
    request = _read(folder / "request.json")
    name, tool = event.get("hook_event_name"), event.get("tool_name")
    if name == "PostToolUse" and tool == "ListAgents":
        _write(folder / "listing-hook.json", {"response": event.get("tool_response")})
        try:
            target = match_peer(event.get("tool_response"), request["expected"])
        except (TransportError, KeyError):
            target = None
        _write(folder / "target.json", {"target": target})
        return {}
    if name == "PreToolUse":
        data = event.get("tool_input") or {}
        target = _read(folder / "target.json").get("target")
        valid = (tool == "ListAgents" or
                 (tool == "SendMessage" and target and exact_send_input(data, target, request)))
        if valid and tool == "SendMessage":
            try:
                # Reserve before permission/execution: even a lost tool result cannot
                # lead this router or a later dispatcher to send a second time.
                with (folder / "attempted").open("x", encoding="utf-8") as handle:
                    handle.write(str(time.time()))
            except FileExistsError:
                valid = False
        if not valid:
            return {"hookSpecificOutput": {"hookEventName": name, "permissionDecision": "deny",
                    "permissionDecisionReason": "Relic router requires one exact Desktop peer and unchanged payload; no retry."}}
    return {}


def tool_records(stdout):
    """Keep actual matched tool-use/result blocks only; discard init/account, thinking and prose."""
    calls, records = {}, []
    sequence = 0
    for line in stdout.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if event.get("type") not in ("assistant", "user"):
            continue
        content = (event.get("message") or {}).get("content") or []
        if not isinstance(content, list):
            continue
        for block in content:
            sequence += 1
            if block.get("type") == "tool_use" and block.get("name") in ("ListAgents", "SendMessage"):
                record = {"call": {k: block[k] for k in ("type", "id", "name", "input") if k in block}, "call_at": sequence}
                records.append(record)
                calls[block.get("id")] = record
            elif block.get("type") == "tool_result" and block.get("tool_use_id") in calls:
                calls[block["tool_use_id"]]["result"] = {
                    k: block[k] for k in ("type", "tool_use_id", "content", "is_error") if k in block}
                calls[block["tool_use_id"]]["result_at"] = sequence
    return records


def delivery(records, request):
    target, listed_at, sends = None, 0, []
    for record in records:
        call, result = record["call"], record.get("result")
        if call["name"] == "ListAgents" and result and not result.get("is_error"):
            try:
                target = match_peer(result.get("content"), request["expected"])
                listed_at = record["result_at"]
            except TransportError:
                target = None
        if call["name"] == "SendMessage":
            sends.append((record, target if listed_at < record["call_at"] else None))
    if not sends:
        return "unavailable"
    if len(sends) != 1:
        return "unknown"
    record, target = sends[0]
    data, result = record["call"].get("input") or {}, record.get("result")
    if (not target or not exact_send_input(data, target, request) or not result):
        return "unknown"
    text = _text(result.get("content")).strip().lower()
    try:
        native = json.loads(_text(result.get("content")))
    except ValueError:
        native = None
    if isinstance(native, dict) and native.get("success") is True and isinstance(native.get("msg_id"), str):
        # Native acceptance is only queued, never proof of reading or GUI completion.
        if "in that session's inbox" in str(native.get("message", "")):
            return "queued"
    if re.search(r"\b(?:held|holding|awaiting approval)\b", text):
        return "held"
    if re.search(r"\b(?:not sent|refused|denied|rejected)\b", text):
        return "refused"
    if not result.get("is_error") and re.match(r"(?:message (?:sent|delivered)|(?:sent|delivered)(?: successfully)?\b)", text):
        return "sent"
    return "unknown"


def route(request, config, folder, execute=None):
    _require_mac_transport(request.get("carrier"))
    exe = runner.find_claude()
    if not exe:
        raise TransportError("unavailable", "Claude CLI with native ListAgents/SendMessage is required")
    model = runner.checked_model(config)
    _write(folder / "request.json", request)
    command = [Path(sys.executable).as_posix(), "-B", "-X", "utf8", "-m", "relic_core.claude_desktop", "--router-hook", folder.as_posix()]
    # Claude command hooks use Bash by default on Windows too. cmd.exe quoting
    # strips unquoted backslashes in Bash, silently disabling the local gate.
    hook_command = shlex.join(command)
    settings = {"hooks": {
        "PreToolUse": [{"matcher": "*", "hooks": [{"type": "command", "command": hook_command}]}],
        "PostToolUse": [{"matcher": "ListAgents", "hooks": [{"type": "command", "command": hook_command}]}]}}
    args = [exe, "-p", "--output-format", "stream-json", "--verbose", "--setting-sources", "project,local",
            "--permission-mode", "dontAsk", "--tools", "ListAgents,SendMessage", "--allowedTools", "ListAgents,SendMessage",
            "--disallowedTools", "mcp__*", "--strict-mcp-config", "--mcp-config", '{"mcpServers":{}}',
            "--settings", json.dumps(settings), "--no-session-persistence", "--name", "Relic message router"]
    if model:
        args += ["--model", model]
    if config.get("effort"):
        args += ["--effort", config["effort"]]
    env = runner.session_env(config)
    # Use the CLI's logged-in account, never injected API/gateway credentials.
    for key in list(env):
        if (key.startswith("ANTHROPIC_") or key.startswith("CLAUDE_CODE_USE_") or
                key in ("CLAUDE_CODE_OAUTH_TOKEN", "CLAUDE_CODE_API_KEY_HELPER_FD", "CLAUDECODE",
                        "CLAUDE_CODE_ENTRYPOINT", "RELIC_ORG", "RELIC_MEMBER", "RELIC_ROLE", "RELIC_HARNESS")):
            env.pop(key)
    env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1])
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    instruction = ("You are a message-only router. Do not review code or perform the member's work. "
                   "First call ListAgents. Require exactly one live Desktop peer with the EXACT name in expected. "
                   "Use its returned name plus [short ref] as SendMessage.to; never a session UUID. "
                   "If absent, ambiguous or not Desktop, stop without sending. Call SendMessage at most once, "
                   "with message EXACTLY equal to payload below. Do not paraphrase it, retry, resume, or use a fallback. "
                   "After the tool result stop.\n" + json.dumps({"expected": request["expected"], "payload": payload(request)}, ensure_ascii=False))
    execute = execute or subprocess.run
    # This is a read-only CLI status command, not a model turn; never retain its
    # account details. Refuse saved Console/API credentials before launching -p.
    try:
        auth = execute([exe, "--setting-sources", "project,local", "auth", "status"], cwd=str(folder), env=env,
                       capture_output=True, text=True, encoding="utf-8", errors="replace",
                       creationflags=runner.NO_WINDOW, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        raise TransportError("unavailable", "could not confirm official CLI account login; router was not started") from None
    try:
        logged_in = json.loads(auth.stdout).get("authMethod") == "claude.ai" and auth.returncode == 0
    except ValueError:
        logged_in = False
    if not logged_in:
        _write(folder / "delivery.json", {"outcome": "unavailable", "records": []})
        raise TransportError("unavailable", "an existing official claude.ai CLI login is required; API credentials are not used")
    clean_exit = False
    try:
        proc = execute(args, input=instruction, cwd=str(folder), env=env, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", creationflags=runner.NO_WINDOW, timeout=180)
        records = tool_records(proc.stdout)
        clean_exit = proc.returncode == 0
    except subprocess.TimeoutExpired as error:
        output = error.stdout or ""
        records = tool_records(output.decode("utf-8", errors="replace") if isinstance(output, bytes) else output)
    # stderr, system init and helper result text can contain account details; never persist them.
    outcome = delivery(records, request)
    if outcome == "unavailable":
        # A missing/lost stream is not proof that no send happened. Only a clean
        # list-and-refuse path can be retried automatically without a receipt.
        absent = False
        for record in records:
            if record["call"]["name"] == "ListAgents" and record.get("result") and not record["result"].get("is_error"):
                try:
                    match_peer(record["result"].get("content"), request["expected"])
                except TransportError:
                    absent = True
                else:
                    absent = False
        if not clean_exit or not absent or (folder / "attempted").exists():
            outcome = "unknown"
    # Only the SendMessage proof and exact selected address are needed in the permanent record.
    proof = records
    _write(folder / "delivery.json", {"outcome": outcome, "records": proof})
    return outcome


# ---------------- the session's own inbox: no CLI login, no model call ----------------
# Every Claude Code session (Desktop or CLI) listens on an inbox of its own, a named pipe on Windows or a Unix socket,
# and publishes it with a peer key in Claude Code's session registry (<config>/sessions/<pid>.json and
# <pid>.<sha256 of the socket path>.key, readable only by the same user). That is how Claude Code's own sessions
# message each other; Relic writes its wake-up there the same way: one auth line with the peer key, one user message.
# The person, 2026-11-14: a seat that cannot be woken means the design is wrong, not that the person must log in; the
# router route needed a separate CLI login.

PIPE = re.compile(r"^[\\/]{2}[.?][\\/]pipe[\\/](?:(LOCAL)[\\/])?([^\\/]+)$", re.I)


def sessions_dir():
    """Claude Code's session registry, or None in a test run that did not point CLAUDE_CONFIG_DIR at a folder of its
    own: a test never writes into the person's live sessions."""
    real = Path.home() / ".claude"
    configured = os.getenv("CLAUDE_CONFIG_DIR")
    root = Path(configured) if configured else real
    if (runner.test_run() or os.getenv("RELIC_TEST")) and (
            not configured or os.path.normcase(os.path.realpath(root)) == os.path.normcase(os.path.realpath(real))):
        return None
    return root / "sessions"


def key_name(pid, socket_path):
    """The peer key's file name for a session's inbox: <pid>.<sha256 of the canonical socket path>.key (a named pipe
    canonically \\\\.\\pipe\\<name> in lower case, with its LOCAL\\ segment; a Unix socket its real path)."""
    found = PIPE.match(socket_path)
    if found:
        name = ("LOCAL\\" + found.group(2)) if found.group(1) else found.group(2)
        canonical = "\\\\.\\pipe\\" + re.sub(r"[A-Z]", lambda m: m.group(0).lower(), name)
    else:
        canonical = os.path.realpath(socket_path)
    return "%d.%s.key" % (int(pid), hashlib.sha256(canonical.encode("utf-8")).hexdigest())


def live_records():
    """The registry records of the live Claude Code processes that listen on an inbox."""
    folder = sessions_dir()
    if folder is None:
        raise TransportError("unavailable", "a test run never reaches the person's live Claude sessions")
    records = []
    for path in folder.glob("*.json"):
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if (isinstance(record, dict) and isinstance(record.get("pid"), int) and record.get("messagingSocketPath")
                and runner.pid_alive(record["pid"])):
            records.append(record)
    return records


def live_session(carrier, expected, records=None):
    """The registry record of the live Claude Code process that carries a seat's session: by its session id (the
    seat's carrier), else the one live session titled with the seat's address. None when there is none."""
    records = live_records() if records is None else records
    for key, value in (("sessionId", carrier), ("name", expected)):
        found = [record for record in records if value and record.get(key) == value]
        if len(found) == 1:
            return found[0]
        if len(found) > 1:
            raise TransportError("unavailable", "%d live sessions answer to %s %s; nothing was sent" % (
                len(found), key, value))
    return None


def _host(record):
    """The Claude desktop app's own id of a live Desktop session's record ("local_..."), or None."""
    if not isinstance(record, dict) or record.get("entrypoint") != "claude-desktop":
        return None
    host = record.get("hostSessionId")
    return host if isinstance(host, str) and host.startswith("local_") else None


def remember_hosts(store, records):
    """Keep the app's own id of every live Desktop session in `records` that holds a Relic seat (Store.desktop_hosts),
    so that one which stops running can still be started by it (relay_text). 2026-12-20: research-dev's session was
    titled for the task it was started with, not '<organization> · <member>', and once it was not running no relay
    could find it."""
    pairs = [(record["sessionId"], _host(record)) for record in records
             if _host(record) and isinstance(record.get("sessionId"), str)]
    store.note_desktop_hosts([(sid, host) for sid, host in pairs if store.seats_of(sid, first=True)])


def note_own_host(store, session_id):
    """Keep the app's own id of the running Desktop session `session_id` from its registry record (the hook calls this
    as a member's session starts a turn). Returns the id, or None when it is not a Desktop session."""
    folder = sessions_dir()
    if folder is None or not session_id:
        return None
    for path in folder.glob("*.json"):
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(record, dict) and record.get("sessionId") == session_id:
            host = _host(record)
            if host:
                store.note_desktop_hosts([(session_id, host)])
            return host
    return None


# Claude Code's registry says "waiting" while a turn has stopped on something only the person can give in the app, with
# what in waitingFor and since when in statusUpdatedAt (milliseconds). Measured 2026-12-21 on the Claude Code the desktop
# app ships (2.1.353), run the way the app runs it: "permission prompt" for an approval, "input needed" for a question,
# the time unchanged while it waits, and "busy" again as soon as it is answered.
WAITS_FOR = {"permission prompt": "waitingOnApproval"}  # named like the Codex app's flags; anything else: an answer
WAITS_POLL = 10  # seconds between looks at the session while a turn Relic started runs


def in_turn(record):
    """A turn is running in the session, or has stopped to wait for the person: a wake-up waits for its end and never
    interjects."""
    return record.get("status") in ("busy", "waiting")


def busy_text(record, label, now=None):
    """Why the session takes no prompt now; once its turn has waited for the person for WAITS_AFTER, also what for,
    since when and in which session (desktop.WAITS), so that wake can tell them."""
    text = "%s %s (a turn is running)" % (label, gui_receipt.DESKTOP_BUSY)
    since = record.get("statusUpdatedAt")
    if record.get("status") == "waiting" and isinstance(since, (int, float)):
        if (time.time() if now is None else now) - since / 1000 >= WAITS_AFTER:
            flag = WAITS_FOR.get(record.get("waitingFor"), "waitingOnUserInput")
            text += waits_note([flag], since / 1000, record.get("name") or label)
    return text


def not_started(record):
    """A Desktop session's process that the app started as a spare and has not run a turn in yet (registry "spare",
    cleared at its first turn): it queues what reaches its inbox and starts no turn until the app drives one. Seen
    2026-12-14 on a session the app had just taken over from the CLI, and on one the person opened without writing."""
    return record.get("spare") is True and record.get("entrypoint") == "claude-desktop"


def peer_token(record):
    """The session's inbox key (32 hex characters), or None when it published none."""
    folder = sessions_dir()
    path = folder / key_name(record["pid"], record["messagingSocketPath"])
    if not path.exists():
        keys = list(folder.glob("%d.*.key" % record["pid"]))  # one inbox per process
        path = keys[0] if len(keys) == 1 else None
    if path is None:
        return None
    try:
        token = json.loads(path.read_text(encoding="utf-8")).get("peerToken")
    except (OSError, ValueError, AttributeError):
        return None
    return token if isinstance(token, str) and re.fullmatch(r"[0-9a-f]{32}", token) else None


def _open_inbox(socket_path):
    """An open stream to the session's inbox (a named pipe on Windows, a Unix socket elsewhere), or OSError."""
    if PIPE.match(socket_path):
        return open(socket_path, "wb", buffering=0)
    import socket
    if not hasattr(socket, "AF_UNIX"):
        raise OSError("no Unix sockets here for %s" % socket_path)
    stream = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        stream.settimeout(5)
        stream.connect(socket_path)
    except OSError:
        stream.close()
        raise
    return stream


def _busy(error):
    """Every instance of the pipe is taken this instant (Windows ERROR_PIPE_BUSY), or the socket asks to try again:
    worth another try. Anything else (the session is gone) is not."""
    return getattr(error, "winerror", None) == 231 or isinstance(error, BlockingIOError)


def write_inbox(socket_path, data, attempts=20, sleep=time.sleep):
    """Write the frames into the inbox, without reading anything back (the inbox answers nothing; a read would block).
    Nothing is written when it cannot be opened (TransportError unavailable); a failure while writing may have
    delivered part of it (unknown, possible)."""
    for attempt in range(attempts):
        try:
            stream = _open_inbox(socket_path)
            break
        except OSError as error:
            if not _busy(error) or attempt == attempts - 1:
                raise TransportError("unavailable", "the session's inbox could not be opened: %s" % error) from None
            sleep(0.1)
    try:
        if hasattr(stream, "sendall"):
            stream.sendall(data)
        else:
            stream.write(data)
    except OSError as error:
        raise TransportError("unknown", "writing to the session's inbox failed: %s" % error, True) from None
    finally:
        stream.close()


def inbox_route(request, config, folder, writer=None):
    """Deliver the request into the seat's live session through its own inbox. Returns "sent"; the session's Stop
    receipt (gui_receipt) still proves the turn happened."""
    record = live_session(request.get("carrier"), request.get("expected"))
    if record is None:
        absent = TransportError("unavailable", "no live Claude Code session carries %s" % request.get("expected"))
        absent.absent = True  # no process to write to: a live Desktop session can start one (relay_route)
        raise absent
    if not_started(record):
        idle = TransportError("unavailable", "the Claude desktop app has not started %s yet (its process waits as a "
                                             "spare); nothing was sent" % request.get("expected"))
        idle.absent = True  # its inbox would only queue the message: the app starts it first (relay_route)
        raise idle
    if in_turn(record):
        busy = TransportError("unavailable", busy_text(record, request.get("expected")) + "; nothing was sent")
        busy.busy = True  # wait for the session, never the CLI router
        raise busy
    send_user(record, payload(request), request.get("expected"), writer)
    _write(folder / "delivery.json", {"outcome": "sent", "via": "inbox", "pid": record["pid"],
                                      "session": record.get("sessionId")})
    return "sent"


def send_user(record, content, label, writer=None):
    """Write one user message into a live session's inbox: an auth line with its peer key, then the message."""
    token = peer_token(record)
    if token is None:
        raise TransportError("unavailable", "the live session of %s published no inbox key" % label)
    frames = (json.dumps({"type": "auth", "token": token}) + "\n" +
              json.dumps({"type": "user", "message": {"role": "user", "content": content}},
                         ensure_ascii=False) + "\n").encode("utf-8")
    (writer or write_inbox)(record["messagingSocketPath"], frames)


# ---------------- a seat whose session is not running: started through a live Desktop session ----------------
# The Claude desktop app runs a session's process only while the session is open or at work; after the app restarts,
# a seat's session has no process, so no inbox, until something starts it, and only a Desktop session can start
# another one (the app's own session tools). So when no process carries the seat, Relic asks a live, idle Desktop
# session of a member (the cabinet's, whenever one is live) to start it with a short message; once it is up and idle,
# the wake-up itself goes into its own inbox as above, word for word. 2026-11-24: after the app restarted on 11-23,
# OrgBench's benchlead could not be woken for a day, and the CLI route needs a login the person does not keep.
# The app starts the session's process first and gives it the short message later: on 2026-12-28 research-dev's
# process was up and idle at 04:59:00Z, the wake-up went in eight seconds later, and the short message came in the
# middle of that turn, which it ended. So the wake-up waits for the start turn itself (relay_route), and the short
# message never ends a turn that has other work in it (start_text).
RELAY_WAIT = 600     # seconds for the seat's session to come up and end the turn that starts it
RELAY_SETTLE = 8     # seconds it must stay idle after the start turn before the wake-up goes in
RELAY_QUIET = 60     # seconds it may stay idle with no start turn seen before the wake-up goes in all the same
RELAY_POLL = 2
RELAY_PATIENCE = 300  # seconds a wake-up waits for the preferred session to start it, before any idle one will do


def start_text(request):
    """The short message that has the seat's session started (relay_text). It carries the request's start marker, so
    the session's hooks see its turn begin and end (gui_receipt.capture), and it ends only a turn it started itself."""
    return ("[Relic auto-wake] %s Relic is starting this session to deliver a wake-up, which follows as soon as this turn "
            "ends. If this message alone started this turn, do nothing else: end the turn now with one word. If it reached "
            "you while you were already working, on a Relic wake-up or anything else, or together with the wake-up "
            "itself, ignore this message and carry on with that work." % start_marker(request))


def relay_text(request, desktop=None):
    """What the live Desktop session is asked to do: start the seat's session, found by the app's own id for it when
    Relic has seen it running (desktop: a session renamed after it took its seat keeps it), else by its exact title."""
    if desktop:
        return ("[Relic auto-wake] [Relic relay] Relic has a wake-up for the Claude Desktop session %s (its title in "
                "Relic: \"%s\"), but the app has not started that session, so Relic cannot reach it, and only a Desktop "
                "session can start it. Start it for Relic: send it the message between the lines below, word for word, "
                "with mcp__ccd_session_mgmt__send_message (session_id %s; or, without that tool, SendMessage with `to` set "
                "to that id). If no session has that id, find the one session titled exactly \"%s\" with "
                "mcp__ccd_session_mgmt__list_sessions (limit 200) and send it there instead.\n---\n%s\n---\nDo nothing "
                "else for this request: Relic delivers the wake-up itself once the session is up. If neither finds "
                "exactly one session, send nothing. End your turn with one short line saying what you did." % (
                    desktop, request.get("expected"), desktop, request.get("expected"), start_text(request)))
    return ("[Relic auto-wake] [Relic relay] Relic has a wake-up for the Claude Desktop session titled exactly \"%s\", "
            "but the app has not started that session, so Relic cannot reach it, and only a Desktop session can start it. "
            "Start it for Relic: find the one session with exactly that title with "
            "mcp__ccd_session_mgmt__list_sessions (limit 200), then send it the message between the lines below, word "
            "for word, with "
            "mcp__ccd_session_mgmt__send_message (its sessionId from that list; or, without that tool, SendMessage "
            "with `to` set to that id).\n---\n%s\n---\nDo nothing else for this request: Relic delivers the wake-up "
            "itself once the session is up. If no session or more than one has that title, send nothing. End your "
            "turn with one short line saying what you did." % (request.get("expected"), start_text(request)))


def waited(store, request, now=None):
    """Seconds since the first message this wake-up is for was written; 0 for a turn that no message started."""
    from .store import epoch
    ids = (runner.run_state(request["org_id"], request["member"]) or {}).get("wake_message_ids") or []
    with store.db() as db:
        first = epoch(db.execute("SELECT MIN(at) FROM messages WHERE org_id=? AND id IN (%s)" % ",".join("?" * len(ids)),
                                 [request["org_id"], *ids]).fetchone()[0])
    return max(0, (time.time() if now is None else now) - first) if first else 0


def relay_session(store, request, records):
    """The live Claude Desktop session that starts the seat's session for Relic: one holding a Relic seat (never one of
    the person's own chats) and not the seat's own. The secretary-general's session whenever one is live (it
    coordinates Relic, and the person reads it; a department's or a member's own work session stays its own), else
    another session of the cabinet, else any member's; of that tier, the most recently active that is idle and owes no
    Relic request its Stop. When each one of that tier is in a turn, the wake-up waits (a busy TransportError, as for a
    busy seat), for RELAY_PATIENCE at most: then an idle session of the next tier does it. The start is one short turn,
    and a long turn of the preferred session is no reason to leave a member asleep (2026-12-20: research-dev waited 40
    minutes for the secretary-general's session beside two idle ones). None when no such session is live."""
    cabinet = store.cabinet()
    tiers = ([], [], [])
    for record in records:
        sid = record.get("sessionId")
        if (record.get("entrypoint") != "claude-desktop" or not sid or sid == request.get("carrier") or
                record.get("name") == request.get("expected") or not_started(record)):
            continue
        seats = store.seats_of(sid)
        if not seats or peer_token(record) is None:  # without an inbox key it can never be asked
            continue
        in_cabinet = bool(cabinet) and any(org["id"] == cabinet["id"] for org, _, _ in seats)
        tiers[0 if in_cabinet and store.is_secretary_general(sid) else 1 if in_cabinet else 2].append(record)
    pools = [tier for tier in tiers if tier]
    if not pools:
        return None
    if waited(store, request) < RELAY_PATIENCE:
        pools = pools[:1]
    for pool in pools:
        free = [record for record in pool if not in_turn(record) and not hold(store, record["sessionId"])]
        if free:
            return max(free, key=lambda record: record.get("updatedAt") or 0)
    error = TransportError("unavailable", "the Desktop session that would start %s %s; nothing was sent" % (
        request.get("expected"), gui_receipt.DESKTOP_BUSY))
    error.busy = True
    raise error


def relay_route(store, request, config, folder, writer=None, sleep=time.sleep, clock=time.monotonic):
    """Have a live Desktop session start the seat's session (relay_session), then deliver the request into the seat's
    own inbox once that session has run its start turn and is idle: a turn seen running, or the start turn's Stop
    (start-ended.json, from the session's own hooks), then RELAY_SETTLE. A session that comes up and shows neither (the
    app has not given it the short message yet) gets the wake-up only after RELAY_QUIET. Returns "sent", like
    inbox_route."""
    records = live_records()
    try:
        remember_hosts(store, records)
    except Exception:  # keeping the ids is a courtesy for later relays; it never stops this one
        pass
    relay = relay_session(store, request, records)
    if relay is None:
        raise TransportError("unavailable", "no live Claude Desktop session of a member can start it")
    desktop = store.desktop_host(request.get("carrier"))
    send_user(relay, relay_text(request, desktop), relay.get("name") or relay.get("sessionId"), writer)
    _write(folder / "relay.json", {"via": relay.get("sessionId"), "pid": relay["pid"], "at": time.time(),
                                   "desktop_id": desktop})
    try:
        with store.db() as db:
            store._event(db, request["org_id"], request["member"], "member.desktop_relayed",
                         {"nonce": request["nonce"], "via": relay.get("sessionId")})
    except Exception:  # the record is a courtesy; relay.json is what matters
        pass
    deadline, idle_since, record, started = clock() + RELAY_WAIT, None, None, False
    while True:
        record = live_session(request.get("carrier"), request.get("expected"))
        if record is not None and in_turn(record):
            started = True  # the start turn, or one it reached while the session was at work anyway
        elif not started and (folder / "start-ended.json").exists():
            started, idle_since = True, None  # a start turn too short to be seen running: settle from its Stop
        if record is None or in_turn(record) or not_started(record):
            idle_since = None
        elif idle_since is None:
            idle_since = clock()
        elif clock() - idle_since >= (RELAY_SETTLE if started else RELAY_QUIET):
            return inbox_route(request, config, folder, writer=writer)
        if clock() >= deadline:
            break
        sleep(RELAY_POLL)
    if record is None:
        raise TransportError("unavailable", "asked %s to start it, and it did not come up within %d s" % (
            relay.get("name") or relay.get("sessionId"), RELAY_WAIT))
    busy = TransportError("unavailable", "%s %s (it is still in the turn that started it); nothing was sent" % (
        request.get("expected"), gui_receipt.DESKTOP_BUSY))
    busy.busy = True
    raise busy


def deliver(request, config, folder, store=None):
    """The session's own inbox first; when no process carries the seat's session, a live Desktop session of a member
    starts it (relay_route, given the store); the CLI router only when neither can reach it (the router needs a
    separate claude.ai CLI login)."""
    try:
        return inbox_route(request, config, folder)
    except TransportError as error:
        if error.outcome != "unavailable" or getattr(error, "busy", False):
            raise
        first, absent = str(error), getattr(error, "absent", False)
    if absent and store is not None:
        try:
            return relay_route(store, request, config, folder)
        except TransportError as error:
            if error.outcome != "unavailable" or getattr(error, "busy", False):
                raise
            first = "%s; starting it: %s" % (first, error)
    try:
        return route(request, config, folder)
    except TransportError as error:
        if error.outcome == "unavailable":
            raise TransportError("unavailable", "%s; the CLI route: %s" % (first, error)) from None
        raise


def _ended(folder):
    """gui_receipt.ended, read here: a long-running process that loaded an older gui_receipt before an upgrade can
    still load this module later."""
    return (folder / "ended.json").exists()


# A request that no GUI Stop answers stops holding its Desktop session after this long. Its delivery stays unknown
# (it may have been sent), so it is never sent again; a late Stop that quotes its nonce still answers it.
PENDING_EXPIRY = 6 * 3600


def address(store, org, member):
    """The Desktop session title a seat's turns go to: '<organization> · <member>' of the seat whose GUI config the
    seat uses (its own, else the one it inherits from another seat of the same session). Every seat of one session
    reaches it at this one address, so the person names the Desktop session once."""
    source = store.config_source(org["id"], member, org)
    owner, name = source if source else (org, member)
    return "%s · %s" % (owner["name"], name)


def blocking(store, carrier, now=None):
    """Unanswered requests that still hold this Desktop session: possibly delivered (the router neither refused
    nor found no target), not yet seen through a turn of the session (gui_receipt.ended), and younger than
    PENDING_EXPIRY. The session takes one Relic request at a time, whichever of its seats the request is for."""
    now = time.time() if now is None else now
    return [(request, folder) for request, folder in gui_receipt.unresolved(store, carrier, now)
            if now - request["created"] < PENDING_EXPIRY and not _ended(folder) and
            _read(folder / "delivery.json").get("outcome") not in ("refused", "unavailable")]


def hold(store, carrier, now=None):
    """Seconds until no unanswered request holds this Desktop session (0: it is free now)."""
    now = time.time() if now is None else now
    return max((PENDING_EXPIRY - (now - request["created"]) for request, _ in blocking(store, carrier, now)), default=0)


def _expire(store, carrier, now):
    """Mark the requests past PENDING_EXPIRY, without sending them again; record each once."""
    for request, folder in gui_receipt.unresolved(store, carrier, now):
        outcome = _read(folder / "delivery.json").get("outcome", "unknown")
        if (outcome in ("refused", "unavailable") or now - request["created"] < PENDING_EXPIRY or
                (folder / "expired.json").exists() or _ended(folder)):
            continue
        _write(folder / "expired.json", {"at": now, "outcome": outcome, "age": round(now - request["created"])})
        try:
            with store.db() as db:
                store._event(db, request["org_id"], request["member"], "member.desktop_request_expired",
                             {"nonce": request["nonce"], "outcome": outcome})
        except Exception:  # the record is a courtesy; the marker file above is what matters
            pass


def tell_waiting(store, request, told=None):
    """Tell the person when the turn that took this request has stopped to wait for them. Only the runner that follows
    the turn can: the seat's next wake-up waits for this one (hold) and never looks at the session. Returns what they
    were told, to pass in at the next look: the same wait is not told twice."""
    try:
        record = live_session(request["carrier"], request["expected"])
        text = busy_text(record, request["expected"]) if record is not None else ""
        if text != told and record is not None and record.get("status") == "waiting":
            from . import wake
            if wake.tell_waits(store, request["org_id"], request["member"], text):
                return text
    except Exception:  # as in wake.tell_waits: the wait for the turn goes on
        pass
    return told


def run_turn(store, org, member, config, prompt, new, cwd, route_message=None, timeout=3600, sleep=time.sleep, clock=time.monotonic):
    seat = org["members"][member]
    carrier = seat.get("carrier")
    if (config.get("harness") != "claude-code" or config.get("surface") != "gui" or new or
            seat.get("harness") != "claude-code" or not carrier or "/" in carrier):
        raise TransportError("unavailable", "an existing main Claude Desktop seat is required; GUI bootstrap is unsupported")
    _require_mac_transport(carrier)
    path = request_path(org["id"], member)
    _read(path, strict=True)  # an unreadable request file is never replaced by another send
    now = time.time()
    held = blocking(store, carrier, now)
    if held:
        old, old_folder = held[0]
        raise TransportError("blocked", "%s %s (nonce %s, %s); nothing was sent" % (
            carrier, gui_receipt.WAITING, old["nonce"], _read(old_folder / "delivery.json").get("outcome", "sending")))
    _expire(store, carrier, now)
    request = {"org_id": org["id"], "member": member, "carrier": carrier, "nonce": uuid.uuid4().hex,
               "expected": address(store, org, member), "prompt": prompt, "created": time.time()}
    folder = runner.runs_dir() / ("claude-gui-" + request["nonce"])
    folder.mkdir()
    _write(folder / "request.json", request)
    _write(path, request)
    try:
        outcome = route_message(request, config, folder) if route_message else deliver(request, config, folder, store)
    except TransportError as error:
        if not error.possible:
            _write(folder / "delivery.json", {"outcome": error.outcome, "records": []})
        raise
    except Exception:
        # The helper may have sent before failing. Leave the pending request locked.
        raise TransportError("unknown", "router failed; inspect local delivery proof before retrying", True) from None
    if outcome in ("refused", "unavailable"):
        raise TransportError(outcome, "native target/capability absent or send refused; no CLI reviewer fallback")
    deadline, looked, told = clock() + timeout, clock(), None
    while True:
        receipt = _read(folder / "receipt.json")
        if receipt_matches(receipt, request):
            return carrier, receipt["last_assistant_message"], False, None
        if _ended(folder):
            return carrier, "", False, None  # the session took the request and ended its turn; no reply to quote
        if clock() >= deadline:
            raise TransportError(outcome, "no matching GUI Stop receipt; not complete and not sent again (nonce %s)" % request["nonce"], True)
        if clock() - looked >= WAITS_POLL:
            looked, told = clock(), tell_waiting(store, request, told)
        sleep(1)


if __name__ == "__main__":
    # Used only as a command-local router hook, never as a model or peer client.
    if len(sys.argv) == 3 and sys.argv[1] == "--router-hook":
        try:
            print(json.dumps(router_hook(json.load(sys.stdin), Path(sys.argv[2]))))
        except Exception:
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                              "permissionDecisionReason": "Relic router validation failed"}}))
            sys.exit(2)
