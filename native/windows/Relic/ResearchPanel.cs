using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Automation;
using Microsoft.UI.Xaml.Controls;
using Microsoft.UI.Xaml.Media;
using Relic.Core;
using System.Text.Json.Nodes;

namespace Relic;

// The research workbench (toolbar): the selected organization's research project as the server writes it in the
// person's language (GET /api/org/<org>/research?view=1): pauses, members (where each runs, the model asked for and
// the one that answered, the state of its calls, errors and their recovery, what it produced), results, correction
// chains, blind rounds, verification and the budget. Each button posts to /api/org/<org>/research/<path>; a result's
// row loads its versions, links, reviews and checks when it is opened (research/item?ref=...&view=1). The elements
// drawn are ResearchWorkbench.Plan's, the same list the macOS client draws (native/fixtures).
public sealed partial class MainWindow
{
    private JsonNode researchView = new JsonObject();
    private string researchOrg = "", researchDrawnText = "", researchLatest = "";
    private bool researchTimerWired, researchPointerOver, researchPending;
    private readonly DispatcherTimer researchTimer = new() { Interval = TimeSpan.FromSeconds(5) };
    private StackPanel? researchBody;
    private readonly HashSet<string> researchOpen = [];
    private readonly Dictionary<string, JsonArray> researchDetails = [];
    // Like the monitor: the panel is a list of keyed items; a refresh keeps every item whose key did not change and
    // builds the changed ones a few per dispatcher turn, so that no turn holds the UI thread for long. The list is
    // short (the server lists the newest 100 results), so every row is built once and then kept.
    private readonly record struct ResearchItem(string Key, double Estimate, Func<FrameworkElement> Build);
    private readonly List<string> researchShown = new();
    private int researchDraw;
    private const int ResearchBuildsPerTurn = 6;

    private async Task OpenResearch()
    {
        if (api == null) return;
        if (!researchTimerWired)
        {
            researchTimerWired = true;
            researchTimer.Tick += (_, _) => { if (researchBody != null) _ = ReadResearch(); };
        }
        researchOrg = org; researchDrawnText = ""; researchLatest = ""; researchOpen.Clear(); researchDetails.Clear();
        researchShown.Clear();
        // Transparent, not null: the whole panel reports the pointer, so a refresh waits while it is over the rows and
        // never replaces a button between its press and its release.
        var body = new StackPanel { Spacing = 10, Background = new SolidColorBrush(Microsoft.UI.Colors.Transparent) };
        AutomationProperties.SetAutomationId(body, "research-workbench");
        body.PointerEntered += (_, _) => researchPointerOver = true;
        body.PointerExited += (_, _) =>
        {
            researchPointerOver = false;
            if (researchPending && researchBody == body) { researchPending = false; DrawResearch(); }
        };
        researchBody = body;
        researchView = new JsonObject { ["empty"] = org.Length == 0 ? T("wb.choose_org") : T("common.loading") };
        DrawResearch();
        if (org.Length > 0) { researchTimer.Start(); _ = ReadResearch(); }
        try { await Show(T("wb.title"), body, 1100); }
        finally { researchTimer.Stop(); researchBody = null; researchPointerOver = false; researchPending = false; researchDraw++; }
    }

    private async Task ReadResearch()
    {
        if (api == null || researchBody == null || researchOrg.Length == 0) return;
        try
        {
            var data = await api.Get(Client.Org(researchOrg, "/research?view=1"), lifetime.Token);
            if (researchBody == null) return;
            var view = data["view"] ?? new JsonObject { ["empty"] = data.Text("text") };
            var text = view.ToJsonString();
            if (text == researchLatest) return;
            researchLatest = text; researchView = view.DeepClone();
            if (researchPointerOver && researchDrawnText.Length > 0) { researchPending = true; return; }
            DrawResearch();
        }
        catch (Exception ex) when (ex is not OperationCanceledException)
        {
            if (researchBody != null && researchDrawnText.Length == 0)
            {
                researchView = new JsonObject { ["empty"] = ex.Message };
                DrawResearch();
            }
        }
    }

    private void DrawResearch()
    {
        var body = researchBody;
        if (body == null) return;
        researchDrawnText = researchLatest;
        var items = ResearchItems();
        var draw = ++researchDraw;
        void Step(int from)
        {
            if (draw != researchDraw || researchBody != body) return;  // a newer draw, or the panel closed
            var built = 0; var i = from;
            for (; i < items.Count && built < ResearchBuildsPerTurn; i++)
            {
                if (i < researchShown.Count && i < body.Children.Count && researchShown[i] == items[i].Key) continue;
                var element = items[i].Build();
                if (i < body.Children.Count) body.Children[i] = element; else body.Children.Add(element);
                if (i < researchShown.Count) researchShown[i] = items[i].Key; else researchShown.Add(items[i].Key);
                built++;
            }
            if (i < items.Count)
            {
                var next = i;
                DispatcherQueue.TryEnqueue(Microsoft.UI.Dispatching.DispatcherQueuePriority.Low, () => Step(next));
                return;
            }
            while (body.Children.Count > items.Count) body.Children.RemoveAt(body.Children.Count - 1);
            if (researchShown.Count > items.Count) researchShown.RemoveRange(items.Count, researchShown.Count - items.Count);
        }
        Step(0);
    }

    private List<ResearchItem> ResearchItems()
    {
        var view = researchView;
        var items = new List<ResearchItem>();
        // VirtualRows keys are "<row>|<content>": the part before the bar names the row (its remembered height, its place
        // when rows are replaced), the rest changes whenever what it draws changes. A new language or theme builds every
        // row again.
        var look = presentationVersion + "/" + words.Language + "/";
        void Add(string row, string content, Func<FrameworkElement> build, double estimate = 90) =>
            items.Add(new(row.Replace("|", "/") + "|" + look + content, estimate, build));
        if (view["sections"] is not JsonArray)
        {
            var empty = view.Text("empty").Length > 0 ? view.Text("empty") : T("wb.none");
            Add("empty", empty, () => Quiet(empty, 13), 24);
            return items;
        }
        Add("head", view["subtitle"]?.ToJsonString() + view["summary"]?.ToJsonString(), () =>
        {
            var head = new StackPanel { Spacing = 4 };
            head.Children.Add(Tagged(Quiet(view.Text("subtitle"), 12.5), "research-subtitle"));
            var summary = view.Rows("summary");
            var card = new StackPanel { Spacing = 4 };
            for (var n = 0; n < summary.Count; n++)
                card.Children.Add(Tagged(n == 0 ? Heading(summary[n].Text(), 14) : Quiet(summary[n].Text(), 12.5), "research-summary-" + n));
            head.Children.Add(Card(card));
            return head;
        }, 130);
        Add("actions", view["actions"]?.ToJsonString() ?? "", () =>
        {
            var actions = new StackPanel { Orientation = Orientation.Horizontal, Spacing = 8, Margin = new Thickness(0, 0, 0, 8) };
            foreach (var action in view.Rows("actions"))
                actions.Children.Add(Tagged(ResearchButton(action), "research-action-" + action.Text("id")));
            return actions;
        }, 44);
        foreach (var section in view.Rows("sections"))
        {
            var sectionId = section.Text("id");
            Add("section-" + sectionId, section.Text("title"), () =>
            {
                var heading = Tagged(Heading(section.Text("title"), 14), "research-section-" + sectionId);
                heading.Margin = new Thickness(0, 8, 0, 0);
                return heading;
            }, 34);
            var rows = section.Rows("rows");
            if (rows.Count == 0)
                Add("empty-" + sectionId, section.Text("empty"), () => Tagged(Quiet(section.Text("empty")), "research-empty-" + sectionId), 22);
            foreach (var row in rows)
            {
                var id = ResearchWorkbench.RowId(row);
                var open = researchOpen.Contains(id);
                var details = researchDetails.TryGetValue(id, out var loaded) ? loaded.ToJsonString() : "";
                Add(id, row!.ToJsonString() + "/" + open + "/" + details, () => ResearchRow(row),
                    44 + 18 * row.Rows("lines").Count + (open ? 18 * (row.Rows("more").Count + 4) : 0));
            }
        }
        return items;
    }

    private static T Tagged<T>(T element, string id) where T : FrameworkElement
    {
        AutomationProperties.SetAutomationId(element, id);
        return element;
    }

    private SolidColorBrush ResearchDot(string dot) => dot switch
    {
        "working" => Paint("1E8E3E", "4CC26A"), "done" => Paint("2A78D6", "3987E5"), "warn" => Paint("B26A00", "E0A030"),
        "error" or "stopped" => Paint("C9372C", "E66767"), "idle" => Paint("B4B2A9", "5F5E5A"), _ => Paint("DEDBD4", "3A3936")
    };

    private FrameworkElement ResearchRow(JsonNode? row)
    {
        var id = ResearchWorkbench.RowId(row);
        var dot = row.Text("dot");
        var grid = new Grid
        {
            ColumnSpacing = 12, Padding = new Thickness(10, 8, 10, 8), CornerRadius = new CornerRadius(10),
            BorderThickness = new Thickness(1), BorderBrush = dot == "working" ? Accent : Line
        };
        grid.ColumnDefinitions.Add(new() { Width = GridLength.Auto });
        grid.ColumnDefinitions.Add(new() { Width = new GridLength(1, GridUnitType.Star) });
        grid.ColumnDefinitions.Add(new() { Width = GridLength.Auto });
        grid.Children.Add(new Microsoft.UI.Xaml.Shapes.Ellipse
        {
            Width = 9, Height = 9, Fill = ResearchDot(dot), VerticalAlignment = VerticalAlignment.Top, Margin = new Thickness(0, 6, 0, 0)
        });
        var main = new StackPanel { Spacing = 3 };
        var heading = new StackPanel { Orientation = Orientation.Horizontal, Spacing = 8 };
        // Panels and borders are not in the UI Automation tree: the row's id is on its title, a badge's on its text.
        var title = Heading(row.Text("title"), 13.5); title.TextWrapping = TextWrapping.Wrap;
        heading.Children.Add(Tagged(title, id));
        var badges = row.Rows("badges");
        for (var n = 0; n < badges.Count; n++)
        {
            var badge = Badge(badges[n].Text());
            if (badge.Child is TextBlock text) Tagged(text, id + "-badge-" + n);
            heading.Children.Add(badge);
        }
        main.Children.Add(heading);
        var lines = row.Rows("lines");
        for (var n = 0; n < lines.Count; n++) main.Children.Add(Tagged(Quiet(lines[n].Text()), id + "-line-" + n));
        if (row.Text("warn").Length > 0)
        {
            var warn = Text(row.Text("warn"), 12); warn.Foreground = Paint("C2412D", "EE8A78");
            main.Children.Add(Tagged(warn, id + "-warn"));
        }
        if (ResearchWorkbench.HasMore(row))
        {
            var open = researchOpen.Contains(id);
            var toggle = QuietButton("", async () =>
            {
                if (!researchOpen.Remove(id))
                {
                    researchOpen.Add(id);
                    if (row.Text("detail").Length > 0 && !researchDetails.ContainsKey(id))
                    {
                        var data = await api!.Get(Client.Org(researchOrg, "/research/item?view=1&ref=" + Client.Segment(row.Text("detail"))), lifetime.Token);
                        researchDetails[id] = data["more"]?.DeepClone() as JsonArray ?? new JsonArray();
                    }
                }
                researchPointerOver = false;  // the person asked for this change: draw it now
                DrawResearch();
            });
            toggle.Content = new TextBlock { Text = T(open ? "wb.less" : "wb.more"), FontSize = 12 };
            toggle.Foreground = Accent; toggle.Padding = new Thickness(0, 2, 0, 2);
            AutomationProperties.SetName(toggle, T(open ? "wb.less" : "wb.more"));
            main.Children.Add(Tagged(toggle, id + "-more"));
            if (open)
            {
                var more = row.Rows("more").Concat(researchDetails.TryGetValue(id, out var loaded) ? loaded : new JsonArray()).ToList();
                var details = new StackPanel { Spacing = 3, Padding = new Thickness(0, 4, 0, 0) };
                for (var n = 0; n < more.Count; n++) details.Children.Add(Tagged(Quiet(more[n].Text()), id + "-more-" + n));
                main.Children.Add(details);
            }
        }
        Grid.SetColumn(main, 1); grid.Children.Add(main);
        var buttons = new StackPanel { Spacing = 6, VerticalAlignment = VerticalAlignment.Center };
        foreach (var action in row.Rows("actions"))
            buttons.Children.Add(Tagged(ResearchButton(action), id + "-action-" + action.Text("id")));
        Grid.SetColumn(buttons, 2); grid.Children.Add(buttons);
        return grid;
    }

    private Button ResearchButton(JsonNode? action)
    {
        var path = ResearchWorkbench.ActionPath(researchOrg, action);
        var body = action?["body"]?.DeepClone() ?? new JsonObject();
        return Button(action.Text("label"), async () =>
        {
            var result = await api!.Post(path, body, lifetime.Token);
            Note(action.Text("path") == "report" && result.Text("report").Length > 0
                ? T("wb.report_written", ("path", result.Text("report"))) : T("wb.action_done"));
            researchLatest = "";  // redraw with what the action changed, even under the pointer
            researchPointerOver = false;
            await ReadResearch();
        });
    }
}
