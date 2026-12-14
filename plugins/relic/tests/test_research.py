"""Research results: versions, scope and provenance, the graph of how they relate, re-review when something they
build on falls, blind rounds that nobody else reads before the reveal, and the memory a new session starts from."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from relic_core import api, research, research_tool  # noqa: E402
from relic_core.context import render  # noqa: E402
from relic_core.store import HUMAN, OrgError, Store  # noqa: E402

LEAD, PROVER, SKEPTIC, REVIEWER = "s-lead", "s-prover", "s-skeptic", "s-reviewer"
CASE = ROOT / "templates" / "goldbach-campaign" / "examples" / "case-n3" / "case.json"


class ResearchBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.saved = dict(os.environ)
        os.environ["RELIC_HOME"] = str(Path(self.tmp.name) / "relic")
        os.environ["RELIC_LANG"] = "zh-CN"
        os.environ["RELIC_RESEARCH_INLINE"] = "1"
        self.store = Store()
        self.oid = self.store.create(LEAD, "Lab", "prove it", "lead")["id"]
        for actor, name in ((PROVER, "prover"), (SKEPTIC, "skeptic"), (REVIEWER, "reviewer")):
            self.store.join(actor, self.oid, name)

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self.saved)
        self.tmp.cleanup()

    def r(self, actor, op, **args):
        return api.call(self.store, "research", dict(args, op=op, actor=actor))

    def org(self):
        return self.store.get(self.oid)

    def inbox(self, member):
        with self.store.db() as db:
            rows = db.execute("SELECT sender, recipients, body FROM messages WHERE org_id=? ORDER BY id", (self.oid,))
            return [(s, b) for s, r, b in rows if member in json.loads(r)]


class Results(ResearchBase):
    def test_a_result_keeps_its_scope_evidence_files_and_where_it_came_from(self):
        work = Path(self.tmp.name) / "lemma.lean"
        work.write_text("theorem t : True := trivial\n", encoding="utf-8")
        made = self.r(PROVER, "submit", kind="claim", title="Bound for N >= 5", statement="D(N)^2 <= 8 log N",
                      scope="N >= 5", evidence=["by induction"], files=[str(work)])
        self.assertEqual((made["id"], made["ref"], made["state"], made["level"]), ("F1", "F1@1", "submitted", "none"))
        read = self.r(SKEPTIC, "read", ref="F1")
        self.assertEqual((read["scope"], read["evidence"], read["source"]["via"], read["source"]["by"]),
                         ("N >= 5", ["by induction"], "tool", "prover"))
        self.assertEqual(read["files"][0]["sha256"], research.file_digest(work)[0])
        self.assertEqual(self.r(PROVER, "list")["items"][0]["ref"], "F1@1")
        with self.assertRaisesRegex(OrgError, "title"):
            self.r(PROVER, "submit", statement="x")
        with self.assertRaisesRegex(OrgError, "kind"):
            self.r(PROVER, "submit", kind="theorem", title="t", statement="x")

    def test_the_same_text_again_is_marked_a_duplicate(self):
        self.r(PROVER, "submit", title="A", statement="the same  claim", body="proof")
        again = self.r(SKEPTIC, "submit", title="B", statement="the same claim", body="proof")
        self.assertEqual(again["duplicate_of"], ["F1"])
        self.assertIn("already stand", again["note"])

    def test_only_the_owner_or_a_leader_revises_and_the_old_version_is_superseded(self):
        self.r(PROVER, "submit", title="Claim", statement="v1")
        with self.assertRaisesRegex(OrgError, "belongs to prover"):
            self.r(SKEPTIC, "revise", ref="F1", statement="v2", note="mine now")
        with self.assertRaisesRegex(OrgError, "note"):
            self.r(PROVER, "revise", ref="F1", statement="v2")
        out = self.r(PROVER, "revise", ref="F1", statement="v2", note="fixed the constant")
        self.assertEqual((out["ref"], out["previous"]), ("F1@2", "F1@1"))
        read = self.r(SKEPTIC, "read", ref="F1")
        self.assertEqual((read["ref"], read["statement"]), ("F1@2", "v2"))
        self.assertEqual([v["state"] for v in read["versions"]], ["superseded", "submitted"])
        self.assertEqual(self.r(SKEPTIC, "read", ref="F1@1")["statement"], "v1")

    def test_nobody_judges_their_own_result(self):
        self.r(PROVER, "submit", title="Claim", statement="x")
        for verdict in ("accept", "return", "refute"):
            with self.assertRaisesRegex(OrgError, "own result"):
                self.r(PROVER, "review", ref="F1", verdict=verdict, body="looks fine")
        self.r(PROVER, "review", ref="F1", verdict="comment", body="note to self")

    def test_a_refutation_marks_what_builds_on_it_and_tells_their_owners(self):
        self.r(PROVER, "submit", title="Base estimate", statement="for all N >= 1 ...")
        self.r(SKEPTIC, "submit", kind="claim", title="Uses the base", statement="...", depends_on=["F1"])
        self.r(LEAD, "submit", kind="claim", title="Uses the user", statement="...", depends_on=["F2"])
        self.r(REVIEWER, "submit", kind="note", title="Cites the base", statement="...", cites=["F1"])
        self.r(SKEPTIC, "submit", kind="counterexample", title="N = 3", statement="4 > 3")
        self.r(REVIEWER, "review", ref="F1", verdict="refute", counterexample="F5", body="fails at N = 3")
        org = self.org()
        with research.connect(self.store) as db:
            flags = {i: research._item_row(db, self.oid, i)["flags"] for i in ("F2", "F3", "F4")}
        self.assertIn("rereview", flags["F2"])
        self.assertIn("rereview", flags["F3"])  # transitively
        self.assertIn("cited_invalid", flags["F4"])
        self.assertEqual(self.r(PROVER, "read", ref="F1")["state"], "refuted")
        kinds = {(l["src"], l["kind"]) for l in self.r(PROVER, "read", ref="F1")["links_in"]}
        self.assertIn(("F5@1", "refutes"), kinds)
        self.assertTrue(any(src.startswith("O") and kind == "refutes" for src, kind in kinds))
        self.assertTrue(any("refuted F1@1" in b for s, b in self.inbox("prover")))
        self.assertTrue(any("F2" in b and "re-review" in b for s, b in self.inbox("skeptic")))
        self.assertTrue(org)

    def test_a_returned_result_is_revised_and_the_revision_clears_its_doubt(self):
        self.r(PROVER, "submit", title="Claim", statement="x")
        self.r(REVIEWER, "review", ref="F1", verdict="return", body="the constant is wrong")
        self.assertEqual(self.r(PROVER, "read", ref="F1")["state"], "returned")
        self.assertTrue(any("returned F1@1" in b for s, b in self.inbox("prover")))
        self.r(PROVER, "revise", ref="F1", statement="x'", note="constant fixed")
        self.r(REVIEWER, "review", ref="F1", verdict="accept", body="checked line by line")
        self.assertEqual(self.r(PROVER, "read", ref="F1")["state"], "accepted")

    def test_adoption_records_use_and_refuses_what_was_refuted(self):
        self.r(PROVER, "submit", title="Claim", statement="x")
        with self.assertRaisesRegex(OrgError, "leader adopts"):
            self.r(SKEPTIC, "adopt", ref="F1", into="project")
        out = self.r(LEAD, "adopt", ref="F1", into="project", note="use in the main line")
        self.assertIn("not verified yet", out["note"])
        self.r(SKEPTIC, "submit", title="Other", statement="y")
        self.r(PROVER, "review", ref="F2", verdict="refute", body="wrong")
        with self.assertRaisesRegex(OrgError, "refuted"):
            self.r(LEAD, "adopt", ref="F2", into="project")

    def test_links_are_drawn_from_ones_own_results_and_retracted_without_losing_history(self):
        self.r(PROVER, "submit", title="A", statement="a")
        self.r(SKEPTIC, "submit", title="B", statement="b")
        with self.assertRaisesRegex(OrgError, "your own"):
            self.r(SKEPTIC, "link", ref="F1", to="F2", kind="depends_on")
        self.r(PROVER, "link", ref="F1", to="F2", kind="depends_on", note="uses B")
        with self.assertRaisesRegex(OrgError, "refutes comes from a review"):
            self.r(PROVER, "link", ref="F1", to="F2", kind="refutes")
        self.r(PROVER, "link", ref="F1", to="F2", kind="depends_on", retract=True)
        g = self.r(PROVER, "graph")
        self.assertTrue(any(e["kind"] == "depends_on" and e["retracted_at"] for e in g["edges"]))
        self.assertIn("(retracted)", g["text"])



class BlindRounds(ResearchBase):
    def test_sealed_answers_stay_with_their_author_until_everyone_has_submitted(self):
        with self.assertRaisesRegex(OrgError, "leader"):
            self.r(PROVER, "round", action="open", members=["prover", "skeptic"])
        opened = self.r(LEAD, "round", action="open", members=["prover", "skeptic"], title="Key lemma",
                        task="bound D(N)")
        self.assertEqual(opened["round"], "B1")
        mine = self.r(PROVER, "submit", title="Prover's answer", statement="D(N)^2 <= 8 log N")
        self.assertTrue(mine["sealed"])
        for actor in (SKEPTIC, REVIEWER, LEAD):
            with self.assertRaisesRegex(OrgError, "sealed"):
                self.r(actor, "read", ref="F1")
            self.assertEqual(self.r(actor, "list")["items"], [])
            self.assertEqual(self.r(actor, "list")["sealed_hidden"], 1)
            self.assertNotIn("Prover's answer", self.r(actor, "graph")["text"])
            self.assertNotIn("Prover's answer", self.r(actor, "brief")["text"])
        self.assertEqual(self.r(PROVER, "read", ref="F1")["statement"], "D(N)^2 <= 8 log N")
        self.assertEqual(research.read(self.store, self.org(), HUMAN, {"ref": "F1"})["statement"],
                         "D(N)^2 <= 8 log N")  # the person reads everything in the App
        progress = self.r(LEAD, "round", action="list")["rounds"][0]["submitted"]
        self.assertEqual(progress, ["prover"])  # who, never what
        self.r(SKEPTIC, "submit", title="Skeptic's answer", statement="fails at N = 3")
        self.assertEqual(self.r(REVIEWER, "read", ref="F1")["statement"], "D(N)^2 <= 8 log N")  # revealed
        self.assertTrue(any("is revealed" in b for s, b in self.inbox("prover")))

    def test_reviews_in_a_review_round_count_only_once_revealed(self):
        self.r(PROVER, "submit", title="Claim", statement="x")
        self.r(LEAD, "round", action="open", kind="review", members=["skeptic", "reviewer"], targets=["F1"],
               reveal="leader")
        out = self.r(SKEPTIC, "review", ref="F1", verdict="refute", body="fails at 3")
        self.assertTrue(out["sealed"])
        self.assertEqual(self.r(PROVER, "read", ref="F1")["state"], "submitted")  # nothing leaks before the reveal
        self.assertEqual([r for r in self.r(REVIEWER, "read", ref="F1")["reviews"]], [])
        self.r(REVIEWER, "review", ref="F1", verdict="accept", body="looks right")
        self.assertEqual(self.r(PROVER, "read", ref="F1")["state"], "submitted")  # reveal is the leader's here
        self.r(LEAD, "round", action="reveal", round="B1")
        read = self.r(PROVER, "read", ref="F1")
        self.assertEqual({r["verdict"] for r in read["reviews"]}, {"refute", "accept"})
        self.assertEqual(read["state"], "refuted")  # the refute came first; a later accept never revives it
        self.assertTrue(any("Review round B1" in b for s, b in self.inbox("skeptic")))

    def test_project_access_limits_who_reads(self):
        self.r(LEAD, "project", project="secret", access={"read": ["lead", "prover"], "write": ["prover"]})
        self.r(PROVER, "submit", project="secret", title="Hidden", statement="x")
        with self.assertRaisesRegex(OrgError, "does not share it"):
            self.r(SKEPTIC, "read", ref="F1")
        with self.assertRaisesRegex(OrgError, "access list"):
            self.r(SKEPTIC, "submit", project="secret", title="t", statement="y")
        self.assertEqual(self.r(LEAD, "read", ref="F1")["title"], "Hidden")


class Memory(ResearchBase):
    def test_a_new_session_starts_from_what_holds_what_failed_and_what_waits(self):
        self.r(LEAD, "project", title="Toy", problem="Goldbach below 60", statement_text="every even n in [4, 60]",
               rules="one lemma per call")
        self.r(PROVER, "submit", title="Base", statement="for all N")
        self.r(SKEPTIC, "submit", kind="failure", title="Three-layer constants", statement="optimising the three "
               "layer constants cannot reach the threshold")
        self.r(SKEPTIC, "submit", kind="gap", title="Directed deviation", statement="needs a directed bias")
        self.r(REVIEWER, "review", ref="F1", verdict="refute", body="fails at N = 3")
        brief = self.r(PROVER, "brief")
        text = brief["text"]
        for expected in ("Goldbach below 60", "every even n in [4, 60]", "one lemma per call",
                         "Refuted or withdrawn", "fails at N = 3", "Failed approaches", "Three-layer constants",
                         "Open gaps", "Directed deviation"):
            self.assertIn(expected, text)
        self.assertEqual(brief["counts"]["refuted"], 1)
        context = render(self.store, self.org(), "prover")
        self.assertIn("Research: 3 results here", context)
        self.assertIn("research op=brief", context)

    def test_help_and_unknown_ops(self):
        self.assertIn("blind rounds", self.r(PROVER, "help")["text"])
        with self.assertRaisesRegex(OrgError, "research ops"):
            self.r(PROVER, "explode")
        self.assertIn("research", api.KNOWN)


class CorrectionCase(ResearchBase):
    """The desensitized case shipped with the Goldbach template: an over-broad auxiliary estimate, refuted at N = 3, and
    the revision that answers it, which stays unverified until someone checks it."""

    def test_the_revision_traces_back_to_the_counterexample_and_the_original(self):
        case = json.loads(CASE.read_text(encoding="utf-8"))
        actors = {"prover": PROVER, "skeptic": SKEPTIC, "reviewer": REVIEWER}
        names = {}

        def fill(value):
            if isinstance(value, str):
                for key, ref in names.items():
                    value = value.replace("{%s}" % key, ref)
                return value
            if isinstance(value, list):
                return [fill(v) for v in value]
            return value

        for step in case["steps"]:
            if step["op"] == "verify":
                continue  # the check itself runs where Lean is (scripts/relic_template.py replay; tests: CommandLine)
            args = {k: fill(v) for k, v in step["args"].items() if k != "files"}
            out = self.r(actors[step["member"]], step["op"], **args)
            if step.get("as"):
                names[step["as"]] = out["id"]
        original, counter, revision = names["F_claim"], names["F_counter"], names["F_revision"]
        rev = self.r(SKEPTIC, "read", ref=revision)
        self.assertEqual((rev["state"], rev["level"]), ("submitted", "none"))  # pending verification
        out_links = {(l["kind"], l["dst"]) for l in rev["links_out"]}
        self.assertIn(("revises", original + "@1"), out_links)
        self.assertIn(("cites", counter + "@1"), out_links)
        orig = self.r(SKEPTIC, "read", ref=original)
        self.assertEqual(orig["state"], "refuted")
        refuting = [l for l in orig["links_in"] if l["kind"] == "refutes"]
        self.assertIn(counter + "@1", {l["src"] for l in refuting})
        review = next(r for r in orig["reviews"] if r["verdict"] == "refute")
        self.assertIn("N = 3", review["body"])
        self.assertIn(counter + "@1", review["evidence"])
        revisions = {l["src"] for l in orig["links_in"] if l["kind"] == "revises"}
        self.assertEqual(revisions, {revision})


if __name__ == "__main__":
    unittest.main()
