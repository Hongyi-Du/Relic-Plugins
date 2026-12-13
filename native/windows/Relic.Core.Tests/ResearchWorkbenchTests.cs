using System.Text.Json.Nodes;
using Relic.Core;
using Xunit;

public class ResearchWorkbenchTests
{
    private static string Fixtures()
    {
        for (var dir = new DirectoryInfo(AppContext.BaseDirectory); dir != null; dir = dir.Parent)
        {
            var candidate = Path.Combine(dir.FullName, "native", "fixtures");
            if (Directory.Exists(candidate)) return candidate;
        }
        throw new DirectoryNotFoundException("native/fixtures");
    }

    // The elements this client draws from the workbench view are the ones both clients must draw, in the same order,
    // with the same ids and texts (scripts/research_workbench_fixture.py wrote both files from the real kernel).
    [Theory, InlineData("zh-CN"), InlineData("en-US")]
    public void ThePlanIsTheSharedElementList(string language)
    {
        var view = JsonNode.Parse(File.ReadAllText(Path.Combine(Fixtures(), "research-workbench." + language + ".json")));
        var expected = JsonNode.Parse(File.ReadAllText(Path.Combine(Fixtures(), "research-workbench." + language + ".plan.json")))!.AsArray();
        var plan = ResearchWorkbench.Plan(view);
        Assert.Equal(expected.Count, plan.Count);
        for (var n = 0; n < plan.Count; n++)
        {
            var e = expected[n];
            Assert.Equal((e.Text("kind"), e.Text("id"), e.Text("text"), e.Text("dot")), (plan[n].Kind, plan[n].Id, plan[n].Text, plan[n].Dot));
        }
    }

    [Fact]
    public void AnEmptySectionSaysSoAndAButtonPostsToItsPath()
    {
        var view = JsonNode.Parse("""{"subtitle":"s","summary":[],"actions":[],"sections":[{"id":"rounds","title":"盲审轮次","empty":"还没有","rows":[]}]}""");
        Assert.Contains(ResearchWorkbench.Plan(view), e => e.Kind == "empty" && e.Id == "research-empty-rounds" && e.Text == "还没有");
        Assert.Equal("/api/org/org_1/research/trust", ResearchWorkbench.ActionPath("org_1", JsonNode.Parse("""{"id":"trust","path":"trust"}""")));
    }
}
