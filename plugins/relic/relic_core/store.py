"""Relic organization state for Claude Code.

Three kinds of state are kept apart, following the Relic paper:
  * member-local state  -> private notes of the current carrier of a seat
  * shared work state   -> documents, tasks, messages, episodes
  * protocol state      -> organization-owned weak/strong protocols and role mappings

A *member* is an organizational seat (name + role). A *carrier* is the agent
instance currently occupying the seat (a Claude Code session or subagent).
Replacing a carrier resets member-local state and keeps everything else.
"""
import calendar
import contextlib
import fnmatch
import functools
import hashlib
import json
import os
import re
import sqlite3
import sys
import time
import uuid
from pathlib import Path

from . import alpha, checker
from . import paths as path_rules

EDIT_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
# Output fragments that signal friction between members' work (rejected pushes, conflicting changes).
FRICTION_MARKERS = ("[rejected]", "non-fast-forward", "CONFLICT", "could not apply", "Merge conflict",
                    "error: failed to push", "Your branch and 'origin/", "have diverged")


class OrgError(ValueError):
    pass


HUMAN = "human"  # the person, as a message sender and recipient (not a seat)
SYSTEM = "relic"  # the plugin itself, as the sender of keep-going notices (not a seat; never woken, gets no receipts)
RESERVED_NAMES = (HUMAN, SYSTEM)


def check_member_name(member):
    member = (member or "").strip()
    if not member or any(c in member for c in " /\\:"):
        raise OrgError("Member names are short words without spaces, e.g. alice or release.")
    if member in RESERVED_NAMES:
        raise OrgError("'%s' is reserved; pick another member name." % member)
    return member


def qualified(org_id, member):
    """How a member of one organization is named in another: "<org id>/<member>" (member names have no slash)."""
    return "%s/%s" % (org_id, member)


def kind_of(org):
    """"formal" (a standing organization, a department; so is every organization older than kinds) or "subgroup" (a
    group made for one piece of work)."""
    return "subgroup" if (org or {}).get("kind") == "subgroup" else "formal"


def inherits(protocol):
    """Whether a protocol binds the organizations below its own too: inherit (older data says downward)."""
    p = protocol or {}
    return bool(p["inherit"] if "inherit" in p else p.get("downward"))


def leaders(org):
    """The leader of a leader-led organization and its co-leaders, who lead it with the same say (2026-11-15: the
    person gave the secretariat two heads of the same rank, 「相当于 Claude 和 Codex 那边各有一个秘书处的负责人」)."""
    org = org or {}
    if org.get("governance") != "leader":
        return []
    first = [org["leader"]] if org.get("leader") else []
    return first + [m for m in org.get("co_leaders") or [] if m not in first and m in (org.get("members") or {})]


def leads(org, member):
    """Whether member is the leader or a co-leader of org."""
    return member in leaders(org)


def codex_thread(carrier):
    """The Codex thread a carrier names: "codex:<thread>", or "codex:<session>/<agent>" for a subagent that holds a
    seat of its own (the hook names a Codex subagent by the session that spawned it and its own thread). None for a
    carrier of another harness."""
    carrier = str(carrier or "")
    if not carrier.startswith("codex:"):
        return None
    return carrier.split(":", 1)[1].rsplit("/", 1)[-1] or None


def codex_parent(carrier):
    """"codex:<session>" for the carrier "codex:<session>/<agent>" of a Codex subagent; None for any other carrier."""
    carrier = str(carrier or "")
    if not carrier.startswith("codex:") or "/" not in carrier:
        return None
    return carrier.split("/", 1)[0]


def carrier_config(carrier):
    """The start settings a session has without anyone setting them: an Antigravity conversation is always reached in
    its app. {} for any other session (sessions.start_config looks where it runs when it takes its seat)."""
    if not str(carrier or "").startswith("antigravity:"):
        return {}
    from . import runner
    return runner.default_config("antigravity")


def now():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def iso(ts):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(ts))


def central(ts):
    """A time as the person reads it: Chicago, US Central (the person's clock), with the UTC time beside it."""
    try:
        from zoneinfo import ZoneInfo
        from datetime import datetime
        local = datetime.fromtimestamp(ts, ZoneInfo("America/Chicago")).strftime("%m-%d %H:%M")
    except Exception:  # no tz database: UTC-6
        local = time.strftime("%m-%d %H:%M", time.gmtime(ts - 6 * 3600))
    return "%s（芝加哥时间，%s UTC）" % (local, time.strftime("%H:%MZ", time.gmtime(ts)))


def epoch(text):
    try:
        return float(calendar.timegm(time.strptime(str(text), "%Y-%m-%dT%H:%M:%SZ")))
    except (TypeError, ValueError):
        return None


# A pause has a reason and an end (the person, 2026-11-12, made it the organizations' rule: no stop without the
# condition that ends it). A member who turns an organization's or a seat's auto-wake or keep-going off without saying
# until when gets this; the person's own switches (the Relic App, Stop, Stop all) end with the person's next message.
PAUSE_DEFAULT = 2 * 3600
PAUSE_MAX = 7 * 24 * 3600
# A quota:codex pause ends once the usage data shows the reset. Only Codex sessions that run write newer data, and the
# ones a quota pause stops are those very sessions, so when the newest reading's own window has been over this long,
# its limit is over too (2026-11-23: the weekly limit reset at 15:34Z, but the newest reading was from 11-19 and the
# Learning and OrgBench pauses went on until the person said to start again, at 11-24 04:57Z).
QUOTA_GRACE = 1800
# A question to the person waits this long at most; then the asker goes ahead with its recommendation (the person,
# 2026-11-12: "如果我一个小时没反应你的继续，你就直接开干").
ASK_DEFAULT = 3600
# The person's own switches and brakes (monitor.py, the Relic App) give these reasons or none.
PERSON_REASONS = ("stopped", "resumed")
_SECRET = re.compile(r"(sk-[A-Za-z0-9_\-]{12,}|gh[pousr]_[A-Za-z0-9]{20,}|xox[abpr]-[A-Za-z0-9\-]{10,}|AKIA[0-9A-Z]{16}|"
                     r"[A-Za-z0-9_\-]{32,}|(?i:(?:password|passwd|pwd|token|api[_ -]?key|secret|密码)\s*[:=：]\s*\S+))")


def mask_secrets(text):
    """Keys, tokens and passwords out of text a member will read (the person's typed words)."""
    return _SECRET.sub("[已隐藏]", str(text or ""))


# The person's words relayed by a member are the person's (the person, 2026-11-15: 我跟 Claude 说的话，他转述给 Codex，
# 结果 Codex 那边说这不是我人说的，然后又不干). A message that quotes them verbatim gets Relic's check under it: which words
# are the person's own typing, when and in which seat's session (Store.person_quotes).
QUOTE_SEED = 6  # characters (spaces and quote marks left out) that start a quoted stretch of the person's words
QUOTE_SHOWN = 12  # weight of a stretch Relic names (a Chinese character weighs 2, a letter or digit 1)
QUOTE_FLOOR = 16  # weight of the longest stretch before Relic vouches for a prompt: "好的", "继续", a name prove nothing
_UNMARKED = re.compile(r"[\s「」『』“”\"'‘’《》〈〉（）()\[\]【】]+")


def flat_words(text):
    """Text without spaces and quote marks, for finding the person's words inside a member's message."""
    return _UNMARKED.sub("", str(text or "")).lower()


def _flat_with_places(text):
    """flat_words(text), and where each of its characters stands in text."""
    kept, places = [], []
    for i, ch in enumerate(text):
        if not _UNMARKED.fullmatch(ch):
            kept.append(ch.lower())
            places.append(i)
    return "".join(kept), places


def _weight(text):
    return sum(2 if ord(ch) >= 0x2E80 else 1 for ch in text)


def away_why(away):
    """Why the person counts as away, as the person reads it (person_away's result)."""
    from . import i18n
    return i18n.t("away.locked") if away.get("locked") else i18n.t("away.idle", minutes=away.get("minutes", 0))


def away_refusal(away):
    """Why a harness's question tool (AskUserQuestion) is refused while the person is away (relic_hook)."""
    from . import i18n
    return i18n.t("away.ask_tool", why=away_why(away))


def away_go_on(away):
    """Why a turn that would end on a question to the person goes on while the person is away (relic_hook, Stop)."""
    from . import i18n
    return i18n.t("away.stop", why=away_why(away))


def away_note(away):
    """What a member is told while the person is away from the computer (Store.person_away): a woken turn, a
    keep-going notice, the organization context. "" while the person is around."""
    if not away:
        return ""
    return (" The person is away from the computer right now (%s): nobody answers questions or approvals until they "
            "are back, so run on your own. Do not ask the person or wait for an approval: decide with your "
            "recommendation and keep going. Only what is kept for the person (spending money, publishing, deleting "
            "the person's data, sign-in credentials) and the hard protections (disk space, real quota) wait: note "
            "those with message to=human and recommend, and go on with the rest. The person reads what you decided "
            "when back." % away_why(away))


def _rollout_limits():
    """The Codex plan's weekly limit from the newest Codex session files' own token_count events:
    {used_percent, resets_at, window_minutes, at}, or {}. Fresher than the Relic App's usage reader whenever the App is
    not reading (on 2026-11-14 its copy was five days old)."""
    root = Path(os.getenv("CODEX_HOME") or Path.home() / ".codex") / "sessions"
    try:
        days = []
        for year in sorted(p for p in root.iterdir() if p.is_dir())[-2:]:
            for month in sorted(p for p in year.iterdir() if p.is_dir())[-2:]:
                days += sorted(p for p in month.iterdir() if p.is_dir())
        files = sorted((f for d in days[-3:] for f in d.glob("rollout-*.jsonl")), key=lambda f: f.stat().st_mtime,
                       reverse=True)[:6]
    except OSError:
        return {}
    best = {}
    for path in files:
        try:
            with open(path, "rb") as handle:
                handle.seek(max(0, path.stat().st_size - 512 * 1024))
                lines = handle.read().decode("utf-8", "replace").splitlines()
        except OSError:
            continue
        for line in reversed(lines):
            if '"rate_limits"' not in line:
                continue
            try:
                record = json.loads(line)
            except ValueError:
                continue
            primary = ((record.get("payload") or {}).get("rate_limits") or {}).get("primary") or {}
            at = epoch(str(record.get("timestamp") or "")[:19] + "Z")
            if primary and at and at > best.get("at", 0):
                best = dict(primary, at=at)
            break
    return best


def codex_limits():
    """The Codex plan's weekly limit, the fresher of the Relic App's usage reader and the newest Codex session files:
    {used_percent, resets_at, at}, or {}."""
    found = []
    try:
        with contextlib.closing(sqlite3.connect(data_home() / "usage.sqlite3", timeout=2)) as db:
            row = db.execute("SELECT value FROM meta WHERE key='codex_limits'").fetchone()
        kept = json.loads(row[0]) if row else {}
        primary = (kept.get("value") or {}).get("primary") or {}
        if primary:
            found.append(dict(primary, at=float(kept.get("at") or 0)))
    except (sqlite3.Error, ValueError, TypeError, AttributeError):
        pass
    found.append(_rollout_limits())
    found = [limits for limits in found if limits]
    return max(found, key=lambda limits: limits.get("at") or 0) if found else {}


def codex_reset():
    """When the Codex plan's weekly limit resets next (epoch seconds); None when unknown or already past."""
    try:
        resets = float(codex_limits().get("resets_at") or 0)
    except (TypeError, ValueError):
        return None
    return resets if resets > time.time() else None


IDLE_AFTER = 600  # seconds without keyboard or mouse input: the person has left the computer
GAMES = ("PBZ", "Seer", "VALORANT", "VALORANT-Win64-Shipping", "Hearthstone", "javaw", "RDR2", "GTA5", "cs2",
         "Overwatch", "League of Legends", "Diablo IV", "Wow", "StarRail", "GenshinImpact", "Cyberpunk2077")
SHELL = ("explorer", "searchhost", "startmenuexperiencehost", "shellexperiencehost")  # the desktop, not a window in use
LOCK_SCREENS = ("lockapp", "logonui")
LOCKED_AFTER = 60  # no window in front and no input for this long: the screen is locked


def _foreground():
    """The window in front: (its process name without .exe, whether it fills its monitor without a title bar (a game,
    a full-screen video), whether the screen is locked). Windows only."""
    import ctypes
    from ctypes import wintypes
    user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
    user32.MonitorFromWindow.restype = wintypes.HMONITOR
    user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.c_void_p]
    user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.GetWindowLongW.restype = ctypes.c_long
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                                    ctypes.POINTER(wintypes.DWORD)]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return None, False, None  # nothing in front: locked (the secure desktop), or a moment between two windows
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    name = None
    handle = kernel32.OpenProcess(0x1000, False, pid.value)  # PROCESS_QUERY_LIMITED_INFORMATION
    if handle:
        try:
            size = wintypes.DWORD(1024)
            path = ctypes.create_unicode_buffer(size.value)
            if kernel32.QueryFullProcessImageNameW(handle, 0, path, ctypes.byref(size)):
                name = os.path.splitext(os.path.basename(path.value))[0]
        finally:
            kernel32.CloseHandle(handle)
    lowered = (name or "").lower()
    if lowered in LOCK_SCREENS:
        return name, False, True
    full = False
    rect = wintypes.RECT()
    if lowered not in SHELL and user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        class MONITORINFO(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                        ("dwFlags", wintypes.DWORD)]

        monitor = user32.MonitorFromWindow(hwnd, 2)  # MONITOR_DEFAULTTONEAREST
        info = MONITORINFO(ctypes.sizeof(MONITORINFO))
        if monitor and user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
            m = info.rcMonitor
            covers = rect.left <= m.left and rect.top <= m.top and rect.right >= m.right and rect.bottom >= m.bottom
            caption = 0x00C00000  # WS_CAPTION: a maximized window keeps it, a game or a full-screen video does not
            full = covers and (user32.GetWindowLongW(hwnd, -16) & caption) != caption
    return name, full, False


def presence():
    """Whether the person is at this computer, from the keyboard and mouse and the window in front (the person,
    2026-11-15: 看鼠标、前台): {idle_seconds, foreground, fullscreen, locked, game, at_computer}. A locked screen is
    away at once; a game or a full-screen window in front counts as at the computer whatever the input. Windows only;
    elsewhere unknown (at_computer None). RELIC_PRESENCE=here|away sets it (the test suite, a check by hand)."""
    forced = os.getenv("RELIC_PRESENCE", "").strip().lower()
    if forced in ("here", "away"):
        return {"idle_seconds": 0.0 if forced == "here" else float(IDLE_AFTER), "foreground": None,
                "fullscreen": False, "locked": False, "game": None, "at_computer": forced == "here"}
    unknown = {"idle_seconds": None, "foreground": None, "fullscreen": False, "locked": False, "game": None,
               "at_computer": None}
    if sys.platform != "win32":
        return unknown
    import ctypes

    class LASTINPUTINFO(ctypes.Structure):
        _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]

    info = LASTINPUTINFO(ctypes.sizeof(LASTINPUTINFO), 0)
    try:
        if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
            return unknown  # no interactive desktop here (a service, another window station)
        idle = max(0, (ctypes.windll.kernel32.GetTickCount() - info.dwTime) & 0xFFFFFFFF) / 1000.0
        name, full, locked = _foreground()
    except (OSError, AttributeError, ValueError):
        return unknown
    if locked is None:  # nothing in front: locked when no input for a minute too, not a switch between windows
        locked = idle >= LOCKED_AFTER
    game = name if name in GAMES else None
    return {"idle_seconds": idle, "foreground": name, "fullscreen": full, "locked": locked, "game": game,
            "at_computer": not locked and (idle < IDLE_AFTER or bool(game) or full)}


def pause_end(until, now_ts):
    """When a pause ends: until is an ISO time (2026-11-16T15:13:00Z), epoch seconds, a number of minutes ("90m"),
    hours ("6h"), "quota:codex" (once the Codex weekly limit has really reset: checked from then on) or "idle" (once
    the person has left the computer and no game runs: checked every 5 minutes); None gives PAUSE_DEFAULT, a review,
    not an end. Never more than a week away."""
    end = None
    if isinstance(until, (int, float)):
        end = float(until)
    elif isinstance(until, str) and until.strip():
        text = until.strip()
        if text == "quota:codex":
            end = codex_reset() or now_ts + 6 * 3600
        elif text == "idle":
            end = now_ts + 300
        elif re.fullmatch(r"\d+(\.\d+)?[mh]", text):
            end = now_ts + float(text[:-1]) * (60 if text.endswith("m") else 3600)
        else:
            end = epoch(text)
            if end is None:
                raise OrgError("until: an ISO time like 2026-11-16T15:13:00Z, minutes like 90m, hours like 6h, "
                               "quota:codex or idle.")
    if end is None:
        end = now_ts + PAUSE_DEFAULT
    return max(now_ts + 60, min(end, now_ts + PAUSE_MAX))


def short_id(prefix):
    return prefix + uuid.uuid4().hex[:6]


def data_home():
    env = os.getenv("RELIC_HOME")
    # One store per machine, shared by every harness (Claude Code, Codex) whose members belong to the org.
    return Path(env) if env else Path.home() / ".relic"


# --------------------------------------------------------------------------
# The person's language: members write task titles, task reports and anything addressed to the person in it.
# --------------------------------------------------------------------------
LANGUAGE_NAMES = {"ar": "Arabic", "cs": "Czech", "da": "Danish", "de": "German", "el": "Greek", "en": "English",
                  "es": "Spanish", "fa": "Persian", "fi": "Finnish", "fr": "French", "he": "Hebrew", "hi": "Hindi",
                  "hu": "Hungarian", "id": "Indonesian", "it": "Italian", "ja": "Japanese", "ko": "Korean",
                  "ms": "Malay", "nb": "Norwegian", "nl": "Dutch", "no": "Norwegian", "pl": "Polish",
                  "pt": "Portuguese", "ro": "Romanian", "ru": "Russian", "sv": "Swedish", "th": "Thai",
                  "tr": "Turkish", "uk": "Ukrainian", "vi": "Vietnamese", "zh": "Chinese"}
LANGUAGE_TAG = re.compile(r"[a-z]{2,3}(-[a-z0-9]{1,8})*", re.I)


def _language_tag(value):
    """value as a language tag in its usual spelling ("zh_cn.UTF-8" -> "zh-CN"), or None when it is not one."""
    text = str(value or "").strip().split(".")[0].split("@")[0].replace("_", "-")
    if len(text) > 35 or not LANGUAGE_TAG.fullmatch(text):
        return None  # "", "C", "POSIX", "Chinese (Simplified)_China" ...
    head, *rest = text.split("-")
    return "-".join([head.lower()] + [p.upper() if len(p) == 2 and p.isalpha() else
                                      p.title() if len(p) == 4 and p.isalpha() else p.lower() for p in rest])


def _windows_language(langid):
    """A Windows LANGID (GetUserDefaultUILanguage) as a tag: 0x0804 -> zh-CN, 0x0404 -> zh-TW, 0x0409 -> en-US. An
    unknown variant of a language counts as that language's main variant; None when the language is unknown."""
    import locale
    # Python 3.13 changed the neutral Chinese mapping from zh_CHS to zh.
    # Preserve the script encoded by these Windows LANGIDs on every Python.
    if langid in (0x0004, 0x7C04):
        return {0x0004: "zh-Hans", 0x7C04: "zh-Hant"}[langid]
    table = getattr(locale, "windows_locale", {})
    name = table.get(langid) or table.get((langid & 0x3FF) | 0x400)
    return _language_tag({"zh_CHS": "zh-Hans", "zh_CHT": "zh-Hant"}.get(name, name))


def _system_language():
    """The language of the system's user interface, en-US when it cannot be told."""
    if os.name == "nt":
        try:
            import ctypes
            tag = _windows_language(ctypes.windll.kernel32.GetUserDefaultUILanguage())
        except Exception:
            tag = None
        if tag:
            return tag
    if sys.platform == "darwin":
        from .platform_support import preferred_language
        tag = _language_tag(preferred_language())
        if tag:
            return tag
    names = [os.environ.get(var) for var in ("LC_ALL", "LC_MESSAGES", "LANG")]
    try:
        import locale
        names.append(locale.getlocale()[0])
    except Exception:
        pass
    return next((tag for tag in map(_language_tag, names) if tag), "en-US")


def person_language():
    """The language the person reads, as a tag such as "zh-CN": RELIC_LANG; else the language chosen in the Relic App
    ("lang" in ~/.relic/app/prefs.json; empty there means the system's); else the system's user interface language."""
    tag = _language_tag(os.getenv("RELIC_LANG"))
    if tag:
        return tag
    prefs = None
    for attempt in range(3):
        try:
            prefs = json.loads((data_home() / "app" / "prefs.json").read_text(encoding="utf-8"))
            break
        except PermissionError:  # Windows: the App is replacing the file this instant
            time.sleep(0.05)
        except (OSError, ValueError):  # no App settings yet (the usual case), or a file being written
            break
    return (_language_tag(prefs.get("lang")) if isinstance(prefs, dict) else None) or _system_language()


def language_name(tag=None):
    """A language as members read it, e.g. "Simplified Chinese (zh-CN)"; without a tag, the person's language."""
    tag = person_language() if tag is None else (_language_tag(tag) or str(tag))
    parts = tag.lower().split("-")
    name = LANGUAGE_NAMES.get(parts[0])
    if parts[0] == "zh":
        traditional = "hant" in parts or ("hans" not in parts and bool({"tw", "hk", "mo"} & set(parts)))
        simplified = "hans" in parts or bool({"cn", "sg", "my"} & set(parts))
        name = "Traditional Chinese" if traditional else "Simplified Chinese" if simplified else name
    return "%s (%s)" % (name, tag) if name else tag


# A task marked done carries a short report the person reads: what it achieved and how it turned out.
REPORT_MAX = 1000


def task_report(value):
    """The report given with a task update, stripped ("" when there is none)."""
    if value is None:
        return ""
    if not isinstance(value, str):
        raise OrgError("report is text: a short Markdown report of at most %d characters." % REPORT_MAX)
    value = value.strip()
    if len(value) > REPORT_MAX:
        raise OrgError("A task report is at most %d characters; this one has %d. Keep to what the task achieved and "
                       "how it turned out." % (REPORT_MAX, len(value)))
    return value


# A task can name the background job it waits on (a controller, an experiment, a build): a process on this computer.
# research-head, 2026-11-16 (科研部): keep-going told them three times that nobody worked while the Glaze S model and its
# controller ran for hours; 需要区分「席位会话空闲」与「受控后台作业在运行」，保留作业失败/退出后的接续唤醒. While the job
# runs, keep-going counts its organization as working (wake.drive_check); once it exits, the next notice says so.
def attach_job(task, value, member):
    """work op=task job=<pid>: record the process the task waits on, with its start time (so a later process with the
    same id is not taken for it); job=0 detaches it. Returns the job, or None when detached."""
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        raise OrgError("job: the process id of a background job running on this computer, or 0 to detach it.")
    try:
        pid = int(value)
    except ValueError:
        raise OrgError("job: the process id of a background job running on this computer, or 0 to detach it.")
    if pid <= 0:
        task.pop("job", None)
        return None
    if task["status"] in ("done", "dropped"):
        raise OrgError("A background job belongs to an unfinished task.")
    from .runner import process_start
    alive, started = process_start(pid)
    if not alive:
        raise OrgError("No process %d runs on this computer: attach a job while it runs." % pid)
    task["job"] = {"pid": pid, "started": started, "by": member, "at": now()}
    return task["job"]


def report_needed():
    """What to write when a task becomes done (the person's language named)."""
    return ("a report: a short report of what the task achieved and how it turned out (Markdown, at most %d "
            "characters), written in %s, the language the person reads" % (REPORT_MAX, language_name()))


def short_tool(tool):
    return tool.rsplit("__", 1)[-1] if tool.startswith("mcp__") else tool


def activity_kind(tool):
    """What a tool call counts as in the activity record: edit (a file change), run (a shell command) or other."""
    return "edit" if short_tool(tool) in EDIT_TOOLS else ("run" if tool == "Bash" else "other")


RELIC_TOOLS = {"create", "join", "status", "message", "inbox", "work", "episode", "protocol", "review", "trajectory", "panel",
               "group", "slack", "research"}  # every tool of relic_core/api.py (tests/test_protocol_bugs.py checks it)
# Chat members (relic_core/chat.py) discuss but have no files or commands: a ChatGPT chat ("chatgpt:<chat id>") and a
# Claude chat of the Claude desktop app ("claude-chat:<name>").
CHAT_HARNESSES = ("chatgpt", "claude-chat")
HARNESSES = ("claude-code", "codex", "antigravity") + CHAT_HARNESSES


def is_relic_tool(tool):
    # Claude Code names plugin tools mcp__plugin_relic_org__<tool>, Codex mcp__relic_org__<tool>.
    return tool.startswith("mcp__") and "relic_org__" in tool and short_tool(tool) in RELIC_TOOLS


# The names a rule's tool patterns can meet Relic's own tools by: Claude Code's mcp__plugin_relic_org__<tool>, Codex's
# mcp__relic_org__<tool> and the short name (_tool_matches tries it too). The hook never runs a rule on them
# (Store.gate) and does not count their calls as activity (Store.record_activity).
RELIC_TOOL_NAMES = tuple(name for tool in sorted(RELIC_TOOLS)
                         for name in ("mcp__plugin_relic_org__" + tool, "mcp__relic_org__" + tool, tool))
# Calls the hook does judge, as the harnesses name them, and tools of other MCP servers.
GATED_TOOLS = ("Bash", "PowerShell", "Edit", "Write", "MultiEdit", "NotebookEdit", "Read", "Glob", "Grep", "LS",
               "WebFetch", "WebSearch", "Task", "Agent", "TodoWrite", "SendMessage", "Skill", "exec_command", "shell",
               "apply_patch", "mcp__x__y", "mcp__plugin_x_y__z")


def relic_only(pattern):
    """Whether a tool name pattern names Relic's own tools and nothing else: a rule on it would never run, and a
    prerequisite on it (require_before) could never be met. Relic's tool names themselves count ("message" is
    Relic's message tool; another server's tool of that name is named in full, mcp__<server>__message), and so does a
    wildcard that only meets them; one that also matches names around them ("*message*") does not."""
    if not isinstance(pattern, str):
        return False

    def hits(names):
        return any(fnmatch.fnmatchcase(name, pattern) for name in names)

    if hits(name for tool in GATED_TOOLS for name in (tool, short_tool(tool))):
        return False
    if "relic_org" in pattern or pattern in RELIC_TOOL_NAMES:
        return True
    if not hits(RELIC_TOOL_NAMES):
        return False
    around = [name for tool in RELIC_TOOLS for name in ("x%sx" % tool, "x" + tool, tool + "x", "mcp__other__%sx" % tool)]
    return not hits(name for near in around for name in (near, short_tool(near)))


def harness_of(actor):
    """Actors carry their harness as a prefix ("codex:<session>", "kimi:<session>" for a harness the Relic App runs
    through ACP); unprefixed actors are Claude Code."""
    head, sep, _ = (actor or "").partition(":")
    return head if sep and re.fullmatch(r"[a-z][a-z0-9-]*", head) else "claude-code"


# --------------------------------------------------------------------------
# One tool vocabulary across harnesses. Rules are written once (Bash, Edit, Write, Read ...) and
# hold for every member: Codex shell calls arrive as Bash or exec_command, Codex file edits as
# apply_patch with the patch text in command. Claude Code on Windows runs commands with its PowerShell tool too
# ({command, ...} like Bash): it counts as Bash, or a rule on Bash would not see a command run there (2026-12-20).
# --------------------------------------------------------------------------
SHELL_TOOLS = {"Bash", "PowerShell", "exec_command", "shell", "local_shell", "container.exec", "unified_exec"}
# [OrgBench integration] Tools of another MCP server that stand for a shell command or a file write, named by the host
# that starts the members: RELIC_TOOL_ALIASES = {"mcp__env__run": ["Bash", "command"], "mcp__env__write_file":
# ["Write", "path"]} (tool -> Relic tool, the input field holding the command or the path). Rules written for Bash or
# Write then cover them, and rules naming the original tool still match (ALIAS_NAMES).
try:
    ORGBENCH_ALIASES = {k: (str(v[0]), str(v[1])) for k, v in json.loads(os.environ.get("RELIC_TOOL_ALIASES") or "{}").items()}
except (ValueError, TypeError, AttributeError, IndexError, KeyError):
    ORGBENCH_ALIASES = {}
ALIAS_NAMES = {}


def no_member_checks(rules):
    """[OrgBench integration] RELIC_MEMBER_CHECKS=0: a member's protocol cannot carry a check rule (without
    RELIC_CHECK_SANDBOX its program runs on the host, outside the task's container). Rules the person issues are not
    affected."""
    if os.environ.get("RELIC_MEMBER_CHECKS") == "0" and any(
            isinstance(rule, dict) and rule.get("effect") == "check" for rule in (rules or [])):
        raise OrgError("Check rules are turned off in this organization; use deny, require_review or require_before.")
for _src, (_dst, _field) in ORGBENCH_ALIASES.items():
    ALIAS_NAMES.setdefault(_dst, set()).update({_src, _src.rsplit("__", 1)[-1] if _src.startswith("mcp__") else _src})
PATCH_HEADERS = ("*** Add File: ", "*** Update File: ", "*** Delete File: ", "*** Move to: ")


def patch_paths(patch):
    return [path_rules.path_text(line.split(": ", 1)[1].strip()) for line in str(patch).splitlines()
            if line.startswith(PATCH_HEADERS)]


def normalize(tool, tool_input):
    """Map a harness-specific tool call to the shared vocabulary: (tool, input)."""
    tool_input = tool_input if isinstance(tool_input, dict) else {"value": tool_input}
    if tool in ORGBENCH_ALIASES:  # [OrgBench integration] see ORGBENCH_ALIASES
        relic, field = ORGBENCH_ALIASES[tool]
        key = "command" if relic == "Bash" else "file_path"
        return relic, dict(tool_input, **{key: str(tool_input.get(field) or "")})
    if tool in SHELL_TOOLS:
        cmd = tool_input.get("command", tool_input.get("cmd", ""))
        if isinstance(cmd, list):
            cmd = " ".join(str(c) for c in cmd)
        return "Bash", dict(tool_input, command=str(cmd))
    if tool == "apply_patch":
        patch = tool_input.get("command", tool_input.get("input", tool_input.get("patch", "")))
        if isinstance(patch, list):
            patch = "\n".join(str(c) for c in patch)
        paths = patch_paths(patch)
        out = dict(tool_input, command=str(patch), paths=paths)
        if paths:
            out["file_path"] = paths[0]
        return "Edit", out
    return tool, tool_input


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def snippet(text, width=60):
    """The start of a message on one line, at most `width` characters (names the thread a reply belongs to)."""
    flat = " ".join(str(text or "").split())
    return flat if len(flat) <= width else flat[:width - 3].rstrip() + "..."


# --------------------------------------------------------------------------
# Strong protocol rules: a small, bounded rule language bound to PreToolUse. A check rule runs a judgment program the
# members wrote (relic_core/checker.py) on the calls it covers; its code, examples and on_error come with it, and the
# store records the code's sha256 when the protocol is proposed (Store.prepare_rules).
# --------------------------------------------------------------------------
CHECK_FIELDS = ("code", "examples", "on_error", "code_sha256")
RULE_FIELDS = {"effect", "tools", "input_contains", "path_glob", "members", "roles",
               "except_members", "except_roles", "before", "reason"} | set(CHECK_FIELDS)
EFFECTS = ("deny", "require_review", "require_before", "check")
# A rule on Reply judges the reply that ends a member's turn, the text the person reads, not a tool call: the Stop
# hook runs it (Store.check_reply) with the call {"tool": "Reply", "input": {"text": <the reply>}}. It is check or deny.
REPLY = "Reply"
SUMMARY_MAX = 2000  # characters of a protocol's note for the person
# A strong rule stops one call, never the work (the person, 2026-11-12: many times the work must not be blocked dead by
# a rule; they are not at the computer all the time). What a blocked member reads after the rules' reasons, and in its
# context wherever strong rules on tool calls are in effect.
WAY_PAST = ("A strong rule stops one call, never the work. A call a rule sends to review: Relic has asked the members "
            "who can approve it (their auto-wake brings them), and you make the same call again once it is approved; "
            "meanwhile go on with the rest of the work. A call a rule denies: do it another way, or go on with the "
            "rest. Do not stop and wait for the person because a rule blocked you.")
# A rule that denies a call (deny, require_before, a check program's deny) is a hard protection: nobody lets that call
# through, its own member included; a call sent to review needs a member with the right to approve it, never the
# blocked member itself (chief, 2026-11-14: no self-approval past a real protection).
DENIED = ("A rule that denies a call stops that one call, never the work: do it another way, or go on with the rest. Do "
          "not stop and wait for the person because a rule blocked you.")
# A rule whose tools are Relic's own would look complete and never run (Store.gate leaves Relic's tools alone).
RELIC_TOOLS_REFUSED = ("tools %s name Relic's own tools. Relic never runs a rule on its own tools, so this rule would "
                       "look complete and never stop a call. Name the tools whose calls it judges (Bash, Edit, Write, "
                       "Read, ...); how members use Relic itself belongs in a weak protocol.")


def way_past(rid, reviewers):
    return ("Review request %s is open; Relic asked %s to review it. Make the same call again once it is approved; "
            "go on with the rest of the work meanwhile. Do not stop and wait for the person because a rule blocked "
            "you." % (rid, ", ".join(reviewers) if reviewers else "the members who can approve it"))
# Chinese characters: CJK Unified Ideographs, Extension A and the Compatibility Ideographs
CHINESE = re.compile("[%s-%s%s-%s%s-%s]" % tuple(map(chr, (0x3400, 0x4DBF, 0x4E00, 0x9FFF, 0xF900, 0xFAFF))))
_ANY_TOOL = ("a", "Zq", "mcp__x__y", "relic_probe_tool")  # names no tool has: a pattern matching them all matches any tool


def has_check(protocol):
    """Whether a protocol has a check rule (a judgment program of its own)."""
    return any(isinstance(r, dict) and r.get("effect") == "check" for r in (protocol or {}).get("rules") or [])


def _validate_check(rule):
    """The shape of a check rule; its code loads and its examples run in Store.prepare_rules."""
    if not isinstance(rule.get("code"), str) or not rule["code"].strip():
        raise OrgError("A check rule needs code: Python (standard library only) that defines check(call) and returns "
                       "{\"decision\": \"allow\" | \"deny\" | \"review\", \"reason\": \"...\"}.")
    if rule.get("on_error", "allow") not in checker.ON_ERROR:
        if alpha.on():
            raise OrgError("on_error must be allow or deny. With deny the protocol strength determines blocking.")
        raise OrgError("on_error is allow (the default: the call goes through when the program fails) or deny.")
    low, high = checker.EXAMPLES
    examples = rule.get("examples")
    if not isinstance(examples, list) or not low <= len(examples) <= high:
        raise OrgError("A check rule needs %d to %d examples, [{\"call\": {\"tool\": ..., \"input\": {...}}, \"expect\": "
                       "\"allow\" | \"deny\" | \"review\"}]: calls the rule covers and what its program must answer "
                       "for each, at least one allow and one deny or review." % (low, high))
    for n, example in enumerate(examples, 1):
        if not isinstance(example, dict) or set(example) - {"call", "expect", "note"}:
            raise OrgError("Example %d: an example is {\"call\": {...}, \"expect\": ..., \"note\"?}." % n)
        call = example.get("call")
        if not isinstance(call, dict) or not isinstance(call.get("tool"), str) or not call["tool"].strip():
            raise OrgError("Example %d needs call.tool (and usually call.input), like the calls the rule covers." % n)
        if not isinstance(call.get("input", {}), dict) or not isinstance(call.get("recent", []), list):
            raise OrgError("Example %d: call.input is an object (the tool's input) and call.recent a list." % n)
        if example.get("expect") not in checker.DECISIONS:
            raise OrgError("Example %d: expect is allow, deny or review." % n)
    expected = {example["expect"] for example in examples}
    if "allow" not in expected or not expected & {"deny", "review"}:
        raise OrgError("A check rule's examples need at least one call its program allows and one it denies or sends "
                       "for review.")


def person_summary(value):
    """A protocol's summary_for_person (needed with a check rule): the note copied to the person when the protocol
    takes effect, in the person's language; a person who reads Chinese gets Chinese."""
    tag = person_language()
    if not isinstance(value, str) or not value.strip():
        if alpha.on():
            raise OrgError("Include summary_for_person in %s, describing the purpose and what the program judges."
                           % language_name(tag))
        raise OrgError("A protocol with a check rule needs summary_for_person: a short note for the person, written in "
                       "%s, on what the protocol is for, what its check program judges and when it blocks a call. It "
                       "is copied to the person when the protocol takes effect." % language_name(tag))
    value = value.strip()
    if len(value) > SUMMARY_MAX:
        raise OrgError("summary_for_person has %d characters; keep it under %d." % (len(value), SUMMARY_MAX))
    if tag.lower().split("-")[0] == "zh" and not CHINESE.search(value):
        raise OrgError("summary_for_person is for the person, who reads %s: write it in that language (this one has "
                       "no Chinese characters)." % language_name(tag))
    return value


def validate_rules(rules):
    if not isinstance(rules, list) or not rules:
        if alpha.on():
            raise OrgError("Every protocol needs at least one rule.")
        raise OrgError("A strong protocol needs at least one rule. Prose alone belongs in a weak protocol.")
    for rule in rules:
        if not isinstance(rule, dict) or set(rule) - RULE_FIELDS:
            raise OrgError("Unknown rule field. Allowed: " + ", ".join(sorted(RULE_FIELDS - {"code_sha256"})))
        if rule.get("effect") not in EFFECTS:
            raise OrgError("Rule effect must be deny, require_review, require_before or check.")
        if alpha.on():  # [Alpha rules] validate everything used to match or explain a call
            if "reason" in rule and not isinstance(rule["reason"], str):
                raise OrgError("reason must be a string.")
            if "before" in rule:
                before = rule["before"]
                if (rule["effect"] != "require_before" or not isinstance(before, dict)
                        or set(before) - {"tools", "input_contains"} or not before.get("tools")):
                    raise OrgError("Only require_before takes before (tools and optional input_contains).")
                for key, items in before.items():
                    if not isinstance(items, list) or not all(isinstance(v, str) and v.strip() for v in items):
                        raise OrgError("before." + key + " must be a list of nonempty strings.")
        tools = rule.get("tools")
        if not isinstance(tools, list) or not tools or not all(isinstance(t, str) and t for t in tools):
            raise OrgError("Each rule needs tool name patterns, e.g. [\"Bash\"] or [\"Edit\", \"Write\"].")
        named = [t for t in tools if is_relic_tool(t) or relic_only(t)]
        if named:
            raise OrgError(RELIC_TOOLS_REFUSED % ", ".join(named))
        if REPLY in tools:
            if tools != [REPLY]:
                raise OrgError("A rule on Reply judges the reply that ends a member's turn and names no other tool: "
                               "tools [\"Reply\"].")
            if rule["effect"] not in ("check", "deny"):
                raise OrgError("A rule on Reply is check or deny: a reply has no reviewer, and nothing comes after it.")
            if "path_glob" in rule:
                raise OrgError("A reply has no file path: narrow a rule on Reply with input_contains, not path_glob.")
        if rule["effect"] == "check" and any(all(fnmatch.fnmatchcase(n, t) for n in _ANY_TOOL) for t in tools):
            raise OrgError("A check rule runs its program on the calls it covers, so it names their tools, e.g. "
                           "[\"Bash\"] or [\"Edit\", \"Write\"]; it cannot cover every tool.")
        broad = all(t in ("*", "**") for t in tools)
        if broad and not (rule.get("input_contains") or rule.get("path_glob")):
            # Bounded binding: no universal veto over every action.
            raise OrgError("A rule matching every tool must be narrowed by input_contains or path_glob.")
        for key in ("input_contains", "members", "roles", "except_members", "except_roles"):
            if key in rule and (not isinstance(rule[key], list) or not all(isinstance(x, str) and x for x in rule[key])):
                raise OrgError(key + " must be a list of strings.")
        if "path_glob" in rule and not isinstance(rule["path_glob"], str):
            raise OrgError("path_glob must be a string.")
        if rule["effect"] == "require_before":
            before = rule.get("before")
            if not isinstance(before, dict) or not before.get("tools"):
                raise OrgError("require_before needs before: {tools: [...], input_contains?: [...]}.")
            if not isinstance(before["tools"], list) or not all(isinstance(t, str) and t for t in before["tools"]):
                raise OrgError("before.tools must be a list of tool name patterns, e.g. [\"Bash\"].")
            named = [t for t in before["tools"] if is_relic_tool(t) or relic_only(t)]
            if named:
                raise OrgError("before.tools %s name Relic's own tools. Relic does not count their calls, so a member "
                               "could never meet this requirement and every call the rule covers would be blocked. "
                               "Name a tool whose calls count, e.g. [\"Bash\"] with input_contains [\"pytest\"]."
                               % ", ".join(named))
        if rule["effect"] == "check":
            _validate_check(rule)
            if tools == [REPLY] and any(example["expect"] == "review" for example in rule["examples"]):
                raise OrgError("A program on Reply answers allow or deny: a reply has no reviewer.")
        elif any(key in rule for key in CHECK_FIELDS):
            raise OrgError("code, examples and on_error belong to rules with effect check.")


# A harness's own name for a shell or a patch tool is another name of the shared one (normalize): a rule written with
# PowerShell, exec_command or apply_patch holds for every member's shell commands or file changes, as Bash or Edit do,
# and does not stop applying because the call it names arrives as Bash or Edit.
TOOL_ALIASES = {"Bash": frozenset(SHELL_TOOLS), "Edit": frozenset({"apply_patch"})}


def _tool_matches(patterns, tool):
    names = {tool, short_tool(tool)} | TOOL_ALIASES.get(tool, frozenset()) | ALIAS_NAMES.get(tool, set())
    return any(fnmatch.fnmatchcase(n, p) for n in names for p in patterns)


def _contains(needles, tool_input):
    if alpha.on():  # [Alpha rules]
        values = list(alpha.values(tool_input))
        return all(any(n.casefold() in v for v in values) for n in needles)
    body = canonical(tool_input).casefold()
    return all(n.casefold() in body for n in needles)


def _paths_of(tool_input):
    if isinstance(tool_input.get("paths"), list) and tool_input["paths"]:
        return [path_rules.path_text(p) for p in tool_input["paths"] if isinstance(p, str) and p]
    for key in ("file_path", "notebook_path", "path"):
        if isinstance(tool_input.get(key), str):
            return [path_rules.path_text(tool_input[key])]
    return []


def _path_of(tool_input):
    paths = _paths_of(tool_input)
    return paths[0] if paths else None


def rule_applies(rule, member, role, tool, tool_input, cwd=None):
    if rule.get("members") and member not in rule["members"]:
        return False
    if rule.get("roles") and role not in rule["roles"]:
        return False
    if member in rule.get("except_members", []) or (role and role in rule.get("except_roles", [])):
        return False
    if not _tool_matches(rule["tools"], tool):
        return False
    if rule.get("input_contains") and not _contains(rule["input_contains"], tool_input):
        return False
    if rule.get("path_glob"):
        if not any(path_rules.matches(p, rule["path_glob"], cwd) for p in _paths_of(tool_input)):
            return False
    return True


def example_in_scope(rule, call):
    """Whether a check rule covers an example's call (tool and input in the shared vocabulary). Who the rule applies to
    counts only when the example names the member or the role."""
    probe = dict(rule)
    for given, keys in ((call.get("member"), ("members", "except_members")), (call.get("role"), ("roles", "except_roles"))):
        if not given:
            for key in keys:
                probe.pop(key, None)
    return rule_applies(probe, call.get("member") or "", call.get("role") or "", call["tool"], call["input"])


def scope_text(rule):
    """The calls a rule covers, in a few words: "Bash containing git push", "Edit/Write on src/api/*"."""
    what = "/".join(rule.get("tools") or [])
    if rule.get("path_glob"):
        what += " on " + rule["path_glob"]
    if rule.get("input_contains"):
        what += " containing " + ", ".join(rule["input_contains"])
    if rule.get("roles") or rule.get("members"):
        what += " by " + "/".join((rule.get("roles") or []) + (rule.get("members") or []))
    if rule.get("except_roles") or rule.get("except_members"):
        what += " except " + "/".join((rule.get("except_roles") or []) + (rule.get("except_members") or []))
    return what


# --------------------------------------------------------------------------
class Store:
    def __init__(self, path=None):
        self.path = Path(path) if path else data_home() / "relic.sqlite3"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.db() as db:
            db.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS orgs(id TEXT PRIMARY KEY, body TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS actors(actor TEXT PRIMARY KEY, org_id TEXT, member TEXT, bound_at TEXT);
                CREATE TABLE IF NOT EXISTS messages(id INTEGER PRIMARY KEY AUTOINCREMENT, org_id TEXT, sender TEXT,
                    recipients TEXT, body TEXT, episode_id TEXT, at TEXT);
                CREATE TABLE IF NOT EXISTS reads(org_id TEXT, message_id INTEGER, member TEXT, at TEXT,
                    PRIMARY KEY(org_id, message_id, member));
                CREATE TABLE IF NOT EXISTS activity(id INTEGER PRIMARY KEY AUTOINCREMENT, org_id TEXT, member TEXT,
                    tool TEXT, kind TEXT, summary TEXT, failed INTEGER, at REAL);
                CREATE TABLE IF NOT EXISTS events(seq INTEGER PRIMARY KEY AUTOINCREMENT, org_id TEXT, member TEXT,
                    kind TEXT, body TEXT, at TEXT);
                CREATE TABLE IF NOT EXISTS seats(actor TEXT, org_id TEXT, member TEXT, bound_at TEXT,
                    PRIMARY KEY(actor, org_id));
                CREATE TABLE IF NOT EXISTS focus(actor TEXT PRIMARY KEY, org_id TEXT, at TEXT);
                CREATE TABLE IF NOT EXISTS check_counts(org_id TEXT, protocol_id TEXT, outcome TEXT, n INTEGER,
                    last_at REAL, PRIMARY KEY(org_id, protocol_id, outcome));
                CREATE TABLE IF NOT EXISTS check_alerts(org_id TEXT, protocol_id TEXT, kind TEXT, at REAL,
                    PRIMARY KEY(org_id, protocol_id, kind));
                CREATE TABLE IF NOT EXISTS cc(id INTEGER PRIMARY KEY AUTOINCREMENT, org_id TEXT, protocol_id TEXT,
                    body TEXT, at TEXT, read_at TEXT);
                CREATE TABLE IF NOT EXISTS drive(org_id TEXT PRIMARY KEY, next_check REAL);
                CREATE TABLE IF NOT EXISTS drive_wake(id INTEGER PRIMARY KEY, due REAL);
                CREATE TABLE IF NOT EXISTS timers(kind TEXT, key TEXT, due REAL, ref TEXT, PRIMARY KEY(kind, key));
                CREATE TABLE IF NOT EXISTS person_words(id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT, harness TEXT,
                    session TEXT, place TEXT, text TEXT);
                CREATE TABLE IF NOT EXISTS turn_notes(id INTEGER PRIMARY KEY AUTOINCREMENT, actor TEXT, at REAL,
                    text TEXT);
                CREATE TABLE IF NOT EXISTS desktop_hosts(carrier TEXT PRIMARY KEY, host TEXT NOT NULL, at REAL NOT NULL);
                CREATE INDEX IF NOT EXISTS activity_by_member ON activity(org_id, member, kind, at);
                CREATE INDEX IF NOT EXISTS events_by_time ON events(org_id, at);
                CREATE INDEX IF NOT EXISTS events_by_kind ON events(org_id, kind, member);
                CREATE INDEX IF NOT EXISTS messages_by_org ON messages(org_id);
            """)
            # The indexes: these three tables only grow, and without them every look at one organization went through
            # all of them (100,000 tool calls, 56,000 events and 15,000 messages after two months). Measure every hot
            # query before changing one: with activity(org_id, member) alone keep-going's look at its seats took five
            # times as long as without any index, and with events(org_id) alone the organization list three times,
            # because SQLite then fetches row by row what the longer index holds itself (test_store_indexes checks the
            # plans).
            # desktop_hosts: the Claude desktop app's own id ("local_...") of a Desktop session that holds a seat, by
            # its session id, as last seen while it ran: the app's session tools name a session by it, and a seat's
            # session that is not running is started by it (claude_desktop.relay_text), whatever it is titled.
            # turn_notes: what a session is told after its next tool call (Store.take_turn_notes): a call that ran
            # without a check because the check program failed and its rule lets calls through then (on_error allow).
            # timers: when a pause a member set ends (wake: an organization's auto-wake, seat: one seat's, drive:
            # keep-going) and when a question to the person runs out (ask): fire_timers acts on the due ones.
            # person_words: what the person typed into a session (the UserPromptSubmit hook), secrets masked, so that
            # members read it themselves instead of asking each other for the person's exact words.
            # drive: the organizations with keep-going on and when wake.drive_check looks at each next (epoch seconds);
            # the setting itself (goal, driver, notices sent) is the organization's "drive". A row is all that every
            # dispatch has to read to know whether any check is due. drive_wake: when the one delayed background check
            # (wake.schedule_drive) is due, so that processes running checks together schedule one, not one each.
            # check_counts: how often each protocol's check programs allowed, denied, sent for review or failed
            # ("error:<kind>"), kept by the organization the protocol belongs to; allowed calls are only counted.
            # check_alerts: when a failure of each kind was last announced (once a day per protocol and kind).
            # cc: protocols with a check rule copied to the person when they took effect (the Relic App's Copies).
            # A session holds one seat per organization it belongs to (seats); actors keeps its main seat, the one
            # its Relic calls use when they name no organization. Bindings written before seats existed, or by an older
            # plugin that knows only actors, are seats too.
            db.execute("INSERT OR IGNORE INTO seats SELECT actor, org_id, member, bound_at FROM actors")
            # A timers table written before timers named their record gets the column; its rows name none, so the
            # pause or question they belong to is handled again by the scan (old pauses) or not at all (questions).
            if "ref" not in {r[1] for r in db.execute("PRAGMA table_info(timers)")}:
                db.execute("ALTER TABLE timers ADD COLUMN ref TEXT")
            # hop: how many automatic wake-ups led to this message (0 = sent outside an automatically started turn)
            if "hop" not in {r[1] for r in db.execute("PRAGMA table_info(messages)")}:
                try:
                    db.execute("ALTER TABLE messages ADD COLUMN hop INTEGER DEFAULT 0")
                except sqlite3.OperationalError:
                    pass  # another process added it a moment ago
            # reply_to: the id of the thread's root message, for a reply inside a thread (NULL for every other message,
            # including the rows older processes keep inserting without this column)
            if "reply_to" not in {r[1] for r in db.execute("PRAGMA table_info(messages)")}:
                try:
                    db.execute("ALTER TABLE messages ADD COLUMN reply_to INTEGER")
                except sqlite3.OperationalError:
                    pass  # another process added it a moment ago
            # Exact path records replace guessing filenames out of the human-readable activity summary. NULL is an
            # older writer; [] means a new writer recorded no known absolute file paths. Old named-column inserts
            # continue working, and summaries keep their existing format for old readers.
            if "paths" not in {r[1] for r in db.execute("PRAGMA table_info(activity)")}:
                try:
                    db.execute("ALTER TABLE activity ADD COLUMN paths TEXT")
                except sqlite3.OperationalError:
                    if "paths" not in {r[1] for r in db.execute("PRAGMA table_info(activity)")}:
                        raise

            if alpha.on():  # [Alpha rules] full matching input, separate from the display summary
                db.execute("CREATE TABLE IF NOT EXISTS activity_input(id INTEGER PRIMARY KEY, body TEXT)")

    @contextlib.contextmanager
    def db(self):
        conn = sqlite3.connect(self.path, timeout=10)
        conn.execute("PRAGMA busy_timeout=10000")
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    # ---------------- organization records ----------------
    def _load(self, db, org_id):
        row = db.execute("SELECT body FROM orgs WHERE id=?", (org_id,)).fetchone()
        if not row:
            raise OrgError("Unknown organization " + str(org_id))
        org = json.loads(row[0])
        if alpha.on():  # [Alpha rules]
            self.validate_book(org)
        return org

    def _save(self, db, org):
        org["revision"] = org.get("revision", 0) + 1
        db.execute("UPDATE orgs SET body=? WHERE id=?", (json.dumps(org, ensure_ascii=False), org["id"]))

    def _event(self, db, org_id, member, kind, body=None):
        db.execute("INSERT INTO events(org_id,member,kind,body,at) VALUES(?,?,?,?,?)",
                   (org_id, member, kind, json.dumps(body or {}, ensure_ascii=False), now()))

    @contextlib.contextmanager
    def change(self, org_id):
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            org = self._load(db, org_id)
            yield org, db
            self._save(db, org)

    def get(self, org_id):
        with self.db() as db:
            return self._load(db, org_id)

    def list_orgs(self):
        with self.db() as db:
            return [json.loads(r[0]) for r in db.execute("SELECT body FROM orgs")]

    # ---------------- a session's seats ----------------
    # A session (actor) can hold a seat in several organizations: the leader of a department also sits in the
    # department above and in the cabinet, a member of a subgroup still sits in its own organization. Its main seat
    # (table actors) is the one its Relic calls use without org; "<actor>#<org id>" names its seat in that
    # organization, which is how a call with org=<an organization it sits in> acts as that seat's member. The
    # organization a session is working for right now (focus) decides which protocols bind its tool calls.
    SCOPED = re.compile(r"^(.+)#(org_[\w-]+)$")

    @classmethod
    def split_actor(cls, actor):
        """(session actor, organization id or None): "<actor>#<org id>" names the session's seat in that organization."""
        found = cls.SCOPED.match(str(actor or ""))
        return (found.group(1), found.group(2)) if found else (actor, None)

    @staticmethod
    def _seat_rows(db, actor):
        """[(organization id, member, main)] of a session's seats, its main seat first."""
        main = db.execute("SELECT org_id, member FROM actors WHERE actor=?", (actor,)).fetchone()
        rows = [(main[0], main[1], True)] if main else []
        for org_id, member in db.execute("SELECT org_id, member FROM seats WHERE actor=? ORDER BY bound_at, org_id",
                                         (actor,)):
            if not main or org_id != main[0]:
                rows.append((org_id, member, False))
        return rows

    def _seats(self, db, actor, load, first=False):
        base, scope = self.split_actor(actor)
        out = []
        for org_id, member, main in self._seat_rows(db, base) if base else []:
            if scope and org_id != scope:
                continue
            try:
                org = load(org_id)
            except OrgError:
                if alpha.on() or os.getenv("RELIC_FAIL_CLOSED") == "1":
                    raise
                continue
            seat = (org.get("members") or {}).get(member)
            # a seat beside the main one counts while the session carries it (an older plugin that knows only
            # actors may have handed the seat to another session without clearing this row)
            if org.get("status") == "active" and seat is not None and (main or seat.get("carrier") == base):
                out.append((org, member, main))
                if first:
                    break
        return out

    def seats_of(self, actor, first=False):
        """[(organization, member, main)]: the seats a session holds in active organizations, its main seat first.
        For "<actor>#<org id>", only its seat there. first: stop at the first one."""
        if not self.split_actor(actor)[0]:
            return []
        with self.db() as db:
            return self._seats(db, actor, lambda org_id: self._load(db, org_id), first)

    def seats_of_all(self, actors):
        """{actor: seats_of(actor)} for several sessions at once: one connection, and each organization read once
        (an organization's own view asks for every member, and they all sit in that organization)."""
        with self.db() as db:
            load = functools.lru_cache(maxsize=None)(lambda org_id: self._load(db, org_id))
            return {actor: self._seats(db, actor, load) for actor in dict.fromkeys(actors)}

    def whoami(self, actor):
        """(organization, member) a call from this actor acts as: the session's main seat ("<actor>#<org id>": its
        seat there); when the main seat is gone, its next seat."""
        if not actor:
            return None, None
        seats = self.seats_of(actor, first=True)
        return (seats[0][0], seats[0][1]) if seats else (None, None)

    def scoped(self, actor, ref):
        """"<actor>#<org id>" when the session holds a seat in the organization ref names (id or exact name)."""
        base, _ = self.split_actor(actor)
        ref = str(ref or "").strip()
        if not base or not ref:
            return None
        for org, member, main in self.seats_of(base):
            if ref in (org["id"], org["name"]):
                return "%s#%s" % (base, org["id"])
        return None

    def set_focus(self, actor, org_id):
        """The session works for org_id now (a turn woken by a message there, or a Relic call with org=<it>)."""
        base, _ = self.split_actor(actor)
        if base and org_id:
            with self.db() as db:
                db.execute("INSERT OR REPLACE INTO focus VALUES(?,?,?)", (base, org_id, now()))

    def clear_focus(self, actor):
        """Back to the main seat (a turn ended: what the person asks in the session is its main organization's work)."""
        base, _ = self.split_actor(actor)
        with self.db() as db:
            db.execute("DELETE FROM focus WHERE actor=?", (base,))

    def focused(self, actor):
        """The actor whose seat the session works in right now: "<actor>#<focus org>" while it works for an
        organization it sits in, else the actor itself (its main seat)."""
        base, scope = self.split_actor(actor)
        if scope or not base:
            return actor
        with self.db() as db:
            row = db.execute("SELECT org_id FROM focus WHERE actor=?", (base,)).fetchone()
            if not row:
                return actor
            held = db.execute("SELECT 1 FROM seats WHERE actor=? AND org_id=? UNION SELECT 1 FROM actors WHERE "
                              "actor=? AND org_id=?", (base, row[0], base, row[0])).fetchone()
        return "%s#%s" % (base, row[0]) if held else actor

    def _bind(self, db, actor, org_id, member, main=False):
        """Seat a session in org_id as member (one seat per organization). It becomes the main seat when asked, when
        the session has none yet, or when its main seat already was in org_id."""
        db.execute("INSERT OR REPLACE INTO seats VALUES(?,?,?,?)", (actor, org_id, member, now()))
        row = db.execute("SELECT org_id FROM actors WHERE actor=?", (actor,)).fetchone()
        if main or not row or row[0] == org_id:
            db.execute("INSERT OR REPLACE INTO actors VALUES(?,?,?,?)", (actor, org_id, member, now()))

    def _unbind(self, db, actor, org_id):
        """Take a session out of its seat in org_id only; when that was its main seat, another of its seats is."""
        db.execute("DELETE FROM seats WHERE actor=? AND org_id=?", (actor, org_id))
        db.execute("DELETE FROM focus WHERE actor=? AND org_id=?", (actor, org_id))
        row = db.execute("SELECT org_id FROM actors WHERE actor=?", (actor,)).fetchone()
        if row and row[0] == org_id:
            db.execute("DELETE FROM actors WHERE actor=?", (actor,))
            other = db.execute("SELECT org_id, member FROM seats WHERE actor=? ORDER BY bound_at, org_id LIMIT 1",
                               (actor,)).fetchone()
            if other:
                db.execute("INSERT INTO actors VALUES(?,?,?,?)", (actor, other[0], other[1], now()))

    @staticmethod
    def _holds(db, actor, org_id):
        return bool(actor) and db.execute("SELECT 1 FROM seats WHERE actor=? AND org_id=? UNION SELECT 1 FROM actors "
                                          "WHERE actor=? AND org_id=?", (actor, org_id, actor, org_id)).fetchone() is not None

    def seat_config(self, org_id, member, org=None):
        """How Relic starts turns of a seat: its own config, else (an ex officio seat, a subgroup seat) the config of
        the seat its session holds elsewhere, its main seat first. An Antigravity conversation that joined by itself
        under a Relic that set nothing (see start_settings) is reached in its app all the same."""
        org = org or self.get(org_id)
        source = self.config_source(org_id, member, org)
        if source:
            return source[0]["members"][source[1]].get("config") or {}
        return carrier_config(((org.get("members") or {}).get(member) or {}).get("carrier"))

    def config_source(self, org_id, member, org=None):
        """(organization, member) of the seat whose config starts this seat's turns (see seat_config): the seat
        itself, or the seat of the same session it inherits from; None when neither has one. A Claude Desktop
        session is addressed by that seat's name, whichever of the session's seats a turn is for."""
        org = org or self.get(org_id)
        seat = (org.get("members") or {}).get(member) or {}
        if seat.get("config"):
            return org, member
        if not seat.get("carrier"):
            return None
        for other, name, main in self.seats_of(seat["carrier"]):
            if other["id"] != org_id and (other["members"].get(name) or {}).get("config"):
                return other, name
        return None

    def seat_keys(self, actor):
        """[(organization id, member)] of every seat a session holds, its main seat first."""
        base, _ = self.split_actor(actor)
        if not base:
            return []
        with self.db() as db:
            return [(o, m) for o, m, _ in self._seat_rows(db, base)]

    def require(self, actor):
        org, member = self.whoami(actor)
        if not org:
            raise OrgError("You are not in a Relic organization yet. Call create or join first.")
        return org, member

    # ---------------- organizations above and below ----------------
    # The person places an organization under another in the Relic App (set_parent). Members of an organization
    # above (at any depth) see one below, write to its members, assign and update its tasks and issue protocols that
    # take effect there directly; a protocol marked downward also binds every organization below its own. Members
    # of an organization below report upward: they write to members of the organizations above, and record their use
    # of a protocol that binds them from above. And they read them (reach_to_read): their documents and a read-only
    # view of each, so what an organization above keeps for the ones below can be a document instead of a protocol.
    @staticmethod
    def _ids_below(orgs, org_id):
        below, todo = [], [org_id]
        while todo:
            current = todo.pop()
            for o in orgs:
                if o.get("parent") == current and o["id"] != org_id and o["id"] not in below:
                    below.append(o["id"])
                    todo.append(o["id"])
        return below

    def ancestors(self, org):
        """The active organizations above org, nearest first (a broken or circular chain ends where it breaks)."""
        chain, seen, current = [], {org["id"]}, org
        while current.get("parent") and current["parent"] not in seen:
            try:
                current = self.get(current["parent"])
            except OrgError:
                break
            if current.get("status") != "active":
                break
            seen.add(current["id"])
            chain.append(current)
        return chain

    def descendants(self, org_id):
        """The active organizations below org_id, at any depth."""
        orgs = [o for o in self.list_orgs() if o.get("status") == "active"]
        below = self._ids_below(orgs, org_id)
        return [o for o in orgs if o["id"] in below]

    def set_parent(self, org_id, parent_id):
        """The person places org_id under parent_id (None: on its own). Only the Relic App calls this."""
        alpha.require_writable()
        if alpha.on():  # [Alpha rules]
            raise OrgError("Hierarchy is disabled in this single-organization experiment.")
        parent_id = parent_id or None
        org = self.get(org_id)
        parent = None
        if parent_id:
            parent = self.get(parent_id)
            if parent_id == org_id or parent_id in self._ids_below(self.list_orgs(), org_id):
                raise OrgError("An organization cannot be placed under itself or under an organization below it.")
            if parent.get("status") != "active":
                raise OrgError("Organization is not active.")
            if kind_of(org) == "formal" and kind_of(parent) == "subgroup":
                raise OrgError("A formal organization cannot be placed under a subgroup.")
        old = org.get("parent")
        if old == parent_id:
            return {"org_id": org_id, "parent": parent_id}
        with self.change(org_id) as (org, db):
            org["parent"] = parent_id
            if parent:
                self._event(db, org_id, HUMAN, "organization.parent_set", {"parent": parent_id, "name": parent["name"]})
                self._event(db, parent_id, HUMAN, "organization.child_added", {"child": org_id, "name": org["name"]})
            else:
                self._event(db, org_id, HUMAN, "organization.parent_removed", {"parent": old})
            if old:
                self._event(db, old, HUMAN, "organization.child_removed", {"child": org_id, "name": org["name"]})
        self.sync_offices(org_id)
        return {"org_id": org_id, "parent": parent_id}

    def _other_seat(self, actor, own, target, up):
        """(organization, member, target, way) for another seat of the session (not own) from which target is
        reached: the nearest organization above target, else, with up, one below it. None when there is none, and
        always for a call already scoped to one seat ("<actor>#<org id>")."""
        base, scope = self.split_actor(actor)
        if scope or not base:
            return None
        seats = {o["id"]: (o, m) for o, m, _ in self.seats_of(base) if o["id"] != own["id"]}
        for ancestor in self.ancestors(target):  # nearest first
            if ancestor["id"] in seats:
                o, m = seats[ancestor["id"]]
                return o, m, target, "down"
        if up:
            for o, m in seats.values():
                if target["id"] in [a["id"] for a in self.ancestors(o)]:
                    return o, m, target, "up"
        return None

    def find_org(self, ref):
        """An active organization by id or by exact name."""
        ref = str(ref or "").strip()
        orgs = [o for o in self.list_orgs() if o.get("status") == "active"]
        hit = [o for o in orgs if o["id"] == ref] or [o for o in orgs if o["name"] == ref]
        if not hit:
            raise OrgError("No organization " + ref)
        if len(hit) > 1:
            raise OrgError("Several organizations are called %s; name one by its id (%s)."
                           % (ref, ", ".join(o["id"] for o in hit)))
        return hit[0]

    def reach(self, actor, ref, up=False):
        """(your organization, you, the organization ref names, how it is related): "down" for one below yours at
        any depth; with up, "up" for one above it; None when ref is your own organization. When the session's main
        seat is not related to it, another seat the session holds can be: the nearest one above it (with up, else one
        below it), and the call acts as that seat's member (2026-11-14: a department head who also sits in the
        cabinet could not reach the organizations under the cabinet from its department seat)."""
        org, member = self.require(actor)
        if not ref or str(ref).strip() in (org["id"], org["name"]):
            return org, member, org, None
        target = self.find_org(ref)
        if target["id"] in self._ids_below([o for o in self.list_orgs() if o.get("status") == "active"], org["id"]):
            return org, member, target, "down"
        above = [a["id"] for a in self.ancestors(org)]
        if target["id"] in above and up:
            return org, member, target, "up"
        other = self._other_seat(actor, org, target, up)
        if other:
            return other
        if target["id"] in above:
            raise OrgError("%s is above your organization: report to its members with message (org=%s); its work "
                           "belongs to them." % (target["name"], target["id"]))
        raise OrgError("%s is neither above nor below your organization (the person sets that in the Relic App), so "
                       "you cannot act in it." % target["name"])

    @staticmethod
    def adjacent(org, other):
        """Whether other is right above org or right below it: the organizations a member writes to."""
        return other["id"] == org.get("parent") or other.get("parent") == org["id"]

    def passed_over(self, own, target, way):
        """The organization a message from own to target goes past: the one right above own (way "up") or the one
        right below own on the way down to target; None when target is right above or below own. Such a message goes
        through, and its result names the first choice (2026-11-15, the person: 你该汇报的你就跟他的科研领导汇报 ……
        越级可以发，但是它的第一选择应该是只发给直属上级)."""
        if not way or self.adjacent(own, target):
            return None
        if way == "up":
            try:
                return self.get(own["parent"]) if own.get("parent") else None
            except OrgError:
                return None
        return next((a for a in self.ancestors(target) if a.get("parent") == own["id"]), None)

    def reach_to_read(self, actor, ref):
        """reach for reading (status, work op=doc_read): an organization the session can act in comes as reach gives
        it ("down", through any of its seats); else an organization above one of its seats comes as reach gives it
        with up ("up"), and reading it is all the caller does there: its documents and a read-only view (2026-11-14:
        run settings and working practices moved from protocols into documents of the organizations above, which the
        members below could not read). Anything else stays as reach answers it: work above belongs to its members."""
        try:
            return self.reach(actor, ref)
        except OrgError:
            return self.reach(actor, ref, up=True)

    # Protocols are inherited like methods of a class. An organization's protocols bind it alone unless marked
    # inherit (older data: downward). Going down from the topmost organization above, each level takes what the level
    # above passes down, applies its own overrides (an active protocol with supersedes="<org id>/<P#>") and stops
    # (an enacted retirement with retire_target="<org id>/<P#>"), adds its own inheritable protocols and passes the
    # result on. The organization itself then adds all of its own active protocols. The nearest definition wins, and
    # an override or stop counts at its level and below. A protocol issued from above is never overridden or stopped
    # by the organizations below it.
    def inheritance(self, org):
        """{"inherited": [(owner, protocol)] in effect in org from the organizations above,
            "replaced": [(owner, protocol, organization that replaced it, its protocol id, "overridden" | "retired")]}."""
        passed, replaced = {}, []
        for level in list(reversed(self.ancestors(org))) + [org]:
            protocols = list((level.get("protocols") or {}).values())
            for p in protocols:
                # an override's own revisions keep overriding: otherwise the protocol above came back beside them
                for ref, how, status in ((self._overridden_by(level, p), "overridden", "active"),
                                         (p.get("retire_target"), "retired", "enacted")):
                    if p.get("status") == status and ref and "/" in str(ref) and ref in passed:
                        owner, gone = passed[ref]
                        if not gone.get("issued_by"):
                            del passed[ref]
                            replaced.append((owner, gone, level, p["id"], how))
            if level is org:
                break
            for p in protocols:
                if p.get("status") == "active" and inherits(p):
                    passed["%s/%s" % (level["id"], p["id"])] = (level, p)
        return {"inherited": list(passed.values()), "replaced": replaced}

    def inherited_protocols(self, org):
        """[(organization above, protocol)]: the protocols of the organizations above that are in effect in org."""
        return self.inheritance(org)["inherited"]

    def effective_protocols(self, org):
        """[(owner, protocol)]: every protocol in effect in org, its own active ones first."""
        own = [(org, p) for p in (org.get("protocols") or {}).values() if p.get("status") == "active"]
        return own + self.inherited_protocols(org)

    def org_names(self, db, names):
        """{"<org id>/<member>": organization name} for the names that belong to another organization."""
        out = {}
        for name in names:
            place, _, who = str(name).partition("/")
            if who and place not in out:
                try:
                    out[place] = self._load(db, place)["name"]
                except OrgError:
                    out[place] = place
        return {n: out[str(n).split("/", 1)[0]] for n in names if "/" in str(n)}

    # ---------------- formal organizations: the cabinet and ex officio seats ----------------
    # Formal organizations are standing ones (departments); subgroups are made for one piece of work. The person marks
    # one formal organization as the cabinet (the secretariat); its leader (and co-leaders) is the secretary-general.
    # The leader of a formal organization holds a seat ex officio in the formal organization right above it, or, with
    # none above it, in the cabinet, carried by the session of its leader seat (seat["ex_officio"] = {"org":
    # department, "member": leader}). Reports go first to the organization right above (2026-11-15, the person: 不要让所有
    # 的下面干活的全都直接给秘书长汇报……那我要中间的那一级科研部的负责人干什么): the leaders of organizations further
    # down no longer sit in the cabinet.
    def cabinet(self):
        """The active organization marked as the cabinet, or None."""
        found = [o for o in self.list_orgs() if o.get("cabinet") and o.get("status") == "active"]
        return min(found, key=lambda o: o.get("created_at") or "") if found else None

    def is_secretary_general(self, actor):
        """Whether the session holds the cabinet's leader seat."""
        return bool(self._cabinet_head(actor))

    def _cabinet_head(self, actor):
        """The cabinet seat (member name) through which the session is one of the cabinet's heads, or None."""
        cab = self.cabinet()
        heads = leaders(cab)
        return next((m for o, m, _ in self.seats_of(self.split_actor(actor)[0]) if cab and o["id"] == cab["id"]
                     and m in heads), None)

    def set_cabinet(self, org_id, on=True):
        """The person marks a formal organization as the cabinet (there is one at most), or unmarks it."""
        org = self.get(org_id)
        if on and (kind_of(org) != "formal" or org.get("status") != "active"):
            raise OrgError("The cabinet is an active formal organization.")
        for other in self.list_orgs():
            if on and other["id"] != org_id and other.get("cabinet"):
                with self.change(other["id"]) as (o, db):
                    o.pop("cabinet", None)
                    self._event(db, o["id"], HUMAN, "organization.cabinet_unset", {})
        with self.change(org_id) as (org, db):
            if bool(org.get("cabinet")) != bool(on):
                if on:
                    org["cabinet"] = True
                else:
                    org.pop("cabinet", None)
                self._event(db, org_id, HUMAN, "organization.cabinet_set" if on else "organization.cabinet_unset", {})
        self.sync_offices(org_id)
        return {"org_id": org_id, "cabinet": bool(on)}

    def set_leader(self, org_id, member, by=HUMAN):
        """A new leader for a leader-led organization (the person in the Relic App, or an approved request)."""
        with self.change(org_id) as (org, db):
            if org.get("governance") != "leader":
                raise OrgError("%s decides by majority; it has no leader." % org["name"])
            if member not in org["members"]:
                raise OrgError("Unknown member " + str(member))
            previous = org.get("leader")
            org["leader"] = member
            if previous != member:
                self._event(db, org_id, by, "organization.leader_set", {"leader": member, "previous": previous})
        self.sync_offices(org_id)
        return {"org_id": org_id, "leader": member, "previous": previous}

    def set_co_leaders(self, org_id, members, by=HUMAN):
        """Co-leaders for a leader-led organization: they lead it with the leader's say (leaders). The person sets
        them (2026-11-15: two heads of the same rank for the secretariat)."""
        members = [str(m) for m in dict.fromkeys(members or [])]
        with self.change(org_id) as (org, db):
            if org.get("governance") != "leader":
                raise OrgError("%s decides by majority; it has no leader." % org["name"])
            unknown = [m for m in members if m not in org["members"]]
            if unknown:
                raise OrgError("Unknown members: " + ", ".join(unknown))
            members = [m for m in members if m != org.get("leader")]
            previous = list(org.get("co_leaders") or [])
            if members:
                org["co_leaders"] = members
            else:
                org.pop("co_leaders", None)
            for m in members:  # a head's seat stands on its own: not an ex officio seat that ends with an office
                org["members"][m].pop("ex_officio", None)
            if previous != members:
                self._event(db, org_id, by, "organization.co_leaders_set", {"co_leaders": members, "previous": previous})
            leader = org.get("leader")
        return {"org_id": org_id, "leader": leader, "co_leaders": members}

    def dissolve(self, org_id, by=HUMAN):
        """End a formal organization: its sessions leave their seats there; its record stays."""
        alpha.require_writable()
        return self._end(org_id, "dissolved", by)

    def _end(self, org_id, status, by):
        with self.change(org_id) as (org, db):
            if org.get("status") != "active":
                raise OrgError("%s is not active." % org["name"])
            org.update(status=status, ended_at=now(), ended_by=by)
            org.pop("cabinet", None)
            for (actor,) in db.execute("SELECT actor FROM seats WHERE org_id=? UNION SELECT actor FROM actors "
                                       "WHERE org_id=?", (org_id, org_id)).fetchall():
                self._unbind(db, actor, org_id)
            self._event(db, org_id, by, "organization." + status, {"name": org["name"]})
            if org.get("parent"):
                self._event(db, org["parent"], by, "organization.child_" + status, {"child": org_id,
                                                                                   "name": org["name"]})
        self.sync_offices(org_id)
        return {"org_id": org_id, "status": status}

    def sync_offices(self, org_id=None):
        """Bring every ex officio seat in line with the organizations as they are now (called after a change of
        leader, parent or cabinet, and when a leader's session takes its seat). org_id names the organization that
        changed; every one is brought in line, so a change elsewhere is never left behind. A leader without a session
        yet gets an empty seat, bound when its session takes the leader seat. A session the Relic App runs holds one
        seat only: its ex officio seats stay empty. Returns [(organization id, member, what)]."""
        orgs = {o["id"]: o for o in self.list_orgs() if o.get("status") == "active"}
        cab = next((o for o in sorted(orgs.values(), key=lambda o: o.get("created_at") or "") if o.get("cabinet")), None)
        wanted = {}  # (organization, department) -> (leader, carrier, harness, department)
        for dept in sorted(orgs.values(), key=lambda o: o.get("created_at") or ""):
            seat = (dept.get("members") or {}).get(dept.get("leader") or "")
            if kind_of(dept) != "formal" or dept.get("governance") != "leader" or not seat:
                continue
            targets = []
            parent = orgs.get(dept.get("parent"))
            if parent and kind_of(parent) == "formal":
                targets.append(parent["id"])  # it reports to the organization right above it
            elif cab and cab["id"] != dept["id"]:
                targets.append(cab["id"])  # a formal organization under no other one reports to the cabinet
            carrier = seat.get("carrier") if (seat.get("config") or {}).get("surface") != "acp" else None
            for target in targets:
                wanted[(target, dept["id"])] = (dept["leader"], carrier, seat.get("harness") or "", dept)
        changes = []
        for target_id, target in orgs.items():
            stale = [name for name, s in (target.get("members") or {}).items() if s.get("ex_officio")
                     and (wanted.get((target_id, s["ex_officio"].get("org"))) or [None])[0] != s["ex_officio"].get("member")]
            missing = [k for k in wanted if k[0] == target_id and not any(
                (s.get("ex_officio") or {}).get("org") == k[1] and s["ex_officio"].get("member") == wanted[k][0]
                for s in target["members"].values())]
            moved = [name for name, s in target["members"].items() if s.get("ex_officio")
                     and (target_id, s["ex_officio"].get("org")) in wanted and name not in stale
                     and (s.get("carrier") != wanted[(target_id, s["ex_officio"]["org"])][1]
                          or s.get("role") != self._office_role(wanted[(target_id, s["ex_officio"]["org"])][3]))]
            if not (stale or missing or moved):
                continue
            with self.change(target_id) as (target, db):
                for name in stale:
                    s = target["members"].get(name)
                    if not s:
                        continue
                    if s.get("carrier"):
                        self._unbind(db, s["carrier"], target_id)
                    if target.get("leader") == name:
                        s.pop("ex_officio", None)  # it leads here now: the seat stays as an ordinary one
                        continue
                    del target["members"][name]
                    self._event(db, target_id, name, "member.office_ended", {"org": s["ex_officio"].get("org")})
                    changes.append((target_id, name, "removed"))
                for name in moved:
                    s = target["members"].get(name)
                    if not s or (target_id, (s.get("ex_officio") or {}).get("org")) not in wanted:
                        continue  # changed by someone else a moment ago: the next sync sees it
                    leader, carrier, harness, dept = wanted[(target_id, s["ex_officio"]["org"])]
                    s["role"] = self._office_role(dept)
                    if s.get("carrier") == carrier:
                        continue
                    if s.get("carrier"):
                        self._unbind(db, s["carrier"], target_id)
                    if carrier and self._holds(db, carrier, target_id):
                        carrier = None  # the session already sits here in a seat of its own
                    s.update(carrier=carrier, harness=harness or s.get("harness", ""),
                             carriers=s.get("carriers", 0) + (1 if carrier else 0))
                    if carrier:
                        self._bind(db, carrier, target_id, name)
                        self._event(db, target_id, name, "member.seated", {"harness": harness, "ex_officio": True})
                    changes.append((target_id, name, "bound"))
                for key in missing:
                    leader, carrier, harness, dept = wanted[key]
                    if carrier and self._holds(db, carrier, target_id):
                        continue  # the session already sits here in a seat of its own
                    name, n = leader, 1
                    while name in target["members"]:
                        n += 1
                        name = "%s-%s" % (leader, re.sub(r"[\s/\\:]+", "-", dept["name"]).strip("-") or dept["id"])
                        name += "" if n == 2 else "-%d" % (n - 1)
                    role = self._office_role(dept)
                    target["members"][name] = {"role": role, "joined_at": now(), "carrier": carrier,
                                               "carriers": 1 if carrier else 0, "notes": [], "open_episode": None,
                                               "harness": harness, "harness_history": [harness] if harness else [],
                                               "ex_officio": {"org": dept["id"], "member": leader}}
                    for ep in target["episodes"].values():
                        if ep.get("all_members") and ep["status"] == "open" and name not in ep["participants"]:
                            ep["participants"].append(name)
                    if carrier:
                        self._bind(db, carrier, target_id, name)
                    self._event(db, target_id, name, "member.joined", {"role": role, "harness": harness,
                                                                       "ex_officio": dept["id"]})
                    changes.append((target_id, name, "added"))
        return changes

    @staticmethod
    def _office_role(dept):
        from . import i18n
        return i18n.t("store.office_role", None, dept=dept["name"])

    # ---------------- subgroups ----------------
    def create_group(self, actor, name, purpose, leader, parent=None, members=None):
        """A subgroup for one piece of work, under parent (default: the organization the caller acts in), whose rules
        it inherits. Its members (default: every member of the first formal organization at or above parent) each
        take one more seat in it with the same session and name; leader leads it. No approval is needed."""
        alpha.require_writable()
        if alpha.on():  # [Alpha rules]
            raise OrgError("Subgroups are disabled in this single-organization experiment.")
        org, me = self.require(actor)
        base, _ = self.split_actor(actor)
        under = self.find_org(parent) if parent else org
        held = {o["id"]: m for o, m, _ in self.seats_of(base)}
        if under["id"] not in held:
            raise OrgError("A subgroup is made under an organization you are a member of; %s is not one." % under["name"])
        home = under if kind_of(under) == "formal" else next(
            (a for a in self.ancestors(under) if kind_of(a) == "formal"), under)
        names = list(dict.fromkeys(members)) if members else list(home["members"])
        unknown = [n for n in names if n not in home["members"]]
        if unknown:
            raise OrgError("A subgroup's members come from %s; not members there: %s" % (home["name"], ", ".join(unknown)))
        if not (name or "").strip():
            raise OrgError("Give the subgroup a name.")
        if not leader or leader not in names:
            raise OrgError("The subgroup's leader is one of its members.")
        group = {"id": short_id("org_"), "name": name.strip(), "purpose": purpose or "", "governance": "leader",
                 "leader": leader, "status": "active", "created_at": now(), "kind": "subgroup", "parent": under["id"],
                 "home": home["id"], "created_by": qualified(under["id"], held[under["id"]]), "revision": 0,
                 "members": {}, "documents": {}, "tasks": {}, "episodes": {}, "protocols": {}, "reviews": {},
                 "automatic_reflection": True, "counters": {"task": 0, "episode": 0, "protocol": 0, "review": 0}}
        for n in names:
            seat = home["members"][n]
            carrier = seat.get("carrier") if (seat.get("config") or {}).get("surface") != "acp" else None
            harness = seat.get("harness") or ""
            group["members"][n] = {"role": seat.get("role", ""), "joined_at": now(), "carrier": carrier,
                                   "carriers": 1 if carrier else 0, "notes": [], "open_episode": None,
                                   "harness": harness, "harness_history": [harness] if harness else []}
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("INSERT INTO orgs VALUES(?,?)", (group["id"], json.dumps(group, ensure_ascii=False)))
            self._event(db, group["id"], held[under["id"]], "organization.created",
                        {"name": group["name"], "governance": "leader", "kind": "subgroup", "parent": under["id"]})
            for n, seat in group["members"].items():
                if seat["carrier"]:
                    self._bind(db, seat["carrier"], group["id"], n)
                self._event(db, group["id"], n, "member.joined", {"role": seat["role"], "harness": seat["harness"]})
            self._event(db, under["id"], held[under["id"]], "organization.group_created",
                        {"child": group["id"], "name": group["name"], "leader": leader})
        return self.get(group["id"])

    def close_group(self, actor, ref=None):
        """Its leader closes a subgroup: the seats in it end, its record stays (subgroups below it close too)."""
        org, me = self.require(actor)
        group = self.find_org(ref) if ref else org
        if kind_of(group) != "subgroup":
            raise OrgError("%s is a formal organization: ask for its dissolution with group op=dissolve." % group["name"])
        if group["id"] != org["id"] or group.get("leader") != me:
            raise OrgError("Only the leader of %s closes it (the person can close it in the Relic App)." % group["name"])
        return self.close_group_as(group["id"], me)

    def close_group_as(self, group_id, by=HUMAN):
        alpha.require_writable()
        group = self.get(group_id)
        if kind_of(group) != "subgroup":
            raise OrgError("Only a subgroup is closed; a formal organization is dissolved.")
        for below in self.descendants(group_id):
            if kind_of(below) == "subgroup" and below.get("parent") == group_id:
                self.close_group_as(below["id"], by)
        return self._end(group_id, "closed", by)

    # ---------------- approval of changes to formal organizations ----------------
    # Creating a formal organization, changing its parent or its leader and dissolving it wait for the secretary-
    # general when a member asks: the request is kept in the cabinet (without a cabinet, in the requester's
    # organization, for the person to decide in the Relic App). The person's own changes in the App take effect at once.
    REQUEST_KINDS = ("create", "parent", "leader", "dissolve")

    def approval_needed(self, actor, kind):
        """Whether a change asked by this session waits for a decision: always, unless the session is the
        secretary-general; creating an organization only once there is a cabinet."""
        if self.is_secretary_general(actor):
            return False
        return kind != "create" or self.cabinet() is not None

    def file_request(self, actor, kind, args, reason=""):
        if kind not in self.REQUEST_KINDS:
            raise OrgError("Request kinds: " + ", ".join(self.REQUEST_KINDS))
        base, _ = self.split_actor(actor)
        org, me = self.whoami(actor)
        cab = self.cabinet()
        home_id = cab["id"] if cab else (org["id"] if org else None)
        if not home_id:
            raise OrgError("There is no cabinet to decide this; ask the person to do it in the Relic App.")
        sender = (me if org["id"] == home_id else qualified(org["id"], me)) if org else "relic"
        with self.change(home_id) as (home, db):
            home["counters"]["request"] = home["counters"].get("request", 0) + 1
            rid = "Q%d" % home["counters"]["request"]
            r = {"id": rid, "kind": kind, "args": args, "reason": (reason or "").strip()[:500], "status": "pending",
                 "requester": {"actor": base, "org": org["id"] if org else None, "member": me,
                               "org_name": org["name"] if org else None},
                 "approver": "secretary-general" if cab else HUMAN, "at": now()}
            home.setdefault("requests", {})[rid] = r
            self._event(db, home_id, sender, "request.filed", {"id": rid, "kind": kind, "args": args})
            heads = [m for m in leaders(cab) if m in home["members"] and m != sender] if cab else []
            if heads:
                self._post(db, home_id, sender, heads,
                           "Approval request %s from %s: %s.%s\nDecide with the Relic group tool: op=approve or "
                           "op=deny, request_id=%s, note=<why>." % (rid, sender, self.request_text(r),
                                                                   (" Reason: " + r["reason"]) if r["reason"] else "", rid),
                           hop=self._sender_hop(org["id"], me) if org else 0)
        who = ("the secretary-general (%s of %s)" % (" or ".join(leaders(cab)), cab["name"]) if cab
               else "the person, in the Relic App")
        return {"request_id": rid, "status": "pending", "kind": kind, "approver": r["approver"],
                "text": "Request %s is filed and waits for %s; you get a message when it is decided." % (rid, who)}

    @staticmethod
    def request_text(r):
        a = r.get("args") or {}
        if r["kind"] == "create":
            return "create the formal organization '%s'" % a.get("name")
        if r["kind"] == "parent":
            return "place %s under %s" % (a.get("org_name") or a.get("org"), a.get("parent_name") or a.get("parent") or "nothing")
        if r["kind"] == "leader":
            return "make %s the leader of %s" % (a.get("member"), a.get("org_name") or a.get("org"))
        if r["kind"] == "dissolve":
            return "dissolve %s" % (a.get("org_name") or a.get("org"))
        return "%s (a request kind this version does not know)" % r["kind"]

    def requests(self, org_id=None):
        """Every request kept in org_id (default: in any organization), newest first."""
        orgs = [self.get(org_id)] if org_id else self.list_orgs()
        rows = [dict(r, home=o["id"]) for o in orgs for r in (o.get("requests") or {}).values()]
        return sorted(rows, key=lambda r: (r.get("at") or "", r["id"]), reverse=True)

    def decide_request(self, actor, request_id, decision, note=""):
        """The secretary-general approves or denies a request kept in the cabinet."""
        cab = self.cabinet()
        if not cab:
            raise OrgError("There is no cabinet: the person decides requests in the Relic App.")
        head = self._cabinet_head(actor)
        if not head:
            raise OrgError("Only the secretary-general (a head of %s: %s) decides requests."
                           % (cab["name"], ", ".join(leaders(cab))))
        return self._decide(cab["id"], request_id, decision, note, head)

    def decide_request_as_human(self, org_id, request_id, decision, note=""):
        return self._decide(org_id, request_id, decision, note, HUMAN)

    def _decide(self, home_id, request_id, decision, note, by):
        if decision not in ("approve", "deny"):
            raise OrgError("decision is approve or deny.")
        r = (self.get(home_id).get("requests") or {}).get(request_id)
        if not r or r["status"] != "pending":
            raise OrgError("No pending request " + str(request_id))
        result, error = None, None
        if decision == "approve":
            try:
                result = self._carry_out(r)
            except OrgError as failure:
                error = str(failure)
        status = "denied" if decision == "deny" else "failed" if error else "approved"
        with self.change(home_id) as (home, db):
            r = home["requests"][request_id]
            r.update(status=status, decided_by=by, note=(note or "")[:300], decided_at=now(), result=result,
                     error=error)
            self._event(db, home_id, by, "request." + status, {"id": request_id, "kind": r["kind"]})
        self._tell_requester(home_id, r, by)
        return {k: r.get(k) for k in ("id", "kind", "status", "result", "error", "decided_by", "note")}

    def _carry_out(self, r):
        a, who = r.get("args") or {}, r["requester"]
        if r["kind"] == "create":
            org = self.create(who["actor"], a["name"], a.get("purpose", ""), a["member"], a.get("role", ""),
                              a.get("governance") or "leader")
            return {"org_id": org["id"], "member": a["member"]}
        if r["kind"] == "parent":
            return self.set_parent(a["org"], a.get("parent"))
        if r["kind"] == "leader":
            return self.set_leader(a["org"], a["member"], by=qualified(who["org"], who["member"]) if who.get("org") else HUMAN)
        if r["kind"] == "dissolve":
            return self.dissolve(a["org"], by=qualified(who["org"], who["member"]) if who.get("org") else HUMAN)
        # Never fall through to another kind: a request filed by a newer version must not dissolve anything here.
        raise OrgError("Request kind %s is not known to this version of Relic; nothing was changed." % r["kind"])

    def _tell_requester(self, home_id, r, by):
        """The requester learns the decision in its own organization (a created one: the new organization)."""
        who = r["requester"]
        place = (r.get("result") or {}).get("org_id") if r["kind"] == "create" and r["status"] == "approved" else who.get("org")
        member = (r.get("result") or {}).get("member") if place and place != who.get("org") else who.get("member")
        if not place or not member:
            return
        sender = HUMAN if by == HUMAN else (by if place == home_id else qualified(home_id, by))
        text = "Request %s (%s) was %s by %s.%s%s" % (
            r["id"], self.request_text(r), r["status"] if r["status"] != "failed" else "approved but could not be done",
            "the person" if by == HUMAN else by, (" Note: " + r["note"]) if r.get("note") else "",
            (" Error: " + r["error"]) if r.get("error") else "")
        with self.db() as db:
            try:
                there = self._load(db, place)
            except OrgError:
                return
            if member in there["members"]:
                self._post(db, place, sender, [member], text)

    def _post(self, db, org_id, sender, recipients, body, hop=0):
        cur = db.execute("INSERT INTO messages(org_id,sender,recipients,body,episode_id,at,hop) VALUES(?,?,?,?,?,?,?)",
                         (org_id, sender, json.dumps(recipients), body, None, now(), int(hop or 0)))
        self._event(db, org_id, sender, "message.sent", {"id": cur.lastrowid, "to": recipients, "automatic": True})
        return cur.lastrowid

    def change_formal(self, actor, kind, a):
        """A member asks to change a formal organization (parent, leader, dissolve): the organization it acts in or
        one below it. Done at once for the secretary-general, otherwise filed as a request."""
        org, me = self.require(actor)
        target = org
        if a.get("org"):
            _, _, target, _ = self.reach(actor, a["org"])
        if kind_of(target) != "formal":
            raise OrgError("%s is a subgroup: its leader closes it with group op=close." % target["name"])
        args = {"org": target["id"], "org_name": target["name"]}
        if kind == "parent":
            parent = self.find_org(a["parent"]) if a.get("parent") else None
            args.update(parent=parent["id"] if parent else None, parent_name=parent["name"] if parent else None)
        elif kind == "leader":
            if not a.get("member") or a["member"] not in target["members"]:
                raise OrgError("Name the new leader: a member of %s." % target["name"])
            args["member"] = a["member"]
        if not self.approval_needed(actor, kind):
            return {"done": True, "result": self._carry_out({"kind": kind, "args": args,
                                                             "requester": {"org": org["id"], "member": me}})}
        return self.file_request(actor, kind, args, a.get("reason", ""))

    # ---------------- formation and membership ----------------
    def create(self, actor, name, purpose, member, role="", governance="leader"):
        if not name.strip() or not member.strip():
            raise OrgError("Give the organization a name and yourself a member name.")
        if governance not in ("leader", "peer"):
            raise OrgError("governance must be leader or peer.")
        org = {"id": short_id("org_"), "name": name.strip(), "purpose": purpose, "governance": governance,
               "leader": member if governance == "leader" else None, "status": "active", "created_at": now(),
               "kind": "formal",
               "revision": 0, "members": {}, "documents": {}, "tasks": {}, "episodes": {}, "protocols": {},
               "reviews": {}, "automatic_reflection": True,
               "counters": {"task": 0, "episode": 0, "protocol": 0, "review": 0}}
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("INSERT INTO orgs VALUES(?,?)", (org["id"], json.dumps(org, ensure_ascii=False)))
            self._event(db, org["id"], member, "organization.created", {"name": name, "governance": governance})
        self.join(actor, org["id"], member, role)
        return self.get(org["id"])

    def found(self, name, purpose="", governance="leader", *, _book_id=None):
        """The human founds an organization from the Relic App; the first seat added becomes the leader."""
        if not name.strip():
            raise OrgError("Give the organization a name.")
        if governance not in ("leader", "peer"):
            raise OrgError("governance must be leader or peer.")
        org = {"id": _book_id or short_id("org_"), "name": name.strip(), "purpose": purpose, "governance": governance,
               "leader": None, "founder": "human", "status": "active", "created_at": now(), "kind": "formal",
               "revision": 0, "members": {}, "documents": {},
               "tasks": {}, "episodes": {}, "protocols": {}, "reviews": {}, "automatic_reflection": True,
               "counters": {"task": 0, "episode": 0, "protocol": 0, "review": 0}}
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("INSERT INTO orgs VALUES(?,?)", (org["id"], json.dumps(org, ensure_ascii=False)))
            self._event(db, org["id"], "human", "organization.created", {"name": name, "governance": governance})
        return org

    def join(self, actor, org_id, member, role=""):
        """Seat a session in org_id. Joining another organization adds a seat and keeps the session's other seats
        (the first one it holds is its main seat); joining an organization it already sits in makes that its main
        seat. A seat that gets a new carrier leaves only the previous carrier's seat in this organization."""
        member = check_member_name(member)
        actor, _ = self.split_actor(actor)
        for other, name, _ in self.seats_of(actor):
            config = (other["members"].get(name) or {}).get("config") or {}
            if other["id"] != org_id and config.get("surface") == "acp":
                raise OrgError("This session runs inside the Relic App as %s of %s; such a session holds one seat "
                               "only for now." % (name, other["name"]))
        target = (self.get(org_id)["members"].get(member) or {}).get("config") or {}
        if target.get("surface") == "acp" and any(o["id"] != org_id for o, _, _ in self.seats_of(actor)):
            raise OrgError("%s runs inside the Relic App; a session that holds another seat cannot take it." % member)
        replaced = None
        start = self.start_settings(actor, org_id, target)
        with self.change(org_id) as (org, db):
            if org["status"] != "active":
                raise OrgError("Organization is not active.")
            harness = harness_of(actor)
            seat = org["members"].get(member)
            if seat is None:
                seat = org["members"][member] = {"role": role, "joined_at": now(), "carrier": actor,
                                                 "carriers": 1, "notes": [], "open_episode": None,
                                                 "harness": harness, "harness_history": [harness]}
                self._event(db, org_id, member, "member.joined", {"role": role, "harness": harness})
                for ep in org["episodes"].values():
                    if ep.get("all_members") and ep["status"] == "open" and member not in ep["participants"]:
                        ep["participants"].append(member)
            elif not seat.get("carrier"):
                # A seat prepared by the human (Relic App) gets its first carrier.
                seat.update(carrier=actor, harness=harness, carriers=seat.get("carriers", 0) + 1)
                seat.setdefault("harness_history", []).append(harness)
                self._event(db, org_id, member, "member.seated", {"harness": harness})
                if role:
                    seat["role"] = role
            else:
                if seat["carrier"] != actor:
                    # Carrier turnover: the seat, its role, tasks and protocols persist;
                    # the previous carrier's private notes do not.
                    replaced = seat["carrier"]
                    previous = seat.get("harness", "claude-code")
                    seat.setdefault("past_carriers", []).append(replaced)  # their trajectories stay readable
                    seat.update(carrier=actor, carriers=seat.get("carriers", 1) + 1, notes=[], harness=harness)
                    seat.setdefault("harness_history", [previous]).append(harness)
                    # A seat can pass between harnesses: a Codex carrier can succeed a Claude Code one.
                    self._event(db, org_id, member, "member.carrier_replaced",
                                {"carriers": seat["carriers"], "from_harness": previous, "to_harness": harness})
                if role:
                    seat["role"] = role
            if start and (seat.get("config") or {}) == target:  # nobody set the seat up meanwhile
                seat["config"] = start
                self._event(db, org_id, member, "member.configured", {k: v for k, v in start.items() if k != "env"})
            self._bind(db, actor, org_id, member, main=self._holds(db, actor, org_id))
            if replaced and replaced != actor:
                self._unbind(db, replaced, org_id)
            leads = org.get("leader") == member
        if leads:
            self.sync_offices(org_id)  # the leader's session takes its ex officio seats too
        return {"org_id": org_id, "member": member, "role": self.get(org_id)["members"][member]["role"],
                "carrier_replaced": bool(replaced)}

    def start_settings(self, actor, org_id, seat_config):
        """What a session taking a seat by itself brings for a seat that says nothing of how to start its turns, or
        says it for another harness (sessions.start_config: which desktop app runs the session). None when the person
        set the seat up for this harness, or the session starts like another seat it holds (config_source)."""
        own = seat_config.get("harness")
        if seat_config.get("surface") == "acp" or own == harness_of(actor):
            return None
        if not seat_config and any((org["members"].get(name) or {}).get("config")
                                   for org, name, _ in self.seats_of(actor) if org["id"] != org_id):
            return None
        from . import sessions
        try:
            start = sessions.start_config(actor)
        except Exception:  # not knowing where a session runs never keeps it from its seat
            return None
        return dict(start, **({} if own else seat_config)) if start else None

    def learn_start(self, org_id, members):
        """Recipients of a message whose seats say nothing of how to start their turns, because their sessions sat down
        before join looked (or before they left a trace on this computer): look now, so that this message wakes them
        instead of waiting for a turn of their own (2026-12-09: OrgBench's lead and an Antigravity member were both
        asked to end keep-going, and it ran on for two days)."""
        org = self.get(org_id)
        for member in members:
            seat = org["members"].get(member) or {}
            carrier, own = seat.get("carrier"), seat.get("config") or {}
            start = self.start_settings(carrier, org_id, own) if carrier else None
            if not start:
                continue
            with self.change(org_id) as (fresh, db):
                seat = fresh["members"].get(member) or {}
                if seat.get("carrier") == carrier and (seat.get("config") or {}) == own:
                    seat["config"] = start
                    self._event(db, org_id, member, "member.configured", {k: v for k, v in start.items() if k != "env"})

    # ---------------- human operations (Relic App) ----------------
    def add_seat(self, org_id, member, role="", config=None):
        """Prepare a seat before any session sits in it; config says how Relic starts its sessions."""
        member = check_member_name(member)
        leads = False
        with self.change(org_id) as (org, db):
            seat = org["members"].get(member)
            if seat is None:
                seat = org["members"][member] = {"role": role, "joined_at": now(), "carrier": None, "carriers": 0,
                                                 "notes": [], "open_episode": None, "harness": (config or {}).get("harness", ""),
                                                 "harness_history": []}
                self._event(db, org_id, member, "member.prepared", {"role": role})
                if org["governance"] == "leader" and not org.get("leader"):
                    org["leader"] = member
                    leads = True
            if role:
                seat["role"] = role
            if config is not None:
                seat["config"] = config
                self._event(db, org_id, member, "member.configured", {k: v for k, v in config.items() if k not in ("env", "seat_token")})
        if leads:
            self.sync_offices(org_id)  # the new leader's ex officio seats (empty until its session sits)
        return seat

    def set_config(self, org_id, member, config):
        with self.change(org_id) as (org, db):
            if member not in org["members"]:
                raise OrgError("Unknown member " + member)
            org["members"][member]["config"] = config
            self._event(db, org_id, member, "member.configured", {k: v for k, v in config.items() if k not in ("env", "seat_token")})

    def send_from_human(self, org_id, to, body, channel=None, reply_to=None):
        """channel: where the person wrote it in the Relic App ("group" or "private"), kept on the event so the App
        shows a group-chat message to one member in the group chat. reply_to: a reply inside the thread of that message
        (see send); without `to`, the members in the thread get it."""
        org = self.get(org_id)
        with self.db() as db:
            root = self._thread_root(db, org_id, reply_to)
            if root and not to:
                recipients = [m for m in self._thread_people(db, org_id, root) if m in org["members"]]
                if not recipients:
                    raise OrgError("No member is in thread #%d; pick members." % root)
            else:
                recipients = list(org["members"]) if not to or to == ["all"] else list(to)
            if not body.strip() or set(recipients) - set(org["members"]):
                raise OrgError("Pick members and write a message.")
            cur = db.execute("INSERT INTO messages(org_id,sender,recipients,body,episode_id,at,reply_to) "
                             "VALUES(?,?,?,?,?,?,?)", (org_id, "human", json.dumps(recipients), body, None, now(), root))
            self._event(db, org_id, "human", "message.sent", dict({"id": cur.lastrowid, "to": recipients},
                                                                  **({"channel": channel} if channel else {}),
                                                                  **({"reply_to": root} if root else {})))
        self._answer_asks(org_id, root or cur.lastrowid, body, cur.lastrowid)
        try:
            self.learn_start(org_id, recipients)
        except Exception:  # the message is written either way
            pass
        return cur.lastrowid

    def pending_count(self, org_id, member):
        with self.db() as db:
            rows = db.execute("""SELECT m.recipients FROM messages m WHERE m.org_id=? AND m.sender<>? AND NOT EXISTS
                (SELECT 1 FROM reads r WHERE r.org_id=m.org_id AND r.message_id=m.id AND r.member=?)""",
                              (org_id, member, member)).fetchall()
        return sum(member in json.loads(r[0]) for r in rows)

    # ---------------- trajectories (read only with the owner's consent) ----------------
    def _carrier_chain(self, org, member):
        seat = org["members"].get(member)
        if not seat:
            raise OrgError("Unknown member " + str(member))
        chain = [c for c in [seat.get("carrier")] + list(reversed(seat.get("past_carriers", []))) if c]
        if not chain:
            raise OrgError(member + " has no session yet.")
        return chain

    def request_trajectory(self, actor, member, carrier=0, reason="", memory=True):
        """Ask to read a member's trajectory, and with memory also what its harness remembers about that session. The
        member decides; your own seat's earlier carriers are decided by the human."""
        org, me = self.require(actor)
        chain = self._carrier_chain(org, member)
        carrier = int(carrier or 0)
        if not 0 <= carrier < len(chain):
            raise OrgError("carrier is 0 (current) to %d (oldest)." % (len(chain) - 1))
        if harness_of(chain[carrier]) in CHAT_HARNESSES:
            raise OrgError("%s is a chat: its conversation lives in its chat app, not in a transcript on this machine, "
                           "so there is no trajectory to export. Ask it in a message instead." % member)
        if member == me and carrier == 0:
            raise OrgError("That is your own session; its history is already yours.")
        if not (reason or "").strip():
            raise OrgError("Say why you need it; the member decides based on your reason.")
        approver = "human" if member == me else member
        with self.change(org["id"]) as (org, db):
            requests = org.setdefault("trajectory_requests", {})
            for r in requests.values():
                if (r["requester"], r["member"], r["carrier"], r["status"]) == (me, member, carrier, "pending"):
                    return {k: r[k] for k in ("id", "member", "carrier", "approver", "status")}
            org["counters"]["trajectory"] = org["counters"].get("trajectory", 0) + 1
            rid = "TR%d" % org["counters"]["trajectory"]
            requests[rid] = {"id": rid, "requester": me, "member": member, "carrier": carrier,
                             "harness": harness_of(chain[carrier]), "reason": reason.strip()[:500],
                             "memory": bool(memory), "approver": approver, "status": "pending", "at": now()}
            self._event(db, org["id"], me, "trajectory.requested", {"id": rid, "member": member, "carrier": carrier,
                                                                   "approver": approver, "memory": bool(memory)})
            if approver != "human":
                which = "your current session" if carrier == 0 else "the session of your seat's carrier #%d back" % carrier
                what = ("the trajectory of %s and what your harness remembers about it (its memory)" % which
                        if memory else "the trajectory of %s" % which)
                body = ("Trajectory request %s: %s asks to read %s. Reason: %s\nOnly you decide. Answer with the trajectory "
                        "tool: op=answer request_id=%s decision=approve or deny. API keys, tokens and passwords are "
                        "masked in the exported copy unless you pass redact=false." % (rid, me, what, reason.strip(), rid))
                db.execute("INSERT INTO messages(org_id,sender,recipients,body,episode_id,at,hop) VALUES(?,?,?,?,?,?,?)",
                           (org["id"], me, json.dumps([member]), body, None, now(), self._sender_hop(org["id"], me)))
        return {"id": rid, "member": member, "carrier": carrier, "approver": approver, "status": "pending",
                "memory": bool(memory),
                "note": "You will get a message when %s answers." % ("the human" if approver == "human" else member)}

    # Exports are redacted unless the one who approves says otherwise: a transcript easily holds keys and passwords.
    def answer_trajectory(self, actor, request_id, decision, note="", redact=True):
        org, me = self.require(actor)
        return self._answer_trajectory(org["id"], me, request_id, decision, note, redact)

    def answer_trajectory_as_human(self, org_id, request_id, decision, note="", redact=True):
        return self._answer_trajectory(org_id, "human", request_id, decision, note, redact)

    def _answer_trajectory(self, org_id, who, request_id, decision, note, redact=True):
        from .trajectory import export
        if decision not in ("approve", "deny"):
            raise OrgError("decision is approve or deny.")
        org = self.get(org_id)
        r = org.get("trajectory_requests", {}).get(request_id)
        if not r or r["status"] != "pending":
            raise OrgError("No pending trajectory request " + str(request_id))
        if r["approver"] != who:
            raise OrgError("Only %s can answer %s." % (r["approver"], request_id))
        path = memory_file = None
        if decision == "approve":
            from .trajectory import memory_path
            source = self._carrier_chain(org, r["member"])[r["carrier"]]
            path = self.path.parent / "trajectories" / org_id / ("%s-%s-carrier%d.md" % (request_id, r["member"], r["carrier"]))
            try:
                export(source, path, title="%s / %s (carrier %d back), requested by %s" % (
                    org["name"], r["member"], r["carrier"], r["requester"]), redact=bool(redact),
                    memory=bool(r.get("memory")), verbatim=not redact)
            except FileNotFoundError as error:
                raise OrgError(str(error) + " Deny the request, or answer again once the transcript exists.")
            memory_file = memory_path(path) if r.get("memory") else None
        with self.change(org_id) as (org, db):
            r = org["trajectory_requests"][request_id]
            r.update(status="approved" if path else "denied", answered_by=who, answer_note=(note or "")[:300],
                     answered_at=now(), file=str(path) if path else None, redacted=bool(path and redact),
                     memory_file=str(memory_file) if memory_file else None)
            self._event(db, org_id, who, "trajectory." + r["status"], {"id": request_id, "member": r["member"],
                                                                      "requester": r["requester"]})
            if path:
                body = ("Trajectory request %s approved by %s. The full trajectory of %s is in this file: %s\n"
                        "The %s transcript files are in %s.%s None of it is in your context; open the files with "
                        "your own tools if and when you need them.%s" % (
                            request_id, who, r["member"], path, "redacted copies of the" if redact else "original",
                            path.with_suffix(""),
                            (" Its memory (what its harness remembers about that session) is in %s." % memory_file)
                            if memory_file else "",
                            " API keys and passwords are masked as [REDACTED]." if redact else ""))
            else:
                body = "Trajectory request %s denied by %s.%s" % (request_id, who, (" " + note) if note else "")
            db.execute("INSERT INTO messages(org_id,sender,recipients,body,episode_id,at,hop) VALUES(?,?,?,?,?,?,?)",
                       (org_id, who, json.dumps([r["requester"]]), body, None, now(),
                        0 if who == "human" else self._sender_hop(org_id, who)))
            return {k: r.get(k) for k in ("id", "requester", "member", "carrier", "status", "file", "memory_file",
                                          "redacted")}

    def trajectory_requests(self, actor=None, org_id=None):
        """Pending requests waiting on this member (or on the human), and this member's own requests."""
        if actor:
            org, me = self.require(actor)
        else:
            org, me = self.get(org_id), "human"
        rows = list(org.get("trajectory_requests", {}).values())
        return {"to_answer": [r for r in rows if r["approver"] == me and r["status"] == "pending"],
                "mine": [{k: r.get(k) for k in ("id", "member", "carrier", "status", "file")}
                         for r in rows if r["requester"] == me][-10:]}

    def bindings(self):
        """Which actor sits in which seat, for every organization (used by the Relic App)."""
        with self.db() as db:
            return {r[0]: (r[1], r[2]) for r in db.execute("SELECT actor, org_id, member FROM actors")}

    def unbind(self, actor, org_id=None):
        """Take a session out of its seat in org_id (without org_id: out of every seat it holds). The seat, its role,
        tasks and the protocols stay with the organization; the session keeps its seats elsewhere."""
        actor, _ = self.split_actor(actor)
        seats = [(o, m) for o, m, _ in self.seats_of(actor) if not org_id or o["id"] == org_id]
        with self.db() as db:
            if org_id:
                self._unbind(db, actor, org_id)
            else:
                db.execute("DELETE FROM actors WHERE actor=?", (actor,))
                db.execute("DELETE FROM seats WHERE actor=?", (actor,))
                db.execute("DELETE FROM focus WHERE actor=?", (actor,))
            for org, member in seats:
                self._event(db, org["id"], member, "member.unbound", {"harness": harness_of(actor)})
        org, member = seats[0] if seats else (None, None)
        return {"org_id": org["id"] if org else org_id, "member": member}

    def bind_alias(self, actor, org_id, member):
        """Bind an additional actor key to an existing seat without turnover (used for resumed sessions)."""
        with self.db() as db:
            self._bind(db, actor, org_id, member, main=True)

    # ---------------- messages ----------------
    # Threads work like Slack's, one level deep: a reply's reply_to is always the thread's root message, so answering a
    # reply joins the same thread. Without explicit recipients a reply goes to everyone in the thread so far.
    def _thread_root(self, db, org_id, reply_to):
        """The root id of the thread that a reply to message `reply_to` belongs to; None when it answers no message."""
        text = "" if reply_to is None else str(reply_to).strip().lstrip("#")
        if text in ("", "0"):
            return None
        try:
            parent = int(text)
        except ValueError:
            raise OrgError("reply_to is the id of the message you answer, e.g. 12.")
        row = db.execute("SELECT org_id, reply_to FROM messages WHERE id=?", (parent,)).fetchone()
        if not row or row[0] != org_id:
            raise OrgError("There is no message #%d in this organization to reply to." % parent)
        return row[1] or parent

    def _reply_seat(self, actor, reply_to, org, names):
        """("<actor>#<org id>", the id of the organization written to) when a reply addressed to another organization
        (org=<id or name>, or every recipient named "<org id>/<member>") answers a message kept in an organization the
        session sits in, not in that one; else (None, None).
        A message that reaches a seat from another organization is kept where it arrived, under a number of its own
        there (the copy of a thread reply, or the only record of a message written down to it), so the reply belongs
        in that thread, and its addressee gets a copy (send). 2026-11-24: benchlead answered research-head's #8542
        both ways the message tool describes, and both were refused: #8542 is kept in OrgBench 搭建组, not in 科研部."""
        target = org
        if not target:
            places = {n.split("/", 1)[0] for n in names}
            if not names or len(places) != 1 or not all("/" in n for n in names):
                return None, None
            target = places.pop()
        text = str(reply_to).strip().lstrip("#")
        if not text.isdigit():
            return None, None
        target = next((o["id"] for o in self.list_orgs() if target in (o["id"], o["name"])), target)
        with self.db() as db:
            row = db.execute("SELECT org_id FROM messages WHERE id=?", (int(text),)).fetchone()
        if not row or row[0] == target:
            return None, None
        home = self.scoped(actor, row[0])
        return (home, target) if home else (None, None)

    def _thread_people(self, db, org_id, root):
        """Everyone in a thread so far: the senders and recipients of its root and of each reply, in order of appearance
        ("human" too when the person took part)."""
        people = []
        for sender, recipients in db.execute("SELECT sender, recipients FROM messages WHERE org_id=? AND (id=? OR "
                                             "reply_to=?) ORDER BY id", (org_id, root, root)):
            people += [sender] + json.loads(recipients or "[]")
        return list(dict.fromkeys(people))

    def _thread_heads(self, db, org_id, messages):
        """Give each reply among `messages` the start of its thread: "thread": {id, from, snippet} of the root."""
        roots = sorted({m["reply_to"] for m in messages if m.get("reply_to")})
        if not roots:
            return messages
        heads = {r[0]: {"id": r[0], "from": r[1], "snippet": snippet(r[2])} for r in db.execute(
            "SELECT id, sender, body FROM messages WHERE org_id=? AND id IN (%s)" % ",".join("?" * len(roots)),
            [org_id] + roots)}
        for m in messages:
            if m.get("reply_to") in heads:
                m["thread"] = heads[m["reply_to"]]
        return messages

    def send(self, actor, to, body, episode_id=None, reply_to=None, org=None, recommend=None, within=None,
             executor=None, ask_key=None):
        """reply_to: answer inside the thread of that message; without `to`, everyone in the thread gets it.
        org: the organization to write in when it is not your own (one below yours, or one above it to report).
        Recipients named "<org id>/<member>", the way a message from another organization names its sender, say
        it too. recommend (a message to human): a question to the person with the recommended answer; the message
        says until when (within minutes, at most an hour), and if the person has not answered it by then, the
        executor (default: the asker) gets one notice to go ahead with the recommendation (fire_timers). The same
        question (ask_key, by default its text and recommendation) is asked once while it is open."""
        recommend = " ".join(str(recommend or "").split())
        due = None
        if recommend:
            minutes = ASK_DEFAULT / 60 if within in (None, "") else float(within)
            due = time.time() + max(1.0, min(minutes, ASK_DEFAULT / 60)) * 60
        seated = self.scoped(actor, org) if org else None
        if seated:  # explicit held seat wins before interpreting qualified recipients
            self.set_focus(actor, self.split_actor(seated)[1])
            actor, org = seated, None
        names = [str(n) for n in (to if isinstance(to, list) else ([to] if to else []))]
        home, target = self._reply_seat(actor, reply_to, org, names) if reply_to else (None, None)
        if home:  # it answers a message kept in one of the session's own organizations: answer in that thread there
            if org:
                names = to = [n if "/" in n else qualified(target, n) for n in names]
            self.set_focus(actor, self.split_actor(home)[1])
            actor, org = home, None
        explicit_seat = self.split_actor(actor)[1] is not None
        seat_reply = bool(explicit_seat and reply_to and not org)
        if not seat_reply and not org and names and all("/" in n for n in names):
            places = {n.split("/", 1)[0] for n in names}
            if len(places) != 1:
                raise OrgError("Write to one organization at a time.")
            org, to = places.pop(), [n.split("/", 1)[1] for n in names]
        elif not seat_reply and any("/" in n for n in names):
            raise OrgError("Write to members of another organization in a message of its own (org=<its id>).")
        seated = self.scoped(actor, org) if org and not explicit_seat else None
        if seated:  # an organization the session sits in: write there as its member
            self.set_focus(actor, self.split_actor(seated)[1])
            actor, org = seated, None
        if org:
            own, member, target, way = self.reach(actor, org, up=True)
            if way:
                result = self._send_across(own, member, target, way, to, body, episode_id, reply_to)
                first = self.passed_over(own, target, way)
                if first:  # it goes through: the result says which organization is the first choice
                    from . import i18n
                    if way == "up":
                        result["note"] = i18n.t("send.past_up", org=first["name"], id=first["id"])
                    else:
                        result["note"] = i18n.t("send.past_down", org=first["name"], id=first["id"])
                return result
        org, member = self.require(actor)
        if not body or not body.strip():
            raise OrgError("Empty message.")
        if recommend:
            return self._ask_send(org, member, to, body, recommend, due, executor, ask_key, episode_id)
        body = self.with_quotes(body)  # the person's words it relays carry Relic's check
        # A seat's reply may also name members of another organization this seat can write to (above or below it),
        # not only those already in the thread: they get a copy, as thread participants from elsewhere do.
        reachable, refused = {}, {}
        for name in names if seat_reply else []:
            place, _, other = name.partition("/")
            if not other or place == org["id"]:
                continue
            try:
                _, _, there, way = self.reach(actor, place, up=True)
            except OrgError as error:
                refused[name] = str(error)
                continue
            if way and there.get("status") == "active" and other in there["members"]:
                reachable[name] = (there["id"], other)
            elif way:
                refused[name] = "%s has no member %s" % (there["name"], other)
        with self.db() as db:
            root = self._thread_root(db, org["id"], reply_to)
            people = self._thread_people(db, org["id"], root) if root else []
            external = {}
            for name in people:
                place, _, other = name.partition("/")
                if other and place != org["id"]:
                    try:
                        there = self._load(db, place)
                    except OrgError:
                        continue
                    if there.get("status") == "active" and other in there["members"]:
                        external[name] = (place, other)
            for name, value in reachable.items():
                external.setdefault(name, value)
            if root and not to:
                recipients = [m for m in people if m != member and (m in org["members"] or m == HUMAN or m in external)]
                if not recipients:
                    raise OrgError("Nobody else is in thread #%d; name the recipients with to." % root)
            elif not to or to == ["all"] or to == "all":
                recipients = [m for m in org["members"] if m != member]
            else:
                recipients = list(dict.fromkeys(to if isinstance(to, list) else [to]))
                # "human" is the person: they read and answer in the Relic App 
                unknown = set(recipients) - set(org["members"]) - {HUMAN} - set(external)
                if unknown:
                    reasons = "; ".join("%s: %s" % (n, refused[n]) for n in sorted(unknown) if n in refused)
                    raise OrgError("Unknown members: " + ", ".join(sorted(unknown)) +
                                   (" (%s)" % reasons if reasons else ""))
            if not recipients:
                raise OrgError("No other members yet.")
            hop = self._sender_hop(org["id"], member)
            cur = db.execute("INSERT INTO messages(org_id,sender,recipients,body,episode_id,at,hop,reply_to) "
                             "VALUES(?,?,?,?,?,?,?,?)", (org["id"], member, json.dumps(recipients), body, episode_id,
                                                         now(), hop, root))
            thread = {"reply_to": root} if root else {}
            self._event(db, org["id"], member, "message.sent", dict({"id": cur.lastrowid, "to": recipients}, **thread))
            result = dict({"message_id": cur.lastrowid, "to": recipients}, **thread)
            reached = []
            for recipient in recipients:
                if recipient not in external:
                    continue
                place, other = external[recipient]
                # Keep the reply in this seat's thread, and deliver a copy to a
                # participant who wrote from another organization, as receipts do.
                copied = db.execute("INSERT INTO messages(org_id,sender,recipients,body,episode_id,at,hop,reply_to) "
                                    "VALUES(?,?,?,?,?,?,?,?)", (place, qualified(org["id"], member), json.dumps([other]),
                                    body, None, now(), hop, None))
                self._event(db, place, qualified(org["id"], member), "message.sent",
                            {"id": copied.lastrowid, "to": [other], "from_org": org["id"], "source_reply": cur.lastrowid})
                reached.append(place)
            if reached:
                result["delivered_orgs"] = list(dict.fromkeys(reached))
        self._tell_wakes(result, hop, recipients, [(org["id"], [r for r in recipients if r not in external])] +
                         [(place, [other]) for place, other in (external[r] for r in recipients if r in external)])
        away = self.person_away() if HUMAN in recipients else None
        if away:  # nobody reads it now: the sender does not stop to wait for an answer
            from . import i18n
            result["person_away"] = i18n.t("send.away", why=away_why(away))
        return result

    def _send_across(self, own, member, target, way, to, body, episode_id, reply_to):
        """A message from a member of `own` to members of `target`, an organization below it (way "down") or above it
        (way "up": a report). It is kept in target, from "<own id>/<member>"; recipients there are woken as usual."""
        if not body or not body.strip():
            raise OrgError("Empty message.")
        if episode_id:
            raise OrgError("An episode belongs to one organization: leave episode_id out when you write to another one.")
        sender = qualified(own["id"], member)
        body = self.with_quotes(body)  # the person's words it relays carry Relic's check
        with self.db() as db:
            root = self._thread_root(db, target["id"], reply_to)
            if root and not to:
                recipients = [m for m in self._thread_people(db, target["id"], root) if m in target["members"]]
            elif not to or to == ["all"] or to == "all":
                recipients = list(target["members"])
            else:
                recipients = list(dict.fromkeys(to if isinstance(to, list) else [to]))
                if HUMAN in recipients:
                    raise OrgError("Write to the person (human) in your own organization.")
                unknown = set(recipients) - set(target["members"])
                if unknown:
                    raise OrgError("Unknown members of %s: %s" % (target["name"], ", ".join(sorted(unknown))))
            if not recipients:
                raise OrgError("%s has no members to write to." % target["name"])
            hop = self._sender_hop(own["id"], member)
            cur = db.execute("INSERT INTO messages(org_id,sender,recipients,body,episode_id,at,hop,reply_to) "
                             "VALUES(?,?,?,?,?,?,?,?)", (target["id"], sender, json.dumps(recipients), body, None, now(),
                                                         hop, root))
            thread = {"reply_to": root} if root else {}
            self._event(db, target["id"], sender, "message.sent",
                        dict({"id": cur.lastrowid, "to": recipients, "from_org": own["id"]}, **thread))
            self._event(db, own["id"], member, "organization.reached",
                        {"what": "message", "org": target["id"], "name": target["name"], "way": way,
                         "id": cur.lastrowid, "to": recipients})
        result = dict({"message_id": cur.lastrowid, "to": recipients, "org_id": target["id"]}, **thread)
        self._tell_wakes(result, hop, recipients, [(target["id"], recipients)])
        return result

    def _tell_wakes(self, result, hop, recipients, places):
        """What the sender learns about waking: that the message wakes nobody (the last turn of an exchange), or which
        recipients auto-wake cannot reach and why (wake.not_woken). places: [(organization id, its members)]."""
        last = self._last_hop_note(hop, recipients)
        if last:
            result["wakes_nobody"] = last
            return
        from . import wake
        notes = []
        try:
            for org_id, members in places:
                self.learn_start(org_id, members)
                notes.append(wake.not_woken(self, self.get(org_id), members))
        except Exception:  # the message is sent: a note that cannot be made never fails it
            return
        notes = list(dict.fromkeys(n for n in notes if n))
        if notes:
            result["not_woken"] = " ".join(notes)

    def switched_off(self, org, member=None):
        """{"at", "reason"} of the switch that keeps auto-wake off in org, or for its member's seat: its pause, else
        the event that turned it off."""
        holder = org if member is None else org["members"].get(member) or {}
        if holder.get("pause"):
            return {"at": holder["pause"].get("at") or "", "reason": holder["pause"].get("reason") or ""}
        kind, who = ("organization.auto_wake", ()) if member is None else ("member.auto_wake", (member,))
        with self.db() as db:
            row = db.execute("SELECT at, body FROM events WHERE org_id=? AND kind=?%s ORDER BY seq DESC LIMIT 1" %
                             (" AND member=?" if who else ""), (org["id"], kind) + who).fetchone()
        body = json.loads(row[1] or "{}") if row else {}
        return {"at": row[0], "reason": body.get("reason") or ""} if body.get("on") is False else {"at": "", "reason": ""}

    @staticmethod
    def _last_hop_note(hop, recipients):
        """What a message sent in the last automatically started turn of an exchange tells its sender: it is kept,
        but it wakes nobody (wake.MAX_HOPS). research-head, 2026-11-18: four work handoffs sent that way were taken for
        lost; the send result now tells a message kept from one that also wakes its recipient."""
        from . import i18n, wake
        if hop < wake.MAX_HOPS or not [r for r in recipients if r != HUMAN]:
            return None
        return i18n.t("send.last_hop", hop=hop, max=wake.MAX_HOPS, minutes=wake.DRIVE_QUIET // 60)

    def _work_below(self, own, member, target, op, a):
        if op not in ("task", "doc_read", "drive", "purpose"):
            raise OrgError("In an organization below yours you read documents (doc_read), assign or update tasks "
                           "(task), switch keep-going (drive) and bring its purpose up to date (purpose); the rest "
                           "of its work belongs to its members.")
        if op == "task" and not a.get("task_id") and not a.get("owner"):
            raise OrgError("A task you assign in another organization needs an owner: one of its members.")
        result = self._work(target, qualified(own["id"], member), op, a)
        if op == "task":
            with self.db() as db:
                self._event(db, own["id"], member, "organization.reached",
                            {"what": "task", "org": target["id"], "name": target["name"], "way": "down",
                             "id": result["id"], "title": result["title"], "owner": result["owner"],
                             "status": result["status"]})
        return result

    def _protocol_below(self, own, member, target, op, a):
        """A protocol issued by a member of an organization above: it takes effect in target directly, and only an
        organization above can revise or retire it. downward=true binds the organizations below target too."""
        if alpha.on():  # [Alpha rules]
            raise OrgError("Cross-organization protocols are disabled in this single-organization experiment.")
        if op == "list":
            return self._protocol_detail(target, a["protocol_id"]) if a.get("protocol_id") else self._protocol_list(target)
        if op != "propose":
            raise OrgError("In an organization below yours you issue protocols (propose: they take effect there "
                           "directly) and list them; votes and use belong to its members.")
        alpha.require_writable()
        lock = self.protocol_lock(target)
        if lock:
            raise OrgError(self.lock_text(lock))
        strength = a.get("strength", "weak")
        if strength not in ("weak", "strong"):
            raise OrgError("strength: weak (guidance) or strong (executable rules).")
        if not a.get("title") or not a.get("rationale"):
            raise OrgError("A protocol needs a title and a rationale grounded in what happened.")
        evidence = a.get("evidence") or []
        retire_target, supersedes = a.get("retire_target"), a.get("supersedes")
        rules, summary = [], None
        if not retire_target:
            if strength == "weak":
                if a.get("rules"):
                    raise OrgError("Weak protocols carry guidance only; use strength strong for rules.")
                if not all(isinstance(a.get(k), str) and a[k].strip() for k in ("guidance", "trigger")):
                    raise OrgError("A weak protocol needs guidance and a trigger (when it applies).")
                if not evidence:
                    raise OrgError("Point to the evidence behind it: episode ids, message ids, task ids, files or commits.")
            else:
                ep = own["episodes"].get(a.get("episode_id"))
                if not ep or ep["status"] != "closed" or member not in ep["reflections"]:
                    raise OrgError("A strong protocol is issued from a closed episode of your own organization after "
                                   "you reflected on it.")
                no_member_checks(a.get("rules"))
                rules, summary = self.prepare_rules(a.get("rules"), a.get("summary_for_person"), target, a["title"])
        sender = qualified(own["id"], member)
        issued = {"org": own["id"], "name": own["name"], "member": member}
        with self.change(target["id"]) as (org, db):
            for ref in (retire_target, supersedes):
                if ref and ((org["protocols"].get(ref) or {}).get("issued_by") or {}).get("person"):
                    raise OrgError("%s was issued by the person; only the person can retire it." % ref)
            if retire_target and org["protocols"].get(retire_target, {}).get("status") != "active":
                raise OrgError("Retiring needs an active protocol of %s." % target["name"])
            parent = org["protocols"].get(supersedes) if supersedes else None
            if supersedes and (not parent or parent["status"] != "active"):
                raise OrgError("A revision must supersede an active protocol of %s." % target["name"])
            org["counters"]["protocol"] += 1
            pid = "P%d" % org["counters"]["protocol"]
            p = {"id": pid, "title": a["title"], "rationale": a["rationale"], "strength": strength,
                 "guidance": a.get("guidance", ""), "trigger": a.get("trigger", ""), "scope": a.get("scope", ""),
                 "rules": rules if strength == "strong" else [], "evidence": evidence,
                 "episode_id": a.get("episode_id"), "supersedes": supersedes, "retire_target": retire_target,
                 "version": (parent["version"] + 1) if parent else 1, "author": sender, "issued_by": issued,
                 "inherit": bool(a.get("inherit", a.get("downward"))), "downward": bool(a.get("inherit", a.get("downward"))),
                 "status": "active", "votes": {}, "uses": [],
                 "created_at": now(), "activated_at": now()}
            if summary:
                p["summary_for_person"] = summary
            if retire_target:
                org["protocols"][retire_target].update(status="retired", retired_at=now(), retired_by=pid)
                p["status"] = "enacted"
            elif parent:
                parent.update(status="superseded", superseded_by=pid)
            org["protocols"][pid] = p
            self._event(db, target["id"], sender, "protocol.activated",
                        {"id": pid, "strength": strength, "issued_by": issued,
                         **({"retire_target": retire_target} if retire_target else {})})
            if p["status"] == "active":
                self._copy_to_person(db, org, p)
            if retire_target or supersedes:  # the members' own proposals on it close: it changed from above
                self._close_rivals(org, db, retire_target or supersedes)
        with self.db() as db:
            self._event(db, own["id"], member, "organization.reached",
                        {"what": "protocol", "org": target["id"], "name": target["name"], "way": "down", "id": pid,
                         "title": p["title"], **({"retire_target": retire_target} if retire_target else {})})
        return p

    def _use_from_below(self, own, member, target, a):
        """A member records its use of a protocol that binds it from an organization above."""
        if alpha.on():  # [Alpha rules]
            raise OrgError("Cross-organization protocols are disabled in this single-organization experiment.")
        p = (target.get("protocols") or {}).get(a.get("protocol_id"))
        if not p or p.get("status") != "active" or not inherits(p):
            raise OrgError("From an organization below you record the use of an active protocol of %s that binds "
                           "downward." % target["name"])
        if a.get("outcome") not in ("followed", "deviated", "inapplicable") or not a.get("note"):
            raise OrgError("use needs outcome (followed, deviated, inapplicable) and a note on the concrete work.")
        with self.change(target["id"]) as (org, db):
            org["protocols"][p["id"]]["uses"].append({"by": qualified(own["id"], member), "outcome": a["outcome"],
                                                      "note": a["note"][:500], "at": now()})
            self._event(db, target["id"], qualified(own["id"], member), "protocol.used",
                        {"id": p["id"], "outcome": a["outcome"], "from_org": own["id"]})
            return {"id": p["id"], "uses": len(org["protocols"][p["id"]]["uses"])}

    def _protocol_list(self, org):
        listed = {pid: dict({k: p[k] for k in ("title", "strength", "status", "version", "author", "downward",
                                                "issued_by", "supersedes", "retire_target", "retired_by")
                             if p.get(k) is not None},
                            inherit=inherits(p), **({"check": True} if has_check(p) else {}),
                            **({"closed": self.gone_text(p["closed"])} if p.get("closed") else {}))
                  for pid, p in org["protocols"].items()}
        lineage = self.inheritance(org)
        for above, p in lineage["inherited"]:
            listed["%s/%s" % (above["id"], p["id"])] = dict({"title": p["title"], "strength": p["strength"],
                                                              "status": p["status"], "version": p["version"],
                                                              "from": above["name"], "inherit": True},
                                                             **({"check": True} if has_check(p) else {}))
        for above, p, level, by, how in lineage["replaced"]:
            listed["%s/%s" % (above["id"], p["id"])] = {"title": p["title"], "strength": p["strength"],
                                                         "status": how, "version": p["version"], "from": above["name"],
                                                         "by": "%s/%s" % (level["id"], by), "at": level["name"]}
        return {pid: alpha.hidden(p) for pid, p in listed.items() if not alpha.frozen() or p["status"] == "active"}

    def _protocol_detail(self, org, ref):
        """One protocol in full, to review it before a vote: its rules with their code and examples, its note for the
        person, votes and uses. ref: one of this organization's (P3) or of an organization above ("<org id>/P3")."""
        ref = str(ref or "").strip()
        owner, pid = org, ref
        if "/" in ref:
            place, _, pid = ref.partition("/")
            owner = next((above for above in self.ancestors(org) if above["id"] == place), None)
            if owner is None:
                raise OrgError("%s is not a protocol of an organization above this one." % ref)
        p = (owner.get("protocols") or {}).get(pid)
        if not p or (alpha.frozen() and p["status"] != "active"):
            raise OrgError("Unknown protocol %s (protocol op=list shows them)." % ref)
        return alpha.hidden(dict(p, ref=ref, org=owner["id"], org_name=owner["name"], inherit=inherits(p)))

    # ---------------- check rules: proposing one ----------------
    def prepare_rules(self, rules, summary, org, title):
        """A strong protocol's rules as they are kept, and its summary_for_person. A check rule is checked in full: its
        code loads (standard library only, a check function), every example is a call the rule covers and comes out as
        expected, and the code's sha256 is recorded. A protocol with a check rule needs summary_for_person in the
        person's language. Raises OrgError naming what to fix. Runs programs: call it outside a write transaction."""
        validate_rules(rules)
        if not any(rule["effect"] == "check" for rule in rules):
            return rules, (summary.strip() if isinstance(summary, str) and summary.strip() else None)
        summary = person_summary(summary)
        base = {"tool": "", "input": {}, "member": "", "role": "", "harness": "", "org_id": org["id"],
                "org_name": org["name"], "protocol_id": "P%d" % (org["counters"]["protocol"] + 1),
                "protocol_title": title, "recent": []}
        prepared, jobs, where = [], [], []
        for index, rule in enumerate(rules, 1):
            rule = {k: v for k, v in rule.items() if k != "code_sha256"}  # recorded here, never taken from the caller
            if rule["effect"] == "check":
                problem = checker.problems(rule["code"])
                if problem:
                    raise OrgError("Rule %d (check): %s" % (index, problem))
                rule.update(on_error=rule.get("on_error") or "allow", code_sha256=checker.sha256(rule["code"]))
                for n, example in enumerate(rule["examples"], 1):
                    call = self._example_call(example["call"], base)
                    if is_relic_tool(call["tool"]) or call["tool"] in RELIC_TOOLS:
                        raise OrgError("Rule %d (check), example %d calls %s, one of Relic's own tools: Relic never "
                                       "runs a check program on its own tools, so this call never reaches it. Give "
                                       "examples of calls the rule covers." % (index, n, call["tool"]))
                    if not example_in_scope(rule, call):
                        raise OrgError("Rule %d (check), example %d: the rule does not cover this call (it covers %s), "
                                       "so its program would never see it. Give examples of calls the rule covers."
                                       % (index, n, scope_text(rule)))
                    jobs.append((rule["code"], call))
                    where.append((index, n, example["expect"]))
            prepared.append(rule)
        wrong = []
        for (index, n, expect), result in zip(where, checker.run_many(jobs)):
            if "error" in result:
                wrong.append("rule %d, example %d: the program failed (%s): %s" % (index, n, result["error"],
                                                                                    result["detail"]))
            elif result["decision"] != expect:
                wrong.append("rule %d, example %d expects %s; check() answered %s%s" % (
                    index, n, expect, result["decision"], (" (reason: %s)" % result["reason"]) if result["reason"] else ""))
        if wrong:
            raise OrgError("The check program does not do what its examples say, so nothing was proposed:\n- %s\nFix "
                           "the code or the examples and propose it again." % "\n- ".join(wrong))
        return prepared, summary

    @staticmethod
    def _example_call(raw, base):
        """An example's call as the hook would give it: what it leaves out taken from base, tool and input in the shared
        vocabulary (normalize), recent calls in the hook's shape, every time in both forms (ISO text and seconds)."""
        call = dict(base, **raw)
        data = call.get("input") if isinstance(call.get("input"), dict) else {}
        call["tool"], call["input"] = normalize(str(call.get("tool") or ""), data)
        enabled = alpha.on()
        recent = []
        for item in call.get("recent") or []:
            if not isinstance(item, dict):
                continue
            tool, _ = normalize(str(item.get("tool") or ""), {})
            if enabled and (is_relic_tool(tool) or tool in RELIC_TOOLS):
                continue
            entry = dict(item, tool=short_tool(tool), summary=str(item.get("summary") or ""),
                         failed=bool(item.get("failed")), kind=item.get("kind") or activity_kind(tool))
            if enabled and tool == "Bash":
                entry["summary"] = entry["summary"][:alpha.BASH_SUMMARY_LIMIT]
            recent.append(checker.both_times(entry, "at", "ts"))
        call["recent"] = recent[:checker.RECENT]
        edits = [entry["ts"] for entry in recent if entry["kind"] == "edit" and entry["ts"] is not None
                 and not (enabled and entry["failed"])]
        checker.both_times(call, "last_edit_at", "last_edit_ts", default=max(edits) if edits else None)
        return checker.both_times(call, "now", "now_ts", default=time.time())

    def _sender_hop(self, org_id, member):
        """A message sent during an automatically started turn carries that turn's wake depth (wake.MAX_HOPS)."""
        path = self.path.parent / "runs" / ("%s-%s.json" % (org_id, member))
        for attempt in range(20):
            try:
                state = json.loads(path.read_text(encoding="utf-8"))
                break
            except PermissionError:  # Windows: the runner is replacing the file this instant
                time.sleep(0.05)
            except (OSError, ValueError):
                return 0
        else:
            return 0
        return int(state.get("wake_hop") or 0) if state.get("status") == "running" else 0

    def unread(self, actor, mark=True, limit=20, message_id=None):
        """Unread messages to the session in every seat it holds ("<actor>#<org id>": in that seat only), oldest
        first. message_id selects one addressed message whether read or unread; limit=None removes the page limit.
        A message that reached a seat other than the main one carries org_id and org_name: answer it there."""
        seats = self.seats_of(actor)
        if not seats:
            return []
        out = []
        with self.db() as db:
            for org, member, main in seats:
                # Filter by recipient before taking `limit`: messages to other members are never marked read by this
                # one, so a LIMIT in SQL could fill up with them and hide this member's own messages.
                condition = ("m.id=?" if message_id is not None else """m.sender<>? AND NOT EXISTS
                    (SELECT 1 FROM reads r WHERE r.org_id=m.org_id AND r.message_id=m.id AND r.member=?)""")
                parameters = (message_id,) if message_id is not None else (member, member)
                rows = db.execute("""SELECT m.id, m.sender, m.recipients, m.body, m.episode_id, m.at, m.reply_to
                    FROM messages m WHERE m.org_id=? AND m.recipients LIKE ? AND """ + condition + " ORDER BY m.id",
                                  (org["id"], "%" + json.dumps(member) + "%") + parameters).fetchall()
                found = 0
                for mid, sender, recipients, body, ep, at, reply_to in rows:
                    rec = json.loads(recipients)
                    if member not in rec:
                        continue
                    m = {"id": mid, "from": sender, "to": rec, "body": body, "episode_id": ep, "at": at,
                         "reply_to": reply_to, "_seat": (org["id"], member)}
                    if "/" in sender:  # a member of another organization: say which
                        m["from_org"] = self.org_names(db, [sender])[sender]
                    if not main:
                        m.update(org_id=org["id"], org_name=org["name"])
                    out.append(m)
                    found += 1
                    if limit is not None and found >= limit:
                        break
            out = sorted(out, key=lambda m: m["id"])[:limit]
            read = {}
            for m in out:
                read.setdefault(m["_seat"], []).append(m["id"])
            for (org_id, member), ids in read.items():
                if mark:
                    for mid in ids:
                        db.execute("INSERT OR IGNORE INTO reads VALUES(?,?,?,?)", (org_id, mid, member, now()))
                    self._event(db, org_id, member, "message.read", {"ids": ids})
                self._thread_heads(db, org_id, [m for m in out if m["_seat"][0] == org_id])  # a reply names its thread
            for m in out:
                m["seat"] = m.pop("_seat")[1]
        return out

    def history(self, org_id, limit=30, after=0):
        """The latest `limit` messages, oldest first; with `after`, the first `limit` messages after that id (the
        Relic App adds them as they come). reply_to: the thread's root for a reply, else None."""
        with self.db() as db:
            if after:
                rows = db.execute("SELECT id,sender,recipients,body,at,reply_to FROM messages WHERE org_id=? AND id>? "
                                  "ORDER BY id LIMIT ?", (org_id, after, limit)).fetchall()
            else:
                rows = list(reversed(db.execute("SELECT id,sender,recipients,body,at,reply_to FROM messages WHERE "
                                                "org_id=? ORDER BY id DESC LIMIT ?", (org_id, limit)).fetchall()))
        return [{"id": r[0], "from": r[1], "to": json.loads(r[2]), "body": r[3], "at": r[4], "reply_to": r[5]}
                for r in rows]

    def unread_by_member(self, org_id, skip_prefix=None):
        """{member: [{id, sender, body, hop, at, reply_to}, ...]} over unread messages, oldest first; bodies starting with
        skip_prefix (automatic receipts) are left out."""
        with self.db() as db:
            rows = db.execute("SELECT id, sender, recipients, body, COALESCE(hop, 0), at, reply_to FROM messages "
                              "WHERE org_id=? ORDER BY id", (org_id,)).fetchall()
            read = {(r[0], r[1]) for r in db.execute("SELECT message_id, member FROM reads WHERE org_id=?", (org_id,))}
        out = {}
        for mid, sender, recipients, body, hop, at, reply_to in rows:
            if skip_prefix and (body or "").startswith(skip_prefix):
                continue
            for member in json.loads(recipients):
                if member != sender and (mid, member) not in read:
                    out.setdefault(member, []).append({"id": mid, "sender": sender, "body": body, "hop": hop, "at": at,
                                                       "reply_to": reply_to})
        return out

    def unread_counts(self, org_id):
        """{member: number of unread messages}: the lengths of unread_by_member(org_id), without loading message
        bodies or building an entry for every unread message (the organization snapshot needs only the counts).
        The same people are written to, and have read, again and again, so equal messages are counted together: going
        through 6500 messages and their 215000 read marks one by one took 260 ms, this takes 50."""
        with self.db() as db:
            rows = db.execute("SELECT id, sender, recipients FROM messages WHERE org_id=?", (org_id,)).fetchall()
            read = dict(db.execute("SELECT message_id, group_concat(member, char(31)) FROM reads WHERE org_id=? "
                                   "GROUP BY message_id", (org_id,)))
        same = {}
        for mid, sender, recipients in rows:
            key = (sender, recipients, read.get(mid))
            same[key] = same.get(key, 0) + 1
        counts, people = {}, {}
        for (sender, recipients, readers), n in same.items():
            if recipients not in people:
                people[recipients] = json.loads(recipients)
            readers = set(readers.split("\x1f")) if readers else ()
            for member in people[recipients]:
                if member != sender and member not in readers:
                    counts[member] = counts.get(member, 0) + n
        return counts

    def sent_since(self, org_id, member, since, skip_prefix=None):
        """Recipients of the messages a member sent at or after `since` (an ISO time from now()); bodies starting with
        skip_prefix (automatic receipts) are left out."""
        with self.db() as db:
            rows = db.execute("SELECT recipients, body FROM messages WHERE org_id=? AND sender=? AND at>=?",
                              (org_id, member, since)).fetchall()
        return {m for r in rows if not (skip_prefix and (r[1] or "").startswith(skip_prefix)) for m in json.loads(r[0])}

    def send_as(self, org_id, member, to, body, hop=0, relayed=False, via=None, reply_to=None):
        """A message written on a seat's behalf by the plugin itself: an automatic receipt after a woken turn, or
        (relayed) the reply of a chat member that has no Relic tools, carrying the depth of the turn that wrote it.
        via="human": the person brought the reply over (forward_reply). reply_to: a reply inside the thread of that
        message (see send); without `to`, everyone in the thread gets it."""
        org = self.get(org_id)
        if not (body or "").strip():
            return None
        with self.db() as db:
            root = self._thread_root(db, org_id, reply_to)
            if root and not to:
                to = self._thread_people(db, org_id, root)
            wanted = list(dict.fromkeys(to or []))
            recipients = [m for m in wanted if (m in org["members"] or m == HUMAN) and m != member]
            how = {"relayed": True} if relayed else {"automatic": True}
            first = None
            if recipients:
                cur = db.execute("INSERT INTO messages(org_id,sender,recipients,body,episode_id,at,hop,reply_to) "
                                 "VALUES(?,?,?,?,?,?,?,?)", (org_id, member, json.dumps(recipients), body, None,
                                                             now(), int(hop or 0), root))
                self._event(db, org_id, member, "message.sent", dict(
                    {"id": cur.lastrowid, "to": recipients}, **how,
                    **({"via": via} if via else {}), **({"reply_to": root} if root else {})))
                first = cur.lastrowid
            # a member of another organization that wrote here (a receipt goes back to it) gets it in its own
            # organization, from "<this organization>/<member>"
            for name in wanted:
                place, _, other = str(name).partition("/")
                if not other or place == org_id:
                    continue
                try:
                    there = self._load(db, place)
                except OrgError:
                    continue
                if other not in there["members"]:
                    continue
                cur = db.execute("INSERT INTO messages(org_id,sender,recipients,body,episode_id,at,hop,reply_to) "
                                 "VALUES(?,?,?,?,?,?,?,?)", (place, qualified(org_id, member), json.dumps([other]),
                                                             body, None, now(), int(hop or 0), None))
                self._event(db, place, qualified(org_id, member), "message.sent",
                            dict({"id": cur.lastrowid, "to": [other], "from_org": org_id}, **how))
                first = first or cur.lastrowid
            return first

    def mark_read(self, org_id, member, ids):
        """Messages the plugin handed to a member that cannot call inbox (a chat member's turn carried their text)."""
        ids = [int(i) for i in ids]
        if not ids:
            return
        with self.db() as db:
            for mid in ids:
                db.execute("INSERT OR IGNORE INTO reads VALUES(?,?,?,?)", (org_id, mid, member, now()))
            self._event(db, org_id, member, "message.read", {"ids": ids, "relayed": True})

    def set_seat_fields(self, org_id, member, **fields):
        """Bookkeeping the plugin keeps on a seat (a chat member's introduction having been given, for one)."""
        with self.change(org_id) as (org, db):
            if member not in org["members"]:
                raise OrgError("Unknown member " + member)
            org["members"][member].update(fields)

    # A ChatGPT chat's replies stay in the ChatGPT window (chat.py): each one waits on its seat until the person
    # forwards it in the Relic App.
    WAITING = "replies_waiting"

    def note_hidden_reply(self, org_id, member, to, ids, hop=0):
        """Record a reply only the person can see, with the members it answers (to) and the depth of its turn."""
        with self.change(org_id) as (org, db):
            seat = org["members"][member]
            waiting = seat.setdefault(self.WAITING, [])
            waiting.append({"to": list(to), "ids": list(ids), "hop": int(hop or 0), "at": time.time()})
            del waiting[:-20]
            self._event(db, org_id, member, "message.reply_waiting", {"answers": list(ids), "to": list(to)})

    def forward_reply(self, org_id, member, to, body):
        """The person forwards a chat member's reply they copied from its chat: it becomes the member's message to `to`,
        at the depth of the oldest reply waiting on the seat, which it settles. Returns the message id."""
        org = self.get(org_id)
        if member not in org["members"]:
            raise OrgError("Unknown member " + member)
        waiting = org["members"][member].get(self.WAITING) or []
        mid = self.send_as(org_id, member, to, body, hop=waiting[0]["hop"] if waiting else 0, relayed=True, via="human")
        if mid is None:
            raise OrgError("Paste the reply and pick who gets it.")
        if waiting:
            with self.change(org_id) as (org, db):
                seat = org["members"][member]
                seat[self.WAITING] = (seat.get(self.WAITING) or [])[1:]
        return mid

    @staticmethod
    def _member_pause(on, until, by, reason):
        """Whether switching off is a member's pause, which ends by itself: a member said who (by) or until when, or
        gave a reason of its own (an older plugin's way). The person's switches (the Relic App gives no reason; Stop,
        Stop all and their resumes give PERSON_REASONS) end with the person's next message instead."""
        return not on and (until is not None or by != HUMAN or
                           bool(reason and not str(reason).startswith(PERSON_REASONS)))

    def _pause(self, db, kind, key, until, by, reason):
        """A member's pause: it ends at the time until names, once the Codex limit has really reset (quota:codex), or
        once the person has left the computer (idle). Without until it does not end by itself: its pauser is asked
        every PAUSE_DEFAULT whether the reason is still there (chief, 2026-11-14: a soft stop gets a review, never a
        blind restart)."""
        end = pause_end(until, time.time())
        pause = {"id": short_id("p_"), "at": now(), "until": iso(end), "by": by,
                 "reason": str(reason or "").strip()[:500]}
        db.execute("INSERT OR REPLACE INTO timers(kind, key, due, ref) VALUES(?, ?, ?, ?)",
                   (kind, key, end, pause["id"]))
        if until is None:
            pause["review"] = True
        elif until in ("quota:codex", "idle"):
            pause["wait_for"] = until
        return pause

    def set_auto_wake(self, org_id, on, reason="", until=None, by=HUMAN):
        """Organization-wide switch for automatic wake-ups (on unless the person turns it off in the Relic App, or
        Stop all does; the person's next message after a Stop turns it back on: monitor.back_to_work). A member who
        turns it off pauses it: until when (until, see pause_end; by default PAUSE_DEFAULT), then fire_timers turns it
        back on and tells the member."""
        with self.change(org_id) as (org, db):
            org["auto_wake"] = bool(on)
            body = dict({"on": bool(on)}, **({"reason": reason} if reason else {}))
            org.pop("pause", None)
            db.execute("DELETE FROM timers WHERE kind='wake' AND key=?", (org_id,))
            if self._member_pause(on, until, by, reason):
                org["pause"] = self._pause(db, "wake", org_id, until, by, reason)
                body.update(until=org["pause"]["until"], by=by)
            self._event(db, org_id, "human" if by == HUMAN else by, "organization.auto_wake", body)

    def set_seat_auto_wake(self, org_id, member, on, reason="", until=None, by=HUMAN):
        """One seat's switch for automatic wake-ups (wake.wakeable reads it); the person's Stop in the Relic window
        turns it off for every seat of the stopped session, and the person's next message (monitor.back_to_work) or
        Resume turns back on what Stop turned off. A member who turns it off pauses it (see set_auto_wake)."""
        with self.change(org_id) as (org, db):
            seat = org["members"].get(member)
            if seat is None:
                raise OrgError("No member %s in %s" % (member, org["name"]))
            seat["auto_wake"] = bool(on)
            body = {"on": bool(on), "reason": reason}
            seat.pop("pause", None)
            key = "%s/%s" % (org_id, member)
            db.execute("DELETE FROM timers WHERE kind='seat' AND key=?", (key,))
            if self._member_pause(on, until, by, reason):
                seat["pause"] = self._pause(db, "seat", key, until, by, reason)
                body.update(until=seat["pause"]["until"], by=by)
            self._event(db, org_id, member, "member.auto_wake", body)

    # ---------------- keep-going (持续推进) ----------------
    # Hongyi, 2026-11-07: members finish a step and stop; "I want them to go on by themselves: when a step is done they
    # tell the head, and the head goes on with the next step." Keep-going names a driver (default: the leader) and the
    # person's standing instruction; wake.drive_check sends the driver a notice when the organization and the ones below
    # it have gone quiet with work unfinished.
    def _apply_drive(self, db, org, on, goal=None, driver=None, by=HUMAN, reason="", until=None):
        drive = dict(org.get("drive") or {})
        drive.pop("resume_at", None)
        drive.pop("pause", None)
        db.execute("DELETE FROM timers WHERE kind='drive' AND key=?", (org["id"],))
        if self._member_pause(on, until, by, reason):  # a member's pause of keep-going, like auto-wake's
            drive["pause"] = self._pause(db, "drive", org["id"], until, by, reason)
            if not drive["pause"].get("review"):
                drive["resume_at"] = drive["pause"]["until"]
        if on:
            driver = driver or drive.get("driver") or org.get("leader") or next(iter(org["members"]), None)
            if driver not in org["members"]:
                raise OrgError("Unknown member %s; the driver is a member of %s." % (driver, org["name"]))
            goal = (drive.get("goal") or "") if goal is None else str(goal)
            if not goal.strip():
                raise OrgError("Keep-going needs the goal the organization keeps working toward (goal), in the "
                               "person's words where you have them.")
            drive.update(on=True, goal=goal.strip()[:2000], driver=driver, set_by=by, set_at=now())
            for key in ("off_reason", "unreachable_at"):
                drive.pop(key, None)
            db.execute("INSERT OR REPLACE INTO drive(org_id, next_check) VALUES(?, 0)", (org["id"],))
        else:
            drive.update(on=False, set_by=by, set_at=now())
            if reason:
                drive["off_reason"] = str(reason).strip()[:500]
            db.execute("DELETE FROM drive WHERE org_id=?", (org["id"],))
        org["drive"] = drive
        self._event(db, org["id"], by, "organization.drive", dict(
            {"on": bool(on), "driver": drive.get("driver")}, **({"reason": drive["off_reason"]}
                                                                 if not on and drive.get("off_reason") else {}),
            **({"until": drive["resume_at"]} if drive.get("resume_at") else {})))
        return drive

    def set_drive(self, org_id, on, goal=None, driver=None, by=HUMAN, reason="", until=None):
        """Switch keep-going on (goal: what the organization keeps working toward; driver: who gets the notices) or
        off: the person in the Relic App, or a member acting on the person's word (work op=drive), whose pause ends
        by itself (until, see pause_end)."""
        with self.change(org_id) as (org, db):
            if org.get("status") != "active":
                raise OrgError("%s is not active." % org["name"])
            return self._apply_drive(db, org, on, goal, driver, by, reason, until)

    # ---------------- pauses that end, questions that run out (the person, 2026-11-12/14) ----------------
    # 「你得先知道我为什么停然后再根据我的痛点做处理」「我不是所有时间全都在电脑前面的，我不看就不动」: a member's pause
    # ends at the time it names (PAUSE_DEFAULT when it names none), and a question to the person runs out after an
    # hour, when the asker goes ahead with its recommendation. wake.drive_due runs fire_timers on every dispatch and
    # arms the delayed background check for next_timer, so it happens with nobody at work too.
    SCAN_EVERY = 600
    LEASE = 60  # a claimed timer comes again after this if its process died before finishing it
    AWAY_LOOK = 300  # while a question to the person is open, whether the person has left the computer is looked at this often

    def next_timer(self, now_ts=None):
        """When the next pause or question is due: what the delayed background check is armed for. The scan of old
        switch-offs is not one: it runs when members' hooks do, and never keeps a background check coming by itself.
        An open question brings a check every AWAY_LOOK seconds: it stops waiting once the person has left."""
        with self.db() as db:
            row = db.execute("SELECT MIN(due) FROM timers WHERE kind<>'scan'").fetchone()
            asking = db.execute("SELECT 1 FROM timers WHERE kind='ask' LIMIT 1").fetchone() is not None
        due = row[0] if row and row[0] is not None else None
        if asking:
            look = (time.time() if now_ts is None else now_ts) + self.AWAY_LOOK
            due = look if due is None else min(due, look)
        return due

    def fire_timers(self, now_ts=None):
        """End the pauses and questions whose time has come. Each due timer is claimed for LEASE seconds (two processes
        never take the same one), then acted on in one transaction with the record it belongs to, the notice it sends
        and its own removal or re-arming: a failure leaves everything as it was and the timer comes again when the
        lease runs out; a timer whose record changed meanwhile (switched back on, paused anew, answered) does nothing.
        Every SCAN_EVERY seconds it also gives an end to switches an older plugin turned off without one."""
        now_ts = time.time() if now_ts is None else now_ts
        with self.db() as db:  # every hook asks: nothing due costs one read, no write lock
            asking = db.execute("SELECT 1 FROM timers WHERE kind='ask' AND due>? LIMIT 1", (now_ts,)).fetchone()
        if asking and self.person_away(now_ts):  # nobody to answer: the open questions are due now (_ask_ran_out)
            with self.db() as db:
                db.execute("UPDATE timers SET due=? WHERE kind='ask' AND due>?", (now_ts, now_ts))
        with self.db() as db:
            nothing_due = db.execute("SELECT 1 FROM timers WHERE due<=? LIMIT 1", (now_ts,)).fetchone() is None
            scanned = db.execute("SELECT 1 FROM timers WHERE kind='scan'").fetchone() is not None
        if nothing_due:
            return [] if scanned else self._scan_pauses(now_ts)
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            due = db.execute("SELECT kind, key, ref FROM timers WHERE due<=? ORDER BY due", (now_ts,)).fetchall()
            db.execute("UPDATE timers SET due=? WHERE due<=?", (now_ts + self.LEASE, now_ts))
        done = []
        for kind, key, ref in due:
            try:
                result = self._fire(kind, key, ref, now_ts)
            except Exception as error:  # nothing was half done: the lease runs out and it comes again
                result = {"kind": kind, "key": key, "error": str(error)[:200]}
            if result:
                done.append(result)
        if not any(kind == "scan" for kind, _, _ in due) and self._never_scanned():
            done += self._scan_pauses(now_ts)
        return done

    def _never_scanned(self):
        with self.db() as db:
            return db.execute("SELECT 1 FROM timers WHERE kind='scan'").fetchone() is None

    @staticmethod
    def _still(db, kind, key, ref):
        """Whether the claimed timer is still the one in the store (not replaced by a new pause or question, not
        cancelled)."""
        row = db.execute("SELECT ref FROM timers WHERE kind=? AND key=?", (kind, key)).fetchone()
        return bool(row) and row[0] == ref

    @staticmethod
    def _rearm_in(db, kind, key, ref, due):
        db.execute("UPDATE timers SET due=? WHERE kind=? AND key=? AND ref=?", (due, kind, key, ref))

    @staticmethod
    def _holder(org, kind, member):
        """(the record a pause sits on, whether its switch is still off, its name for notices)."""
        if kind == "wake":
            return org, not org.get("auto_wake", True), org["name"]
        if kind == "seat":
            seat = org["members"].get(member) or {}
            return seat, not seat.get("auto_wake", True), "%s / %s" % (org["name"], member)
        drive = org.get("drive") or {}
        return drive, not drive.get("on") and bool((drive.get("goal") or "").strip()), org["name"]

    def _fire(self, kind, key, ref, now_ts):
        if kind == "scan":
            return {"kind": "scan", "found": self._scan_pauses(now_ts)}
        if kind == "ask":
            return self._ask_ran_out(key, ref)
        if kind not in ("wake", "seat", "drive"):
            return None
        from . import i18n, monitor
        org_id, _, member = key.partition("/")
        # What the pause waits for is looked at before the write (usage data, the person at the computer).
        peek = (self._holder(self.get(org_id), kind, member)[0] or {}).get("pause") or {}
        wait_for = peek.get("wait_for") if peek.get("id") == ref else None
        limits = codex_limits() if wait_for == "quota:codex" else {}
        away = presence().get("at_computer") is False if wait_for == "idle" else None
        stopped = monitor.stopped()
        with self.change(org_id) as (org, db):
            if not self._still(db, kind, key, ref):
                return None
            holder, still_off, name = self._holder(org, kind, member)
            pause = holder.get("pause") or {}
            if org.get("status") != "active" or not still_off or pause.get("id") != ref:
                db.execute("DELETE FROM timers WHERE kind=? AND key=? AND ref=?", (kind, key, ref))
                return None
            if stopped:  # the person's Stop or Stop all is in force: it goes first
                self._rearm_in(db, kind, key, ref, now_ts + 600)
                return {"kind": kind, "key": key, "outcome": "held by the person's stop"}
            if pause.get("review"):  # no end was named: ask the pauser again, never restart blindly
                self._rearm_in(db, kind, key, ref, now_ts + PAUSE_DEFAULT)
                self._tell_pauser(db, pause, i18n.t("pause.review", what=name, reason=pause.get("reason") or "-",
                                                    at=pause.get("at")))
                return {"kind": kind, "key": key, "outcome": "review"}
            if wait_for == "quota:codex":
                resets = float(limits.get("resets_at") or 0)
                later_reset = resets > (epoch(pause.get("until")) or 0) + 60
                low_use = limits.get("used_percent") is not None and float(limits["used_percent"]) < 50
                window_over = bool(resets) and now_ts >= resets + QUOTA_GRACE  # no newer reading: see QUOTA_GRACE
                if not (later_reset or low_use or window_over):
                    self._rearm_in(db, kind, key, ref, now_ts + 1800)
                    return {"kind": kind, "key": key, "outcome": "quota not reset yet"}
            if wait_for == "idle" and not away:
                self._rearm_in(db, kind, key, ref, now_ts + 300)
                return {"kind": kind, "key": key, "outcome": "person at the computer"}
            why = self._ended(pause)
            if kind == "drive":
                self._apply_drive(db, org, True, by=SYSTEM)
            else:
                holder["auto_wake"] = True
                holder.pop("pause", None)
                db.execute("DELETE FROM timers WHERE kind=? AND key=? AND ref=?", (kind, key, ref))
                if kind == "wake":
                    self._event(db, org_id, "human", "organization.auto_wake", {"on": True, "reason": why})
                else:
                    self._event(db, org_id, member, "member.auto_wake", {"on": True, "reason": why})
            self._tell_pauser(db, pause, i18n.t("pause.ended", what=name, reason=pause.get("reason") or "-",
                                                at=pause.get("at")))
            return {"kind": kind, "key": key, "outcome": "ended"}

    @staticmethod
    def _ended(pause):
        return "pause ended at %s (set by %s at %s: %s)" % (pause.get("until"), pause.get("by"), pause.get("at"),
                                                            (pause.get("reason") or "no reason given")[:200])

    def _tell_pauser(self, db, pause, text):
        """The member who paused hears of it in its own organization, in the same transaction as the change."""
        place, _, name = str(pause.get("by") or "").rpartition("/")
        if not place:
            return
        try:
            home = self._load(db, place)
        except OrgError:
            return
        if name in home["members"]:
            self._post(db, home["id"], SYSTEM, [name], text)
            self.__dict__.setdefault("posted", []).append(home["id"])

    def _scan_pauses(self, now_ts):
        """Switches an older plugin (or a script) turned off with a member's reason and no end become reviewed pauses:
        their pauser is asked every PAUSE_DEFAULT whether the reason is still there. Runs every SCAN_EVERY seconds."""
        found = []
        with self.db() as db:
            db.execute("INSERT OR REPLACE INTO timers(kind, key, due, ref) VALUES('scan', 'all', ?, 'scan')",
                       (now_ts + self.SCAN_EVERY,))
        for org in self.list_orgs():
            if org.get("status") != "active":
                continue
            switches = []
            if not org.get("auto_wake", True) and not org.get("pause"):
                switches.append(("wake", None, "organization.auto_wake"))
            for member, seat in org["members"].items():
                if not seat.get("auto_wake", True) and not seat.get("pause"):
                    switches.append(("seat", member, "member.auto_wake"))
            for kind, member, event in switches:
                with self.db() as db:
                    sql = "SELECT at, body FROM events WHERE org_id=? AND kind=?" + (" AND member=?" if member else "")
                    row = db.execute(sql + " ORDER BY seq DESC LIMIT 1",
                                     (org["id"], event) + ((member,) if member else ())).fetchone()
                if not row:
                    continue
                body = json.loads(row[1] or "{}")
                reason = body.get("reason") or ""
                if body.get("on") is not False or not self._member_pause(False, None, HUMAN, reason):
                    continue
                due = max((epoch(row[0]) or now_ts) + PAUSE_DEFAULT, now_ts)
                key = org["id"] if kind == "wake" else "%s/%s" % (org["id"], member)
                with self.change(org["id"]) as (o, db):
                    holder = o if kind == "wake" else o["members"][member]
                    if holder.get("auto_wake", True) or holder.get("pause"):
                        continue
                    pause = {"id": short_id("p_"), "at": row[0], "until": iso(due), "by": body.get("by") or "",
                             "reason": reason[:500], "review": True}
                    holder["pause"] = pause
                    db.execute("INSERT OR REPLACE INTO timers(kind, key, due, ref) VALUES(?, ?, ?, ?)",
                               (kind, key, due, pause["id"]))
                found.append({"kind": kind, "key": key, "review_at": iso(due)})
            drive = org.get("drive") or {}
            if (drive and not drive.get("on") and not drive.get("pause") and drive.get("set_by") not in
                    (None, HUMAN, SYSTEM) and (drive.get("goal") or "").strip()):
                due = max((epoch(drive.get("set_at")) or now_ts) + PAUSE_DEFAULT, now_ts)
                with self.change(org["id"]) as (o, db):
                    current = o.get("drive") or {}
                    if current.get("on") or current.get("pause"):
                        continue
                    pause = {"id": short_id("p_"), "at": current.get("set_at"), "until": iso(due),
                             "by": current.get("set_by"), "reason": (current.get("off_reason") or "")[:500],
                             "review": True}
                    o["drive"] = dict(current, pause=pause)
                    db.execute("INSERT OR REPLACE INTO timers(kind, key, due, ref) VALUES('drive', ?, ?, ?)",
                               (org["id"], due, pause["id"]))
                found.append({"kind": "drive", "key": org["id"], "review_at": iso(due)})
        return found

    # questions to the person: message to=[human] with recommend (P8, P9: once, with a recommendation, an hour)
    def _ask_send(self, org, member, to, body, recommend, due, executor, key, episode_id):
        """A question to the person, asked once: the message, its record and its timer are written in one transaction,
        and a question with the same key that is still open is not asked again (its first deadline stands). key: the
        decision's own name, the same for whoever asks it (a seat that takes over asks under the same key); by default
        the question and the recommendation themselves."""
        names = [str(n) for n in (to if isinstance(to, list) else ([to] if to else []))]
        if HUMAN not in names:
            raise OrgError("recommend goes with a question to the person: to=['human'].")
        others = [n for n in dict.fromkeys(names) if n != HUMAN]
        unknown = set(others) - set(org["members"])
        if unknown:
            raise OrgError("Unknown members: " + ", ".join(sorted(unknown)))
        if executor and executor not in org["members"]:
            raise OrgError("executor: a member of %s, who goes ahead when the hour is over." % org["name"])
        key = str(key).strip()[:200] if key else "auto:" + hashlib.sha1(
            ("%s\n%s" % (" ".join(body.split())[:1000], recommend)).encode("utf-8")).hexdigest()[:16]
        hop = self._sender_hop(org["id"], member)
        away = self.person_away()  # the person is not at the computer: the question does not wait (person_away)
        from . import i18n
        with self.change(org["id"]) as (o, db):
            for ask in (o.get("asks") or {}).values():
                if ask.get("status") == "open" and ask.get("key") == key:
                    return {"message_id": ask["message_id"], "to": [HUMAN] + others, "ask": dict(ask),
                            "already_asked": True}
            doer = executor or member
            why = away_why(away) if away else ""
            if away:
                text = body.rstrip() + "\n\n" + i18n.t("ask.away_note", recommend=recommend, why=why, executor=doer)
            else:
                text = body.rstrip() + "\n\n" + i18n.t("ask.note", recommend=recommend, due=central(due), executor=doer)
            recipients = [HUMAN] + others
            cur = db.execute("INSERT INTO messages(org_id,sender,recipients,body,episode_id,at,hop,reply_to) "
                             "VALUES(?,?,?,?,?,?,?,?)", (o["id"], member, json.dumps(recipients), text, episode_id,
                                                         now(), hop, None))
            mid = cur.lastrowid
            self._event(db, o["id"], member, "message.sent", {"id": mid, "to": recipients})
            asks = o.setdefault("asks", {})
            o["counters"]["ask"] = o["counters"].get("ask", 0) + 1
            aid = "A%d" % o["counters"]["ask"]
            asks[aid] = {"id": aid, "key": key, "asker": member, "executor": doer, "message_id": mid,
                         "recommend": recommend[:1000], "due": iso(due), "status": "open", "at": now()}
            go = None
            if away:  # settled at once: the asker reads the go-ahead in its result, another executor gets it as a notice
                asks[aid].update(status="away", settled_at=now())
                self._event(db, o["id"], member, "ask.away", {"id": aid, "message_id": mid})
                go = i18n.t("ask.away", id=mid, recommend=recommend, executor=doer, why=why)
                if doer != member:
                    self._post(db, o["id"], SYSTEM, [doer], go)
                    self.__dict__.setdefault("posted", []).append(o["id"])
            else:
                db.execute("INSERT OR REPLACE INTO timers(kind, key, due, ref) VALUES('ask', ?, ?, ?)",
                           ("%s/%s" % (o["id"], aid), due, aid))
                self._event(db, o["id"], member, "ask.opened", {"id": aid, "message_id": mid, "due": iso(due)})
            settled = [k for k, v in asks.items() if v.get("status") != "open"]
            for old in settled[:-50]:
                asks.pop(old, None)  # keep the open ones and the last 50 settled
            result = {"message_id": mid, "to": recipients, "ask": dict(asks[aid])}
            if go:
                result["person_away"] = go
            return result

    ASK_ID = re.compile(r"(?<![A-Za-z0-9])A(\d+)(?![0-9])")
    MESSAGE_ID = re.compile(r"#(\d+)")

    def _answer_asks(self, org_id, root, body, message_id):
        """The person answered a question: by replying in its thread (root: the question's message), or by naming it
        anywhere in the organization (A3, or #<its message id>). Only those are settled: a message that names none
        settles none."""
        named = {"A" + n for n in self.ASK_ID.findall(body or "")}
        messages = {int(n) for n in self.MESSAGE_ID.findall(body or "")}

        def hit(ask):
            return ask.get("status") == "open" and (ask.get("message_id") == root or ask.get("id") in named or
                                                    ask.get("message_id") in messages)
        if not any(hit(a) for a in (self.get(org_id).get("asks") or {}).values()):
            return []
        settled = []
        with self.change(org_id) as (org, db):
            for ask in (org.get("asks") or {}).values():
                if hit(ask):
                    ask.update(status="answered", answer_id=message_id, settled_at=now())
                    db.execute("DELETE FROM timers WHERE kind='ask' AND key=?", ("%s/%s" % (org_id, ask["id"]),))
                    self._event(db, org_id, HUMAN, "ask.answered", {"id": ask["id"], "message_id": message_id})
                    settled.append(ask["id"])
        return settled

    def _ask_ran_out(self, key, ref):
        """An hour passed with no answer: one notice to the executor (and the asker) to go ahead with the
        recommendation, written in the same transaction as the question's new state and the timer's removal. When the
        person has stopped the work meanwhile (Stop, Stop all, or this organization's auto-wake switched off by the
        person) the question is held and nobody is told."""
        org_id, _, aid = key.partition("/")
        from . import i18n, monitor
        stopped = monitor.stopped()
        away = self.person_away()  # before its hour is up when the person has left the computer (fire_timers)
        with self.change(org_id) as (org, db):
            if not self._still(db, "ask", key, ref):
                return None
            db.execute("DELETE FROM timers WHERE kind='ask' AND key=? AND ref=?", (key, ref))
            ask = (org.get("asks") or {}).get(aid)
            if not ask or ask.get("status") != "open":
                return None
            held = stopped or (not org.get("auto_wake", True) and not org.get("pause"))
            gone = "away" if away else "ran_out"
            ask.update(status="held" if held else gone, settled_at=now())
            self._event(db, org_id, ask["asker"], "ask.held" if held else "ask." + gone,
                        {"id": aid, "message_id": ask["message_id"]})
            if held:
                return {"kind": "ask", "key": key, "outcome": "held by a stop"}
            to = [m for m in dict.fromkeys([ask.get("executor") or ask["asker"], ask["asker"]]) if m in org["members"]]
            if to:
                text = (i18n.t("ask.away", id=ask["message_id"], recommend=ask["recommend"], executor=to[0],
                               why=away_why(away)) if away else
                        i18n.t("ask.ran_out", id=ask["message_id"], recommend=ask["recommend"], executor=to[0]))
                self._post(db, org_id, SYSTEM, to, text)
                self.__dict__.setdefault("posted", []).append(org_id)
            return {"kind": "ask", "key": key, "outcome": "person away" if away else "ran out"}

    def open_asks(self, org_id, member=None):
        return [dict(a) for a in (self.get(org_id).get("asks") or {}).values()
                if a.get("status") == "open" and (member is None or member in (a.get("asker"), a.get("executor")))]

    # the person's own words, typed into a member's session (relic_hook: UserPromptSubmit). Only sessions that hold a
    # seat: the person's other chats stay theirs. Members read the words typed into seats of their organization and the
    # organizations below it (said), with where and when, instead of asking each other for the exact words.
    WORDS_KEPT = 1000

    def person_said(self, harness, session, place, text):
        text = mask_secrets(text).strip()
        if not text or not place:
            return None
        with self.db() as db:
            cur = db.execute("INSERT INTO person_words(at, harness, session, place, text) VALUES(?,?,?,?,?)",
                             (now(), harness, str(session or "")[:80], str(place)[:200], text[:4000]))
            db.execute("DELETE FROM person_words WHERE id <= ?", (cur.lastrowid - self.WORDS_KEPT,))
            return cur.lastrowid

    def said(self, org_id, limit=10, query=None, hours=72):
        """What the person typed lately into the sessions of seats in org_id and the organizations below it, newest
        first: [{at, harness, place, text}]. query: only what contains it."""
        orgs = [org_id] + [o["id"] for o in self.descendants(org_id)]
        since = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - float(hours or 72) * 3600))
        sql = "SELECT at, harness, place, text FROM person_words WHERE at>=? AND (%s)" % " OR ".join(
            ["place LIKE ?"] * len(orgs))
        args = [since] + ["%s/%%" % o for o in orgs]
        if query:
            sql += " AND text LIKE ?"
            args.append("%" + str(query) + "%")
        with self.db() as db:
            rows = db.execute(sql + " ORDER BY id DESC LIMIT ?", args + [max(1, min(int(limit or 10), 50))]).fetchall()
        return [{"at": at, "harness": h, "place": p, "text": t} for at, h, p, t in rows]

    def person_away(self, now_ts=None):
        """None while the person is around: at the computer (presence: keyboard, mouse, the window in front), or typed
        to a member's session or wrote in the Relic App within IDLE_AFTER (from a phone too), or when it cannot be
        told. Else {"minutes", "locked"}: then nobody waits for the person (the person, 2026-11-15: 我不在的话，那么他们
        就应该是一个自主运行的模式……我他妈不在我怎么审批啊)."""
        seen = presence()
        if seen.get("at_computer") is not False:
            return None
        now_ts = time.time() if now_ts is None else now_ts
        recent = iso(now_ts - IDLE_AFTER)
        with self.db() as db:
            if db.execute("SELECT 1 FROM person_words WHERE at>=? LIMIT 1", (recent,)).fetchone():
                return None
            if db.execute("SELECT 1 FROM messages WHERE sender=? AND at>=? LIMIT 1", (HUMAN, recent)).fetchone():
                return None
        return {"minutes": int((seen.get("idle_seconds") or 0) // 60), "locked": bool(seen.get("locked"))}

    def person_quotes(self, body, days=7, most=3):
        """The person's own words that body quotes verbatim: [{id, at, place, quoted}], newest prompt first, from
        what the person typed into seats' sessions (person_said) in the last `days`. A member may quote part of a
        prompt and leave words out: each stretch of it found in body counts (spaces and quote marks aside), and a
        prompt counts when its longest stretch weighs QUOTE_FLOOR; the stretches shown are as the person typed them."""
        body = str(body or "")
        flat = flat_words(body[:20000])
        if len(flat) < QUOTE_SEED:
            return []
        seeds = {flat[k:k + QUOTE_SEED] for k in range(len(flat) - QUOTE_SEED + 1)}
        with self.db() as db:
            rows = db.execute("SELECT id, at, place, text FROM person_words WHERE at>=? ORDER BY id DESC",
                              (iso(time.time() - days * 86400),)).fetchall()
        found, seen = [], set()
        for wid, at, place, text in rows:
            if "W%d]" % wid in body:
                continue  # already vouched for in this text (a message passed on): "[Relic check W<id>]"
            words, places = _flat_with_places(text or "")
            if not any(words[k:k + QUOTE_SEED] in seeds for k in range(len(words) - QUOTE_SEED + 1)):
                continue
            stretches, i = [], 0
            while i <= len(words) - QUOTE_SEED:
                if words[i:i + QUOTE_SEED] not in seeds:
                    i += 1
                    continue
                size = QUOTE_SEED
                while i + size < len(words) and words[i:i + size + 1] in flat:
                    size += 1
                stretch = words[i:i + size]
                if stretch not in seen:
                    seen.add(stretch)
                    stretches.append((stretch, text[places[i]:places[i + size - 1] + 1].strip()))
                i += size
            if stretches and max(_weight(s) for s, _ in stretches) >= QUOTE_FLOOR:
                quoted = [shown for s, shown in stretches if _weight(s) >= QUOTE_SHOWN]
                found.append({"id": wid, "at": at, "place": place, "quoted": quoted})
                if len(found) >= most:
                    break
        return found

    def _place_name(self, place):
        """"<org id>/<member>" as the person reads it: "<organization name> · <member>"."""
        org_id, _, member = str(place or "").partition("/")
        try:
            return "%s · %s" % (self.get(org_id)["name"], member) if member else str(place)
        except OrgError:
            return str(place)

    def with_quotes(self, body):
        """body with Relic's check of the person's words it quotes (person_quotes) under it, else body unchanged."""
        try:
            found = self.person_quotes(body)
        except (sqlite3.Error, ValueError):
            return body
        if not found:
            return body
        from . import i18n
        lines = [i18n.t("quote.verified", quoted=" … ".join(q["quoted"]), id=q["id"], place=self._place_name(q["place"]),
                        when=central(epoch(q["at"]) or time.time())) for q in found]
        return body.rstrip() + "\n\n" + "\n".join(lines)

    def drive_due(self, now_ts):
        """The organizations with keep-going on whose next check is due, each claimed for a minute so that two
        processes never check (and send a notice for) the same one at once."""
        due = []
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            for (org_id,) in db.execute("SELECT org_id FROM drive WHERE next_check<=?", (now_ts,)).fetchall():
                db.execute("UPDATE drive SET next_check=? WHERE org_id=?", (now_ts + 60, org_id))
                due.append(org_id)
        return due

    def set_drive_check(self, org_id, next_check):
        """When wake.drive_check looks at the organization next; None: keep-going is off (or the organization gone)."""
        with self.db() as db:
            if next_check is None:
                db.execute("DELETE FROM drive WHERE org_id=?", (org_id,))
            else:
                db.execute("UPDATE drive SET next_check=? WHERE org_id=?", (float(next_check), org_id))

    def drive_checks(self):
        """{org_id: next check} for every organization with keep-going on."""
        with self.db() as db:
            return {r[0]: r[1] for r in db.execute("SELECT org_id, next_check FROM drive")}

    def arm_drive(self, at, now_ts):
        """Whether the caller is to schedule the delayed keep-going check for `at`: no scheduled one that has not run
        yet comes by then. Recorded at once, so that of all the processes asking together exactly one schedules it."""
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT due FROM drive_wake WHERE id=1").fetchone()
            if row and row[0] is not None and now_ts < row[0] <= at + 5:
                return False
            db.execute("INSERT OR REPLACE INTO drive_wake(id, due) VALUES(1, ?)", (at,))
            return True

    def send_system(self, org_id, to, body):
        """A message from the plugin itself (SYSTEM): a keep-going notice, a pause that ended or is to be reviewed, a
        question to the person that ran out, a review to do. hop 0: it starts a new exchange. posted: the organizations
        written in, for the caller to wake the recipients (wake.drive_due)."""
        with self.db() as db:
            mid = self._post(db, org_id, SYSTEM, list(to), body)
        self.__dict__.setdefault("posted", []).append(org_id)
        return mid

    # ---------------- shared work ----------------
    def work(self, actor, op, a):
        """Shared work in your organization; with org=<an organization below yours>, read its documents and
        assign or update its tasks; with org=<one above yours, at any depth>, read its documents and nothing else."""
        if a.get("org"):
            ref = a.pop("org")
            own, me, target, way = self.reach_to_read(actor, ref) if op == "doc_read" else self.reach(actor, ref)
            if way == "up":  # read-only: nothing is written in the organization above
                return self._doc_read(target, a.get("key"))
            if way:
                return self._work_below(own, me, target, op, a)
        org, member = self.require(actor)
        if op == "said":  # read-only, outside the organization's change
            return {"said": self.said(org["id"], a.get("limit") or 10, a.get("query"), a.get("hours") or 72)}
        return self._work(org, member, op, a)

    @staticmethod
    def _doc_read(org, key=None):
        """work op=doc_read: one of the organization's documents (key), or their index without the bodies."""
        if key:
            if key not in org["documents"]:
                raise OrgError("No document " + key)
            return {"key": key, **org["documents"][key]}
        return {"documents": {k: {"revision": v["revision"], "author": v["author"], "at": v["at"]}
                              for k, v in org["documents"].items()}}

    def _work(self, org, member, op, a):
        with self.change(org["id"]) as (org, db):
            if op == "doc_write":
                key = a.get("key")
                if not key or not isinstance(a.get("body"), str):
                    raise OrgError("doc_write needs key and body.")
                old = org["documents"].get(key)
                revision = old["revision"] if old else 0
                if a.get("expected_revision", revision) != revision:
                    raise OrgError("Document '%s' changed (now revision %d). Read it and merge before writing." % (key, revision))
                org["documents"][key] = {"body": a["body"], "revision": revision + 1, "author": member, "at": now()}
                self._event(db, org["id"], member, "document.written", {"key": key, "revision": revision + 1})
                return {"key": key, "revision": revision + 1}
            if op == "doc_read":
                return self._doc_read(org, a.get("key"))
            if op == "task":
                tid = a.get("task_id")
                if tid and tid not in org["tasks"]:
                    raise OrgError("Unknown task " + tid)
                if not tid:
                    if not a.get("title"):
                        raise OrgError("A new task needs a title.")
                    org["counters"]["task"] += 1
                    tid = "T%d" % org["counters"]["task"]
                    org["tasks"][tid] = {"id": tid, "title": a["title"], "owner": a.get("owner") or member,
                                         "status": "open", "evidence": [], "created_by": member, "at": now()}
                task = org["tasks"][tid]
                was_done = task["status"] == "done"
                for key in ("title", "owner", "status"):
                    if a.get(key):
                        task[key] = a[key]
                if task["owner"] not in org["members"]:
                    raise OrgError("Task owner must be a member.")
                if task["status"] not in ("open", "working", "blocked", "done", "dropped"):
                    raise OrgError("status: open, working, blocked, done or dropped.")
                if a.get("evidence"):
                    task["evidence"] = list(task["evidence"]) + list(a["evidence"])
                report = task_report(a.get("report"))
                # Becoming done takes evidence and a report written in this call; a task done before (tasks stored
                # before reports existed included) needs none, and its report can be added or replaced later.
                done_now = task["status"] == "done" and not was_done
                needs = []
                if task["status"] == "done" and not task["evidence"]:
                    needs.append("evidence (commit, test output, file)")
                if done_now and not report:
                    needs.append(report_needed())
                if needs:
                    raise OrgError("Mark done with %s." % " and ".join(needs))
                if report and task["status"] != "done":
                    raise OrgError("A report belongs to a done task: pass it with status done, or later on a task "
                                   "that is already done.")
                if done_now:
                    task["done_at"] = now()
                if report:
                    task["report"] = report
                if a.get("job") is not None:
                    job = attach_job(task, a["job"], member)
                    self._event(db, org["id"], member, "task.job", {"id": tid, "pid": job["pid"] if job else 0})
                task["at"] = now()
                self._event(db, org["id"], member, "task.updated", dict(
                    {"id": tid, "status": task["status"], "owner": task["owner"]},
                    **({"report": True} if task.get("report") else {})))
                return task
            if op == "role":
                target = a.get("member") or member
                if target not in org["members"]:
                    raise OrgError("Unknown member " + target)
                if target != member and leaders(org) and not leads(org, member):
                    raise OrgError("Only the leader assigns roles to others; members set their own.")
                org["members"][target]["role"] = a.get("role", "")
                self._event(db, org["id"], member, "role.set", {"member": target, "role": a.get("role", "")})
                return {"member": target, "role": a.get("role", "")}
            if op == "note":
                if not a.get("body"):
                    raise OrgError("note needs body.")
                org["members"][member]["notes"] = (org["members"][member].get("notes", []) + [a["body"]])[-30:]
                return {"private_notes": len(org["members"][member]["notes"])}
            if op == "drive":
                return self._drive_op(org, db, member, a)
            if op == "purpose":
                return self._purpose_op(org, db, member, a)
            raise OrgError("Unknown work op " + str(op))

    PURPOSE_LIMIT = 4000

    def _purpose_op(self, org, db, member, a):
        """work op=purpose: the leader brings its own organization's purpose up to date, or a member of an
        organization above does it there (member "<org id>/<name>"), e.g. after the person changed a rule the purpose
        states. It takes a reason; the person is told, with the purpose it replaces."""
        if "/" not in member and org.get("governance") == "leader" and not leads(org, member):
            raise OrgError("The purpose is changed by the leader (%s), or from an organization above."
                           % ", ".join(leaders(org)))
        text = (a.get("purpose") or "").strip()
        if not text:
            raise OrgError("purpose needs the new purpose text: the whole text, as members should read it.")
        if len(text) > self.PURPOSE_LIMIT:
            raise OrgError("Keep the purpose under %d characters; put the details in a document." % self.PURPOSE_LIMIT)
        reason = (a.get("reason") or "").strip()
        if not reason:
            raise OrgError("Say why the purpose changes (reason): the person is told.")
        old = org.get("purpose") or ""
        if text == old:
            return {"org": org["id"], "purpose": text, "changed": False}
        org["purpose"] = text
        self._event(db, org["id"], member, "organization.purpose",
                    {"by": member, "reason": reason[:500], "old": old, "new": text})
        from . import i18n
        self._post(db, org["id"], member, [HUMAN],
                   i18n.t("purpose.changed_by", member=member, org=org["name"], reason=reason, old=old, new=text))
        return {"org": org["id"], "purpose": text, "previous": old, "changed": True}

    def _drive_op(self, org, db, member, a):
        """work op=drive: the leader switches keep-going in its own organization, or a member of an organization above
        does it there (member "<org id>/<name>"). Switching it off tells the person why."""
        if "/" not in member and org.get("governance") == "leader" and not leads(org, member):
            raise OrgError("Keep-going is switched by the leader (%s), or from an organization above."
                           % ", ".join(leaders(org)))
        on = a.get("on")
        if not isinstance(on, bool):
            raise OrgError("drive needs on: true or false.")
        reason = (a.get("reason") or "").strip()
        if not on and not reason:
            raise OrgError("Say why keep-going goes off (reason): the person is told.")
        drive = self._apply_drive(db, org, on, a.get("goal"), a.get("driver"), member, reason, a.get("until"))
        if not on:
            from . import i18n
            self._post(db, org["id"], member, [HUMAN],
                       i18n.t("drive.off_by", member=member, org=org["name"], reason=reason))
        return {k: drive[k] for k in ("on", "goal", "driver", "set_by", "set_at", "off_reason", "resume_at")
                if k in drive}

    # ---------------- episodes and reflection ----------------
    def episode(self, actor, op, a):
        org, member = self.require(actor)
        with self.change(org["id"]) as (org, db):
            if op == "open":
                if not a.get("title"):
                    raise OrgError("open needs a title.")
                everyone = not a.get("participants")
                participants = list(org["members"]) if everyone else list(dict.fromkeys([member] + list(a["participants"])))
                if set(participants) - set(org["members"]):
                    raise OrgError("Participants must be members.")
                org["counters"]["episode"] += 1
                eid = "E%d" % org["counters"]["episode"]
                # Without an explicit list the episode belongs to the whole organization, including members who join later.
                org["episodes"][eid] = {"id": eid, "title": a["title"], "owner": member, "participants": participants,
                                        "all_members": everyone, "status": "open", "opened_at": now(), "reflections": {}}
                self._event(db, org["id"], member, "episode.opened", {"id": eid})
                return org["episodes"][eid]
            ep = org["episodes"].get(a.get("episode_id"))
            if not ep:
                raise OrgError("Unknown episode.")
            if op == "close":
                if member != ep["owner"] and not leads(org, member):
                    raise OrgError("The episode owner or leader closes it.")
                if a.get("outcome") not in ("success", "failure", "partial", "cancelled"):
                    raise OrgError("outcome: success, failure, partial or cancelled.")
                if not a.get("summary"):
                    raise OrgError("close needs a short summary of what happened.")
                ep.update(status="closed", outcome=a["outcome"], summary=a["summary"],
                          evidence=a.get("evidence", []), closed_at=now())
                self._event(db, org["id"], member, "episode.closed", {"id": ep["id"], "outcome": a["outcome"]})
                return ep
            if op == "reflect":
                if member not in ep["participants"]:
                    raise OrgError("Reflect on episodes you took part in.")
                if not a.get("body"):
                    raise OrgError("reflect needs body.")
                ep["reflections"][member] = {"body": a["body"], "at": now()}
                self._event(db, org["id"], member, "episode.reflected", {"id": ep["id"]})
                others = []
                for other in org["episodes"].values():
                    for who, r in other["reflections"].items():
                        if who != member:
                            others.append({"episode": other["id"], "by": who, "body": r["body"][:400]})
                hint = ("If the friction you described also appears in others' reflections or recurred in your own work, "
                        "propose a protocol so the lesson becomes organization-owned instead of staying in one carrier. "
                        "Decide its strength first: if a rule (deny, require_before or require_review on a tool call) "
                        "can carry the lesson and it should hold even when a member forgets, propose it strong from "
                        "this episode; if it needs judgment, propose it weak. State the choice and why in the rationale.")
                if alpha.on():
                    hint = alpha.replace_once(
                        hint, "Decide its strength first: if a rule (deny, require_before or require_review on a tool call) "
                        "can carry the lesson and it should hold even when a member forgets, propose it strong from "
                        "this episode; if it needs judgment, propose it weak.", alpha.CHOICE)
                if self.protocol_lock(org):
                    hint = ("The person has locked this organization's protocols, so no protocol can be proposed now: "
                            "keep the lesson in your reflection or in a document (work op=doc_write) where the next "
                            "carrier finds it.")
                return {"recorded": True, "friction_in_this_episode": ep.get("friction", [])[-6:],
                        "recent_reflections_by_others": others[-6:], "hint": alpha.FIXED if alpha.frozen() else hint}
            raise OrgError("Unknown episode op " + str(op))

    def reflection_due(self, org, member):
        if alpha.frozen():  # [Alpha rules]
            return []
        # Turn episodes ask for reflection only when friction was observed; shared episodes always do.
        return [e["id"] for e in org["episodes"].values()
                if e["status"] == "closed" and member in e["participants"] and member not in e["reflections"]
                and (e.get("kind") != "turn" or e.get("friction"))]

    # ---------------- protocols and governance ----------------
    def _threshold(self, org):
        n = len(org["members"])
        return min(2, n) if org["governance"] == "leader" else n // 2 + 1

    # One protocol has one version in effect. A revision (supersedes) or a retirement (retire_target) takes effect only
    # while what it names is still in effect where it was proposed; once one of them takes effect, the other proposals
    # naming the same protocol close (status rejected, with closed saying why) instead of waiting for votes they can no
    # longer use. Without this two revisions proposed side by side both took effect, as two versions binding together
    # (OrgBench P4: P7 and P8, both v2, 2026-10-24 to 11-14), and a revision passed after a retirement brought the
    # retired protocol back.
    def _in_effect_here(self, org, ref):
        """Whether the protocol a revision or retirement names (P3, or <org id>/P3 from above) is in effect in org."""
        if "/" in str(ref):
            return any("%s/%s" % (o["id"], q["id"]) == ref for o, q in self.inherited_protocols(org))
        return (org["protocols"].get(ref) or {}).get("status") == "active"

    def _gone(self, org, ref):
        """How the protocol ref stopped being in effect in org: {how, target, by}, how being revised, retired,
        overridden (a protocol of org overrides it), stopped (a retirement of org stops it) or ended (above)."""
        if "/" not in str(ref):
            q = org["protocols"].get(ref) or {}
            if q.get("status") == "superseded":
                return {"how": "revised", "target": ref, "by": q.get("superseded_by")}
            if q.get("status") == "retired":
                return {"how": "retired", "target": ref, "by": q.get("retired_by")}
            return {"how": "ended", "target": ref, "by": None}
        for q in org["protocols"].values():
            if q.get("status") == "active" and self._overridden_by(org, q) == ref:
                return {"how": "overridden", "target": ref, "by": q["id"]}
            if q.get("status") == "enacted" and q.get("retire_target") == ref:
                return {"how": "stopped", "target": ref, "by": q["id"]}
        owner, _, pid = str(ref).partition("/")
        try:
            q = (self.get(owner).get("protocols") or {}).get(pid) or {}
        except OrgError:
            q = {}
        if q.get("status") == "superseded":
            return {"how": "revised", "target": ref, "by": "%s/%s" % (owner, q.get("superseded_by"))}
        if q.get("status") == "retired":
            by = q.get("retired_by")
            return {"how": "retired", "target": ref, "by": by if by == HUMAN or not by else "%s/%s" % (owner, by)}
        return {"how": "ended", "target": ref, "by": None}

    @staticmethod
    def gone_text(closed):
        """The reason a proposal closed, for members (protocol op=list, the vote that finds it closed)."""
        target, by = closed.get("target"), closed.get("by")
        return {"revised": "%s was revised by %s first" % (target, by),
                "retired": "%s was retired %s" % (target, "by the person" if by == HUMAN else "by %s" % by),
                "overridden": "%s is already overridden here by %s" % (target, by),
                "stopped": "%s is already stopped here by %s" % (target, by)}.get(
                    closed.get("how"), "%s is no longer in effect here" % target)

    def _close_proposal(self, org, db, p, ref):
        closed = dict(self._gone(org, ref), at=now())
        p.update(status="rejected", closed=closed)
        self._event(db, org["id"], p["author"], "protocol.closed", dict({"id": p["id"]}, **{k: closed[k] for k in
                                                                                          ("how", "target", "by")}))

    def _close_rivals(self, org, db, ref):
        """ref was revised, overridden or retired here: the other proposals that name it close."""
        for q in list(org["protocols"].values()):
            if q.get("status") == "proposed" and ref in (q.get("supersedes"), q.get("retire_target")):
                self._close_proposal(org, db, q, ref)

    @staticmethod
    def _overridden_by(level, p):
        """The protocol of an organization above ("<org id>/P3") that p, a protocol of level, overrides: the one its
        supersedes names, through its own revisions (P9 revising P5, which overrides <org id>/P3, overrides it too)."""
        ref, seen = p.get("supersedes"), set()
        while ref and "/" not in str(ref) and ref not in seen:
            seen.add(ref)
            ref = ((level.get("protocols") or {}).get(ref) or {}).get("supersedes")
        return ref if ref and "/" in str(ref) else None

    def _maybe_activate(self, org, db, p):
        alpha.require_writable()
        if alpha.on():
            self.validate_book(org, strict=True)
        approvals = {m for m, v in p["votes"].items() if v["vote"] == "approve" and m in org["members"]}
        rejects = {m for m, v in p["votes"].items() if v["vote"] == "reject" and m in org["members"]}
        need = self._threshold(org)
        leader_ok = org["governance"] != "leader" or bool(set(leaders(org)) & approvals)
        if leader_ok and len(approvals) >= need:
            ref = p.get("retire_target") or p.get("supersedes")
            if ref and not self._in_effect_here(org, ref):
                # Another revision or retirement of the same protocol took effect first (or the person retired it):
                # this one would make two versions bind side by side, or bring a retired protocol back. It closes.
                self._close_proposal(org, db, p, ref)
                return
            if p.get("retire_target"):
                target = org["protocols"].get(p["retire_target"])
                if target and target["status"] == "active":
                    target.update(status="retired", retired_at=now(), retired_by=p["id"])
                p.update(status="enacted", activated_at=now())
            else:
                if p.get("supersedes"):
                    parent = org["protocols"].get(p["supersedes"])
                    if parent and parent["status"] == "active":
                        parent.update(status="superseded", superseded_by=p["id"])
                p.update(status="active", activated_at=now())
            self._event(db, org["id"], p["author"], "protocol.activated", {"id": p["id"], "strength": p["strength"]})
            if p["status"] == "active":
                self._copy_to_person(db, org, p)
            if ref:
                self._close_rivals(org, db, ref)
        elif len(rejects) > len(org["members"]) - need or (org["governance"] == "leader" and bool(set(leaders(org)) & rejects)):
            p.update(status="rejected")
            self._event(db, org["id"], p["author"], "protocol.rejected", {"id": p["id"]})

    def protocol(self, actor, op, a):
        if op not in ("list", "use"):
            alpha.require_writable()
        if alpha.on():
            if (a.get("org") or a.get("inherit") or a.get("downward")
                    or any("/" in str(a.get(k)) for k in ("supersedes", "retire_target", "protocol_id"))):
                raise OrgError("This experiment has one organization. Cross-organization protocols are disabled.")
        if a.get("org"):
            own, me, target, way = self.reach(actor, a.pop("org"), up=op == "use")
            if way == "down":
                return self._protocol_below(own, me, target, op, a)
            if way == "up":
                return self._use_from_below(own, me, target, a)
        org, member = self.require(actor)
        if op == "list":
            return self._protocol_detail(org, a["protocol_id"]) if a.get("protocol_id") else self._protocol_list(org)
        if op in ("propose", "vote"):
            lock = self.protocol_lock(org)
            if lock:
                raise OrgError(self.lock_text(lock))
        rules, summary = [], None
        if op == "propose" and (alpha.on() or a.get("strength", "weak") == "strong") and not a.get("retire_target"):
            # before the write transaction: a check rule's examples run as programs, which takes a moment
            if not a.get("title") or not a.get("rationale"):
                raise OrgError("A proposal needs a title and a rationale grounded in what happened.")
            ep = org["episodes"].get(a.get("episode_id"))
            reflected = bool(ep and ep["status"] == "closed" and member in ep["reflections"])
            if alpha.on():  # [Alpha rules] weak and strong ask for the same things
                self._alpha_proposal(a, reflected)
            elif not reflected:
                raise OrgError("A strong protocol is proposed from a closed episode after you reflected on it.")
            no_member_checks(a.get("rules"))
            rules, summary = self.prepare_rules(a.get("rules"), a.get("summary_for_person"), org, a["title"])
        with self.change(org["id"]) as (org, db):
            if op == "propose":
                strength = a.get("strength", "weak")
                if alpha.on() and strength not in ("weak", "strong"):
                    raise OrgError("Choose strength weak or strong.")
                if strength not in ("weak", "strong"):
                    raise OrgError("strength: weak (guidance) or strong (executable rules).")
                if not a.get("title") or not a.get("rationale"):
                    raise OrgError("A proposal needs a title and a rationale grounded in what happened.")
                evidence = a.get("evidence") or []
                retire_target, sup = a.get("retire_target"), a.get("supersedes")
                # "<org id>/<P#>": a protocol of an organization above, in effect here, that this one overrides or
                # stops for itself and the organizations below it (by this organization's own vote)
                inherited = {"%s/%s" % (o["id"], q["id"]): q for o, q in self.inherited_protocols(org)}
                for ref in (retire_target, sup):
                    issued = ref and ((org["protocols"].get(ref) or {}).get("issued_by")
                                      or (inherited.get(ref) or {}).get("issued_by"))
                    if issued and issued.get("person"):
                        raise OrgError("%s was issued by the person; only the person can retire it." % ref)
                    if issued:
                        raise OrgError("%s was issued by an organization above; only an organization above can "
                                       "revise or retire it." % ref)
                    if ref and "/" in str(ref) and ref not in inherited:
                        raise OrgError("%s is not a protocol of an organization above in effect here (protocol "
                                       "op=list shows them)." % ref)
                if retire_target:
                    if "/" not in str(retire_target) and org["protocols"].get(retire_target, {}).get("status") != "active":
                        raise OrgError("Retirement proposals target an active protocol.")
                elif alpha.on():
                    validate_rules(rules)  # text, check and evidence were checked above
                elif strength == "weak":
                    if a.get("rules"):
                        raise OrgError("Weak protocols carry guidance only; use strength strong for rules.")
                    if not all(isinstance(a.get(k), str) and a[k].strip() for k in ("guidance", "trigger")):
                        raise OrgError("A weak protocol needs guidance and a trigger (when it applies).")
                    if not evidence:
                        raise OrgError("Point to the evidence behind it: episode ids, message ids, task ids, files or commits.")
                else:
                    ep = org["episodes"].get(a.get("episode_id"))
                    if not ep or ep["status"] != "closed" or member not in ep["reflections"]:
                        raise OrgError("A strong protocol is proposed from a closed episode after you reflected on it.")
                    validate_rules(rules)  # prepared above
                parent = (inherited.get(sup) if "/" in str(sup) else org["protocols"].get(sup)) if sup else None
                if sup and (not parent or parent["status"] != "active"):
                    raise OrgError("A revision must supersede an active protocol.")
                inherit = a.get("inherit", a.get("downward"))
                if inherit is None and sup and "/" in str(sup):
                    inherit = True  # an override passes on, in place of what it overrides
                org["counters"]["protocol"] += 1
                pid = "P%d" % org["counters"]["protocol"]
                p = {"id": pid, "title": a["title"], "rationale": a["rationale"], "strength": strength,
                     "guidance": a.get("guidance", ""), "trigger": a.get("trigger", ""), "scope": a.get("scope", ""),
                     "rules": rules if strength == "strong" or alpha.on() else [], "evidence": evidence,
                     "episode_id": a.get("episode_id"), "supersedes": sup, "retire_target": retire_target,
                     "version": (parent["version"] + 1) if parent else 1, "author": member, "status": "proposed",
                     "inherit": bool(inherit), "downward": bool(inherit),
                     "votes": {member: {"vote": "approve", "reason": "author", "at": now()}}, "uses": [], "created_at": now()}
                if alpha.on() and not retire_target:
                    p["alpha"] = alpha.STRENGTHS[strength]
                if summary:
                    p["summary_for_person"] = summary
                org["protocols"][pid] = p
                self._event(db, org["id"], member, "protocol.proposed", {"id": pid, "strength": strength})
                self._maybe_activate(org, db, p)
                return p
            p = org["protocols"].get(a.get("protocol_id"))
            if not p:
                raise OrgError("Unknown protocol.")
            if op == "vote":
                if p.get("closed"):
                    raise OrgError("%s closed without taking effect: %s. Propose against what is in effect now if it "
                                   "still applies." % (p["id"], self.gone_text(p["closed"])))
                if p["status"] != "proposed":
                    raise OrgError("Only proposals take votes; this one is " + p["status"] + ".")
                if a.get("vote") not in ("approve", "reject") or not a.get("reason"):
                    raise OrgError("vote approve or reject, with a reason.")
                p["votes"][member] = {"vote": a["vote"], "reason": a["reason"], "at": now()}
                self._event(db, org["id"], member, "protocol.voted", {"id": p["id"], "vote": a["vote"]})
                self._maybe_activate(org, db, p)
                return p
            if op == "use":
                if p["status"] != "active":
                    raise OrgError("Record use of active protocols only.")
                if a.get("outcome") not in ("followed", "deviated", "inapplicable") or not a.get("note"):
                    raise OrgError("use needs outcome (followed, deviated, inapplicable) and a note on the concrete work.")
                if alpha.frozen():  # [Alpha rules] keep observations separate from the imported snapshot
                    self._event(db, org["id"], member, "protocol.used",
                                {"id": p["id"], "outcome": a["outcome"], "note": a["note"][:500]})
                    uses = db.execute("SELECT count(*) FROM events WHERE org_id=? AND kind='protocol.used' "
                                      "AND json_extract(body,'$.id')=?", (org["id"], p["id"])).fetchone()[0]
                    return {"id": p["id"], "uses": uses}
                p["uses"].append({"by": member, "outcome": a["outcome"], "note": a["note"][:500], "at": now()})
                self._event(db, org["id"], member, "protocol.used", {"id": p["id"], "outcome": a["outcome"]})
                return {"id": p["id"], "uses": len(p["uses"])}
            raise OrgError("Unknown protocol op " + str(op))

    # ---------------- [Alpha rules] single-organization books ----------------
    @staticmethod
    def _alpha_proposal(a, grounded):
        wrong = alpha.problem(a)
        if wrong:
            raise OrgError(wrong)
        evidence = a.get("evidence")
        if not grounded and not (isinstance(evidence, list) and evidence
                                 and all(isinstance(e, str) and e.strip() for e in evidence)):
            raise OrgError("Point to the evidence behind it or give episode_id, a closed episode you reflected on.")

    @staticmethod
    def validate_book(org, strict=False):
        """Refuse incomplete or externally issued books. Also check every rule before activation or transfer."""
        if org.get("parent") or org.get("kind") == "subgroup":
            raise OrgError("This experiment cannot load inherited protocols.")
        for pid, p in org["protocols"].items():
            if (p.get("id") != pid or not re.fullmatch(r"P[1-9]\d*", pid)
                    or not isinstance(p.get("version"), int) or p["version"] < 1
                    or inherits(p) or p.get("downward") or p.get("issued_by")
                    or any("/" in str(p.get(k)) for k in ("supersedes", "retire_target"))
                    or not p.get("author") or p["author"] == HUMAN or p["author"] not in p.get("votes", {})):
                raise OrgError("Invalid identity, inheritance or source for protocol " + pid)
            if p.get("retire_target") and p["status"] in ("proposed", "enacted", "rejected"):
                continue  # a retirement motion is not an executable protocol
            if (alpha.problem(p) or type(p.get("alpha")) not in (int, float)
                    or p["alpha"] != alpha.STRENGTHS[p["strength"]]):
                raise OrgError("Incomplete or inconsistent protocol " + pid)
            if strict:
                if (p["author"] not in org["members"] and org["members"]) or not (
                        p.get("evidence") or p.get("episode_id")):
                    raise OrgError("Missing member or evidence for protocol " + pid)
                validate_rules(p["rules"])
                for rule in p["rules"]:
                    if rule["effect"] == "check" and checker.sha256(rule["code"]) != rule.get("code_sha256"):
                        raise OrgError("Check fingerprint mismatch for " + pid)

    @staticmethod
    def book_sha256(org):
        """Active protocols in id order, with the author's alpha, independent of the trial override."""
        fields = ("id", "version", "scope", "author", "title", "trigger", "guidance", "rules", "strength", "alpha")
        active = [{k: p[k] for k in fields} for _, p in sorted(org["protocols"].items()) if p["status"] == "active"]
        return hashlib.sha256(canonical(active).encode("utf-8")).hexdigest()

    def import_book(self, source, empty=False):
        """Only into a new store. Retain the identities seen by check(call), including org_id."""
        alpha.require_writable()
        if not alpha.on() or self.list_orgs() or not source.get("members"):
            raise OrgError("Book import requires a fresh, unfrozen experiment store.")
        self.validate_book(source, strict=True)
        for p in source["protocols"].values():
            if p["status"] == "active":
                voters = {m for m, v in p["votes"].items() if m in source["members"] and v["vote"] == "approve"}
                if len(voters) < self._threshold(source) or (source["governance"] == "leader"
                                                            and not voters.intersection(leaders(source))):
                    raise OrgError("Missing member approvals for " + p["id"])
        active = {pid: p for pid, p in source["protocols"].items() if p["status"] == "active" and not empty}
        org = self.found(source["name"], "OrgBench trial team", source["governance"], _book_id=source["id"])
        with self.change(org["id"]) as (org, db):
            org["protocols"] = active
            org["counters"]["protocol"] = source["counters"]["protocol"]
            self._event(db, org["id"], None, "protocol.imported", {"ids": list(active)})
        loaded = self.get(source["id"])
        self.validate_book(loaded, strict=True)
        if canonical(loaded["protocols"]) != canonical(active) or loaded["name"] != source["name"]:
            raise OrgError("The imported protocol snapshot does not match its source.")
        return loaded

    # ---------------- runtime binding (called from PreToolUse) ----------------
    def _tool_cwd(self, org, member, tool_input, cwd=None):
        """The tool's working directory, from host context first and the seat's configured folder as a fallback."""
        base = cwd or self.seat_config(org["id"], member, org).get("folder")
        override = tool_input.get("cwd") or tool_input.get("workdir")
        return path_rules.absolute(override, base) if override else path_rules.absolute(base)

    def gate(self, actor, tool, tool_input, cwd=None):
        """Return (allowed, reasons). A strong rule stops one call, never the work: every call the rules block gets a
        request (one per exact call, however many rules block it), and one approval of it lets that exact call through
        once. Another member approves it (review op=approve: what require_review and a check program's review ask
        for), or the blocked member lets it through itself with a reason (review op=proceed), which the organizations
        whose rules it passes read. Runs the programs of the check rules that cover the call (side by side, each in a
        process of its own)."""
        if alpha.on():  # [Alpha rules] retain the entire original input for logging and approvals
            return self._alpha_gate(self.focused(actor), tool, tool_input, cwd)
        tool, tool_input = normalize(tool, tool_input)
        actor = self.focused(actor)  # the organization the session works for now: its protocols bind this call
        org, member = self.whoami(actor)
        if not org or is_relic_tool(tool):
            return True, []
        cwd = self._tool_cwd(org, member, tool_input, cwd)
        role = org["members"][member].get("role", "")
        # blocks: (whether it asks another member to approve, protocol as named here, what the member reads, the rule's
        # own reason for the request)
        blocks, checks = [], []
        last_edit = None
        review_input = dict(tool_input)
        if cwd:
            review_input["__relic_cwd"] = cwd
        targets = path_rules.records(_paths_of(tool_input), cwd)
        if targets:
            review_input["__relic_paths"] = targets
        # this organization's own protocols and those in effect here from the organizations above
        for owner, p in self.effective_protocols(org):
            if p["status"] != "active" or p["strength"] != "strong":
                continue
            pid = p["id"] if owner["id"] == org["id"] else "%s/%s" % (owner["id"], p["id"])
            for rule in p["rules"]:
                if rule.get("tools") == [REPLY] or not rule_applies(rule, member, role, tool, tool_input, cwd):
                    continue  # a rule on Reply judges the reply that ends the turn (check_reply), not tool calls
                label = "%s %s" % (pid, p["title"])
                if rule["effect"] == "deny":
                    why = rule.get("reason", "blocked by an adopted protocol.")
                    blocks.append((False, pid, "%s: %s" % (label, why), why))
                elif rule["effect"] == "check":
                    checks.append((owner, p, pid, label, rule))
                elif rule["effect"] == "require_before":
                    if all(is_relic_tool(t) or relic_only(t) for t in rule["before"].get("tools") or []):
                        continue  # kept from before Relic refused it: Relic's own calls are not counted, so it is never met
                    if last_edit is None:
                        last_edit = self._last_activity(org["id"], member, kind="edit") or 0.0
                    if not self._has_activity_since(org["id"], member, rule["before"], last_edit):
                        why = rule.get("reason") or "first run %s after your latest edit." % rule["before"]["tools"]
                        blocks.append((False, pid, "%s: %s" % (label, why), why))
                else:
                    blocks.append((True, pid, "%s: another member must approve this exact action." % label, None))
        outcomes = self._run_checks(org, member, role, checks, tool, tool_input)
        for (owner, p, pid, label, rule), outcome in zip(checks, outcomes):
            if outcome["decision"] == "deny":
                blocks.append((False, pid, "%s: %s" % (label, outcome["reason"]), outcome["reason"]))
            elif outcome["decision"] == "review":
                blocks.append((True, pid, "%s: %s. Another member must approve this exact action."
                               % (label, outcome["reason"].rstrip(". ")), outcome["reason"]))
        reasons, passed = [], None
        if blocks and not all(asks for asks, _, _, _ in blocks):
            # a rule denies the call: a hard protection, no request, nobody lets it through
            reasons = [text for _, _, text, _ in blocks] + [DENIED]
        elif blocks:
            passed = self._approved_review(org, member, tool, review_input)
            if passed:  # one approval, one use
                with self.change(org["id"]) as (o, db):
                    o["reviews"][passed]["status"] = "used"
            else:
                rid, asked = self._request_review(org["id"], member, [pid for _, pid, _, _ in blocks], tool,
                                                  review_input, why=next((why for _, _, _, why in blocks if why), None))
                asked = asked or (org["reviews"].get(rid) or {}).get("asked") or self.reviewers(org, member)
                reasons = [text + " Review request %s is open." % rid for _, _, text, _ in blocks] + [
                    way_past(rid, asked)]
        if reasons:
            self.turn_note(actor, friction="blocked by protocol: " + reasons[0][:120])
        with self.db() as db:
            if reasons:
                self._event(db, org["id"], member, "protocol.blocked", {"tool": tool, "reasons": reasons})
            elif passed:
                self._event(db, org["id"], member, "protocol.review_used",
                            {"tool": tool, "reviews": [passed], "protocols": [pid for _, pid, _, _ in blocks]})
            if checks:
                self._record_checks(db, org, member, tool, tool_input, checks, outcomes)
                if not reasons:
                    self._note_unchecked(db, actor, checks, outcomes, "call")
        return not reasons, reasons

    def _note_unchecked(self, db, actor, checks, outcomes, what):
        """A call (or a reply) that went through without its check because the program failed and its rule lets calls
        through then (on_error allow): the session is told after its next tool call, never left to think it was
        checked."""
        for (owner, p, pid, label, rule), outcome in zip(checks, outcomes):
            if outcome["error"] and outcome["decision"] == "allow":
                failure = outcome["error"] + (": " + " ".join(outcome["detail"].split())[:160] if outcome["detail"] else "")
                db.execute("INSERT INTO turn_notes(actor, at, text) VALUES(?,?,?)", (actor, time.time(), (
                    "Relic: your last %s ran without the check of %s. Its program failed (%s), and the rule lets calls "
                    "through when that happens (on_error allow). Relic announces the failure in the organization's "
                    "group chat; until a revision (supersedes) fixes the program, keep that protocol yourself."
                    % (what, label, failure))))

    def note_desktop_hosts(self, pairs):
        """Keep the Claude desktop app's own id of these sessions, [(session id, "local_..." id)] (desktop_hosts);
        a pair already kept costs no write."""
        rows = [(str(sid), str(host), time.time()) for sid, host in pairs if sid and host]
        if not rows:
            return
        with self.db() as db:
            db.executemany("INSERT INTO desktop_hosts(carrier, host, at) VALUES(?,?,?) ON CONFLICT(carrier) DO UPDATE "
                           "SET host=excluded.host, at=excluded.at WHERE desktop_hosts.host != excluded.host", rows)

    def desktop_host(self, carrier):
        """The Claude desktop app's own id of the session `carrier`, as last seen while it ran; None when never seen."""
        if not carrier:
            return None
        with self.db() as db:
            row = db.execute("SELECT host FROM desktop_hosts WHERE carrier=?", (str(carrier),)).fetchone()
        return row[0] if row else None

    def take_turn_notes(self, actor):
        """The notes waiting for this session (turn_notes), oldest first; they are removed as they are read."""
        with self.db() as db:
            rows = db.execute("SELECT id, text FROM turn_notes WHERE actor=? ORDER BY id", (actor,)).fetchall()
            if rows:
                db.execute("DELETE FROM turn_notes WHERE id IN (%s)" % ",".join("?" * len(rows)), [r[0] for r in rows])
            db.execute("DELETE FROM turn_notes WHERE at < ?", (time.time() - 7 * 24 * 3600,))  # sessions long gone
        return [text for _, text in rows]

    # ---------------- when Relic's own hook fails ----------------
    HOOK = "(hook)"  # check_alerts: Relic's hook failed to check a call there (Store.hook_failed)

    def binding_rules(self, actor, tool):
        """["P3 Title", ...]: the strong protocols in effect where the session works that have a rule on calls to tool
        (or, for tool Reply, on the reply that ends a turn). What the hook could not check when it failed (relic_hook
        hook_failed); [] when the session holds no seat or nothing binds that tool."""
        tool = REPLY if tool == REPLY else normalize(tool, {})[0]
        org, member = self.whoami(self.focused(actor))
        if not org or is_relic_tool(tool):
            return []
        found = []
        for owner, p in self.effective_protocols(org):
            if p.get("status") != "active" or p.get("strength") != "strong":
                continue
            for rule in p.get("rules") or []:
                tools = (rule.get("tools") if isinstance(rule, dict) else None) or []
                if not isinstance(tools, list) or not all(isinstance(t, str) for t in tools):
                    continue
                if (tools == [REPLY]) if tool == REPLY else (tools != [REPLY] and _tool_matches(tools, tool)):
                    found.append("%s %s" % (p["id"] if owner["id"] == org["id"] else "%s/%s" % (owner["id"], p["id"]),
                                            p["title"]))
                    break
        return found

    def hook_failed(self, actor, tool, kind, detail, let_through):
        """Relic's hook failed while it checked a call (or a reply) of this session: protocol.hook_failed where the
        session works, and protocol.hook_alert in that organization's group chat once a day per kind of failure."""
        org, member = self.whoami(self.focused(actor))
        if not org:
            return
        body = {"tool": tool, "kind": kind, "detail": str(detail)[:300], "let_through": bool(let_through)}
        with self.db() as db:
            self._event(db, org["id"], member, "protocol.hook_failed", body)
            fresh = db.execute("INSERT INTO check_alerts VALUES(?,?,?,?) ON CONFLICT(org_id, protocol_id, kind) DO "
                               "UPDATE SET at=excluded.at WHERE excluded.at - check_alerts.at >= ?",
                               (org["id"], self.HOOK, kind, time.time(), self.ALERT_EVERY)).rowcount
            if fresh:
                self._event(db, org["id"], member, "protocol.hook_alert", body)

    def check_reply(self, actor, text, continuing=False):
        """(allowed, reasons) for the reply that ends a member's turn, the text the person reads: the rules on Reply
        (check or deny) of the strong protocols in effect where the session works this turn, run by the Stop hook. A
        program gets {"tool": "Reply", "input": {"text": ...}} and the rest of a call (relic_core/checker.py); a review
        counts as a deny, since a reply has no reviewer."""
        text = text if isinstance(text, str) else ""
        actor = self.focused(actor)
        org, member = self.whoami(actor)
        if alpha.on():  # [Alpha rules]
            return self._alpha_gate(actor, REPLY, {"text": text}, continuing=continuing)
        if not org or not text.strip():
            return True, []
        role = org["members"][member].get("role", "")
        tool_input = {"text": text}
        reasons, checks = [], []
        for owner, p in self.effective_protocols(org):
            if p["status"] != "active" or p["strength"] != "strong":
                continue
            pid = p["id"] if owner["id"] == org["id"] else "%s/%s" % (owner["id"], p["id"])
            for rule in p["rules"]:
                if rule.get("tools") != [REPLY] or not rule_applies(rule, member, role, REPLY, tool_input):
                    continue
                label = "%s %s" % (pid, p["title"])
                if rule["effect"] == "deny":
                    reasons.append("%s: %s" % (label, rule.get("reason", "blocked by an adopted protocol.")))
                elif rule["effect"] == "check":
                    checks.append((owner, p, pid, label, rule))
        outcomes = self._run_checks(org, member, role, checks, REPLY, tool_input)
        for (owner, p, pid, label, rule), outcome in zip(checks, outcomes):
            if outcome["decision"] != "allow":
                reasons.append("%s: %s" % (label, outcome["reason"]))
        if reasons:
            self.turn_note(actor, friction="reply blocked by protocol: " + reasons[0][:120])
        with self.db() as db:
            if reasons:
                self._event(db, org["id"], member, "protocol.blocked", {"tool": REPLY, "reasons": reasons})
            if checks:
                self._record_checks(db, org, member, REPLY, tool_input, checks, outcomes)
                if not reasons:
                    self._note_unchecked(db, actor, checks, outcomes, "reply")
        return not reasons, reasons

    # ---------------- [Alpha rules] one gate for tools and Reply ----------------
    def _alpha_results(self, org, member, tool, data, cwd, last_edit, deadline):
        """One result per covered check in book order. Only check programs run concurrently."""
        role = org["members"][member].get("role", "")
        results, programs, jobs = [], [], []
        recent = None
        for p in org["protocols"].values():
            if p["status"] != "active":
                continue
            for number, rule in enumerate(p["rules"], 1):
                row = {"id": p["id"], "version": p["version"], "rule": number,
                       "effect": rule.get("effect") if isinstance(rule, dict) else None}
                try:
                    validate_rules([rule])
                    if (rule["tools"] == [REPLY]) != (tool == REPLY):
                        continue
                    if not rule_applies(rule, member, role, tool, data, cwd):
                        continue
                    effect = rule["effect"]
                    if effect == "check" and checker.sha256(rule["code"]) != rule.get("code_sha256"):
                        row.update(error="tampered", detail="Check fingerprint mismatch",
                                   decision=rule.get("on_error", "allow"))
                    elif effect == "check":
                        if recent is None:
                            recent, _ = self._recent_calls(org["id"], member)
                        call = self._check_call(org, member, role, p["id"], p, tool, data, recent, last_edit)
                        jobs.append((rule["code"], call))
                        programs.append((row, rule))
                    elif effect == "require_before":
                        done = self._has_activity_since(org["id"], member, rule["before"], last_edit or 0)
                        row.update(decision="allow" if done else "deny",
                                   reason="" if done else (rule.get("reason") or "Prerequisite missing.") + alpha.wanted(rule))
                    elif effect == "require_review":
                        row.update(decision="review", reason=rule.get("reason") or "Approval required.")
                    else:
                        row.update(decision="deny", reason=rule.get("reason") or "This action matches the protocol.")
                except Exception as error:
                    fallback = "deny" if isinstance(rule, dict) and rule.get("on_error") == "deny" else "allow"
                    row.update(error="invalid", detail=str(error)[:300], decision=fallback)
                results.append(row)
        for (row, rule), answer in zip(programs, checker.run_many(jobs, deadline=deadline)):
            if "error" in answer:
                row.update(error=answer["error"], detail=answer.get("detail", "")[:300],
                           decision=rule.get("on_error", "allow"))
            else:
                row.update(decision=answer["decision"], reason=answer["reason"])
        return results

    def experiment_seat(self, actor):
        org, member = self.require(actor)
        if ((os.getenv("RELIC_ORG") and os.environ["RELIC_ORG"] != org["id"])
                or (os.getenv("RELIC_MEMBER") and os.environ["RELIC_MEMBER"] != member)
                or org["members"][member].get("carrier") != self.split_actor(actor)[0]):
            raise OrgError("Session does not match the experiment seat.")
        return org, member

    def _alpha_gate(self, actor, raw_tool, raw_input, cwd=None, continuing=False):
        deadline = time.monotonic() + 10  # reserve time for hook startup, process cleanup, the store and delivery
        org, member = self.experiment_seat(actor)
        oid = org["id"]
        tool, data = normalize(raw_tool, raw_input)
        call = dict(alpha.input_record(raw_input), call_id=uuid.uuid4().hex, tool=tool, raw_tool=raw_tool)
        cwd = self._tool_cwd(org, member, data, cwd) if tool != REPLY else None
        with self.db() as db:
            where, args = self._activity_scope(db, oid, member)
            last_edit, edits = db.execute("SELECT MAX(at), COUNT(*) FROM activity WHERE " + where +
                                         " AND kind='edit' AND failed=0", args).fetchone()
        results = [] if is_relic_tool(tool) else self._alpha_results(org, member, tool, data, cwd, last_edit, deadline)
        draws, selected = {}, []
        for row in results:
            pid = row["id"]
            p = org["protocols"][pid]
            row.update(alpha=alpha.of(p), blocked=False)
            if row["decision"] != "allow":
                if pid not in draws:
                    # The single team is identified by its name. Store IDs are randomly assigned.
                    draws[pid] = alpha.draw(org["name"], pid, p["version"], member, tool, alpha.retry_input(tool, data), edits)
                row.update(drawn=draws[pid], blocked=draws[pid] < row["alpha"])
                if row["blocked"]:
                    selected.append(row)

        reasons, approved, rid = [], None, None
        visible = selected
        if selected and tool != REPLY and all(row["decision"] == "review" for row in selected):
            binding = [[r["id"], r["version"], r["rule"]] for r in selected]
            action = {"tool": raw_tool, "input": raw_input, "cwd": cwd, "paths": path_rules.records(_paths_of(data), cwd)}
            # BEGIN IMMEDIATE precedes both the lookup and the change to used. No stale reads or partial grants.
            with self.change(oid) as (current, db):
                if current.get("task_started_at") != org.get("task_started_at"):
                    raise OrgError("The task changed while the call was being checked. Try it again.")
                approved = self._approved_review(current, member, tool, action, binding)
                if approved:
                    current["reviews"][approved]["status"] = "used"
                    self._event(db, oid, member, "protocol.review_used",
                                {"call_id": call["call_id"], "reviews": [approved], "checks": binding})
            if approved:
                for row in selected:
                    row.update(approved=approved, blocked=False)
            else:
                # Members see all review violations in book order. Only the drawn checks bind approval.
                visible = [r for r in results if r["decision"] == "review"]
                rid, asked = self._request_review(oid, member, [r["id"] for r in visible], tool, action,
                                                  visible[0]["reason"], binding, call["call_id"], org.get("task_started_at"))
                reasons.append(way_past(rid, asked))
        if not approved:
            for row in visible:
                p = org["protocols"][row["id"]]
                why = row.get("reason") or p["guidance"]
                reasons.append("%s %s: %s" % (p["id"], p["title"], why))
        if tool == REPLY:
            with self.change(oid) as (current, db):
                seat = current["members"][member]
                n = seat.get("reply_blocks", 0) if continuing else 0
                if reasons and n >= 3:
                    self._event(db, oid, member, "protocol.reply_unresolved",
                                {"call_id": call["call_id"], "blocks": n})
                    reasons.clear()
                    for row in selected:
                        row.update(blocked=False, limit_reached=True)
                seat["reply_blocks"] = n + 1 if reasons else 0

        if reasons and not alpha.frozen():
            self.turn_note(actor, friction="blocked by protocol: " + reasons[0][:120])
        with self.db() as db:
            call.update(call_blocked=bool(reasons), checks=len(results), request_id=rid,
                        check_errors=sum("error" in r for r in results))
            for row in results:
                if "error" in row:
                    kind = "check_error"
                    row["on_error"] = row["decision"]
                elif "approved" in row:
                    kind = "approved"
                else:
                    kind = "complied" if row["decision"] == "allow" else "violated"
                self._event(db, oid, member, "protocol." + kind, dict(call, **row))
                if row["effect"] == "check":
                    key = "error:" + row["error"] if "error" in row else row["decision"]
                    db.execute("INSERT INTO check_counts VALUES(?,?,?,1,?) ON CONFLICT(org_id, protocol_id, outcome) "
                               "DO UPDATE SET n=n+1, last_at=excluded.last_at", (oid, row["id"], key, time.time()))
            self._event(db, oid, member, "protocol.call", dict(call, blocked=bool(reasons)))
            if reasons:
                self._event(db, oid, member, "protocol.blocked",
                            {"call_id": call["call_id"], "tool": tool, "reasons": reasons})
        return not reasons, reasons

    # ---------------- check rules: running them ----------------
    ALERT_EVERY = 24 * 3600  # a failure of one kind of one protocol's program is announced once a day

    def _run_checks(self, org, member, role, checks, tool, tool_input):
        """For each check rule that covers the call, what it does with it: {decision, reason, error, detail}. decision
        is the program's answer, or the rule's on_error when the program failed (error: its kind) or its code is not
        the code recorded when the protocol was proposed (error: tampered)."""
        if not checks:
            return []
        recent, last_edit = self._recent_calls(org["id"], member)
        results, jobs = [None] * len(checks), []
        for i, (owner, p, pid, label, rule) in enumerate(checks):
            code = rule.get("code") or ""
            if checker.sha256(code) != rule.get("code_sha256"):
                results[i] = {"error": "tampered", "detail": "the code is not the code that was proposed and voted on "
                                                             "(its sha256 differs from the one recorded)"}
            else:
                jobs.append((i, code, self._check_call(org, member, role, pid, p, tool, tool_input, recent, last_edit)))
        for (i, _, _), result in zip(jobs, checker.run_many([(code, call) for _, code, call in jobs])):
            results[i] = result
        return [self._check_outcome(rule, result) for (_, _, _, _, rule), result in zip(checks, results)]

    @staticmethod
    def _check_outcome(rule, result):
        if "error" not in result:
            return {"decision": result["decision"], "reason": result["reason"], "error": None, "detail": ""}
        on_error = rule.get("on_error") if rule.get("on_error") in checker.ON_ERROR else "allow"
        why = ("its check program is not the one voted on (the code changed after it was proposed)"
               if result["error"] == "tampered" else
               "its check program failed (%s: %s)" % (result["error"], " ".join(str(result.get("detail") or "").split())[:200]))
        return {"decision": on_error, "error": result["error"], "detail": str(result.get("detail") or ""),
                "reason": "%s, and this protocol %s the call when that happens (on_error %s). Tell the organization: a "
                          "revision (supersedes) fixes it" % (why, "blocks" if on_error == "deny" else "allows", on_error)}

    def _recent_calls(self, org_id, member):
        """([the member's latest tool calls here, newest first], time of its latest edit or None), as a check program
        gets them: tool, kind (edit, run, other), summary, failed, at (ISO) and ts (seconds)."""
        enabled = alpha.on()
        with self.db() as db:
            where, args = self._activity_scope(db, org_id, member)
            if enabled:
                where += " AND kind!='relic'"
            rows = db.execute("SELECT tool, kind, summary, failed, at FROM activity WHERE " + where +
                              " ORDER BY id DESC LIMIT ?", (*args, checker.RECENT)).fetchall()
            edit = db.execute("SELECT MAX(at) FROM activity WHERE " + where + " AND kind='edit'" +
                              (" AND failed=0" if enabled else ""), args).fetchone()[0]
        recent = [checker.both_times({"tool": short_tool(tool or ""), "kind": kind,
                                      "summary": summary if enabled and tool == "Bash" else
                                      " ".join(str(summary or "").split())[:200], "failed": bool(failed)},
                                     "at", "ts", default=at) for tool, kind, summary, failed, at in rows]
        return recent, edit

    @staticmethod
    def _check_call(org, member, role, pid, p, tool, tool_input, recent, last_edit):
        """The call a check program gets (see relic_core/checker.py and the skill)."""
        data, clipped = checker.clip(tool_input)
        call = {"tool": tool, "input": data, "member": member, "role": role,
                "harness": (org["members"].get(member) or {}).get("harness") or "", "org_id": org["id"],
                "org_name": org["name"], "protocol_id": pid, "protocol_title": p["title"], "recent": recent}
        if clipped:
            call["input_clipped"] = True
        checker.both_times(call, "last_edit_at", "last_edit_ts", default=last_edit)
        return checker.both_times(call, "now", "now_ts", default=time.time())

    def _record_checks(self, db, org, member, tool, tool_input, checks, outcomes):
        """Allowed calls are only counted. A deny or a review is an event (protocol.checked) where the call was made; a
        failure is an event there too (protocol.check_failed) and is announced in the group chat of the protocol's
        organization (protocol.check_alert), once a day per protocol and kind of failure."""
        stamp = time.time()
        what = str(tool_input.get("command") or ", ".join(_paths_of(tool_input)) or canonical(tool_input))
        for (owner, p, pid, label, rule), outcome in zip(checks, outcomes):
            key = ("error:" + outcome["error"]) if outcome["error"] else outcome["decision"]
            db.execute("INSERT INTO check_counts VALUES(?,?,?,1,?) ON CONFLICT(org_id, protocol_id, outcome) DO UPDATE "
                       "SET n=n+1, last_at=excluded.last_at", (owner["id"], p["id"], key, stamp))
            if outcome["error"]:
                self._event(db, org["id"], member, "protocol.check_failed",
                            {"id": pid, "kind": outcome["error"], "detail": outcome["detail"][:300], "tool": tool,
                             "on_error": outcome["decision"]})
                fresh = db.execute("INSERT INTO check_alerts VALUES(?,?,?,?) ON CONFLICT(org_id, protocol_id, kind) DO "
                                   "UPDATE SET at=excluded.at WHERE excluded.at - check_alerts.at >= ?",
                                   (owner["id"], p["id"], outcome["error"], stamp, self.ALERT_EVERY)).rowcount
                if fresh:
                    away = {} if owner["id"] == org["id"] else {"org": org["id"], "org_name": org["name"]}
                    self._event(db, owner["id"], member if not away else qualified(org["id"], member),
                                "protocol.check_alert", dict({"id": p["id"], "title": p["title"],
                                                              "kind": outcome["error"], "detail": outcome["detail"][:300],
                                                              "on_error": outcome["decision"]}, **away))
            elif outcome["decision"] != "allow":
                self._event(db, org["id"], member, "protocol.checked",
                            {"id": pid, "decision": outcome["decision"], "reason": outcome["reason"], "tool": tool,
                             "input": what[:200]})

    def check_trouble(self, org):
        """[(protocol as named in org, title, {kind of failure: count}, time of the latest failure)] for the check rules
        in effect in org whose programs have failed."""
        wanted = {(owner["id"], p["id"]): (p["id"] if owner["id"] == org["id"] else "%s/%s" % (owner["id"], p["id"]),
                                           p["title"])
                  for owner, p in self.effective_protocols(org) if p.get("status") == "active" and has_check(p)}
        if not wanted:
            return []
        with self.db() as db:
            rows = db.execute("SELECT org_id, protocol_id, outcome, n, last_at FROM check_counts "
                              "WHERE outcome LIKE 'error:%'").fetchall()
        found = {}
        for org_id, pid, outcome, n, last in rows:
            if (org_id, pid) in wanted:
                kinds, latest = found.get((org_id, pid), ({}, 0.0))
                kinds[outcome.split(":", 1)[1]] = n
                found[(org_id, pid)] = (kinds, max(latest, last or 0.0))
        return [(wanted[key][0], wanted[key][1], kinds, latest) for key, (kinds, latest) in found.items()]

    # ---------------- copies to the person ----------------
    # A protocol with a check rule takes effect by the organization's vote alone (or as issued from above); the person
    # is sent a copy with its summary_for_person. The person reads it in the Relic App, marks it read or retires the
    # protocol at once: the person is above every organization and needs no vote.
    def _copy_to_person(self, db, org, p):
        if not has_check(p):
            return None
        votes = p.get("votes") or {}
        body = {"org": org["id"], "org_name": org["name"], "protocol_id": p["id"], "title": p["title"],
                "summary": p.get("summary_for_person") or "", "rationale": p.get("rationale") or "",
                "author": p.get("author"), "issued_by": p.get("issued_by"),
                "approved_by": [m for m, v in votes.items() if v.get("vote") == "approve" and m != p.get("author")],
                "activated_at": p.get("activated_at"), "supersedes": p.get("supersedes"), "version": p.get("version"),
                "inherit": inherits(p), "rules": p.get("rules") or []}
        cid = db.execute("INSERT INTO cc(org_id, protocol_id, body, at) VALUES(?,?,?,?)",
                         (org["id"], p["id"], json.dumps(body, ensure_ascii=False), now())).lastrowid
        self._event(db, org["id"], p.get("author") or HUMAN, "protocol.copied", {"id": p["id"], "cc": cid})
        return cid

    def copies(self, limit=200, cid=None):
        """What was copied to the person, newest first (with cid: that copy only): each copy as it was sent (org,
        org_name, protocol_id, title, summary, author, issued_by, approved_by, activated_at, supersedes, version,
        inherit, rules), with read and read_at, the protocol as it is now (status, retired_by, retired_at,
        superseded_by; org_status) and how its check programs answered so far (stats: allow, deny, review, error,
        total)."""
        with self.db() as db:
            if cid is None:
                rows = db.execute("SELECT id, org_id, protocol_id, body, at, read_at FROM cc ORDER BY id DESC LIMIT ?",
                                  (int(limit),)).fetchall()
            else:
                rows = db.execute("SELECT id, org_id, protocol_id, body, at, read_at FROM cc WHERE id=?",
                                  (int(cid),)).fetchall()
            counts = db.execute("SELECT org_id, protocol_id, outcome, n FROM check_counts").fetchall()
        stats = {}
        for org_id, pid, outcome, n in counts:
            s = stats.setdefault((org_id, pid), {"allow": 0, "deny": 0, "review": 0, "error": 0})
            key = "error" if outcome.startswith("error:") else outcome
            s[key] = s.get(key, 0) + (n or 0)
        orgs = {o["id"]: o for o in self.list_orgs()}
        out = []
        for row_id, org_id, pid, body, at, read_at in rows:
            item = json.loads(body)
            org = orgs.get(org_id) or {}
            p = (org.get("protocols") or {}).get(pid) or {}
            s = dict(stats.get((org_id, pid)) or {"allow": 0, "deny": 0, "review": 0, "error": 0})
            s["total"] = sum(s.values())
            item.update(id=row_id, at=at, read=bool(read_at), read_at=read_at, status=p.get("status"),
                        retired_by=p.get("retired_by"), retired_at=p.get("retired_at"),
                        superseded_by=p.get("superseded_by"), org_status=org.get("status"),
                        org_name=org.get("name") or item.get("org_name"), stats=s)
            out.append(item)
        return out

    def copy(self, cid):
        """One copy (as copies() gives it), or None."""
        return next(iter(self.copies(cid=cid)), None)

    def unread_copies(self):
        with self.db() as db:
            return db.execute("SELECT COUNT(*) FROM cc WHERE read_at IS NULL").fetchone()[0]

    def read_copy(self, cid):
        """The person read a copy ("got it")."""
        with self.db() as db:
            return db.execute("UPDATE cc SET read_at=? WHERE id=? AND read_at IS NULL", (now(), int(cid))).rowcount

    # The person's protocol lock (2026-12-18, the person: 「给那个 Relic 的插件增加一个锁定 Protocol 的功能，就不让他们自己
    # 再去造新的 Protocol 了」). While an organization's protocols are locked, its members neither propose (new protocols,
    # revisions, retirements) nor vote, and no organization above issues protocols into it. The protocols in effect keep
    # binding and their use is recorded as before. Only the person locks and unlocks (the Relic App's
    # /api/org/<id>/protocol_lock, scripts/relic_protocol_lock.py), and the person can still retire and issue protocols
    # there. A lock covers the organization's subgroups too (members make those themselves, so a subgroup is no way
    # around it); set with inherit, it covers every organization below.
    def protocol_lock(self, org):
        """The lock in effect in org, or None: its own, else the nearest lock above it that reaches it (set with
        inherit, or org is a subgroup of the locked organization, at any depth of subgroups). A dict with by, at,
        reason, inherit and the locked organization's id and name (org, org_name)."""
        own = org.get("protocol_lock")
        if own:
            return dict(own, org=org["id"], org_name=org["name"])
        through_subgroups = kind_of(org) == "subgroup"
        for above in self.ancestors(org):
            lock = above.get("protocol_lock")
            if lock and (lock.get("inherit") or through_subgroups):
                return dict(lock, org=above["id"], org_name=above["name"])
            through_subgroups = through_subgroups and kind_of(above) == "subgroup"
        return None

    @staticmethod
    def lock_text(lock):
        """What a member reads where a protocol lock is in effect (refusals, its context and status)."""
        return ("The person has locked the protocols of %s and %s (since %s UTC%s): no protocol can be proposed, "
                "revised, retired or voted on there until the person unlocks them. The protocols in effect keep "
                "binding: record their use as before, and keep lessons in reflections or documents." % (
                    lock.get("org_name") or lock.get("org"),
                    "every organization below it" if lock.get("inherit") else "its subgroups",
                    str(lock.get("at") or "")[:16].replace("T", " "),
                    "; the person's reason: %s" % lock["reason"] if lock.get("reason") else ""))

    def lock_protocols_by_person(self, org_id, locked=True, reason="", inherit=False):
        """The person locks (locked=True) or unlocks an organization's protocols. Locking again replaces the reason
        and inherit. Returns {org_id, name, own: this organization's own lock or None, in_effect: the lock in effect
        here, its own or one from above}."""
        alpha.require_writable()
        with self.change(org_id) as (org, db):
            if locked:
                org["protocol_lock"] = {"by": HUMAN, "at": now(), "reason": str(reason or "").strip()[:500],
                                        "inherit": bool(inherit)}
                self._event(db, org_id, HUMAN, "protocol.locked", {"inherit": bool(inherit),
                                                                  "reason": org["protocol_lock"]["reason"]})
            elif org.pop("protocol_lock", None) is not None:
                self._event(db, org_id, HUMAN, "protocol.unlocked", {})
            own = org.get("protocol_lock")
        org = self.get(org_id)
        return {"org_id": org_id, "name": org["name"], "own": own, "in_effect": self.protocol_lock(org)}

    def retire_by_person(self, org_id, protocol_id):
        """The person retires a protocol (from the Relic App): it stops binding at once, and so does its inherited copy
        in every organization below. No vote: the person is above every organization. Both group chats get a notice and
        members see it in their status."""
        alpha.require_writable()
        if alpha.on():  # [Alpha rules]
            raise OrgError("Retiring protocols by hand is disabled in this single-organization experiment.")
        ref = "%s/%s" % (org_id, protocol_id)
        below = [d for d in self.descendants(org_id)
                 if any("%s/%s" % (o["id"], q["id"]) == ref for o, q in self.inherited_protocols(d))]
        with self.change(org_id) as (org, db):
            p = org["protocols"].get(protocol_id)
            if not p:
                raise OrgError("Unknown protocol " + str(protocol_id))
            if p["status"] != "active":
                raise OrgError("%s is not in effect (it is %s)." % (protocol_id, p["status"]))
            p.update(status="retired", retired_at=now(), retired_by=HUMAN)
            self._event(db, org_id, HUMAN, "protocol.retired_by_person", {"id": protocol_id, "title": p["title"]})
            self._close_rivals(org, db, protocol_id)  # a revision passed later would bring it back
            name = org["name"]
        for d in below:
            with self.change(d["id"]) as (there, db):
                self._event(db, d["id"], HUMAN, "protocol.retired_by_person",
                            {"id": ref, "title": p["title"], "from": org_id, "from_name": name})
                self._close_rivals(there, db, ref)
        return {"org_id": org_id, "protocol_id": protocol_id, "status": "retired", "below": [d["id"] for d in below]}

    def issue_by_person(self, org_id, a):
        """The person puts a protocol into effect in an organization at once, with no vote: the person is above every
        organization, and what the person asks for is final. a: title, rationale, strength (weak: guidance and
        trigger; strong: rules, and summary_for_person with a check rule), inherit (true: the organizations below are
        bound too). No organization can revise, override or retire it; the person can retire it."""
        alpha.require_writable()
        if alpha.on():  # [Alpha rules]
            raise OrgError("Issuing protocols by hand is disabled in this single-organization experiment.")
        strength = a.get("strength", "weak")
        if strength not in ("weak", "strong"):
            raise OrgError("strength: weak (guidance) or strong (executable rules).")
        if not a.get("title") or not a.get("rationale"):
            raise OrgError("A protocol needs a title and a rationale.")
        target = self.get(org_id)
        if not target:
            raise OrgError("Unknown organization " + str(org_id))
        rules, summary = [], None
        if strength == "weak":
            if a.get("rules"):
                raise OrgError("Weak protocols carry guidance only; use strength strong for rules.")
            if not all(isinstance(a.get(k), str) and a[k].strip() for k in ("guidance", "trigger")):
                raise OrgError("A weak protocol needs guidance and a trigger (when it applies).")
        else:
            rules, summary = self.prepare_rules(a.get("rules"), a.get("summary_for_person"), target, a["title"])
        issued = {"person": True, "member": HUMAN, "name": "the person"}
        inherit = bool(a.get("inherit", a.get("downward")))
        with self.change(org_id) as (org, db):
            org["counters"]["protocol"] += 1
            pid = "P%d" % org["counters"]["protocol"]
            p = {"id": pid, "title": a["title"], "rationale": a["rationale"], "strength": strength,
                 "guidance": a.get("guidance") or "", "trigger": a.get("trigger") or "", "scope": a.get("scope") or "",
                 "rules": rules, "evidence": a.get("evidence") or [], "episode_id": None, "supersedes": None,
                 "retire_target": None, "version": 1, "author": HUMAN, "issued_by": issued, "inherit": inherit,
                 "downward": inherit, "status": "active", "votes": {}, "uses": [], "created_at": now(),
                 "activated_at": now()}
            if summary:
                p["summary_for_person"] = summary
            org["protocols"][pid] = p
            self._event(db, org_id, HUMAN, "protocol.activated", {"id": pid, "strength": strength, "issued_by": issued})
        return p

    def retired_by_person(self, org, limit=5):
        """[(protocol as named in org, title, when)]: protocols the person retired, of this organization and the
        inheritable ones of the organizations above it, the latest first."""
        found = [(p["id"], p["title"], p.get("retired_at") or "") for p in org["protocols"].values()
                 if p.get("retired_by") == HUMAN]
        for above in self.ancestors(org):
            found += [("%s/%s" % (above["id"], p["id"]), p["title"], p.get("retired_at") or "")
                      for p in (above.get("protocols") or {}).values() if p.get("retired_by") == HUMAN and inherits(p)]
        return sorted(found, key=lambda item: item[2], reverse=True)[:limit]

    def _approved_review(self, org, member, tool, tool_input, binding=None):
        key = canonical([tool, tool_input, binding] if binding else [tool, tool_input])  # [Alpha rules]
        for rid, r in org["reviews"].items():
            if r["subject"] == member and r["status"] == "approved" and r["action"] == key:
                return rid
        return None

    def _request_review(self, org_id, member, pids, tool, tool_input, why=None, binding=None, call_id=None, task_started_at=None):
        """The request for this exact call that rules send to review, one per call however many rules do (pids: the
        protocols, as named in this organization; why: the first rule's own reason). A new one is sent at once to the
        members who can approve it (reviewers), and their auto-wake brings them to it: nobody waits for someone who
        does not know. Returns (request id, the reviewers asked now: [] when the request was already open)."""
        pids = list(dict.fromkeys(pids))
        key = canonical([tool, tool_input, binding] if binding else [tool, tool_input])  # [Alpha rules]
        with self.change(org_id) as (org, db):
            if binding and org.get("task_started_at") != task_started_at:
                raise OrgError("The task changed while the call was being checked. Try it again.")
            for rid, r in org["reviews"].items():
                if r["subject"] == member and r["status"] == "pending" and r["action"] == key:
                    r["protocols"] = list(dict.fromkeys((r.get("protocols") or [r["protocol_id"]]) + pids))
                    return rid, []
            org["counters"]["review"] += 1
            rid = "R%d" % org["counters"]["review"]
            # [Alpha rules] Reviewers see the member's input, not the host paths in the approval key.
            visible = tool_input["input"] if binding else tool_input
            summary = visible.get("command") or visible.get("file_path") or canonical(visible)[:200]
            org["reviews"][rid] = {"id": rid, "protocol_id": pids[0], "protocols": pids, "kind": "review",
                                   "subject": member, "tool": tool, "summary": str(summary)[:300], "action": key,
                                   "status": "pending", "at": now()}
            if binding:
                org["reviews"][rid].update(checks=binding, call_id=call_id)
            if why:
                org["reviews"][rid]["why"] = str(why)[:checker.REASON_MAX]
            reviewers = self.reviewers(org, member)
            org["reviews"][rid]["asked"] = reviewers
            request = {"id": rid, "protocol_id": pids[0], "asked": reviewers}
            if binding:
                request.update(call_id=call_id, checks=binding)
            self._event(db, org_id, member, "review.requested", request)
            r = dict(org["reviews"][rid])
        if reviewers:
            from . import i18n
            self.send_system(org_id, reviewers, i18n.t("review.asked", id=rid, member=member, tool=tool,
                                                       summary=r["summary"][:200], why=r.get("why") or "-",
                                                       protocols=", ".join(pids)))
        return rid, reviewers

    @staticmethod
    def reviewers(org, subject):
        """Who is asked to review a member's call: the leaders (those who are someone else), otherwise the other
        members; three at most."""
        heads = [m for m in leaders(org) if m in org["members"] and m != subject]
        if heads:
            return heads[:3]
        return [m for m in org["members"] if m != subject][:3]

    def review(self, actor, op, a):
        org, member = self.require(actor)
        if op == "list":
            return [dict({k: r[k] for k in ("id", "protocol_id", "subject", "tool", "summary", "status")},
                         protocols=r.get("protocols") or [r["protocol_id"]],
                         **({"why": r["why"]} if r.get("why") else {}))
                    for r in org["reviews"].values() if r["status"] == "pending"]
        if op != "approve":
            raise OrgError("review ops: list, approve.")
        with self.change(org["id"]) as (org, db):
            r = org["reviews"].get(a.get("request_id"))
            if not r or r["status"] != "pending":
                raise OrgError("No pending review with that id.")
            if r["subject"] == member:
                raise OrgError("Another member has to approve your action.")
            if not a.get("note"):
                raise OrgError("Say what you checked.")
            r.update(status="approved", reviewer=member, note=a["note"][:500], approved_at=now())
            self._event(db, org["id"], member, "review.approved", {"id": r["id"], "subject": r["subject"]})
        from . import i18n
        self.send_system(org["id"], [r["subject"]], i18n.t("review.approved", id=r["id"], reviewer=member,
                                                           summary=r["summary"][:200]))
        if alpha.on():
            return {k: v for k, v in r.items() if k not in ("action", "call_id", "checks")}
        return r

    # ---------------- activity (called from PostToolUse) ----------------
    def record_activity(self, actor, tool, tool_input, failed=False, output="", cwd=None):
        tool, tool_input = normalize(tool, tool_input)
        actor = self.focused(actor)  # work done for the organization the session works for now
        org, member = self.whoami(actor)
        relic = is_relic_tool(tool)
        if not org or (relic and (not alpha.on() or failed)):
            return
        kind = "relic" if relic else activity_kind(tool)
        if relic:  # The hook stamps the actor, the member never supplies it.
            tool_input = {k: v for k, v in tool_input.items() if k != "actor"}
        file_paths = path_rules.records(_paths_of(tool_input), self._tool_cwd(org, member, tool_input, cwd))
        summary = ((", ".join(_paths_of(tool_input)) if kind == "edit" else tool_input.get("command")) or _path_of(tool_input)
                   or next((str(tool_input[k]) for k in ("url", "query", "pattern", "description") if tool_input.get(k)), ""))
        # friction markers count only in the output of git commands: the same words inside files an agent reads
        # (a patch, a ticket) are not friction between members
        is_git = tool == "Bash" and "git " in str(tool_input.get("command", ""))
        signals = [m for m in FRICTION_MARKERS if m in (output or "")] if is_git else []
        limit = alpha.BASH_SUMMARY_LIMIT if alpha.on() and tool == "Bash" else 500
        with self.db() as db:
            row = db.execute("INSERT INTO activity(org_id,member,tool,kind,summary,failed,at,paths) VALUES(?,?,?,?,?,?,?,?)",
                       (org["id"], member, tool, kind, str(summary)[:limit], int(bool(failed)), time.time(),
                        json.dumps(file_paths, ensure_ascii=False)))
            if alpha.on():  # [Alpha rules]
                db.execute("INSERT INTO activity_input VALUES(?,?)", (row.lastrowid, canonical(tool_input)))
        if relic:  # A prerequisite only. Do not start a turn or add friction.
            return
        if failed:
            # which tool, on what, and the first line of what went wrong
            why = next((line.strip() for line in str(output or "").splitlines() if line.strip()), "")
            friction = "tool failed: %s %s%s" % (short_tool(tool), " ".join(str(summary).split())[:120],
                                                 (" (%s)" % why[:160]) if why else "")
        else:
            friction = ("friction (%s): %s" % (", ".join(signals), str(summary)[:120])) if signals else None
        self.turn_note(actor, friction=friction)

    # Automatic turn episodes: each carrier's stretch of work is an episode. A turn with friction signals
    # (failed calls, blocked actions, rejected pushes, conflicts) asks its member for a reflection.
    def turn_note(self, actor, friction=None):
        org, member = self.whoami(actor)
        if not org or not org.get("automatic_reflection", True):
            return
        with self.change(org["id"]) as (org, db):
            seat = org["members"][member]
            ep = org["episodes"].get(seat.get("turn_episode") or "")
            if not ep or ep["status"] != "open":
                org["counters"]["episode"] += 1
                eid = "E%d" % org["counters"]["episode"]
                ep = org["episodes"][eid] = {"id": eid, "title": "%s's work turn" % member, "kind": "turn", "owner": member,
                                             "participants": [member], "status": "open", "opened_at": now(),
                                             "reflections": {}, "friction": []}
                seat["turn_episode"] = eid
            if friction:
                ep.setdefault("friction", []).append(friction)

    def _close_turn(self, org, db, member):
        seat = org["members"].get(member) or {}
        ep = org["episodes"].get(seat.get("turn_episode") or "")
        if not ep or ep["status"] != "open":
            return None
        ep.update(status="closed", outcome="observed", closed_at=now(),
                  summary="%d friction signal(s) observed" % len(ep.get("friction", [])))
        seat["turn_episode"] = None
        self._event(db, org["id"], member, "episode.closed", {"id": ep["id"], "kind": "turn",
                                                               "friction": len(ep.get("friction", []))})
        return ep

    def start_orgbench_task(self, org_id):
        """[Alpha rules] Start a fresh activity window without discarding the team's history."""
        with self.change(org_id) as (org, db):
            org["task_started_at"] = time.time()
            org["task_activity_after"] = db.execute(
                "SELECT COALESCE(MAX(id), 0) FROM activity").fetchone()[0]
            for review in org["reviews"].values():
                if review["status"] in ("pending", "approved"):
                    review["status"] = "expired"
            for member in org["members"]:
                self._close_turn(org, db, member)

    def end_turn(self, actor):
        """A turn ended: close the session's open turn episodes in every seat it holds and go back to its main seat
        (focus). Returns the first episode closed (None when there was none)."""
        seats = self.seats_of(actor)
        self.clear_focus(actor)
        closed = []
        for org, member, _ in seats:
            if not (org["members"][member].get("turn_episode")):
                continue
            with self.change(org["id"]) as (org, db):
                ep = self._close_turn(org, db, member)
                if ep:
                    closed.append(ep)
        return closed[0] if closed else None

    @staticmethod
    def _activity_scope(db, org_id, member, since=0):
        where = "org_id=? AND member=?"
        if not alpha.on():
            return where, (org_id, member)
        start, after = db.execute("SELECT json_extract(body, '$.task_started_at'), "
                                  "json_extract(body, '$.task_activity_after') FROM orgs WHERE id=?",
                                  (org_id,)).fetchone()
        args = (org_id, member)
        if after is None:  # Stores whose current task started before the activity boundary was recorded.
            return where + " AND at>=?", (*args, max(start or 0, since))
        # The prerequisite may itself be the latest successful edit.
        return where + " AND id>? AND at>=?", (*args, after, since)

    def _last_activity(self, org_id, member, kind):
        with self.db() as db:
            where, args = self._activity_scope(db, org_id, member)
            success = " AND failed=0" if alpha.on() else ""
            row = db.execute("SELECT MAX(at) FROM activity WHERE " + where + " AND kind=?" + success,
                             (*args, kind)).fetchone()
        return row[0] if row else None

    def _has_activity_since(self, org_id, member, before, since):
        with self.db() as db:
            if alpha.on():  # [Alpha rules]
                where, args = self._activity_scope(db, org_id, member, since)
                rows = db.execute("SELECT tool, body FROM activity JOIN activity_input USING(id) WHERE " + where +
                                  " AND failed=0", args)
                return any(_tool_matches(before["tools"], tool) and
                           _contains(before.get("input_contains", []), json.loads(body)) for tool, body in rows)
            rows = db.execute("SELECT tool, summary FROM activity WHERE org_id=? AND member=? AND at>=? AND failed=0",
                              (org_id, member, since)).fetchall()
        for tool, summary in rows:
            if _tool_matches(before["tools"], tool) and all(n.casefold() in (summary or "").casefold()
                                                           for n in before.get("input_contains", [])):
                return True
        return False

    def events(self, org_id, kinds=None):
        with self.db() as db:
            rows = db.execute("SELECT seq, member, kind, body, at FROM events WHERE org_id=? ORDER BY seq", (org_id,)).fetchall()
        out = [{"seq": r[0], "member": r[1], "kind": r[2], "body": json.loads(r[3]), "at": r[4]} for r in rows]
        return [e for e in out if not kinds or e["kind"] in kinds]
