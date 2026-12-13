"""Verifiers: Relic itself checks a result's files, so that "verified" is a record Relic made, not a member's word.

A project names its verifiers (research op=project verifiers=...): a Lean checker, or any command that judges a file
(a numeric counterexample check, another proof assistant). A verifier's command runs only after the person trusted it,
in the Relic App or with scripts/relic_template.py trust: a template brings commands, and importing or previewing it
never runs them. Trust is kept with the command's digest; any change to the command, its folder or its kind needs the
person again.

A Lean check records the frozen target statement and its digest, the toolchain and dependency versions (lean-toolchain,
lake-manifest.json), every file's sha256, the command, its folder, the return code, how long it took, and the
unresolved items: sorry, admit, native_decide, axiom declarations, unsafe code, #exit, a kernel-check option turned off,
and every axiom #print axioms reports beyond the allowed ones (propext, Classical.choice, Quot.sound). The verdict is one
of failed (does not compile), rejected (compiles, but with a placeholder or an axiom it may not use), statement_changed
(the target theorem is there with another statement: the problem was changed), partial (every declaration is clean, the
target is not among them), target (the target theorem, with the frozen statement, is proven cleanly), timeout,
untrusted or error. Only partial, target, and a counterexample's clean check raise a result's level; the leader's record
of an external confirmation (verifier external) raises it to external.

Checks run in a process of their own (scripts/research_check.py), at most MAX_RUNNING at once on this computer; the rest
wait in line. While the person is at the computer a check runs at lower priority on a few cores, and gets the whole
machine back when the person leaves (the person's own rule for the Goldbach campaign: 闲置全功率, 回来降载).
"""
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from . import research
from .research import connect, ref_of
from .store import HUMAN, SYSTEM, OrgError, data_home, leads, now

SCHEMA = """
CREATE TABLE IF NOT EXISTS research_checks(org_id TEXT, id TEXT, target TEXT, verifier TEXT, kind TEXT,
    requested_by TEXT, at TEXT, started_at TEXT, ended_at TEXT, status TEXT, verdict TEXT, level TEXT, pid INTEGER,
    record TEXT NOT NULL DEFAULT '{}', PRIMARY KEY(org_id, id));
"""
ALLOWED_AXIOMS = ("propext", "Classical.choice", "Quot.sound")
FORBIDDEN = ("sorry", "admit", "native_decide")
MAX_RUNNING = 2
DEFAULT_TIMEOUT = 3600
OUTPUT_TAIL = 12000
VERDICT_LEVEL = {"target": "target", "partial": "partial"}
KINDS = ("lean", "command", "external")
_READY = set()


def ensure(store):
    key = str(store.path)
    if key in _READY:
        return
    with store.db() as db:
        db.executescript(SCHEMA)
    _READY.add(key)


# ---------------------------------------------------------------- Lean source, as Lean reads it
def strip_lean(text):
    """The source with comments and string literals blanked out (same length, newlines kept), so that a word in a
    comment or a string is never taken for code."""
    out = list(text)
    i, n, depth = 0, len(text), 0
    while i < n:
        if depth:
            if text.startswith("/-", i):
                depth += 1
                out[i] = out[i + 1] = " "
                i += 2
            elif text.startswith("-/", i):
                depth -= 1
                out[i] = out[i + 1] = " "
                i += 2
            else:
                if out[i] != "\n":
                    out[i] = " "
                i += 1
            continue
        if text.startswith("/-", i):
            depth = 1
            out[i] = out[i + 1] = " "
            i += 2
        elif text.startswith("--", i):
            while i < n and text[i] != "\n":
                out[i] = " "
                i += 1
        elif text[i] == '"' and not (i and text[i - 1] == "'"):
            out[i] = " "
            i += 1
            while i < n and text[i] != '"':
                if text[i] == "\\" and i + 1 < n:
                    out[i] = " "
                    i += 1
                if out[i] != "\n":
                    out[i] = " "
                i += 1
            if i < n:
                out[i] = " "
                i += 1
        else:
            i += 1
    return "".join(out)


_WORD = r"(?<![\w.'?!])%s(?![\w'?!])"
_DECL = re.compile(r"^[ \t]*(?:@\[[^\]]*\][ \t]*)?(?:(?:private|protected|noncomputable|nonrec|partial)[ \t]+)*"
                   r"(theorem|lemma|def|abbrev|instance|example|axiom|opaque|structure|inductive|class)\b[ \t]*"
                   r"([^\s:(\[{⦃]*)", re.M)
_SCOPE = re.compile(r"^[ \t]*(namespace|section|end)\b[ \t]*([^\s]*)", re.M)
OPEN = "([{⦃⟨"
CLOSE = ")]}⦄⟩"


def _line_of(text, pos):
    return text.count("\n", 0, pos) + 1


def signature(code, start):
    """The text of a declaration from its keyword up to its := (outside brackets), whitespace folded."""
    depth, i = 0, start
    while i < len(code):
        ch = code[i]
        if ch in OPEN:
            depth += 1
        elif ch in CLOSE:
            depth = max(0, depth - 1)
        elif depth == 0 and code.startswith(":=", i):
            break
        elif depth == 0 and code.startswith("\n", i) and re.match(r"\n[^\s]", code[i:i + 2]) and \
                _DECL.match(code, i + 1):
            break
        i += 1
    return " ".join(code[start:i].split())


def target_signature(statement):
    """The frozen target as compared: its theorem keyword, name and type, without a proof (the last theorem of the
    frozen statement; the definitions before it are compared whole, see frozen_definitions)."""
    code = strip_lean(statement or "")
    found = [m for m in _DECL.finditer(code) if m.group(1) in ("theorem", "lemma")]
    if not found:
        return " ".join(code.split()), None
    last = found[-1]
    return signature(code, last.start(1)).replace("lemma ", "theorem ", 1), last.group(2)


_COMMAND = re.compile(r"^(?:@\[|private\b|protected\b|noncomputable\b|nonrec\b|partial\b|unsafe\b|theorem\b|lemma\b|"
                      r"def\b|abbrev\b|instance\b|example\b|axiom\b|opaque\b|structure\b|inductive\b|class\b|"
                      r"namespace\b|section\b|end\b|open\b|variable\b|universe\b|set_option\b|#|attribute\b|macro\b|"
                      r"syntax\b|notation\b|infix\b|infixl\b|infixr\b|prefix\b|postfix\b|mutual\b|import\b|deriving\b)",
                      re.M)


def declarations_text(code):
    """{name: (kind, the whole declaration, whitespace folded)} of the definitions in stripped code: what a frozen
    statement's definitions are compared with. A definition runs to the next command at the start of a line."""
    starts = [m.start() for m in _COMMAND.finditer(code)] + [len(code)]
    out = {}
    for i, start in enumerate(starts[:-1]):
        m = _DECL.match(code, start)
        if m and m.group(1) in ("def", "abbrev", "structure", "inductive", "class", "instance", "opaque") and m.group(2):
            out[m.group(2)] = (m.group(1), " ".join(code[start:starts[i + 1]].split()))
    return out


def frozen_definitions(statement):
    """The definitions a frozen statement makes before its target theorem: a file has to keep each of them word for
    word, or its proof is about another problem."""
    return declarations_text(strip_lean(statement or ""))


def scan(text, target_statement=""):
    """What a Lean file declares and what it may not contain: {declarations: [{name, kind, line}], unresolved:
    [{what, line}], target: {name, found, matches, expected, found_statement}}."""
    code = strip_lean(text)
    unresolved = []
    for word in FORBIDDEN:
        for m in re.finditer(_WORD % re.escape(word), code):
            unresolved.append({"what": word, "line": _line_of(code, m.start())})
    for pattern, what in ((r"^[ \t]*#exit\b", "#exit"), (r"(?<![\w.])unsafe\b", "unsafe"),
                          (r"implemented_by\b", "implemented_by"), (r"@\[\s*extern\b", "extern"),
                          (r"debug\.skipKernelTC", "debug.skipKernelTC"), (r"\bLean\.ofReduceBool\b", "ofReduceBool")):
        for m in re.finditer(pattern, code, re.M):
            unresolved.append({"what": what, "line": _line_of(code, m.start())})
    scopes, declarations = [], []
    events = sorted([(m.start(), "scope", m) for m in _SCOPE.finditer(code)] +
                    [(m.start(), "decl", m) for m in _DECL.finditer(code)], key=lambda e: e[0])
    for pos, kind, m in events:
        if kind == "scope":
            word, name = m.group(1), m.group(2)
            if word == "namespace":
                scopes.append(("namespace", name))
            elif word == "section":
                scopes.append(("section", name))
            elif scopes:
                scopes.pop()
            continue
        what, name = m.group(1), m.group(2)
        if what == "axiom":
            unresolved.append({"what": "axiom %s" % name, "line": _line_of(code, pos)})
        if what in ("theorem", "lemma") and name:
            prefix = ".".join(n for k, n in scopes if k == "namespace" and n)
            full = name[1:] if name.startswith("_root_.") else (prefix + "." + name if prefix else name)
            declarations.append({"name": full, "short": name, "kind": what, "line": _line_of(code, pos),
                                 "signature": signature(code, m.start(1)).replace("lemma ", "theorem ", 1)})
    target = {}
    if target_statement:
        expected, name = target_signature(target_statement)
        hits = [d for d in declarations if name and (d["short"] == name or d["name"] == name
                                                   or d["name"].endswith("." + name))]
        mine = declarations_text(code)
        changed_defs, missing_defs = [], []
        for def_name, (kind, text) in frozen_definitions(target_statement).items():
            if def_name not in mine:
                missing_defs.append(def_name)
            elif mine[def_name][1] != text:
                changed_defs.append(def_name)
        target = {"name": name, "expected": expected, "found": bool(hits),
                  "matches": any(_same_statement(d["signature"], expected, d["short"], name) for d in hits)
                  and not changed_defs and not missing_defs,
                  "found_statement": hits[0]["signature"] if hits else "", "changed_definitions": changed_defs,
                  "missing_definitions": missing_defs}
    return {"declarations": declarations, "unresolved": sorted(unresolved, key=lambda u: u["line"]), "target": target}


def _same_statement(found, expected, found_name, expected_name):
    """The two signatures say the same thing: equal once whitespace is folded and the name is the same."""
    norm = lambda s: re.sub(r"\s+", " ", s.replace("lemma ", "theorem ", 1)).strip()
    return norm(found).replace(" " + found_name, " " + expected_name, 1) == norm(expected)


AXIOMS_LINE = re.compile(r"'([^']+)' depends on axioms: \[([^\]]*)\]")
NO_AXIOMS = re.compile(r"'([^']+)' does not depend on any axioms")


def parse_axioms(output):
    """{declaration: [axioms]} from #print axioms output."""
    found = {}
    for m in AXIOMS_LINE.finditer(output or ""):
        found[m.group(1)] = [a.strip() for a in m.group(2).split(",") if a.strip()]
    for m in NO_AXIOMS.finditer(output or ""):
        found[m.group(1)] = []
    return found


def lean_versions(cwd, file_path):
    """The toolchain and dependency versions a check ran with: lean-toolchain, lake-manifest.json packages and their
    revisions, found in the check's folder or above the file."""
    found = {}
    places = [Path(cwd)] if cwd else []
    places += list(Path(file_path).resolve().parents)[:6]
    for folder in places:
        toolchain = folder / "lean-toolchain"
        if "toolchain" not in found and toolchain.is_file():
            found["toolchain"] = toolchain.read_text(encoding="utf-8", errors="replace").strip()[:200]
        manifest = folder / "lake-manifest.json"
        if "packages" not in found and manifest.is_file():
            try:
                data = json.loads(manifest.read_text(encoding="utf-8"))
                found["packages"] = {p.get("name"): p.get("rev") for p in data.get("packages") or [] if p.get("name")}
                found["manifest_sha256"] = research.file_digest(manifest)[0]
            except (OSError, ValueError):
                pass
    return found


# ---------------------------------------------------------------- verifiers and the person's trust
def spec_digest(spec):
    """What the person trusts: the verifier's kind, command, folder and timeout."""
    kept = {k: spec.get(k) for k in ("kind", "command", "cwd", "timeout", "allowed_axioms", "pass_level")}
    return hashlib.sha256(json.dumps(kept, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def checked_spec(name, spec):
    if not re.fullmatch(r"[a-z][a-z0-9_-]{0,31}", str(name or "")):
        raise OrgError("A verifier's name is a short lowercase word, e.g. lean or numeric.")
    if not isinstance(spec, dict):
        raise OrgError("A verifier is {kind, command, cwd?, timeout?, allowed_axioms?, pass_level?}.")
    kind = spec.get("kind") or ("lean" if name == "lean" else "command")
    if kind not in ("lean", "command"):
        raise OrgError("A verifier's kind is lean or command (external confirmations need no verifier).")
    command = spec.get("command")
    if not isinstance(command, list) or not command or not all(isinstance(c, str) and c for c in command):
        raise OrgError("command is the program and its arguments as a list, with {file} where the checked file goes, "
                       "e.g. [\"lake\", \"env\", \"lean\", \"{file}\"].")
    if not any("{file}" in c for c in command):
        raise OrgError("command must name the checked file with {file}.")
    timeout = int(spec.get("timeout") or DEFAULT_TIMEOUT)
    out = {"kind": kind, "command": command, "cwd": str(spec.get("cwd") or ""),
           "timeout": max(10, min(timeout, 24 * 3600))}
    if kind == "lean":
        out["allowed_axioms"] = list(spec.get("allowed_axioms") or ALLOWED_AXIOMS)
    else:
        level = spec.get("pass_level") or "partial"
        if level not in ("partial", "counterexample"):
            raise OrgError("pass_level of a command verifier: partial or counterexample.")
        out["pass_level"] = level
    if spec.get("trusted"):
        out["trusted"] = spec["trusted"]
    return out


def trust(store, org_id, project, name, by=HUMAN, on=True):
    """The person trusts (or stops trusting) a verifier's command. Only the person: the Relic App, or
    scripts/relic_template.py trust in the person's own terminal."""
    if by != HUMAN:
        raise OrgError("Only the person trusts a verifier's command (Relic App, or scripts/relic_template.py trust).")
    ensure(store)
    with connect(store) as db:
        db.execute("BEGIN IMMEDIATE")
        proj = research.project_body(db, org_id, project)
        if not proj or name not in (proj.get("verifiers") or {}):
            raise OrgError("Project %s has no verifier %s." % (project, name))
        spec = proj["verifiers"][name]
        if on:
            spec["trusted"] = {"by": HUMAN, "at": now(), "digest": spec_digest(spec)}
        else:
            spec.pop("trusted", None)
        research.save_project(db, org_id, project, proj)
        store._event(db, org_id, HUMAN, "research.verifier_trust", {"project": project, "verifier": name, "on": on,
                                                                     "command": spec["command"]})
        waiting = 0
        if on:  # the checks that waited for this trust run now
            waiting = db.execute("UPDATE research_checks SET status='queued', verdict=NULL WHERE org_id=? AND "
                                 "verifier=? AND status='untrusted' AND json_extract(record, '$.project')=?",
                                 (org_id, name, project)).rowcount
    if waiting:
        start_next(store, org_id)
    return {"project": project, "verifier": name, "trusted": on, "checks_started": waiting}


def is_trusted(spec):
    t = (spec or {}).get("trusted") or {}
    return t.get("by") == HUMAN and t.get("digest") == spec_digest(spec)


# ---------------------------------------------------------------- requesting a check
def _check_row(db, org_id, check_id):
    row = db.execute("SELECT id, target, verifier, kind, requested_by, at, started_at, ended_at, status, verdict, level, "
                     "pid, record FROM research_checks WHERE org_id=? AND id=?", (org_id, check_id)).fetchone()
    if not row:
        return None
    keys = ("id", "target", "verifier", "kind", "requested_by", "at", "started_at", "ended_at", "status", "verdict",
            "level", "pid", "record")
    c = dict(zip(keys, row))
    c["record"] = research._loads(c["record"], {})
    return c


def checks(store, org_id, target=None, limit=50):
    ensure(store)
    with connect(store) as db:
        sql = "SELECT id FROM research_checks WHERE org_id=?"
        args = [org_id]
        if target:
            sql += " AND (target=? OR target LIKE ?)"
            args += [target, target.partition("@")[0] + "@%"]
        rows = db.execute(sql + " ORDER BY CAST(SUBSTR(id, 2) AS INTEGER) DESC LIMIT ?", args + [limit]).fetchall()
        return [_check_row(db, org_id, r[0]) for r in rows]


def request(store, org, member, a):
    """research op=verify: check a result's files with one of the project's verifiers (or, verifier external, record
    an external confirmation: the leader or the person). Returns the check; it runs in the background."""
    ensure(store)
    name = a.get("verifier") or "lean"
    org_id = org["id"]
    with connect(store) as db:
        db.execute("BEGIN IMMEDIATE")
        item, v = research.resolve(db, org, member, a.get("ref"))
        if v["sealed"]:
            raise OrgError("%s is sealed in round %s: verify it after the round is revealed." % (v["ref"], v["round"]))
        proj = research.project_body(db, org_id, item["project"]) or {}
        check_id = research._next_id(db, org_id, "check", "V")
        if name == "external":
            if not leads(org, member) and member != HUMAN:
                raise OrgError("An external confirmation is recorded by the leader or the person.")
            evidence = research._list(a.get("evidence"), "evidence")
            if not evidence or not a.get("note"):
                raise OrgError("Record an external confirmation with its evidence (a link, a file) and a note on who "
                               "confirmed what.")
            record = {"evidence": evidence, "note": str(a["note"])[:1000], "statement_digest": (proj.get("statement")
                                                                                              or {}).get("digest")}
            db.execute("INSERT INTO research_checks(org_id, id, target, verifier, kind, requested_by, at, started_at, "
                       "ended_at, status, verdict, level, record) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                       (org_id, check_id, v["ref"], "external", "external", member, now(), now(), now(), "done",
                        "external", "external", json.dumps(record, ensure_ascii=False)))
            _raise_level(db, org_id, v, "external")
            research._add_link(db, org_id, check_id, v["ref"], "verifies", member, record["note"][:200])
            store._event(db, org_id, member, "research.verified", {"check": check_id, "target": v["ref"],
                                                                    "verdict": "external"})
            return {"check": check_id, "target": v["ref"], "verdict": "external", "level": "external"}
        spec = (proj.get("verifiers") or {}).get(name)
        if not spec:
            raise OrgError("Project %s has no verifier %s (the leader adds one with research op=project verifiers=...; "
                           "the person then trusts its command)." % (item["project"], name))
        files = research._list(a.get("files"), "files") or [f["path"] for f in v["files"] if not f.get("missing")]
        if not files:
            raise OrgError("Name the file to check (files), or submit the result with its files.")
        if not is_trusted(spec):
            status, verdict = "untrusted", "untrusted"
        else:
            status, verdict = "queued", None
        record = {"files": files, "project": item["project"], "command": spec["command"], "cwd": spec.get("cwd") or "",
                  "kind": spec.get("kind")}
        db.execute("INSERT INTO research_checks(org_id, id, target, verifier, kind, requested_by, at, status, verdict, "
                   "record) VALUES(?,?,?,?,?,?,?,?,?,?)", (org_id, check_id, v["ref"], name, spec.get("kind"), member,
                                                           now(), status, verdict, json.dumps(record, ensure_ascii=False)))
        store._event(db, org_id, member, "research.verify_requested", {"check": check_id, "target": v["ref"],
                                                                        "verifier": name, "status": status})
    if status == "untrusted":
        store.send_system(org_id, [HUMAN], "%s asked Relic to check %s with verifier %s, whose command the person has "
                          "not trusted yet: %s. Trust it in the Relic App (research workbench) to let the check run." % (
                              member, v["ref"], name, " ".join(spec["command"])))
        return {"check": check_id, "target": v["ref"], "status": "untrusted",
                "note": "The person has not trusted verifier %s's command yet; the check waits until they do (Relic "
                        "App research workbench, or scripts/relic_template.py trust)." % name}
    start_next(store, org_id)
    return {"check": check_id, "target": v["ref"], "status": "queued", "note": "Relic runs the check in the background "
            "and tells you its verdict; research op=checks shows it."}


def _raise_level(db, org_id, v, level):
    """A version's level only rises (a later failing check never lowers what an earlier one established; a new
    version starts at none)."""
    order = research.LEVELS
    if order.index(level) > order.index(v["level"] or "none"):
        db.execute("UPDATE research_versions SET level=? WHERE org_id=? AND item=? AND version=?",
                   (level, org_id, v["item"], v["version"]))
        db.execute("UPDATE research_items SET updated_at=? WHERE org_id=? AND id=?", (now(), org_id, v["item"]))


def start_next(store, org_id=None):
    """Start the queued checks there is room for (MAX_RUNNING on this computer); a test run checks inline."""
    from . import runner
    ensure(store)
    started = []
    while True:
        with store.db() as db:
            db.execute("BEGIN IMMEDIATE")
            running = [r for r in db.execute("SELECT org_id, id, pid, started_at FROM research_checks WHERE "
                                             "status='running'")]
            alive = 0
            for o, cid, pid, started_at in running:
                just_started = not pid and time.time() - (research.epoch_of(started_at) or 0) < 120
                if just_started or (pid and runner.pid_alive(pid)):
                    alive += 1
                else:  # its process is gone: no verdict will come
                    db.execute("UPDATE research_checks SET status='error', verdict='error', ended_at=? WHERE org_id=? "
                               "AND id=?", (now(), o, cid))
            if alive >= MAX_RUNNING:
                return started
            row = db.execute("SELECT org_id, id FROM research_checks WHERE status='queued' ORDER BY at LIMIT 1").fetchone()
            if not row:
                return started
            db.execute("UPDATE research_checks SET status='running', started_at=? WHERE org_id=? AND id=?",
                       (now(), row[0], row[1]))
        if runner.detach_allowed() and not os.environ.get("RELIC_RESEARCH_INLINE"):
            pid = _spawn(row[0], row[1])
            with store.db() as db:
                db.execute("UPDATE research_checks SET pid=? WHERE org_id=? AND id=?", (pid, row[0], row[1]))
        else:
            with store.db() as db:
                db.execute("UPDATE research_checks SET pid=? WHERE org_id=? AND id=?", (os.getpid(), row[0], row[1]))
            run(store, row[0], row[1])
        started.append(row[1])


def _spawn(org_id, check_id):
    from . import runner
    python = Path(sys.executable)
    if os.name == "nt" and python.with_name("pythonw.exe").exists():
        python = python.with_name("pythonw.exe")
    log = runner.runs_dir() / ("check-%s-%s.log" % (org_id, check_id))
    with open(log, "a", encoding="utf-8") as out:
        proc = subprocess.Popen([str(python), "-X", "utf8", str(runner.entry("research_check.py")), "--org", org_id,
                                 "--check", check_id], stdin=subprocess.DEVNULL, stdout=out, stderr=out,
                                creationflags=(runner.NO_WINDOW | 0x00000200) if os.name == "nt" else 0,
                                start_new_session=os.name != "nt", env=runner.detached_env())
    return proc.pid


# ---------------------------------------------------------------- running a check
def run(store, org_id, check_id):
    """Run one check to its verdict and record it. Called in the check's own process (or inline in a test run)."""
    ensure(store)
    with connect(store) as db:
        c = _check_row(db, org_id, check_id)
        org = store.get(org_id)
        item_id, _, number = c["target"].partition("@")
        v = next(x for x in research.versions(db, org_id, item_id) if x["version"] == int(number))
        item = research._item_row(db, org_id, item_id)
        proj = research.project_body(db, org_id, c["record"].get("project") or item["project"]) or {}
    spec = (proj.get("verifiers") or {}).get(c["verifier"]) or {}
    record = dict(c["record"])
    started = time.time()
    try:
        if not is_trusted(spec):
            verdict, level, extra = "untrusted", None, {"error": "the verifier's command changed since the person "
                                                                 "trusted it, or was never trusted"}
        elif spec.get("kind") == "lean":
            verdict, level, extra = _run_lean(spec, proj, record["files"], item["kind"], check_id)
        else:
            verdict, level, extra = _run_command(spec, record["files"], check_id)
    except Exception as error:  # the check is recorded either way
        verdict, level, extra = "error", None, {"error": "%s: %s" % (type(error).__name__, str(error)[:500])}
    record.update(extra)
    record["seconds"] = round(time.time() - started, 2)
    record["statement_digest"] = (proj.get("statement") or {}).get("digest") or ""
    with connect(store) as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("UPDATE research_checks SET status='done', verdict=?, level=?, ended_at=?, record=? WHERE org_id=? "
                   "AND id=?", (verdict, level, now(), json.dumps(record, ensure_ascii=False), org_id, check_id))
        if level:
            _raise_level(db, org_id, v, level)
            research._add_link(db, org_id, check_id, v["ref"], "verifies", c["requested_by"],
                               "%s: %s" % (c["verifier"], verdict))
        store._event(db, org_id, c["requested_by"], "research.verified", {"check": check_id, "target": v["ref"],
                                                                           "verdict": verdict, "level": level})
    text = "Check %s of %s with verifier %s: %s%s.%s" % (
        check_id, v["ref"], c["verifier"], verdict, (" (level %s)" % level) if level else "",
        (" Unresolved: " + "; ".join("%s (line %s)" % (u["what"], u.get("line", "?"))
                                     for u in (record.get("unresolved") or [])[:8])) if record.get("unresolved") else "")
    to = [m for m in dict.fromkeys([c["requested_by"], v["author"]]) if m in org["members"]]
    if to:
        store.send_system(org_id, to, text)
    start_next(store, org_id)
    return {"check": check_id, "verdict": verdict, "level": level, "record": record}


def _substitute(command, path):
    return [part.replace("{file}", str(path)) for part in command]


def _execute(command, cwd, timeout, check_id):
    """Run a verifier's command under the resource governor. Returns (return code or None on timeout, output, pid)."""
    from . import platform_support
    exe = platform_support.find_executable(command[0]) or command[0]
    proc = subprocess.Popen([exe] + command[1:], cwd=cwd or None, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, creationflags=platform_support.creation_flags())
    governor = Governor(proc.pid)
    governor.start()
    chunks = []
    reader = threading.Thread(target=lambda: chunks.append(proc.stdout.read()), daemon=True)
    reader.start()
    try:
        code = proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        kill_tree(proc.pid)
        code = None
    finally:
        governor.stop()
    reader.join(timeout=10)
    try:
        proc.stdout.close()
    except OSError:
        pass
    raw = b"".join(c for c in chunks if c)
    return code, raw.decode("utf-8", "replace"), proc.pid, governor.modes


def _run_lean(spec, proj, files, item_kind, check_id):
    """Check Lean files: scan them, then compile a copy of each with #print axioms for every theorem it declares."""
    statement = (proj.get("statement") or {}).get("lean") or ""
    cwd = spec.get("cwd") or ""
    allowed = set(spec.get("allowed_axioms") or ALLOWED_AXIOMS)
    work = data_home() / "research" / "checks" / check_id
    work.mkdir(parents=True, exist_ok=True)
    report = {"files": [], "unresolved": [], "axioms": {}, "target": {}, "versions": {}, "command": [],
              "cwd": cwd, "return_codes": []}
    compiled = True
    timed_out = False
    target_found = target_ok = False
    changed = False
    for path in files:
        source = Path(path)
        sha, size = research.file_digest(source)
        if sha is None:
            report["files"].append({"path": path, "missing": True})
            report["unresolved"].append({"what": "missing file %s" % path, "line": 0})
            compiled = False
            continue
        text = source.read_text(encoding="utf-8", errors="replace")
        found = scan(text, statement)
        report["files"].append({"path": path, "sha256": sha, "size": size,
                                "declarations": [d["name"] for d in found["declarations"]]})
        for u in found["unresolved"]:
            report["unresolved"].append(dict(u, file=source.name))
        if found["target"]:
            report["target"] = found["target"]
            target_found = target_found or found["target"]["found"]
            target_ok = target_ok or found["target"]["matches"]
            changed = changed or (found["target"]["found"] and not found["target"]["matches"]) or bool(
                found["target"].get("changed_definitions"))
        copy = work / source.name
        names = [d["name"] for d in found["declarations"]]
        copy.write_text(text.rstrip() + "\n\n" + "\n".join("#print axioms %s" % n for n in names) + "\n",
                        encoding="utf-8")
        command = _substitute(spec["command"], copy)
        report["command"] = command
        report["versions"] = lean_versions(cwd, source)
        code, output, pid, modes = _execute(command, cwd, spec.get("timeout") or DEFAULT_TIMEOUT, check_id)
        report["return_codes"].append(code)
        report["output_tail"] = output[-OUTPUT_TAIL:]
        report["governor"] = modes
        report["copy_sha256"] = research.file_digest(copy)[0]
        if code is None:
            timed_out = True
            continue
        if code != 0:
            compiled = False
            continue
        printed = parse_axioms(output)
        for name in names:
            axioms = printed.get(name)
            if axioms is None:
                report["unresolved"].append({"what": "no #print axioms answer for %s" % name, "line": 0,
                                             "file": source.name})
                continue
            report["axioms"][name] = axioms
            for axiom in axioms:
                if axiom not in allowed:
                    report["unresolved"].append({"what": "axiom %s used by %s" % (axiom, name), "line": 0,
                                                 "file": source.name})
    if not report["versions"]:
        report["versions"] = {}
    if timed_out:
        return "timeout", None, report
    if not compiled:
        return "failed", None, report
    if changed:
        return "statement_changed", None, report
    if report["unresolved"]:
        return "rejected", None, report
    if item_kind == "counterexample":
        return "counterexample", "counterexample", report
    if target_found and target_ok:
        return "target", "target", report
    return "partial", "partial", report


def _run_command(spec, files, check_id):
    report = {"files": [], "command": [], "cwd": spec.get("cwd") or "", "return_codes": []}
    verdicts = []
    for path in files:
        sha, size = research.file_digest(path)
        report["files"].append({"path": path, "sha256": sha, "size": size, "missing": sha is None})
        if sha is None:
            verdicts.append("failed")
            continue
        command = _substitute(spec["command"], path)
        report["command"] = command
        code, output, pid, modes = _execute(command, spec.get("cwd"), spec.get("timeout") or DEFAULT_TIMEOUT, check_id)
        report["return_codes"].append(code)
        report["output_tail"] = output[-OUTPUT_TAIL:]
        report["governor"] = modes
        last = (output.strip().splitlines() or [""])[-1]
        try:
            said = json.loads(last) if last.startswith("{") else {}
        except ValueError:
            said = {}
        if said.get("unresolved"):
            report["unresolved"] = said["unresolved"][:50]
        verdicts.append("timeout" if code is None else "pass" if code == 0 and not said.get("unresolved") else "failed")
    if verdicts and all(v == "pass" for v in verdicts):
        level = spec.get("pass_level") or "partial"
        return level, level, report
    return ("timeout" if "timeout" in verdicts else "failed"), None, report


# ---------------------------------------------------------------- the machine: lower priority while the person is here
LIMITED_SHARE = 8  # while the person is at the computer a check gets 1/8 of the logical processors


class Governor(threading.Thread):
    """Every few seconds: while the person is at the computer, the check's processes run below normal priority on
    1/LIMITED_SHARE of the processors; once the person has left, at normal priority on all of them. Records each mode
    change (when, which mode, which processes)."""

    def __init__(self, pid, every=3.0, presence=None):
        super().__init__(daemon=True, name="relic-check-governor")
        self.pid, self.every = pid, every
        self.halt = threading.Event()
        self.modes = []
        self.presence = presence

    def stop(self):
        self.halt.set()

    def run(self):
        from .store import presence
        look = self.presence or presence
        last = None
        while not self.halt.is_set():
            try:
                here = look().get("at_computer")
            except Exception:
                here = None
            mode = "limited" if here in (True, None) else "full"
            pids = process_tree(self.pid)
            if pids:
                applied = [p for p in pids if set_mode(p, mode)]
                if mode != last:
                    self.modes.append({"at": now(), "mode": mode, "pids": applied})
                    last = mode
            self.halt.wait(self.every)


def process_tree(pid):
    """pid and its descendants still running."""
    if os.name != "nt":
        try:
            out = subprocess.run(["ps", "-A", "-o", "pid=,ppid="], capture_output=True, text=True, timeout=10,
                                 creationflags=0).stdout
        except (OSError, subprocess.SubprocessError):
            return [pid]
        children = {}
        for line in out.splitlines():
            parts = line.split()
            if len(parts) == 2:
                children.setdefault(int(parts[1]), []).append(int(parts[0]))
        found, todo = [], [pid]
        while todo:
            p = todo.pop()
            found.append(p)
            todo += children.get(p, [])
        return found
    import ctypes
    from ctypes import wintypes

    class ENTRY(ctypes.Structure):
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
                    ("th32DefaultHeapID", ctypes.c_void_p), ("th32ModuleID", wintypes.DWORD),
                    ("cntThreads", wintypes.DWORD), ("th32ParentProcessID", wintypes.DWORD),
                    ("pcPriClassBase", ctypes.c_long), ("dwFlags", wintypes.DWORD), ("szExeFile", ctypes.c_wchar * 260)]

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    snap = kernel32.CreateToolhelp32Snapshot(0x2, 0)
    if not snap or snap == wintypes.HANDLE(-1).value:
        return [pid]
    children = {}
    try:
        entry = ENTRY()
        entry.dwSize = ctypes.sizeof(ENTRY)
        ok = kernel32.Process32FirstW(snap, ctypes.byref(entry))
        while ok:
            children.setdefault(entry.th32ParentProcessID, []).append(entry.th32ProcessID)
            ok = kernel32.Process32NextW(snap, ctypes.byref(entry))
    finally:
        kernel32.CloseHandle(snap)
    found, todo, seen = [], [pid], set()
    while todo:
        p = todo.pop()
        if p in seen:
            continue
        seen.add(p)
        found.append(p)
        todo += children.get(p, [])
    return found


def set_mode(pid, mode):
    """Priority and processor set of one process: limited (below normal, a share of the processors) or full."""
    if os.name != "nt":
        try:
            os.setpriority(os.PRIO_PROCESS, pid, 10 if mode == "limited" else 0)
        except (OSError, AttributeError, PermissionError):
            return False
        if hasattr(os, "sched_setaffinity"):
            try:
                cpus = sorted(os.sched_getaffinity(0))
                os.sched_setaffinity(pid, cpus[-max(1, len(cpus) // LIMITED_SHARE):] if mode == "limited" else cpus)
            except OSError:
                pass
        return True
    import ctypes
    from ctypes import wintypes
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.restype = wintypes.HANDLE
    handle = kernel32.OpenProcess(0x0200 | 0x0400, False, int(pid))  # SET_INFORMATION | QUERY_INFORMATION
    if not handle:
        return False
    try:
        priority = 0x4000 if mode == "limited" else 0x20  # BELOW_NORMAL / NORMAL
        kernel32.SetPriorityClass(handle, priority)
        process_mask, system_mask = ctypes.c_size_t(), ctypes.c_size_t()
        if kernel32.GetProcessAffinityMask(handle, ctypes.byref(process_mask), ctypes.byref(system_mask)):
            allowed = [i for i in range(64) if system_mask.value >> i & 1]
            chosen = allowed[-max(1, len(allowed) // LIMITED_SHARE):] if mode == "limited" else allowed
            mask = sum(1 << i for i in chosen)
            kernel32.SetProcessAffinityMask(handle, ctypes.c_size_t(mask))
        return True
    finally:
        kernel32.CloseHandle(handle)


def kill_tree(pid):
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(pid)], capture_output=True, timeout=30,
                       creationflags=0x08000000)
    else:
        for p in reversed(process_tree(pid)):
            try:
                os.kill(p, 9)
            except OSError:
                pass
