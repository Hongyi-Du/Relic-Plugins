using System.Text.Json.Nodes;

namespace Relic.Core;

public sealed record ChartCard(string Id, double X, double Y, int Depth, JsonNode Organization);
public sealed record ChartLine(IReadOnlyList<(double X, double Y)> Points, bool Ended);
public sealed record ChartView(double Scale, double X, double Y);

// The organization chart's layout (2026-12-14: the person asked for a chart that fits on one screen and otherwise grows
// downwards, with narrower, taller cards). scripts/orgchart_layout.py is the reference: this class computes exactly
// what it computes, and native/fixtures/orgchart-layout.json, which it writes, is checked here
// (OrganizationLayoutTests) and on macOS (RelicCore OrganizationLayout). Change the three together.
public sealed class OrganizationLayout
{
    public const double CardWidth = 176, CardHeight = 124;
    public const double GapX = 24, GapY = 40, HangTop = 16, HangGap = 12, Indent = 36, Spine = 23, TickY = 21;
    public const double RootGapX = 48, RootGapY = 48, Pad = 24, FitMargin = 56, Top = 28;
    public const double Readable = .75, MinScale = .15, MaxScale = 1, Near = .9, Bulge = 40;

    public int K { get; }
    public int Rows { get; }
    public double Width { get; }
    public double Height { get; }
    public IReadOnlyList<ChartCard> Cards { get; }
    public IReadOnlyList<ChartLine> Lines { get; }
    public IReadOnlyDictionary<string, string> Parents { get; }

    private OrganizationLayout(int k, Placed placed, Dictionary<string, string> parents)
    {
        K = k; Rows = placed.Rows; Width = placed.W; Height = placed.H; Parents = parents;
        Cards = placed.Cards.Select(card => new ChartCard(card.Node.Organization.Text("id"), card.X, card.Y, card.Node.Depth, card.Node.Organization)).ToArray();
        Lines = placed.Lines;
    }

    private sealed class Tree(JsonNode organization, int depth)
    {
        public JsonNode Organization { get; } = organization;
        public int Depth { get; } = depth;
        public List<Tree> Kids { get; } = [];
    }

    private sealed class Block
    {
        public double W, H, X;
        public List<(Tree Node, double X, double Y)> Cards = [];
        public List<ChartLine> Lines = [];
    }

    private sealed class Placed
    {
        public double W, H; public int Rows;
        public List<(Tree Node, double X, double Y)> Cards = [];
        public List<ChartLine> Lines = [];
    }

    private sealed record Candidate(int K, Placed Placed, double Fit, double WidthFit);

    private static int Rank(JsonNode org) =>
        (org.Flag("cabinet") ? 0 : 4) + (org.Text("kind") == "subgroup" ? 2 : 0) + (org.Text("status") == "active" ? 0 : 1);

    private static bool Ended(JsonNode org) => org.Text("status") != "active";

    private static ChartLine Moved(ChartLine line, double dx, double dy) => new(line.Points.Select(point => (point.X + dx, point.Y + dy)).ToArray(), line.Ended);

    private static (List<Tree> Roots, List<Tree> Order) Forest(IReadOnlyList<JsonNode> organizations)
    {
        var ranked = organizations.Select((org, index) => (org, index)).OrderBy(item => Rank(item.org)).ThenBy(item => item.index).Select(item => item.org).ToList();
        var ids = ranked.Select(org => org.Text("id")).ToHashSet(StringComparer.Ordinal);
        var children = new Dictionary<string, List<JsonNode>>(StringComparer.Ordinal);
        foreach (var org in ranked)
        {
            var parent = org.Text("parent"); var key = parent != org.Text("id") && ids.Contains(parent) ? parent : "";
            if (!children.TryGetValue(key, out var list)) children[key] = list = [];
            list.Add(org);
        }
        var seen = new HashSet<string>(StringComparer.Ordinal); var order = new List<Tree>();
        Tree? Walk(JsonNode org, int depth)
        {
            if (!seen.Add(org.Text("id"))) return null;
            var node = new Tree(org, depth); order.Add(node);
            foreach (var child in children.GetValueOrDefault(org.Text("id"), [])) if (Walk(child, depth + 1) is { } kid) node.Kids.Add(kid);
            return node;
        }
        var roots = new List<Tree>();
        foreach (var org in children.GetValueOrDefault("", []).Concat(ranked)) if (Walk(org, 0) is { } node) roots.Add(node);
        return (roots, order);
    }

    private static Block Lay(Tree node, int k)
    {
        var block = new Block();
        if (node.Kids.Count == 0) { block.W = CardWidth; block.H = CardHeight; block.X = 0; block.Cards.Add((node, 0, 0)); return block; }
        var subs = node.Kids.Select(kid => Lay(kid, k)).ToArray();
        block.Cards.Add((node, 0, 0));
        if (node.Depth >= k)
        {
            double y = CardHeight + HangTop, previous = CardHeight, width = CardWidth;
            for (var i = 0; i < subs.Length; i++)
            {
                var sub = subs[i];
                foreach (var card in sub.Cards) block.Cards.Add((card.Node, Indent + card.X, y + card.Y));
                foreach (var line in sub.Lines) block.Lines.Add(Moved(line, Indent, y));
                var tick = y + TickY;
                block.Lines.Add(new ChartLine([(Spine, previous), (Spine, tick), (Indent + sub.X, tick)], Ended(node.Kids[i].Organization)));
                previous = tick; width = Math.Max(width, Indent + sub.W); y += sub.H + HangGap;
            }
            block.W = width; block.H = y - HangGap; block.X = 0; return block;
        }
        var top = CardHeight + GapY; double x = 0; var placed = new List<(double X, Block Sub)>();
        foreach (var sub in subs) { placed.Add((x, sub)); x += sub.W + GapX; }
        var px = (placed[0].X + placed[0].Sub.X + placed[^1].X + placed[^1].Sub.X) / 2;
        foreach (var (bx, sub) in placed)
        {
            foreach (var card in sub.Cards) block.Cards.Add((card.Node, bx + card.X, top + card.Y));
            foreach (var line in sub.Lines) block.Lines.Add(Moved(line, bx, top));
        }
        double middle = CardHeight + GapY / 2, pcx = px + CardWidth / 2;
        for (var i = 0; i < placed.Count; i++)
        {
            var cx = placed[i].X + placed[i].Sub.X + CardWidth / 2;
            block.Lines.Add(new ChartLine([(pcx, CardHeight), (pcx, middle), (cx, middle), (cx, top)], Ended(node.Kids[i].Organization)));
        }
        block.Cards[0] = (node, px, 0);
        block.W = Math.Max(px + CardWidth, x - GapX); block.H = top + placed.Max(item => item.Sub.H); block.X = px;
        return block;
    }

    private static Placed Arrange(IReadOnlyList<Block> blocks, double limit)
    {
        var rows = new List<List<Block>>(); var row = new List<Block>(); double used = 0;
        foreach (var block in blocks)
        {
            var need = block.W + (row.Count > 0 ? RootGapX : 0);
            if (row.Count > 0 && used + need > limit) { rows.Add(row); row = []; used = 0; need = block.W; }
            row.Add(block); used += need;
        }
        if (row.Count > 0) rows.Add(row);
        var placed = new Placed();
        if (rows.Count == 0) { placed.W = CardWidth + 2 * Pad; placed.H = CardHeight + 2 * Pad; placed.Rows = 0; return placed; }
        double y = Pad, width = 0;
        foreach (var line in rows)
        {
            double x = Pad;
            foreach (var block in line)
            {
                foreach (var card in block.Cards) placed.Cards.Add((card.Node, x + card.X, y + card.Y));
                foreach (var edge in block.Lines) placed.Lines.Add(Moved(edge, x, y));
                x += block.W + RootGapX;
            }
            width = Math.Max(width, x - RootGapX - Pad); y += line.Max(block => block.H) + RootGapY;
        }
        placed.W = width + 2 * Pad; placed.H = y - RootGapY + Pad; placed.Rows = rows.Count;
        return placed;
    }

    // Every rule keeps the first of equals, in the candidates' order (k from the usual chart down to all hanging, then
    // rows from one up), as scripts/orgchart_layout.py's choose does.
    private static Candidate Choose(IReadOnlyList<Candidate> candidates)
    {
        static Candidate First(IEnumerable<Candidate> pool, Func<Candidate, Candidate, bool> better)
        {
            Candidate? chosen = null;
            foreach (var candidate in pool) if (chosen == null || better(candidate, chosen)) chosen = candidate;
            return chosen!;
        }
        var full = candidates.Where(candidate => candidate.Fit >= MaxScale).ToArray();
        if (full.Length > 0) return First(full, (c, b) => c.K > b.K || (c.K == b.K && c.Placed.Rows < b.Placed.Rows));
        var top = candidates.Max(candidate => candidate.Fit);
        if (top >= Readable)
        {
            var floor = Math.Max(Readable, top * Near);
            return First(candidates.Where(candidate => candidate.Fit >= floor), (c, b) =>
                c.Placed.W < b.Placed.W || (c.Placed.W == b.Placed.W && (c.K > b.K || (c.K == b.K && c.Placed.Rows < b.Placed.Rows))));
        }
        var wide = candidates.Where(candidate => candidate.WidthFit >= Readable).ToArray();
        if (wide.Length > 0) return First(wide, (c, b) =>
            c.Placed.H < b.Placed.H || (c.Placed.H == b.Placed.H && (c.K > b.K || (c.K == b.K && c.Placed.Rows < b.Placed.Rows))));
        return First(candidates, (c, b) => c.WidthFit > b.WidthFit || (c.WidthFit == b.WidthFit && c.Placed.H < b.Placed.H));
    }

    public static OrganizationLayout For(IEnumerable<JsonNode> organizations, double viewportWidth, double viewportHeight)
    {
        var (roots, order) = Forest(organizations.ToArray());
        var deepest = order.Count == 0 ? 0 : order.Max(node => node.Depth);
        double roomWidth = Math.Max(1, viewportWidth - FitMargin), roomHeight = Math.Max(1, viewportHeight - FitMargin);
        var candidates = new List<Candidate>();
        for (var k = deepest; k >= 0; k--)
        {
            var blocks = roots.Select(root => Lay(root, k)).ToArray();
            var total = blocks.Sum(block => block.W) + RootGapX * Math.Max(0, blocks.Length - 1);
            var widest = blocks.Length == 0 ? CardWidth : blocks.Max(block => block.W);
            var rowsSeen = new HashSet<int>();
            for (var rows = 1; rows <= Math.Max(1, blocks.Length); rows++)
            {
                var placed = Arrange(blocks, Math.Max(widest, total / rows));
                if (!rowsSeen.Add(placed.Rows)) continue;
                candidates.Add(new Candidate(k, placed, Math.Min(MaxScale, Math.Min(roomWidth / placed.W, roomHeight / placed.H)), Math.Min(MaxScale, roomWidth / placed.W)));
            }
        }
        var best = Choose(candidates);
        var parents = new Dictionary<string, string>(StringComparer.Ordinal);
        foreach (var node in order) foreach (var kid in node.Kids) parents[kid.Organization.Text("id")] = node.Organization.Text("id");
        return new OrganizationLayout(best.K, best.Placed, parents);
    }

    // The cards of focus and everything under it (every card without focus), widened for links that bend right.
    public (double X, double Y, double W, double H) Bounds(string focus = "", bool links = false)
    {
        var ids = new HashSet<string>(StringComparer.Ordinal);
        if (Cards.Any(card => card.Id == focus))
        {
            var todo = new Stack<string>(); todo.Push(focus);
            while (todo.Count > 0)
            {
                var current = todo.Pop(); ids.Add(current);
                foreach (var (child, parent) in Parents) if (parent == current) todo.Push(child);
            }
        }
        var chosen = Cards.Where(card => ids.Count == 0 || ids.Contains(card.Id)).ToArray();
        if (chosen.Length == 0) return (0, 0, Width, Height);
        double x = chosen.Min(card => card.X), y = chosen.Min(card => card.Y);
        double right = chosen.Max(card => card.X) + CardWidth, bottom = chosen.Max(card => card.Y) + CardHeight;
        return (x, y, right - x + (links ? Bulge * .8 : 0), bottom - y);
    }

    // All of box when it fits at Readable or more; else its full width, starting at the top (the chart goes on below).
    public static ChartView FirstView((double X, double Y, double W, double H) box, double viewportWidth, double viewportHeight)
    {
        double roomWidth = viewportWidth - FitMargin, roomHeight = viewportHeight - FitMargin;
        var whole = Math.Min(MaxScale, Math.Min(roomWidth / box.W, roomHeight / box.H));
        var across = Math.Min(MaxScale, roomWidth / box.W);
        if (whole < Readable && across >= Readable)
            return new ChartView(across, (viewportWidth - box.W * across) / 2 - box.X * across, Top - box.Y * across);
        var scale = Math.Max(MinScale, whole);
        return new ChartView(scale, (viewportWidth - box.W * scale) / 2 - box.X * scale, Math.Max(Top, (viewportHeight - box.H * scale) / 2) - box.Y * scale);
    }

    // The curve between two cards (their top-left corners) whose organizations share a member: start, two controls, end.
    public static (double X, double Y)[] Link((double X, double Y) a, (double X, double Y) b)
    {
        double ay = a.Y + CardHeight / 2, by = b.Y + CardHeight / 2;
        if (Math.Abs(a.X - b.X) >= CardWidth)
        {
            var (left, ly, right, ry) = a.X < b.X || (a.X == b.X && ay <= by) ? (a.X, ay, b.X, by) : (b.X, by, a.X, ay);
            var middle = (left + CardWidth + right) / 2;
            return [(left + CardWidth, ly), (middle, ly), (middle, ry), (right, ry)];
        }
        var outside = Math.Max(a.X, b.X) + CardWidth + Bulge * .8;
        return [(a.X + CardWidth, ay), (outside, ay), (outside, by), (b.X + CardWidth, by)];
    }
}
