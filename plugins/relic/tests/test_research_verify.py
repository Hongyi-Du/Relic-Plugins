"""Verifiers: a check Relic runs itself, with the frozen statement, the files' digests, the command and the axioms on
record. A proof with a placeholder, an axiom it may not use or a changed statement never passes, a verifier's command
runs only after the person trusted it, and a result's level only rises."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from relic_core import api, research, research_verify  # noqa: E402
from relic_core.research_verify import parse_axioms, scan, strip_lean  # noqa: E402
from relic_core.store import HUMAN, OrgError, Store  # noqa: E402

LEAD, PROVER, REVIEWER = "s-lead", "s-prover", "s-reviewer"
OFFLINE = ROOT / "templates" / "goldbach-campaign" / "examples" / "offline"
FAKE_LEAN = [sys.executable, "-X", "utf8", str(Path(__file__).resolve().parent / "fake_lean.py"), "{file}"]
TARGET = (OFFLINE / "target.lean").read_text(encoding="utf-8")


class Scanning(unittest.TestCase):
    def test_words_in_comments_and_strings_are_not_code(self):
        text = '-- sorry here is a comment\n/- sorry /- nested sorry -/ still -/\ndef s := "sorry"\ntheorem t : True := trivial\n'
        self.assertEqual(scan(text)["unresolved"], [])
        self.assertEqual(len(strip_lean(text)), len(text))
        found = scan("theorem t : 1 = 1 := by\n  sorry\n")["unresolved"]
        self.assertEqual([(u["what"], u["line"]) for u in found], [("sorry", 2)])

    def test_placeholders_axioms_and_escapes_are_found(self):
        text = ("axiom cheat : False\ntheorem a : True := by admit\ntheorem b : 2 = 2 := by native_decide\n"
                "set_option debug.skipKernelTC true\n#exit\nunsafe def x : Nat := 1\n")
        whats = {u["what"] for u in scan(text)["unresolved"]}
        self.assertTrue({"axiom cheat", "admit", "native_decide", "debug.skipKernelTC", "#exit", "unsafe"} <= whats)

    def test_declarations_carry_their_namespace(self):
        text = "namespace A\nnamespace B\ntheorem inner : True := trivial\nend B\ntheorem outer : True := trivial\nend A\n"
        self.assertEqual([d["name"] for d in scan(text)["declarations"]], ["A.B.inner", "A.outer"])

    def test_the_target_statement_and_its_definitions_are_compared_word_for_word(self):
        good = scan((OFFLINE / "Proof.lean").read_text(encoding="utf-8"), TARGET)["target"]
        self.assertTrue(good["found"] and good["matches"], good)
        changed = scan((OFFLINE / "ProofChanged.lean").read_text(encoding="utf-8"), TARGET)["target"]
        self.assertTrue(changed["found"] and not changed["matches"])
        redefined = scan((OFFLINE / "ProofRedefined.lean").read_text(encoding="utf-8"), TARGET)["target"]
        self.assertEqual(redefined["changed_definitions"], ["isPrime"])
        self.assertFalse(redefined["matches"])
        spaced = (OFFLINE / "Proof.lean").read_text(encoding="utf-8").replace("checkUpTo 60 = true :=",
                                                                              "checkUpTo  60  =  true\n  :=")
        self.assertTrue(scan(spaced, TARGET)["target"]["matches"])  # spacing is not a change

    def test_axioms_as_lean_prints_them(self):
        out = ("'A.x' depends on axioms: [propext, Classical.choice, Quot.sound]\n"
               "'A.y' does not depend on any axioms\n'A.z' depends on axioms: [sorryAx]\n")
        self.assertEqual(parse_axioms(out), {"A.x": ["propext", "Classical.choice", "Quot.sound"], "A.y": [],
                                             "A.z": ["sorryAx"]})


class Checks(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.saved = dict(os.environ)
        os.environ["RELIC_HOME"] = str(Path(self.tmp.name) / "relic")
        os.environ["RELIC_LANG"] = "zh-CN"
        os.environ["RELIC_RESEARCH_INLINE"] = "1"
        self.store = Store()
        self.oid = self.store.create(LEAD, "Lab", "prove it", "lead")["id"]
        self.store.join(PROVER, self.oid, "prover")
        self.store.join(REVIEWER, self.oid, "reviewer")
        self.files = Path(self.tmp.name) / "files"
        shutil.copytree(OFFLINE, self.files)
        self.r(LEAD, "project", statement_lean=TARGET, statement_text="every even n in [4, 60]",
               verifiers={"lean": {"kind": "lean", "command": FAKE_LEAN, "cwd": str(self.files), "timeout": 60}})

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self.saved)
        self.tmp.cleanup()

    def r(self, actor, op, **args):
        return api.call(self.store, "research", dict(args, op=op, actor=actor))

    def trust(self):
        research_verify.trust(self.store, self.oid, "main", "lean", by=HUMAN)

    def submit(self, name, kind="claim"):
        return self.r(PROVER, "submit", kind=kind, title=name, statement=name, files=[str(self.files / name)])["id"]

    def test_a_command_runs_only_after_the_person_trusted_it(self):
        fid = self.submit("Proof.lean")
        waiting = self.r(PROVER, "verify", ref=fid)
        self.assertEqual(waiting["status"], "untrusted")
        with self.assertRaisesRegex(OrgError, "Only the person"):
            research_verify.trust(self.store, self.oid, "main", "lean", by="lead")
        result = research_verify.trust(self.store, self.oid, "main", "lean", by=HUMAN)
        self.assertEqual(result["checks_started"], 1)  # the waiting check ran once trusted
        check = research_verify.checks(self.store, self.oid)[0]
        self.assertEqual((check["status"], check["verdict"], check["level"]), ("done", "target", "target"))
        self.r(LEAD, "project", verifiers={"lean": {"kind": "lean", "command": FAKE_LEAN + ["--changed"],
                                                    "cwd": str(self.files)}})
        self.assertEqual(self.r(PROVER, "verify", ref=fid)["status"], "untrusted")  # a changed command: asked again
        shown = self.r(PROVER, "project")["settings"]["verifiers"]["lean"]
        self.assertFalse(shown["trusted"])

    def test_verdicts_for_good_broken_and_changed_proofs(self):
        self.trust()
        expected = {"Proof.lean": ("target", "target"), "Lemma.lean": ("partial", "partial"),
                    "ProofSorry.lean": ("rejected", None), "ProofAxiom.lean": ("rejected", None),
                    "ProofChanged.lean": ("statement_changed", None), "ProofRedefined.lean": ("statement_changed", None)}
        for name, (verdict, level) in expected.items():
            fid = self.submit(name)
            self.r(PROVER, "verify", ref=fid)
            check = research_verify.checks(self.store, self.oid, fid)[0]
            self.assertEqual((check["verdict"], check["level"]), (verdict, level), name)
            read = self.r(REVIEWER, "read", ref=fid)
            self.assertEqual(read["level"], level or "none", name)
            record = check["record"]
            self.assertEqual(record["files"][0]["sha256"], research.file_digest(self.files / name)[0])
            self.assertEqual(record["statement_digest"], research.digest(TARGET))
            self.assertIn("{file}", " ".join(FAKE_LEAN))
            self.assertNotIn("{file}", " ".join(record["command"]))
        sorry = research_verify.checks(self.store, self.oid, "F3")[0]["record"]
        self.assertTrue(any("sorry" in u["what"] for u in sorry["unresolved"]))
        self.assertTrue(any("sorryAx" in u["what"] for u in sorry["unresolved"]))
        axiom = research_verify.checks(self.store, self.oid, "F4")[0]["record"]
        self.assertTrue(any("trust_me" in u["what"] for u in axiom["unresolved"]))

    def test_a_file_that_does_not_compile_fails_and_a_level_never_falls(self):
        self.trust()
        fid = self.submit("Proof.lean")
        self.r(PROVER, "verify", ref=fid)
        broken = self.files / "Broken.lean"
        broken.write_text((self.files / "Proof.lean").read_text(encoding="utf-8") + "\nFAILS_TO_COMPILE\n",
                          encoding="utf-8")
        self.r(PROVER, "verify", ref=fid, files=[str(broken)])
        self.assertEqual(research_verify.checks(self.store, self.oid, fid)[0]["verdict"], "failed")
        self.assertEqual(self.r(REVIEWER, "read", ref=fid)["level"], "target")

    def test_a_counterexample_and_an_external_confirmation(self):
        self.trust()
        fid = self.submit("Lemma.lean", kind="counterexample")
        self.r(PROVER, "verify", ref=fid)
        self.assertEqual(self.r(REVIEWER, "read", ref=fid)["level"], "counterexample")
        other = self.submit("Proof.lean")
        with self.assertRaisesRegex(OrgError, "leader or the person"):
            self.r(PROVER, "verify", ref=other, verifier="external", evidence=["https://example.org/accepted"],
                   note="the platform accepted it")
        with self.assertRaisesRegex(OrgError, "evidence"):
            self.r(LEAD, "verify", ref=other, verifier="external")
        self.r(LEAD, "verify", ref=other, verifier="external", evidence=["https://example.org/accepted"],
               note="the platform accepted it")
        read = self.r(REVIEWER, "read", ref=other)
        self.assertEqual(read["level"], "external")
        self.assertTrue(any(l["kind"] == "verifies" for l in read["links_in"]))

    def test_a_sealed_result_waits_for_the_reveal(self):
        self.trust()
        self.r(LEAD, "round", action="open", members=["prover", "reviewer"])
        fid = self.submit("Proof.lean")
        with self.assertRaisesRegex(OrgError, "sealed"):
            self.r(PROVER, "verify", ref=fid)

    def test_a_check_finds_its_tool_and_lowers_its_priority_while_the_person_is_here(self):
        proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(5)"])
        try:
            self.assertIn(proc.pid, research_verify.process_tree(proc.pid))
            governor = research_verify.Governor(proc.pid, every=0.2, presence=lambda: {"at_computer": True})
            governor.start()
            import time
            time.sleep(0.6)
            governor.stop()
            self.assertEqual(governor.modes[0]["mode"], "limited")
            self.assertIn(proc.pid, governor.modes[0]["pids"])
            away = research_verify.Governor(proc.pid, every=0.2, presence=lambda: {"at_computer": False})
            away.start()
            time.sleep(0.6)
            away.stop()
            self.assertEqual(away.modes[0]["mode"], "full")
        finally:
            proc.kill()


@unittest.skipUnless(os.environ.get("RESEARCH_TEST_LEAN"), "real Lean: set RESEARCH_TEST_LEAN to a lean executable")
class RealLean(Checks):
    """The same verdicts with real Lean 4 (the offline example needs Lean's core library only)."""

    def setUp(self):
        super().setUp()
        self.r(LEAD, "project", verifiers={"lean": {"kind": "lean", "command": [os.environ["RESEARCH_TEST_LEAN"], "{file}"],
                                                    "cwd": str(self.files), "timeout": 600}})

    def test_a_command_runs_only_after_the_person_trusted_it(self):
        pass  # covered above; real Lean adds nothing to it

    def test_a_check_finds_its_tool_and_lowers_its_priority_while_the_person_is_here(self):
        pass

    def test_a_file_that_does_not_compile_fails_and_a_level_never_falls(self):
        pass


if __name__ == "__main__":
    unittest.main()
