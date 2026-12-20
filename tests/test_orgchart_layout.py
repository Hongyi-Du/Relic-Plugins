"""The organization chart's layout (scripts/orgchart_layout.py) and the fixture both native clients are tested against."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import orgchart_layout as L


def org(id_, parent="", **more):
    return dict({"id": id_, "parent": parent, "status": "active", "kind": "formal", "cabinet": False}, **more)


class ChartLayout(unittest.TestCase):
    def test_the_fixture_is_what_the_reference_computes(self):
        # Windows and macOS are tested against this file: it must be regenerated whenever the layout changes.
        self.assertEqual(L.FIXTURE.read_text(encoding="utf-8"), L.text(),
                         "native/fixtures/orgchart-layout.json is stale: run python -X utf8 scripts/orgchart_layout.py")

    def test_the_persons_tree_fits_one_screen_with_hanging_groups(self):
        person = dict((c[0], c[1]) for c in L.cases())["person-150"]
        for width, height in ((1667, 814), (1400, 750)):
            result = L.layout(person, width, height)
            self.assertEqual(result["k"], 1)  # departments side by side, their groups hanging under them
            self.assertLess(result["w"], 2 * result["h"])
            self.assertGreaterEqual(L.first_view(L.bounds(result), width, height)["scale"], L.READABLE)
        # Before 2026-12-14 the same tree was a strip of 11 columns (about 45% on this screen with the old cards); with
        # these cards the strip would still be smaller than what the layout chooses.
        classic = L.arrange([L.block(root, 99) for root in L.forest(person)[0]], 10 ** 9)
        strip = min((1667 - L.FIT_MARGIN) / classic["w"], (814 - L.FIT_MARGIN) / classic["h"])
        chosen = L.first_view(L.bounds(L.layout(person, 1667, 814)), 1667, 814)["scale"]
        self.assertGreater(chosen, strip + 0.15)

    def test_a_tree_that_fits_at_full_size_keeps_the_usual_chart(self):
        result = L.layout([org("a"), org("b", "a"), org("c", "a"), org("d", "b")], 1400, 750)
        cards = {c["id"]: c for c in result["cards"]}
        self.assertEqual(result["k"], 2)
        self.assertEqual(cards["b"]["y"], cards["c"]["y"])  # siblings side by side
        self.assertEqual(cards["a"]["x"], (cards["b"]["x"] + cards["c"]["x"]) / 2)

    def test_a_chart_too_big_for_the_window_keeps_its_width_and_grows_downwards(self):
        tree = [org("top")] + [org("t%02d" % i, "top") for i in range(9)] + [org("t00x", "t00")]
        result = L.layout(tree, 900, 600)
        view = L.first_view(L.bounds(result), 900, 600)
        self.assertGreaterEqual(view["scale"], L.READABLE)
        self.assertGreater(result["h"] * view["scale"], 600)  # it continues below the window
        self.assertAlmostEqual(view["y"], L.TOP - L.bounds(result)[1] * view["scale"])  # and starts at the top
        self.assertLessEqual(result["w"] * view["scale"], 900)

    def test_every_organization_is_drawn_once_with_cycles_and_missing_parents(self):
        orgs = [org("x", "y"), org("y", "x"), org("orphan", "gone"), org("self", "self"), org("sub", "orphan", kind="subgroup"),
                org("cab", "orphan", cabinet=True), org("plain", "orphan"), org("shut", "orphan", status="closed")]
        result = L.layout(orgs, 1400, 750)
        self.assertEqual(sorted(c["id"] for c in result["cards"]), sorted(o["id"] for o in orgs))
        under = [c["id"] for c in result["cards"] if result["parents"].get(c["id"]) == "orphan"]
        self.assertEqual(under, ["cab", "plain", "shut", "sub"])  # secretariat first, closed after active, subgroups last
        self.assertTrue(any(line["ended"] for line in result["lines"]))

    def test_hanging_children_join_a_spine_under_the_badge(self):
        orgs = [org("p")] + [org("k%d" % i, "p") for i in range(3)]
        hanging = L.block(L.forest(orgs)[0][0], 0)
        kids = [c for c in hanging["cards"] if c[0]["org"]["id"] != "p"]
        self.assertEqual([x for _, x, _ in kids], [L.INDENT] * 3)
        for line, (_, _, y) in zip(hanging["lines"], kids):
            self.assertEqual(line["points"][-1], (L.INDENT, y + L.TICK_Y))
            self.assertEqual(line["points"][0][0], L.SPINE)


if __name__ == "__main__":
    unittest.main()
