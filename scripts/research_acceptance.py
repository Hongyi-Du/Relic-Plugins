"""Acceptance run for research collaboration and the Goldbach template, in clean environments, from the release package.

Builds this tree's Windows package, unpacks it, and runs everything from the unpacked plugin with empty Relic data, an
empty home and new workspaces: no secretariat, no research folder and no custom program of this computer. User A
chooses a problem, imports the template, assigns work, submits in a blind round, refutes, revises, verifies (Lean),
runs simulated one-shot calls (an output-limit failure and its single-lemma recovery), pauses and resumes them,
writes the report and exports the template; user B, in another empty environment, imports that package and checks a
proof. Then: nothing of A changed while B worked, a planted credential never left A's environment, and no call was
made twice. Simulated members answer through tests/fake_research_harness.py; with --lean, verification uses real Lean;
--real-models adds one tiny real call per client (a fresh Relic data folder, the clients' own logins).

    python -X utf8 scripts/research_acceptance.py --out <folder> [--lean <lean.exe>] [--real-models]
"""
import argparse
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CANARY = "sk-ant-ACCEPTANCE-CANARY-0123456789abcdef"
STEPS = []


def step(name, ok, detail=None):
    STEPS.append({"step": name, "ok": bool(ok), "detail": detail})
    print("%s %s%s" % ("PASS" if ok else "FAIL", name, (": " + json.dumps(detail, ensure_ascii=False)[:300]) if detail
                       is not None else ""), flush=True)
    return ok


def digest_tree(folder):
    h = hashlib.sha256()
    for path in sorted(Path(folder).rglob("*")):
        if path.is_file():
            h.update(str(path.relative_to(folder)).encode() + b"\0" + path.read_bytes())
    return h.hexdigest()


def clean_env(home, extra=None, keep_home=False):
    """An environment with nothing of this computer's Relic, Claude or Codex in it."""
    env = {k: v for k, v in os.environ.items() if not k.startswith(("RELIC_", "CODEX_", "CLAUDE_", "ANTHROPIC_",
                                                                       "OPENAI_", "GEMINI_"))
           and k not in ("CLAUDECODE", "PLUGIN_ROOT")}
    env.update(RELIC_HOME=str(home / "relic"), RELIC_LANG="zh-CN", PYTHONIOENCODING="utf-8")
    if not keep_home:
        env.update(HOME=str(home / "home"), USERPROFILE=str(home / "home"), CODEX_HOME=str(home / "home" / ".codex"),
                   CLAUDE_CONFIG_DIR=str(home / "home" / ".claude"))
        (home / "home").mkdir(parents=True, exist_ok=True)
    env.update(extra or {})
    return env


def run(cmd, env, cwd, input_text=None, timeout=600):
    proc = subprocess.run(cmd, env=env, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                          input=input_text, timeout=timeout, creationflags=0x08000000 if os.name == "nt" else 0)
    return proc.returncode, proc.stdout, proc.stderr


DRIVER = r'''
import json, os, sys, time
from pathlib import Path
sys.path.insert(0, os.environ["PKG_PLUGIN"])
from relic_core import api, research, research_calls, research_report, research_verify, template
from relic_core.store import HUMAN, OrgError, Store
spec = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
out = {}
store = Store()
org = store.find_org(spec["org"])
oid = org["id"]

def r(actor, op, **a):
    return api.call(store, "research", dict(a, op=op, actor=actor))

def wait_checks(n, timeout=900):
    end = time.time() + timeout
    while time.time() < end:
        done = [c for c in research_verify.checks(store, oid) if c["status"] in ("done", "error")]
        if len(done) >= n:
            return done
        time.sleep(2)
    return research_verify.checks(store, oid)

def wait_runner(member, timeout=300):
    end = time.time() + timeout
    while time.time() < end:
        row = research_calls.runner_row(store, oid, "main", member)
        if row and row["state"] == "ended":
            return row
        time.sleep(1)
    return research_calls.runner_row(store, oid, "main", member)

for phase in spec["phases"]:
    if phase == "seats":
        for actor, member in spec["actors"].items():
            store.join(actor, oid, member)
        out["seats"] = sorted(store.get(oid)["members"])
    elif phase == "assign":
        t = store.work("sess-lead", "task", {"title": "证明目标定理 goldbach_upto", "owner": "lead"})
        b = r("sess-lead", "round", action="open", members=["prover", "skeptic"], title="辅助估计", task=t["id"])
        out["assign"] = {"task": t["id"], "round": b["round"]}
    elif phase == "blind":
        case = json.loads(Path(spec["case"]).read_text(encoding="utf-8"))
        s1 = case["steps"][0]["args"]
        a1 = r("sess-prover", "submit", **s1)
        try:
            r("sess-skeptic", "read", ref=a1["id"])
            leak = True
        except OrgError as e:
            leak = "sealed" not in str(e)
        try:
            r("sess-reviewer", "read", ref=a1["id"])
            leak = leak or True
        except OrgError:
            pass
        hidden = r("sess-lead", "list")["sealed_hidden"]
        s2 = dict(case["steps"][1]["args"], files=[str(Path(spec["case"]).parent / "N3.lean")])
        a2 = r("sess-skeptic", "submit", **s2)
        visible = r("sess-reviewer", "read", ref=a1["id"])["statement"] == s1["statement"]
        out["blind"] = {"claim": a1["id"], "sealed": a1["sealed"], "leak_before_reveal": leak,
                        "hidden_from_lead": hidden, "counterexample": a2["id"], "visible_after_reveal": visible}
    elif phase == "refute":
        b = out["blind"]
        rv = r("sess-reviewer", "review", ref=b["claim"], verdict="refute", counterexample=b["counterexample"],
               body=json.loads(Path(spec["case"]).read_text(encoding="utf-8"))["steps"][2]["args"]["body"])
        s4 = json.loads(Path(spec["case"]).read_text(encoding="utf-8"))["steps"][3]["args"]
        s4 = dict(s4, revises=b["claim"], cites=[b["counterexample"]])
        rev = r("sess-prover", "submit", **s4)
        read = r("sess-reviewer", "read", ref=rev["id"])
        orig = r("sess-reviewer", "read", ref=b["claim"])
        out["refute"] = {"review": rv["review"], "original_state": orig["state"], "revision": rev["id"],
                         "revision_state": read["state"], "revision_level": read["level"],
                         "revision_links": sorted((l["kind"], l["dst"]) for l in read["links_out"]),
                         "original_refuted_by": sorted(l["src"] for l in orig["links_in"] if l["kind"] == "refutes")}
    elif phase == "verify":
        files = Path(spec["offline"])
        submitted = {}
        for name in ("Proof.lean", "Lemma.lean", "ProofSorry.lean", "ProofAxiom.lean", "ProofChanged.lean",
                     "ProofRedefined.lean"):
            f = r("sess-lead", "submit", title=name, statement="formal: " + name, files=[str(files / name)])
            submitted[name] = f["id"]
            r("sess-lead", "verify", ref=f["id"], verifier="lean-core")
        r("sess-skeptic", "verify", ref=out["blind"]["counterexample"], verifier="lean-core")
        untrusted = r("sess-lead", "verify", ref=submitted["Proof.lean"], verifier="lean")
        checks = wait_checks(7)
        by_target = {}
        for c in checks:
            by_target.setdefault(c["target"].partition("@")[0], c)
        out["verify"] = {name: {"verdict": by_target.get(fid, {}).get("verdict"),
                                "level": r("sess-reviewer", "read", ref=fid)["level"],
                                "unresolved": [u["what"] for u in (by_target.get(fid, {}).get("record") or {})
                                               .get("unresolved", [])][:4]}
                         for name, fid in submitted.items()}
        out["verify"]["N3 counterexample"] = {"level": r("sess-reviewer", "read",
                                                         ref=out["blind"]["counterexample"])["level"]}
        out["verify"]["untrusted verifier"] = untrusted["status"]
        sample = by_target.get(submitted["Proof.lean"], {}).get("record") or {}
        out["verify_record"] = {k: sample.get(k) for k in ("command", "statement_digest", "versions", "return_codes",
                                                           "axioms", "seconds", "governor")}
        out["verify_record"]["file_sha256"] = (sample.get("files") or [{}])[0].get("sha256")
    elif phase == "calls":
        scenario = Path(os.environ["RELIC_FAKE_SCENARIO"])
        scenario.write_text(json.dumps([
            {"kind": "max_output", "model": "fake-claude"},
            {"kind": "ok", "model": "fake-claude", "text": "单引理：D(3)=2\n证明：3 的唯一奇素因子是 3，(3-1)/(3-2)=2。"}]),
            encoding="utf-8")
        started = r("sess-lead", "run", member="prover", once=True, max_calls=2)
        row = wait_runner("prover")
        calls = list(reversed(research_calls.calls(store, oid, "main", "prover")))
        prompts = [json.loads(l) for l in scenario.with_suffix(".prompts").read_text(encoding="utf-8").splitlines()]
        out["calls"] = {"runner": started.get("runner"), "runner_end": row["reason"],
                        "ledger": [{k: c[k] for k in ("id", "status", "error_kind", "iteration", "attempt",
                                                      "requested_model", "returned_model", "result")} | {
                                       "recovery": c["recovery"].get("kind")} for c in calls],
                        "second_prompt_single_lemma": "exactly ONE lemma" in prompts[-1]["prompt"],
                        "client_env_keys": prompts[-1]["env_keys"],
                        "first_error_kept": calls[0]["error"][:120]}
    elif phase == "pause":
        scenario = Path(os.environ["RELIC_FAKE_SCENARIO"])
        scenario.write_text(json.dumps([{"kind": "sleep", "seconds": 40, "text": "too late"},
                                        {"kind": "ok", "text": "续接后的引理\n证明……"}]), encoding="utf-8")
        nxt = scenario.with_suffix(".next")
        if nxt.exists():
            nxt.unlink()
        r("sess-lead", "run", member="prover", once=True, max_calls=1)
        time.sleep(6)
        try:
            r("sess-lead", "run", member="prover", once=True)
            second = "started"
        except OrgError as e:
            second = str(e)[:120]
        p = r("sess-lead", "pause", scope="project", reason="验收：人要用电脑", stop_running=True)
        row = wait_runner("prover")
        try:
            held = r("sess-lead", "run", member="prover", once=True, max_calls=1)
            held_reason = held.get("reason") or "detached"
            row2 = wait_runner("prover")
            held_reason = row2["reason"]
        except OrgError as e:
            held_reason = str(e)
        lifted = r("sess-lead", "resume")
        r("sess-lead", "run", member="prover", once=True, max_calls=1)
        row3 = wait_runner("prover")
        calls = list(reversed(research_calls.calls(store, oid, "main", "prover")))
        keys = [c["iteration"] * 10 + c["attempt"] for c in calls if c["status"] != "blocked"]
        out["pause"] = {"second_runner": second, "stopped": [c["id"] for c in calls if c["status"] == "stopped"],
                        "held_while_paused": held_reason, "lifted": lifted["lifted"], "after_resume": row3["reason"],
                        "ledger": [{k: c[k] for k in ("id", "status", "iteration", "attempt")} for c in calls],
                        "no_replay": len(keys) == len(set(keys))}
    elif phase == "report":
        rep = research_report.write(store, store.get(oid))
        text = Path(rep["report"]).read_text(encoding="utf-8")
        out["report"] = {"path": rep["report"], "export": rep["export"], "chars": len(text),
                         "sections": [line for line in text.splitlines() if line.startswith("## ")]}
    elif phase == "export":
        ex = template.export(store, oid, spec["package"], documents=["项目章程", "工作手册"], name="哥德巴赫联合攻关（复制）")
        out["export"] = {k: ex[k] for k in ("path", "id", "version", "digest")}
    elif phase == "b-check":
        research_verify.trust(store, oid, "main", "lean-core")
        f = r("sess-b-lead", "submit", title="B 的证明", statement="goldbach_upto",
              files=[str(Path(spec["offline"]) / "Proof.lean")])
        r("sess-b-lead", "verify", ref=f["id"], verifier="lean-core")
        checks = wait_checks(1)
        out["b"] = {"org": oid, "verdict": checks[0]["verdict"], "level": r("sess-b-lead", "read", ref=f["id"])["level"],
                    "members": sorted(store.get(oid)["members"]), "protocols": len(store.get(oid)["protocols"])}
def quiet(timeout=600):
    """Every runner of this organization ended and no check queued or running: nothing of it writes any more."""
    end = time.time() + timeout
    while time.time() < end:
        research_calls.ensure(store)
        with store.db() as db:
            members = [m for (m,) in db.execute("SELECT member FROM research_runners WHERE org_id=?", (oid,))]
        busy = [m for m in members if (research_calls.runner_row(store, oid, "main", m) or {}).get("alive")]
        running = [c["id"] for c in research_verify.checks(store, oid) if c["status"] in ("queued", "running")]
        if not busy and not running:
            return True
        time.sleep(1)
    return False

out["quiet"] = quiet()
Path(sys.argv[2]).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
'''


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--lean", help="a real lean executable for the lean-core verifier")
    parser.add_argument("--real-models", action="store_true", help="one tiny real call per client")
    a = parser.parse_args()
    out = a.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="relic-acceptance-"))
    started = time.time()
    code, so, se = run([sys.executable, "-X", "utf8", str(ROOT / "scripts" / "package.py"), "--platform", "windows",
                        "--output", str(work / "dist")], dict(os.environ), ROOT)
    step("build the release package", code == 0, so.strip().splitlines()[-1:] or se[-300:])
    archive = next((work / "dist").glob("relic-windows-v*.zip"))
    with zipfile.ZipFile(archive) as z:
        z.extractall(work / "pkg")
    pkg = next((work / "pkg").iterdir())
    plugin = pkg / "plugins" / "relic"
    cli = [sys.executable, "-X", "utf8", str(pkg / "scripts" / "relic_template.py")]
    step("the package carries the template, its quick start and the CLI",
         (plugin / "templates" / "goldbach-campaign" / "README.zh-CN.md").is_file() and (pkg / "scripts" /
                                                                                          "relic_template.py").is_file(),
         str(pkg.name))
    offline = plugin / "templates" / "goldbach-campaign" / "examples" / "offline"
    case = plugin / "templates" / "goldbach-campaign" / "examples" / "case-n3" / "case.json"
    stand_in = work / "stand-in"
    stand_in.mkdir()
    shutil.copy(ROOT / "plugins" / "relic" / "tests" / "fake_research_harness.py", stand_in)
    shutil.copy(ROOT / "plugins" / "relic" / "tests" / "fake_lean.py", stand_in)
    scenario = work / "scenario.json"
    scenario.write_text("[]", encoding="utf-8")
    user_a, user_b = work / "user-a", work / "user-b"
    extra = {"RELIC_RESEARCH_FAKE_HARNESS": str(stand_in / "fake_research_harness.py"), "RELIC_FAKE_SCENARIO":
             str(scenario), "PKG_PLUGIN": str(plugin), "ANTHROPIC_API_KEY": CANARY}
    lean_dir = None
    if a.lean:
        lean_dir = str(Path(a.lean).resolve().parent)
    else:  # a stand-in `lean` on PATH: the verifier's own logic runs, Lean's answers are simulated
        shim = stand_in / "bin"
        shim.mkdir()
        (shim / "lean.cmd").write_text('@"%s" -X utf8 "%s" %%*\n' % (sys.executable, stand_in / "fake_lean.py"),
                                       encoding="utf-8")
        lean_dir = str(shim)
    env_a = clean_env(user_a, extra)
    env_a["PATH"] = lean_dir + os.pathsep + env_a.get("PATH", "")
    env_a["ANTHROPIC_API_KEY"] = CANARY  # planted: it must never leave this environment

    code, so, se = run(cli + ["list"], env_a, work)
    step("A: the bundled template is listed", code == 0 and "goldbach-campaign" in so, so.strip()[:200])
    code, so, se = run(cli + ["answers", "goldbach-campaign", "--out", str(work / "answers-a.json")], env_a, work)
    answers = json.loads((offline / "answers.json").read_text(encoding="utf-8"))
    answers.update(problem="小偶数的哥德巴赫验证", statement_lean=(offline / "target.lean").read_text(encoding="utf-8"),
                   workspace=str(user_a / "workspace"), lean_project="")
    answers["seats"] = {"lead": {"harness": "claude-code", "mode": "session"},
                        "prover": {"harness": "fake", "model": "fake-claude", "mode": "calls"},
                        "skeptic": {"harness": "fake", "model": "fake-gemini", "mode": "calls"},
                        "reviewer": {"harness": "fake", "model": "fake-gpt", "mode": "calls"},
                        "lean": {"same_as": "lead"}, "recorder": {"same_as": "lead"}}
    answers["budget"] = {"fake": {"baseline": 0, "allow": 100, "reset": time.strftime("%Y-%m-%dT%H:%M:%SZ",
                                                                                      time.gmtime(time.time() + 5 * 86400)),
                                  "require_reading": False}}
    (work / "answers-a.json").write_text(json.dumps(answers, ensure_ascii=False, indent=1), encoding="utf-8")
    code, so, se = run(cli + ["--json", "preview", "goldbach-campaign", "--answers", str(work / "answers-a.json")],
                       env_a, work)
    preview = json.loads(so) if code == 0 else {}
    step("A: preview lists what will be made and writes nothing",
         code == 0 and not (user_a / "relic").exists() and preview.get("problems") == [] and not preview.get("missing"),
         {"seats": [s["member"] for s in preview.get("seats", [])], "dependencies": preview.get("dependencies"),
          "relic_data_written": (user_a / "relic").exists()})
    no_lean = clean_env(work / "no-lean", extra)
    no_lean["PATH"] = os.environ.get("SystemRoot", r"C:\Windows") + r"\System32"
    code, so, se = run(cli + ["--json", "preview", "goldbach-campaign", "--answers", str(work / "answers-a.json")],
                       no_lean, work)
    hint = [d for d in (json.loads(so) if code == 0 else {}).get("dependencies", []) if d["what"] == "lean"]
    step("without Lean the preview says what is missing and how to fix it", hint and not hint[0]["ok"] and hint[0]["fix"],
         hint[0] if hint else so[-200:])
    code, so, se = run(cli + ["--json", "import", "goldbach-campaign", "--answers", str(work / "answers-a.json")],
                       env_a, work)
    imported = json.loads(so) if code == 0 else {}
    step("A: import makes one organization and starts nothing", code == 0 and imported.get("org_id"),
         {k: imported.get(k) for k in ("org_id", "name", "seats", "warnings")} if imported else se[-400:])
    org_a = imported.get("org_id")
    code, so, se = run(cli + ["trust", "--org", org_a, "--verifier", "lean-core", "--yes"], env_a, work)
    step("A: the person trusts the lean-core command after reading it", code == 0, so.strip().splitlines()[:2])
    spec = {"org": org_a, "actors": {"sess-lead": "lead", "sess-prover": "prover", "sess-skeptic": "skeptic",
                                     "sess-reviewer": "reviewer"},
            "case": str(case), "offline": str(offline), "package": str(work / "shared" / "goldbach-copy.zip"),
            "phases": ["seats", "assign", "blind", "refute", "verify", "calls", "pause", "report", "export"]}
    (work / "spec-a.json").write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")
    (work / "driver.py").write_text(DRIVER, encoding="utf-8")
    code, so, se = run([sys.executable, "-X", "utf8", str(work / "driver.py"), str(work / "spec-a.json"),
                        str(work / "result-a.json")], env_a, work, timeout=3600)
    result_a = json.loads((work / "result-a.json").read_text(encoding="utf-8")) if code == 0 else {}
    if code:
        step("A: the driver ran", False, se[-1500:])
    b = result_a.get("blind", {})
    step("A: blind round: the sealed answer is unread by others until the reveal",
         b.get("sealed") and not b.get("leak_before_reveal") and b.get("hidden_from_lead") == 1
         and b.get("visible_after_reveal"), b)
    rf = result_a.get("refute", {})
    step("A: refutation, revision and their trace", rf.get("original_state") == "refuted"
         and rf.get("revision_state") == "submitted" and rf.get("revision_level") == "none"
         and ["revises", b.get("claim", "") + "@1"] in [list(x) for x in rf.get("revision_links", [])]
         and b.get("counterexample", "") + "@1" in rf.get("original_refuted_by", []), rf)
    v = result_a.get("verify", {})
    expected = {"Proof.lean": "target", "Lemma.lean": "partial", "ProofSorry.lean": "rejected",
                "ProofAxiom.lean": "rejected", "ProofChanged.lean": "statement_changed",
                "ProofRedefined.lean": "statement_changed"}
    step("A: verification rejects placeholders, extra axioms and changed statements",
         all((v.get(k) or {}).get("verdict") == want for k, want in expected.items())
         and (v.get("N3 counterexample") or {}).get("level") == "counterexample"
         and v.get("untrusted verifier") == "untrusted", v)
    step("A: a verification record names statement, versions, digests, command and axioms",
         bool((result_a.get("verify_record") or {}).get("file_sha256")), result_a.get("verify_record"))
    c = result_a.get("calls", {})
    ledger = c.get("ledger", [])
    step("A: an output-limit failure is kept and the next call proves one lemma",
         len(ledger) >= 2 and ledger[0]["status"] == "failed" and ledger[0]["error_kind"] == "max_output"
         and ledger[0]["recovery"] == "split" and ledger[1]["status"] == "returned"
         and c.get("second_prompt_single_lemma") and ledger[1]["returned_model"] == "fake-claude", c)
    step("A: no key reaches a client", "ANTHROPIC_API_KEY" not in (c.get("client_env_keys") or []),
         c.get("client_env_keys"))
    p = result_a.get("pause", {})
    step("A: one runner per seat; a pause stops the running call; resume continues without a replay",
         "already has a runner" in str(p.get("second_runner")) and p.get("stopped") and p.get("lifted")
         and p.get("no_replay") and "held" in str(p.get("held_while_paused")), p)
    rep = result_a.get("report", {})
    step("A: the report is written", rep.get("chars", 0) > 500, rep.get("sections"))
    shutil.copy(rep["export"], out / "user-a-export.json") if rep.get("export") else None
    shutil.copy(rep["report"], out / "user-a-report.md") if rep.get("report") else None
    package = Path(spec["package"])
    step("A: the template is exported", package.is_file(), result_a.get("export"))

    step("A: every runner and check of A has finished before B starts", result_a.get("quiet") is True)
    a_before = digest_tree(user_a)
    env_b = clean_env(user_b, {"PKG_PLUGIN": str(plugin)})
    env_b["PATH"] = lean_dir + os.pathsep + env_b.get("PATH", "")
    answers_b = dict(answers, problem="另一位参与者的题目", workspace=str(user_b / "workspace"))
    answers_b["seats"] = {"lead": {"harness": "claude-code", "mode": "session"}, "prover": {"same_as": "lead"},
                          "skeptic": {"same_as": "lead"}, "reviewer": {"same_as": "lead"}, "lean": {"same_as": "lead"},
                          "recorder": {"same_as": "lead"}}
    answers_b["budget"] = {}
    (work / "answers-b.json").write_text(json.dumps(answers_b, ensure_ascii=False), encoding="utf-8")
    code, so, se = run(cli + ["--json", "preview", str(package), "--answers", str(work / "answers-b.json")], env_b, work)
    pb = json.loads(so) if code == 0 else {}
    step("B: the copied package previews, and says where review is not independent",
         code == 0 and pb.get("problems") == [] and any("not independent" in w for w in pb.get("warnings", [])),
         pb.get("warnings"))
    code, so, se = run(cli + ["--json", "import", str(package), "--answers", str(work / "answers-b.json")], env_b, work)
    imported_b = json.loads(so) if code == 0 else {}
    step("B: imports the copy into an empty environment", code == 0 and imported_b.get("org_id"),
         imported_b.get("name") or se[-300:])
    spec_b = {"org": imported_b.get("org_id"), "actors": {"sess-b-lead": "lead"}, "offline": str(offline),
              "phases": ["seats", "b-check"]}
    (work / "spec-b.json").write_text(json.dumps(spec_b, ensure_ascii=False), encoding="utf-8")
    code, so, se = run([sys.executable, "-X", "utf8", str(work / "driver.py"), str(work / "spec-b.json"),
                        str(work / "result-b.json")], env_b, work, timeout=1200)
    result_b = json.loads((work / "result-b.json").read_text(encoding="utf-8")) if code == 0 else {}
    step("B: checks a proof in its own organization", (result_b.get("b") or {}).get("level") == "target",
         result_b.get("b") or se[-500:])
    step("no cross writes: A's data and workspace are byte for byte the same after B worked",
         digest_tree(user_a) == a_before, a_before[:16])
    leaks = []
    for folder in (user_a, user_b, work / "shared"):
        for path in folder.rglob("*"):
            if path.is_file():
                data = path.read_bytes()
                if CANARY.encode() in data:
                    leaks.append(str(path))
    step("no credential leaves A's environment (planted key found nowhere)", not leaks, leaks[:5])
    b_db = (user_b / "relic" / "relic.sqlite3").read_bytes()
    pkg_bytes = package.read_bytes()
    foreign = [s for s in (org_a, str(user_a), "sess-prover") if s and (s.encode() in b_db or s.encode() in pkg_bytes)]
    step("B and the package hold nothing of A (organization id, paths, sessions)", not foreign, foreign)
    with sqlite3.connect(user_a / "relic" / "relic.sqlite3") as db:
        dup = db.execute("SELECT dedup, COUNT(*) FROM research_calls GROUP BY org_id, dedup HAVING COUNT(*) > 1").fetchall()
        rows = db.execute("SELECT id, member, iteration, attempt, status FROM research_calls ORDER BY rowid").fetchall()
    step("no call was made twice (one ledger row per iteration and attempt)", not dup, {"duplicates": dup,
                                                                                         "calls": rows})
    real = {}
    if a.real_models:
        real = real_models(work, plugin, cli, offline)
    summary = {"when": time.strftime("%Y-%m-%d %H:%M:%SZ", time.gmtime()), "seconds": round(time.time() - started, 1),
               "package": archive.name, "lean": "real: " + a.lean if a.lean else "stand-in (tests/fake_lean.py)",
               "members": "simulated (tests/fake_research_harness.py)", "steps": STEPS, "user_a": result_a,
               "user_b": result_b, "real_models": real, "work": str(work)}
    (out / "acceptance.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    failed = [s for s in STEPS if not s["ok"]]
    print("\n%d steps, %d failed; evidence in %s" % (len(STEPS), len(failed), out / "acceptance.json"))
    return 1 if failed else 0


REAL_SEATS = {"prover": {"harness": "claude-code", "model": "claude-haiku-5-5", "mode": "calls"},
              "skeptic": {"harness": "antigravity", "model": "gemini-4-hydrogen-low", "mode": "calls"},
              "reviewer": {"harness": "codex", "model": "gpt-6-luna", "effort": "low", "mode": "calls"}}


def real_models(work, plugin, cli, offline):
    """One tiny real call per client: a fresh Relic data folder, the clients' own logins (the real home)."""
    home = work / "user-real"
    env = clean_env(home, {"PKG_PLUGIN": str(plugin)}, keep_home=True)
    answers = json.loads((offline / "answers.json").read_text(encoding="utf-8"))
    answers.update(problem="真实客户端连通测试", statement_text="2 + 2 = 4", statement_lean="",
                   workspace=str(home / "workspace"), lean_project="")
    answers["seats"] = dict({"lead": {"harness": "claude-code", "mode": "session"}, "lean": {"same_as": "lead"},
                             "recorder": {"same_as": "lead"}}, **REAL_SEATS)
    answers["budget"] = {}
    (work / "answers-real.json").write_text(json.dumps(answers, ensure_ascii=False), encoding="utf-8")
    code, so, se = run(cli + ["--json", "import", "goldbach-campaign", "--answers", str(work / "answers-real.json")],
                       env, work)
    org = json.loads(so)["org_id"] if code == 0 else None
    step("real: import for the client test", bool(org), se[-300:] if not org else org)
    driver = r'''
import json, os, sys, time
sys.path.insert(0, os.environ["PKG_PLUGIN"])
from relic_core import api, research, research_calls
from relic_core.store import Store
store = Store()
org = store.find_org(sys.argv[1]); oid = org["id"]
proj = research.get_project(store, oid)
for seat in proj["seats"].values():
    seat["max_chars"] = 200
with research.connect(store) as db:
    research.save_project(db, oid, "main", proj)
store.join("sess-lead", oid, "lead")
out = {}
for member in sys.argv[2].split(","):
    try:
        res = api.call(store, "research", {"op": "run", "actor": "sess-lead", "member": member, "once": True,
                                           "max_calls": 1})
    except Exception as e:
        out[member] = {"error": str(e)[:300]}
        continue
    end = time.time() + 600
    while time.time() < end:
        row = research_calls.runner_row(store, oid, "main", member)
        if row and row["state"] == "ended":
            break
        time.sleep(2)
    calls = research_calls.calls(store, oid, "main", member)
    out[member] = [{k: c[k] for k in ("id", "harness", "requested_model", "returned_model", "status", "error_kind",
                                      "output_chars", "usage", "session")} | {"error": (c["error"] or "")[:200],
                                      "seconds": round((c["ended_at"] or 0) - (c["started_at"] or 0), 1)}
                   for c in calls]
print(json.dumps(out, ensure_ascii=False))
'''
    (work / "real.py").write_text(driver, encoding="utf-8")
    code, so, se = run([sys.executable, "-X", "utf8", str(work / "real.py"), org or "", ",".join(REAL_SEATS)], env,
                       work, timeout=2400)
    try:
        result = json.loads(so.strip().splitlines()[-1])
    except (ValueError, IndexError):
        result = {"error": se[-800:]}
    for member, rows in result.items():
        row = rows[0] if isinstance(rows, list) and rows else rows
        step("real: one %s call (%s)" % (REAL_SEATS.get(member, {}).get("harness", member), member),
             isinstance(row, dict) and row.get("status") == "returned", row)
    return result


if __name__ == "__main__":
    sys.exit(main())
