import CoreGraphics
import Foundation

public struct ChartCard: Equatable {
    public let id: String
    public let x: CGFloat
    public let y: CGFloat
    public let depth: Int
}

public struct ChartLine: Equatable {
    public let points: [CGPoint]
    public let ended: Bool
}

public struct ChartFirstView: Equatable {
    public let scale: CGFloat
    public let x: CGFloat
    public let y: CGFloat
}

/// The organization chart's layout (2026-12-14: the person asked for a chart that fits on one screen and otherwise grows
/// downwards, with narrower, taller cards). scripts/orgchart_layout.py is the reference: this computes exactly what it
/// computes, and native/fixtures/orgchart-layout.json, which it writes, is checked here (OrganizationLayoutTests) and on
/// Windows (Relic.Core OrganizationLayout). Change the three together.
public struct OrganizationLayout {
    public static let card = CGSize(width: 176, height: 124)
    public static let gapX: CGFloat = 24, gapY: CGFloat = 40, hangTop: CGFloat = 16, hangGap: CGFloat = 12
    public static let indent: CGFloat = 36, spine: CGFloat = 23, tickY: CGFloat = 21
    public static let rootGapX: CGFloat = 48, rootGapY: CGFloat = 48, pad: CGFloat = 24, fitMargin: CGFloat = 56, top: CGFloat = 28
    public static let readable: CGFloat = 0.75, minScale: CGFloat = 0.15, maxScale: CGFloat = 1, near: CGFloat = 0.9, bulge: CGFloat = 40

    /// The organizations, in the order their cards are drawn.
    public let nodes: [Node]
    public let cards: [ChartCard]
    public let lines: [ChartLine]
    public let parents: [String: String]
    public let size: CGSize
    public let k: Int
    public let rows: Int
    public var centers: [String: CGPoint] {
        Dictionary(uniqueKeysWithValues: cards.map { ($0.id, CGPoint(x: $0.x + Self.card.width / 2, y: $0.y + Self.card.height / 2)) })
    }

    private final class Tree {
        let node: Node
        let depth: Int
        var kids: [Tree] = []
        init(_ node: Node, _ depth: Int) { self.node = node; self.depth = depth }
    }

    private struct Block {
        var w: CGFloat = 0, h: CGFloat = 0, x: CGFloat = 0
        var cards: [(Tree, CGFloat, CGFloat)] = []
        var lines: [ChartLine] = []
    }

    private struct Placed {
        var w: CGFloat = 0, h: CGFloat = 0, rows = 0
        var cards: [(Tree, CGFloat, CGFloat)] = []
        var lines: [ChartLine] = []
    }

    private struct Candidate {
        let k: Int
        let placed: Placed
        let fit: CGFloat
        let widthFit: CGFloat
    }

    private static func rank(_ node: Node) -> Int {
        (node["cabinet"].flag ? 0 : 4) + (node["kind"].text == "subgroup" ? 2 : 0) + (node["status"].text == "active" ? 0 : 1)
    }

    private static func ended(_ node: Node) -> Bool { node["status"].text != "active" }

    private static func moved(_ line: ChartLine, _ dx: CGFloat, _ dy: CGFloat) -> ChartLine {
        ChartLine(points: line.points.map { CGPoint(x: $0.x + dx, y: $0.y + dy) }, ended: line.ended)
    }

    private static func forest(_ input: [Node]) -> (roots: [Tree], order: [Tree]) {
        let ranked = input.enumerated().sorted { (rank($0.element), $0.offset) < (rank($1.element), $1.offset) }.map(\.element)
        let ids = Set(ranked.map { $0["id"].text })
        var children: [String: [Node]] = [:]
        for node in ranked {
            let id = node["id"].text, parent = node["parent"].text
            children[parent != id && ids.contains(parent) ? parent : "", default: []].append(node)
        }
        var seen: Set<String> = [], order: [Tree] = []
        func walk(_ node: Node, _ depth: Int) -> Tree? {
            guard seen.insert(node["id"].text).inserted else { return nil }
            let tree = Tree(node, depth); order.append(tree)
            for child in children[node["id"].text] ?? [] { if let kid = walk(child, depth + 1) { tree.kids.append(kid) } }
            return tree
        }
        var roots: [Tree] = []
        for node in (children[""] ?? []) + ranked { if let tree = walk(node, 0) { roots.append(tree) } }
        return (roots, order)
    }

    private static func lay(_ tree: Tree, _ k: Int) -> Block {
        var block = Block()
        if tree.kids.isEmpty { block.w = card.width; block.h = card.height; block.cards = [(tree, 0, 0)]; return block }
        let subs = tree.kids.map { lay($0, k) }
        block.cards = [(tree, 0, 0)]
        if tree.depth >= k {
            var y = card.height + hangTop, previous = card.height, width = card.width
            for (index, sub) in subs.enumerated() {
                for (node, x, yy) in sub.cards { block.cards.append((node, indent + x, y + yy)) }
                for line in sub.lines { block.lines.append(moved(line, indent, y)) }
                let tick = y + tickY
                block.lines.append(ChartLine(points: [CGPoint(x: spine, y: previous), CGPoint(x: spine, y: tick), CGPoint(x: indent + sub.x, y: tick)], ended: ended(tree.kids[index].node)))
                previous = tick; width = max(width, indent + sub.w); y += sub.h + hangGap
            }
            block.w = width; block.h = y - hangGap; block.x = 0
            return block
        }
        let top = card.height + gapY
        var x: CGFloat = 0, placed: [(CGFloat, Block)] = []
        for sub in subs { placed.append((x, sub)); x += sub.w + gapX }
        let px = (placed[0].0 + placed[0].1.x + placed[placed.count - 1].0 + placed[placed.count - 1].1.x) / 2
        for (bx, sub) in placed {
            for (node, ix, iy) in sub.cards { block.cards.append((node, bx + ix, top + iy)) }
            for line in sub.lines { block.lines.append(moved(line, bx, top)) }
        }
        let middle = card.height + gapY / 2, pcx = px + card.width / 2
        for (index, (bx, sub)) in placed.enumerated() {
            let cx = bx + sub.x + card.width / 2
            block.lines.append(ChartLine(points: [CGPoint(x: pcx, y: card.height), CGPoint(x: pcx, y: middle), CGPoint(x: cx, y: middle), CGPoint(x: cx, y: top)], ended: ended(tree.kids[index].node)))
        }
        block.cards[0] = (tree, px, 0)
        block.w = max(px + card.width, x - gapX); block.h = top + placed.map { $0.1.h }.max()!; block.x = px
        return block
    }

    private static func arrange(_ blocks: [Block], _ limit: CGFloat) -> Placed {
        var rows: [[Block]] = [], row: [Block] = [], used: CGFloat = 0
        for block in blocks {
            var need = block.w + (row.isEmpty ? 0 : rootGapX)
            if !row.isEmpty && used + need > limit { rows.append(row); row = []; used = 0; need = block.w }
            row.append(block); used += need
        }
        if !row.isEmpty { rows.append(row) }
        var placed = Placed()
        if rows.isEmpty { placed.w = card.width + 2 * pad; placed.h = card.height + 2 * pad; return placed }
        var y = pad, width: CGFloat = 0
        for line in rows {
            var x = pad
            for block in line {
                for (node, ix, iy) in block.cards { placed.cards.append((node, x + ix, y + iy)) }
                for edge in block.lines { placed.lines.append(moved(edge, x, y)) }
                x += block.w + rootGapX
            }
            width = max(width, x - rootGapX - pad); y += line.map(\.h).max()! + rootGapY
        }
        placed.w = width + 2 * pad; placed.h = y - rootGapY + pad; placed.rows = rows.count
        return placed
    }

    /// Every rule keeps the first of equals, in the candidates' order (k from the usual chart down to all hanging, then
    /// rows from one up), as scripts/orgchart_layout.py's choose does.
    private static func choose(_ candidates: [Candidate]) -> Candidate {
        func first(_ pool: [Candidate], _ better: (Candidate, Candidate) -> Bool) -> Candidate {
            var chosen: Candidate? = nil
            for candidate in pool where chosen == nil || better(candidate, chosen!) { chosen = candidate }
            return chosen!
        }
        let full = candidates.filter { $0.fit >= maxScale }
        if !full.isEmpty { return first(full) { c, b in c.k > b.k || (c.k == b.k && c.placed.rows < b.placed.rows) } }
        let top = candidates.map(\.fit).max()!
        if top >= readable {
            let floor = max(readable, top * near)
            return first(candidates.filter { $0.fit >= floor }) { c, b in
                c.placed.w < b.placed.w || (c.placed.w == b.placed.w && (c.k > b.k || (c.k == b.k && c.placed.rows < b.placed.rows)))
            }
        }
        let wide = candidates.filter { $0.widthFit >= readable }
        if !wide.isEmpty {
            return first(wide) { c, b in c.placed.h < b.placed.h || (c.placed.h == b.placed.h && (c.k > b.k || (c.k == b.k && c.placed.rows < b.placed.rows))) }
        }
        return first(candidates) { c, b in c.widthFit > b.widthFit || (c.widthFit == b.widthFit && c.placed.h < b.placed.h) }
    }

    public init(_ input: [Node], viewport: CGSize = CGSize(width: 1400, height: 750)) {
        let (roots, order) = Self.forest(input)
        let deepest = order.map(\.depth).max() ?? 0
        let roomWidth = max(1, viewport.width - Self.fitMargin), roomHeight = max(1, viewport.height - Self.fitMargin)
        var candidates: [Candidate] = []
        for k in stride(from: deepest, through: 0, by: -1) {
            let blocks = roots.map { Self.lay($0, k) }
            let total = blocks.reduce(CGFloat(0)) { $0 + $1.w } + Self.rootGapX * CGFloat(max(0, blocks.count - 1))
            let widest = blocks.map(\.w).max() ?? Self.card.width
            var rowsSeen: Set<Int> = []
            for rows in 1...max(1, blocks.count) {
                let placed = Self.arrange(blocks, max(widest, total / CGFloat(rows)))
                guard rowsSeen.insert(placed.rows).inserted else { continue }
                candidates.append(Candidate(k: k, placed: placed, fit: min(Self.maxScale, min(roomWidth / placed.w, roomHeight / placed.h)), widthFit: min(Self.maxScale, roomWidth / placed.w)))
            }
        }
        let best = Self.choose(candidates)
        var parents: [String: String] = [:]
        for tree in order { for kid in tree.kids { parents[kid.node["id"].text] = tree.node["id"].text } }
        nodes = best.placed.cards.map { $0.0.node }
        cards = best.placed.cards.map { ChartCard(id: $0.0.node["id"].text, x: $0.1, y: $0.2, depth: $0.0.depth) }
        lines = best.placed.lines
        self.parents = parents
        size = CGSize(width: best.placed.w, height: best.placed.h)
        k = best.k; rows = best.placed.rows
    }

    /// The cards of focus and everything under it (every card without focus), widened for links that bend right.
    public func bounds(focus: String = "", links: Bool = false) -> CGRect {
        var ids: Set<String> = []
        if cards.contains(where: { $0.id == focus }) {
            var todo = [focus]
            while let current = todo.popLast() {
                ids.insert(current)
                for (child, parent) in parents where parent == current { todo.append(child) }
            }
        }
        let chosen = cards.filter { ids.isEmpty || ids.contains($0.id) }
        guard !chosen.isEmpty else { return CGRect(origin: .zero, size: size) }
        let x = chosen.map(\.x).min()!, y = chosen.map(\.y).min()!
        let right = chosen.map(\.x).max()! + Self.card.width, bottom = chosen.map(\.y).max()! + Self.card.height
        return CGRect(x: x, y: y, width: right - x + (links ? Self.bulge * 0.8 : 0), height: bottom - y)
    }

    /// All of box when it fits at readable or more; else its full width, starting at the top (the chart goes on below).
    public static func firstView(_ box: CGRect, viewport: CGSize) -> ChartFirstView {
        let roomWidth = viewport.width - fitMargin, roomHeight = viewport.height - fitMargin
        let whole = min(maxScale, min(roomWidth / box.width, roomHeight / box.height)), across = min(maxScale, roomWidth / box.width)
        if whole < readable && across >= readable {
            return ChartFirstView(scale: across, x: (viewport.width - box.width * across) / 2 - box.minX * across, y: top - box.minY * across)
        }
        let scale = max(minScale, whole)
        return ChartFirstView(scale: scale, x: (viewport.width - box.width * scale) / 2 - box.minX * scale,
                              y: max(top, (viewport.height - box.height * scale) / 2) - box.minY * scale)
    }

    /// The curve between two cards (their top-left corners) whose organizations share a member: start, two controls, end.
    public static func link(_ a: CGPoint, _ b: CGPoint) -> [CGPoint] {
        let ay = a.y + card.height / 2, by = b.y + card.height / 2
        if abs(a.x - b.x) >= card.width {
            let (left, ly, right, ry) = a.x < b.x || (a.x == b.x && ay <= by) ? (a.x, ay, b.x, by) : (b.x, by, a.x, ay)
            let middle = (left + card.width + right) / 2
            return [CGPoint(x: left + card.width, y: ly), CGPoint(x: middle, y: ly), CGPoint(x: middle, y: ry), CGPoint(x: right, y: ry)]
        }
        let outside = max(a.x, b.x) + card.width + bulge * 0.8
        return [CGPoint(x: a.x + card.width, y: ay), CGPoint(x: outside, y: ay), CGPoint(x: outside, y: by), CGPoint(x: b.x + card.width, y: by)]
    }
}
