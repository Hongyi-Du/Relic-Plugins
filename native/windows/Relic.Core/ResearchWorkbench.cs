using System.Text.Json.Nodes;

namespace Relic.Core;

// The research workbench (GET /api/org/<org>/research, its "view"): sections of rows that the server writes in the
// person's language, each row with a state dot, a title, badges, lines, a warning, buttons and lines shown when it is
// opened. Plan lists the elements a client draws, in order. The Windows and macOS clients draw exactly this list:
// native/fixtures/research-workbench.<lang>.plan.json, written by scripts/research_workbench_fixture.py, is checked
// against both (ResearchWorkbenchTests here, ResearchWorkbenchTests.swift on macOS).
public sealed record WorkbenchElement(string Kind, string Id, string Text, string Dot = "");

public static class ResearchWorkbench
{
    public static IReadOnlyList<WorkbenchElement> Plan(JsonNode? view)
    {
        var plan = new List<WorkbenchElement> { new("subtitle", "research-subtitle", view.Text("subtitle")) };
        var summary = view.Rows("summary");
        for (var n = 0; n < summary.Count; n++) plan.Add(new("summary", "research-summary-" + n, summary[n].Text()));
        foreach (var action in view.Rows("actions"))
            plan.Add(new("action", "research-action-" + action.Text("id"), action.Text("label")));
        foreach (var section in view.Rows("sections"))
        {
            plan.Add(new("section", "research-section-" + section.Text("id"), section.Text("title")));
            var rows = section.Rows("rows");
            if (rows.Count == 0) plan.Add(new("empty", "research-empty-" + section.Text("id"), section.Text("empty")));
            foreach (var row in rows) plan.AddRange(Row(row));
        }
        return plan;
    }

    public static IReadOnlyList<WorkbenchElement> Row(JsonNode? row)
    {
        var id = RowId(row);
        var plan = new List<WorkbenchElement> { new("row", id, row.Text("title"), row.Text("dot")) };
        var badges = row.Rows("badges");
        for (var n = 0; n < badges.Count; n++) plan.Add(new("badge", id + "-badge-" + n, badges[n].Text()));
        var lines = row.Rows("lines");
        for (var n = 0; n < lines.Count; n++) plan.Add(new("line", id + "-line-" + n, lines[n].Text()));
        if (row.Text("warn").Length > 0) plan.Add(new("warn", id + "-warn", row.Text("warn")));
        foreach (var action in row.Rows("actions"))
            plan.Add(new("row-action", id + "-action-" + action.Text("id"), action.Text("label")));
        var more = row.Rows("more");
        if (HasMore(row))
        {
            plan.Add(new("more-toggle", id + "-more", "more"));
            for (var n = 0; n < more.Count; n++) plan.Add(new("more", id + "-more-" + n, more[n].Text()));
        }
        return plan;
    }

    public static string RowId(JsonNode? row) => "research-row-" + row.Text("id");

    // A row opens when it has lines of its own to show, or a result whose lines are loaded when it is opened.
    public static bool HasMore(JsonNode? row) => row.Rows("more").Count > 0 || row.Text("detail").Length > 0;

    // A button's request: POST /api/org/<org>/research/<path> with its body.
    public static string ActionPath(string organization, JsonNode? action) =>
        "/api/org/" + Uri.EscapeDataString(organization) + "/research/" + action.Text("path");
}
