using System.Collections.ObjectModel;
using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Controls;
using Microsoft.UI.Xaml.Media;

namespace Relic;

// The ListView owns both virtualization and its one native scrolling viewport.
// Row factories remain data until a real ListView container enters that viewport.
internal sealed class NativeChatList : Grid
{
    private sealed class Entry(VirtualRows.Row row, string? identity)
    {
        internal VirtualRows.Row Row = row;
        internal string? Identity = identity;
        internal int Version;
        // How high the row was when it was last drawn, and how wide the list was then. It takes that place when it comes
        // back into the view, so building it again moves nothing.
        internal double DrawnHeight, DrawnWidth;
        internal int Index;
    }
    private sealed record Mounted(Entry Entry, int Version);
    // The room a built row takes. The panel lays rows out from the first one it has, so a row above the view that
    // answered with another height moved every row on the screen. The panel gave away the ones that left the view, and
    // they were drawn again once the view had followed. When the wheel had moved the view in the same layout, the panel
    // also gave away the row it had just measured. Nobody heard of its new height, the view did not follow, and the chat
    // jumped back by the difference (691 px at a message of 2,000 px, each time a fast turn of the wheel came to it).
    // Such a row now keeps its room in that layout, and the list changes the room and the view together (LetRowsGrow).
    private sealed class RowRoom : Panel
    {
        private readonly NativeChatList list;
        private readonly UIElement content;
        internal readonly Entry Entry;
        internal readonly Border Host;
        // The height the panel was told, and the height the row wants.
        internal double Given { get; private set; }
        internal double Wanted { get; private set; }
        private bool measured;
        private long changedAt;
        // The text of a long message comes in steps, each with another height. Only one that has lasted is worth remembering.
        internal bool Settled => measured && System.Diagnostics.Stopwatch.GetElapsedTime(changedAt).TotalMilliseconds > 250;
        // Changes of the height that the view has followed already, until the size change is reported.
        internal double Followed;
        internal RowRoom(NativeChatList list, Border host, Entry entry, double given, UIElement content)
        {
            this.list = list; this.content = content; Host = host; Entry = entry; Given = Wanted = given;
            UseLayoutRounding = false; Children.Add(content);
        }
        internal void Grow(double change) { Given += change; InvalidateMeasure(); }
        protected override Windows.Foundation.Size MeasureOverride(Windows.Foundation.Size available)
        {
            content.Measure(new(available.Width, double.PositiveInfinity));
            if (Math.Abs(content.DesiredSize.Height - Wanted) >= .25) changedAt = System.Diagnostics.Stopwatch.GetTimestamp();
            Wanted = content.DesiredSize.Height; measured = true;
            if (Math.Abs(Wanted - Given) < .25 || !list.KeepsRoom(this)) Given = Wanted;
            return new(content.DesiredSize.Width, Given);
        }
        protected override Windows.Foundation.Size ArrangeOverride(Windows.Foundation.Size final)
        {
            content.Arrange(new(0, 0, final.Width, Math.Max(final.Height, Wanted)));
            return final;
        }
    }
    private sealed record BuildWork(Border Host, Entry Entry, int Version);
    private enum PositionKind { Latest, Reading, First }
    private sealed class Position(PositionKind kind, string? key, double top,
        Func<bool> isCurrent, Func<bool> isReady, string view, long inputGeneration)
    {
        internal readonly PositionKind Kind = kind;
        internal readonly string? Key = key;
        internal readonly double Top = top;
        internal readonly Func<bool> IsCurrent = isCurrent, IsReady = isReady;
        internal readonly string View = view;
        internal readonly long InputGeneration = inputGeneration;
        internal readonly TaskCompletionSource<bool> Completion = new(TaskCreationOptions.RunContinuationsAsynchronously);
        internal Entry? RequestedEntry;
        internal int Corrections;
        internal long ConfirmAfter;
        internal bool Settled;
        internal bool CorrectionPending, CorrectionCompleted;
        // Where the last correction asked the viewport to go. A ViewChanged
        // from an earlier scroll can arrive before that correction lands.
        internal double? CorrectionTarget;
        // When the last correction was asked for (see CheckPosition).
        internal long CorrectionAt;
        internal readonly long StartedAt = System.Diagnostics.Stopwatch.GetTimestamp();
        // The seek went to a row above the reading row (see SeekIndex), and
        // whether the reading row itself was then sought as a fallback.
        internal bool SeekedAbove, SeekedRow;
        internal int SeekIndex = -1, Walks, Reseeks;
        internal long SeekAt;
        // The row the seek went to has been seen near the view: the seek's
        // own view change has happened (see SeekLanded).
        internal bool SeekLanded;
        // CI evidence: what the last check that did nothing waited for.
        internal string? Waiting;
        // Since when the reading row has been missing from the realized rows.
        internal long UnrealizedAt;
        // Downward steps of a row taller than the view (see CheckPosition).
        internal int Steps;
        internal (double Width, double Height, double RowWidth, double RowHeight, double ContentTop)? LastGeometry;
    }

    private readonly ListView list = new()
    {
        SelectionMode = ListViewSelectionMode.None, IsItemClickEnabled = false,
        HorizontalAlignment = HorizontalAlignment.Stretch, VerticalAlignment = VerticalAlignment.Stretch,
        HorizontalContentAlignment = HorizontalAlignment.Stretch,
        Padding = new Thickness(0), BorderThickness = new Thickness(0), UseLayoutRounding = false,
        IsTabStop = false
    };
    private ObservableCollection<Entry> entries = [];
    private readonly Dictionary<Border, Mounted> mounted = [];
    private readonly HashSet<Border> placing = [];
    private readonly Dictionary<string, string> identities = [];
    private readonly Queue<BuildWork> builds = [];
    private readonly DispatcherTimer pump = new() { Interval = TimeSpan.FromMilliseconds(16) };
    private bool roundQueued;
    private readonly Microsoft.UI.Dispatching.DispatcherQueue dispatcher;
    private Position? position;
    private int revision, committed = -1, completionQueued;
    private bool commitQueued, checkQueued, listening, topChanged;
    private int keptRows;
    private string committedView = "";
    private string committedPresentationContext = "";
    private double spacing;
    private Thickness contentPadding;
    private double contentMaxWidth = 920;
    private static int pendingBuilds;

    internal new VirtualRows.RowCollection Children { get; }
    internal event Action? ItemsReplacing;
    internal event Action? PositionEnded;
    internal event Action<ScrollViewer>? ViewportReady;
    internal ScrollViewer? Viewport { get; private set; }
    internal string ViewIdentity { get; set; } = "";
    internal string PresentationContext { get; set; } = "";
    internal string TraceName { get; set; } = "conversation";
    internal int Realized => mounted.Count;
    internal static int PendingBuilds => Volatile.Read(ref pendingBuilds);
    internal bool ReadingAnchorRestorePending => position is { Kind: PositionKind.Reading or PositionKind.First };
    internal Func<long> CaptureSeekInputGeneration { get; set; } = static () => 0;
    internal long? PendingSeekInputGeneration => position is { } intent && intent.IsCurrent()
        && intent.View == ViewIdentity && !(intent.Kind == PositionKind.Latest && IsLastPositionSettled)
        ? intent.InputGeneration : null;
    internal Thickness ContentPadding
    {
        get => contentPadding;
        set { contentPadding = value; ConfigurePresenter(); }
    }
    internal double ContentMaxWidth
    {
        get => contentMaxWidth;
        set { contentMaxWidth = value; ConfigurePresenter(); }
    }
    internal double Spacing
    {
        get => spacing;
        set
        {
            spacing = value;
            foreach (var host in mounted.Keys) host.Margin = new Thickness(0, 0, 0, spacing);
            if (list.Header is FrameworkElement top) top.Margin = new Thickness(0, 0, 0, spacing);
        }
    }

    // Content above the rows that is not one of them: the "load older" control.
    // The list header is not an item, so the message being read, not this
    // control, is the reading anchor when an older page goes in above it.
    internal FrameworkElement? TopContent
    {
        get => list.Header as FrameworkElement;
        set
        {
            if (value != null) value.Margin = new Thickness(0, 0, 0, spacing);
            if (ReferenceEquals(list.Header, value)) return;
            if (list.Header is FrameworkElement old)
            {
                old.SizeChanged -= HeaderSizeChanged;
                // Removing it moves the rows below it up by its whole slot.
                if (old.IsLoaded) KeepRowsOnScreen(old, -(old.ActualHeight + old.Margin.Top + old.Margin.Bottom));
            }
            if (value != null) value.SizeChanged += HeaderSizeChanged;
            list.Header = value; topChanged = true;
        }
    }

    internal NativeChatList()
    {
        dispatcher = DispatcherQueue;
        Children = new(() =>
        {
            revision++;
            if (commitQueued) return;
            commitQueued = true;
            dispatcher.TryEnqueue(Microsoft.UI.Dispatching.DispatcherQueuePriority.Low, () =>
            { commitQueued = false; Commit(); });
        });
        // Rows are not scroll anchor candidates. During a far scroll the
        // ScrollViewer could pick a row whose container the panel then recycled
        // for another item, and shifted the view by that item's position (a
        // scroll to the top stopped 272 px down). Naming the row being read as
        // the anchor fed back into the panel's estimates instead (a restore
        // grew the extent to 1.2 million px and never settled). Rows that
        // change height above the viewport are offset in KeepRowsOnScreen.
        list.ItemTemplate = XamlTemplates.Load<DataTemplate>(
            "<DataTemplate xmlns='http://schemas.microsoft.com/winfx/2006/xaml/presentation'>" +
            "<Border HorizontalAlignment='Stretch' UseLayoutRounding='False'/></DataTemplate>");
        // KeepScrollOffset turns off the panel's own "maintain viewport" tracking.
        // That tracking generates from a remembered row index; once the index fell
        // outside the realized rows (a long chat, an older page, a far scroll),
        // ContainerManager::PlaceInValidElements failed fast (E_UNEXPECTED,
        // 0xC000027B) and took the app down. The ScrollViewer's anchoring and the
        // position intents below keep the latest row and the reading row in place.
        list.ItemsPanel = XamlTemplates.Load<ItemsPanelTemplate>(
            "<ItemsPanelTemplate xmlns='http://schemas.microsoft.com/winfx/2006/xaml/presentation'>" +
            "<ItemsStackPanel ItemsUpdatingScrollMode='KeepScrollOffset' CacheLength='0.5'/></ItemsPanelTemplate>");
        var itemStyle = new Style(typeof(ListViewItem));
        itemStyle.Setters.Add(new Setter(Control.PaddingProperty, new Thickness(0)));
        itemStyle.Setters.Add(new Setter(FrameworkElement.MinHeightProperty, 0d));
        itemStyle.Setters.Add(new Setter(Control.HorizontalContentAlignmentProperty, HorizontalAlignment.Stretch));
        itemStyle.Setters.Add(new Setter(Control.VerticalContentAlignmentProperty, VerticalAlignment.Top));
        itemStyle.Setters.Add(new Setter(UIElement.IsTabStopProperty, false));
        list.ItemContainerStyle = itemStyle;
        foreach (var key in new[] { "ListViewItemBackground", "ListViewItemBackgroundPointerOver", "ListViewItemBackgroundPressed" })
            list.Resources[key] = new SolidColorBrush(Microsoft.UI.Colors.Transparent);
        ScrollViewer.SetHorizontalScrollMode(list, ScrollMode.Disabled);
        ScrollViewer.SetHorizontalScrollBarVisibility(list, ScrollBarVisibility.Disabled);
        ScrollViewer.SetVerticalScrollBarVisibility(list, ScrollBarVisibility.Auto);
        list.ItemsSource = entries;
        list.ContainerContentChanging += ContainerChanging;
        list.Loaded += (_, _) => BindViewport();
        string? lastLayout = null;
        list.LayoutUpdated += (_, _) =>
        {
            if (WheelLog != null && Followed != null && Viewport is { } logged) // temporary
            {
                var line = $"layout view {logged.VerticalOffset:F1} of {logged.ScrollableHeight:F1} {Followed} {Where(Followed, logged)} rows {First(logged)} pending {pendingShift:F2} keeping " + string.Join(" ", keeping.Select(room => $"{room.Entry.Row.Key}#{room.Entry.Index}:{room.Given:F1}>{room.Wanted:F1}")) + $" first {firstInView?.Index}";
                if (line != lastLayout) WheelLog.Add(lastLayout = line);
            }
            ApplyPendingShift();
            if ((panel ??= list.ItemsPanelRoot as ItemsStackPanel)?.FirstVisibleIndex is >= 0 and var first && first < entries.Count)
                firstInView = entries[first];
            if (position != null) QueuePositionCheck();
        };
        base.Children.Add(list);
        pump.Tick += (_, _) => BuildNext();
        Loaded += (_, _) =>
        {
            if (!listening) { PresentationPreparation.Completed += PreparationCompleted; listening = true; }
            BindViewport();
        };
        Unloaded += (_, _) =>
        {
            StopFollowingLast();
            if (listening) { PresentationPreparation.Completed -= PreparationCompleted; listening = false; }
            pump.Stop();
            while (builds.TryDequeue(out _)) Interlocked.Decrement(ref pendingBuilds);
            foreach (var host in mounted.Keys.ToArray()) Release(host);
        };
    }

    private static T? Find<T>(DependencyObject root) where T : DependencyObject
    {
        if (root is T match) return match;
        for (var index = 0; index < VisualTreeHelper.GetChildrenCount(root); index++)
            if (Find<T>(VisualTreeHelper.GetChild(root, index)) is { } child) return child;
        return null;
    }

    private void BindViewport()
    {
        ConfigurePresenter();
        var viewport = Find<ScrollViewer>(list);
        if (viewport == null || ReferenceEquals(viewport, Viewport)) return;
        if (Viewport != null)
        {
            Viewport.ViewChanged -= ViewChanged;
            Viewport.SizeChanged -= ViewSizeChanged;
        }
        Viewport = viewport; viewport.IsTabStop = true;
        viewport.ViewChanged += ViewChanged; viewport.SizeChanged += ViewSizeChanged;
        ViewportReady?.Invoke(viewport);
        QueuePositionCheck();
    }

    // Set by the conversation for a touch or touchpad pan it attributed to the
    // person. The ScrollViewer also raises DirectManipulationStarted for the
    // list's own scrolls, so that event alone cannot say whose gesture it is.
    private bool userPanning;
    internal bool UserPanning
    {
        get => userPanning;
        set { userPanning = value; if (value) pendingShift = 0; }
    }
    private double pendingShift;
    private ItemsStackPanel? panel;
    // The first row in the view when the list was last laid out, and the rows above it that keep their room.
    private Entry? firstInView;
    private readonly List<RowRoom> keeping = [];

    private bool KeepsRoom(RowRoom room)
    {
        if (firstInView is not { } first || room.Entry.Index > first.Index || userPanning || Viewport == null
            || position is { Kind: PositionKind.Latest }) return false;
        if (!keeping.Contains(room)) keeping.Add(room);
        return true;
    }

    // The room of these rows and the view change before the same layout: ChangeView without an animation tells the panel
    // the new place at once. Returns how much taller they became.
    // The panel starts that layout from the places its rows had. Where none of them is in the new view, it gives them all
    // away and guesses which rows belong there: the text of a long message had come, the message grew by 1,963 px right
    // above the one being read, and the list came out fifteen rows further down. So the rows grow by half a view at a
    // time, each time in a layout of its own, all of them before the next frame.
    private double LetRowsGrow(ScrollViewer viewport)
    {
        // Given away meanwhile: the panel never heard of the new height, so nothing moved.
        keeping.RemoveAll(room => !ReferenceEquals(room.Host.Child, room));
        var step = viewport.ViewportHeight / 2; var left = step; var grown = 0d;
        // WinUI takes 250 layouts in a row for a cycle and ends the App. Such rows grow at once, and the view follows
        // when the panel has laid them out (KeepRowsOnScreen).
        var tooMuch = keeping.Sum(room => Math.Abs(room.Wanted - room.Given)) > step * 24;
        foreach (var room in keeping)
        {
            var change = room.Wanted - room.Given; var top = room.Host.IsLoaded ? Bounds(room.Host, viewport).Top : 0;
            if (top < 0 && !tooMuch)
            {
                change = Math.Clamp(change, -left, left); left -= Math.Abs(change);
                room.Followed += change; grown += change;
            }
            LayoutFeedback.Note("chat:row_height", change, top);
            if (change != 0) room.Grow(change);
        }
        keeping.RemoveAll(room => Math.Abs(room.Wanted - room.Given) < .25);
        return grown;
    }

    // ItemsStackPanel's KeepItemsInView did this itself (and failed fast, see
    // the panel template): a row that starts above the viewport and is built or
    // changes height moves every row below it by the same amount. That includes
    // a row cut by the top edge: its own top stays put, so the message under it,
    // the one being read, moved (a restored position slid up 72 px when the row
    // above it finished building). Move the view with it, in the same layout,
    // so what the person reads stays put. Not while following the latest
    // message (the bottom edge is anchored then), and not during a touch or
    // touchpad pan, where a ChangeView would end the person's own gesture.
    private void KeepRowsOnScreen(FrameworkElement element, double delta)
    {
        if (Math.Abs(delta) < .25 || userPanning || Viewport is not { } viewport || !element.IsLoaded
            || position is { Kind: PositionKind.Latest }) return;
        var top = Bounds(element, viewport).Top;
        LayoutFeedback.Note("chat:row_height", delta, top);
        if (top < 0) pendingShift += delta;
    }

    private void ApplyPendingShift()
    {
        if (pendingShift == 0 && keeping.Count == 0 || Viewport is not { } viewport) return;
        var grown = keeping.Count > 0 ? LetRowsGrow(viewport) : 0;
        var shift = pendingShift + grown; pendingShift = 0;
        if (userPanning || shift == 0) return;
        // A seek's own view change is still pending: a ChangeView now would
        // replace it, and the seek repositions every row anyway. That holds for
        // any seek, the reading row's own too: a shift computed from the view
        // before the seek undid it, and the row it had brought in was gone.
        if (position is { SeekIndex: >= 0, SeekLanded: false } seeking && !SeekLanded(seeking, viewport)
            && System.Diagnostics.Stopwatch.GetElapsedTime(seeking.SeekAt).TotalMilliseconds < 1000) return;
        // The list is only that long after its next layout: the view follows then.
        if (grown > 0 && RequestedOffset(viewport) + shift > viewport.ScrollableHeight) { pendingShift = shift; return; }
        PerformanceTrace.Count(TraceName + ".list.keep_rows_on_screen", shift);
        LayoutFeedback.Note("chat:shift", shift, viewport.VerticalOffset);
        WheelLog?.Add($"shift {shift:F1} (kept {grown:F1}) view {viewport.VerticalOffset:F1} of {viewport.ScrollableHeight:F1} asked {requestedOffset:F1}"); // temporary
        RequestOffset(viewport, RequestedOffset(viewport) + shift);
        // A correction still on its way moves with the rows too.
        if (position is { CorrectionPending: true } pending) pending.CorrectionTarget = requestedOffset;
    }

    // Where this list's own last ChangeView asked the view to go, until the
    // view gets there. VerticalOffset still shows the old place meanwhile, and
    // a second ChangeView computed from it replaced the first: a row shift
    // during a reading correction lost the correction, its final ViewChanged
    // never came, and the restore (and every older page after it) waited forever.
    private double? requestedOffset;
    private long requestedAt;
    private double RequestedOffset(ScrollViewer viewport)
    {
        if (requestedOffset is { } requested
            && System.Diagnostics.Stopwatch.GetElapsedTime(requestedAt).TotalMilliseconds < 250) return requested;
        requestedOffset = null;
        return viewport.VerticalOffset;
    }
    private bool RequestOffset(ScrollViewer viewport, double offset)
    {
        var target = Math.Clamp(offset, 0, viewport.ScrollableHeight);
        WheelLog?.Add($"ask {offset:F1} -> {target:F1} view {viewport.VerticalOffset:F1} of {viewport.ScrollableHeight:F1}"); // temporary
        requestedOffset = target; requestedAt = System.Diagnostics.Stopwatch.GetTimestamp();
        if (viewport.ChangeView(null, target, null, true)) return true;
        requestedOffset = null;
        return false;
    }

    private void ConfigurePresenter()
    {
        if (Find<ItemsPresenter>(list) is not { } presenter) return;
        presenter.Padding = contentPadding; presenter.MaxWidth = contentMaxWidth;
        presenter.HorizontalAlignment = HorizontalAlignment.Center;
    }

    // Optional per-draw identity: unchanged content can keep its actual subtree.
    // The caller owns semantic versions; factory delegate identity is not a diff.
    internal void SetPresentationIdentity(string key, string identity) => identities[key] = identity;

    internal void Commit()
    {
        if (committed == revision && committedView == ViewIdentity && committedPresentationContext == PresentationContext) return;
        using var timing = PerformanceTrace.Measure("conversation.list.commit");
        ItemsReplacing?.Invoke();
        var sameView = committedView == ViewIdentity;
        var samePresentation = committedPresentationContext == PresentationContext;
        // Another chat's rows go away now; none may keep the focus (see ReleaseRowFocus).
        if (!sameView) { ReleaseRowFocus(); StopFollowingLast(); }
        Dictionary<string, Entry> previous = sameView ? entries.Where(entry => entry.Row.Key != null)
            .GroupBy(entry => entry.Row.Key!).ToDictionary(group => group.Key, group => group.First()) : [];
        var next = new List<Entry>(Children.Count);
        var changed = new HashSet<Entry>();
        foreach (var row in Children)
        {
            var identity = row.Key != null && identities.TryGetValue(row.Key, out var value) ? value : null;
            if (row.Key != null && previous.Remove(row.Key, out var retained))
            {
                var unchanged = samePresentation && identity != null && retained.Identity == identity;
                retained.Row = row; retained.Identity = identity;
                if (!unchanged) { retained.Version++; changed.Add(retained); }
                if (!samePresentation) retained.DrawnHeight = 0;
                next.Add(retained);
            }
            else next.Add(new Entry(row, identity));
        }
        identities.Clear();
        keptRows = 0;
        if (sameView && !topChanged)
            while (keptRows < entries.Count && keptRows < next.Count && ReferenceEquals(entries[keptRows], next[keptRows])
                && !changed.Contains(next[keptRows])) keptRows++;
        topChanged = false;
        committed = revision; committedView = ViewIdentity; committedPresentationContext = PresentationContext;
        // Another chat is cleared and filled row by row; its latest-row intent
        // asks for the last row before the first layout. Older pages are
        // inserted row by row above the rows on screen, and the reading intent
        // brings the message being read back to where it was.
        if (!sameView) { entries.Clear(); firstInView = null; }
        var wanted = next.ToHashSet();
        for (var index = entries.Count - 1; index >= 0; index--)
            if (!wanted.Contains(entries[index])) entries.RemoveAt(index);
        var existing = entries.ToHashSet();
        for (var index = 0; index < next.Count; index++)
        {
            var entry = next[index];
            if (index < entries.Count && ReferenceEquals(entries[index], entry)) continue;
            if (existing.Contains(entry)) entries.Move(entries.IndexOf(entry), index);
            else { entries.Insert(index, entry); existing.Add(entry); }
        }
        for (var index = 0; index < entries.Count; index++) entries[index].Index = index;
        foreach (var (host, binding) in mounted.ToArray())
        {
            if (!wanted.Contains(binding.Entry)) { Release(host); continue; }
            host.Tag = binding.Entry.Row;
            if (changed.Contains(binding.Entry)) QueueBuild(host, binding.Entry);
        }
        ConfigurePresenter(); QueuePositionCheck();
    }

    internal static List<string>? WheelLog; // temporary
    internal static string? Followed; // temporary
    internal string Where(string? key, ScrollViewer viewport) // temporary
    {
        foreach (var (host, binding) in mounted) if (binding.Entry.Row.Key == key && host.IsLoaded) { var box = Bounds(host, viewport); return $"{box.Top:F2}..{box.Bottom:F2}{(host.Child == null ? "?" : "")}"; }
        return "none";
    }
    private string First(ScrollViewer viewport) // temporary: the realized rows, from the first to the last
    {
        var rows = mounted.Where(item => item.Key.IsLoaded).Select(item => (item.Value.Entry.Index, Box: Bounds(item.Key, viewport))).OrderBy(item => item.Index).ToArray();
        return rows.Length == 0 ? "none" : $"{rows[0].Index}@{rows[0].Box.Top:F0}..{rows[^1].Index}@{rows[^1].Box.Bottom:F0} ({rows.Length})";
    }
    // Whether the last commit can have moved this row: it changed the row, or something above it.
    internal bool MovedByCommit(string key)
    {
        for (var index = 0; index < keptRows; index++) if (entries[index].Row.Key == key) return false;
        return true;
    }

    private void ContainerChanging(ListViewBase sender, ContainerContentChangingEventArgs args)
    {
        if (args.ItemContainer.ContentTemplateRoot is not Border host)
        {
            if (!args.InRecycleQueue && args.Phase == 0) args.RegisterUpdateCallback(ContainerChanging);
            return;
        }
        args.Handled = true;
        if (args.InRecycleQueue) { Release(host); return; }
        if (args.Item is not Entry entry) return;
        QueueBuild(host, entry);
    }

    private void QueueBuild(Border host, Entry entry)
    {
        if (mounted.TryGetValue(host, out var old) && ReferenceEquals(old.Entry, entry) && old.Version == entry.Version) return;
        if (old == null) host.SizeChanged += HostSizeChanged; else RememberHeight(host, old.Entry);
        // A container placed for another item: its next size change is that
        // placement, not a row on the page growing (see KeepRowsOnScreen).
        if (old == null || !ReferenceEquals(old.Entry, entry)) placing.Add(host);
        mounted[host] = new(entry, entry.Version);
        // The same row drawn anew keeps the room it has until then.
        var place = old != null && ReferenceEquals(old.Entry, entry) && host.Child is RowRoom { Given: > 0 } room ? room.Given : PlaceHeight(entry);
        host.Child = null; host.Tag = entry.Row; host.MinHeight = place;
        host.Margin = new Thickness(0, 0, 0, spacing);
        builds.Enqueue(new(host, entry, entry.Version)); Interlocked.Increment(ref pendingBuilds);
        QueueRound();
    }

    // The room a row gets until it is built, and what it took when it was last drawn.
    private double PlaceHeight(Entry entry) =>
        entry.DrawnHeight > 0 && entry.DrawnWidth == list.ActualWidth ? entry.DrawnHeight : entry.Row.Estimate;
    private void RememberHeight(Border host, Entry entry)
    {
        if (host.Child is not RowRoom { Settled: true, Wanted: > 0 } room) return;
        entry.DrawnHeight = room.Wanted; entry.DrawnWidth = list.ActualWidth;
    }

    // Rows are built in rounds: one on every tick of the pump, and in between
    // the next one as soon as the UI thread has nothing else to do. The pump
    // alone made them wait: XAML raises its ticks with its frames, and a screen
    // of fourteen one-line messages took four rounds, 150 ms of its 839 ms
    // waiting (run 50706970331, 30-50 ms a frame). The rounds in between have
    // low priority. At normal priority a chain of them let no window message
    // through until it ended, input included, nor the position check (measured
    // with a message-only window: none of the messages of a 20 ms timer in
    // 600 ms; at low priority each came through after one round at most).
    private void QueueRound()
    {
        if (builds.Count == 0) return;
        if (!pump.IsEnabled) pump.Start();
        if (roundQueued) return;
        roundQueued = dispatcher.TryEnqueue(Microsoft.UI.Dispatching.DispatcherQueuePriority.Low, () =>
        {
            roundQueued = false;
            if (builds.Count == 0) return;
            try { BuildNext(); }
            finally { QueueRound(); }
        });
    }

    private void Release(Border host)
    {
        if (mounted.Remove(host, out var old)) RememberHeight(host, old.Entry);
        placing.Remove(host); host.SizeChanged -= HostSizeChanged;
        host.Tag = null; host.Child = null;
    }

    private void BuildNext()
    {
        var started = System.Diagnostics.Stopwatch.GetTimestamp();
        var built = 0;
        while (builds.TryDequeue(out var work))
        {
            var valid = mounted.TryGetValue(work.Host, out var binding)
                && ReferenceEquals(binding.Entry, work.Entry) && binding.Version == work.Version;
            try
            {
                if (!valid) continue;
                using var timing = PerformanceTrace.Measure("conversation.list.row.build");
                var row = work.Entry.Row.Build();
                work.Host.Child = new RowRoom(this, work.Host, work.Entry, work.Host.MinHeight, row); work.Host.MinHeight = 0;
                PerformanceTrace.Track("ChatRow", row);
                built++;
            }
            finally { Interlocked.Decrement(ref pendingBuilds); PresentationPreparation.NotifyCompletion(); }
            // Bound both elapsed construction and count. Cheap event rows do
            // not each need an entire frame; rich rows retain an input yield.
            // A 12 ms budget still leaves each frame far below the 250 ms limit,
            // and the visible tail of a chat is built in one or two frames.
            if (built >= 8 || System.Diagnostics.Stopwatch.GetElapsedTime(started).TotalMilliseconds >= 12) break;
        }
        if (builds.Count == 0) pump.Stop();
        QueuePositionCheck();
    }

    internal Border? TryGetRealizedRow(int index)
    {
        if (index < 0 || index >= entries.Count) return null;
        return (list.ContainerFromIndex(index) as ListViewItem)?.ContentTemplateRoot as Border;
    }

    // The message to keep in place while an older page goes in above. A row
    // waiting to be built counts as well: it holds its place, and its own top
    // does not move when it is built (the rows below it do). Preferring built
    // rows read the first built one further down while the row above it was
    // still unbuilt; that row then grew 70 px and moved it. Without them, a
    // view of unbuilt rows had no anchor at all and the page opened at its
    // first row. With drawn, only a row whose content is on the page counts.
    internal VirtualRows.ReadingAnchor? ReadVisibleAnchor(ScrollViewer viewport, bool drawn = false)
    {
        // Everything inserted goes above every row in view, so keeping any one
        // of them in place keeps them all. Take the first row that starts in
        // the view: a row cut by the top edge has to be moved down past its
        // own height, and a 1356 px row sent that far left the panel's realized
        // range and never came back. Only when one row covers the whole view
        // is the row cut by the top edge kept.
        VirtualRows.ReadingAnchor? first = null, cut = null;
        foreach (var (host, binding) in mounted)
        {
            // A container just placed for another row may not have moved there yet.
            if (binding.Entry.Row.Key is not { } key || !(ReadyHost(host) || !drawn && PlacedHost(host))) continue;
            // Paging controls and date separators may disappear when older
            // data arrives. Preserve a real timeline item the person reads.
            if (!key.StartsWith("message:", StringComparison.Ordinal)
                && !key.StartsWith("item:", StringComparison.Ordinal)
                && !key.StartsWith("transcript:", StringComparison.Ordinal)) continue;
            var bounds = Bounds(host, viewport);
            if (bounds.Bottom <= 0 || bounds.Top >= viewport.ViewportHeight) continue;
            if (bounds.Top >= 0) { if (first == null || bounds.Top < first.ViewportTop) first = new(key, bounds.Top); }
            else if (cut == null || bounds.Top < cut.ViewportTop) cut = new(key, bounds.Top);
        }
        return first ?? cut;
    }

    // For tests that follow the text on the screen.
    internal Dictionary<object, (double Top, double Bottom)> DrawnRows(ScrollViewer viewport)
    {
        var rows = new Dictionary<object, (double Top, double Bottom)>();
        foreach (var (host, binding) in mounted)
        {
            if (!ReadyHost(host)) continue;
            var bounds = Bounds(host, viewport);
            if (bounds.Bottom > 0 && bounds.Top < viewport.ViewportHeight) rows[binding.Entry] = (bounds.Top, bounds.Bottom);
        }
        return rows;
    }

    internal VirtualRows.ReadingAnchor? ReadAnchor(ScrollViewer viewport, string key)
    {
        var index = entries.ToList().FindIndex(entry => entry.Row.Key == key);
        var host = TryGetRealizedRow(index);
        if (host == null || !ReadyHost(host)) return null;
        var bounds = Bounds(host, viewport);
        return bounds.Bottom > 0 && bounds.Top < viewport.ViewportHeight ? new(key, bounds.Top) : null;
    }

    private static bool ReadyHost(Border host) => host is { IsLoaded: true, Child: not null, ActualHeight: > 0, ActualWidth: > 0 };
    private bool PlacedHost(Border host) => host is { IsLoaded: true, ActualHeight: > 0, ActualWidth: > 0 } && !placing.Contains(host);
    private static Windows.Foundation.Rect Bounds(FrameworkElement host, ScrollViewer viewport) =>
        host.TransformToVisual(viewport).TransformBounds(new(0, 0, host.ActualWidth, host.ActualHeight));

    internal void FollowLastIntoView(ScrollViewer viewport, Func<bool> isCurrent, Func<bool> isContentReady)
        => StartPosition(PositionKind.Latest, null, 0, isCurrent, isContentReady);

    internal Task<bool> RestoreReadingAnchorAsync(VirtualRows.ReadingAnchor anchor, ScrollViewer viewport,
        Func<bool> isCurrent, Func<bool> isContentReady)
        => StartPosition(PositionKind.Reading, anchor.Key, anchor.ViewportTop, isCurrent, isContentReady);

    internal Task<bool> RestoreFirstIntoViewAsync(ScrollViewer viewport, Func<bool> isCurrent, Func<bool> isContentReady)
        => StartPosition(PositionKind.First, null, contentPadding.Top, isCurrent, isContentReady);

    private Task<bool> StartPosition(PositionKind kind, string? key, double top, Func<bool> isCurrent, Func<bool> isReady)
    {
        Commit(); StopFollowingLast();
        if (entries.Count == 0 || !isCurrent()) return Task.FromResult(false);
        var intent = position = new(kind, key, top, isCurrent, isReady, ViewIdentity, CaptureSeekInputGeneration());
        SetRestoreCache(kind == PositionKind.Reading);
        // A chat that was just filled starts at its top. Ask for its last row
        // before the first layout, so the panel realizes the newest rows rather
        // than building the oldest ones first and seeking afterwards.
        // The usual check still runs afterwards and seeks again if this did not land.
        if (kind == PositionKind.Latest && TryGetRealizedRow(entries.Count - 1) == null)
        {
            TracePosition(intent, "seek_early");
            ScrollRowIntoView(entries[^1], ScrollIntoViewAlignment.Default);
        }
        QueuePositionCheck();
        return intent.Completion.Task;
    }

    internal void StopFollowingLast()
    {
        if (position is { } ended)
        {
            if (ended.Kind != PositionKind.Latest) TracePosition(ended, "cleared");
            EndPosition(ended, false);
        }
    }

    private void HostSizeChanged(object sender, SizeChangedEventArgs args)
    {
        // A row that changed height moves the bottom; following it again is
        // not a repeat of the previous correction.
        var placed = sender is Border placedHost && placing.Remove(placedHost);
        if (WheelLog is { } wheelLog && sender is Border loggedHost && Viewport is { } loggedView)  // temporary
        {
            var binding = mounted.GetValueOrDefault(loggedHost); var box = loggedHost.IsLoaded ? Bounds(loggedHost, loggedView) : default;
            wheelLog.Add($"size {binding?.Entry.Row.Key}#{binding?.Entry.Index} {args.PreviousSize.Height:F1} -> {args.NewSize.Height:F1} top {box.Top:F1} bottom {box.Bottom:F1} estimate {binding?.Entry.Row.Estimate:F1} built {loggedHost.Child != null}{(placed ? " PLACED" : "")} followed {(loggedHost.Child as RowRoom)?.Followed:F1} view {loggedView.VerticalOffset:F1}");
        }
        var followed = 0d;
        if (sender is Border { Child: RowRoom room }) { followed = room.Followed; room.Followed = 0; }
        if (position is { Kind: PositionKind.Latest } follow) { follow.Corrections = 0; follow.LastGeometry = null; }
        else if (!placed && sender is Border host && args.PreviousSize.Height > 0)
            KeepRowsOnScreen(host, args.NewSize.Height - args.PreviousSize.Height - followed);
        QueuePositionCheck();
    }
    private void HeaderSizeChanged(object sender, SizeChangedEventArgs args)
    {
        // The header sits above every row: it appearing or changing height
        // moves the rows on screen when the view is below it. Appearing, it
        // also brings its margin.
        if (sender is not FrameworkElement header) return;
        var delta = args.NewSize.Height - args.PreviousSize.Height;
        if (args.PreviousSize.Height == 0) delta += header.Margin.Top + header.Margin.Bottom;
        LayoutFeedback.Note("chat:header", delta);
        KeepRowsOnScreen(header, delta);
    }
    private void ViewChanged(object? sender, ScrollViewerViewChangedEventArgs args)
    {
        // The last request landing ends it, also in the middle of a turn of
        // the wheel: the turn goes on from there. Waiting for the view to come
        // to rest sent every further shift back to the place of the first one,
        // and a fast turn up through messages not drawn before hardly moved
        // the chat. An earlier view change's ViewChanged can arrive while the
        // last request is still on its way.
        // A view change ending elsewhere well after the request (the person's
        // wheel, another ChangeView) replaced it.
        if (requestedOffset is { } requested && sender is ScrollViewer viewport
            && (Math.Abs(viewport.VerticalOffset - requested) <= 1 || !args.IsIntermediate
                && System.Diagnostics.Stopwatch.GetElapsedTime(requestedAt).TotalMilliseconds > 100)) requestedOffset = null;
        if (args.IsIntermediate) return;
        if (position is { CorrectionPending: true } intent)
        {
            intent.CorrectionPending = false;
            intent.CorrectionCompleted = true;
        }
        QueuePositionCheck();
    }
    private void ViewSizeChanged(object sender, SizeChangedEventArgs args)
    {
        if (position is { Kind: PositionKind.Latest } follow) { follow.Corrections = 0; follow.LastGeometry = null; follow.Settled = false; }
        QueuePositionCheck();
    }
    private void PreparationCompleted()
    {
        if (Interlocked.Exchange(ref completionQueued, 1) != 0) return;
        if (!dispatcher.TryEnqueue(() => { Interlocked.Exchange(ref completionQueued, 0); QueuePositionCheck(); }))
            Interlocked.Exchange(ref completionQueued, 0);
    }
    private Microsoft.UI.Dispatching.DispatcherQueueTimer? confirmTimer;
    // One check after the confirmation delay, in case nothing else (a build,
    // a size or view change) asks for one before then.
    private void ScheduleConfirmation()
    {
        if (confirmTimer == null)
        {
            confirmTimer = dispatcher.CreateTimer();
            confirmTimer.Interval = TimeSpan.FromMilliseconds(130); confirmTimer.IsRepeating = false;
            confirmTimer.Tick += (_, _) => QueuePositionCheck();
        }
        confirmTimer.Stop(); confirmTimer.Start();
    }

    private void QueuePositionCheck()
    {
        if (position == null || checkQueued) return;
        checkQueued = true;
        if (!dispatcher.TryEnqueue(Microsoft.UI.Dispatching.DispatcherQueuePriority.Low, () =>
            { checkQueued = false; CheckPosition(); })) checkQueued = false;
    }

    // A reading row goes back below the rows above it (its old place on screen
    // is usually some way down). Seeking the row itself put it at the top, and
    // each correction then scrolled up into rows the panel had only estimated;
    // the panel's estimate correction moved the rows with the view and undid
    // the scroll (five corrections of 406 px left the row where it was). Seek
    // a row above it instead, by our own height estimates, so the corrections
    // scroll down through rows that are already placed. The margin covers rows
    // above that turn out shorter than estimated.
    private int SeekIndex(Position intent, int index, double margin)
    {
        if (intent.Kind != PositionKind.Reading || margin <= 0) return index;
        var seek = index; var above = 0d;
        while (seek > 0 && above < margin) { seek--; above += PlaceHeight(entries[seek]) + spacing; }
        return seek;
    }

    // Whether the row a seek went to is realized near the view, which means
    // the seek's view change has happened. Once seen, it stays landed: walking
    // down from there takes that row out of the view on purpose.
    private bool SeekLanded(Position intent, ScrollViewer viewport)
    {
        if (intent.SeekLanded) return true;
        if (TryGetRealizedRow(intent.SeekIndex) is not { IsLoaded: true } row) return false;
        var bounds = Bounds(row, viewport);
        return intent.SeekLanded = bounds.Bottom > -viewport.ViewportHeight && bounds.Top < viewport.ViewportHeight;
    }

    // The top, on screen, of the first realized row at or above this one.
    private double FirstRealizedTop(ScrollViewer viewport, int index)
    {
        var first = TryGetRealizedRow(index);
        var i = index - 1;
        while (i >= 0 && TryGetRealizedRow(i) is { IsLoaded: true } earlier) { first = earlier; i--; }
        return first is { IsLoaded: true } ? Bounds(first, viewport).Top : double.NegativeInfinity;
    }

    // The panel keeps half a view of rows realized around the view: building
    // more of them slowed every chat open. It places the thousands of rows it
    // has not realized by the average of those few, so where they include a
    // 2000 px message that average (and with it where the realized rows sit)
    // swings: a sought reading row moved six rows out of the view in one
    // layout, with no view change, and was lost. While a reading position is
    // restored, keep two views of rows around it.
    private void SetRestoreCache(bool restoring)
    {
        if (list.ItemsPanelRoot is ItemsStackPanel panel) panel.CacheLength = restoring ? 2 : .5;
    }

    // CI evidence: where the panel stands relative to a row being restored.
    private object PanelState(ScrollViewer viewport, int index)
    {
        var panel = list.ItemsPanelRoot as ItemsStackPanel;
        return new { index, count = entries.Count, offset = viewport.VerticalOffset, maximum = viewport.ScrollableHeight,
            height = viewport.ViewportHeight, first_cache = panel?.FirstCacheIndex, last_cache = panel?.LastCacheIndex,
            first_visible = panel?.FirstVisibleIndex, last_visible = panel?.LastVisibleIndex, realized = mounted.Count };
    }

    // Seek the reading row itself. Its view change lands in a later pass (see
    // SeekLanded), and nothing may move the view before (ApplyPendingShift).
    private void SeekRow(Position intent, Entry entry, int index, string step)
    {
        intent.SeekedRow = true; intent.SeekIndex = index; intent.SeekLanded = false;
        intent.SeekAt = System.Diagnostics.Stopwatch.GetTimestamp(); intent.LastGeometry = null;
        TracePosition(intent, step);
        ScrollRowIntoView(entry, ScrollIntoViewAlignment.Leading);
    }

    // ScrollIntoView stores its target row as the panel's focused container.
    // A row that also has focus inside it (a button, a link, selected text)
    // and is then moved out of view by a layout is pinned as a second one,
    // and that layout fails with E_FAIL: WinUI's ModernCollectionBasePanel::
    // EnsureRecycleContainerCandidate pins it without releasing the stored
    // one (ScrollItemIntoView itself releases first). Such a failure crashed
    // a switched chat in CI (run 41724334497). A row about to leave the view
    // gives the focus to the list's own scroll viewer first.
    private void ReleaseRowFocus()
    {
        if (XamlRoot is not { } root || Viewport is not { } viewport) return;
        if (Microsoft.UI.Xaml.Input.FocusManager.GetFocusedElement(root) is not DependencyObject focused) return;
        // Only a row of this list: a sidebar row the person just clicked is a
        // ListViewItem too and keeps its focus.
        var inRow = false;
        for (var node = focused; node != null; node = VisualTreeHelper.GetParent(node))
        {
            if (ReferenceEquals(node, list))
            {
                if (!inRow) return;
                PerformanceTrace.Note("conversation.list.row_focus_released", new { focused = focused.GetType().Name });
                viewport.Focus(FocusState.Programmatic);
                return;
            }
            inRow |= node is ListViewItem;
        }
    }

    private void ScrollRowIntoView(Entry entry, ScrollIntoViewAlignment alignment)
    {
        ReleaseRowFocus();
        list.ScrollIntoView(entry, alignment);
    }

    // CI and crash evidence: a failing layout inside the list (the panel
    // returning E_FAIL) surfaces at the nearest managed element without its
    // name. The crash record (App.CaptureFailure) lists the exception's data.
    protected override Windows.Foundation.Size MeasureOverride(Windows.Foundation.Size availableSize)
    {
        try { return base.MeasureOverride(availableSize); }
        catch (System.Runtime.InteropServices.COMException error)
        {
            LayoutFailure.Name(error, this, new { rows = entries.Count, view = ViewIdentity, intent = position?.Kind.ToString(),
                offset = Viewport?.VerticalOffset, extent = Viewport?.ExtentHeight, pending = pendingBuilds });
            throw;
        }
    }

    // Whether every realized row from `from` down to the reading row has been
    // built. An unbuilt row still has its estimated height: a walk judged 13 ms
    // after the seek, before the rows above the reading row were built, put it
    // 378 px above its place once they turned out shorter, and every upward
    // correction from there was absorbed.
    private bool RowsBuilt(int from, int index)
    {
        for (var i = Math.Max(0, from); i < index; i++)
            if (TryGetRealizedRow(i) is { IsLoaded: true, Child: null }) return false;
        return true;
    }

    // A restore waits for events (layout, a built row, a finished view
    // change). Check again shortly in case none comes, and give up on a
    // restore that has not settled after a few seconds, so an older page or
    // the next chat is never blocked behind it. Following the latest message
    // never times out and never polls: it lasts while the person reads there.
    private bool RestoreTimedOut(Position intent)
    {
        if (intent.Kind == PositionKind.Latest) return false;
        if (System.Diagnostics.Stopwatch.GetElapsedTime(intent.StartedAt).TotalSeconds < 4) { ScheduleConfirmation(); return false; }
        PerformanceTrace.Note(TraceName + ".position.timeout", new { waiting = intent.Waiting, key = intent.Key,
            seek = intent.SeekIndex, intent.Walks, intent.Reseeks, intent.Corrections, intent.SeekLanded, intent.CorrectionPending });
        TracePosition(intent, "failed.timeout"); EndPosition(intent, false);
        return true;
    }

    // CI-only evidence of how a position intent ended; Count is a no-op otherwise.
    private void TracePosition(Position intent, string step)
    {
        intent.Waiting = null;
        PerformanceTrace.Count(TraceName + ".position." + intent.Kind.ToString().ToLowerInvariant() + "." + step, intent.Corrections);
        if (WheelLog != null && Viewport is { } logged) WheelLog.Add($"position {intent.Kind} {intent.Key} {step} corrections {intent.Corrections} wants {intent.Top:F1} has {Where(intent.Key, logged)} view {logged.VerticalOffset:F1} of {logged.ScrollableHeight:F1}"); // temporary
    }

    // CI evidence of what a check that did nothing was waiting for, once per
    // change: a restore that timed out showed no step after its correction.
    private void TraceWait(Position intent, string reason)
    {
        if (intent.Kind == PositionKind.Latest || intent.Waiting == reason) return;
        TracePosition(intent, "wait." + reason);
        intent.Waiting = reason;
    }

    // Which part of the content a restore is still waiting for.
    private static string ContentWait() =>
        PendingBuilds > 0 ? "content.chat_rows" : VirtualRows.PendingBuilds > 0 ? "content.other_rows"
        : NativeLabel.PendingPreparations > 0 ? "content.labels" : NativePathText.PendingPreparations > 0 ? "content.path_text"
        : NativeGlyphWarmup.PendingPreparations > 0 ? "content.glyphs" : "content.markdown_or_model";

    private void CheckPosition()
    {
        if (position is not { } intent || Viewport is not { } viewport) return;
        if (!intent.IsCurrent() || intent.View != ViewIdentity) { TracePosition(intent, "stale"); StopFollowingLast(); return; }
        var index = intent.Kind == PositionKind.Latest ? entries.Count - 1
            : intent.Kind == PositionKind.First ? 0 : entries.ToList().FindIndex(entry => entry.Row.Key == intent.Key);
        if (index < 0 || index >= entries.Count) { StopFollowingLast(); return; }
        var entry = entries[index];
        if (!ReferenceEquals(intent.RequestedEntry, entry))
        {
            // ItemsSource changes are not yet reflected in the native panel
            // merely because the observable collection accepted them. WinUI
            // requires current layout before ScrollIntoView after a batch of
            // insertions. Otherwise it can silently leave the old offset and
            // never realize the requested reading row. Update only once for
            // this new target; the ListView still virtualizes its containers.
            // https://learn.microsoft.com/windows/windows-app-sdk/api/winrt/microsoft.ui.xaml.controls.listviewbase.scrollintoview
            using (PerformanceTrace.Measure("conversation.list.layout_before_seek")) list.UpdateLayout();
            if (!ReferenceEquals(position, intent) || !intent.IsCurrent()) return;
            intent.RequestedEntry = entry; intent.Corrections = 0; intent.LastGeometry = null; intent.Settled = false;
            intent.CorrectionPending = false; intent.CorrectionCompleted = false; intent.CorrectionTarget = null;
            intent.SeekedAbove = false; intent.SeekedRow = false; intent.SeekIndex = -1; intent.Walks = 0; intent.SeekLanded = false; intent.Steps = 0;
            // The platform realizes the target; this does not construct or
            // manually position an off-viewport item in an ItemsRepeater.
            var existing = TryGetRealizedRow(index);
            var existingBounds = existing is { IsLoaded: true } ? Bounds(existing, viewport) : default;
            if (existing == null || existingBounds.Bottom <= 0 || existingBounds.Top >= viewport.ViewportHeight)
            {
                // A row cut by the top edge (Top <= 0) is sought itself: its
                // correction goes down.
                var seekIndex = SeekIndex(intent, index, intent.Top > 0 ? intent.Top + 240 : 0);
                intent.SeekedAbove = seekIndex != index; intent.SeekIndex = seekIndex;
                intent.SeekAt = System.Diagnostics.Stopwatch.GetTimestamp();
                TracePosition(intent, intent.SeekedAbove ? "seek_above" : "seek");
                ScrollRowIntoView(entries[seekIndex], intent.Kind == PositionKind.Latest ? ScrollIntoViewAlignment.Default : ScrollIntoViewAlignment.Leading);
                RestoreTimedOut(intent);
                return;
            }
        }
        // LayoutUpdated can repeat while ChangeView is still in flight. Only
        // its final ViewChanged permits evaluating that correction's result.
        // If it never comes (another view change replaced the correction),
        // judge where the view is after a while instead of waiting forever.
        if (intent.CorrectionPending)
        {
            if (System.Diagnostics.Stopwatch.GetElapsedTime(intent.CorrectionAt).TotalMilliseconds < 400)
            { if (intent.Kind != PositionKind.Latest) { ScheduleConfirmation(); TraceWait(intent, "correction"); } return; }
            TracePosition(intent, "correction_unfinished");
            intent.CorrectionPending = false; intent.CorrectionCompleted = true;
        }
        if (RestoreTimedOut(intent)) return;
        // This check runs at low priority and can come before the layout pass
        // that applies rows built since the last one. Judging the anchor from
        // their old estimated heights settled it early and let it drift. Bring
        // layout up to date first; the next frame would do the same work.
        using (PerformanceTrace.Measure(TraceName + ".list.layout_before_check")) list.UpdateLayout();
        if (!ReferenceEquals(position, intent) || !intent.IsCurrent()) return;
        var host = TryGetRealizedRow(index);
        if (intent.SeekedAbove && !intent.SeekedRow && !SeekLanded(intent, viewport))
        {
            // ScrollIntoView places the row it went to (and the rows after it)
            // at their new place at once, but the view moves there in a later
            // pass: until then their bounds against the old view are thousands
            // of pixels off, and every judgement from them (a walk down 8 ms
            // after the seek, re-seeks, then absorbed upward corrections) was
            // wrong. Wait for the move; seek the reading row itself only if it
            // never comes.
            if (System.Diagnostics.Stopwatch.GetElapsedTime(intent.SeekAt).TotalMilliseconds < 1000) { TraceWait(intent, "seek_unlanded"); return; }
            SeekRow(intent, entry, index, "seek_row.unlanded");
            return;
        }
        if (host == null && intent.SeekedAbove && !intent.SeekedRow)
        {
            // The seek above lands over more than one layout pass: the row it
            // went to is placed first, the rows below it later. Seeking the
            // reading row itself as soon as it was missing (once in the same
            // pass as the seek) put it above the view, and the upward
            // corrections were absorbed again. Only when the rows before it
            // reach past the bottom of the view were they taller than estimated:
            // then walk down past them (a correction down lands).
            // The rows realized must be the ones from the seek on: right after
            // the seek the panel still holds the rows of the view before it (once
            // the list's first rows, and the walk went down from there).
            // Judge them only once they are built: until then they have their
            // estimated heights (see RowsBuilt).
            var built = RowsBuilt(intent.SeekIndex, index);
            Border? last = null;
            for (var i = index - 1; built && i >= Math.Max(0, intent.SeekIndex) && last == null; i--)
                if (TryGetRealizedRow(i) is { IsLoaded: true } realized) last = realized;
            if (last != null && intent.Walks < 8 && Bounds(last, viewport) is var lastBounds
                && lastBounds.Bottom >= viewport.ViewportHeight && lastBounds.Bottom > Math.Max(intent.Top, 0) + 1)
            {
                intent.Walks++; TracePosition(intent, "walk_down");
                RequestOffset(viewport, viewport.VerticalOffset + lastBounds.Bottom - Math.Max(intent.Top, 0));
                return;
            }
            if (System.Diagnostics.Stopwatch.GetElapsedTime(intent.SeekAt).TotalMilliseconds < 1000)
            { TraceWait(intent, !built ? "rows_unbuilt" : "row_unrealized"); return; }
            SeekRow(intent, entry, index, "seek_row");
            return;
        }
        if (host == null)
        {
            // The panel can re-place the rows around a restored row so that it
            // leaves the realized range (a 1356 px row did after a walk, and
            // again after it was sought). Seek it again rather than wait for
            // it until the restore times out.
            if (intent.Waiting != "row_unrealized")
            {
                intent.UnrealizedAt = System.Diagnostics.Stopwatch.GetTimestamp();
                if (intent.Kind != PositionKind.Latest) PerformanceTrace.Note(TraceName + ".position.unrealized", PanelState(viewport, index));
            }
            TraceWait(intent, "row_unrealized");
            if (intent.Kind == PositionKind.Reading && intent.Reseeks < 2 && !intent.CorrectionPending
                && System.Diagnostics.Stopwatch.GetElapsedTime(intent.UnrealizedAt).TotalMilliseconds > 500)
            { intent.Reseeks++; SeekRow(intent, entry, index, "reseek_row"); }
            return;
        }
        if (!ReadyHost(host))
        {
            if (intent.Kind != PositionKind.Latest && intent.Waiting is not ("row_unbuilt" or "row_unmeasured"))
                PerformanceTrace.Note(TraceName + ".position.unbuilt", new { panel = PanelState(viewport, index),
                    top = host.IsLoaded ? Bounds(host, viewport).Top : (double?)null, loaded = host.IsLoaded });
            TraceWait(intent, host.Child == null ? "row_unbuilt" : "row_unmeasured"); return;
        }
        if (!intent.IsReady()) { TraceWait(intent, ContentWait()); return; }
        // Rows between the seek and the reading row that are still unbuilt will
        // change height and move it: correct only from built rows.
        if (intent.Kind == PositionKind.Reading && !RowsBuilt(intent.SeekIndex >= 0 ? intent.SeekIndex : index, index))
        { TraceWait(intent, "rows_unbuilt"); return; }
        var bounds = Bounds(host, viewport);
        var visible = bounds.Bottom > 0 && bounds.Top < viewport.ViewportHeight;
        // A restored reading position aims within half a pixel, inside the 1 px
        // the person (and CI) would notice. Opening at the first row only needs
        // the top: nothing above it can move it, and waiting would delay the open.
        var settled = intent.Kind switch
        {
            PositionKind.Latest => visible && Math.Abs(viewport.ScrollableHeight - viewport.VerticalOffset) <= 1,
            // The first row sits below the list header (the "load older" control)
            // when there is one; being scrolled to the top is the target.
            PositionKind.First => visible && viewport.VerticalOffset <= 1,
            _ => visible && Math.Abs(bounds.Top - intent.Top) <= .5,
        };
        if (settled)
        {
            if (intent.Kind == PositionKind.Reading)
            {
                // Rows realized by the last view change can still build and
                // resize after this check. Hold the restored position until it
                // is still in place a few frames later, so late layout cannot
                // move it after the restore reported success.
                var now = System.Diagnostics.Stopwatch.GetTimestamp();
                if (intent.ConfirmAfter == 0)
                {
                    intent.ConfirmAfter = now + System.Diagnostics.Stopwatch.Frequency / 8;
                    TracePosition(intent, "confirming"); ScheduleConfirmation(); return;
                }
                if (now < intent.ConfirmAfter) return;
            }
            intent.Settled = true; TracePosition(intent, "settled");
            if (intent.Kind != PositionKind.Latest) EndPosition(intent, true);
            else intent.Completion.TrySetResult(true);
            return;
        }
        intent.Settled = false; intent.ConfirmAfter = 0;
        var geometry = (viewport.ViewportWidth, viewport.ViewportHeight, host.ActualWidth, host.ActualHeight,
            Math.Round((bounds.Top + viewport.VerticalOffset) * 64) / 64);
        // The row has not moved, so only the viewport can still be wrong. If it
        // is not where the last correction asked, that correction has not landed
        // yet (an earlier scroll's ViewChanged ended the wait): ask again below.
        var landed = intent.CorrectionTarget is not { } target || Math.Abs(viewport.VerticalOffset - target) <= 1;
        if (intent.LastGeometry == geometry && (landed || intent.Kind == PositionKind.Latest))
        {
            // The actual view change finished but this prepared geometry still
            // cannot restore the reading position. Release the pending page;
            // waiting for a geometry change that never comes is not a retry.
            if (intent.CorrectionCompleted && intent.Kind != PositionKind.Latest)
            { TracePosition(intent, "failed.same_geometry"); EndPosition(intent, false); }
            else TraceWait(intent, "same_geometry");
            return;
        }
        if (!landed) TracePosition(intent, "not_landed");
        // Three corrections reach the target; two more cover drift found while
        // confirming it. Each one still needs a changed geometry.
        if (intent.Corrections >= (intent.Kind == PositionKind.Reading ? 5 : 3))
        {
            // A failed reading restoration must release the in-flight page,
            // so the person can still navigate and request another page. The
            // caller and CI retain the actual anchor evidence; false is not
            // a successful restore. Follow-latest remains visibly unsettled.
            if (intent.Kind != PositionKind.Latest)
            { TracePosition(intent, "failed.corrections"); EndPosition(intent, false); }
            return;
        }
        // An upward correction that uncovers rows above the realized ones is
        // absorbed: the panel places them by estimate and moves the rows with
        // the view (five corrections of 406 px once left the row where it
        // was). Seek a row above again instead, further up each time; the
        // corrections from there go down, and those land. A longer rise is
        // sought from above even when realized rows seem to cover it: rows
        // above the view still being placed absorbed five corrections of
        // 416 px after a walk overshot by 287 px.
        var rise = intent.Kind == PositionKind.Reading ? intent.Top - bounds.Top : 0;
        if (rise > 1 && intent.Reseeks < 2 && (rise > 40 || FirstRealizedTop(viewport, index) + rise > 0))
        {
            intent.Reseeks++;
            var reseek = SeekIndex(intent, index, Math.Max(intent.Top, 0) + 240 * (intent.Reseeks + 1));
            intent.SeekedAbove = reseek != index; intent.SeekIndex = reseek; intent.SeekedRow = false; intent.Walks = 0; intent.SeekLanded = false;
            intent.SeekAt = System.Diagnostics.Stopwatch.GetTimestamp(); intent.LastGeometry = null;
            TracePosition(intent, "reseek_above");
            ScrollRowIntoView(entries[reseek], ScrollIntoViewAlignment.Leading);
            return;
        }
        intent.LastGeometry = geometry; intent.Corrections++;
        // Deferred text can change a realized row's height. Correct only after
        // that actual content has prepared, and at most three times per intent.
        // A failure remains observable; no idle retry loop conceals it.
        var offset = intent.Kind == PositionKind.Latest ? viewport.ScrollableHeight
            : intent.Kind == PositionKind.First ? 0 : viewport.VerticalOffset + bounds.Top - intent.Top;
        // A reading row taller than the view, cut by the top edge, is moved down
        // past most of its own height. One 1301 px move left the panel's
        // realized range: the row was gone and the restore waited for it until
        // it timed out. Move such a row at most most of a view at a time; each
        // step is a correction of its own, and the next check goes on from
        // where the step left it (not a correction that failed to land).
        // Steps do not count as corrections: a 2031 px row needed six of them
        // and ran out of the five corrections before its last one.
        if (intent.Kind == PositionKind.Reading && bounds.Height > viewport.ViewportHeight && intent.Steps < 12
            && offset - viewport.VerticalOffset > viewport.ViewportHeight * .9)
        {
            offset = viewport.VerticalOffset + viewport.ViewportHeight * .9;
            intent.LastGeometry = null; intent.Steps++; intent.Corrections--;
        }
        var clamped = Math.Clamp(offset, 0, viewport.ScrollableHeight);
        if (intent.Kind == PositionKind.Reading && Math.Abs(offset - clamped) > 1)
        {
            // No legal viewport offset can preserve this prepared anchor to
            // the existing one-DIP tolerance. Do not await an impossible move.
            TracePosition(intent, "failed.out_of_range"); EndPosition(intent, false); return;
        }
        intent.CorrectionPending = true; intent.CorrectionCompleted = false; intent.CorrectionTarget = clamped;
        intent.CorrectionAt = System.Diagnostics.Stopwatch.GetTimestamp();
        TracePosition(intent, "correct");
        if (intent.Kind == PositionKind.Reading)
            PerformanceTrace.Note(TraceName + ".position.reading.detail", new { corrections = intent.Corrections,
                offset = viewport.VerticalOffset, target = clamped, maximum = viewport.ScrollableHeight,
                top = bounds.Top, height = bounds.Height, want = intent.Top, key = intent.Key, realized = mounted.Count,
                pending = PendingBuilds, index, seek = intent.SeekIndex, first_cache = (list.ItemsPanelRoot as ItemsStackPanel)?.FirstCacheIndex,
                first_visible = (list.ItemsPanelRoot as ItemsStackPanel)?.FirstVisibleIndex });
        if (!RequestOffset(viewport, clamped))
        {
            intent.CorrectionPending = false; intent.CorrectionCompleted = true;
            // No final ViewChanged is required when the view did not change.
            // Latest remains unsettled; a failed history restore must finish.
            if (intent.Kind != PositionKind.Latest)
            { TracePosition(intent, "failed.change_view"); EndPosition(intent, false); }
        }
    }

    // Ends a reading or first-row restore. Code that waited for it to finish
    // (a scroll to the top that could not load older messages meanwhile)
    // can act once the list holds no restore.
    private void EndPosition(Position intent, bool restored)
    {
        intent.Completion.TrySetResult(restored);
        if (ReferenceEquals(position, intent)) { position = null; SetRestoreCache(false); }
        if (intent.Kind != PositionKind.Latest) PositionEnded?.Invoke();
    }

    internal bool IsLastPositionSettled
    {
        get
        {
            if (position is not { Kind: PositionKind.Latest, Settled: true } follow || Viewport is not { } viewport
                || !follow.IsCurrent() || !follow.IsReady() || follow.View != ViewIdentity) return false;
            var host = TryGetRealizedRow(entries.Count - 1);
            if (host == null || !ReadyHost(host)) return false;
            var bounds = Bounds(host, viewport);
            return bounds.Bottom > 0 && bounds.Top < viewport.ViewportHeight
                && Math.Abs(viewport.ScrollableHeight - viewport.VerticalOffset) <= 1;
        }
    }

    internal object ReadScrollState(ScrollViewer viewport)
    {
        var host = TryGetRealizedRow(entries.Count - 1);
        var bounds = host is { IsLoaded: true } ? Bounds(host, viewport) : (Windows.Foundation.Rect?)null;
        var targetIndex = position == null ? -1 : position.Kind == PositionKind.Latest ? entries.Count - 1
            : position.Kind == PositionKind.First ? 0 : entries.ToList().FindIndex(entry => entry.Row.Key == position.Key);
        var target = TryGetRealizedRow(targetIndex);
        return new { implementation = "ListView/ItemsStackPanel", revision, committed, realized = Realized,
            pending_builds = PendingBuilds, offset = viewport.VerticalOffset, maximum = viewport.ScrollableHeight,
            intent = position?.Kind.ToString(), corrections = position?.Corrections, settled = position?.Settled ?? false,
            requested_key = position?.RequestedEntry?.Row.Key, target_index = targetIndex,
            target_loaded = target?.IsLoaded ?? false, target_prepared = target != null && ReadyHost(target),
            correction_pending = position?.CorrectionPending ?? false,
            correction_completed = position?.CorrectionCompleted ?? false,
            content_ready = position?.IsReady(),
            last_row = new { loaded = host?.IsLoaded ?? false, child_ready = host?.Child != null, top = bounds?.Top, bottom = bounds?.Bottom } };
    }
}
