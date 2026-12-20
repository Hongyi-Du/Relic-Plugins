"""The organization chart's layout, as both native clients compute it, and the fixture they are tested against.

The person asked on 2026-12-14 for a chart that fits on one screen ("尽量塞到一个屏幕里面"), and when it cannot,
grows downwards rather than into a long strip ("如果不行的话，你让竖直方向多往下伸一点"), with narrower and taller cards.
Until then every organization without children took its own column, so 16 organizations made a strip about 2,900
points wide that fitted the window at about 45%.

The layout:

- Cards are CARD_W x CARD_H. Organizations are ordered as before: secretariats (cabinets) first, subgroups after
  formal organizations, closed and dissolved ones after active ones, otherwise in the server's order.
- An organization at depth < k lays its children out side by side under it, centred between the first and the last
  child, joined by elbow lines (the usual org chart). One at depth >= k hangs its children in a column under its left
  edge, indented by INDENT, joined to a spine under its badge.
- The top-level trees go in rows, wrapped at a width limit.
- Among every k (from the usual chart down to all hanging) and every number of rows, the client takes the layout that
  fits its viewport at the largest scale (at most 100%; ties: the more usual chart, then fewer rows). When none fits at
  READABLE or more, it takes the shortest layout whose width fits at READABLE, and the first view fits the width and
  starts at the top: the chart continues downwards.

Windows (Relic.Core OrganizationLayout) and macOS (RelicCore OrganizationLayout) must compute exactly what this file
computes. native/fixtures/orgchart-layout.json holds cases with the expected cards, lines, sizes and first views;
regenerate it after changing anything here, and change both clients with it:

    python -X utf8 scripts/orgchart_layout.py
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "native" / "fixtures" / "orgchart-layout.json"

CARD_W, CARD_H = 176, 124
GAP_X, GAP_Y = 24, 40          # side by side: between sibling trees; from a card to its children's row
HANG_TOP, HANG_GAP = 16, 12    # hanging: from a card to its first child; between hanging children
INDENT, SPINE, TICK_Y = 36, 23, 21  # hanging children's left edge; the spine's x under the badge; a tick's y in a card
ROOT_GAP_X, ROOT_GAP_Y = 48, 48     # between top-level trees in a row; between rows
PAD = 24                        # around the whole chart
FIT_MARGIN, TOP = 56, 28        # the viewport keeps 28 on each side; a chart taller than it starts 28 from the top
READABLE, MIN_SCALE, MAX_SCALE = 0.75, 0.15, 1.0
NEAR = 0.9                      # scales within 10% of the best count as equally readable: the narrower one wins
BULGE = 40                      # links between organizations sharing a member may bend this far right of the cards


def rank(org):
    return ((0 if org.get("cabinet") else 4) + (2 if org.get("kind") == "subgroup" else 0)
            + (0 if org.get("status") == "active" else 1))


def ended(org):
    return org.get("status") != "active"


def forest(orgs):
    """The trees: every organization exactly once, at its depth, children in rank order. A parent that is missing
    (filtered out, or another organization's own id) makes a top-level tree; a cycle is entered where the sweep meets it."""
    ranked = [orgs[i] for i in sorted(range(len(orgs)), key=lambda i: (rank(orgs[i]), i))]
    ids = {o["id"] for o in ranked}
    children = {}
    for org in ranked:
        parent = org.get("parent") or ""
        children.setdefault(parent if parent != org["id"] and parent in ids else "", []).append(org)
    seen, order = set(), []

    def walk(org, depth):
        if org["id"] in seen:
            return None
        seen.add(org["id"])
        node = {"org": org, "depth": depth, "kids": []}
        order.append(node)
        for child in children.get(org["id"], []):
            kid = walk(child, depth + 1)
            if kid:
                node["kids"].append(kid)
        return node

    roots = [node for node in (walk(org, 0) for org in children.get("", []) + ranked) if node]
    return roots, order


def _moved(line, dx, dy):
    return {"points": [(x + dx, y + dy) for x, y in line["points"]], "ended": line["ended"]}


def block(node, k):
    """A tree laid out from (0, 0): its width and height, the x of its own card, its cards and its lines."""
    kids = node["kids"]
    if not kids:
        return {"w": CARD_W, "h": CARD_H, "x": 0.0, "cards": [(node, 0.0, 0.0)], "lines": []}
    subs = [block(kid, k) for kid in kids]
    cards, lines = [None], []
    if node["depth"] >= k:  # hanging: a column under the card's left edge
        y, prev, width = CARD_H + HANG_TOP, float(CARD_H), float(CARD_W)
        for kid, sub in zip(kids, subs):
            cards += [(n, INDENT + x, y + yy) for n, x, yy in sub["cards"]]
            lines += [_moved(line, INDENT, y) for line in sub["lines"]]
            tick = y + TICK_Y
            lines.append({"points": [(SPINE, prev), (SPINE, tick), (INDENT + sub["x"], tick)], "ended": ended(kid["org"])})
            prev, width, y = tick, max(width, INDENT + sub["w"]), y + sub["h"] + HANG_GAP
        cards[0] = (node, 0.0, 0.0)
        return {"w": width, "h": y - HANG_GAP, "x": 0.0, "cards": cards, "lines": lines}
    top, x, placed = CARD_H + GAP_Y, 0.0, []
    for sub in subs:
        placed.append((x, sub))
        x += sub["w"] + GAP_X
    first, last = placed[0][0] + placed[0][1]["x"], placed[-1][0] + placed[-1][1]["x"]
    px = (first + last) / 2
    for kid, (bx, sub) in zip(kids, placed):
        cards += [(n, bx + ix, top + iy) for n, ix, iy in sub["cards"]]
        lines += [_moved(line, bx, top) for line in sub["lines"]]
    mid, pcx = CARD_H + GAP_Y / 2, px + CARD_W / 2
    for kid, (bx, sub) in zip(kids, placed):
        cx = bx + sub["x"] + CARD_W / 2
        lines.append({"points": [(pcx, float(CARD_H)), (pcx, mid), (cx, mid), (cx, float(top))], "ended": ended(kid["org"])})
    cards[0] = (node, px, 0.0)
    return {"w": max(px + CARD_W, x - GAP_X), "h": top + max(sub["h"] for _, sub in placed), "x": px,
            "cards": cards, "lines": lines}


def arrange(blocks, limit):
    """The top-level trees in rows no wider than limit (a tree wider than it gets a row of its own)."""
    rows, row, used = [], [], 0.0
    for b in blocks:
        need = b["w"] + (ROOT_GAP_X if row else 0)
        if row and used + need > limit:
            rows.append(row)
            row, used, need = [], 0.0, b["w"]
        row.append(b)
        used += need
    if row:
        rows.append(row)
    cards, lines, y, width = [], [], float(PAD), 0.0
    for row in rows:
        x = float(PAD)
        for b in row:
            cards += [(n, x + ix, y + iy) for n, ix, iy in b["cards"]]
            lines += [_moved(line, x, y) for line in b["lines"]]
            x += b["w"] + ROOT_GAP_X
        width = max(width, x - ROOT_GAP_X - PAD)
        y += max(b["h"] for b in row) + ROOT_GAP_Y
    if not rows:
        return {"w": float(CARD_W + 2 * PAD), "h": float(CARD_H + 2 * PAD), "rows": 0, "cards": [], "lines": []}
    return {"w": width + 2 * PAD, "h": y - ROOT_GAP_Y + PAD, "rows": len(rows), "cards": cards, "lines": lines}


def choose(candidates):
    """Which candidate to draw. Candidates come in a fixed order (k from the usual chart down to all hanging, then rows
    from one up); every rule keeps the first of equals, so the clients' loops pick the same one.

    1. Some fit at 100%: the most usual chart among them (largest k), then the fewest rows.
    2. Else, the best fits at READABLE or more: among those within NEAR of the best scale, the narrowest (the person
       prefers a narrower, taller chart to a slightly larger one), then the largest k, then the fewest rows.
    3. Else: the shortest whose width fits at READABLE (it is shown from the top and continues downwards); without
       one, the one whose width fits best."""
    def first(pool, better):
        chosen = None
        for c in pool:
            if chosen is None or better(c, chosen):
                chosen = c
        return chosen
    full = [c for c in candidates if c["fit"] >= MAX_SCALE]
    if full:
        return first(full, lambda c, b: c["k"] > b["k"] or (c["k"] == b["k"] and c["placed"]["rows"] < b["placed"]["rows"]))
    top = max(c["fit"] for c in candidates)
    if top >= READABLE:
        floor = max(READABLE, top * NEAR)
        pool = [c for c in candidates if c["fit"] >= floor]
        return first(pool, lambda c, b: (c["placed"]["w"], -c["k"], c["placed"]["rows"]) < (b["placed"]["w"], -b["k"], b["placed"]["rows"]))
    wide = [c for c in candidates if c["width_fit"] >= READABLE]
    if wide:
        return first(wide, lambda c, b: (c["placed"]["h"], -c["k"], c["placed"]["rows"]) < (b["placed"]["h"], -b["k"], b["placed"]["rows"]))
    return first(candidates, lambda c, b: (c["width_fit"], -c["placed"]["h"]) > (b["width_fit"], -b["placed"]["h"]))


def layout(orgs, viewport_w, viewport_h):
    """The layout a client draws in a viewport of this size (points): see the module docstring for the choice."""
    roots, order = forest(orgs)
    deepest = max((node["depth"] for node in order), default=0)
    room_w, room_h = max(1.0, viewport_w - FIT_MARGIN), max(1.0, viewport_h - FIT_MARGIN)
    candidates = []
    for k in range(deepest, -1, -1):
        blocks = [block(root, k) for root in roots]
        total = sum(b["w"] for b in blocks) + ROOT_GAP_X * max(0, len(blocks) - 1)
        widest = max([b["w"] for b in blocks] or [CARD_W])
        rows_seen = set()
        for rows in range(1, max(1, len(blocks)) + 1):
            placed = arrange(blocks, max(widest, total / rows))
            if placed["rows"] in rows_seen:
                continue
            rows_seen.add(placed["rows"])
            candidates.append({"k": k, "placed": placed, "fit": min(MAX_SCALE, room_w / placed["w"], room_h / placed["h"]),
                               "width_fit": min(MAX_SCALE, room_w / placed["w"])})
    best = choose(candidates)
    placed = best["placed"]
    parents = {}
    for node in order:
        for kid in node["kids"]:
            parents[kid["org"]["id"]] = node["org"]["id"]
    return {"k": best["k"], "rows": placed["rows"], "w": placed["w"], "h": placed["h"],
            "cards": [{"id": n["org"]["id"], "x": x, "y": y, "depth": n["depth"]} for n, x, y in placed["cards"]],
            "lines": placed["lines"], "parents": parents}


def bounds(result, focus="", links=False):
    """The cards of focus and everything under it (all cards without focus), widened for links bending right."""
    cards = {c["id"]: c for c in result["cards"]}
    ids = set()
    if focus in cards:
        todo = [focus]
        while todo:
            current = todo.pop()
            ids.add(current)
            todo += [child for child, parent in result["parents"].items() if parent == current]
    chosen = [c for c in result["cards"] if not ids or c["id"] in ids]
    if not chosen:
        return (0.0, 0.0, result["w"], result["h"])
    x, y = min(c["x"] for c in chosen), min(c["y"] for c in chosen)
    right, bottom = max(c["x"] for c in chosen) + CARD_W, max(c["y"] for c in chosen) + CARD_H
    return (x, y, right - x + (BULGE * 0.8 if links else 0), bottom - y)


def first_view(box, viewport_w, viewport_h):
    """Scale and offset that show box: all of it when it fits at READABLE; else its full width from the top."""
    x, y, w, h = box
    room_w, room_h = viewport_w - FIT_MARGIN, viewport_h - FIT_MARGIN
    whole = min(MAX_SCALE, room_w / w, room_h / h)
    across = min(MAX_SCALE, room_w / w)
    if whole < READABLE and across >= READABLE:
        scale = across
        return {"scale": scale, "x": (viewport_w - w * scale) / 2 - x * scale, "y": TOP - y * scale}
    scale = max(MIN_SCALE, whole)
    return {"scale": scale, "x": (viewport_w - w * scale) / 2 - x * scale,
            "y": max(TOP, (viewport_h - h * scale) / 2) - y * scale}


def link(a, b):
    """The curve between two cards (their top-left corners) that share a member: start, two controls, end."""
    ay, by = a[1] + CARD_H / 2, b[1] + CARD_H / 2
    if abs(a[0] - b[0]) >= CARD_W:
        (left, ly), (right, ry) = sorted([(a[0], ay), (b[0], by)])
        mid = (left + CARD_W + right) / 2
        return [(left + CARD_W, ly), (mid, ly), (mid, ry), (right, ry)]
    outside = max(a[0], b[0]) + CARD_W + BULGE * 0.8
    return [(a[0] + CARD_W, ay), (outside, ay), (outside, by), (b[0] + CARD_W, by)]


# ---------------------------------------------------------------- fixture cases

def _org(id_, parent="", **more):
    return dict({"id": id_, "parent": parent, "status": "active", "kind": "formal", "cabinet": False}, **more)


def cases():
    person = [  # the shape of the person's tree on 2026-12-14 (16 organizations), with neutral ids
        _org("sec", cabinet=True), _org("dev", "sec"), _org("demo", "dev"), _org("trial", "dev"),
        _org("lab", "sec"), _org("l1", "lab"), _org("l2", "lab"), _org("l3", "lab"), _org("l4", "lab"),
        _org("study", "sec"), _org("s1", "study"), _org("ops", "sec"), _org("o1", "ops"),
        _org("o2", "ops", kind="subgroup"), _org("gb1"), _org("gb2")]
    chain = [_org("c0")] + [_org("c%d" % i, "c%d" % (i - 1)) for i in range(1, 6)]
    small = [_org("a"), _org("b", "a"), _org("c", "a"), _org("d", "b", status="closed")]
    many = [_org("r%02d" % i) for i in range(10)]
    wide = [_org("top")] + [_org("t%02d" % i, "top") for i in range(9)] + [_org("t00x", "t00"), _org("t01x", "t01")]
    odd = [_org("x", "y"), _org("y", "x"), _org("orphan", "gone"), _org("self", "self"),
           _org("sub", "orphan", kind="subgroup"), _org("cab", "orphan", cabinet=True), _org("plain", "orphan")]
    return [
        ("person-150", person, (1667, 814)), ("person-100", person, (1400, 750)), ("person-small", person, (900, 600)),
        ("chain", chain, (1400, 750)), ("small", small, (1400, 750)), ("many", many, (1400, 750)),
        ("wide", wide, (1400, 750)), ("odd", odd, (1400, 750)), ("empty", [], (1400, 750)),
    ]


def _rounded(value):
    if isinstance(value, float):
        return round(value, 2)
    if isinstance(value, (list, tuple)):
        return [_rounded(v) for v in value]
    if isinstance(value, dict):
        return {k: _rounded(v) for k, v in value.items()}
    return value


def fixture():
    out = {"constants": {"card_w": CARD_W, "card_h": CARD_H, "readable": READABLE}, "cases": []}
    for name, orgs, (vw, vh) in cases():
        result = layout(orgs, vw, vh)
        cards = {c["id"]: c for c in result["cards"]}
        shared = [(a, b) for a, b in (("sec", "lab"), ("l1", "l2"), ("dev", "gb1"), ("a", "c"), ("t00", "t08")) if a in cards and b in cards]
        out["cases"].append(_rounded({
            "name": name, "viewport": [vw, vh], "orgs": orgs,
            "k": result["k"], "rows": result["rows"], "size": [result["w"], result["h"]],
            "cards": result["cards"], "lines": result["lines"],
            "view": first_view(bounds(result, links=bool(shared)), vw, vh),
            "focus": {"id": orgs[1]["id"], "view": first_view(bounds(result, orgs[1]["id"]), vw, vh)} if len(orgs) > 1 else None,
            "links": [{"a": a, "b": b, "points": link((cards[a]["x"], cards[a]["y"]), (cards[b]["x"], cards[b]["y"]))} for a, b in shared],
        }))
    return out


def text():
    return json.dumps(fixture(), ensure_ascii=False, indent=1) + "\n"


if __name__ == "__main__":
    FIXTURE.parent.mkdir(parents=True, exist_ok=True)
    FIXTURE.write_text(text(), encoding="utf-8", newline="\n")
    for case in fixture()["cases"]:
        print("%-13s viewport %-11s k=%s rows=%s size=%s scale=%s" % (case["name"], "x".join(map(str, case["viewport"])),
              case["k"], case["rows"], "x".join(str(round(v)) for v in case["size"]), case["view"]["scale"]))
    sys.exit(0)
