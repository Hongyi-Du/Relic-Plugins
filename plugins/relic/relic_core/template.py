"""Organization templates: how a team works, without the team.

A template is a folder (or a zip of one) holding template.json (format relic.template/1), a quick start and examples.
It carries a team's roles and how they may be merged, its protocols (guidance), its documents with blanks for the new
team's own problem, the research project's settings (review mode, verifiers, call seats, budget shape) and the
questions asked at import (setup): the problem and its original statement, the verification environment, the
workspace, the models each role runs on, and the budget.

Import never spends and never runs: it creates a new organization (never touching another one, never taking over a
task), prepares its seats without starting a session, issues the template's protocols, writes its documents, sets up
the research project and creates a folder per seat. The verifiers' commands stay untrusted until the person trusts
them (scripts/relic_template.py trust, or the Relic App), so a template's commands never run on import or preview.

Export is an allow-list: the organization's name and purpose, its members' role names and duties, its active weak
protocols, the documents named for it, and the project's settings with every local path turned back into a setup
blank. Accounts, credentials, sessions, message and task ids, results, readings and used quota, strong rules and the
original team's approvals are left out. Every text of a package is scanned before it is written or imported: an
absolute path, something that looks like a credential, a session id or an organization id stops it.
"""
import io
import json
import os
import re
import shutil
import time
import zipfile
from pathlib import Path

from . import alpha, research
from .research import connect
from .store import HUMAN, OrgError, check_member_name, now

FORMAT = "relic.template/1"
MANIFEST = "template.json"
SETUP_KINDS = ("text", "lean", "folder", "seats", "budget", "choice")
TOP_KEYS = {"format", "id", "version", "name", "description", "requires", "organization", "roles", "protocols",
            "documents", "tasks", "project", "setup", "examples", "provenance", "quickstart"}
ROLE_KEYS = {"key", "member", "title", "duties", "leader", "harness_hint", "model_hint", "independent_of", "mode",
             "max_chars", "max_output"}
PROJECT_KEYS = {"id", "title", "problem", "statement", "rules", "review", "verifiers", "seats", "budget", "access"}
TEXT_FILES = (".md", ".json", ".lean", ".txt", ".py", ".toml")
BLOCKED_FILES = (".exe", ".dll", ".so", ".dylib", ".ps1", ".bat", ".cmd", ".sh", ".command", ".msi", ".jar", ".pyc",
                 ".sqlite", ".sqlite3", ".db", ".env", ".pem", ".key", ".pfx")
PATH = re.compile(r"(?<![\w/])(?:[A-Za-z]:[\\/][^\s\"'`]*|\\\\[^\s\"'`]+|/(?:Users|home|root|mnt|Volumes)/[^\s\"'`]+)")
SECRET = re.compile(r"(sk-[A-Za-z0-9_\-]{16,}|gh[pousr]_[A-Za-z0-9]{20,}|xox[abpr]-[A-Za-z0-9\-]{10,}|AKIA[0-9A-Z]{16}|"
                    r"AIza[0-9A-Za-z_\-]{30,}|eyJ[A-Za-z0-9_\-]{20,}\.[A-Za-z0-9_\-]{10,}|"
                    r"(?i:(?:password|passwd|api[_ -]?key|secret|access[_ -]?token|refresh[_ -]?token|密码)\s*[:=：]\s*\S{6,}))")
SESSION = re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b")
ORG_ID = re.compile(r"\borg_[0-9a-f]{6}\b")
ACTOR = re.compile(r"\b(?:codex|antigravity|claude-chat|chatgpt):[\w\-]{8,}")
SEMVER = re.compile(r"^\d+\.\d+\.\d+(?:-[0-9A-Za-z.\-]+)?$")


# ---------------------------------------------------------------- reading a package
def load(path):
    """(manifest, {relative path: bytes}) of a template folder or zip."""
    if alpha.on():  # [Alpha rules]
        raise OrgError("Templates are disabled for this experiment. Use the protocol book transfer instead.")
    path = Path(path)
    files = {}
    if path.is_dir():
        for f in sorted(path.rglob("*")):
            if f.is_file():
                rel = f.relative_to(path).as_posix()
                if not rel.startswith((".git/", "__pycache__/")):
                    files[rel] = f.read_bytes()
    elif path.is_file() and zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as z:
            names = [n for n in z.namelist() if not n.endswith("/")]
            prefix = os.path.commonprefix(names) if names and all("/" in n for n in names) else ""
            prefix = prefix[:prefix.rfind("/") + 1] if prefix else ""
            for name in names:
                if ".." in Path(name).parts or name.startswith("/"):
                    raise OrgError("The template archive holds a path outside itself: %s" % name)
                files[name[len(prefix):]] = z.read(name)
    else:
        raise OrgError("No template at %s (a folder with template.json, or a zip of one)." % path)
    if MANIFEST not in files:
        raise OrgError("%s has no template.json." % path)
    try:
        manifest = json.loads(files[MANIFEST].decode("utf-8-sig"))
    except ValueError as error:
        raise OrgError("template.json is not valid JSON: %s" % error)
    return manifest, files


def package_digest(files):
    import hashlib
    h = hashlib.sha256()
    for name in sorted(files):
        h.update(name.encode("utf-8") + b"\0" + files[name] + b"\0")
    return h.hexdigest()


def _strings(value, where=""):
    if isinstance(value, dict):
        for k, v in value.items():
            yield from _strings(v, "%s.%s" % (where, k) if where else str(k))
    elif isinstance(value, list):
        for i, v in enumerate(value):
            yield from _strings(v, "%s[%d]" % (where, i))
    elif isinstance(value, str):
        yield where, value


def scan_text(text):
    """What may not travel in a template: [(kind, the text found)]."""
    found = []
    for kind, pattern in (("local path", PATH), ("credential", SECRET), ("session id", SESSION),
                          ("organization id", ORG_ID), ("session", ACTOR)):
        for m in pattern.finditer(text):
            found.append((kind, m.group(0)[:80]))
    return found


def validate(manifest, files):
    """(problems that stop it, warnings)."""
    problems, warnings = [], []
    if manifest.get("format") != FORMAT:
        problems.append("format is not %s" % FORMAT)
    for key in sorted(set(manifest) - TOP_KEYS):
        problems.append("unknown field %s (a template carries only its allow-listed fields)" % key)
    if not re.fullmatch(r"[a-z0-9][a-z0-9\-]{1,63}", str(manifest.get("id") or "")):
        problems.append("id is a short lowercase name (letters, digits, -)")
    if not SEMVER.match(str(manifest.get("version") or "")):
        problems.append("version is a semantic version (1.0.0)")
    roles = manifest.get("roles") or []
    if not roles:
        problems.append("a template has roles")
    members = set()
    for role in roles:
        extra = set(role) - ROLE_KEYS
        if extra:
            problems.append("role %s has fields a template does not carry: %s" % (role.get("key"), ", ".join(sorted(extra))))
        try:
            members.add(check_member_name(role.get("member") or ""))
        except OrgError:
            problems.append("role %s needs a member name (a short word)" % role.get("key"))
    if sum(1 for r in roles if r.get("leader")) != 1:
        problems.append("exactly one role leads (leader: true)")
    project = manifest.get("project") or {}
    for key in sorted(set(project) - PROJECT_KEYS):
        problems.append("project.%s is not carried by a template" % key)
    for name, spec in ((project.get("verifiers") or {}).items()):
        if spec.get("trusted"):
            problems.append("verifier %s arrives trusted: trust is the importing person's, never the template's" % name)
    for setup in manifest.get("setup") or []:
        if setup.get("kind") not in SETUP_KINDS:
            problems.append("setup %s has an unknown kind" % setup.get("key"))
    for where, text in _strings(manifest):
        for kind, hit in scan_text(text):
            problems.append("%s in template.json %s: %s" % (kind, where, hit))
    for name, data in files.items():
        lower = name.lower()
        if lower.endswith(BLOCKED_FILES):
            problems.append("%s: programs, scripts that run on their own, databases and keys do not travel in a "
                            "template" % name)
            continue
        if lower.endswith(TEXT_FILES) and name != MANIFEST:
            text = data.decode("utf-8", "replace")
            for kind, hit in scan_text(text):
                problems.append("%s in %s: %s" % (kind, name, hit))
        elif name != MANIFEST and not lower.endswith((".png", ".svg", ".jpg")):
            warnings.append("%s is kept as data and never opened by Relic" % name)
    return problems, warnings


# ---------------------------------------------------------------- the dependency check (what this computer has)
def dependencies(manifest, answers=None):
    """What the template needs here and what is missing, with the fix for each: [{what, ok, detail, fix}]."""
    from . import platform_support
    answers = answers or {}
    out = []
    harnesses = set()
    seats = answers.get("seats") or {}
    for role in manifest.get("roles") or []:
        choice = seats.get(role["key"]) or {}
        if choice.get("same_as"):
            continue
        harnesses.add(choice.get("harness") or role.get("harness_hint") or "claude-code")
    fixes = {"claude-code": ("claude", "Install Claude Code (https://claude.com/claude-code) and sign in once: claude"),
             "codex": ("codex", "Install the Codex app or CLI (https://developers.openai.com/codex) and sign in"),
             "antigravity": ("agy", "Install Antigravity and its command-line client (agy), then sign in: agy login")}
    for harness in sorted(harnesses - {"fake"}):  # fake: Relic's own stand-in client for tests and acceptance runs
        exe_name, fix = fixes.get(harness, (harness, "Install %s" % harness))
        exe = platform_support.find_executable(exe_name)
        out.append({"what": "client:" + harness, "ok": bool(exe), "detail": "found" if exe else "not found",
                    "fix": "" if exe else fix})
    verifiers = (manifest.get("project") or {}).get("verifiers") or {}
    if any((spec.get("kind") or name) == "lean" for name, spec in verifiers.items()):
        lean = platform_support.find_executable("lean")
        lake = platform_support.find_executable("lake")
        project_dir = answers.get("lean_project") or ""
        out.append({"what": "lean", "ok": bool(lean or lake), "detail": "found" if (lean or lake) else "not found",
                    "fix": "" if (lean or lake) else "Install Lean 4 with elan (https://lean-lang.org/install), or "
                    "name the folder of a toolchain you have; checks wait until Lean is there"})
        if project_dir:
            ok = (Path(project_dir) / "lakefile.lean").is_file() or (Path(project_dir) / "lakefile.toml").is_file() \
                or (Path(project_dir) / "lean-toolchain").is_file()
            out.append({"what": "lean_project", "ok": ok, "detail": project_dir,
                        "fix": "" if ok else "The Lean project folder needs a lakefile (lake new <name> math) or a "
                        "lean-toolchain file"})
    workspace = answers.get("workspace")
    if workspace is not None:
        parent = Path(workspace).parent if not Path(workspace).exists() else Path(workspace)
        writable = parent.exists() and os.access(parent, os.W_OK)
        out.append({"what": "workspace", "ok": writable, "detail": workspace,
                    "fix": "" if writable else "Choose a folder you can write to"})
    return out


# ---------------------------------------------------------------- answers
def _fill(text, answers):
    """A template text with its {blanks} filled from the answers (unknown blanks stay as they are)."""
    if not isinstance(text, str):
        return text
    def one(m):
        key = m.group(1)
        value = answers.get(key)
        return str(value) if isinstance(value, (str, int, float)) and value != "" else m.group(0)
    return re.sub(r"\{([a-z_]+)\}", one, text)


def _local(value, lang):
    if isinstance(value, dict):
        return value.get(lang) or value.get("zh-CN") or value.get("en-US") or next(iter(value.values()), "")
    return value or ""


def session_config(seat, workspace):
    """How Relic starts a session seat's sessions (relic_template.py start, or 新会话 in the App): the client, model and
    effort the answers chose, the seat's own folder, and for Claude Code or Codex the desktop app wherever Relic can
    start members there (platform_support.new_member_surface), so the person finds them next to their own sessions.
    None for a call seat: research op=run makes its one-shot calls, it has no session."""
    if seat["mode"] != "session":
        return None
    from . import platform_support, runner
    config = runner.default_config(seat["harness"])
    if seat["harness"] in ("claude-code", "codex"):
        config.update(surface=platform_support.new_member_surface(seat["harness"]), effort=seat["effort"],
                      folder=str(workspace / seat["member"]) if workspace else config["folder"])
    if "model" in config:
        config["model"] = seat["model"]
    return config


def plan_seats(manifest, answers):
    """[{role, member, roles, harness, model, mode}] after merging, and the independence warnings."""
    roles = manifest.get("roles") or []
    by_key = {r["key"]: r for r in roles}
    choices = (answers or {}).get("seats") or {}
    seats, merged_into, warnings = {}, {}, []
    for role in roles:
        choice = choices.get(role["key"]) or {}
        host = choice.get("same_as")
        if host:
            if host not in by_key or (choices.get(host) or {}).get("same_as"):
                raise OrgError("Role %s is merged into %s, which is not a role of its own." % (role["key"], host))
            merged_into[role["key"]] = host
            continue
        seats[role["key"]] = {"role": role["key"], "member": role["member"], "roles": [role["key"]],
                              "harness": choice.get("harness") or role.get("harness_hint") or "claude-code",
                              "model": choice.get("model") or role.get("model_hint") or "",
                              "effort": choice.get("effort") or "", "mode": choice.get("mode") or role.get("mode") or
                              "session", "leader": bool(role.get("leader"))}
    for key, host in merged_into.items():
        seats[host]["roles"].append(key)
        if by_key[key].get("leader"):
            seats[host]["leader"] = True
    for seat in seats.values():
        for key in seat["roles"]:
            clash = [k for k in by_key[key].get("independent_of") or [] if k in seat["roles"]]
            for other in clash:
                warnings.append("%s and %s are held by one seat (%s): %s is not independent of %s" % (
                    key, other, seat["member"], key, other))
    for key, role in by_key.items():
        for other in role.get("independent_of") or []:
            a, b = _host(key, merged_into), _host(other, merged_into)
            if a != b and a in seats and b in seats and seats[a]["model"] and seats[a]["model"] == seats[b]["model"]:
                warnings.append("%s and %s run on the same model (%s): their judgments are not independent" % (
                    key, other, seats[a]["model"]))
    return list(seats.values()), warnings


def _host(key, merged):
    return merged.get(key, key)


def missing_answers(manifest, answers):
    """The required questions left blank. An empty budget or seat choice is an answer: no limit beyond the template's
    defaults, the roles' own hints."""
    out = []
    for setup in manifest.get("setup") or []:
        value = (answers or {}).get(setup["key"])
        if setup.get("required") and (value is None or isinstance(value, str) and not value.strip()):
            out.append(setup["key"])
    return out


# ---------------------------------------------------------------- preview and import
def workspace_of(answers):
    """The workspace answer as a full path (a relative one is taken from where the import runs), or None."""
    value = (answers or {}).get("workspace")
    if not isinstance(value, str) or not value.strip():
        return None
    return Path(os.path.abspath(Path(value.strip()).expanduser()))


def _verifier_cwd(spec, answers, workspace):
    """Where a verifier runs: its folder from the answers, else the workspace (as import sets it)."""
    cwd = _fill(spec.get("cwd") or "", answers)
    if re.search(r"\{[a-z_]+\}", cwd) or not cwd:
        cwd = str(workspace) if workspace else ""
    return cwd


def _inside_relic(folder):
    root = Path(__file__).resolve().parents[3]  # the folder Relic was installed or extracted to
    try:
        Path(os.path.abspath(folder)).relative_to(root)
        return True
    except ValueError:
        return False


def preview(path, answers=None, lang="zh-CN"):
    """What importing would create, what is missing, and what would wait for the person: nothing is written, run or
    spent."""
    manifest, files = load(path)
    problems, warnings = validate(manifest, files)
    answers = answers or {}
    seats, independence = ([], []) if problems else plan_seats(manifest, answers)
    project = manifest.get("project") or {}
    workspace = workspace_of(answers)
    verifiers = []
    for name, spec in (project.get("verifiers") or {}).items():
        command = [_fill(c, answers) for c in spec.get("command") or []]
        verifiers.append({"name": name, "kind": spec.get("kind") or name, "command": command,
                          "cwd": _verifier_cwd(spec, answers, workspace), "trusted": False})
        if "{lean_project}" in (spec.get("cwd") or "") and not (answers.get("lean_project") or "").strip():
            core = [n for n, s in (project.get("verifiers") or {}).items()
                    if n != name and (s.get("kind") or n) == "lean" and "{lean_project}" not in (s.get("cwd") or "")]
            if core:
                warnings.append("verifier %s runs in the Lean project folder, which is not filled in: with core Lean "
                                "only, use %s" % (name, core[0]))
    if workspace and _inside_relic(workspace):
        warnings.append("the workspace %s is inside Relic's own folder: an upgrade or uninstall removes it" % workspace)
    org = manifest.get("organization") or {}
    return {"template": {"id": manifest.get("id"), "version": manifest.get("version"),
                         "name": _local(manifest.get("name"), lang), "digest": package_digest(files)},
            "problems": problems, "warnings": warnings + independence,
            "organization": {"name": _fill(_local(org.get("name"), lang), answers),
                             "purpose": _fill(_local(org.get("purpose"), lang), answers)},
            "seats": seats, "protocols": [_local(p.get("title"), lang) for p in manifest.get("protocols") or []],
            "documents": list((manifest.get("documents") or {}).keys()),
            "tasks": [_local(t.get("title"), lang) for t in manifest.get("tasks") or []],
            "verifiers": verifiers, "setup": manifest.get("setup") or [],
            "missing": missing_answers(manifest, answers),
            "dependencies": dependencies(manifest, dict(answers, workspace=str(workspace)) if workspace else answers),
            "spends": "nothing: import starts no session and no model call, and runs no command",
            "examples": manifest.get("examples") or []}


def import_template(store, path, answers, lang="zh-CN", by=HUMAN, trust_verifiers=False):
    """Create a new organization from a template with the person's answers. Returns what was created."""
    alpha.require_writable()
    manifest, files = load(path)
    problems, _ = validate(manifest, files)
    if problems:
        raise OrgError("The template cannot be imported: " + "; ".join(problems[:8]))
    missing = missing_answers(manifest, answers)
    if missing:
        raise OrgError("Answer the template's questions first: " + ", ".join(missing))
    for where, text in _strings(answers or {}):
        for kind, hit in scan_text(text):
            if kind == "credential":
                raise OrgError("An answer holds what looks like a credential (%s): a template never takes one." % where)
    seats, warnings = plan_seats(manifest, answers)
    org_def = manifest.get("organization") or {}
    name = _fill(_local(org_def.get("name"), lang), answers) or _local(manifest.get("name"), lang)
    purpose = _fill(_local(org_def.get("purpose"), lang), answers)
    org = store.found(name, purpose, org_def.get("governance") or "leader")
    org_id = org["id"]
    by_key = {r["key"]: r for r in manifest.get("roles") or []}
    workspace = workspace_of(answers)
    ordered = sorted(seats, key=lambda s: not s["leader"])
    for seat in ordered:
        titles = " / ".join(_local(by_key[k].get("title"), lang) for k in seat["roles"])
        store.add_seat(org_id, seat["member"], titles, session_config(seat, workspace))
        if workspace:
            (workspace / seat["member"]).mkdir(parents=True, exist_ok=True)
    for p in manifest.get("protocols") or []:
        store.issue_by_person(org_id, {"title": _fill(_local(p.get("title"), lang), answers),
                                       "rationale": _fill(_local(p.get("rationale"), lang), answers),
                                       "guidance": _fill(_local(p.get("guidance"), lang), answers),
                                       "trigger": _fill(_local(p.get("trigger"), lang), answers),
                                       "strength": "weak", "evidence": ["template:%s@%s" % (manifest["id"],
                                                                                            manifest["version"])]})
    members = {s["member"] for s in seats}
    role_member = {}
    for seat in seats:
        for k in seat["roles"]:
            role_member[k] = seat["member"]
    with store.change(org_id) as (o, db):
        for key, text in (manifest.get("documents") or {}).items():
            o["documents"][key] = {"body": _fill(_local(text, lang), answers), "revision": 1, "author": HUMAN,
                                   "at": now()}
        for task in manifest.get("tasks") or []:
            o["counters"]["task"] += 1
            tid = "T%d" % o["counters"]["task"]
            owner = role_member.get(task.get("role")) or ordered[0]["member"]
            o["tasks"][tid] = {"id": tid, "title": _fill(_local(task.get("title"), lang), answers), "owner": owner,
                               "status": "open", "evidence": [], "created_by": HUMAN, "at": now()}
        o["template"] = {"id": manifest["id"], "version": manifest["version"], "digest": package_digest(files),
                         "imported_at": now(), "warnings": warnings}
        store._event(db, org_id, HUMAN, "organization.template_imported", {"id": manifest["id"],
                                                                          "version": manifest["version"]})
    proj_def = manifest.get("project") or {}
    pid = proj_def.get("id") or research.DEFAULT_PROJECT
    body = research.default_project(_fill(_local(proj_def.get("title"), lang), answers))
    body["problem"] = _fill(_local(proj_def.get("problem"), lang), answers) or answers.get("problem", "")
    body["statement"] = {"text": answers.get("statement_text") or "", "lean": answers.get("statement_lean") or ""}
    body["rules"] = _fill(_local(proj_def.get("rules"), lang), answers)
    body["review"] = dict(proj_def.get("review") or {"mode": "blind", "reveal": "all"})
    body["access"] = dict(proj_def.get("access") or {"read": ["*"], "write": ["*"]})
    body["workspace"] = str(workspace) if workspace else ""
    verifiers = {}
    from . import research_verify
    for vname, spec in (proj_def.get("verifiers") or {}).items():
        filled = dict(spec, command=[_fill(c, answers) for c in spec.get("command") or []],
                      cwd=_fill(spec.get("cwd") or "", answers))
        if re.search(r"\{[a-z_]+\}", filled["cwd"]) or not filled["cwd"]:
            filled["cwd"] = str(workspace) if workspace else ""
        verifiers[vname] = research_verify.checked_spec(vname, filled)
    body["verifiers"] = verifiers
    call_seats = {}
    for seat in seats:
        if seat["mode"] != "calls":
            continue
        roles = [by_key[k] for k in seat["roles"]]
        call_seats[seat["member"]] = {"harness": seat["harness"], "model": seat["model"], "effort": seat["effort"],
                                      "duties": " ".join(_fill(_local(r.get("duties"), lang), answers) for r in roles),
                                      "max_chars": max([int(r.get("max_chars") or 0) for r in roles] or [0]) or 1200,
                                      "max_output": max([int(r.get("max_output") or 0) for r in roles] or [0]) or 0}
    body["seats"] = call_seats
    body["budget"] = _budget_from(answers.get("budget") or {}, proj_def.get("budget") or {})
    body["template"] = {"id": manifest["id"], "version": manifest["version"]}
    # the roles as the template defines them (merged ones too): an export gives the next team the same choice
    body["roles"] = [{k: r[k] for k in sorted(ROLE_KEYS) if k in r} for r in manifest.get("roles") or []]
    with connect(store) as db:
        db.execute("BEGIN IMMEDIATE")
        research.save_project(db, org_id, pid, body)
    trusted = []
    if trust_verifiers and by == HUMAN:
        for vname in verifiers:
            research_verify.trust(store, org_id, pid, vname)
            trusted.append(vname)
    org = store.get(org_id)
    return {"org_id": org_id, "name": name, "seats": [{"member": s["member"], "roles": s["roles"],
                                                       "harness": s["harness"], "model": s["model"], "mode": s["mode"],
                                                       "surface": ((org["members"][s["member"]].get("config") or {})
                                                                   .get("surface"))}
                                                      for s in seats],
            "project": pid, "verifiers_trusted": trusted, "warnings": warnings,
            "next": "Start the session seats with relic_template.py start --org <id> (in the Claude or Codex desktop "
                    "app where Relic can start them there, so the person finds them next to their own sessions; not "
                    "as terminal sessions), and run call seats with research op=run; trust the verifiers' commands "
                    "when you have read them."}


def _budget_from(answers, shape):
    """The project's budget from the person's answers, on the template's shape (stop_at_reset, max_concurrent)."""
    accounts = {}
    defaults = (shape.get("defaults") or {})
    for account, rule in (answers or {}).items():
        if not isinstance(rule, dict):
            continue
        merged = dict(defaults)
        merged.update({k: v for k, v in rule.items() if k in ("ceiling", "baseline", "allow", "reset", "stop_at_reset",
                                                                "five_hour_floor", "max_concurrent", "reader",
                                                                "require_reading", "max_age", "billing")})
        accounts[account] = merged
    return {"accounts": accounts}


# ---------------------------------------------------------------- export
def export(store, org_id, path, by=HUMAN, documents=None, template_id=None, version="1.0.0", scrub=False, name=None,
           keep_purpose=False):
    """This organization as a template package written to path (a folder; a .zip path writes a zip). Refused when
    anything that may not travel is found, unless scrub replaces it with a blank. The organization's own name and
    purpose name its problem, which may be private research: they become blanks the importer fills, unless the
    exporter keeps the purpose (keep_purpose)."""
    if alpha.on():  # [Alpha rules]
        raise OrgError("Templates are disabled for this experiment. Use the protocol book transfer instead.")
    if not path:
        raise OrgError("Name the folder (or .zip) to write the template to (path).")
    org = store.get(org_id)
    proj = research.get_project(store, org_id, research.DEFAULT_PROJECT) or {}
    leader = org.get("leader")
    seats_cfg = proj.get("seats") or {}
    roles = []
    # An organization made from a template exports the template's roles, merged ones included, with who must stay
    # independent of whom; a member added since then becomes a role of its own.
    for role in proj.get("roles") or []:
        role = dict(role)
        call = seats_cfg.get(role.get("member")) or {}
        if call:
            role.update(mode="calls", harness_hint=call.get("harness") or role.get("harness_hint") or "claude-code")
        roles.append(role)
    covered = {r.get("member") for r in roles}
    for member, seat in org["members"].items():
        if seat.get("ex_officio") or member in covered:
            continue
        call = seats_cfg.get(member) or {}
        roles.append({"key": member, "member": member, "title": seat.get("role") or member,
                      "duties": call.get("duties") or "", "leader": member == leader,
                      "harness_hint": call.get("harness") or seat.get("harness") or "claude-code",
                      "mode": "calls" if member in seats_cfg else "session"})
    if roles and not any(r.get("leader") for r in roles):
        roles[0]["leader"] = True
    protocols = [{"title": p["title"], "rationale": p.get("rationale", ""), "guidance": p.get("guidance", ""),
                  "trigger": p.get("trigger", "")}
                 for p in (org.get("protocols") or {}).values() if p.get("status") == "active" and p.get("strength") == "weak"]
    docs = {k: org["documents"][k]["body"] for k in (documents or []) if k in org.get("documents", {})}
    verifiers = {}
    for name, spec in (proj.get("verifiers") or {}).items():
        verifiers[name] = {"kind": spec.get("kind"), "command": [_blank_paths(c) for c in spec.get("command") or []],
                           "cwd": "{lean_project}" if spec.get("cwd") else "", "timeout": spec.get("timeout")}
    manifest = {
        "format": FORMAT, "id": template_id or "exported-team", "version": version,
        "name": {"zh-CN": name or "导出的团队结构", "en-US": name or "Exported team structure"},
        "description": {"zh-CN": "一个组织的角色、协议、文档和研究设置（不含成员、会话、成果和题目）。",
                        "en-US": "An organization's roles, protocols, documents and research settings, without its "
                                 "members, sessions, results or problem."},
        "organization": {"name": "{problem}",
                         "purpose": org.get("purpose", "") if keep_purpose else
                         {"zh-CN": "攻关题目：{problem}。原命题（冻结）：{statement_text}。",
                          "en-US": "Problem: {problem}. Original statement (frozen): {statement_text}."},
                         "governance": org.get("governance") or "leader"},
        "roles": roles, "protocols": protocols, "documents": docs, "tasks": [],
        "project": {"id": research.DEFAULT_PROJECT, "title": "{problem}", "rules": proj.get("rules", ""),
                    "review": proj.get("review") or {"mode": "open", "reveal": "all"}, "verifiers": verifiers,
                    "budget": {"defaults": {"stop_at_reset": True, "max_concurrent": 1}}},
        "setup": STANDARD_SETUP,
        "provenance": {"exported": now(), "relic": _relic_version(), "from": "an organization (identity left out)"}}
    if scrub:
        manifest = _scrubbed(manifest)
    files = {MANIFEST: json.dumps(manifest, ensure_ascii=False, indent=1).encode("utf-8"),
             "README.md": QUICK_README.encode("utf-8")}
    problems, warnings = validate(manifest, files)
    if problems:
        raise OrgError("Export stopped: %s. Remove those from the organization's texts, leave the documents out, or "
                       "export with scrub=true to blank them." % "; ".join(problems[:6]))
    out = Path(path)
    if out.suffix.lower() == ".zip":
        out.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            for name, data in files.items():
                z.writestr("%s/%s" % (manifest["id"], name), data)
    else:
        out.mkdir(parents=True, exist_ok=True)
        for name, data in files.items():
            (out / name).write_bytes(data)
    with store.db() as db:
        store._event(db, org_id, by, "organization.template_exported", {"id": manifest["id"], "version": version})
    return {"path": str(out), "id": manifest["id"], "version": version, "digest": package_digest(files),
            "warnings": warnings, "roles": [r["member"] for r in roles], "protocols": len(protocols),
            "documents": list(docs)}


def _blank_paths(text):
    return PATH.sub("{lean_project}", text) if isinstance(text, str) else text


def _scrubbed(value):
    if isinstance(value, dict):
        return {k: _scrubbed(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_scrubbed(v) for v in value]
    if isinstance(value, str):
        for pattern, blank in ((PATH, "{path}"), (SECRET, "[removed]"), (SESSION, "[session]"), (ORG_ID, "[organization]"),
                               (ACTOR, "[session]")):
            value = pattern.sub(blank, value)
    return value


def _relic_version():
    from . import __version__
    return __version__


STANDARD_SETUP = [
    {"key": "problem", "kind": "text", "required": True,
     "label": {"zh-CN": "题目", "en-US": "Problem"},
     "help": {"zh-CN": "公开的题目名称，一句话。", "en-US": "The public problem, in one line."}},
    {"key": "statement_text", "kind": "text", "required": True,
     "label": {"zh-CN": "原命题", "en-US": "Original statement"},
     "help": {"zh-CN": "冻结的原命题，用文字写全；之后谁也不能改。", "en-US": "The frozen statement, in words."}},
    {"key": "statement_lean", "kind": "lean", "required": False,
     "label": {"zh-CN": "Lean 目标定理", "en-US": "Lean target theorem"},
     "help": {"zh-CN": "可选：目标定理的 Lean 写法（只写陈述，证明留空）。", "en-US": "Optional: the target in Lean."}},
    {"key": "lean_project", "kind": "folder", "required": False,
     "label": {"zh-CN": "Lean 工程目录", "en-US": "Lean project folder"},
     "help": {"zh-CN": "可选：核验用的 Lean 工程（含 lakefile）。", "en-US": "Optional: the Lean project checks run in."}},
    {"key": "workspace", "kind": "folder", "required": True,
     "label": {"zh-CN": "工作区", "en-US": "Workspace"},
     "help": {"zh-CN": "你自己的文件夹；每个席位一个子目录。", "en-US": "Your folder; one subfolder per seat."}},
    {"key": "seats", "kind": "seats", "required": True,
     "label": {"zh-CN": "可用模型", "en-US": "Models"},
     "help": {"zh-CN": "每个角色用哪个客户端和模型；模型少时可把角色并到一个席位（same_as）。",
              "en-US": "Which client and model each role runs on; merge roles with same_as."}},
    {"key": "budget", "kind": "budget", "required": True,
     "label": {"zh-CN": "预算", "en-US": "Budget"},
     "help": {"zh-CN": "每个账户本周最多再用多少（百分点）；到周重置边界就停。",
              "en-US": "How much more of each account's week this project may use; it stops at the weekly reset."}},
]

QUICK_README = """# Relic template

Import it with Relic: `python -X utf8 scripts/relic_template.py preview <this folder>`, then
`python -X utf8 scripts/relic_template.py import <this folder> --answers answers.json`. Import starts no session and no
model call and runs no command; verifier commands wait until you trust them (`relic_template.py trust`).

用 Relic 导入：先 `preview` 看会建什么、缺什么，再 `import`。导入不启动会话、不调用模型、不运行命令；核验命令要你确认后才会运行。
"""


def copy(store, org_id, answers, path, lang="zh-CN", **kw):
    """Export an organization and import it again as a new one (the same computer, or another data folder)."""
    exported = export(store, org_id, path, **kw)
    return {"exported": exported, "imported": import_template(store, exported["path"], answers, lang=lang)}


def bundled():
    """The templates that come with Relic: [{id, version, name, path}]."""
    root = Path(__file__).resolve().parents[1] / "templates"
    out = []
    for folder in sorted(root.glob("*")) if root.is_dir() else []:
        if (folder / MANIFEST).is_file():
            try:
                manifest = json.loads((folder / MANIFEST).read_text(encoding="utf-8"))
            except ValueError:
                continue
            out.append({"id": manifest.get("id"), "version": manifest.get("version"), "name": manifest.get("name"),
                        "description": manifest.get("description"), "path": str(folder)})
    return out
