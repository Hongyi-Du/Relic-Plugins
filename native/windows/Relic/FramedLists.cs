using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Controls;

namespace Relic;

// Panels filled from lists of items; each item has a key that holds everything it draws, and a way to build it.
// Drawing a list again keeps every child whose key did not change. The others are built a few in each frame, the first
// panel first, so that no frame holds the UI thread for long.
// 2026-12-13: the person's computer had 642 sessions to list in the monitor; drawing every row at once, and again every
// 5 s, kept the window from answering. 2026-12-20: rounds that each took their own dispatcher turn, one right after the
// other, still met in the layout of one frame; on a slow machine that frame took 285 ms (run 50721885883).
internal sealed class FramedLists
{
    internal readonly record struct Item(string Key, Func<UIElement> Build);

    private sealed class Part(Panel panel, int perFrame)
    {
        private readonly List<string> shown = [];  // the key of each child of the panel
        private IReadOnlyList<Item> items = [];
        private int next;
        internal int Count => shown.Count;
        internal bool Drawn => next >= items.Count && shown.Count <= items.Count;
        internal void Draw(IReadOnlyList<Item> wanted) { items = wanted; next = 0; }
        internal void Round()
        {
            for (var built = 0; next < items.Count; next++)
            {
                var (key, build) = items[next];
                if (next < shown.Count && shown[next] == key) continue;
                if (built++ == perFrame) return;
                var element = build();
                if (next < shown.Count) { panel.Children[next] = element; shown[next] = key; }
                else { panel.Children.Add(element); shown.Add(key); }
            }
            while (shown.Count > items.Count) { panel.Children.RemoveAt(shown.Count - 1); shown.RemoveAt(shown.Count - 1); }
        }
    }

    private readonly DispatcherTimer pump = new() { Interval = TimeSpan.FromMilliseconds(16) };
    private readonly Part[] parts;
    private readonly string name;

    internal FramedLists(string name, params (Panel Panel, int PerFrame)[] panels)
    {
        this.name = name;
        parts = panels.Select(panel => new Part(panel.Panel, panel.PerFrame)).ToArray();
        pump.Tick += (_, _) => Round();  // XAML raises it with its frames: one round, then one frame draws it
    }

    internal Action? Finished;  // called each time every list is drawn
    internal bool Drawn => parts.All(part => part.Drawn);
    internal int Count(int part) => parts[part].Count;

    internal void Draw(int part, IReadOnlyList<Item> items) { parts[part].Draw(items); pump.Start(); }
    internal void Stop() => pump.Stop();

    internal void Round()
    {
        using var timing = PerformanceTrace.Measure(name + ".round");
        parts.FirstOrDefault(part => !part.Drawn)?.Round();
        if (!Drawn) return;
        pump.Stop(); Finished?.Invoke();
    }
}
