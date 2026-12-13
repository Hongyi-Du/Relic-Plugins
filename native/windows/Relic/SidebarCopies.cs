using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Controls;
using Microsoft.UI.Xaml.Documents;
using Microsoft.UI.Xaml.Hosting;
using Microsoft.UI.Xaml.Input;
using Microsoft.UI.Xaml.Media;
using Relic.Core;
using System.Numerics;
using System.Text.Json.Nodes;

namespace Relic;

public sealed partial class MainWindow
{
    private readonly NativeToolbar toolbar = new() { DefaultLabelPosition = CommandBarDefaultLabelPosition.Collapsed, IsOpen = false, IsDynamicOverflowEnabled = false, OverflowButtonVisibility = CommandBarOverflowButtonVisibility.Collapsed, Height = 39, MinHeight = 0, Padding = new Thickness(0), Margin = new Thickness(0, 0, 8, 0), VerticalAlignment = VerticalAlignment.Top, UseLayoutRounding = false };
    private readonly StackPanel navigationButtons = new() { Orientation = Orientation.Horizontal, Spacing = 2, Padding = new Thickness(6, 0, 2, 0), Height = 39, VerticalAlignment = VerticalAlignment.Top, UseLayoutRounding = false };
    private Image? toolbarLogo;
    private Microsoft.UI.Composition.CompositionRoundedRectangleGeometry? toolbarLogoClipGeometry;
    private Microsoft.UI.Composition.CompositionGeometricClip? toolbarLogoClip;
    private Microsoft.UI.Composition.Visual? toolbarLogoBackingVisual;
    private Image? toolbarLogoBackingOwner;
    private XamlRoot? toolbarLogoBackingRoot;
    private long toolbarLogoClipRevision;
    private VirtualRows? copiesBody;
    private readonly HashSet<string> expandedCopies = [];
    private string? toolbarState;
    private readonly Dictionary<(bool Selected, bool Alert), ControlTemplate> toolbarButtonTemplates = [];
    private ControlTemplate? sidebarListTemplate;
    private ControlTemplate? sidebarItemTemplate;
    private ItemsPanelTemplate? sidebarItemsPanel;
    private bool sidebarKeyboardBound;
    private readonly HashSet<Action> sidebarSelectionUpdates = [];
    private void UpdateSidebarSelection()
    {
        // Only mounted rows register here. A chat switch does not need new
        // avatars, text shaping, templates or a new virtual realization range.
        foreach (var update in sidebarSelectionUpdates.ToArray()) update();  // rows no longer loaded remove themselves
    }
    private void DrawToolbar()
    {
        var state = string.Join("\u001f", org, member, snap["org"].Text("name"), snap["org"].Text("secretary"),
            Display(member), pane, panelOpen, sideOpen, historyIndex, history.Count,
            snap.Rows("decisions").Count, copyInbox.Unread, words.Language, root.ActualTheme, MonitorWorking);
        if (state == toolbarState) return;
        toolbarState = state;
        titlebarLayoutDirty = true;
        Microsoft.UI.Xaml.Automation.AutomationProperties.SetName(toolbar, T("page.titlebar"));
        void AddCommand(UIElement content)
        {
            toolbar.PrimaryCommands.Add(new AppBarElementContainer
            {
                Content = content, Height = 39, MinHeight = 0, Padding = new Thickness(0),
                Margin = new Thickness(toolbar.PrimaryCommands.Count == 0 ? 0 : 2, 0, 0, 0),
                HorizontalContentAlignment = HorizontalAlignment.Center,
                VerticalContentAlignment = VerticalAlignment.Center, UseLayoutRounding = false
            });
        }
        DrawToolbarNavigation();
        appTitle.Text = org.Length == 0 ? T("common.app_name") : snap["org"].Text("name") + " · " + (member.Length == 0 ? T("common.group_chat") : member == snap["org"].Text("secretary") ? T("common.secretary") : Display(member)); appTitle.Foreground = Muted; toolbar.Content = null; ToolTipService.SetToolTip(appTitle, appTitle.Text);
        var count = snap.Rows("decisions").Count; var unread = copyInbox.Unread; var working = MonitorWorking;
        var decisionsTip = T(count > 0 ? "appbar.decisions" : "appbar.no_decisions", ("n", count));
        var copiesTip = T(unread > 0 ? "appbar.cc" : "appbar.cc_none", ("n", unread));
        var monitorTip = working > 0 ? T("appbar.monitor", ("n", working)) : T("appbar.monitor_idle");
        string PaneTip(int index) => T("appbar.pane_shortcut", ("pane", T(ToolbarPanes[index].Key)), ("key", "Alt+" + (index + 1)));
        // Live counts and the selected pane change these buttons in place.
        // Replacing every command for a count lost a click pressed on one in
        // between: a large organization's live updates come several times a
        // second (run 41668161153, "Real random click was not handled").
        var commands = string.Join("\u001f", words.Language, root.ActualTheme, presentationVersion);
        if (commands == toolbarCommandsKey && toolbarDecisions != null && toolbarCopies != null && toolbarMonitor != null)
        {
            UpdateToolbarButton(toolbarDecisions, decisionsTip, count, alert: count > 0);
            UpdateToolbarButton(toolbarCopies, copiesTip, unread);
            for (var index = 0; index < ToolbarPanes.Length; index++)
                UpdateToolbarButton(toolbarPaneButtons[index]!, PaneTip(index), selected: panelOpen && pane == ToolbarPanes[index].Id);
            UpdateToolbarButton(toolbarMonitor, monitorTip, working);
            return;
        }
        toolbarCommandsKey = commands; toolbarLooks.Clear();
        toolbar.PrimaryCommands.Clear();
        AddCommand(toolbarDecisions = ToolbarIconButton("\uE7BA", decisionsTip, () => SetPane("overview"), badge: count, alert: count > 0));
        AddCommand(toolbarCopies = ToolbarIconButton("\uE715", copiesTip, Copies, badge: unread));
        AddCommand(new Border { Width = 1, Height = 16, Background = Paint("DEDBD4", "3A3936"), Margin = new Thickness(4, 0, 4, 0), UseLayoutRounding = false });
        for (var index = 0; index < ToolbarPanes.Length; index++)
        {
            var id = ToolbarPanes[index].Id;
            AddCommand(toolbarPaneButtons[index] = ToolbarIconButton(ToolbarPanes[index].Glyph, PaneTip(index), () => pane == id && panelOpen ? TogglePanel() : SetPane(id), selected: panelOpen && pane == id));
        }
        // Last, so the commands before it keep their positions.
        AddCommand(toolbarMonitor = ToolbarIconButton("\uE9D9", monitorTip, OpenMonitor, badge: working));
        AddCommand(toolbarOverview = ToolbarIconButton("\uE8A9", T("appbar.overview"), OpenOrgOverview));
        Microsoft.UI.Xaml.Automation.AutomationProperties.SetAutomationId(toolbarOverview, "toolbar-overview");
        AddCommand(toolbarResearch = ToolbarIconButton("\uE9F9", T("wb.toolbar"), OpenResearch));
        Microsoft.UI.Xaml.Automation.AutomationProperties.SetAutomationId(toolbarResearch, "toolbar-research");
    }
    private static readonly (string Id, string Key, string Glyph)[] ToolbarPanes =
        [("overview", "panel.overview", "\uE8FD"), ("workspace", "panel.workspace", "\uE8B7"), ("files", "common.file", "\uE8A5")];
    private string? toolbarCommandsKey, toolbarNavigationKey;
    private Button? toolbarDecisions, toolbarCopies, toolbarMonitor, toolbarOverview, toolbarResearch;
    private readonly Button?[] toolbarPaneButtons = new Button?[3];
    private readonly Dictionary<Button, (string Tip, int Badge, bool Selected, bool Alert)> toolbarLooks = [];

    // Navigation buttons change only by navigating (and the sidebar toggle by
    // toggling), after the click that did it has been handled.
    private void DrawToolbarNavigation()
    {
        var navigation = string.Join("\u001f", sideOpen, historyIndex, history.Count, words.Language, root.ActualTheme, presentationVersion);
        if (navigation == toolbarNavigationKey) return;
        toolbarNavigationKey = navigation;
        foreach (var old in navigationButtons.Children.OfType<Button>()) toolbarLooks.Remove(old);
        navigationButtons.Children.Clear();
        if (toolbarLogo == null)
        {
            toolbarLogo = new Image
            {
                Width = 18, Height = 18, Margin = new Thickness(6, 0, 8, 0),
                VerticalAlignment = VerticalAlignment.Center, UseLayoutRounding = false
            };
            toolbarLogo.Loaded += (_, _) => ClipToolbarLogo();
            toolbarLogo.SizeChanged += (_, args) => { LayoutFeedback.Note("toolbar:logo_clip", args.NewSize.Width, args.NewSize.Height); ClipToolbarLogo(); };
            toolbarLogo.Unloaded += (_, _) =>
            {
                toolbarLogoBackingVisual = null; toolbarLogoBackingOwner = null;
                toolbarLogoBackingRoot = null; toolbarLogoClipRevision++;
            };
            NativeSvgAsset.LoadPackagedInto(toolbarLogo, "Assets/Relic.svg");
        }
        navigationButtons.Children.Add(toolbarLogo);
        navigationButtons.Children.Add(ToolbarIconButton("\uE700", T(sideOpen ? "appbar.hide_sidebar" : "appbar.show_sidebar"), ToggleSide));
        var back = ToolbarIconButton("\uE72B", T("appbar.back"), () => Navigate(-1)); back.IsEnabled = historyIndex > 0; navigationButtons.Children.Add(back);
        var forward = ToolbarIconButton("\uE72A", T("appbar.forward"), () => Navigate(1)); forward.IsEnabled = historyIndex + 1 < history.Count; navigationButtons.Children.Add(forward);
    }

    private void ClipToolbarLogo()
    {
        if (toolbarLogo is not { IsLoaded: true } image || image.ActualWidth <= 0 || image.ActualHeight <= 0) return;
        var visual = ElementCompositionPreview.GetElementVisual(image);
        toolbarLogoClipGeometry ??= visual.Compositor.CreateRoundedRectangleGeometry();
        toolbarLogoClipGeometry.Size = new Vector2((float)image.ActualWidth, (float)image.ActualHeight);
        toolbarLogoClipGeometry.CornerRadius = new Vector2(5);
        toolbarLogoClip ??= visual.Compositor.CreateGeometricClip(toolbarLogoClipGeometry);
        // Clip this Image's real paint, matching .ab-logo without an extra visual wrapper.
        visual.Clip = toolbarLogoClip;
        // Retain the actual production binding. Capture reads these objects;
        // it never invokes the handoff-visual getter to discover them.
        toolbarLogoBackingOwner = image; toolbarLogoBackingRoot = image.XamlRoot;
        toolbarLogoBackingVisual = visual; toolbarLogoClipRevision++;
    }
    private Button ToolbarIconButton(string glyph, string tip, Func<Task> action, int badge = 0, bool selected = false, bool alert = false)
    {
        var button = QuietButton("", action);
        button.Width = 30; button.Height = 28; button.MinWidth = button.MinHeight = 0;
        button.Padding = new Thickness(0); button.CornerRadius = new CornerRadius(7);
        button.HorizontalContentAlignment = HorizontalAlignment.Center; button.VerticalContentAlignment = VerticalAlignment.Center;
        button.VerticalAlignment = VerticalAlignment.Center; button.UseLayoutRounding = false;
        button.Foreground = alert ? Paint("B7791F", "E2B15A") : selected ? Ink : Paint("5A5853", "B8B5AE");
        if (selected) button.Background = Paint("E7E5DF", "2F2E2B");
        button.Template = ToolbarButtonTemplate(selected, alert);
        // The badge is positioned in the complete 30x28 button, not in the
        // icon's 16x16 desired size. It remains an actual, separate badge view.
        var content = new Grid { Width = 30, Height = 28, UseLayoutRounding = false };
        var icon = Glyph(glyph); icon.HorizontalAlignment = HorizontalAlignment.Center; icon.VerticalAlignment = VerticalAlignment.Center; content.Children.Add(icon);
        SetToolbarBadge(content, badge);
        button.Content = content; Microsoft.UI.Xaml.Automation.AutomationProperties.SetName(button, tip); ToolTipService.SetToolTip(button, tip);
        toolbarLooks[button] = (tip, badge, selected, alert);
        return button;
    }
    private void SetToolbarBadge(Grid content, int badge)
    {
        foreach (var old in content.Children.OfType<OverviewBadgeView>().ToArray()) content.Children.Remove(old);
        if (badge <= 0) return;
        var view = CountBadge(badge.ToString(), 10, 15, 4, Paint("C2412D", "EE8A78"));
        view.HorizontalAlignment = HorizontalAlignment.Right; view.VerticalAlignment = VerticalAlignment.Top; view.UseLayoutRounding = false;
        content.Children.Add(view);
    }
    // The same button shows a new count, tooltip or selection; a pressed one
    // stays pressed, so its click still arrives.
    private void UpdateToolbarButton(Button button, string tip, int badge = 0, bool selected = false, bool alert = false)
    {
        if (!toolbarLooks.TryGetValue(button, out var look)) return;
        if (look.Tip != tip) { Microsoft.UI.Xaml.Automation.AutomationProperties.SetName(button, tip); ToolTipService.SetToolTip(button, tip); }
        if (look.Selected != selected || look.Alert != alert)
        {
            button.Foreground = alert ? Paint("B7791F", "E2B15A") : selected ? Ink : Paint("5A5853", "B8B5AE");
            // QuietButton's own transparent background when not selected.
            button.Background = selected ? Paint("E7E5DF", "2F2E2B") : new SolidColorBrush(Microsoft.UI.Colors.Transparent);
            button.Template = ToolbarButtonTemplate(selected, alert);
        }
        if (look.Badge != badge && button.Content is Grid content) SetToolbarBadge(content, badge);
        toolbarLooks[button] = (tip, badge, selected, alert);
    }
    private ControlTemplate ToolbarButtonTemplate(bool selected, bool alert)
    {
        var key = (selected, alert);
        if (toolbarButtonTemplates.TryGetValue(key, out var cached)) return cached;
        using var timing = PerformanceTrace.Measure("sidebar.template.toolbar");
        var hoverBackground = selected ? "RelicControlPressed" : "RelicControlHover";
        var hoverForeground = alert ? "" : "<Setter Target='ToolbarContent.Foreground' Value='{ThemeResource RelicControlInk}'/>";
        // The hover and selection fill is a rounded surface of its own under
        // the content. A rounded ContentPresenter clipped what it presents to
        // its corners and edges: the count badge in the top right corner lost
        // its top and right edge (at 150% its whole top row of pixels).
        var template = XamlTemplates.Load<ControlTemplate>(
            "<ControlTemplate xmlns='http://schemas.microsoft.com/winfx/2006/xaml/presentation' xmlns:x='http://schemas.microsoft.com/winfx/2006/xaml' TargetType='Button'>" +
            "<Grid UseLayoutRounding='False'>" +
            "<VisualStateManager.VisualStateGroups><VisualStateGroup x:Name='CommonStates'><VisualState x:Name='Normal'/>" +
            "<VisualState x:Name='PointerOver'><VisualState.Setters><Setter Target='ToolbarSurface.Background' Value='{ThemeResource " + hoverBackground + "}'/>" + hoverForeground + "</VisualState.Setters></VisualState>" +
            "<VisualState x:Name='Pressed'><VisualState.Setters><Setter Target='ToolbarSurface.Background' Value='{ThemeResource " + hoverBackground + "}'/>" + hoverForeground + "</VisualState.Setters></VisualState>" +
            "<VisualState x:Name='Disabled'><VisualState.Setters><Setter Target='ToolbarContent.Foreground' Value='{ThemeResource RelicControlDisabled}'/></VisualState.Setters></VisualState>" +
            "</VisualStateGroup></VisualStateManager.VisualStateGroups>" +
            "<Border x:Name='ToolbarSurface' Background='{TemplateBinding Background}' CornerRadius='{TemplateBinding CornerRadius}' UseLayoutRounding='False'/>" +
            "<ContentPresenter x:Name='ToolbarContent' Content='{TemplateBinding Content}' Foreground='{TemplateBinding Foreground}' HorizontalContentAlignment='Center' VerticalContentAlignment='Center' UseLayoutRounding='False'/>" +
            "</Grid></ControlTemplate>");
        toolbarButtonTemplates.Add(key, template);
        return template;
    }
    private void SidebarArrowKeyDown(object sender, KeyRoutedEventArgs args)
    {
        if (args.Key is not (Windows.System.VirtualKey.Up or Windows.System.VirtualKey.Down)) return;
        if ((Microsoft.UI.Input.InputKeyboardSource.GetKeyStateForCurrentThread(Windows.System.VirtualKey.Menu)
             & Windows.UI.Core.CoreVirtualKeyStates.Down) != 0) return;
        var focused = FocusManager.GetFocusedElement(side.XamlRoot) as UIElement ?? args.OriginalSource as UIElement;
        if (focused != null && side.MoveFocus(focused, args.Key == Windows.System.VirtualKey.Up ? -1 : 1, SidebarFocusTarget))
            args.Handled = true;
    }
    private static Control? SidebarFocusTarget(UIElement element)
    {
        if (element.Visibility != Visibility.Visible) return null;
        if (element is NativeSidebarRow row) return row.IsEnabled ? row : null;
        if (element is Button button) return button.IsEnabled ? button : null;
        // Rows have one real item each. It may not have an applied template yet
        // when ItemsRepeater realizes it for keyboard navigation.
        if (element is ListView list && list.Items.Count > 0 && list.Items[0] is NativeSidebarRow item)
            return item.IsEnabled ? item : null;
        if (element is Border border && border.Child != null) return SidebarFocusTarget(border.Child);
        for (var index = 0; index < VisualTreeHelper.GetChildrenCount(element); index++)
            if (VisualTreeHelper.GetChild(element, index) is UIElement child && SidebarFocusTarget(child) is { } target)
                return target;
        return null;
    }
    private void DrawSidebar()
    {
        if (!sidebarKeyboardBound)
        {
            // Each virtual row owns a one-item ListView. Its default Up/Down
            // handling cannot reach the next row; continue through the same
            // repeater so keyboard focus also realizes offscreen neighbors.
            side.AddHandler(UIElement.KeyDownEvent, new KeyEventHandler(SidebarArrowKeyDown), true);
            side.Recycling = ReleaseSidebarRow;
            side.InPlace = true;  // folding changes only the rows under one organization (RefoldSidebar)
            sidebarKeyboardBound = true;
        }
        Microsoft.UI.Xaml.Automation.AutomationProperties.SetName(sidebarSurface, T("page.side"));
        // Keep the reference's fractional line boxes through the whole tree.
        // Rounding each 17.955px/16.2px line separately added almost one pixel
        // to every member row, accumulating down the organization list.
        sidebarSurface.UseLayoutRounding = false; side.UseLayoutRounding = false;
        sideTools.UseLayoutRounding = false; sidebarFooter.UseLayoutRounding = false;
        searchSurface.Children.Clear(); searchSurface.ColumnDefinitions.Clear(); side.Children.Clear(); sideTools.Children.Clear(); sidebarFooter.Children.Clear();
        side.Padding = new Thickness(8, 4, 8, 12); side.Spacing = 0;
        var create = QuietButton("", CreateOrg); create.HorizontalAlignment = HorizontalAlignment.Stretch; create.Height = 34; create.MinHeight = 0; create.Padding = new Thickness(10, 0, 10, 0); create.CornerRadius = new CornerRadius(8);
        Microsoft.UI.Xaml.Automation.AutomationProperties.SetName(create, T("common.new_org"));
        var createLabel = new StackPanel { Orientation = Orientation.Horizontal, Spacing = 10, VerticalAlignment = VerticalAlignment.Center }; var createIcon = (ReferenceVectorIcon)Glyph("\uE70F", 17); createIcon.Foreground = Paint("5A5853", "B8B5AE"); createLabel.Children.Add(createIcon); var createText = SidebarText(T("common.new_org"), 14); createText.IsTextSelectionEnabled = false; createLabel.Children.Add(createText); create.Content = createLabel; sideTools.Children.Add(create);
        searchSurface.Margin = new Thickness(0, 2, 0, 0); searchSurface.Height = 34; searchSurface.Padding = new Thickness(10, 0, 10, 0); searchSurface.ColumnSpacing = 8; searchSurface.CornerRadius = new CornerRadius(8); searchSurface.Background = Paint("EFEEEA", "262624");
        searchSurface.ColumnDefinitions.Add(new() { Width = GridLength.Auto }); searchSurface.ColumnDefinitions.Add(new() { Width = new GridLength(1, GridUnitType.Star) }); searchSurface.ColumnDefinitions.Add(new() { Width = GridLength.Auto });
        var searchIcon = (ReferenceVectorIcon)Glyph("\uE721", 15); searchIcon.Foreground = Muted; searchIcon.VerticalAlignment = VerticalAlignment.Center; searchIcon.IsHitTestVisible = false; searchSurface.Children.Add(searchIcon);
        search.Margin = new Thickness(0); search.MinHeight = 0; search.Height = 22.4; search.VerticalAlignment = VerticalAlignment.Center; search.FontSize = 14; search.Padding = new Thickness(0); search.BorderThickness = new Thickness(0); search.Background = new Microsoft.UI.Xaml.Media.SolidColorBrush(Microsoft.UI.Colors.Transparent); Grid.SetColumn(search, 1); searchSurface.Children.Add(search);
        search.PlaceholderForeground = Paint("757575");
        var searchMic = Microphone(search); searchMic.Foreground = Paint("5A5853", "B8B5AE"); searchMic.Width = searchMic.Height = 32; searchMic.MinHeight = 0; searchMic.Padding = new Thickness(0); searchMic.HorizontalContentAlignment = HorizontalAlignment.Center; searchMic.VerticalContentAlignment = VerticalAlignment.Center; searchMic.VerticalAlignment = VerticalAlignment.Center; Grid.SetColumn(searchMic, 2); searchSurface.Children.Add(searchMic); sideTools.Children.Add(searchSurface);
        DrawSidebarFooter();
        foreach (var row in SidebarTree()) side.Children.Add(row);
        side.Commit();
    }
    // Folding or unfolding one organization adds or removes only the rows
    // under it. Every other row stays mounted and the list keeps its scroll
    // position; drawing the whole sidebar again made every organization
    // vanish for a moment and come back.
    private void RefoldSidebar() => side.Reconcile(SidebarTree());
    // The organization tree: one lazy row per organization, chat or member,
    // each under a key, so that a refold can keep the rows that did not move.
    private List<VirtualRows.Row> SidebarTree()
    {
        var tree = new List<VirtualRows.Row>();
        void Queue(Func<UIElement> build, string key, double estimate = 40) => tree.Add(new(build, estimate, key));
        Queue(() =>
        {
            var caption = TwoColumns(SidebarText(T("page.tree"), 12, true), SidebarText(orgs.Count > 0 ? orgs.Count.ToString() : "", 12, true));
            caption.UseLayoutRounding = false; caption.Margin = new Thickness(10, 14, 10, 6); return caption;
        }, "caption");
        // Keep every organization/chat as a separate lazy row in the scrolling
        // viewport. A nested StackPanel of all members defeats virtualization.
        // Framework templates are reusable factories; their instantiated
        // controls, selection, bindings, and ThemeResources remain per row.
        var template = sidebarItemTemplate ??= XamlTemplates.Load<ControlTemplate>("<ControlTemplate xmlns='http://schemas.microsoft.com/winfx/2006/xaml/presentation' TargetType='ListViewItem'><ContentPresenter Content='{TemplateBinding Content}' Background='{TemplateBinding Background}' Padding='{TemplateBinding Padding}' CornerRadius='{TemplateBinding CornerRadius}' HorizontalContentAlignment='Stretch' VerticalContentAlignment='Center' UseLayoutRounding='False'/></ControlTemplate>");
        var itemsPanel = sidebarItemsPanel ??= XamlTemplates.Load<ItemsPanelTemplate>("<ItemsPanelTemplate xmlns='http://schemas.microsoft.com/winfx/2006/xaml/presentation'><StackPanel UseLayoutRounding='False'/></ItemsPanelTemplate>");
        var listTemplate = sidebarListTemplate ??= XamlTemplates.Load<ControlTemplate>(
            "<ControlTemplate xmlns='http://schemas.microsoft.com/winfx/2006/xaml/presentation' xmlns:x='http://schemas.microsoft.com/winfx/2006/xaml' TargetType='ListView'>" +
            "<Border Background='{TemplateBinding Background}' BorderBrush='{TemplateBinding BorderBrush}' BorderThickness='{TemplateBinding BorderThickness}' CornerRadius='{TemplateBinding CornerRadius}' UseLayoutRounding='False'>" +
            "<ItemsPresenter x:Name='ItemsPresenter' Padding='{TemplateBinding Padding}' UseLayoutRounding='False'/></Border></ControlTemplate>");
        ListView Rows()
        {
            // The outer viewport already owns scrolling and virtualization.
            // Keep a real list and item container without creating an
            // additional ScrollViewer for every individual organization/chat.
            var list = new ListView { SelectionMode = ListViewSelectionMode.Single, IsItemClickEnabled = true, HorizontalContentAlignment = HorizontalAlignment.Stretch, Padding = new Thickness(0), BorderThickness = new Thickness(0), UseLayoutRounding = false,
                Template = listTemplate, ItemsPanel = itemsPanel };
            ScrollViewer.SetHorizontalScrollBarVisibility(list, ScrollBarVisibility.Disabled);
            ScrollViewer.SetVerticalScrollBarVisibility(list, ScrollBarVisibility.Disabled);
            list.ItemClick += async (_, e) =>
            {
                // A ListViewItem supplied as its own item raises ItemClick
                // with its Content, not the ListViewItem container. Resolve
                // that exact content back to its owning row before invoking
                // the row action; otherwise every real click is discarded.
                var item = list.Items.OfType<NativeSidebarRow>().FirstOrDefault(candidate =>
                    ReferenceEquals(candidate, e.ClickedItem) || ReferenceEquals(candidate.Content, e.ClickedItem));
                if (item?.Tag is Func<Task> action) await Run(action);
            };
            return list;
        }
        void Add(ListView list, UIElement content, Func<Task> action, bool selected, int indent = 0, bool chat = false,
            NativeSidebarOrganization? organization = null, OverviewBadgeView? unreadBadge = null, string automationId = "",
            Func<bool>? isSelected = null, Action? updateUnread = null)
        {
            bool SelectedNow() => isSelected?.Invoke() ?? selected;
            var selectedBackground = Paint("E7E5DF", "2F2E2B");
            var hoverBackground = Paint("EFEEEA", "262624");
            var normalBackground = new SolidColorBrush(Microsoft.UI.Colors.Transparent);
            var hovering = false;
            var row = new NativeSidebarRow { Content = content, Tag = action, Template = template, Padding = new Thickness(8 + indent, 6, 8, 6), Margin = new Thickness(0, 0, 0, chat ? 1 : 0),
                MinHeight = chat ? 0 : 34, HorizontalContentAlignment = HorizontalAlignment.Stretch, CornerRadius = new CornerRadius(8),
                Background = SelectedNow() ? selectedBackground : normalBackground, BorderThickness = new Thickness(0), UseLayoutRounding = false };
            if (organization != null) row.BindOrganization(organization);
            else if (chat) row.BindChat(unreadBadge, unread => T(unread ? "msg.unread" : "msg.read"));
            if (automationId.Length > 0) Microsoft.UI.Xaml.Automation.AutomationProperties.SetAutomationId(row, automationId);
            void PaintSelection() => row.Background = SelectedNow() ? selectedBackground : hovering ? hoverBackground : normalBackground;
            void UpdateSelection()
            {
                // A row whose Unloaded came before its Loaded (see
                // NativeSidebarRow) stayed registered with everything it holds.
                if (!row.IsLoaded) { sidebarSelectionUpdates.Remove(UpdateSelection); return; }
                var selectedNow = SelectedNow();
                if (row.IsSelected != selectedNow) row.IsSelected = selectedNow;
                if (selectedNow && !ReferenceEquals(list.SelectedItem, row)) list.SelectedItem = row;
                else if (!selectedNow && ReferenceEquals(list.SelectedItem, row)) list.SelectedItem = null;
                PaintSelection(); updateUnread?.Invoke();
            }
            row.PointerEntered += (_, _) => { hovering = true; PaintSelection(); };
            row.PointerExited += (_, _) => { hovering = false; PaintSelection(); };
            row.Loaded += (_, _) => { if (!row.IsLoaded) return; sidebarSelectionUpdates.Add(UpdateSelection); UpdateSelection(); };
            row.Unloaded += (_, _) => { if (row.IsLoaded) return; sidebarSelectionUpdates.Remove(UpdateSelection); hovering = false; };
            BindSidebarRowName(row, content);
            list.Items.Add(row); if (SelectedNow()) list.SelectedItem = row;
        }
        var visited = new HashSet<string>(); var query = search.Text.Trim(); bool Match(string value) => value.Contains(query, StringComparison.OrdinalIgnoreCase);
        void Chat(ListView list, string who, string title, string subtitle, string avatar, string state = "", bool secretarySetup = false)
        {
            var key = who.Length == 0 ? "group" : "member:" + who; var id = org; var secretary = secretarySetup || who.Length > 0 && who == snap["org"].Text("secretary");
            var row = new Grid { ColumnSpacing = 9, UseLayoutRounding = false }; row.ColumnDefinitions.Add(new() { Width = new GridLength(30) }); row.ColumnDefinitions.Add(new() { Width = new GridLength(1, GridUnitType.Star) }); row.ColumnDefinitions.Add(new() { Width = GridLength.Auto });
            var face = SidebarFace(who, avatar, state, secretary); face.VerticalAlignment = VerticalAlignment.Center; face.HorizontalAlignment = HorizontalAlignment.Left; row.Children.Add(face);
            var text = new StackPanel { Spacing = 0, VerticalAlignment = VerticalAlignment.Center, UseLayoutRounding = false };
            // The name may shrink, while a role badge keeps its intrinsic size.
            // Left alignment keeps a short name's badge immediately after it;
            // an Auto name column instead expands outside the available row.
            var heading = new Grid { ColumnSpacing = 6, HorizontalAlignment = HorizontalAlignment.Left, UseLayoutRounding = false }; heading.ColumnDefinitions.Add(new() { Width = new GridLength(1, GridUnitType.Star) });
            var name = SidebarLine(title, 13.3, 550, 17.955, Ink);
            heading.Children.Add(name);
            OverviewBadgeView? tag = null;
            if (secretary && !secretarySetup) tag = SidebarTag(OverviewRoleName(who, T("common.secretary")), true);
            else if (snap.Rows("members").FirstOrDefault(m => m.Text("name") == who).Flag("leader")) tag = SidebarTag(T("common.leader"), false);
            if (tag != null) { heading.ColumnDefinitions.Add(new() { Width = GridLength.Auto }); Grid.SetColumn(tag, 1); heading.Children.Add(tag); }
            text.SizeChanged += (_, args) => { LayoutFeedback.Note("sidebar:heading_max", args.NewSize.Width, args.PreviousSize.Width); heading.MaxWidth = args.NewSize.Width; };
            text.Children.Add(heading);
            if (subtitle.Length > 0)
            {
                // Both group and private previews use this actual single-line
                // production renderer. Keep full text in its native Text peer;
                // the existing row tooltip and row selection remain unchanged.
                var sub = SidebarLine(subtitle, 12, 400, 16.2, Muted);
                text.Children.Add(sub);
            }
            Grid.SetColumn(text, 1); row.Children.Add(text);
            if (!secretary && who.Length > 0) { var record = snap.Rows("members").FirstOrDefault(m => m.Text("name") == who); SidebarToolTip(row, who + (record.Text("role").Length > 0 ? " · " + record.Text("role") : "")); }
            var info = new StackPanel { Spacing = 3, HorizontalAlignment = HorizontalAlignment.Right, VerticalAlignment = VerticalAlignment.Top, Padding = new Thickness(0, 1, 0, 0), UseLayoutRounding = false };
            var head = snap["chats"]?[key]; var at = head?["last"].Text("at") ?? "";
            if (!secretary && who.Length > 0 && head == null) at = snap.Rows("members").FirstOrDefault(m => m.Text("name") == who).Text("doing_at");
            if (at.Length > 0) { var clock = SidebarText(ShortWhen(at), 11, true); clock.IsTextSelectionEnabled = false; info.Children.Add(clock); }
            bool IsSelected() => org == id && member == who && !secretarySetup;
            var unread = IsSelected() || secretarySetup ? 0 : Unread(key);
            // Keep the actual badge control so selection/read-state changes
            // can update it without rebuilding the row or losing its UIA peer.
            var unreadBadge = OverviewCount(unread); unreadBadge.UseLayoutRounding = false;
            unreadBadge.HorizontalAlignment = HorizontalAlignment.Right;
            if (unreadBadge.Content is TextBlock initialCount) initialCount.UseLayoutRounding = false;
            void UpdateUnread()
            {
                // A stale row awaiting unload belongs to its original org;
                // never read another organization's counts into that badge.
                if (org != id) return;
                var count = IsSelected() || secretarySetup ? 0 : Unread(key);
                if (unreadBadge.Content is TextBlock countText) countText.Text = count > 99 ? "99+" : count.ToString();
                unreadBadge.Visibility = count > 0 ? Visibility.Visible : Visibility.Collapsed;
            }
            UpdateUnread(); info.Children.Add(unreadBadge);
            Grid.SetColumn(info, 2); row.Children.Add(info); Add(list, row, secretarySetup ? SecretarySetup : () => Select(id, who), IsSelected(), chat: true, unreadBadge: unreadBadge,
                automationId: secretarySetup ? "sidebar-setup/" + id : "sidebar-chat/" + id + "/" + who,
                isSelected: IsSelected, updateUnread: UpdateUnread);
        }
        // A member of an organization that is not the open one, from the
        // organization list: who it is and what it does there, with its leader
        // and secretary marked and a seat held as head of an organization below
        // noted. Clicking it opens that organization at this member's chat.
        void Member(ListView list, JsonNode? seat, string id)
        {
            var who = seat.Text("name"); var title = seat.Text("display").Length > 0 ? seat.Text("display") : who;
            var row = new Grid { ColumnSpacing = 9, UseLayoutRounding = false }; row.ColumnDefinitions.Add(new() { Width = new GridLength(30) }); row.ColumnDefinitions.Add(new() { Width = new GridLength(1, GridUnitType.Star) });
            var face = SidebarFace(who, seat.Text("avatar"), "", false, title); face.VerticalAlignment = VerticalAlignment.Center; face.HorizontalAlignment = HorizontalAlignment.Left; row.Children.Add(face);
            var text = new StackPanel { Spacing = 0, VerticalAlignment = VerticalAlignment.Center, UseLayoutRounding = false };
            var heading = new Grid { ColumnSpacing = 6, HorizontalAlignment = HorizontalAlignment.Left, UseLayoutRounding = false }; heading.ColumnDefinitions.Add(new() { Width = new GridLength(1, GridUnitType.Star) });
            heading.Children.Add(SidebarLine(title, 13.3, 550, 17.955, Ink));
            void Tag(OverviewBadgeView tag) { heading.ColumnDefinitions.Add(new() { Width = GridLength.Auto }); Grid.SetColumn(tag, heading.ColumnDefinitions.Count - 1); heading.Children.Add(tag); }
            if (seat.Flag("leader")) Tag(SidebarTag(T("common.leader"), false));
            if (seat.Flag("secretary")) Tag(SidebarTag(T("common.secretary"), true));
            var office = seat?["ex_officio"] is { } held ? T("card.ex_officio", ("org", held.Text("org_name"))) : "";
            if (office.Length > 0) Tag(SidebarTag(T("card.ex_officio_tag"), false, neutral: true));
            text.SizeChanged += (_, args) => { LayoutFeedback.Note("sidebar:heading_max", args.NewSize.Width, args.PreviousSize.Width); heading.MaxWidth = args.NewSize.Width; };
            text.Children.Add(heading);
            var subtitle = seat.Text("role").Length > 0 ? seat.Text("role") : office;
            if (subtitle.Length > 0) text.Children.Add(SidebarLine(subtitle, 12, 400, 16.2, Muted));
            Grid.SetColumn(text, 1); row.Children.Add(text);
            SidebarToolTip(row, who + (seat.Text("role").Length > 0 ? " · " + seat.Text("role") : "") + (office.Length > 0 ? "\n" + office : ""));
            Add(list, row, () => Select(id, who), false, chat: true, automationId: "sidebar-member/" + id + "/" + who, isSelected: () => false);
        }
        void Node(JsonNode? item, int depth)
        {
            var id = item.Text("id"); if (!visited.Add(id)) return;
            bool Finds(JsonNode? m) => Match(m.Text("name")) || Match(m.Text("display")) || Match(m.Text("role"));
            // The open organization lists its chats from its own snapshot. Any
            // other lists its own members from the organization list: every
            // layer has members of its own, also one with organizations below.
            var selected = id == org; var members = selected ? snap.Rows("members").Where(Finds).ToArray() : [];
            var roster = !selected ? item.Rows("roster").Where(Finds).ToArray() : [];
            var orgMatch = Match(item.Text("name")) || Match(item.Text("purpose")); var children = orgs.Where(o => o.Text("parent") == id).ToArray();
            var organizationState = new NativeSidebarOrganization(
                () =>
                {
                    // The open one and one with organizations below it start
                    // unfolded; any other starts folded, listing no members.
                    var opens = id == org || orgs.Any(o => o.Text("parent") == id);
                    return new NativeSidebarOrganizationState(opens || item.Rows("roster").Count > 0,
                        opens ? folded.Contains(id) : !unfolded.Contains(id), search.Text.Trim().Length > 0);
                },
                value =>
                {
                    if (value) { folded.Add(id); unfolded.Remove(id); } else { folded.Remove(id); unfolded.Add(id); }
                    SaveViewState(); RefoldSidebar();
                });
            var foldable = organizationState.Current.CanExpand; var collapsed = organizationState.Current.HidesDescendants;
            if (query.Length == 0 || orgMatch || members.Length > 0 || roster.Length > 0)
            {
                Queue(() =>
                {
                void Fold() => organizationState.TogglePersisted();
                var row = new Grid { ColumnSpacing = 8, UseLayoutRounding = false }; row.ColumnDefinitions.Add(new() { Width = new GridLength(14) }); row.ColumnDefinitions.Add(new() { Width = new GridLength(22) }); row.ColumnDefinitions.Add(new() { Width = new GridLength(1, GridUnitType.Star) }); row.ColumnDefinitions.Add(new() { Width = GridLength.Auto });
                var arrow = (ReferenceVectorIcon)ReferenceIcon("chev", 14); arrow.Foreground = Muted;
                // This row stays mounted when it folds: turn its arrow in place.
                void Turn()
                {
                    if (!organizationState.Current.Expanded) { arrow.ClearValue(UIElement.RenderTransformProperty); return; }
                    arrow.RenderTransformOrigin = new(.5, .5); arrow.RenderTransform = new Microsoft.UI.Xaml.Media.RotateTransform { Angle = 90 };
                }
                Turn(); organizationState.Changed = Turn;
                var arrowHit = new Border { Child = arrow, Padding = new Thickness(3), Margin = new Thickness(-3), CornerRadius = new CornerRadius(5), VerticalAlignment = VerticalAlignment.Center, Background = new Microsoft.UI.Xaml.Media.SolidColorBrush(Microsoft.UI.Colors.Transparent) };
                arrowHit.PointerPressed += (_, e) => { if (foldable && e.GetCurrentPoint(arrowHit).Properties.IsLeftButtonPressed) { e.Handled = true; Fold(); } }; row.Children.Add(arrowHit);
                var badge = SidebarOrgFace(item!); badge.VerticalAlignment = VerticalAlignment.Center; Grid.SetColumn(badge, 1); row.Children.Add(badge);
                var label = SidebarText(item.Text("name"), 13.44, weight: 600, lineHeight: 18.144); label.IsTextSelectionEnabled = false; label.MaxLines = 2; label.TextTrimming = TextTrimming.CharacterEllipsis; label.VerticalAlignment = VerticalAlignment.Center; Grid.SetColumn(label, 2); row.Children.Add(label); SidebarToolTip(row, item.Text("name") + (item.Text("purpose").Length > 0 ? "\n" + item.Text("purpose") : ""));
                if (!selected && item.Text("last_at").Length > 0) { var time = SidebarText(ShortWhen(item.Text("last_at")), 11.5, true); time.IsTextSelectionEnabled = false; time.VerticalAlignment = VerticalAlignment.Center; Grid.SetColumn(time, 3); row.Children.Add(time); }
                var context = new MenuFlyout(); var chart = new MenuFlyoutItem { Text = T("appmenu.org_chart") }; chart.Click += async (_, _) => await Run(() => ShowChart(id)); context.Items.Add(chart); row.ContextFlyout = context;
                if (item.Text("status") is not ("" or "active")) row.Opacity = .55;
                var organizationRows = Rows(); Add(organizationRows, row, () => { if (org == id) { Fold(); return Task.CompletedTask; } return Select(id); }, selected, depth * 16, organization: organizationState,
                    automationId: "sidebar-org/" + id, isSelected: () => org == id);
                return organizationRows;
                }, "org:" + id);
                // Chats and members sit under their own organization, however deep it is.
                var firstChat = true; var indent = 10 + depth * 16;
                void QueueRows(string key, Action<ListView> fill)
                {
                    var topPadding = firstChat ? 2 : 0; firstChat = false;
                    Queue(() =>
                    {
                        var chats = Rows(); fill(chats);
                        return new Border { Child = chats, BorderThickness = new Thickness(1, 0, 0, 0),
                            BorderBrush = Paint("DEDBD4", "3A3936"), Padding = new Thickness(14, topPadding, 0, 0),
                            Margin = new Thickness(indent, 0, 0, 0), UseLayoutRounding = false };
                    }, key);
                }
                if (selected && !collapsed)
                {
                    void QueueChat(string who, string title, string subtitle, string avatar, string state = "", bool secretarySetup = false) =>
                        QueueRows(secretarySetup ? "setup:" + id : "chat:" + id + "/" + who, chats => Chat(chats, who, title, subtitle, avatar, state, secretarySetup));
                    if (orgMatch || Match(T("common.group_chat"))) QueueChat("", T("common.group_chat"), LastLine("group").Length > 0 ? LastLine("group") : T("side.group_sub"), "");
                    var secretary = snap["org"].Text("secretary"); var sec = snap.Rows("members").FirstOrDefault(m => m.Text("name") == secretary);
                    if (query.Length == 0 || Match(T("common.secretary")) || sec != null && members.Contains(sec))
                    {
                        if (secretary.Length == 0) QueueChat("", T("side.set_secretary"), T("side.secretary_hint"), "", secretarySetup: true);
                        else QueueChat(secretary, T("common.secretary"), LastLine("member:" + secretary).Length > 0 ? LastLine("member:" + secretary) : sec.Text("doing").Length > 0 ? sec.Text("doing") : sec.Text("detail"), sec.Text("avatar"), sec.Text("state"));
                    }
                    // The leader first, then the others in the order they joined.
                    foreach (var m in members.Where(m => !m.Flag("secretary")).OrderByDescending(m => m.Flag("leader"))) QueueChat(m.Text("name"), Display(m.Text("name")), m.Text("doing").Length > 0 ? T("side.doing", ("doing", m.Text("doing"))) : LastLine("member:" + m.Text("name")).Length > 0 ? LastLine("member:" + m.Text("name")) : m.Text("role").Length > 0 ? m.Text("role") : MemberState(m.Text("state")), m.Text("avatar"), m.Text("state"));
                    Queue(() =>
                    {
                    var add = QuietButton("", AddMember); add.Foreground = Muted; add.HorizontalAlignment = HorizontalAlignment.Stretch; add.Padding = new Thickness(8, 6, 8, 6); add.MinHeight = 0; add.CornerRadius = new CornerRadius(8);
                    var addContent = new StackPanel { Orientation = Orientation.Horizontal, Spacing = 8 }; addContent.Children.Add(ReferenceIcon("plus", 14)); var addText = SidebarText(T("common.add_member"), 12.5, true); addText.IsTextSelectionEnabled = false; addContent.Children.Add(addText); add.Content = addContent;
                    Microsoft.UI.Xaml.Automation.AutomationProperties.SetName(add, NativeGlyphWarmup.SourceText(addText));
                    return new Border { Child = add, BorderThickness = new Thickness(1, 0, 0, 0), BorderBrush = Paint("DEDBD4", "3A3936"), Padding = new Thickness(14, firstChat ? 2 : 0, 0, 8), Margin = new Thickness(indent, 0, 0, 0), UseLayoutRounding = false };
                    }, "add:" + id);
                }
                else if (!collapsed)
                    foreach (var m in roster) QueueRows("member:" + id + "/" + m.Text("name"), list => Member(list, m, id));
            }
            if (collapsed) return; foreach (var child in children) Node(child, depth + 1);
        }
        foreach (var item in orgs.Where(o => o.Text("parent").Length == 0 || !orgs.Any(p => p.Text("id") == o.Text("parent")))) Node(item, 0);
        if (orgs.Count == 0) Queue(() => new Border { Padding = new Thickness(10, 8, 10, 8), Child = OverviewText(T("side.no_orgs"), muted: true) }, "empty");
        return tree;
    }
    private void DrawSidebarFooter()
    {
        sidebarFooter.Padding = new Thickness(8); sidebarFooter.Spacing = 0; sidebarFooter.BorderBrush = Line; sidebarFooter.BorderThickness = new Thickness(0, 1, 0, 0);
        var profile = QuietButton("", Settings); profile.Padding = new Thickness(8, 6, 8, 6); profile.CornerRadius = new CornerRadius(8); profile.HorizontalAlignment = HorizontalAlignment.Stretch; ToolTipService.SetToolTip(profile, T("page.me"));
        var identity = new Grid { ColumnSpacing = 10 }; identity.ColumnDefinitions.Add(new() { Width = GridLength.Auto }); identity.ColumnDefinitions.Add(new() { Width = new GridLength(1, GridUnitType.Star) }); var human = SidebarFace("human", preferences.Text("avatar"), "", false); human.VerticalAlignment = VerticalAlignment.Center; identity.Children.Add(human);
        var labels = new StackPanel { UseLayoutRounding = false }; var nameLabel = SidebarText(Display("human"), 13.3, weight: 600); nameLabel.TextWrapping = TextWrapping.NoWrap; nameLabel.TextTrimming = TextTrimming.CharacterEllipsis; labels.Children.Add(nameLabel); var profileLabel = SidebarText(T("side.profile"), 11.5, true); profileLabel.TextWrapping = TextWrapping.NoWrap; profileLabel.TextTrimming = TextTrimming.CharacterEllipsis; labels.Children.Add(profileLabel); Grid.SetColumn(labels, 1); identity.Children.Add(labels); profile.Content = identity;
        // The reference's #me title is only a tooltip; its spoken name comes
        // from these actual children. Image avatars do not contribute alt text.
        var profileNameParts = new List<string>();
        foreach (var picture in human.Children.OfType<PersonPicture>())
            if (picture.Tag is Border { Child: TextBlock initials } && NativeGlyphWarmup.SourceText(initials).Length > 0)
                profileNameParts.Add(NativeGlyphWarmup.SourceText(initials));
        profileNameParts.Add(NativeGlyphWarmup.SourceText(nameLabel)); profileNameParts.Add(NativeGlyphWarmup.SourceText(profileLabel));
        Microsoft.UI.Xaml.Automation.AutomationProperties.SetName(profile, string.Join(" ", profileNameParts.Where(part => part.Length > 0)));
        var settings = IconButton("\uE713", "common.settings", Settings); settings.Content = ReferenceIcon("gear", 18); settings.Padding = new Thickness(0); settings.Foreground = Paint("5A5853", "B8B5AE"); settings.HorizontalContentAlignment = HorizontalAlignment.Center; settings.VerticalContentAlignment = VerticalAlignment.Center; settings.VerticalAlignment = VerticalAlignment.Center; var footer = TwoColumns(profile, settings); footer.ColumnSpacing = 4; sidebarFooter.Children.Add(footer);
    }
    private TextBlock SidebarText(string value, double size = 12.5, bool muted = false, ushort weight = 400, double lineHeight = 0)
    {
        var text = OverviewText(value, size, muted, weight, lineHeight); text.UseLayoutRounding = false;
        return text;
    }
    // A replaced sidebar row whose list still had it selected outlived its
    // removal (the opened organization's row, one more at every redraw:
    // 143 after 200 switches), while unselected rows were collected. Leave
    // the list without a selection as the row goes.
    private static void ReleaseSidebarRow(UIElement row)
    {
        if (row is ListView { SelectedItem: not null } list) list.SelectedItem = null;
        else if (row is Border { Child: ListView { SelectedItem: not null } wrapped }) wrapped.SelectedItem = null;
    }
    // A sidebar row's tooltip opens to its right, over the chat. Above the
    // pointer (the default) it covered the row above, and a click there went
    // to the tooltip's own window instead: the chat never opened.
    private static void SidebarToolTip(FrameworkElement row, string text)
    {
        ToolTipService.SetToolTip(row, text);
        ToolTipService.SetPlacement(row, Microsoft.UI.Xaml.Controls.Primitives.PlacementMode.Right);
    }
    // One trimmed line of a sidebar row, drawn by the system text renderer: no glyph preparation, surface or paint
    // callback per row, and the full text stays in its accessible Text.
    private TextBlock SidebarLine(string value, double size, ushort weight, double lineHeight, Brush foreground)
    {
        var line = OverviewText(value, size, false, weight, lineHeight);
        line.TextWrapping = TextWrapping.NoWrap; line.TextTrimming = TextTrimming.CharacterEllipsis; line.MaxLines = 1;
        line.IsTextSelectionEnabled = false; line.UseLayoutRounding = false; line.Foreground = foreground;
        return line;
    }
    private static void BindSidebarRowName(ListViewItem row, UIElement content)
    {
        // A Grid is not a text content object: the stock ListViewItem peer
        // reports an empty Name. Derive this production row's accessible name
        // from its own mounted labels, including avatar initials and badges.
        var callbacks = new List<(DependencyObject Target, DependencyProperty Property, long Token)>();
        void Update()
        {
            var parts = new List<string>();
            void Read(DependencyObject node)
            {
                if (node is UIElement ui && (ui.Visibility != Visibility.Visible || ui.Opacity <= 0)) return;
                if (node is TextBlock text)
                {
                    var value = System.Text.RegularExpressions.Regex.Replace(text.Text, @"\s+", " ").Trim();
                    if (value.Length > 0) parts.Add(value);
                    return;
                }
                if (node is NativeLabel label)
                {
                    var value = System.Text.RegularExpressions.Regex.Replace(label.Text, @"\s+", " ").Trim();
                    if (value.Length > 0) parts.Add(value);
                    return;
                }
                for (var i = 0; i < VisualTreeHelper.GetChildrenCount(node); i++) Read(VisualTreeHelper.GetChild(node, i));
            }
            Read(content);
            Microsoft.UI.Xaml.Automation.AutomationProperties.SetName(row, string.Join(" ", parts));
        }
        void Clear()
        {
            foreach (var (target, property, token) in callbacks) target.UnregisterPropertyChangedCallback(property, token);
            callbacks.Clear();
        }
        void Watch(DependencyObject node)
        {
            void Property(DependencyProperty property) => callbacks.Add((node, property, node.RegisterPropertyChangedCallback(property, (_, _) => Update())));
            if (node is TextBlock) Property(TextBlock.TextProperty);
            if (node is UIElement) { Property(UIElement.VisibilityProperty); Property(UIElement.OpacityProperty); }
            for (var i = 0; i < VisualTreeHelper.GetChildrenCount(node); i++) Watch(VisualTreeHelper.GetChild(node, i));
        }
        // Only while really loaded (see NativeSidebarRow): these callbacks on
        // the row's own elements capture the row, and missed clearing kept it.
        row.Loaded += (_, _) => { if (!row.IsLoaded) return; Clear(); Watch(content); Update(); };
        row.Unloaded += (_, _) => { if (!row.IsLoaded) Clear(); };
    }
    private OverviewBadgeView SidebarTag(string text, bool secretary, bool neutral = false)
    {
        var label = SidebarText(text, 10.5, weight: 600, lineHeight: 18); label.IsTextSelectionEnabled = false; label.TextWrapping = TextWrapping.NoWrap; label.Foreground = neutral ? Paint("5A5853", "B8B5AE") : secretary ? Paint("7058B8", "A894E0") : Accent;
        return new OverviewBadgeView { Content = label, FontSize = 10.5, FontWeight = Microsoft.UI.Text.FontWeights.SemiBold, Foreground = label.Foreground, Background = neutral ? Paint("EFEEEA", "262624") : secretary ? Paint("EFEBF8", "2E2A3D") : OverviewAlpha(Accent, .13), Padding = new Thickness(6, 0, 6, 0), CornerRadius = new CornerRadius(5), VerticalAlignment = VerticalAlignment.Center, UseLayoutRounding = false };
    }
    private PersonPicture SidebarOrgFace(JsonNode organization)
    {
        var badge = OverviewOrgBadge(organization, organization.Text("kind") == "subgroup");
        return SidebarPicture(organization.Text("name"), badge, 22);
    }
    private Grid SidebarFace(string who, string url, string state, bool secretary, string? label = null)
    {
        label ??= who.Length > 0 ? Display(who) : T("common.group_chat");
        var painted = who.Length == 0 && !secretary ? ChatAvatar(false) : secretary && url.Length == 0 ? ChatAvatar(true) : AvatarPaint(url, label, 28);
        if (painted is Border face) { face.CornerRadius = new CornerRadius(8); if (face.Child is TextBlock initial) { initial.FontSize = 12; initial.FontWeight = new Windows.UI.Text.FontWeight { Weight = 650 }; } }
        var result = new Grid { Width = 28, Height = 28 }; result.Children.Add(SidebarPicture(label, painted, 28));
        if (state is not ("" or "idle"))
        {
            var color = state switch { "working" or "running" => Paint("3E9B5E", "6CC287"), "active" => Paint("75A782", "669572"), "waiting" or "starting" => Paint("B7791F", "E2B15A"), "error" => Paint("C2412D", "EE8A78"), _ => Paint("B8B5AF", "5F5D58") };
            FrameworkElement dot = state == "vacant"
                ? new NativeStateDotView(Paint("F8F7F5", "191918"), color)
                : new Microsoft.UI.Xaml.Shapes.Ellipse { Width = 10, Height = 10, Stroke = Paint("F8F7F5", "191918"), StrokeThickness = 2, Fill = color };
            dot.Margin = new Thickness(0, 0, -2, -2); dot.HorizontalAlignment = HorizontalAlignment.Right; dot.VerticalAlignment = VerticalAlignment.Bottom;
            result.Children.Add(dot);
        }
        return result;
    }
    private PersonPicture SidebarPicture(string label, UIElement paint, int size)
    {
        var composition = new NativeAvatarPicture(label, paint, size);
        return composition.Picture;
    }
    private async Task ShowCopies()
    {
        expandedCopies.Clear();
        copiesBody = new VirtualRows { Spacing = 12, Padding = new Thickness(22), Width = Math.Min(760, root.ActualWidth - 32) };
        var body = copiesBody; DrawCopies();
        var scroll = Scroll(body); scroll.MaxHeight = root.ActualHeight - 56;
        var dialog = new NativeContentDialog { XamlRoot = root.XamlRoot, Content = scroll };
        Microsoft.UI.Xaml.Automation.AutomationProperties.SetName(dialog, T("cc.title"));
        dialog.Opened += (_, _) =>
        {
            dialog.Resources["ContentDialogPadding"] = new Thickness(0); dialog.Resources["ContentDialogMaxHeight"] = root.ActualHeight - 56;
            if (DialogPart<ContentPresenter>(dialog, "Content") is { } presenter) { presenter.Margin = new Thickness(0); presenter.Padding = new Thickness(0); }
            if (DialogPart<Border>(dialog, "BackgroundElement") is { } background) background.Padding = new Thickness(0);
            if (DialogPart<ScrollViewer>(dialog, "ContentScrollViewer") is { } wrapper) { wrapper.Padding = new Thickness(0); wrapper.VerticalScrollBarVisibility = ScrollBarVisibility.Disabled; }
            if (DialogPart<Grid>(dialog, "CommandSpace") is { } commands) commands.Visibility = Visibility.Collapsed;
        };
        await Dialog(dialog, contentOwnsPadding: true); if (copiesBody == body) copiesBody = null;
    }
    private void CopyNotifications(JsonNode? fresh)
    {
        if (!active && preferences.Flag("notify") && fresh != null)
            Notify(T("cc.notify", ("org", fresh.Text("org_name")), ("id", fresh.Text("protocol_id")), ("title", fresh.Text("title"))),
                "Relic · " + T("cc.title"));
    }
    private void DrawCopies()
    {
        if (copiesBody == null) return; var content = copiesBody; content.Children.Clear();
        var heading = new StackPanel { Orientation = Orientation.Horizontal, Spacing = 8, VerticalAlignment = VerticalAlignment.Center };
        var symbol = (ReferenceVectorIcon)ReferenceIcon("cc", 18); symbol.Foreground = Paint("5A5853", "B8B5AE"); heading.Children.Add(symbol);
        heading.Children.Add(OverviewText(T("cc.title"), 17, weight: 650));
        var unread = copyInbox.Unread; if (unread > 0) heading.Children.Add(OverviewCount(unread));
        var close = IconButton("\uE711", "common.close", () => { visibleDialog?.Hide(); return Task.CompletedTask; }); close.Width = close.Height = 30;
        content.Children.Add(OverviewHeading(heading, close));
        var intro = OverviewText(T("cc.intro"), 13, lineHeight: 22.1); intro.Foreground = Paint("5A5853", "B8B5AE"); content.Children.Add(intro);
        var list = content;
        if (copies.Count == 0) list.Children.Add(new Border { Padding = new Thickness(10, 8, 10, 8), Child = OverviewText(T("cc.empty"), 14, true) });
        foreach (var c in copies)
        {
            list.Children.Add(() =>
            {
            var card = new StackPanel { Spacing = 8 }; var live = c.Text("status") == "active" && c.Text("org_status") is "" or "active";
            var badges = new ActionRow { Spacing = 6, HorizontalAlignment = HorizontalAlignment.Right, VerticalAlignment = VerticalAlignment.Top };
            if (!c.Flag("read"))
            {
                var badge = OverviewChip(T("cc.unread")); badge.Background = OverviewAlpha(Accent, .13); badge.Foreground = Accent;
                if (badge.Content is TextBlock label) label.Foreground = Accent; badges.Children.Add(badge);
            }
            if (c.Text("supersedes").Length > 0) badges.Children.Add(OverviewChip(T("cc.revision")));
            var stateStyle = c.Text("org_status") is not ("" or "active") ? "" : c.Text("status") == "active" ? "ok" : c.Text("status") == "retired" && c.Text("retired_by") == "human" ? "bad" : "";
            badges.Children.Add(OverviewChip(CopyState(c!), stateStyle));
            var top = new Grid { ColumnSpacing = 10 }; top.ColumnDefinitions.Add(new() { Width = GridLength.Auto }); top.ColumnDefinitions.Add(new() { Width = new GridLength(1, GridUnitType.Star) }); top.ColumnDefinitions.Add(new() { Width = GridLength.Auto });
            var organization = orgs.FirstOrDefault(o => o.Text("id") == c.Text("org")) ?? new JsonObject { ["id"] = c.Text("org"), ["name"] = c.Text("org_name") };
            var avatar = SidebarOrgFace(organization!); avatar.VerticalAlignment = VerticalAlignment.Top; avatar.Margin = new Thickness(0, 2, 0, 0); top.Children.Add(avatar);
            var titles = new StackPanel(); var orgName = OverviewText(c.Text("org_name"), 12, true, lineHeight: 16.8); orgName.TextWrapping = TextWrapping.NoWrap; orgName.TextTrimming = TextTrimming.CharacterEllipsis; titles.Children.Add(orgName);
            var title = new RichTextBlock { FontFamily = new FontFamily(FontFamilies.UI), FontSize = 14, FontWeight = new Windows.UI.Text.FontWeight { Weight = 650 }, Foreground = Ink, TextWrapping = TextWrapping.Wrap, LineHeight = 19.6, LineStackingStrategy = LineStackingStrategy.BlockLineHeight, IsTextSelectionEnabled = true };
            var paragraph = new Paragraph(); paragraph.Inlines.Add(new Run { Text = c.Text("protocol_id"), FontFamily = new FontFamily("Cascadia Code"), FontSize = 12.88, FontWeight = Microsoft.UI.Text.FontWeights.SemiBold, Foreground = Paint("5A5853", "B8B5AE") }); paragraph.Inlines.Add(new Run { Text = " " + c.Text("title") }); title.Blocks.Add(paragraph); titles.Children.Add(title);
            Grid.SetColumn(titles, 1); top.Children.Add(titles); Grid.SetColumn(badges, 2); top.Children.Add(badges);
            top.SizeChanged += (_, args) => { LayoutFeedback.Note("copies:badges_max", args.NewSize.Width, args.NewSize.Height); badges.MaxWidth = args.NewSize.Width * .45; }; card.Children.Add(top);
            card.Children.Add(new Border { Child = Rich(c.Text("summary"), documentStyle: true), Background = live ? Paint("F8F7F5", "191918") : Paint("FFFFFF", "1F1F1E"), BorderBrush = Line, BorderThickness = new Thickness(1), Padding = new Thickness(12, 8, 12, 8), CornerRadius = new CornerRadius(10), Opacity = live ? 1 : .8 });
            var metadata = new List<string> { T(c?["issued_by"].Text("member").Length > 0 ? "cc.issued_by" : "cc.proposed_by", ("name", c.Text("author_display"))) };
            if (c.Rows("approved_display").Count > 0) metadata.Add(T("cc.approved_by", ("names", words.List(c.Rows("approved_display").Select(n => n.Text())))));
            if (c.Text("activated_at").Length > 0) metadata.Add(T("cc.effective", ("when", When(c.Text("activated_at")))));
            if (c.Text("supersedes").Length > 0) metadata.Add(T("cc.replaces", ("id", c.Text("supersedes")))); card.Children.Add(OverviewText(string.Join(" · ", metadata), 12, true));
            var stats = c?["stats"];
            string Count(string key) => stats.Text(key).Length > 0 ? stats.Text(key) : "0";
            card.Children.Add(OverviewText(stats.Text("total") is "" or "0" ? T("cc.stats_none") : T("cc.stats", ("n", Count("total")), ("allow", Count("allow")), ("deny", Count("deny")), ("review", Count("review")), ("error", Count("error"))), 12, true));
            if (c.Rows("rules").Any(r => r.Text("effect") == "check"))
            {
                var rules = CheckRules(c.Rows("rules"));
                if (rules is Expander disclosure) { disclosure.IsExpanded = expandedCopies.Contains(c.Text("id")); disclosure.Expanding += (_, _) => expandedCopies.Add(c.Text("id")); disclosure.Collapsed += (_, _) => expandedCopies.Remove(c.Text("id")); }
                card.Children.Add(rules);
            }
            var actions = new ActionRow { Spacing = 6 };
            if (!c.Flag("read"))
            {
                var ack = OverviewAction(T("cc.ack"), async () => { await api!.Post("/api/cc/" + c.Text("id") + "/read", new { }); await Refresh(); });
                var row = new StackPanel { Orientation = Orientation.Horizontal, Spacing = 6, VerticalAlignment = VerticalAlignment.Center }; row.Children.Add(ReferenceIcon("check", 14));
                if (ack.Content is UIElement label) { ack.Content = null; row.Children.Add(label); } ack.Content = row; actions.Children.Add(ack);
                // The native Button peer cannot derive its label from the
                // compound icon/text panel. Preserve the action's spoken name.
                Microsoft.UI.Xaml.Automation.AutomationProperties.SetName(ack, T("cc.ack"));
            }
            if (live)
            {
                var retire = OverviewAction(T("cc.retire"), async () =>
            {
                if (!await Confirm(T("cc.retire_confirm", ("id", c.Text("protocol_id")), ("title", c.Text("title")), ("org", c.Text("org_name"))))) return;
                try { await api!.Post("/api/cc/" + c.Text("id") + "/retire", new { }); await Refresh(); Note(T("cc.retired", ("id", c.Text("protocol_id")), ("title", c.Text("title")))); await ShowCopies(); }
                catch (Exception ex) { Note(T("cc.retire_failed", ("error", ex.Message))); }
                }); if (retire.Content is TextBlock label) label.Foreground = Paint("C2412D", "EE8A78"); actions.Children.Add(retire);
            }
            if (actions.Children.Count > 0) card.Children.Add(actions);
            var surface = new Border { Child = card, Background = live ? Paint("FFFFFF", "252523") : Paint("F8F7F5", "191918"), BorderBrush = Line, BorderThickness = new Thickness(1), CornerRadius = new CornerRadius(12), Padding = new Thickness(14, 12, 14, 12) };
            if (!c.Flag("read"))
            {
                var a = Accent.Color; var b = Line.Color;
                surface.BorderBrush = new SolidColorBrush(Windows.UI.Color.FromArgb(255, (byte)Math.Round(a.R * .45 + b.R * .55), (byte)Math.Round(a.G * .45 + b.G * .55), (byte)Math.Round(a.B * .45 + b.B * .55)));
                surface.Padding = new Thickness(0); surface.Child = null;
                surface.Child = new Border { Child = card, BorderBrush = Accent, BorderThickness = new Thickness(3, 0, 0, 0), CornerRadius = new CornerRadius(11), Padding = new Thickness(11, 12, 14, 12) };
            }
            return surface;
            });
        }
        content.Commit();
    }
    private string CopyState(JsonNode c) => c.Text("org_status") is not ("" or "active") ? T("cc.status_ended") : c.Text("status") == "active" ? T("cc.status_active") : c.Text("status") == "retired" && c.Text("retired_by") == "human" ? T("cc.status_retired_person") : c.Text("status") == "superseded" ? T("cc.status_superseded", ("id", c.Text("superseded_by"))) : T("cc.status_retired");
}
