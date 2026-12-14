import SwiftUI
import RelicCore
import AppKit

struct ChartView: View {
    @EnvironmentObject var m: Model
    @State private var chart = Node()
    @State private var zoom: CGFloat = 1
    @State private var lastZoom: CGFloat = 1
    @State private var offset = CGSize.zero
    @State private var baseOffset = CGSize.zero
    @State private var showEnded = true
    @State private var showShared = true
    @State private var hovered = ""
    @State private var autoFit = true
    @State private var fitFocus = ""
    @State private var draggedUntil = Date.distantPast
    @State private var viewport = CGSize(width: 760, height: 360)
    /// The same layout as Windows (Relic.Core OrganizationLayout; scripts/orgchart_layout.py is the reference): it fits the
    /// viewport when it can at a readable scale, and otherwise keeps its width readable and continues downwards.
    private var layout: OrganizationLayout { OrganizationLayout(chart["orgs"].rows.filter { showEnded || $0["status"].text == "active" }, viewport: viewport) }
    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            HStack(spacing: 12) {
                ReferenceLabel(m.t("chart.title"), size: 15.5, weight: 650).frame(maxWidth: .infinity, alignment: .leading)
                HStack(spacing: 2) {
                    IconButton(title: m.t("chart.zoom_out"), icon: "minus", size: 16, height: 28, width: 28, radius: 8) { zoomAt(zoom / 1.25) }.keyboardShortcut("-", modifiers: [])
                    TextButton(String(Int((zoom * 100).rounded())) + "%", size: 12, weight: 400, color: RelicStyle.secondary, height: 28) { zoomAt(1) }.frame(width: 50).buttonStyle(QuietButtonStyle()).help(m.t("chart.zoom_actual"))
                    IconButton(title: m.t("chart.zoom_in"), icon: "plus", size: 16, height: 28, width: 28, radius: 8) { zoomAt(zoom * 1.25) }.keyboardShortcut("=", modifiers: [])
                    IconButton(title: m.t("chart.fit"), icon: "fit", size: 16, height: 28, width: 28, radius: 8) { autoFit = true; fitFocus = ""; fit() }.keyboardShortcut("0", modifiers: [])
                }
                chartToggle("chart.show_closed", value: $showEnded)
                chartToggle("chart.show_links", value: $showShared)
            }.padding(.leading, 16).padding(.trailing, 54).padding(.vertical, 12).padding(.bottom, 1)
                .modifier(RecordedSurface(background: .clear, border: RelicStyle.line, edges: EdgeInsets(top: 0, leading: 0, bottom: 1, trailing: 0), kind: "card"))
                .overlay(alignment: .topTrailing) {
                    IconButton(title: m.t("common.close"), icon: "x", radius: 8) { m.sheet = nil }.padding(.top, 9).padding(.trailing, 12)
                }
            ChartLegend()
            let graph = layout, centers = graph.centers, plane = planeSize(graph)
            ZStack(alignment: .topLeading) {
                Color.clear.contentShape(Rectangle())
                ZStack(alignment: .topLeading) {
                    ForEach(Array(edges(graph).enumerated()), id: \.offset) { index, edge in
                        ChartEdgeView(edge: edge, plane: plane, index: index)
                    }
                    ForEach(Array(graph.nodes.enumerated()), id: \.offset) { _, node in
                        card(node).position(centers[node["id"].text] ?? .zero)
                    }
                }.frame(width: plane.width, height: plane.height).scaleEffect(zoom, anchor: .topLeading).offset(x: offset.width.rounded(), y: offset.height.rounded())
                if graph.nodes.isEmpty { Text(m.t("chart.empty")).padding(30) }
            }.frame(maxWidth: .infinity, minHeight: 0, maxHeight: .infinity).clipped().modifier(RecordedSurface(background: RelicStyle.sidebar, kind: "card")).background(GeometryReader { proxy in Color.clear.onAppear { viewport = proxy.size; if autoFit { fit() } }.onChange(of: proxy.size) { viewport = proxy.size; if autoFit { fit() } } })
                .background(ChartWheelCapture { event, point in
                    // Scrolling moves the chart (it may continue below the window); with ⌘ or Ctrl it zooms, as a pinch does.
                    if event.modifierFlags.contains(.command) || event.modifierFlags.contains(.control) { zoomAt(zoom * exp(-event.scrollingDeltaY * 0.0015), at: point); return }
                    let unit: CGFloat = event.hasPreciseScrollingDeltas ? 1 : 10
                    offset.width += event.scrollingDeltaX * unit; offset.height += event.scrollingDeltaY * unit
                    autoFit = false; clamp(); baseOffset = offset
                })
                .focusable().onMoveCommand { direction in
                    switch direction { case .left: offset.width += 60; case .right: offset.width -= 60; case .up: offset.height += 60; case .down: offset.height -= 60; default: break }
                    autoFit = false; clamp(); baseOffset = offset
                }
                .onTapGesture(count: 2) { autoFit = true; fitFocus = ""; fit() }
                .simultaneousGesture(DragGesture(minimumDistance: 4).onChanged { value in
                    autoFit = false; draggedUntil = Date().addingTimeInterval(0.5)
                    offset = CGSize(width: baseOffset.width + value.translation.width, height: baseOffset.height + value.translation.height); clamp()
                }.onEnded { _ in baseOffset = offset })
                .simultaneousGesture(MagnifyGesture().onChanged { zoomAt(lastZoom * $0.magnification, remember: false) }.onEnded { _ in lastZoom = zoom })
        }.task {
            showEnded = m.defaults.object(forKey: "chart.closed") as? Bool ?? true; showShared = m.defaults.object(forKey: "chart.shared") as? Bool ?? true
            do { fitFocus = m.organization; chart = try await m.get("/api/orgchart"); fit() } catch { m.error = m.t("chart.load_failed", ["error": error.localizedDescription]) }
        }.onChange(of: m.revision) { m.run { chart = try await m.get("/api/orgchart"); if autoFit { fit() } } }
            .onChange(of: showEnded) { m.defaults.set(showEnded, forKey: "chart.closed"); fit() }
            .onChange(of: showShared) { m.defaults.set(showShared, forKey: "chart.shared") }
    }
    private func chartToggle(_ key: String, value: Binding<Bool>) -> some View {
        HStack(spacing: 8) {
            ReferenceSwitch(m.t(key), isOn: value)
            ReferenceLabel(m.t(key), size: 12.5, color: RelicStyle.secondary, accessibleName: "").fixedSize()
        }
    }
    private func card(_ node: Node) -> some View {
        let identity = "relic-chart-node/" + node["id"].text
        let who = node["leader_display"].text.isEmpty ? node["leader"].text : node["leader_display"].text
        let leader = node["governance"].text == "peer" ? m.t("org.gov_peer") : node["leader"].text.isEmpty ? m.t("chart.no_leader") : m.t(node["cabinet"].flag ? "org.secretary_general_chip" : "org.leader_chip", ["name": who])
        return Button {
            guard Date() > draggedUntil else { return }; m.run { try await m.select(node["id"].text); m.sheet = nil }
        } label: {
            VStack(alignment: .leading, spacing: 0) {
                HStack(spacing: 6) {
                    OrganizationBadge(node: node)
                    Spacer(minLength: 0)
                    if node["cabinet"].flag { ChartChip(text: m.t("org.cabinet_chip"), tone: "sec", weight: 600) }
                    if node["kind"].text == "subgroup" { ChartChip(text: m.t("org.kind_subgroup"), weight: 600) }
                    if node["status"].text != "active" { ChartChip(text: m.t(node["status"].text == "closed" ? "org.status_closed" : "org.status_dissolved"), weight: 600) }
                }.frame(height: 22)
                ReferenceLabel(node["name"].text, size: 13, weight: 650, lineHeight: 18, lines: 2, owner: identity)
                    .frame(maxWidth: .infinity, alignment: .topLeading).frame(height: 36, alignment: .top).padding(.top, 4)
                ReferenceLabel(leader, size: 11.5, color: RelicStyle.secondary, lineHeight: 18, owner: identity)
                    .frame(maxWidth: .infinity, alignment: .leading).frame(height: 18).padding(.top, 2)
                HStack(spacing: 6) {
                    ReferenceLabel(m.t("common.members", ["n": node["members"].text]), size: 11.5, color: RelicStyle.secondary, owner: identity)
                        .frame(maxWidth: .infinity, alignment: .leading)
                    if node["decisions"].integer > 0 { ChartChip(text: m.t("chart.decisions", ["n": node["decisions"].text]), tone: "warn") }
                    if sharedCount(node) > 0 { ChartChip(text: m.t("chart.shared", ["n": String(sharedCount(node))]), tone: "sec").help(sharedTip(node)) }
                }.frame(height: 20).padding(.top, 2)
            }.padding(.horizontal, 12).frame(width: OrganizationLayout.card.width, height: OrganizationLayout.card.height, alignment: .center)
                .environment(\.nativeElementParent, identity)
                .modifier(RecordedSurface(background: node["cabinet"].flag ? RelicStyle.mix(RelicStyle.violetSoft, RelicStyle.card, fraction: 0.75) : RelicStyle.card,
                    border: hovered == node["id"].text ? RelicStyle.muted : node["cabinet"].flag || node["governance"].text == "peer" ? RelicStyle.violet : RelicStyle.border, borderWidth: 1, radius: 12, kind: "chart-node", owner: identity, hovered: hovered == node["id"].text,
                    shadows: node["id"].text == m.organization ? [] : hovered == node["id"].text ? SurfaceShadow.dialog : SurfaceShadow.small,
                    borderDash: node["kind"].text == "subgroup" ? [4,3] : [], current: node["id"].text == m.organization, outerRingWidth: node["id"].text == m.organization ? 3 : 0, outerRingColor: RelicStyle.accent.opacity(0.4)))
        }.buttonStyle(.plain).accessibilityIdentifier(identity).accessibilityLabel(cardName(node, leader: leader))
            .help(([m.t("chart.open_hint", ["name": node["name"].text]), leader, node["purpose"].text, sharedTip(node)]).filter { !$0.isEmpty }.joined(separator: "\n"))
            .recordedOpacity(node["status"].text == "active" ? 1 : 0.5)
            .saturation(node["status"].text == "active" ? 1 : 0)
            .onHover { hovered = $0 ? node["id"].text : "" }
    }
    private func cardName(_ node: Node, leader: String) -> String {
        var parts = [OrganizationAvatar.initial(for: node), node["name"].text]
        if node["cabinet"].flag { parts.append(m.t("org.cabinet_chip")) }
        if node["kind"].text == "subgroup" { parts.append(m.t("org.kind_subgroup")) }
        if node["status"].text != "active" { parts.append(m.t(node["status"].text == "closed" ? "org.status_closed" : "org.status_dissolved")) }
        parts += [leader, m.t("common.members", ["n": node["members"].text]), m.t("chart.decisions", ["n": node["decisions"].text])]
        if sharedCount(node) > 0 { parts.append(m.t("chart.shared", ["n": String(sharedCount(node))])) }
        return parts.filter { !$0.isEmpty }.joined(separator: " ")
    }
    private func n(_ value: CGFloat) -> String { String(format: "%g", Double(value)) }
    private func edges(_ graph: OrganizationLayout) -> [ChartEdge] {
        let result = graph.lines.map { line in
            ChartEdge(path: "M" + line.points.map { n($0.x) + "," + n($0.y) }.joined(separator: "L"), color: RelicStyle.faint, width: 1.4,
                      dash: line.ended ? [3, 3] : [], opacity: line.ended ? 0.7 : 1)
        }
        return result + links(graph)
    }
    /// The curves between organizations that share a member, one per pair, with every shared member in its tip.
    private func links(_ graph: OrganizationLayout) -> [ChartEdge] {
        guard showShared else { return [] }
        let corners = Dictionary(uniqueKeysWithValues: graph.cards.map { ($0.id, CGPoint(x: $0.x, y: $0.y)) })
        var result: [ChartEdge] = [], pairIndices: [String: Int] = [:]
        for shared in chart["shared"].rows {
            let seats = shared["seats"].rows.filter { corners[$0["org"].text] != nil }
            for first in seats.indices { for next in seats.indices where next > first {
                let pair = [seats[first], seats[next]].sorted { $0["org"].text < $1["org"].text }
                let aid = pair[0]["org"].text, bid = pair[1]["org"].text, key = aid + "/" + bid
                guard aid != bid else { continue }
                let tip = m.t("chart.link_tip", ["member": pair[0]["member"].text == pair[1]["member"].text ? pair[0]["member"].text : pair[0]["member"].text + " / " + pair[1]["member"].text, "a": orgName(aid), "b": orgName(bid)])
                if let index = pairIndices[key] { result[index].tip += "\n" + tip; continue }
                pairIndices[key] = result.count
                let curve = OrganizationLayout.link(corners[aid]!, corners[bid]!)
                let d = "M" + n(curve[0].x) + "," + n(curve[0].y) + "C" + n(curve[1].x) + "," + n(curve[1].y) + " " + n(curve[2].x) + "," + n(curve[2].y) + " " + n(curve[3].x) + "," + n(curve[3].y)
                let hot = !hovered.isEmpty && [aid, bid].contains(hovered)
                result.append(ChartEdge(path: d, color: RelicStyle.violet, width: hot ? 2 : 1.2, dash: [4, 3], opacity: hovered.isEmpty ? 0.5 : hot ? 1 : 0.12, tip: tip))
            } }
        }
        return result
    }
    /// The plane: the layout, and room on the right for links that bend outside the cards.
    private func planeSize(_ graph: OrganizationLayout) -> CGSize {
        CGSize(width: graph.size.width + (links(graph).isEmpty ? 0 : OrganizationLayout.bulge), height: graph.size.height)
    }
    private func orgName(_ id: String) -> String { chart["orgs"].rows.first { $0["id"].text == id }?["name"].text ?? id }
    private func sharedCount(_ node: Node) -> Int { chart["shared"].rows.filter { $0["seats"].rows.contains { $0["org"].text == node["id"].text } }.count }
    private func sharedTip(_ node: Node) -> String {
        chart["shared"].rows.filter { $0["seats"].rows.contains { $0["org"].text == node["id"].text } }.map { shared in
            let seats = shared["seats"].rows
            return m.t("chart.shared_tip", ["member": seats.first { $0["org"].text == node["id"].text }?["member"].text ?? "", "orgs": m.list(seats.filter { $0["org"].text != node["id"].text }.map { orgName($0["org"].text) })])
        }.joined(separator: "\n")
    }
    private func fit() {
        // All of it when it fits at a readable scale; otherwise its full width from the top, continuing below.
        let graph = layout, view = OrganizationLayout.firstView(graph.bounds(focus: fitFocus, links: !links(graph).isEmpty), viewport: viewport)
        zoom = view.scale; offset = CGSize(width: view.x, height: view.y)
        lastZoom = zoom; baseOffset = offset
    }
    private func zoomAt(_ requested: CGFloat, at point: CGPoint? = nil, remember: Bool = true) {
        let point = point ?? CGPoint(x: viewport.width / 2, y: viewport.height / 2), next = min(2, max(0.15, requested)), ratio = next / zoom
        offset = CGSize(width: point.x - (point.x - offset.width) * ratio, height: point.y - (point.y - offset.height) * ratio)
        zoom = next; autoFit = false; clamp(); if remember { lastZoom = zoom }; baseOffset = offset
    }
    private func clamp() { let plane = planeSize(layout); offset.width = min(viewport.width - 80, max(80 - plane.width * zoom, offset.width)); offset.height = min(viewport.height - 80, max(80 - plane.height * zoom, offset.height)) }
}

struct ChartWheelCapture: NSViewRepresentable {
    var scroll: (NSEvent, CGPoint) -> Void
    func makeNSView(context: Context) -> CaptureView { let view = CaptureView(); view.scroll = scroll; return view }
    func updateNSView(_ nsView: CaptureView, context: Context) { nsView.scroll = scroll }
    static func dismantleNSView(_ nsView: CaptureView, coordinator: ()) { nsView.removeMonitor() }
    final class CaptureView: NSView {
        var scroll: ((NSEvent, CGPoint) -> Void)?
        var monitor: Any?
        override var isFlipped: Bool { true }
        override func hitTest(_ point: NSPoint) -> NSView? { nil }
        override func viewDidMoveToWindow() {
            removeMonitor(); guard window != nil else { return }
            monitor = NSEvent.addLocalMonitorForEvents(matching: .scrollWheel) { [weak self] event in
                guard let self, event.window === self.window else { return event }
                let point = self.convert(event.locationInWindow, from: nil)
                guard self.bounds.contains(point) else { return event }; self.scroll?(event, point); return nil
            }
        }
        func removeMonitor() { if let monitor { NSEvent.removeMonitor(monitor) }; monitor = nil }
        deinit { if let monitor { NSEvent.removeMonitor(monitor) } }
    }
}
