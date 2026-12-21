"""Run one turn of a Relic seat in the background (started through runner.start_turn by the Relic App, or by an
automatic wake-up).

--new creates the seat's session: a fresh Claude Code session or Codex thread with the seat's model, effort,
folder and permission, seated in the organization before its first turn. A new session of a desktop seat (surface
gui, Windows) then goes to the Claude or Codex desktop app, where the person finds it (run_desktop_new for Claude).
Without --new the turn resumes the seat's current CLI session; an existing Claude GUI seat uses native peer messaging
and waits for a GUI Stop receipt.
The prompt is the introduction (on --new), text the person wrote in the window, or an auto-wake
prompt (--wake-from names the senders). Each waker gets a completion receipt quoting only replies in the triggering
message threads; when the turn ends, waiting wake-ups of the organization are dispatched.

A surface=gui Codex chat goes to the desktop app through desktop.py whenever the app knows it, loaded or not (the app
loads it); its app-server route is left for when the app is not running or does not take the prompt. A CLI seat keeps
its app-server route and reports a writer lock when its old thread is desktop-owned; it never injects that prompt into
the GUI.
A ChatGPT chat member (chat.py) has no Relic tools: its turn carries the messages' text, and its reply goes back to
their writers as its message (forwarded by the person when the ChatGPT app hides its text), which stands in for the
receipt.
"""
import argparse
import functools
import json
import os
import subprocess
import sys
import time
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from relic_core import antigravity, chat, claude_desktop, desktop, platform_support, runner, wake  # noqa: E402
from relic_core.store import Store, codex_parent  # noqa: E402


def run_claude(store, org, member, config, prompt, new, cwd, name=None):
    if config.get("surface") == "gui" and not (new and name):
        raise RuntimeError("Claude GUI seats require native messaging and a GUI Stop receipt; CLI resume is forbidden.")
    exe = runner.find_claude()
    if not exe:
        raise RuntimeError("Claude Code CLI not found (install Claude Code, or put claude on PATH).")
    seat = org["members"][member]
    if new or not seat.get("carrier") or seat.get("harness") != "claude-code":
        session = str(uuid.uuid4())
        store.join(session, org["id"], member)  # seated before its first turn; the hook sees the seat at SessionStart
        args = [exe, "-p", prompt, "--session-id", session, "--name", name or "%s · %s" % (org["name"], member)]
    else:
        session = seat["carrier"].split("/", 1)[0]
        args = [exe, "-p", prompt, "--resume", session]
    if runner.checked_model(config):
        args += ["--model", config["model"]]
    if config.get("effort"):
        args += ["--effort", config["effort"]]
    args += ["--permission-mode", runner.checked_permission(config), "--output-format", "json"]
    proc = subprocess.run(args, cwd=cwd, env=runner.session_env(config), capture_output=True, text=True,
                          encoding="utf-8", errors="replace", creationflags=runner.NO_WINDOW)
    try:
        result = json.loads(proc.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        result = {}
    if proc.returncode != 0 and not result:
        raise RuntimeError((proc.stderr or proc.stdout).strip()[-800:] or "claude exited with %d" % proc.returncode)
    return session, str(result.get("result") or ""), bool(result.get("is_error")), None


def run_desktop_new(store, org, member, config, prompt, new, cwd, takeover_wait=60, sleep=time.sleep,
                    clock=time.monotonic):
    """A new session for a Claude Desktop seat (surface gui, Windows): the session starts with this turn on the CLI,
    titled with the seat's Desktop address, and the Claude desktop app takes it over under the same id and title
    (claude://resume), where the person finds it next to their own sessions. When the CLI turn did not get through
    (no model call: a sign-in or gateway error, say), the session still exists: once the app has it, the turn goes
    to it there, the way every later wake-up does (claude_desktop.run_turn)."""
    name = claude_desktop.address(store, org, member)
    session, reply, failed, _ = run_claude(store, org, member, config, prompt, True, cwd, name=name)
    if not failed:
        return session, reply, False, None  # main() hands it over, like a new Codex desktop chat
    runner.open_session(config, session, "claude-code", cwd)
    deadline = clock() + takeover_wait
    while claude_desktop.live_session(session, None) is None:  # the app picks the session up within seconds
        if clock() >= deadline:
            raise RuntimeError("The Claude desktop app did not take the new session over within %d s (%s); open it "
                               "with 打开会话. The CLI turn: %s" % (takeover_wait, session, reply[-300:]))
        sleep(1)
    org = store.get(org["id"])  # the seat's carrier is the new session now
    deadline = clock() + claude_desktop.RELAY_WAIT
    while True:
        try:
            return claude_desktop.run_turn(store, org, member, config, prompt, False, cwd)
        except claude_desktop.TransportError as error:
            # the Desktop session that would start it is in a turn: nothing was sent, so ask again a little later
            if not getattr(error, "busy", False) or clock() >= deadline:
                raise
        sleep(15)


def run_in_desktop(app, thread, prompt, waits, load=False):
    """The chat is open in the Codex desktop app (with load, one the app knows and loads for the turn): the app runs
    the turn there, and the runner follows it. Once the prompt may have reached the app it is never sent again, so a
    turn that fails there is reported in the receipt instead of being retried (a retry would send the same prompt a
    second time). waits tells the person when the turn stops there on something only they can give."""
    reply, failed = desktop.run_turn(app, thread, prompt, load=load, waits=waits)
    if failed:
        reply = "The turn ended as failed in the Codex desktop app; the prompt was delivered and is not sent again. " + reply
    return "codex:" + thread, reply, False, None


def open_in_desktop(app, thread):
    """Whether the Codex desktop app has this chat loaded (then only the app can run a turn in it)."""
    return desktop_state(app, thread) not in (None, desktop.NOT_LOADED)


def desktop_state(app, thread):
    """The chat's status in the Codex desktop app (desktop.NOT_LOADED for one it knows but has not loaded), or None
    when the app cannot read it."""
    try:
        return desktop.status(app.read(thread))
    except desktop.DesktopError:
        return None


def run_codex(store, org, member, config, prompt, new, cwd, connect=desktop.connect):
    seat = org["members"][member]
    waits = functools.partial(wake.tell_waits, store, org["id"], member)
    if not new and seat.get("harness") == "codex" and codex_parent(seat.get("carrier")):
        # a Codex subagent with a seat of its own ("codex:<session>/<agent>"): only the session that spawned it can
        # give it input (the desktop app refuses direct input to multi-agent v2 sub-agents); nothing is started
        raise RuntimeError("%s is a Codex subagent of %s; only that session gives it a turn (followup_task), %s." % (
            member, codex_parent(seat["carrier"]), wake.SUBAGENT_INPUT))
    if sys.platform == "darwin" and config.get("surface") == "gui":
        capability = desktop.transport_capability()
        if not platform_support.can_auto_deliver("codex", "gui"):
            raise RuntimeError("Codex desktop wake-up is unavailable on macOS: " + capability["reason"])
        seat = org["members"][member]
        if new or not seat.get("carrier") or seat.get("harness") != "codex":
            raise RuntimeError("An existing Codex desktop seat is required; GUI bootstrap through a CLI writer is forbidden.")
        thread = seat["carrier"].split(":", 1)[1]
        app = connect()
        if app is None or not open_in_desktop(app, thread):
            raise desktop.DesktopError("Open the existing chat in the desktop app; no CLI app-server fallback was started.")
        return run_in_desktop(app, thread, prompt, waits)
    exe = runner.find_codex()
    if not exe:
        raise RuntimeError("Codex CLI not found (the Codex app installs one; set CODEX_CLI_PATH if it is elsewhere).")
    seat = org["members"][member]
    resume = not new and bool(seat.get("carrier")) and seat.get("harness") == "codex"
    held = seat["carrier"].split(":", 1)[1] if resume else None
    gui = config.get("surface") == "gui"
    app = connect() if held and gui else None
    state = desktop_state(app, held) if app else None
    if state not in (None, desktop.NOT_LOADED):
        return run_in_desktop(app, held, prompt, waits)
    if state == desktop.NOT_LOADED:
        # The app knows the chat but has not loaded it: it loads the chat for this turn, so the chat and the
        # subagents it spawns stay in the app's one process. A runner app-server cannot reach a subagent thread the
        # app holds, nor can anyone else give that subagent input (2026-11-16, Learning's astra-systems-lead).
        # When the app takes nothing (a terminal session holds the chat, say), the runner tries, as before.
        try:
            return run_in_desktop(app, held, prompt, waits, load=True)
        except desktop.Uncertain:
            raise  # the app may have it: never sent twice
        except desktop.DesktopError as error:
            if desktop.BUSY in str(error):
                raise  # a turn is running there now: wait for it
    settings = {"cwd": cwd, "approvalPolicy": "on-request", "sandbox": runner.checked_permission(config),
                "approvalsReviewer": config.get("reviewer") or runner.CODEX_REVIEWER}
    if runner.checked_model(config):
        settings["model"] = config["model"]

    def open_thread(server, settings):
        if not resume:
            thread = server.request("thread/start", settings)["thread"]["id"]
            store.join("codex:" + thread, org["id"], member)
            server.request("thread/name/set", {"threadId": thread, "name": "%s · %s" % (org["name"], member)})
            return thread
        server.request("thread/resume", dict(settings, threadId=held, excludeTurns=True))
        return held

    try:
        with runner.CodexAppServer(exe, env=runner.session_env(config), cwd=cwd) as server:
            try:
                thread = open_thread(server, settings)
            except RuntimeError as error:
                if "approvalsReviewer" not in str(error) and "auto_review" not in str(error):
                    raise
                # an older Codex without the automatic reviewer: approvals then reach the runner, which allows the
                # member's Relic tools and declines the rest
                settings.pop("approvalsReviewer")
                thread = open_thread(server, settings)
            turn = {"threadId": thread, "input": [{"type": "text", "text": prompt, "text_elements": []}]}
            if config.get("effort"):
                turn["effort"] = config["effort"]
            server.request("turn/start", turn)
            done = server.wait_turn(thread)
    except RuntimeError as error:
        # the desktop app opened the chat after the check above: hand the turn to the app after all (a chat held by
        # a Codex CLI session in a terminal stays held: the wake-up is retried later)
        if held and gui and wake.IN_USE in str(error):
            app = app or connect()
            if app and open_in_desktop(app, held):
                return run_in_desktop(app, held, prompt, waits)
        if held and not gui and wake.IN_USE in str(error):
            raise RuntimeError(str(error) + "; surface=cli will not inject into GUI. Release the writer or use a fresh CLI session.") from None
        raise
    reply = ""
    for item in done.get("items") or []:
        if item.get("type") == "agentMessage" and item.get("text"):
            reply = item["text"]
    if not reply:
        for message in server.notifications:
            item = (message.get("params") or {}).get("item") or {}
            if message.get("method") == "item/completed" and item.get("type") == "agentMessage":
                reply = item.get("text") or reply
    failed = done.get("status") not in ("completed", None)
    error = (done.get("error") or {}).get("message") if isinstance(done.get("error"), dict) else done.get("error")
    approvals = {"accepted": server.answered, "declined": server.declined} if server.answered or server.declined else None
    return "codex:" + thread, reply or (error or ""), failed, approvals


def receipt(store, org_id, member, wake_from, after, state):
    return wake.receipt(store, org_id, member, wake_from, after, state)


def repeated(store, org_id, member, error, state):
    """wake.repeated_failure, failing open: when it cannot tell, the wakers get the receipt, and the wake-up is still
    settled after it."""
    try:
        return wake.repeated_failure(store, org_id, member, error, state.get("wake_message_ids"))
    except Exception:
        return False


def needs_receipt(harness, error):
    """No receipt when no turn ran (the chat was held or busy elsewhere: retried quietly), nor after a ChatGPT chat's
    turn that went through: its reply already reached the writers as its message."""
    if wake.no_turn(error):
        return False
    return not (harness == "chatgpt" and error is None)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--org", required=True)
    parser.add_argument("--member", required=True)
    parser.add_argument("--prompt-file", required=True)
    parser.add_argument("--new", action="store_true")
    parser.add_argument("--open", action="store_true", help="open the session for the person after the turn")
    parser.add_argument("--wake-from", default="", help="senders whose messages woke this seat, comma-separated")
    a = parser.parse_args()
    prompt_file = Path(a.prompt_file)
    prompt = prompt_file.read_text(encoding="utf-8")
    state = runner.run_state(a.org, a.member) or {}
    state.update(status="running", started=state.get("started") or time.time(), pid=os.getpid())
    runner.write_state(a.org, a.member, state)  # liveness: others check this pid before starting another turn
    after = 0
    first = None
    harness = None
    try:
        store = Store()
        first = wake.latest_message(store)
        after = wake.message_checkpoint(store, a.org)
        state["wake_after"] = after
        org = store.get(a.org)
        seat = org["members"][a.member]
        config = store.seat_config(a.org, a.member, org) or runner.default_config(seat.get("harness") or "codex")
        harness = config.get("harness")
        if sys.platform == "darwin" and (harness == "chatgpt" or config.get("surface") == "gui"):
            capability = (claude_desktop if harness == "claude-code" else desktop).transport_capability()
            if not platform_support.can_auto_deliver(harness, config.get("surface")):
                raise RuntimeError("Desktop wake-up is unavailable on macOS for %s: %s" % (harness, capability["reason"]))
        if harness == "claude-chat":
            raise RuntimeError("%s is a Claude chat: it takes its turns in the Claude app, where nothing outside can "
                               "start one. Write to it; it reads messages with inbox." % a.member)
        if harness == "chatgpt":
            cwd, approvals = None, None
            session, reply, failed = chat.run_chatgpt(store, org, a.member, prompt, hop=state.get("wake_hop", 0))
        elif harness == "antigravity":  # a conversation in the Antigravity app: the app runs the turn
            cwd = None
            session, reply, failed, approvals = antigravity.run_turn(store, org, a.member, config, prompt, a.new)
        else:
            cwd = runner.workspace(config, a.member)
            gui = config.get("surface") == "gui"
            run = (run_codex if harness == "codex" else run_desktop_new if gui and a.new else
                   claude_desktop.run_turn if gui else run_claude)
            session, reply, failed, approvals = run(store, org, a.member, config, prompt, a.new, cwd)
        state.update(status="failed" if failed else "done", session=session, reply=reply[-4000:], cwd=cwd, error=None,
                     approvals=approvals)
        # A new desktop session goes to the Claude or Codex app, where the person finds it next to their own (opening
        # it again only shows it); a new command-line session opens in a terminal when the person asked for it.
        handover = a.new and harness in ("codex", "claude-code") and config.get("surface") == "gui"
        if (not failed and (handover or (a.open and not a.wake_from and not state.get("wake_hop")
                                         and not state.get("wake_from") and harness not in ("chatgpt", "antigravity")
                                         and config.get("surface") != "gui"))):
            harness = "codex" if session.startswith("codex:") else "claude-code"
            try:
                runner.open_session(config, session.split(":", 1)[1] if harness == "codex" else session, harness, cwd)
            except Exception as error:  # the session exists; the window can open it again
                state["open_error"] = str(error)[-500:]
    except claude_desktop.TransportError as error:
        state.update(status="incomplete" if error.possible else "failed", error=str(error),
                     delivery=error.outcome, delivery_possible=error.possible)
    except Exception as error:  # the window shows what went wrong
        state.update(status="failed", error=str(error)[-1500:])
    finally:
        state["finished"] = time.time()
        runner.write_state(a.org, a.member, state)
        try:
            prompt_file.unlink()
        except OSError:
            pass
        try:
            store = Store()
            if state.get("session"):  # hooks end a turn; this covers a harness that ran it without them
                store.clear_focus(state["session"])
            wake_from = [m for m in a.wake_from.split(",") if m]
            if wake_from:
                error = None if state.get("status") == "done" else str(state.get("error") or state.get("reply") or "failed")
                # A retry that fails like the last one, for messages the wakers were told about, adds nothing.
                if needs_receipt(harness, error) and not (error and repeated(store, a.org, a.member, error, state)):
                    receipt(store, a.org, a.member, wake_from, after, state)
                # A held/unknown/sent GUI request can still arrive. Consume this wake
                # claim without calling it complete or scheduling a duplicate send.
                wake.finish(store, a.org, a.member, None if state.get("delivery_possible") else error)
            wake.dispatch(store, a.org)  # messages that arrived while this seat or others were busy
            # This runner is the Relic installed last (runner.entry). What was written anywhere during the turn is
            # dispatched again with its rules, which an older copy that wrote it may lack (the Codex plugin waits
            # for the person's hook trust after each upgrade; 2026-11-16: a Codex subagent woken through the app).
            for org_id in wake.written_since(store, first) if first is not None else []:
                if org_id != a.org:
                    wake.dispatch(store, org_id)
        except Exception as error:  # the turn itself is recorded; the next dispatch elsewhere catches up
            state["after_turn_error"] = str(error)[-500:]
            runner.write_state(a.org, a.member, state)


if __name__ == "__main__":
    main()
