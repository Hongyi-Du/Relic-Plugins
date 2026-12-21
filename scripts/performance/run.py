"""CI-only large-store responsiveness measurement for the real native client."""
from __future__ import annotations

import argparse
import ctypes
import json
import os
from pathlib import Path
import random
import statistics
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "plugins" / "relic"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from relic_core.process import creation_flags
from phases import PHASES, phase_plan, phase_receipt_errors, phase_resources

UI_LIMIT_MS = 250
DIAGNOSTIC_PRESENTATION_SAMPLE_MS = 100
RSS_LIMIT = 1024 * 1024 * 1024
THREAD_LIMIT = 160


def observation_policy(diagnostic=False):
    return {"diagnostic": diagnostic, "acceptance_eligible": not diagnostic,
            "failure_observation_seconds": 30 if diagnostic else 2}


class DiagnosticStacks:
    """Bounded diagnostic stacks, with early samples in observed UI hotspots."""
    CAPTURE_ORDER = ("native", "native", "managed")
    MAX_REPORTS = 3
    REPORT_SECONDS = 5
    TOTAL_SECONDS = 15

    def __init__(self, client, diagnostic, output, pid):
        self.enabled = bool(diagnostic and client == "windows" and sys.platform == "win32"
                            and os.environ.get("GITHUB_ACTIONS") == "true")
        self.output = Path(output) / "stacks"
        self.tools = {
            "native": os.environ.get("RELIC_NATIVE_STACK", str(ROOT / "native-build/diagnostics-native/Release/Relic.NativeStack.exe")),
            "managed": os.environ.get("RELIC_DOTNET_STACK", str(ROOT / "native-build/diagnostics/dotnet-stack.exe")),
        }
        self.pid = pid
        self.started = None
        self.reason = None
        self.trigger_details = None
        self.reports = []
        self.process = None
        self.files = []
        self.next_at = 0
        self.closed = False

    def summary(self):
        return {"enabled": self.enabled, "trigger": self.reason, "target_pid": self.pid,
                "trigger_details": self.trigger_details, "acceptance_ui_limit_ms": UI_LIMIT_MS,
                "capture_order": list(self.CAPTURE_ORDER),
                "max_reports": self.MAX_REPORTS, "per_report_seconds": self.REPORT_SECONDS,
                "total_seconds": self.TOTAL_SECONDS, "reports": self.reports}

    def _save(self):
        if self.started is not None:
            atomic_json(self.output / "sampling.json", self.summary())

    def observe_pending(self, heartbeat):
        if not self.enabled:
            return
        action = str(heartbeat.get("action", ""))
        early = action.startswith("dialog:") or action in ("initial organization load", "pane: overview")
        threshold = DIAGNOSTIC_PRESENTATION_SAMPLE_MS if early else UI_LIMIT_MS
        pending = pending_probe_ms(heartbeat)
        if pending >= threshold:
            self.trigger(f"Diagnostic pending UI sample at {pending:.3f} ms during {action}", {
                "source": "pending_ui_probe", "action": action, "observed_pending_ms": pending,
                "sampling_threshold_ms": threshold, "acceptance_ui_limit_ms": UI_LIMIT_MS,
                "early_modal_sample": early and action.startswith("dialog:"),
                "early_presentation_sample": early,
            })

    def trigger(self, reason, details=None):
        if not self.enabled or self.closed or self.started is not None:
            return
        self.started = time.monotonic()
        self.reason = reason
        self.trigger_details = details
        self.output.mkdir(parents=True, exist_ok=True)
        self.tick()

    def _finish(self, now, returncode):
        self.reports[-1].update(returncode=returncode, ended_seconds=now - self.started)
        for stream in self.files:
            stream.close()
        self.files = []
        self.process = None
        self.next_at = now + (.1 if self.reports[-1]["capture_kind"] == "native" else 1)
        self._save()

    def _kill(self, reason):
        row = self.reports[-1]
        if row.get("stop_reason"):
            return
        row["stop_reason"] = reason
        try:
            self.process.kill()
        except OSError as error:
            row["kill_error"] = str(error)
        self._save()

    def tick(self):
        if not self.enabled or self.closed or self.started is None:
            return
        now = time.monotonic()
        elapsed = now - self.started
        if self.process is not None:
            code = self.process.poll()
            if code is not None:
                self._finish(now, code)
            else:
                row = self.reports[-1]
                if elapsed >= self.TOTAL_SECONDS:
                    self._kill("total sampling time limit")
                elif elapsed - row["started_seconds"] >= self.REPORT_SECONDS:
                    self._kill("per-report time limit")
                return
        if elapsed >= self.TOTAL_SECONDS or len(self.reports) >= self.MAX_REPORTS or now < self.next_at:
            return
        index = len(self.reports) + 1
        kind = self.CAPTURE_ORDER[index - 1]
        row = {"index": index, "capture_kind": kind, "started_seconds": elapsed, "started_unix_ms": time.time() * 1000,
               "stdout": f"{kind}-stack-{index:02}.stdout.txt", "stderr": f"{kind}-stack-{index:02}.stderr.txt"}
        self.reports.append(row)
        command = [self.tools[kind], "--pid", str(self.pid)] if kind == "native" else [self.tools[kind], "report", "-p", str(self.pid)]
        row["command"] = command
        try:
            self.files.append((self.output / row["stdout"]).open("w", encoding="utf-8"))
            self.files.append((self.output / row["stderr"]).open("w", encoding="utf-8"))
            # File output cannot fill a PIPE. Polling below never waits for a
            # report, so the ordinary watchdog continues observing the app.
            self.process = subprocess.Popen(command, stdin=subprocess.DEVNULL,
                                            stdout=self.files[0], stderr=self.files[1],
                                            env=dict(os.environ, RELIC_PERF_DIAGNOSTIC="true"),
                                            creationflags=creation_flags())
            row["sampler_pid"] = self.process.pid
            self._save()
        except OSError as error:
            row["start_error"] = str(error)
            self._finish(now, None)

    def close(self):
        self.closed = True
        if self.process is not None:
            code = self.process.poll()
            if code is None:
                self._kill("measurement cleanup")
                # This bounded wait happens only after the watchdog loop ends.
                try:
                    code = self.process.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    self.reports[-1]["cleanup_error"] = "Sampler did not exit within one second after kill"
            self._finish(time.monotonic(), code)
        self._save()


def atomic_json(path, value):
    path = Path(path)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


def pending_probe_ms(heartbeat):
    pending = float(heartbeat.get("pending_since_unix_ms") or 0)
    return max(0, float(heartbeat.get("unix_ms") or 0) - pending) if pending > 0 else 0


def windows_snapshot_fd(path, flags):
    """Allow a concurrent atomic writer to replace the snapshot we are reading."""
    from ctypes import wintypes
    import msvcrt
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    create_file = kernel.CreateFileW
    create_file.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                           wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    create_file.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.CloseHandle.restype = wintypes.BOOL
    # GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE,
    # OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL. A snapshot reader must not prevent
    # the native heartbeat or synthetic live-update producer from renaming.
    handle = create_file(os.fsdecode(path), 0x80000000, 0x1 | 0x2 | 0x4, None, 3, 0x80, None)
    if handle == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return msvcrt.open_osfhandle(handle, flags)
    except BaseException:
        kernel.CloseHandle(handle)
        raise


def read_json(path):
    attempts = 10 if os.name == "nt" else 1
    for attempt in range(attempts):
        try:
            # open() owns and closes the CRT descriptor returned by the opener;
            # open_osfhandle transfers ownership of the underlying Windows handle.
            with open(path, encoding="utf-8-sig", opener=windows_snapshot_fd if os.name == "nt" else None) as source:
                return json.load(source)
        except PermissionError:
            # Atomic replacement can briefly leave the Windows path pending
            # deletion, even with delete sharing. Bound that race to 18 ms;
            # persistent permission failures still fail the measurement.
            if attempt + 1 == attempts:
                raise
            time.sleep(.002)
        except (FileNotFoundError, json.JSONDecodeError):
            return None


def action_plan(fixture):
    plan = []
    def add(kind, **fields):
        plan.append(dict(id=f"action-{len(plan):04}", kind=kind, **fields))
    for org in fixture["orgs"]:
        add("group", org=org["id"])
        for member in org["members"]:
            add("private", org=org["id"], member=member)
        add("group", org=org["id"])
        for pane in ("overview", "workspace", "files"):
            add("pane", pane=pane)
    for name in ("file", "edit", "view", "help"):
        add("menu", name=name)
    add("group", org=fixture["orgs"][0]["id"])
    for name in ("settings", "about", "neworg", "member", "tasks", "protocols", "overview", "monitor"):
        add("dialog", name=name)
    # The workbench lists the newest hundred results (app/research_views.py ITEM_ROWS).
    add("dialog", name="research", results=min(100, (fixture.get("research") or {}).get("results", 0)))
    add("dialog", name="chart", orgs=len(fixture["orgs"]))  # every organization of the fixture is a card
    for width, height in ((1440, 900), (1180, 800), (1024, 700), (960, 640), (1440, 900)):
        add("resize", width=width, height=height)
    # Another organization and at once one of its members. The first is open since the dialogs, so it comes last.
    for org in [*fixture["orgs"][1:3], fixture["orgs"][0]]:
        add("quick-member", org=org["id"], member=org["members"][0])
    for org in fixture["orgs"]:
        if org["group_messages"] >= 1000:
            add("scroll-history", org=org["id"], first_message_id=org["first_group_message_id"])
    return plan


def coverage_errors(receipt, manifest):
    actions = receipt.get("actions") or []
    actual = {str(action.get("id")): action for action in actions if action.get("id") is not None}
    errors = []
    for expected in manifest["plan"]:
        observed = actual.get(expected["id"])
        if not observed or observed.get("passed") is not True:
            errors.append(f"Incomplete production action: {expected}")
        elif expected["kind"] == "scroll-history":
            if not observed.get("history_complete") or int(observed.get("oldest_message_id") or 0) != expected["first_message_id"]:
                errors.append(f"History did not reach its actual first message: {expected['org']}")
        elif expected["kind"] == "dialog" and expected.get("name") == "monitor":
            # The fixture's sessions without a seat (fixture.seed_sessions) must have reached the monitor: most of them
            # are left out by name, and every row the window lists was drawn.
            if int(observed.get("monitor_others_hidden") or 0) < 1 or int(observed.get("monitor_items") or 0) < 1:
                errors.append(f"The monitor did not show the synthetic sessions: {observed}")
        elif expected["kind"] == "dialog" and expected.get("name") == "research":
            # Every result the server lists is a row of the workbench, below its members and above its other sections.
            if int(observed.get("research_items") or 0) < int(expected.get("results") or 0):
                errors.append(f"The research workbench did not draw its results: {observed}")
        elif expected["kind"] == "dialog" and expected.get("name") == "chart":
            # Every organization of the fixture is a card of the chart.
            if int(observed.get("chart_cards") or 0) < int(expected.get("orgs") or 1):
                errors.append(f"The organization chart did not draw its cards: {observed}")
    if manifest.get("phase", "monkey") == "monkey":
        if float(receipt.get("random_seconds") or 0) < manifest["seconds"]:
            errors.append("The seeded monkey phase did not run for the full requested duration")
        if int(receipt.get("random_actions") or 0) < 1:
            errors.append("The seeded monkey phase did not execute an action")
        errors.extend(monkey_click_errors(receipt))
    if manifest.get("version", 1) >= 2:
        errors.extend(phase_receipt_errors(receipt, manifest))
    if receipt.get("seed") != manifest["seed"]:
        errors.append("The native interaction seed does not match its manifest")
    return errors


def monkey_click_errors(receipt):
    """Require receipts from actual routed pointer actions, not model changes."""
    actions = [action for action in (receipt.get("actions") or [])
               if str(action.get("id", "")).startswith("monkey-")]
    errors = []
    if len(actions) != int(receipt.get("random_actions") or 0):
        errors.append("The seeded monkey action count does not match its individual click receipts")
    if len({action["id"] for action in actions}) != len(actions):
        errors.append("The seeded monkey phase reused an individual click receipt id")
    targets = set()
    for action in actions:
        target, clicks = action.get("pointer_target"), action.get("click_events")
        if not isinstance(target, str) or not target.strip() or type(clicks) is not int or clicks < 1:
            errors.append(f"Monkey action has no observed native pointer click: {action.get('id')}")
        else:
            targets.add(target.strip())
    if len(targets) < 2:
        errors.append("The seeded monkey phase did not click at least two distinct native targets")
    return errors


def keep_actions(output, phase):
    """performance-actions.json from the lines the Windows App writes, one for each action it finished."""
    lines = output / "performance-actions.jsonl"
    if not lines.exists():
        return
    actions = []
    for line in lines.read_text(encoding="utf-8").splitlines():
        try:
            actions.append(json.loads(line))
        except ValueError:
            break  # stopped while it wrote this one
    (output / "performance-actions.json").write_text(json.dumps(
        {"phase": phase, "actions": actions, "errors": [a["error"] for a in actions if a.get("error")]}, ensure_ascii=False), encoding="utf-8")
    lines.unlink()


def resource_summary(samples):
    if not samples:
        return {"errors": ["No native process resource observations"]}
    peak_rss = max(s["rss_bytes"] for s in samples)
    peak_threads = max(s["threads"] for s in samples)
    errors = []
    if peak_rss > RSS_LIMIT:
        errors.append(f"Native RSS exceeded 1 GiB: {peak_rss}")
    if peak_threads > THREAD_LIMIT:
        errors.append(f"Native thread count exceeded {THREAD_LIMIT}: {peak_threads}")
    monkey = [s for s in samples if s.get("phase") == "monkey"]
    windows = []
    if monkey:
        origin = monkey[0]["elapsed_seconds"]
        # The first 60 monkey seconds permit caches to settle. Memory is judged by the lowest value of each complete
        # 30-second window after them: loading a chat of 5,485 messages takes 100 to 200 MiB for some seconds and gives
        # them back, and where that fell between two windows their medians read 303, 360 and 431 MiB (run 50699847536,
        # 360 again in the half minute after). A leak raises the lowest value too.
        for offset in (60, 90, 120):
            chunk = [s for s in monkey if origin + offset <= s["elapsed_seconds"] < origin + offset + 30]
            if len(chunk) >= 25:
                windows.append({"start_seconds": offset, "samples": len(chunk),
                                "rss_bytes": statistics.median(s["rss_bytes"] for s in chunk),
                                "rss_floor_bytes": min(s["rss_bytes"] for s in chunk),
                                "threads": statistics.median(s["threads"] for s in chunk)})
    if len(windows) == 3:
        if all(windows[i + 1]["rss_floor_bytes"] - windows[i]["rss_floor_bytes"] > 32 * 1024 * 1024 for i in (0, 1)):
            errors.append("Native RSS keeps climbing across three warmed 30-second windows")
        if all(windows[i + 1]["threads"] - windows[i]["threads"] >= 4 for i in (0, 1)):
            errors.append("Native thread count keeps climbing across three warmed 30-second windows")
    return {"peak_rss_bytes": peak_rss, "peak_rss_mib": peak_rss / 1048576, "peak_threads": peak_threads,
            "cpu_seconds": samples[-1]["cpu_seconds"] - samples[0]["cpu_seconds"],
            "steady_windows": windows, "errors": errors}


def sample_idle_threads(native, client, phase, process_sample, ui_thread_id=None, describe_thread=None):
    """External thread diagnostics; never change the process CPU sample."""
    if client != "windows" or phase != "idle":
        return None
    row = {"elapsed_seconds": process_sample["elapsed_seconds"], "action": process_sample["action"],
           "ui_thread_id": ui_thread_id or None}
    try:
        row["threads"] = [{"thread_id": thread.id, "user_seconds": thread.user_time,
                           "system_seconds": thread.system_time, "cpu_seconds": thread.user_time + thread.system_time}
                          for thread in native.threads()]
    except Exception as error:
        # psutil can lose a thread/process or access while enumerating. This
        # optional observation is not a replacement for the mandatory gate.
        row["error"] = f"{type(error).__name__}: {error}"
    if describe_thread is not None:
        for thread in row.get("threads", []):
            try:
                thread.update(describe_thread(thread["thread_id"]))
            except Exception as error:
                # A name lookup must not discard a successful CPU snapshot.
                thread.update(thread_description=None, thread_description_status="unavailable",
                              thread_description_error=f"{type(error).__name__}: {error}")
    return row


def idle_thread_report(observations, ui_thread_id=None):
    """Rank observed thread deltas in the same first ten-second idle window."""
    result = {"source": "External psutil.Process.threads at the existing one-second process sampling cadence",
              "ui_thread_id": ui_thread_id or None,
              "ui_thread_source": "GetWindowThreadProcessId of the owned visible native window" if ui_thread_id else "not observed",
              "thread_description_source": "GetThreadDescription with THREAD_QUERY_LIMITED_INFORMATION; first observation cached per TID, including empty names and failures",
              "cpu_time_not_subtracted": True,
              "limitations": "Observed deltas are a lower bound: work before first/after last observation, terminated threads and reused IDs may be absent. They never replace whole-process CPU.",
              "samples": observations, "intervals": [], "ranking": [], "errors": []}
    rows = [row for row in observations if row["action"] == "idle-measure"]
    if not rows or rows[-1]["elapsed_seconds"] - rows[0]["elapsed_seconds"] < 10:
        result["errors"].append("No complete ten-second idle thread observation window")
        return result
    end = next(index for index, row in enumerate(rows) if row["elapsed_seconds"] - rows[0]["elapsed_seconds"] >= 10)
    rows = rows[:end + 1]
    result.update(start_seconds=rows[0]["elapsed_seconds"], end_seconds=rows[-1]["elapsed_seconds"],
                  window_seconds=rows[-1]["elapsed_seconds"] - rows[0]["elapsed_seconds"])
    totals = {}
    for previous, current in zip(rows, rows[1:]):
        interval = {"from_seconds": previous["elapsed_seconds"], "to_seconds": current["elapsed_seconds"],
                    "threads": [], "observed_cpu_seconds": 0}
        result["intervals"].append(interval)
        if "error" in previous or "error" in current:
            interval["error"] = "A boundary thread snapshot is unavailable; no delta inferred"
            continue
        before = {thread["thread_id"]: thread for thread in previous["threads"]}
        after = {thread["thread_id"]: thread for thread in current["threads"]}
        interval["appeared_thread_ids"] = sorted(after.keys() - before.keys())
        interval["disappeared_thread_ids"] = sorted(before.keys() - after.keys())
        interval["counter_reset_thread_ids"] = []
        for tid in sorted(before.keys() & after.keys()):
            user = after[tid]["user_seconds"] - before[tid]["user_seconds"]
            system = after[tid]["system_seconds"] - before[tid]["system_seconds"]
            if user < 0 or system < 0:
                interval["counter_reset_thread_ids"].append(tid)
                continue
            total = totals.setdefault(tid, {"thread_id": tid, "is_ui_thread": tid == ui_thread_id,
                                            "observed_cpu_seconds": 0, "user_seconds": 0, "system_seconds": 0,
                                            "observed_intervals": 0})
            for field in ("thread_description", "thread_description_status", "thread_description_error"):
                if field in after[tid]:
                    total.setdefault(field, after[tid][field])
            total["observed_cpu_seconds"] += user + system
            total["user_seconds"] += user
            total["system_seconds"] += system
            total["observed_intervals"] += 1
            interval["observed_cpu_seconds"] += user + system
            if user + system > 0:
                interval["threads"].append({"thread_id": tid, "is_ui_thread": tid == ui_thread_id,
                                            "cpu_seconds": user + system, "user_seconds": user, "system_seconds": system})
    result["errors"] = [f"{row['elapsed_seconds']}: {row['error']}" for row in rows if "error" in row]
    for total in totals.values():
        total["observed_one_core_percent"] = total["observed_cpu_seconds"] / result["window_seconds"] * 100
    result["ranking"] = sorted(totals.values(), key=lambda row: (-row["observed_cpu_seconds"], row["thread_id"]))
    result["observed_thread_cpu_seconds"] = sum(row["observed_cpu_seconds"] for row in totals.values())
    return result


class WindowsProbe:
    def __init__(self, pid):
        self.pid, self.handle = pid, 0
        self.thread_id = 0
        self.thread_descriptions = {}
        self.user = ctypes.WinDLL("user32", use_last_error=True)
        self.kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        self.kernel.OpenThread.argtypes = [ctypes.c_ulong, ctypes.c_int, ctypes.c_ulong]
        self.kernel.OpenThread.restype = ctypes.c_void_p
        self.kernel.GetProcessIdOfThread.argtypes = [ctypes.c_void_p]
        self.kernel.GetProcessIdOfThread.restype = ctypes.c_ulong
        self.kernel.GetThreadDescription.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
        self.kernel.GetThreadDescription.restype = ctypes.c_long
        self.kernel.LocalFree.argtypes = [ctypes.c_void_p]
        self.kernel.LocalFree.restype = ctypes.c_void_p
        self.kernel.CloseHandle.argtypes = [ctypes.c_void_p]
        self.kernel.CloseHandle.restype = ctypes.c_int
        self.callback_type = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
        self.user.IsWindowVisible.argtypes = [ctypes.c_void_p]
        self.user.IsHungAppWindow.argtypes = [ctypes.c_void_p]
        self.user.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong)]
        self.user.GetWindowThreadProcessId.restype = ctypes.c_ulong
        self.user.SendMessageTimeoutW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_ssize_t,
                                                 ctypes.c_uint, ctypes.c_uint, ctypes.POINTER(ctypes.c_size_t)]
        self.user.SendMessageTimeoutW.restype = ctypes.c_size_t

    def describe_thread(self, thread_id):
        """Read each observed TID once, without modifying or suspending it."""
        if thread_id in self.thread_descriptions:
            return self.thread_descriptions[thread_id]
        description = {"thread_description": None, "thread_description_status": "unavailable"}
        handle, pointer = None, ctypes.c_void_p()
        try:
            handle = self.kernel.OpenThread(0x0800, False, thread_id)  # THREAD_QUERY_LIMITED_INFORMATION
            if not handle:
                raise OSError(f"OpenThread failed: winerror {ctypes.get_last_error()}")
            owner = self.kernel.GetProcessIdOfThread(handle)
            if owner != self.pid:
                # A TID may exit and be reused between psutil and OpenThread.
                raise OSError(f"Thread owner {owner} does not match owned process {self.pid}")
            status = self.kernel.GetThreadDescription(handle, ctypes.byref(pointer))
            if status & 0x80000000:
                raise OSError(f"GetThreadDescription failed: HRESULT 0x{status & 0xffffffff:08X}")
            name = ctypes.wstring_at(pointer.value) if pointer.value else ""
            description.update(thread_description=name, thread_description_status="available" if name else "unnamed")
        except Exception as error:
            description["thread_description_error"] = f"{type(error).__name__}: {error}"
        finally:
            if pointer.value:
                self.kernel.LocalFree(pointer)
            if handle:
                self.kernel.CloseHandle(handle)
        self.thread_descriptions[thread_id] = description
        return description

    def sample(self):
        if not self.handle:
            def visit(handle, _):
                pid = ctypes.c_ulong()
                thread_id = self.user.GetWindowThreadProcessId(handle, ctypes.byref(pid))
                if pid.value == self.pid and self.user.IsWindowVisible(handle):
                    self.handle = handle
                    self.thread_id = thread_id
                    return False
                return True
            self.user.EnumWindows(self.callback_type(visit), 0)
        if not self.handle:
            return {"window_found": False}
        started = time.monotonic()
        result = ctypes.c_size_t()
        responded = bool(self.user.SendMessageTimeoutW(self.handle, 0, 0, 0, 0x0002 | 0x0020, UI_LIMIT_MS, ctypes.byref(result)))
        return {"window_found": True, "hwnd": int(self.handle), "ui_thread_id": int(self.thread_id), "not_responding": bool(self.user.IsHungAppWindow(self.handle)),
                "wm_null_responded": responded, "wm_null_ms": (time.monotonic() - started) * 1000}


def stop_owned(process):
    import psutil
    children = []
    if process.poll() is None:
        try:
            children = psutil.Process(process.pid).children(recursive=True)
        except psutil.Error:
            pass
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)
    for child in children:
        try:
            if child.is_running():
                child.terminate()
        except psutil.Error:
            pass
    _, alive = psutil.wait_procs(children, timeout=3)
    for child in alive:
        try:
            child.kill()
        except psutil.Error:
            pass


def wait_json(path, process, seconds=90):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        value = read_json(path)
        if value is not None:
            return value
        if process.poll() is not None:
            raise RuntimeError(f"Owned process exited {process.returncode} before {path.name}")
        time.sleep(.05)
    raise TimeoutError(f"No {path.name} after {seconds} seconds")


def measure(exe, output, fixture, client, seconds, seed_value, mode, diagnostic=False, phase=None):
    import psutil
    policy = observation_policy(diagnostic)
    state = output / "native-state"
    state.mkdir()
    full_plan = action_plan(fixture)
    plan = phase_plan(phase, full_plan) if phase else full_plan
    expected_chats = {org["id"]: org for org in fixture["orgs"]}
    for action in plan:
        if action["kind"] in ("organization", "group", "private"):
            expected = expected_chats[action["org"]]
            member = action.get("member", "")
            action["latest_message_id"] = expected.get("latest_private_message_ids", {}).get(member) if member else expected.get("latest_group_message_id")
            action["latest_item_id"] = expected.get("latest_private_item_ids", {}).get(member) if member else expected.get("latest_group_item_id")
            action["latest_item_kind"] = expected.get("latest_private_item_kinds", {}).get(member) if member else expected.get("latest_group_item_kind")
            action["expected_empty"] = expected.get("private_expected_empty", {}).get(member, False) if member else expected.get("group_expected_empty", False)
    monkey = list(full_plan)
    random.Random(seed_value).shuffle(monkey)
    manifest = {"version": 2 if phase else 1, "client": client, "output": str(output), "fixture": fixture,
                "seconds": seconds, "seed": seed_value, "max_ui_stall_ms": UI_LIMIT_MS,
                "plan": plan, "monkey": monkey}
    if phase:
        manifest["phase"] = phase
    manifest_path = output / "manifest.json"
    atomic_json(manifest_path, manifest)
    env = dict(os.environ, RELIC_PERF_MANIFEST=str(manifest_path), RELIC_PERF_OUTPUT=str(output),
               RELIC_HOME=fixture["home"], RELIC_ENGINE_ROOT=str(ROOT), RELIC_PYTHON=sys.executable,
               RELIC_VISUAL_STATE_DIR=str(state), CLAUDE_CONFIG_DIR=str(output / "claude"),
               CODEX_HOME=str(output / "codex"), RELIC_LANG="zh-CN", TZ="UTC")
    env.pop("RELIC_VISUAL_MANIFEST", None)
    # .NET sizes its collection budget by the processor's cache, and the machines a job may get differ in it. On those with
    # 260 MB of cache the 200 switches took 35 to 51 MB more memory with the budget .NET chose there; with the 16 MB it
    # chooses on the usual ones, they take 10 to 19 MB on any of them (run 50725730277). Every run has those 16 MB,
    # written in hexadecimal.
    env.setdefault("DOTNET_GCgen0size", "1000000")
    errors, samples, windows, heartbeats = [], [], [], []
    idle_threads = []
    native_receipt = None
    with (output / "native.log").open("w", encoding="utf-8") as log:
        process = subprocess.Popen([str(exe)], env=env, stdout=log, stderr=log, creationflags=creation_flags())
        started = time.monotonic()
        first_failure = None
        last_sample, last_window_probe = -1., -1.
        previous_sequence = None
        native = psutil.Process(process.pid)
        window_probe = WindowsProbe(process.pid) if client == "windows" else None
        stacks = DiagnosticStacks(client, diagnostic, output, process.pid)
        try:
            ready = wait_json(output / "performance-ready.json", process)
            if ready.get("pid") != process.pid:
                raise RuntimeError("Native readiness identifies a different process")
            if phase and ready.get("phases_version") != 2:
                raise RuntimeError("Native client does not support acceptance manifest v2 phases")
            while time.monotonic() - started < seconds + 600:
                elapsed = time.monotonic() - started
                heartbeat = read_json(output / "heartbeat.json")
                native_receipt = read_json(output / "performance-complete.json")
                if heartbeat:
                    if str(heartbeat.get("action", "")).lower().startswith(("random", "monkey")):
                        # This marker controls only the owned synthetic server;
                        # it cannot mutate a human store or run a provider.
                        Path(fixture["monkey_trigger"]).touch(exist_ok=True)
                    if heartbeat.get("sequence") != previous_sequence:
                        heartbeats.append(heartbeat)
                        previous_sequence = heartbeat.get("sequence")
                    stacks.observe_pending(heartbeat)
                    maximum = float(heartbeat.get("max_ui_stall_ms") or 0)
                    if maximum > UI_LIMIT_MS and not any("UI thread" in e for e in errors):
                        errors.append(f"UI thread probe exceeded {UI_LIMIT_MS} ms: {maximum:.3f} ms during {heartbeat.get('action')}")
                        stacks.trigger(errors[-1], {"source": "completed_ui_probe", "action": heartbeat.get("action"),
                                                   "observed_max_ui_stall_ms": maximum, "sampling_threshold_ms": UI_LIMIT_MS,
                                                   "acceptance_ui_limit_ms": UI_LIMIT_MS, "early_modal_sample": False})
                    if time.time() * 1000 - float(heartbeat.get("unix_ms") or 0) > 2000 and native_receipt is None:
                        if "Native heartbeat stopped for more than 2 seconds" not in errors:
                            errors.append("Native heartbeat stopped for more than 2 seconds")
                elif elapsed > 5:
                    if "No native heartbeat after readiness" not in errors:
                        errors.append("No native heartbeat after readiness")
                if elapsed - last_sample >= (.1 if phase == "switch-chats" else 1) and process.poll() is None:
                    with native.oneshot():
                        cpu = native.cpu_times()
                        row = {"elapsed_seconds": elapsed, "rss_bytes": native.memory_info().rss,
                               "threads": native.num_threads(), "cpu_seconds": cpu.user + cpu.system,
                               "action": (heartbeat or {}).get("action", "startup")}
                    row["phase"] = "monkey" if row["action"].lower().startswith(("random", "monkey")) else "exhaustive"
                    thread_sample = sample_idle_threads(native, client, phase, row,
                                                        window_probe.thread_id if window_probe else None,
                                                        window_probe.describe_thread if window_probe else None)
                    if thread_sample is not None:
                        idle_threads.append(thread_sample)
                    children = []
                    for child in native.children(recursive=True):
                        try:
                            children.append({"pid": child.pid, "name": child.name(), "rss_bytes": child.memory_info().rss,
                                             "threads": child.num_threads()})
                        except psutil.Error:
                            pass
                    row["children"] = children
                    samples.append(row)
                    last_sample = elapsed
                    if row["rss_bytes"] > RSS_LIMIT and "Native RSS exceeded 1 GiB" not in errors:
                        errors.append("Native RSS exceeded 1 GiB")
                    if row["threads"] > THREAD_LIMIT and "Native thread count exceeded 160" not in errors:
                        errors.append("Native thread count exceeded 160")
                if window_probe and elapsed - last_window_probe >= 1:
                    observed = dict(elapsed_seconds=elapsed, **window_probe.sample())
                    windows.append(observed)
                    last_window_probe = elapsed
                    if observed.get("not_responding") or observed.get("wm_null_responded") is False:
                        if "Native window stopped responding" not in errors:
                            errors.append("Native window stopped responding")
                            stacks.trigger(errors[-1], {"source": "window_response", "sampling_threshold_ms": UI_LIMIT_MS,
                                                       "acceptance_ui_limit_ms": UI_LIMIT_MS, "early_modal_sample": False})
                stacks.tick()
                if native_receipt is not None:
                    break
                if process.poll() is not None:
                    errors.append(f"Native process exited {process.returncode} before its completion receipt")
                    break
                if errors:
                    first_failure = first_failure or time.monotonic()
                    if time.monotonic() - first_failure >= policy["failure_observation_seconds"]:
                        break
                time.sleep(.025)
            else:
                errors.append("Native exhaustive/monkey scenario exceeded its bounded runtime")
        except Exception as error:
            errors.append(str(error))
        finally:
            stacks.close()
            Path(fixture["monkey_trigger"]).unlink(missing_ok=True)
            stop_owned(process)
    resources = resource_summary(samples)
    errors.extend(resources["errors"])
    phase_measurements = phase_resources(phase, samples) if phase else {}
    errors.extend(phase_measurements.get("errors", []))
    if native_receipt:
        errors.extend(str(e) for e in native_receipt.get("errors", []))
        errors.extend(coverage_errors(native_receipt, manifest))
        if float(native_receipt.get("max_ui_stall_ms") or 0) > UI_LIMIT_MS:
            errors.append("Final native UI stall exceeds 250 ms")
    else:
        errors.append("The native scenario did not complete")
    if diagnostic:
        errors.append("Diagnostic-only observation cannot satisfy responsiveness acceptance")
    worst = max([float(h.get("max_ui_stall_ms") or 0) for h in heartbeats]
                + [float((native_receipt or {}).get("max_ui_stall_ms") or 0)], default=0)
    report = {"version": 1, "commit": os.environ.get("GITHUB_SHA"), "client": client, "mode": mode, **policy,
              "phase": phase, "profile": fixture.get("profile", "large"), "phase_measurements": phase_measurements,
              "fixture_counts": fixture["counts"], "fixture_seed": seed_value, "duration_seconds": seconds,
              "passed": not errors, "errors": list(dict.fromkeys(errors)), "worst_ui_stall_ms": worst,
              "resources": resources, "native_receipt": native_receipt, "limits": {
                  "ui_stall_ms": UI_LIMIT_MS, "peak_rss_bytes": RSS_LIMIT, "peak_threads": THREAD_LIMIT},
              "samples": samples, "heartbeats": heartbeats, "window_probes": windows,
              "diagnostic_stacks": stacks.summary(),
              "live_updates": read_json(fixture["live_report"])}
    keep_actions(output, phase)
    action_evidence = native_receipt or read_json(output / "performance-actions.json") or {}
    completed_actions = action_evidence.get("actions", [])
    open_times = [a["open_ms"] for a in completed_actions if isinstance(a.get("open_ms"), (int, float))]
    report["action_summary"] = {
        "source": "completion" if native_receipt else "partial observation; not completion",
        "planned": len(plan), "observed": len(completed_actions),
        "passed": sum(a.get("passed") is True for a in completed_actions),
        "failed": sum(a.get("passed") is not True for a in completed_actions),
        "open_max_ms": max(open_times, default=None),
        "random_seconds": action_evidence.get("random_seconds"),
        "random_actions": action_evidence.get("random_actions"),
        "history": [{k: a.get(k) for k in ("id", "passed", "pages_loaded", "oldest_message_id", "history_complete")}
                    for a in completed_actions if a.get("kind") == "scroll-history"],
    }
    if client == "windows" and phase == "idle":
        thread_report = idle_thread_report(idle_threads, window_probe.thread_id)
        thread_report["process_idle_one_core_percent"] = phase_measurements.get("idle_one_core_percent")
        atomic_json(output / "idle-thread-cpu.json", thread_report)
        report["thread_cpu_diagnostics"] = {"file": "idle-thread-cpu.json", "ui_thread_id": window_probe.thread_id or None,
                                            "observed_thread_cpu_seconds": thread_report.get("observed_thread_cpu_seconds"),
                                            "errors": thread_report["errors"], "cpu_time_not_subtracted": True}
    atomic_json(output / "responsiveness-report.json", report)
    print(json.dumps({k: report[k] for k in ("client", "mode", "diagnostic", "acceptance_eligible", "passed", "worst_ui_stall_ms", "resources", "errors")}, ensure_ascii=False), flush=True)
    return report


def main():
    if os.environ.get("GITHUB_ACTIONS") != "true":
        raise SystemExit("Native responsiveness measurement is CI-only; no app is launched locally.")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--client", choices=("windows", "macos"), required=True)
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--seconds", type=int, default=180)
    parser.add_argument("--seed", type=int, default=1729)
    parser.add_argument("--mode", choices=("baseline", "candidate"), default="candidate")
    parser.add_argument("--profile", choices=("large", "person-shape"), default="large")
    parser.add_argument("--phase", choices=PHASES, help="Run one phase; default runs all independently in priority order")
    parser.add_argument("--diagnostic", action="store_true",
                        help="Observe 30 seconds after a failure; always exit unsuccessfully and never count as acceptance")
    args = parser.parse_args()
    if args.seconds < 180:
        raise SystemExit("The responsiveness monkey phase must run for at least 180 seconds")
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    fixture_output = output / "fixture"
    with (output / "fixture.log").open("w", encoding="utf-8") as log:
        server = subprocess.Popen([sys.executable, "-X", "utf8", str(Path(__file__).with_name("fixture.py")),
                                   "--output", str(fixture_output), "--seed", str(args.seed), "--profile", args.profile],
                                  stdout=log, stderr=log, creationflags=creation_flags())
        try:
            fixture = wait_json(fixture_output / "fixture.json", server, seconds=120)
            reports = []
            for phase in ([args.phase] if args.phase else PHASES):
                phase_output = output / phase
                phase_output.mkdir()
                idle_trigger = Path(fixture["idle_trigger"])
                if phase == "idle":
                    idle_trigger.touch()
                try:
                    phase_report = measure(args.exe.resolve(), phase_output, fixture, args.client,
                                           args.seconds, args.seed, args.mode, args.diagnostic, phase)
                except Exception as error:
                    # Observation/launch failures cannot erase independent phases.
                    phase_report = {"phase": phase, "passed": False, "errors": [repr(error)],
                                    **observation_policy(args.diagnostic)}
                    atomic_json(phase_output / "responsiveness-report.json", phase_report)
                finally:
                    idle_trigger.unlink(missing_ok=True)
                reports.append(phase_report)
                report = {"version": 2, "commit": os.environ.get("GITHUB_SHA"), "client": args.client,
                          "profile": args.profile, **observation_policy(args.diagnostic),
                          "acceptance_eligible": not args.diagnostic and args.phase is None,
                          "complete_matrix": args.phase is None and len(reports) == len(PHASES),
                          "passed": len(reports) == (1 if args.phase else len(PHASES)) and all(r["passed"] for r in reports),
                          "phases": [{k: v for k, v in r.items() if k not in ("samples", "heartbeats", "window_probes", "native_receipt")}
                                     for r in reports], "fixture_counts": fixture["counts"],
                          "errors": [f"{r['phase']}: {error}" for r in reports for error in r.get("errors", [])]}
                atomic_json(output / "responsiveness-report.json", report)
                # Surface completed phases immediately even while a later
                # independent phase is still running. These CI annotations
                # contain aggregate observations only; full evidence is JSON.
                summary = {"passed": phase_report["passed"], "phase": phase,
                           "worst_ui_stall_ms": phase_report.get("worst_ui_stall_ms"),
                           "actions": phase_report.get("action_summary"),
                           "resources": phase_report.get("phase_measurements"),
                           "errors": phase_report.get("errors", [])[:3]}
                message = json.dumps(summary, ensure_ascii=True).replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
                print(f"::notice title=Relic phase {phase}::{message}", flush=True)
        finally:
            stop_owned(server)
    if not report["passed"]:
        raise SystemExit("Native responsiveness gate failed; see responsiveness-report.json")


if __name__ == "__main__":
    main()
