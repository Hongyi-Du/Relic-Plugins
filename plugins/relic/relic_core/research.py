"""Research projects inside a Relic organization: shared results with their history, and how they relate.

A research project keeps what its members found apart from their sessions, so that any session (a new carrier of a
seat, a one-shot model call, another model on another harness) starts from what the organization already knows:

* results (F1, F2 ...): a claim, a counterexample, an open gap, a failed approach, a full-proof candidate or a note.
  Each has versions (F3@1, F3@2): statement, scope (where it holds), body, evidence, files with their digests and where
  it came from (a member's tool call, a model call and its output file). A version never changes; a correction is a
  new version, or a new result that revises the old one.
* links between results: depends_on, cites, revises, refutes (a review that refutes, or the counterexample it names),
  verifies (a verification run, V#) and adopts (a result, a task or the project that uses a version). When a version is
  refuted, withdrawn or revised, everything that depends on it, cites it or adopted it is marked for re-review, and the
  history stays.
* reviews (O#): accept, return (to its author, for a revision), refute, or comment.
* blind rounds (B#): members submit independently; until the round is revealed nobody but the author reads a sealed
  version through Relic (the person, in the Relic App, sees everything). A review round seals the reviews instead, so
  reviewers judge independently before they read each other.

Two dimensions are kept apart, so that a draft is never taken for a proven result: the review state of a version
(submitted, accepted, returned, refuted, superseded, withdrawn) and its verification level (none, counterexample,
partial, target, external), which only a verification run Relic made (research_verify) or an external confirmation the
leader records can raise.

Everything lives in tables of its own in the organization store, never in the organization record that every tool call
loads. research_calls (model calls, their budget and recovery), research_verify (verifiers) and template (organization
templates) build on this module.
"""
import contextlib
import hashlib
import json
import re
import time

from .store import HUMAN, SYSTEM, OrgError, leaders, leads, now

SCHEMA = """
CREATE TABLE IF NOT EXISTS research_projects(org_id TEXT, id TEXT, body TEXT NOT NULL, created_at TEXT,
    updated_at TEXT, PRIMARY KEY(org_id, id));
CREATE TABLE IF NOT EXISTS research_counters(org_id TEXT, kind TEXT, n INTEGER NOT NULL, PRIMARY KEY(org_id, kind));
CREATE TABLE IF NOT EXISTS research_items(org_id TEXT, id TEXT, project TEXT, kind TEXT, title TEXT, owner TEXT,
    created_at TEXT, updated_at TEXT, latest INTEGER, flags TEXT NOT NULL DEFAULT '{}', PRIMARY KEY(org_id, id));
CREATE TABLE IF NOT EXISTS research_versions(org_id TEXT, item TEXT, version INTEGER, author TEXT, at TEXT,
    statement TEXT, scope TEXT, body TEXT, gaps TEXT, evidence TEXT, files TEXT, source TEXT, digest TEXT,
    round TEXT, sealed INTEGER NOT NULL DEFAULT 0, state TEXT, level TEXT NOT NULL DEFAULT 'none', state_note TEXT,
    PRIMARY KEY(org_id, item, version));
CREATE TABLE IF NOT EXISTS research_links(id INTEGER PRIMARY KEY AUTOINCREMENT, org_id TEXT, src TEXT, dst TEXT,
    kind TEXT, note TEXT, by TEXT, at TEXT, retracted_at TEXT, retracted_by TEXT);
CREATE TABLE IF NOT EXISTS research_reviews(org_id TEXT, id TEXT, target TEXT, reviewer TEXT, verdict TEXT,
    body TEXT, evidence TEXT, round TEXT, sealed INTEGER NOT NULL DEFAULT 0, applied INTEGER NOT NULL DEFAULT 0,
    at TEXT, PRIMARY KEY(org_id, id));
CREATE TABLE IF NOT EXISTS research_rounds(org_id TEXT, id TEXT, project TEXT, kind TEXT, title TEXT, task TEXT,
    members TEXT, targets TEXT, reveal TEXT, status TEXT, opened_by TEXT, opened_at TEXT, revealed_at TEXT,
    revealed_by TEXT, closed_at TEXT, PRIMARY KEY(org_id, id));
CREATE INDEX IF NOT EXISTS research_versions_by_item ON research_versions(org_id, item);
CREATE INDEX IF NOT EXISTS research_links_by_dst ON research_links(org_id, dst);
CREATE INDEX IF NOT EXISTS research_links_by_src ON research_links(org_id, src);
"""

KINDS = ("claim", "counterexample", "gap", "failure", "candidate", "note")
STATES = ("submitted", "accepted", "returned", "refuted", "superseded", "withdrawn")
LEVELS = ("none", "counterexample", "partial", "target", "external")  # in the order they rise
VERDICTS = ("accept", "return", "refute", "comment")
LINK_KINDS = ("depends_on", "cites", "revises", "refutes", "verifies", "adopts")
MEMBER_LINKS = ("depends_on", "cites", "revises")  # the links a member draws itself; the rest come from what happens
INVALIDATING = ("refuted", "withdrawn", "superseded")  # what marks the results built on a version for re-review
DEFAULT_PROJECT = "main"
TEXT_MAX = 60000  # characters of a statement or body kept (a longer one points to its file)
LIST_MAX = 200
REF = re.compile(r"^(F\d+)(?:@(\d+))?$")

_READY = set()


@contextlib.contextmanager
def connect(store):
    """A connection to the organization store with the research tables in place (created once per process)."""
    with store.db() as db:
        key = str(store.path)
        if key not in _READY:
            db.executescript(SCHEMA)
            _READY.add(key)
        yield db


def _loads(text, default):
    try:
        value = json.loads(text) if text else default
    except (TypeError, ValueError):
        return default
    return value if isinstance(value, type(default)) else default


def digest(*parts):
    """sha256 of the parts, whitespace runs folded: two versions that differ only in spacing are the same text."""
    folded = "\x1f".join(" ".join(str(p or "").split()) for p in parts)
    return hashlib.sha256(folded.encode("utf-8")).hexdigest()


def file_digest(path):
    """(sha256, size) of a file, or (None, None) when it cannot be read."""
    h = hashlib.sha256()
    size = 0
    try:
        with open(path, "rb") as f:
            for block in iter(lambda: f.read(1 << 20), b""):
                h.update(block)
                size += len(block)
    except OSError:
        return None, None
    return h.hexdigest(), size


def parse_ref(ref):
    """("F3", 2) for "F3@2", ("F3", None) for "F3"; OrgError for anything else."""
    found = REF.match(str(ref or "").strip())
    if not found:
        raise OrgError("A result is named F<number>, or F<number>@<version> for one version (e.g. F3, F3@2).")
    return found.group(1), int(found.group(2)) if found.group(2) else None


def ref_of(item, version):
    return "%s@%d" % (item, version)


def epoch_of(at):
    from .store import epoch
    return epoch(at)


def _clip(text, limit=TEXT_MAX):
    text = str(text or "")
    return text if len(text) <= limit else text[:limit] + "\n[...%d more characters: see the attached file]" % (
        len(text) - limit)


def _list(value, name):
    if value is None:
        return []
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise OrgError("%s is a list of texts." % name)
    return [v.strip() for v in value if v.strip()]


def _next_id(db, org_id, kind, prefix):
    row = db.execute("SELECT n FROM research_counters WHERE org_id=? AND kind=?", (org_id, kind)).fetchone()
    n = (row[0] if row else 0) + 1
    db.execute("INSERT OR REPLACE INTO research_counters(org_id, kind, n) VALUES(?,?,?)", (org_id, kind, n))
    return "%s%d" % (prefix, n)


# ---------------------------------------------------------------- projects
def default_project(title=""):
    return {"title": title or "", "problem": "", "statement": {"text": "", "lean": "", "digest": ""}, "rules": "",
            "review": {"mode": "open", "reveal": "all"}, "access": {"read": ["*"], "write": ["*"]},
            "verifiers": {}, "seats": {}, "budget": {}, "status": "active"}


def project_body(db, org_id, pid):
    row = db.execute("SELECT body FROM research_projects WHERE org_id=? AND id=?", (org_id, pid)).fetchone()
    return _loads(row[0], {}) if row else None


def save_project(db, org_id, pid, body):
    body = dict(body, id=pid)
    if body.get("statement"):
        statement = body["statement"]
        statement["digest"] = digest(statement.get("lean") or statement.get("text") or "") if (
            statement.get("lean") or statement.get("text")) else ""
    exists = db.execute("SELECT 1 FROM research_projects WHERE org_id=? AND id=?", (org_id, pid)).fetchone()
    if exists:
        db.execute("UPDATE research_projects SET body=?, updated_at=? WHERE org_id=? AND id=?",
                   (json.dumps(body, ensure_ascii=False), now(), org_id, pid))
    else:
        db.execute("INSERT INTO research_projects(org_id, id, body, created_at, updated_at) VALUES(?,?,?,?,?)",
                   (org_id, pid, json.dumps(body, ensure_ascii=False), now(), now()))
    return body


def ensure_project(db, org_id, pid):
    """The project's settings; a project nobody set up yet starts with the defaults (any organization can keep results)."""
    body = project_body(db, org_id, pid)
    if body is None:
        body = save_project(db, org_id, pid, default_project(pid if pid != DEFAULT_PROJECT else ""))
    return body


def projects(store, org_id):
    with connect(store) as db:
        rows = db.execute("SELECT id, body FROM research_projects WHERE org_id=? ORDER BY created_at, id", (org_id,))
        return [dict(_loads(body, {}), id=pid) for pid, body in rows]


def get_project(store, org_id, pid=DEFAULT_PROJECT):
    with connect(store) as db:
        return project_body(db, org_id, pid)


def _allowed(org, rule, member):
    """Whether member is in an access list: "*", a member name or a role."""
    rule = rule if isinstance(rule, list) and rule else ["*"]
    if member == HUMAN or "*" in rule or member in rule or leads(org, member) or "/" in str(member):
        return True
    role = ((org.get("members") or {}).get(member) or {}).get("role") or ""
    return bool(role) and role in rule


def can_read(org, proj, member):
    return _allowed(org, ((proj or {}).get("access") or {}).get("read"), member)


def can_write(org, proj, member):
    return _allowed(org, ((proj or {}).get("access") or {}).get("write"), member)


def _seen(org, proj, viewer, version):
    """Whether viewer may read a version: the person always; the author always; anyone else once it is revealed and
    the project lets them read."""
    if viewer == HUMAN or version["author"] == viewer:
        return True
    if version["sealed"]:
        return False
    return can_read(org, proj, viewer)


# ---------------------------------------------------------------- rows
_VERSION_COLUMNS = ("item", "version", "author", "at", "statement", "scope", "body", "gaps", "evidence", "files",
                    "source", "digest", "round", "sealed", "state", "level", "state_note")


def _version(row):
    v = dict(zip(_VERSION_COLUMNS, row))
    for key in ("gaps", "evidence", "files"):
        v[key] = _loads(v[key], [])
    v["source"] = _loads(v["source"], {})
    v["sealed"] = bool(v["sealed"])
    v["ref"] = ref_of(v["item"], v["version"])
    return v


def versions(db, org_id, item):
    rows = db.execute("SELECT %s FROM research_versions WHERE org_id=? AND item=? ORDER BY version"
                      % ", ".join(_VERSION_COLUMNS), (org_id, item))
    return [_version(r) for r in rows]


def _item_row(db, org_id, item):
    row = db.execute("SELECT id, project, kind, title, owner, created_at, updated_at, latest, flags FROM research_items "
                     "WHERE org_id=? AND id=?", (org_id, item)).fetchone()
    if not row:
        return None
    return {"id": row[0], "project": row[1], "kind": row[2], "title": row[3], "owner": row[4], "created_at": row[5],
            "updated_at": row[6], "latest": row[7], "flags": _loads(row[8], {})}


def resolve(db, org, viewer, ref, need_visible=True):
    """(item, version) a reference names: a given version, or the newest version the viewer can read."""
    item_id, number = parse_ref(ref)
    item = _item_row(db, org["id"], item_id)
    if not item:
        raise OrgError("No result %s in this organization." % item_id)
    proj = project_body(db, org["id"], item["project"]) or {}
    all_versions = versions(db, org["id"], item_id)
    if number is not None:
        chosen = next((v for v in all_versions if v["version"] == number), None)
        if not chosen:
            raise OrgError("%s has no version %d (it has %d)." % (item_id, number, len(all_versions)))
        if need_visible and not _seen(org, proj, viewer, chosen):
            raise OrgError(_sealed_text(chosen) if chosen["sealed"] else "You cannot read %s: the project %s does not "
                           "share it with you." % (chosen["ref"], item["project"]))
        return item, chosen
    readable = [v for v in all_versions if _seen(org, proj, viewer, v)] if need_visible else all_versions
    if not readable:
        sealed = [v for v in all_versions if v["sealed"]]
        raise OrgError(_sealed_text(sealed[-1]) if sealed else "You cannot read %s: the project %s does not share it "
                       "with you." % (item_id, item["project"]))
    return item, readable[-1]


def _sealed_text(version):
    return ("%s is sealed: it was submitted in blind round %s and nobody but its author reads it until the round is "
            "revealed (research op=round action=reveal, or when every participant has submitted)."
            % (version["ref"], version["round"]))


def _links(db, org_id, item=None, outgoing=True, live_only=False):
    """Links from (outgoing) or to an item (any of its versions); all links of the organization without item."""
    sql = "SELECT id, src, dst, kind, note, by, at, retracted_at, retracted_by FROM research_links WHERE org_id=?"
    args = [org_id]
    if item:
        column = "src" if outgoing else "dst"
        sql += " AND (%s=? OR %s LIKE ?)" % (column, column)
        args += [item, item + "@%"]
    if live_only:
        sql += " AND retracted_at IS NULL"
    rows = db.execute(sql + " ORDER BY id", args)
    return [{"id": r[0], "src": r[1], "dst": r[2], "kind": r[3], "note": r[4], "by": r[5], "at": r[6],
             "retracted_at": r[7], "retracted_by": r[8]} for r in rows]


def _add_link(db, org_id, src, dst, kind, by, note=""):
    if kind not in LINK_KINDS:
        raise OrgError("Link kinds: %s." % ", ".join(LINK_KINDS))
    same = db.execute("SELECT id FROM research_links WHERE org_id=? AND src=? AND dst=? AND kind=? AND retracted_at IS "
                      "NULL", (org_id, src, dst, kind)).fetchone()
    if same:
        return same[0]
    cur = db.execute("INSERT INTO research_links(org_id, src, dst, kind, note, by, at) VALUES(?,?,?,?,?,?,?)",
                     (org_id, src, dst, kind, str(note or "")[:2000], by, now()))
    return cur.lastrowid


def _event(store, db, org_id, member, kind, body):
    store._event(db, org_id, member, kind, body)


def _set_state(db, org_id, version, state, note=""):
    db.execute("UPDATE research_versions SET state=?, state_note=? WHERE org_id=? AND item=? AND version=?",
               (state, str(note or "")[:500], org_id, version["item"], version["version"]))
    db.execute("UPDATE research_items SET updated_at=? WHERE org_id=? AND id=?", (now(), org_id, version["item"]))


def _flag(db, org_id, item_id, key, value):
    row = db.execute("SELECT flags FROM research_items WHERE org_id=? AND id=?", (org_id, item_id)).fetchone()
    flags = _loads(row[0], {}) if row else {}
    if value is None:
        flags.pop(key, None)
    else:
        flags[key] = value
    db.execute("UPDATE research_items SET flags=?, updated_at=? WHERE org_id=? AND id=?",
               (json.dumps(flags, ensure_ascii=False), now(), org_id, item_id))
    return flags


def propagate(store, db, org_id, version, cause, by):
    """A version stopped holding (refuted, withdrawn, or replaced by a newer version): every result that depends on it
    (transitively), cites it or adopted it is marked for re-review, with the cause. Returns {item id: owner} of the
    results marked, for their owners to be told."""
    marked, todo, seen = {}, [(version["item"], version["version"])], set()
    while todo:
        item_id, number = todo.pop()
        if (item_id, number) in seen:
            continue
        seen.add((item_id, number))
        for link in _links(db, org_id, item_id, outgoing=False, live_only=True):
            target, pinned = link["dst"].partition("@")[0], link["dst"].partition("@")[2]
            if target != item_id or (pinned and number is not None and int(pinned) != number):
                continue  # a link to another version of the same result still holds
            source = link["src"]
            if not REF.match(source.partition("@")[0] if source.startswith("F") else ""):
                continue  # a task or the project adopted it: the leader reads that in the report
            src_item = source.partition("@")[0]
            if src_item == item_id:
                continue
            key = "rereview" if link["kind"] in ("depends_on", "adopts") else "cited_invalid"
            if link["kind"] not in ("depends_on", "adopts", "cites"):
                continue
            row = db.execute("SELECT owner FROM research_items WHERE org_id=? AND id=?", (org_id, src_item)).fetchone()
            if not row:
                continue
            _flag(db, org_id, src_item, key, {"cause": cause, "of": ref_of(item_id, number) if number else item_id,
                                              "by": by, "at": now()})
            _event(store, db, org_id, by, "research.flagged", {"item": src_item, "flag": key, "cause": cause,
                                                                "of": ref_of(item_id, number) if number else item_id})
            marked[src_item] = row[0]
            if link["kind"] in ("depends_on", "adopts"):
                todo.append((src_item, None))  # whatever builds on it is in doubt too
    return marked


# ---------------------------------------------------------------- rounds
def _round(db, org_id, rid):
    row = db.execute("SELECT id, project, kind, title, task, members, targets, reveal, status, opened_by, opened_at, "
                     "revealed_at, revealed_by, closed_at FROM research_rounds WHERE org_id=? AND id=?",
                     (org_id, rid)).fetchone()
    if not row:
        return None
    keys = ("id", "project", "kind", "title", "task", "members", "targets", "reveal", "status", "opened_by",
            "opened_at", "revealed_at", "revealed_by", "closed_at")
    r = dict(zip(keys, row))
    r["members"], r["targets"] = _loads(r["members"], []), _loads(r["targets"], [])
    return r


def rounds(db, org_id, status=None):
    sql = "SELECT id FROM research_rounds WHERE org_id=?" + (" AND status=?" if status else "") + " ORDER BY opened_at"
    return [_round(db, org_id, r[0]) for r in db.execute(sql, (org_id, status) if status else (org_id,))]


def _open_round_for(db, org_id, project, member, kind, wanted=None):
    """The open round of this kind a member takes part in, in this project (the newest when there are several); a
    named round must be open and include the member."""
    if wanted:
        r = _round(db, org_id, wanted)
        if not r or r["status"] != "open" or member not in r["members"] or r["project"] != project:
            raise OrgError("Round %s is not an open round of project %s that you take part in." % (wanted, project))
        return r if r["kind"] == kind else None
    open_rounds = [r for r in rounds(db, org_id, "open") if r["project"] == project and member in r["members"]
                   and r["kind"] == kind]
    return open_rounds[-1] if open_rounds else None


def _round_complete(db, org_id, r):
    if r["kind"] == "solve":
        authors = {row[0] for row in db.execute("SELECT DISTINCT author FROM research_versions WHERE org_id=? AND "
                                                "round=?", (org_id, r["id"]))}
        return set(r["members"]) <= authors
    done = {(row[0], row[1]) for row in db.execute("SELECT reviewer, target FROM research_reviews WHERE org_id=? AND "
                                                   "round=?", (org_id, r["id"]))}
    for member in r["members"]:
        for target in r["targets"]:
            owner = target.split("|", 1)[1] if "|" in target else None
            ref = target.split("|", 1)[0]
            if owner == member:
                continue  # nobody reviews their own result
            if not any(m == member and (t == ref or t.partition("@")[0] == ref.partition("@")[0]) for m, t in done):
                return False
    return True


def reveal(store, org, rid, by):
    """Open a round's sealed versions and reviews to the project, apply the sealed reviews' verdicts, and tell its
    participants what to cross-review. Returns the round."""
    org_id = org["id"]
    told = {}
    with connect(store) as db:
        db.execute("BEGIN IMMEDIATE")
        r = _round(db, org_id, rid)
        if not r:
            raise OrgError("No round " + str(rid))
        if r["status"] != "open":
            return r
        db.execute("UPDATE research_versions SET sealed=0 WHERE org_id=? AND round=?", (org_id, rid))
        db.execute("UPDATE research_rounds SET status='revealed', revealed_at=?, revealed_by=? WHERE org_id=? AND id=?",
                   (now(), by, org_id, rid))
        reviews = db.execute("SELECT id FROM research_reviews WHERE org_id=? AND round=? AND applied=0 ORDER BY "
                             "CAST(SUBSTR(id, 2) AS INTEGER)", (org_id, rid)).fetchall()
        db.execute("UPDATE research_reviews SET sealed=0 WHERE org_id=? AND round=?", (org_id, rid))
        for (review_id,) in reviews:
            for owner, text in _apply_review(store, db, org, review_id).items():
                told.setdefault(owner, []).append(text)
        submitted = db.execute("SELECT item, version, author FROM research_versions WHERE org_id=? AND round=? ORDER BY "
                               "item, version", (org_id, rid)).fetchall()
        _event(store, db, org_id, by, "research.round_revealed", {"id": rid, "versions": len(submitted)})
        r = _round(db, org_id, rid)
    listing = "; ".join("%s by %s" % (ref_of(i, v), a) for i, v, a in submitted) or "nothing was submitted"
    if r["kind"] == "solve":
        body = ("Blind round %s (%s) is revealed: %s. Cross-review the others' results now (research op=read, then "
                "op=review verdict=accept|return|refute|comment); revise your own with op=revise." % (
                    rid, r["title"] or r["project"], listing))
    else:
        body = ("Review round %s (%s) is revealed: the independent reviews are open to everyone and their verdicts now "
                "count. Read them (research op=read ref=<result>) and reconcile where reviewers disagree." % (
                    rid, r["title"] or r["project"]))
    to = [m for m in r["members"] if m in org["members"]]
    if to:
        store.send_system(org_id, to, body)
    for owner, texts in told.items():
        if owner in org["members"] and owner not in to:
            store.send_system(org_id, [owner], "\n".join(texts))
    return r


def round_op(store, org, member, a):
    action = a.get("action") or "list"
    org_id = org["id"]
    if action == "list":
        with connect(store) as db:
            return {"rounds": [dict(r, submitted=_round_progress(db, org_id, r)) for r in rounds(db, org_id)][-20:]}
    if org.get("governance") == "leader" and not leads(org, member) and "/" not in member:
        raise OrgError("Rounds are opened, revealed and closed by the leader (%s)." % ", ".join(leaders(org)))
    if action == "open":
        project = a.get("project") or DEFAULT_PROJECT
        kind = a.get("kind") or "solve"
        if kind not in ("solve", "review"):
            raise OrgError("A round is kind solve (independent answers) or review (independent reviews).")
        members = _list(a.get("members"), "members") or [m for m in org["members"] if m != member]
        unknown = [m for m in members if m not in org["members"]]
        if unknown:
            raise OrgError("Not members: " + ", ".join(unknown))
        reveal_rule = a.get("reveal") or "all"
        if reveal_rule not in ("all", "leader"):
            raise OrgError("reveal: all (when every participant is done) or leader (when the leader reveals it).")
        targets = []
        with connect(store) as db:
            db.execute("BEGIN IMMEDIATE")
            ensure_project(db, org_id, project)
            if kind == "review":
                for ref in _list(a.get("targets") or a.get("ref"), "targets"):
                    item, v = resolve(db, org, HUMAN, ref)
                    if v["sealed"]:
                        raise OrgError("%s is still sealed in round %s." % (v["ref"], v["round"]))
                    targets.append("%s|%s" % (v["ref"], v["author"]))
                if not targets:
                    raise OrgError("A review round names the results its members review (targets).")
            rid = _next_id(db, org_id, "round", "B")
            db.execute("INSERT INTO research_rounds(org_id, id, project, kind, title, task, members, targets, reveal, "
                       "status, opened_by, opened_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                       (org_id, rid, project, kind, str(a.get("title") or "")[:200], str(a.get("task") or "")[:40],
                        json.dumps(members), json.dumps(targets), reveal_rule, "open", member, now()))
            _event(store, db, org_id, member, "research.round_opened", {"id": rid, "kind": kind, "members": members})
        what = ("answer independently: until the round is revealed nobody else reads your submissions in Relic" if
                kind == "solve" else "review %s independently: until the round is revealed nobody reads the others' "
                "reviews, and the verdicts count only then" % ", ".join(t.split("|", 1)[0] for t in targets))
        store.send_system(org_id, members, "Blind round %s opened by %s in project %s%s: %s. Task: %s. It is revealed "
                          "%s." % (rid, member, project, (" (%s)" % a["title"]) if a.get("title") else "", what,
                                   a.get("task") or a.get("title") or "see the project brief (research op=brief)",
                                   "when every participant is done" if reveal_rule == "all" else "by the leader"))
        return {"round": rid, "kind": kind, "members": members, "targets": [t.split("|", 1)[0] for t in targets]}
    rid = a.get("round") or a.get("ref")
    if action == "reveal":
        return {"round": reveal(store, org, rid, member)}
    if action == "close":
        with connect(store) as db:
            r = _round(db, org_id, rid)
            if not r:
                raise OrgError("No round " + str(rid))
        if r["status"] == "open":
            reveal(store, org, rid, member)
        with connect(store) as db:
            db.execute("UPDATE research_rounds SET status='closed', closed_at=? WHERE org_id=? AND id=?",
                       (now(), org_id, rid))
            _event(store, db, org_id, member, "research.round_closed", {"id": rid})
            return {"round": _round(db, org_id, rid)}
    raise OrgError("round actions: open, reveal, close, list.")


def _round_progress(db, org_id, r):
    """Who has submitted (solve) or reviewed (review) in a round: names only, never contents."""
    if r["kind"] == "solve":
        rows = db.execute("SELECT DISTINCT author FROM research_versions WHERE org_id=? AND round=?", (org_id, r["id"]))
    else:
        rows = db.execute("SELECT DISTINCT reviewer FROM research_reviews WHERE org_id=? AND round=?", (org_id, r["id"]))
    return sorted(row[0] for row in rows)


def maybe_reveal(store, org, rid):
    """Reveal a round whose rule is "all" once every participant is done."""
    if not rid:
        return None
    with connect(store) as db:
        r = _round(db, org["id"], rid)
        due = r and r["status"] == "open" and r["reveal"] == "all" and _round_complete(db, org["id"], r)
    return reveal(store, org, rid, SYSTEM) if due else None


# ---------------------------------------------------------------- submitting
def _files(paths, by):
    out = []
    for path in _list(paths, "files")[:20]:
        sha, size = file_digest(path)
        out.append({"path": path, "sha256": sha, "size": size, "missing": sha is None})
    return out


def submit(store, org, member, a, source=None):
    """A new result (version 1). In an open blind round the member takes part in, it is sealed until the round is
    revealed. source: where it came from, when not a member's own tool call (a model call, an import)."""
    kind = a.get("kind") or "claim"
    if kind not in KINDS:
        raise OrgError("kind: %s." % ", ".join(KINDS))
    title = " ".join(str(a.get("title") or "").split())[:300]
    statement, body = str(a.get("statement") or "").strip(), str(a.get("body") or "").strip()
    if not title:
        raise OrgError("A result needs a title: what it is, in one line.")
    if not statement and not body:
        raise OrgError("A result needs a statement (what is claimed, found or missing) or a body (the work).")
    project = a.get("project") or DEFAULT_PROJECT
    depends, cites = _list(a.get("depends_on"), "depends_on"), _list(a.get("cites"), "cites")
    revises = (a.get("revises") or "").strip()
    org_id = org["id"]
    with connect(store) as db:
        db.execute("BEGIN IMMEDIATE")
        proj = ensure_project(db, org_id, project)
        if not can_write(org, proj, member):
            raise OrgError("Project %s does not take results from you (its access list)." % project)
        targets = []
        for ref in depends + cites + ([revises] if revises else []):
            item, v = resolve(db, org, member, ref)
            targets.append(ref_of(item["id"], v["version"]) if "@" in ref else item["id"])
        r = _open_round_for(db, org_id, project, member, "solve", a.get("round"))
        sealed = bool(r)
        item_id = _next_id(db, org_id, "item", "F")
        text_digest = digest(statement, body)
        dupes = [row[0] for row in db.execute(
            "SELECT DISTINCT item FROM research_versions WHERE org_id=? AND digest=? AND item<>?",
            (org_id, text_digest, item_id))]
        db.execute("INSERT INTO research_items(org_id, id, project, kind, title, owner, created_at, updated_at, latest, "
                   "flags) VALUES(?,?,?,?,?,?,?,?,?,?)", (org_id, item_id, project, kind, title, member, now(), now(), 1,
                                                          json.dumps({"duplicate_of": dupes} if dupes else {})))
        src = dict(source or {"via": "tool"}, by=member)
        db.execute("INSERT INTO research_versions(org_id, item, version, author, at, statement, scope, body, gaps, "
                   "evidence, files, source, digest, round, sealed, state, level) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                   (org_id, item_id, 1, member, now(), _clip(statement), _clip(a.get("scope") or "", 4000), _clip(body),
                    json.dumps(_list(a.get("gaps"), "gaps"), ensure_ascii=False),
                    json.dumps(_list(a.get("evidence"), "evidence"), ensure_ascii=False),
                    json.dumps(_files(a.get("files"), member), ensure_ascii=False), json.dumps(src, ensure_ascii=False),
                    text_digest, r["id"] if r else None, int(sealed), "submitted", "none"))
        for ref in depends:
            _add_link(db, org_id, item_id, _pin(db, org, member, ref), "depends_on", member)
        for ref in cites:
            _add_link(db, org_id, item_id, _pin(db, org, member, ref), "cites", member)
        if revises:
            _add_link(db, org_id, item_id, _pin(db, org, member, revises), "revises", member, a.get("note") or "")
        _event(store, db, org_id, member, "research.submitted", {"item": item_id, "kind": kind, "project": project,
                                                                  "sealed": sealed, "round": r["id"] if r else None})
    revealed = maybe_reveal(store, org, r["id"]) if r else None
    out = {"id": item_id, "ref": ref_of(item_id, 1), "kind": kind, "project": project, "sealed": sealed and not revealed,
           "round": r["id"] if r else None, "state": "submitted", "level": "none"}
    if dupes:
        out["duplicate_of"] = dupes
        out["note"] = ("The same statement and body already stand as %s: say what is new, or cite it instead of "
                       "resubmitting." % ", ".join(dupes))
    return out


def _pin(db, org, member, ref):
    """A reference as a link stores it: the version it names, else the newest version the member reads now."""
    item, v = resolve(db, org, member, ref)
    return ref_of(item["id"], v["version"])


def revise(store, org, member, a, source=None):
    """A new version of a result: by its owner or a leader. The previous version is superseded and whatever built on
    it is marked for re-review; the new one starts unverified."""
    org_id = org["id"]
    with connect(store) as db:
        db.execute("BEGIN IMMEDIATE")
        item, current = resolve(db, org, member, a.get("ref"))
        if item["owner"] != member and not leads(org, member) and member != HUMAN:
            raise OrgError("%s belongs to %s: propose your correction as a new result (op=submit revises=%s), or ask "
                           "them to revise it." % (item["id"], item["owner"], item["id"]))
        newest = versions(db, org_id, item["id"])[-1]
        if current["version"] != newest["version"]:
            raise OrgError("Revise the newest version, %s." % newest["ref"])
        proj = project_body(db, org_id, item["project"]) or {}
        r = _open_round_for(db, org_id, item["project"], member, "solve", a.get("round"))
        number = newest["version"] + 1
        statement = str(a["statement"]).strip() if a.get("statement") is not None else newest["statement"]
        body = str(a["body"]).strip() if a.get("body") is not None else newest["body"]
        if not a.get("note"):
            raise OrgError("Say what changed and why (note): readers follow the correction by it.")
        src = dict(source or {"via": "tool"}, by=member, note=str(a["note"])[:1000])
        db.execute("INSERT INTO research_versions(org_id, item, version, author, at, statement, scope, body, gaps, "
                   "evidence, files, source, digest, round, sealed, state, level) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                   (org_id, item["id"], number, member, now(), _clip(statement),
                    _clip(a["scope"] if a.get("scope") is not None else newest["scope"], 4000), _clip(body),
                    json.dumps(_list(a.get("gaps"), "gaps") if a.get("gaps") is not None else newest["gaps"],
                               ensure_ascii=False),
                    json.dumps(newest["evidence"] + _list(a.get("evidence"), "evidence"), ensure_ascii=False),
                    json.dumps(_files(a.get("files"), member) if a.get("files") else [], ensure_ascii=False),
                    json.dumps(src, ensure_ascii=False), digest(statement, body), r["id"] if r else None,
                    int(bool(r)), "submitted", "none"))
        previous_state = newest["state"]
        _set_state(db, org_id, newest, "superseded", "replaced by %s (was %s)" % (ref_of(item["id"], number),
                                                                                  previous_state))
        db.execute("UPDATE research_items SET latest=?, updated_at=? WHERE org_id=? AND id=?",
                   (number, now(), org_id, item["id"]))
        _flag(db, org_id, item["id"], "rereview", None)  # the new version answers what was in doubt; it is reviewed anew
        marked = propagate(store, db, org_id, newest, "revised to %s" % ref_of(item["id"], number), member)
        _event(store, db, org_id, member, "research.revised", {"item": item["id"], "version": number,
                                                                "previous_state": previous_state})
    _tell_marked(store, org, marked, "%s was revised to %s by %s" % (newest["ref"], ref_of(item["id"], number), member))
    if r:
        maybe_reveal(store, org, r["id"])
    return {"ref": ref_of(item["id"], number), "previous": newest["ref"], "previous_state": previous_state,
            "sealed": bool(r), "marked_for_rereview": sorted(marked)}


def withdraw(store, org, member, a):
    org_id = org["id"]
    with connect(store) as db:
        db.execute("BEGIN IMMEDIATE")
        item, v = resolve(db, org, member, a.get("ref"))
        if item["owner"] != member and not leads(org, member):
            raise OrgError("Only %s (its owner) or a leader withdraws %s." % (item["owner"], item["id"]))
        if not a.get("note"):
            raise OrgError("Say why it is withdrawn (note).")
        _set_state(db, org_id, v, "withdrawn", a["note"])
        marked = propagate(store, db, org_id, v, "withdrawn: %s" % str(a["note"])[:200], member)
        _event(store, db, org_id, member, "research.withdrawn", {"ref": v["ref"]})
    _tell_marked(store, org, marked, "%s was withdrawn by %s: %s" % (v["ref"], member, str(a["note"])[:200]))
    return {"ref": v["ref"], "state": "withdrawn", "marked_for_rereview": sorted(marked)}


def _tell_marked(store, org, marked, why):
    """The owners of results marked for re-review learn which of theirs, and why."""
    by_owner = {}
    for item_id, owner in marked.items():
        by_owner.setdefault(owner, []).append(item_id)
    for owner, items in by_owner.items():
        if owner in org["members"]:
            store.send_system(org["id"], [owner], "%s. Your result%s %s build%s on it and %s marked for re-review: check "
                              "whether %s still hold%s, then revise (research op=revise) or confirm with a review." % (
                                  why, "s" if len(items) > 1 else "", ", ".join(sorted(items)),
                                  "" if len(items) > 1 else "s", "are" if len(items) > 1 else "is",
                                  "they" if len(items) > 1 else "it", "" if len(items) > 1 else "s"))


# ---------------------------------------------------------------- reviews, links, adoption
def review(store, org, member, a):
    verdict = a.get("verdict")
    if verdict not in VERDICTS:
        raise OrgError("verdict: accept, return (to its author, for a revision), refute or comment.")
    text = str(a.get("body") or a.get("note") or "").strip()
    if not text:
        raise OrgError("A review says what was checked and why (body).")
    org_id = org["id"]
    with connect(store) as db:
        db.execute("BEGIN IMMEDIATE")
        item, v = resolve(db, org, member, a.get("ref"))
        if verdict in ("accept", "return", "refute") and v["author"] == member:
            raise OrgError("Nobody judges their own result: ask another member to review %s." % v["ref"])
        counter = (a.get("counterexample") or "").strip()
        if counter:
            c_item, c_v = resolve(db, org, member, counter)
            counter = ref_of(c_item["id"], c_v["version"])
        r = _open_round_for(db, org_id, item["project"], member, "review", a.get("round"))
        if r and not any(t.split("|", 1)[0].partition("@")[0] == item["id"] for t in r["targets"]):
            r = None  # a review of something the round is not about is an ordinary review
        rid = _next_id(db, org_id, "review", "O")
        db.execute("INSERT INTO research_reviews(org_id, id, target, reviewer, verdict, body, evidence, round, sealed, "
                   "applied, at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                   (org_id, rid, v["ref"], member, verdict, _clip(text, 20000),
                    json.dumps(_list(a.get("evidence"), "evidence") + ([counter] if counter else []), ensure_ascii=False),
                    r["id"] if r else None, int(bool(r)), 0, now()))
        _event(store, db, org_id, member, "research.reviewed", {"id": rid, "target": v["ref"], "verdict": verdict,
                                                                 "sealed": bool(r)})
        told = {} if r else _apply_review(store, db, org, rid)
    for owner, line in told.items():
        if owner in org["members"]:
            store.send_as(org_id, member, [owner], line, hop=store._sender_hop(org_id, member))
    revealed = maybe_reveal(store, org, r["id"]) if r else None
    return {"review": rid, "target": v["ref"], "verdict": verdict, "sealed": bool(r) and not revealed,
            "round": r["id"] if r else None}


def _apply_review(store, db, org, review_id):
    """A review's verdict takes effect (at once, or when its blind round is revealed). Returns {member: text} for the
    members to tell: the author, and the owners of what was marked for re-review."""
    org_id = org["id"]
    row = db.execute("SELECT target, reviewer, verdict, body, evidence FROM research_reviews WHERE org_id=? AND id=?",
                     (org_id, review_id)).fetchone()
    if not row:
        return {}
    target, reviewer, verdict, body, evidence = row
    db.execute("UPDATE research_reviews SET applied=1 WHERE org_id=? AND id=?", (org_id, review_id))
    item_id, _, number = target.partition("@")
    v = next((x for x in versions(db, org_id, item_id) if x["version"] == int(number)), None)
    if v is None:
        return {}
    told = {}
    short = " ".join(body.split())[:300]
    if verdict == "accept":
        if v["state"] in ("submitted", "returned"):
            _set_state(db, org_id, v, "accepted", "accepted by %s (%s)" % (reviewer, review_id))
        _flag(db, org_id, item_id, "rereview", None)
        told[v["author"]] = "%s accepted %s (review %s): %s" % (reviewer, v["ref"], review_id, short)
    elif verdict == "return":
        if v["state"] not in ("refuted", "superseded", "withdrawn"):
            _set_state(db, org_id, v, "returned", "returned by %s (%s)" % (reviewer, review_id))
        told[v["author"]] = ("%s returned %s for a revision (review %s): %s\nRevise it with research op=revise ref=%s "
                             "note=<what changed>." % (reviewer, v["ref"], review_id, short, item_id))
    elif verdict == "refute":
        if v["state"] not in ("superseded", "withdrawn"):
            _set_state(db, org_id, v, "refuted", "refuted by %s (%s)" % (reviewer, review_id))
        counters = [e for e in _loads(evidence, []) if REF.match(e.partition("@")[0]) and e.startswith("F")]
        for c in counters or []:
            _add_link(db, org_id, c, v["ref"], "refutes", reviewer, "review %s" % review_id)
        _add_link(db, org_id, review_id, v["ref"], "refutes", reviewer, short[:200])
        marked = propagate(store, db, org_id, v, "%s refuted by %s (%s)" % (v["ref"], reviewer, review_id), reviewer)
        told[v["author"]] = ("%s refuted %s (review %s%s): %s\nThe refutation, its counterexample and the original stay "
                             "linked; correct it with research op=revise ref=%s note=<what changed>, or withdraw it."
                             % (reviewer, v["ref"], review_id, (", counterexample " + ", ".join(counters)) if counters
                                else "", short, item_id))
        for owner_item, owner in marked.items():
            if owner != v["author"]:
                told.setdefault(owner, "")
                told[owner] = (told[owner] + "\n" if told[owner] else "") + (
                    "%s builds on %s, which %s refuted (review %s): it is marked for re-review." % (
                        owner_item, v["ref"], reviewer, review_id))
    else:
        told[v["author"]] = "%s commented on %s (review %s): %s" % (reviewer, v["ref"], review_id, short)
    told.pop(reviewer, None)
    return told


def link(store, org, member, a):
    kind = a.get("kind") or a.get("link")
    if kind not in MEMBER_LINKS:
        raise OrgError("Members draw depends_on, cites and revises links; refutes comes from a review, verifies from "
                       "a verification run, adopts from op=adopt.")
    org_id = org["id"]
    with connect(store) as db:
        db.execute("BEGIN IMMEDIATE")
        src_item, _ = resolve(db, org, member, a.get("ref"))
        if src_item["owner"] != member and not leads(org, member):
            raise OrgError("Links start from your own results (%s belongs to %s)." % (src_item["id"], src_item["owner"]))
        dst = _pin(db, org, member, a.get("to"))
        if dst.partition("@")[0] == src_item["id"]:
            raise OrgError("A result does not link to itself.")
        if a.get("retract"):
            n = db.execute("UPDATE research_links SET retracted_at=?, retracted_by=? WHERE org_id=? AND src=? AND "
                           "(dst=? OR dst LIKE ?) AND kind=? AND retracted_at IS NULL",
                           (now(), member, org_id, src_item["id"], dst, dst.partition("@")[0] + "@%", kind)).rowcount
            _event(store, db, org_id, member, "research.link_retracted", {"src": src_item["id"], "dst": dst,
                                                                          "kind": kind})
            return {"retracted": n}
        lid = _add_link(db, org_id, src_item["id"], dst, kind, member, a.get("note") or "")
        _event(store, db, org_id, member, "research.linked", {"src": src_item["id"], "dst": dst, "kind": kind})
    return {"link": lid, "src": src_item["id"], "dst": dst, "kind": kind}


def adopt(store, org, member, a):
    """Record that a result is used: by another result (into=F#), a task (into=T#) or the project (into=project, the
    leader's: a project conclusion). A refuted or withdrawn version cannot be adopted."""
    org_id = org["id"]
    into = (a.get("into") or "project").strip()
    with connect(store) as db:
        db.execute("BEGIN IMMEDIATE")
        item, v = resolve(db, org, member, a.get("ref"))
        if v["state"] in ("refuted", "withdrawn"):
            raise OrgError("%s is %s: it cannot be adopted." % (v["ref"], v["state"]))
        if into == "project":
            if org.get("governance") == "leader" and not leads(org, member) and member != HUMAN:
                raise OrgError("The leader adopts results into the project.")
            src = "project:" + item["project"]
        elif into.startswith("T"):
            if into not in org["tasks"]:
                raise OrgError("No task " + into)
            src = "task:" + into
        else:
            src_item, _ = resolve(db, org, member, into)
            src = src_item["id"]
        lid = _add_link(db, org_id, src, v["ref"], "adopts", member, a.get("note") or "")
        _event(store, db, org_id, member, "research.adopted", {"ref": v["ref"], "into": src})
    if v["author"] != member and v["author"] in org["members"]:
        store.send_as(org_id, member, [v["author"]], "%s adopted %s into %s%s." % (
            member, v["ref"], src, (": " + str(a.get("note"))[:200]) if a.get("note") else ""),
            hop=store._sender_hop(org_id, member))
    return {"link": lid, "ref": v["ref"], "into": src, "level": v["level"],
            "note": "" if v["level"] in ("partial", "target", "external") else
            "%s is not verified yet (level %s): adopting it records the use, not that it holds." % (v["ref"], v["level"])}


# ---------------------------------------------------------------- reading
def _summary(item, v):
    return {"ref": v["ref"], "kind": item["kind"], "title": item["title"], "owner": item["owner"],
            "author": v["author"], "at": v["at"], "state": v["state"], "level": v["level"], "sealed": v["sealed"],
            "round": v["round"], "flags": item["flags"], "project": item["project"]}


def read(store, org, viewer, a):
    with connect(store) as db:
        item, v = resolve(db, org, viewer, a.get("ref"))
        proj = project_body(db, org["id"], item["project"]) or {}
        history = [{"ref": x["ref"], "author": x["author"], "at": x["at"], "state": x["state"], "level": x["level"],
                    "note": x["source"].get("note"), "sealed": x["sealed"]}
                   for x in versions(db, org["id"], item["id"]) if _seen(org, proj, viewer, x)]
        out_links = [l for l in _links(db, org["id"], item["id"], outgoing=True)]
        in_links = [l for l in _links(db, org["id"], item["id"], outgoing=False)]
        reviews = [r for r in _reviews(db, org["id"], item["id"]) if not r["sealed"] or r["reviewer"] == viewer
                   or viewer == HUMAN]
        checks = _checks_of(db, org["id"], item["id"])
    detail = dict(_summary(item, v), statement=v["statement"], scope=v["scope"], body=v["body"], gaps=v["gaps"],
                  evidence=v["evidence"], files=v["files"], source=v["source"], digest=v["digest"],
                  state_note=v["state_note"], versions=history, links_out=out_links, links_in=in_links,
                  reviews=reviews, checks=checks)
    return detail


def _reviews(db, org_id, item_id):
    rows = db.execute("SELECT id, target, reviewer, verdict, body, evidence, round, sealed, applied, at FROM "
                      "research_reviews WHERE org_id=? AND (target=? OR target LIKE ?) ORDER BY at, id",
                      (org_id, item_id, item_id + "@%"))
    return [{"id": r[0], "target": r[1], "reviewer": r[2], "verdict": r[3], "body": r[4], "evidence": _loads(r[5], []),
             "round": r[6], "sealed": bool(r[7]), "applied": bool(r[8]), "at": r[9]} for r in rows]


def _checks_of(db, org_id, item_id):
    try:
        rows = db.execute("SELECT id, target, verifier, status, verdict, level, at, ended_at FROM research_checks "
                          "WHERE org_id=? AND (target=? OR target LIKE ?) ORDER BY at", (org_id, item_id, item_id + "@%"))
    except Exception:  # research_verify has not created its table yet
        return []
    return [{"id": r[0], "target": r[1], "verifier": r[2], "status": r[3], "verdict": r[4], "level": r[5], "at": r[6],
             "ended_at": r[7]} for r in rows]


def items(store, org, viewer, a=None):
    """The results a viewer reads, newest first: the newest version it can read of each, sealed ones of others left
    out (a count of them is given instead)."""
    a = a or {}
    out, hidden = [], 0
    with connect(store) as db:
        sql = "SELECT id FROM research_items WHERE org_id=?"
        args = [org["id"]]
        for key, column in (("project", "project"), ("kind", "kind"), ("owner", "owner")):
            if a.get(key):
                sql += " AND %s=?" % column
                args.append(a[key])
        for (item_id,) in db.execute(sql + " ORDER BY CAST(SUBSTR(id, 2) AS INTEGER) DESC", args).fetchall():
            item = _item_row(db, org["id"], item_id)
            proj = project_body(db, org["id"], item["project"]) or {}
            seen = [v for v in versions(db, org["id"], item_id) if _seen(org, proj, viewer, v)]
            if not seen:
                hidden += 1
                continue
            v = seen[-1]
            if a.get("state") and v["state"] != a["state"]:
                continue
            if a.get("level") and v["level"] != a["level"]:
                continue
            out.append(_summary(item, v))
            if len(out) >= int(a.get("limit") or LIST_MAX):
                break
    return {"items": out, "sealed_hidden": hidden}


def graph(store, org, viewer, a=None):
    """The results a viewer reads as nodes, with every link between them (retracted ones kept, marked), and the
    verification runs and reviews that verify or refute them."""
    a = a or {}
    listing = items(store, org, viewer, {"project": a.get("project"), "limit": 1000})["items"]
    known = {i["ref"].partition("@")[0] for i in listing}
    with connect(store) as db:
        edges = [l for l in _links(db, org["id"]) if l["src"].partition("@")[0] in known
                 or l["dst"].partition("@")[0] in known]
    edges = [e for e in edges if e["dst"].partition("@")[0] in known and (
        e["src"].partition("@")[0] in known or not e["src"].startswith("F"))]
    around = a.get("around")
    if around:
        keep, frontier = {parse_ref(around)[0]}, {parse_ref(around)[0]}
        for _ in range(max(1, min(int(a.get("depth") or 2), 6))):
            nxt = set()
            for e in edges:
                s, d = e["src"].partition("@")[0], e["dst"].partition("@")[0]
                if s in frontier:
                    nxt.add(d)
                if d in frontier:
                    nxt.add(s)
            frontier = nxt - keep
            keep |= nxt
        listing = [i for i in listing if i["ref"].partition("@")[0] in keep]
        edges = [e for e in edges if e["src"].partition("@")[0] in keep or e["dst"].partition("@")[0] in keep]
    return {"nodes": listing, "edges": edges}


def graph_text(g):
    """The graph as members read it: one line per result with its links."""
    lines = []
    out = {}
    for e in g["edges"]:
        out.setdefault(e["src"].partition("@")[0], []).append(e)
    for node in sorted(g["nodes"], key=lambda n: int(n["ref"][1:].partition("@")[0])):
        item = node["ref"].partition("@")[0]
        marks = [m for m in (node["state"], node["level"] if node["level"] != "none" else "",
                             "sealed" if node["sealed"] else "",
                             "needs re-review" if node["flags"].get("rereview") else "") if m]
        lines.append("%s [%s; %s] %s (%s)" % (node["ref"], node["kind"], ", ".join(marks), node["title"][:120],
                                              node["author"]))
        for e in out.get(item, []):
            lines.append("    %s %s %s%s" % (e["kind"], e["dst"], ("(retracted) " if e["retracted_at"] else ""),
                                            (e["note"] or "")[:80]))
    others = [e for e in g["edges"] if not e["src"].startswith("F")]
    for e in others:
        lines.append("%s %s %s%s" % (e["src"], e["kind"], e["dst"], " (retracted)" if e["retracted_at"] else ""))
    return "\n".join(lines) or "No results yet."


BRIEF_ITEMS = 12


def brief(store, org, member, a=None):
    """What a session starts from: the project, its rules, what holds (verified), what was refuted or failed and why
    (do not explore it again), the open gaps, what waits for this member and the rounds it is in. This is the
    organization's memory for a new carrier of a seat or a one-shot model call."""
    a = a or {}
    project = a.get("project") or DEFAULT_PROJECT
    org_id = org["id"]
    with connect(store) as db:
        proj = project_body(db, org_id, project)
        if proj is None:
            names = [r[0] for r in db.execute("SELECT id FROM research_projects WHERE org_id=?", (org_id,))]
            if not names:
                return {"text": "No research project here yet. Any member starts one by submitting a result (research "
                                "op=submit); the leader sets its problem, statement and rules with op=project."}
            project, proj = names[0], project_body(db, org_id, names[0])
        open_rounds = [r for r in rounds(db, org_id, "open") if r["project"] == project and member in r["members"]]
        progress = {r["id"]: _round_progress(db, org_id, r) for r in open_rounds}
    listing = items(store, org, member, {"project": project, "limit": 1000})["items"]
    verified = [i for i in listing if i["level"] in ("partial", "target", "external") and i["state"] not in INVALID]
    refuted = [i for i in listing if i["state"] in ("refuted", "withdrawn")]
    failures = [i for i in listing if i["kind"] == "failure" and i["state"] not in ("withdrawn",)]
    gaps = [i for i in listing if i["kind"] == "gap" and i["state"] not in ("withdrawn", "refuted")]
    mine_back = [i for i in listing if i["owner"] == member and (i["state"] == "returned" or i["flags"].get("rereview"))]
    candidates = [i for i in listing if i["kind"] == "candidate" and i["state"] not in INVALID]
    lines = ["Research project %s of %s%s." % (project, org["name"], (": " + proj.get("title")) if proj.get("title")
                                                else "")]
    if proj.get("problem"):
        lines.append("Problem: " + proj["problem"][:2000])
    statement = proj.get("statement") or {}
    if statement.get("text") or statement.get("lean"):
        lines.append("Original statement (frozen; never change it, never add axioms or sorry): %s%s" % (
            (statement.get("text") or "")[:1500], ("\nLean target:\n" + statement["lean"][:3000])
            if statement.get("lean") else ""))
    if proj.get("rules"):
        lines.append("Rules: " + proj["rules"][:2000])
    review = proj.get("review") or {}
    lines.append("Review: %s. A draft is not a result: only a verification run (research op=verify) or the leader's "
                 "record of an external confirmation raises a result's level; cite results by version (F3@2)." % (
                     "blind rounds first, then cross-review" if review.get("mode") == "blind" else "open, by others"))
    role = (org["members"].get(member) or {}).get("role") or ""
    seat = (proj.get("seats") or {}).get(member) or {}
    if role or seat.get("duties"):
        lines.append("Your role: %s%s" % (role, (". " + seat["duties"]) if seat.get("duties") else ""))

    def block(title, rows, extra=None):
        if not rows:
            return
        lines.append(title)
        for i in rows[:BRIEF_ITEMS]:
            lines.append("- %s %s [%s, %s] by %s%s" % (i["ref"], i["title"][:160], i["state"], i["level"], i["author"],
                                                     (" — " + extra(i)) if extra else ""))
        if len(rows) > BRIEF_ITEMS:
            lines.append("  ... %d more (research op=list)" % (len(rows) - BRIEF_ITEMS))

    with connect(store) as db:
        def scope_of(i):
            v = resolve(db, org, member, i["ref"])[1]
            return ("scope: " + " ".join(v["scope"].split())[:200]) if v["scope"] else ""

        def why_refuted(i):
            v = resolve(db, org, member, i["ref"])[1]
            text = v["state_note"] or ""
            r = [x for x in _reviews(db, org_id, v["item"]) if x["verdict"] == "refute" and not x["sealed"]]
            if r:
                text = "%s: %s" % (text, " ".join(r[-1]["body"].split())[:240])
            return text

        def failure_reason(i):
            v = resolve(db, org, member, i["ref"])[1]
            return " ".join((v["statement"] or v["body"]).split())[:240]

        block("Holds (verified; cite by version):", verified, scope_of)
        block("Refuted or withdrawn (do not build on these or explore them again):", refuted, why_refuted)
        block("Failed approaches (why they failed; do not repeat them as they were):", failures, failure_reason)
        block("Open gaps:", gaps)
        block("Full-proof candidates waiting for independent checks:", candidates)
        block("Yours, waiting for you (returned for a revision, or marked for re-review):", mine_back,
              lambda i: (i["flags"].get("rereview") or {}).get("cause") or "returned")
    for r in open_rounds:
        done = member in progress[r["id"]]
        lines.append("You take part in blind round %s (%s, %s): %s. Submitted so far: %s." % (
            r["id"], r["kind"], r["title"] or r["task"] or project,
            "you have submitted; wait for the reveal" if done else "work independently and submit (research "
            "op=submit or op=review): nothing the others send in this round is readable until it is revealed",
            ", ".join(progress[r["id"]]) or "nobody"))
    if not listing:
        lines.append("No results yet.")
    lines.append("Submit with research op=submit (kind claim|counterexample|gap|failure|candidate|note, title, "
                 "statement, scope, body, evidence, depends_on, cites). op=help explains the rest.")
    return {"project": project, "text": "\n".join(lines), "counts": {
        "verified": len(verified), "refuted": len(refuted), "failures": len(failures), "gaps": len(gaps),
        "waiting_for_you": len(mine_back), "open_rounds": len(open_rounds)}}


INVALID = ("refuted", "withdrawn", "superseded")


def summary_line(store, org, member):
    """One line for the organization context when it has research results; "" otherwise. Never fails."""
    try:
        with connect(store) as db:
            n = db.execute("SELECT COUNT(*) FROM research_items WHERE org_id=?", (org["id"],)).fetchone()[0]
            if not n:
                return ""
            waiting = db.execute("SELECT COUNT(*) FROM research_items WHERE org_id=? AND owner=? AND flags LIKE ?",
                                 (org["id"], member, '%rereview%')).fetchone()[0]
            open_rounds = [r for r in rounds(db, org["id"], "open") if member in r["members"]]
    except Exception:
        return ""
    return ("Research: %d results here%s%s. Before new work read research op=brief (what holds, what was refuted and "
            "why, open gaps); submit, review and verify with the research tool." % (
                n, ("; %d of yours marked for re-review" % waiting) if waiting else "",
                ("; you take part in open blind round%s %s" % ("s" if len(open_rounds) > 1 else "",
                                                               ", ".join(r["id"] for r in open_rounds)))
                if open_rounds else ""))
