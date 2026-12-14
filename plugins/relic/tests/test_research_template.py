"""Organization templates: the bundled Goldbach template validates, a preview writes, runs and spends nothing,
import creates a new organization only (never another one's tasks or sessions), export carries an allow-list and
nothing private, and a copy to a second clean user leaves the first user's data as it was."""
import hashlib
import json
import os
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from relic_core import api, research, research_calls, research_report, research_verify, template  # noqa: E402
from relic_core.store import HUMAN, OrgError, Store  # noqa: E402

GOLDBACH = ROOT / "templates" / "goldbach-campaign"
TARGET = (GOLDBACH / "examples" / "offline" / "target.lean").read_text(encoding="utf-8")


def answers(workspace, **extra):
    base = json.loads((GOLDBACH / "examples" / "offline" / "answers.json").read_text(encoding="utf-8"))
    base.update(statement_lean=TARGET, workspace=str(workspace), lean_project="")
    base.update(extra)
    return base


def tree_digest(folder):
    h = hashlib.sha256()
    for path in sorted(Path(folder).rglob("*")):
        if path.is_file() and path.suffix not in (".log",) and "runs" not in path.parts:
            h.update(str(path.relative_to(folder)).encode() + path.read_bytes())
    return h.hexdigest()


class TemplateBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.saved = dict(os.environ)
        self.home = Path(self.tmp.name) / "user-a"
        os.environ["RELIC_HOME"] = str(self.home / "relic")
        os.environ["RELIC_LANG"] = "zh-CN"
        os.environ["RELIC_RESEARCH_INLINE"] = "1"
        self.store = Store()

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self.saved)
        self.tmp.cleanup()


class Bundled(TemplateBase):
    def test_the_goldbach_template_is_bundled_and_clean(self):
        found = {t["id"]: t for t in template.bundled()}
        self.assertIn("goldbach-campaign", found)
        manifest, files = template.load(GOLDBACH)
        problems, warnings = template.validate(manifest, files)
        self.assertEqual(problems, [])
        roles = {r["key"] for r in manifest["roles"]}
        self.assertEqual(roles, {"lead", "prover", "skeptic", "reviewer", "lean", "recorder"})
        self.assertIn("README.zh-CN.md", files)

    def test_a_preview_writes_runs_and_spends_nothing(self):
        before = tree_digest(self.home) if self.home.exists() else ""
        with mock.patch("relic_core.runner.start_turn") as turn, mock.patch("subprocess.Popen") as popen:
            p = template.preview(GOLDBACH, answers(Path(self.tmp.name) / "ws"))
        turn.assert_not_called()
        popen.assert_not_called()
        self.assertEqual(self.store.list_orgs(), [])
        self.assertFalse((Path(self.tmp.name) / "ws").exists())
        self.assertEqual(before, tree_digest(self.home) if self.home.exists() and before else before)
        self.assertEqual(p["problems"], [])
        self.assertEqual(p["missing"], [])
        self.assertTrue(all(v["trusted"] is False for v in p["verifiers"]))
        self.assertIn("nothing", p["spends"])
        self.assertTrue(any(d["what"] == "lean" for d in p["dependencies"]))
        members = {s["member"]: s for s in p["seats"]}
        self.assertEqual(members["lead"]["roles"], ["lead", "lean", "recorder"])  # merged by same_as

    def test_merging_roles_or_sharing_a_model_says_where_review_is_not_independent(self):
        merged = answers(Path(self.tmp.name) / "ws", seats={
            "lead": {"harness": "claude-code", "mode": "session"}, "prover": {"harness": "claude-code", "model": "m1"},
            "skeptic": {"same_as": "prover"}, "reviewer": {"harness": "codex", "model": "m1"},
            "lean": {"same_as": "lead"}, "recorder": {"same_as": "lead"}})
        warnings = template.preview(GOLDBACH, merged)["warnings"]
        self.assertTrue(any("skeptic and prover are held by one seat" in w for w in warnings), warnings)
        self.assertTrue(any("reviewer and prover run on the same model" in w for w in warnings), warnings)

    def test_missing_answers_and_credentials_are_refused(self):
        p = template.preview(GOLDBACH, {})
        self.assertIn("workspace", p["missing"])
        with self.assertRaisesRegex(OrgError, "questions"):
            template.import_template(self.store, GOLDBACH, {"problem": "x"})
        bad = answers(Path(self.tmp.name) / "ws", problem="api_key = sk-TESTabcdefghijklmnopqrstuv")
        with self.assertRaisesRegex(OrgError, "credential"):
            template.import_template(self.store, GOLDBACH, bad)


class Import(TemplateBase):
    def test_import_creates_one_new_organization_and_starts_nothing(self):
        other = self.store.create("someone", "Other team", "their work", "boss")["id"]
        self.store.work("someone", "task", {"title": "their task"})
        other_before = json.dumps(self.store.get(other), sort_keys=True)
        ws = Path(self.tmp.name) / "ws"
        with mock.patch("relic_core.runner.start_turn") as turn:
            made = template.import_template(self.store, GOLDBACH, answers(ws))
        turn.assert_not_called()
        self.assertEqual(json.dumps(self.store.get(other), sort_keys=True), other_before)
        org = self.store.get(made["org_id"])
        self.assertEqual(org["name"], "小偶数的哥德巴赫验证（离线示例） 联合攻关")
        self.assertEqual(org["leader"], "lead")
        self.assertTrue(all(seat["carrier"] is None for seat in org["members"].values()))  # no session started
        self.assertEqual(set(org["members"]), {"lead", "prover", "skeptic", "reviewer"})
        self.assertEqual(len([p for p in org["protocols"].values() if p["status"] == "active"]), 6)
        self.assertIn("60 以内每个不小于 4 的偶数", org["documents"]["项目章程"]["body"])
        self.assertTrue(all(t["status"] == "open" and t["owner"] in org["members"] for t in org["tasks"].values()))
        self.assertEqual(org["template"]["id"], "goldbach-campaign")
        proj = research.get_project(self.store, made["org_id"])
        self.assertEqual(proj["statement"]["lean"], TARGET)
        self.assertEqual(proj["review"]["mode"], "blind")
        self.assertFalse(any(research_verify.is_trusted(v) for v in proj["verifiers"].values()))
        self.assertEqual(set(proj["seats"]), {"prover", "skeptic", "reviewer"})  # the call seats
        self.assertEqual(proj["budget"], {"accounts": {}})  # the example's {}: no limit of its own
        limited = template.import_template(self.store, GOLDBACH, answers(
            Path(self.tmp.name) / "ws2", budget={"codex": {"baseline": 10, "allow": 20}}))
        rule = research.get_project(self.store, limited["org_id"])["budget"]["accounts"]["codex"]
        self.assertEqual((rule["baseline"], rule["allow"], rule["stop_at_reset"]), (10, 20, True))
        self.assertTrue(all((ws / m).is_dir() for m in org["members"]))  # one folder per seat, apart
        self.assertEqual(research_calls.calls(self.store, made["org_id"]), [])

    def test_the_person_may_trust_the_commands_at_import_after_reading_them(self):
        made = template.import_template(self.store, GOLDBACH, answers(Path(self.tmp.name) / "ws"),
                                        trust_verifiers=True)
        self.assertEqual(sorted(made["verifiers_trusted"]), ["lean", "lean-core"])
        proj = research.get_project(self.store, made["org_id"])
        self.assertTrue(research_verify.is_trusted(proj["verifiers"]["lean-core"]))
        with self.assertRaises(OrgError):
            template.import_template(self.store, GOLDBACH, answers(Path(self.tmp.name) / "ws2"), by="lead",
                                     trust_verifiers=True) and None
            research_verify.trust(self.store, made["org_id"], "main", "lean", by="lead")


class Packages(TemplateBase):
    def test_a_package_with_private_things_or_programs_is_refused(self):
        manifest, files = template.load(GOLDBACH)
        for change, expected in (
                (lambda m: m["organization"].update(purpose="see S:/Codex/Projects/secret"), "local path"),
                (lambda m: m["organization"].update(purpose="password: correct-horse-battery-staple"), "credential"),
                (lambda m: m["organization"].update(purpose="ask org_0edc86"), "organization id"),
                (lambda m: m.update(sessions=["x"]), "unknown field"),
                (lambda m: m["project"]["verifiers"]["lean"].update(trusted={"by": "human"}), "arrives trusted")):
            m = json.loads(json.dumps(manifest))
            change(m)
            problems, _ = template.validate(m, files)
            self.assertTrue(any(expected in p for p in problems), (expected, problems))
        problems, _ = template.validate(manifest, dict(files, **{"tools/run.ps1": b"rm -r"}))
        self.assertTrue(any("run.ps1" in p for p in problems))

    def test_a_zip_package_loads_and_a_path_outside_it_is_refused(self):
        z = Path(self.tmp.name) / "t.zip"
        with zipfile.ZipFile(z, "w") as out:
            for path in GOLDBACH.rglob("*"):
                if path.is_file():
                    out.write(path, "goldbach-campaign/" + path.relative_to(GOLDBACH).as_posix())
        manifest, files = template.load(z)
        self.assertEqual(manifest["id"], "goldbach-campaign")
        evil = Path(self.tmp.name) / "evil.zip"
        with zipfile.ZipFile(evil, "w") as out:
            out.writestr("../outside.txt", "x")
            out.writestr("template.json", "{}")
        with self.assertRaisesRegex(OrgError, "outside"):
            template.load(evil)

    def test_export_carries_the_structure_and_nothing_private(self):
        made = template.import_template(self.store, GOLDBACH, answers(Path(self.tmp.name) / "ws"))
        oid = made["org_id"]
        self.store.join("session-uuid-1", oid, "lead")
        api.call(self.store, "research", {"op": "submit", "actor": "session-uuid-1", "title": "private result",
                                          "statement": "our unpublished lemma"})
        out = template.export(self.store, oid, Path(self.tmp.name) / "exported", documents=["工作手册"])
        manifest, files = template.load(out["path"])
        text = json.dumps(manifest, ensure_ascii=False)
        for private in ("session-uuid-1", oid, "our unpublished lemma", str(Path(self.tmp.name)), "carrier",
                        "seat_token", "baseline", "小偶数的哥德巴赫验证"):
            self.assertNotIn(private, text)
        self.assertEqual(manifest["tasks"], [])
        self.assertEqual(manifest["project"]["verifiers"]["lean"]["cwd"], "{lean_project}")
        self.assertEqual(template.validate(manifest, files)[0], [])
        self.store.work("session-uuid-1", "purpose", {"purpose": "data in C:/Users/someone/private", "reason": "t"})
        template.export(self.store, oid, Path(self.tmp.name) / "plain")  # the purpose stays home by default
        with self.assertRaisesRegex(OrgError, "Export stopped"):
            template.export(self.store, oid, Path(self.tmp.name) / "again", keep_purpose=True)
        scrubbed = template.export(self.store, oid, Path(self.tmp.name) / "scrubbed", scrub=True, keep_purpose=True)
        self.assertNotIn("C:/Users", (Path(scrubbed["path"]) / "template.json").read_text(encoding="utf-8"))

    def test_a_copy_for_a_second_clean_user_leaves_the_first_users_data_untouched(self):
        made = template.import_template(self.store, GOLDBACH, answers(Path(self.tmp.name) / "ws-a"))
        package = Path(self.tmp.name) / "shared" / "package.zip"
        template.export(self.store, made["org_id"], package, documents=["项目章程", "工作手册"])
        first_user = tree_digest(self.home)
        os.environ["RELIC_HOME"] = str(Path(self.tmp.name) / "user-b" / "relic")
        second = Store()
        self.assertEqual(second.list_orgs(), [])
        copied = template.import_template(second, package, answers(Path(self.tmp.name) / "ws-b", problem="另一道题"))
        self.assertEqual(tree_digest(self.home), first_user)  # nothing written to the first user
        b_text = (Path(self.tmp.name) / "user-b" / "relic" / "relic.sqlite3").read_bytes()
        self.assertNotIn(made["org_id"].encode(), b_text)
        self.assertNotIn(str(Path(self.tmp.name) / "ws-a").encode(), b_text)
        self.assertEqual(second.get(copied["org_id"])["name"], "另一道题")

    def test_a_copy_keeps_merged_roles_and_who_must_stay_independent(self):
        merged = answers(Path(self.tmp.name) / "ws-a", seats={
            "lead": {"harness": "claude-code", "mode": "session"}, "prover": {"harness": "fake", "model": "m1"},
            "skeptic": {"harness": "fake", "model": "m2"}, "reviewer": {"harness": "fake", "model": "m3"},
            "lean": {"same_as": "lead"}, "recorder": {"same_as": "lead"}})
        made = template.import_template(self.store, GOLDBACH, merged)
        self.assertNotIn("formalizer", self.store.get(made["org_id"])["members"])  # merged into the lead's seat
        package = Path(self.tmp.name) / "copy"
        template.export(self.store, made["org_id"], package)
        manifest, _ = template.load(package)
        roles = {r["key"]: r for r in manifest["roles"]}
        self.assertEqual(sorted(roles), ["lead", "lean", "prover", "recorder", "reviewer", "skeptic"])
        self.assertEqual((roles["lean"]["member"], roles["reviewer"]["independent_of"]),
                         ("formalizer", ["prover", "skeptic"]))
        self.assertEqual((roles["prover"]["mode"], roles["prover"]["harness_hint"]), ("calls", "fake"))
        one_seat = answers(Path(self.tmp.name) / "ws-b", budget={}, seats={
            "lead": {"harness": "claude-code", "mode": "session"}, **{k: {"same_as": "lead"} for k in
                                                                     ("prover", "skeptic", "reviewer", "lean", "recorder")}})
        p = template.preview(package, one_seat)
        self.assertEqual((p["problems"], p["missing"]), ([], []))  # an empty budget is an answer: no extra limit
        self.assertTrue(any("reviewer and prover are held by one seat" in w for w in p["warnings"]), p["warnings"])
        self.assertIn("problem", template.preview(package, dict(one_seat, problem="  "))["missing"])


def cli():
    """scripts/relic_template.py, loaded as a module: what an agent runs in a terminal."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("relic_template_cli", ROOT / "scripts" / "relic_template.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class CommandLine(TemplateBase):
    """The agent's way in: a session that has just installed Relic has no Relic tools, so the whole offline run, the
    correction case and the research tool itself work from the command line."""

    def setUp(self):
        super().setUp()
        self.cli = cli()
        self.ws = Path(self.tmp.name) / "ws"
        self.answers = Path(self.tmp.name) / "answers.json"
        offline = json.loads((GOLDBACH / "examples" / "offline" / "answers.json").read_text(encoding="utf-8"))
        offline["workspace"] = str(self.ws)
        self.answers.write_text(json.dumps(offline, ensure_ascii=False), encoding="utf-8")

    def run_cli(self, *args):
        import contextlib
        import io
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = self.cli.main(list(args))
        return code, out.getvalue() + err.getvalue()

    def imported(self):
        code, text = self.run_cli("import", "goldbach-campaign", "--answers", str(self.answers), "--json")
        self.assertEqual(code, 0, text)
        oid = json.loads(text)["org_id"]
        # Lean here is the stand-in the verifier tests use; the verifier's own rules are what is checked
        fake = [sys.executable, "-X", "utf8", str(ROOT / "tests" / "fake_lean.py"), "{file}"]
        self.run_cli("research", "--org", oid, "project",
                     "verifiers=" + json.dumps({"lean-core": {"kind": "lean", "command": fake, "timeout": 120}}))
        return oid

    def test_the_offline_example_needs_only_the_workspace_filled_in(self):
        example = json.loads((GOLDBACH / "examples" / "offline" / "answers.json").read_text(encoding="utf-8"))
        self.assertEqual(example["statement_lean"], TARGET)
        self.assertEqual(example["budget"], {})  # no limit of its own: an example never blocks every call
        self.assertEqual(template.preview(GOLDBACH, example)["missing"], ["workspace"])
        self.assertEqual(template.preview(GOLDBACH, json.loads(self.answers.read_text(encoding="utf-8")))["missing"], [])

    def test_the_form_explains_each_answer_and_leaves_what_only_you_know_empty(self):
        form = Path(self.tmp.name) / "form.json"
        code, _ = self.run_cli("answers", "goldbach-campaign", "--out", str(form))
        data = json.loads(form.read_text(encoding="utf-8"))
        self.assertEqual((code, data["workspace"], data["statement_lean"], data["budget"]), (0, "", "", {}))
        self.assertIn("完整路径", data["_说明"]["workspace"])
        before = tree_digest(self.home)
        code, text = self.run_cli("preview", "goldbach-campaign", "--answers", str(form))
        self.assertIn("还没填的：workspace", text)
        self.assertEqual(tree_digest(self.home), before)  # preview writes nothing

    def test_preview_speaks_chinese_and_shows_where_each_verifier_runs(self):
        code, text = self.run_cli("preview", "goldbach-campaign", "--answers", str(self.answers))
        self.assertEqual(code, 0)
        self.assertIn("用同一个模型（claude-haiku-5-5）：两者的判断不独立", text)
        self.assertIn("核验器 lean 要在 Lean 工程目录里跑，表里没填：只用 Lean 核心库就用 lean-core", text)
        self.assertNotIn("{lean_project}", text)
        self.assertIn("lean-core：lean {file}（目录 %s）" % self.ws, text)
        inside = dict(json.loads(self.answers.read_text(encoding="utf-8")), workspace=str(ROOT / "my-ws"))
        warnings = template.preview(GOLDBACH, inside)["warnings"]
        self.assertTrue(any("inside Relic's own folder" in w for w in warnings), warnings)

    def test_the_offline_example_and_the_correction_case_replay_with_their_verdicts(self):
        oid = self.imported()
        code, text = self.run_cli("replay", "goldbach-campaign/offline", "--org", oid, "--wait")
        self.assertIn("核验命令还没信任", text)  # nothing runs before the person trusts the command
        code, text = self.run_cli("trust", "--org", oid, "--verifier", "lean-core", "--yes")
        self.assertIn("已信任 lean-core", text)
        code, text = self.run_cli("replay", "goldbach-campaign/offline", "--org", oid, "--wait")
        self.assertEqual(code, 0, text)
        self.assertEqual(text.count("✓ 预期"), 6, text)
        for verdict in ("完整目标通过", "局部通过", "拒绝", "改题"):
            self.assertIn(verdict, text)
        code, text = self.run_cli("replay", "goldbach-campaign/case-n3", "--org", oid, "--wait")
        self.assertEqual(code, 0, text)
        org = self.store.get(oid)
        read = lambda ref: research.read(self.store, org, HUMAN, {"ref": ref})  # noqa: E731
        claim, counter, revision = (line.split(" = ")[1].split("：")[0] for line in text.splitlines()
                                    if line.strip().startswith(("F_claim =", "F_counter =", "F_revision =")))
        self.assertEqual(read(claim)["state"], "refuted")
        self.assertEqual(read(counter)["level"], "counterexample")
        rev = read(revision)
        self.assertEqual((rev["state"], rev["level"]), ("submitted", "none"))
        self.assertEqual(sorted((l["kind"], l["dst"]) for l in rev["links_out"]), [("cites", counter), ("revises", claim)])
        self.assertTrue(all(f["path"] and Path(f["path"]).is_absolute() and not f["missing"]
                            for f in read(counter)["files"]))  # N3.lean, named next to the case file

    def test_the_research_tool_works_as_a_member_and_keeps_its_rules(self):
        oid = self.imported()
        self.run_cli("trust", "--org", oid, "--verifier", "lean-core", "--yes")
        here = os.getcwd()
        os.chdir(GOLDBACH / "examples" / "offline")
        try:
            code, text = self.run_cli("research", "--org", oid, "--as", "prover", "submit", "kind=claim",
                                      "title=我的证明", "statement=goldbach_upto", "files=Proof.lean")
        finally:
            os.chdir(here)
        made = json.loads(text)
        org = self.store.get(oid)
        version = research.read(self.store, org, HUMAN, {"ref": made["ref"]})
        self.assertTrue(Path(version["files"][0]["path"]).is_absolute())
        self.assertEqual(version["source"].get("via"), "command line")
        code, text = self.run_cli("research", "--org", oid, "--as", "reviewer", "verify", "ref=" + made["id"],
                                  "verifier=lean-core", "--wait")
        self.assertEqual((json.loads(text)["verdict"], json.loads(text)["verdict_zh"]), ("target", "完整目标通过"))
        code, text = self.run_cli("research", "--org", oid, "--as", "prover", "review", "ref=" + made["id"],
                                  "verdict=accept", "body=mine")
        self.assertEqual(code, 1)
        self.assertIn("Nobody judges their own result", text)
        with self.assertRaises(SystemExit) as stop:
            self.run_cli("research", "--org", oid, "--as", "nobody", "brief")
        self.assertIn("没有成员 nobody", str(stop.exception))
        code, text = self.run_cli("research", "--org", oid, "graph")
        self.assertIn(made["id"], text)
        code, text = self.run_cli("report", "--org", oid, "--json")  # --json after the command works too
        self.assertTrue(Path(json.loads(text)["report"]).is_file())

    def test_trust_without_yes_and_without_a_terminal_changes_nothing(self):
        oid = self.imported()
        with mock.patch("builtins.input", side_effect=EOFError):
            code, text = self.run_cli("trust", "--org", oid, "--verifier", "lean-core")
        self.assertIn("加 --yes", text)
        proj = research.get_project(self.store, oid)
        self.assertFalse(research_verify.is_trusted(proj["verifiers"]["lean-core"]))


class Report(TemplateBase):
    def test_the_report_names_what_holds_how_errors_were_corrected_and_what_it_cost(self):
        oid = self.store.create("a", "Lab", "x", "lead")["id"]
        self.store.join("b", oid, "prover")
        self.store.join("c", oid, "reviewer")
        call = lambda actor, op, **a: api.call(self.store, "research", dict(a, op=op, actor=actor))  # noqa: E731
        call("b", "submit", title="Over-broad bound", statement="for all N")
        call("c", "submit", kind="counterexample", title="N = 3", statement="4 > 3")
        call("c", "review", ref="F1", verdict="refute", counterexample="F2", body="fails at N = 3")
        call("b", "submit", title="Corrected bound", statement="for all N, 8 log N", revises="F1")
        call("a", "verify", ref="F3", verifier="external", evidence=["https://example.org/ok"], note="confirmed")
        call("a", "adopt", ref="F3", into="project")
        out = research_report.write(self.store, self.store.get(oid))
        text = Path(out["report"]).read_text(encoding="utf-8")
        for expected in ("研究报告", "已验证的成果及其采用", "Corrected bound", "外部平台确认", "纠错链", "F1@1",
                         "被反驳", "reviewer 反驳", "F3@1", "资源（含管理开销）"):
            self.assertIn(expected, text)
        data = json.loads(Path(out["export"]).read_text(encoding="utf-8"))
        self.assertEqual(len(data["items"]), 3)
        self.assertEqual(data["chains"][0]["original"]["ref"], "F1@1")
        self.assertEqual(data["chains"][0]["revisions"][0]["ref"], "F3@1")


if __name__ == "__main__":
    unittest.main()
