using System.Text.Json.Nodes;
using Relic.Core;
using Xunit;

public class OrganizationLayoutTests
{
    private static JsonNode Fixture()
    {
        for (var dir = new DirectoryInfo(AppContext.BaseDirectory); dir != null; dir = dir.Parent)
        {
            var candidate = Path.Combine(dir.FullName, "native", "fixtures", "orgchart-layout.json");
            if (File.Exists(candidate)) return JsonNode.Parse(File.ReadAllText(candidate))!;
        }
        throw new FileNotFoundException("native/fixtures/orgchart-layout.json");
    }

    private static double Number(JsonNode? node) => node!.GetValue<double>();

    private static void Near(double expected, double actual, string what) =>
        Assert.True(Math.Abs(expected - actual) <= .006, what + ": expected " + expected + ", got " + actual);

    // scripts/orgchart_layout.py wrote these cases; this client must lay every one out exactly as it did: the same
    // choice of layout, the same cards in the same order, the same lines, the same first view and link curves.
    [Fact]
    public void EveryCaseIsLaidOutAsTheReferenceLaysItOut()
    {
        var fixture = Fixture();
        Assert.Equal(OrganizationLayout.CardWidth, Number(fixture["constants"]!["card_w"]));
        Assert.Equal(OrganizationLayout.CardHeight, Number(fixture["constants"]!["card_h"]));
        Assert.Equal(OrganizationLayout.Readable, Number(fixture["constants"]!["readable"]));
        foreach (var item in fixture["cases"]!.AsArray())
        {
            var name = item.Text("name"); var viewport = item!["viewport"]!.AsArray();
            double vw = Number(viewport[0]), vh = Number(viewport[1]);
            var graph = OrganizationLayout.For(item["orgs"]!.AsArray().OfType<JsonNode>(), vw, vh);
            Assert.True(int.Parse(item.Text("k")) == graph.K, name + " k");
            Assert.True(int.Parse(item.Text("rows")) == graph.Rows, name + " rows");
            Near(Number(item["size"]![0]), graph.Width, name + " width"); Near(Number(item["size"]![1]), graph.Height, name + " height");
            var cards = item["cards"]!.AsArray();
            Assert.True(cards.Count == graph.Cards.Count, name + " cards");
            for (var n = 0; n < cards.Count; n++)
            {
                var want = cards[n]!; var card = graph.Cards[n];
                Assert.Equal((want.Text("id"), int.Parse(want.Text("depth"))), (card.Id, card.Depth));
                Near(Number(want["x"]), card.X, name + " " + card.Id + " x"); Near(Number(want["y"]), card.Y, name + " " + card.Id + " y");
            }
            var lines = item["lines"]!.AsArray();
            Assert.True(lines.Count == graph.Lines.Count, name + " lines");
            for (var n = 0; n < lines.Count; n++)
            {
                var points = lines[n]!["points"]!.AsArray(); var line = graph.Lines[n];
                Assert.True(lines[n].Flag("ended") == line.Ended, name + " line " + n + " ended");
                Assert.True(points.Count == line.Points.Count, name + " line " + n + " points");
                for (var p = 0; p < points.Count; p++) { Near(Number(points[p]![0]), line.Points[p].X, name + " line " + n); Near(Number(points[p]![1]), line.Points[p].Y, name + " line " + n); }
            }
            var links = item["links"]!.AsArray();
            var view = OrganizationLayout.FirstView(graph.Bounds(links: links.Count > 0), vw, vh);
            Near(Number(item["view"]!["scale"]), view.Scale, name + " scale"); Near(Number(item["view"]!["x"]), view.X, name + " view x"); Near(Number(item["view"]!["y"]), view.Y, name + " view y");
            if (item["focus"] is JsonObject focus)
            {
                var focused = OrganizationLayout.FirstView(graph.Bounds(focus.Text("id")), vw, vh);
                Near(Number(focus["view"]!["scale"]), focused.Scale, name + " focus scale"); Near(Number(focus["view"]!["x"]), focused.X, name + " focus x"); Near(Number(focus["view"]!["y"]), focused.Y, name + " focus y");
            }
            foreach (var link in links)
            {
                var a = graph.Cards.Single(card => card.Id == link.Text("a")); var b = graph.Cards.Single(card => card.Id == link.Text("b"));
                var curve = OrganizationLayout.Link((a.X, a.Y), (b.X, b.Y)); var points = link!["points"]!.AsArray();
                for (var p = 0; p < 4; p++) { Near(Number(points[p]![0]), curve[p].X, name + " link"); Near(Number(points[p]![1]), curve[p].Y, name + " link"); }
            }
        }
    }

    // The person's tree (16 organizations) no longer makes a strip: its departments' groups hang in columns and the
    // whole chart shows at a readable scale on the person's screen (1667 x 814 points at 150%).
    [Fact]
    public void ThePersonsTreeFitsOneScreenWithHangingGroups()
    {
        var item = Fixture()["cases"]!.AsArray().First(c => c.Text("name") == "person-150")!;
        var graph = OrganizationLayout.For(item["orgs"]!.AsArray().OfType<JsonNode>(), 1667, 814);
        Assert.Equal(1, graph.K);
        Assert.True(graph.Width < graph.Height * 2, "no longer a strip");
        Assert.True(OrganizationLayout.FirstView(graph.Bounds(), 1667, 814).Scale >= OrganizationLayout.Readable);
    }
}
