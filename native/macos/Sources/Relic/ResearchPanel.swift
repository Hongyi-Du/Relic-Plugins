import SwiftUI
import RelicCore

/// The research workbench (toolbar): the selected organization's research project as the server writes it in the
/// person's language (GET /api/org/<org>/research, its "view"): pauses, members (where each runs, the model asked for
/// and the one that answered, the state of its calls, errors and their recovery, what it produced), results, correction
/// chains, blind rounds, verification and the budget. Each button posts to /api/org/<org>/research/<path>. The
/// elements drawn are ResearchWorkbench.plan's, the same list the Windows client draws (native/fixtures).
struct ResearchPanel: View {
    @EnvironmentObject var m: Model
    @State private var view = Node()
    @State private var latest = ""
    @State private var loaded = false
    @State private var failure = ""
    @State private var open: Set<String> = []
    @State private var details: [String: [String]] = [:]
    @State private var organization = ""

    var body: some View {
        VStack(alignment: .leading, spacing: 18) {
            HStack(spacing: 8) {
                PlainLabel(m.t("wb.title"), size: 18, weight: 600).lineLimit(1)
                Spacer(minLength: 0)
                IconButton(title: m.t("common.close"), icon: "x") { m.sheet = nil }
            }
            content
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .accessibilityElement(children: .contain).accessibilityIdentifier("research-workbench")
        .task {
            // Reads every 5 s while the panel is open; the task ends with the panel.
            organization = m.organization
            await read()
            while !Task.isCancelled {
                do { try await Task.sleep(for: .seconds(5)) } catch { return }
                await read()
            }
        }
    }

    @ViewBuilder private var content: some View {
        if !loaded {
            ResearchQuiet(failure.isEmpty ? m.t("common.loading") : failure)
        } else if view["sections"].rows.isEmpty {
            ResearchQuiet(view["empty"].text.isEmpty ? m.t("wb.none") : view["empty"].text, size: 13)
        } else {
            VStack(alignment: .leading, spacing: 4) {
                ResearchQuiet(view["subtitle"].text, size: 12.5).accessibilityIdentifier("research-subtitle")
                VStack(alignment: .leading, spacing: 4) {
                    ForEach(Array(view["summary"].rows.enumerated()), id: \.offset) { n, line in
                        Group {
                            if n == 0 { ResearchHeading(line.text, size: 14) } else { ResearchQuiet(line.text, size: 12.5) }
                        }.accessibilityIdentifier("research-summary-\(n)")
                    }
                }
                .padding(12).frame(maxWidth: .infinity, alignment: .leading)
                .background(RoundedRectangle(cornerRadius: 10).fill(RelicStyle.card))
                .overlay(RoundedRectangle(cornerRadius: 10).strokeBorder(RelicStyle.line, lineWidth: 1))
            }
            HStack(spacing: 8) {
                ForEach(view["actions"].rows, id: \.idText) { action in
                    button(action).accessibilityIdentifier("research-action-" + action["id"].text)
                }
            }
            ForEach(view["sections"].rows, id: \.idText) { section in
                VStack(alignment: .leading, spacing: 10) {
                    ResearchHeading(section["title"].text).accessibilityIdentifier("research-section-" + section["id"].text)
                    if section["rows"].rows.isEmpty {
                        ResearchQuiet(section["empty"].text).accessibilityIdentifier("research-empty-" + section["id"].text)
                    }
                    ForEach(section["rows"].rows, id: \.idText) { row in rowView(row) }
                }
            }
        }
    }

    private func dot(_ name: String) -> Color {
        switch name {
        case "working": return MonitorPalette.working
        case "done": return RelicStyle.color(0x2A78D6, 0x3987E5)
        case "warn": return MonitorPalette.released
        case "error", "stopped": return MonitorPalette.stopped
        case "idle": return MonitorPalette.idle
        default: return RelicStyle.color(0xDEDBD4, 0x3A3936)
        }
    }

    private func rowView(_ row: Node) -> some View {
        let id = ResearchWorkbench.rowId(row)
        let more = row["more"].rows.map(\.text) + (details[id] ?? [])
        let shown = open.contains(id)
        return HStack(alignment: .center, spacing: 12) {
            VStack(alignment: .leading, spacing: 3) {
                HStack(spacing: 8) {
                    PlainLabel(row["title"].text, size: 13.5, weight: 600).fixedSize(horizontal: false, vertical: true)
                    ForEach(Array(row["badges"].rows.enumerated()), id: \.offset) { n, badge in
                        PlainLabel(badge.text, size: 11, color: RelicStyle.secondary, lineHeight: 15).lineLimit(1).fixedSize()
                            .padding(.horizontal, 6).padding(.vertical, 2).background(RoundedRectangle(cornerRadius: 5).fill(RelicStyle.bubble))
                            .accessibilityIdentifier(id + "-badge-\(n)")
                    }
                }
                ForEach(Array(row["lines"].rows.enumerated()), id: \.offset) { n, line in
                    ResearchQuiet(line.text).accessibilityIdentifier(id + "-line-\(n)")
                }
                if !row["warn"].text.isEmpty {
                    PlainLabel(row["warn"].text, size: 12, color: RelicStyle.red).fixedSize(horizontal: false, vertical: true)
                        .frame(maxWidth: .infinity, alignment: .leading).accessibilityIdentifier(id + "-warn")
                }
                if ResearchWorkbench.hasMore(row) {
                    Button {
                        if shown { open.remove(id); return }
                        open.insert(id)
                        let ref = row["detail"].text
                        if !ref.isEmpty && details[id] == nil { m.run { details[id] = try await loadDetail(ref) } }
                    } label: {
                        PlainLabel(m.t(shown ? "wb.less" : "wb.more"), size: 12, color: RelicStyle.accent)
                    }.buttonStyle(.plain).accessibilityLabel(m.t("wb.more")).accessibilityIdentifier(id + "-more")
                    if shown {
                        VStack(alignment: .leading, spacing: 3) {
                            ForEach(Array(more.enumerated()), id: \.offset) { n, line in
                                ResearchQuiet(line).accessibilityIdentifier(id + "-more-\(n)")
                            }
                        }.padding(.top, 4)
                    }
                }
            }
            .padding(.leading, 21)
            .overlay(alignment: .topLeading) { Circle().fill(dot(row["dot"].text)).frame(width: 9, height: 9).padding(.top, 7) }
            .frame(maxWidth: .infinity, alignment: .leading)
            VStack(spacing: 6) {
                ForEach(row["actions"].rows, id: \.idText) { action in
                    button(action).fixedSize().accessibilityIdentifier(id + "-action-" + action["id"].text)
                }
            }
        }
        .padding(.horizontal, 10).padding(.vertical, 8)
        .overlay(RoundedRectangle(cornerRadius: 10).strokeBorder(row["dot"].text == "working" ? RelicStyle.accent : RelicStyle.line, lineWidth: 1))
        .accessibilityElement(children: .contain).accessibilityIdentifier(id)
    }

    private func button(_ action: Node) -> some View {
        ReferenceActionButton(action["label"].text, small: true) {
            let path = ResearchWorkbench.actionPath(organization, action)
            let payload = action["body"].object
            let report = action["path"].text == "report"
            m.run {
                let result = try await m.post(path, payload)
                m.notice = report && !result["report"].text.isEmpty
                    ? m.t("wb.report_written", ["path": result["report"].text]) : m.t("wb.action_done")
                latest = ""
                await read()
            }
        }
    }

    /// A result's versions, links, reviews and checks, as lines, when its row is opened.
    private func loadDetail(_ ref: String) async throws -> [String] {
        let data = try await m.get(orgPath("/research/item?view=1&ref=" + (ref.addingPercentEncoding(withAllowedCharacters: .alphanumerics) ?? ref)))
        return data["more"].rows.map(\.text)
    }

    private func orgPath(_ rest: String) -> String {
        "/api/org/" + (organization.addingPercentEncoding(withAllowedCharacters: .alphanumerics.union(CharacterSet(charactersIn: "-._~"))) ?? organization) + rest
    }

    private func read() async {
        guard !organization.isEmpty else {
            failure = m.t("wb.choose_org"); return
        }
        do {
            let data = try await m.get(orgPath("/research?view=1"))
            let next = data["view"].isNull ? Node(["empty": data["text"].text]) : data["view"]
            let text = (try? JSONSerialization.data(withJSONObject: next.raw, options: [.sortedKeys])).map { String(decoding: $0, as: UTF8.self) } ?? ""
            if text == latest && loaded { return }
            latest = text; view = next; loaded = true; failure = ""
        } catch {
            if !loaded { failure = error.localizedDescription }
        }
    }
}

private extension Node {
    /// A row's, section's or button's id, for ForEach.
    var idText: String { self["id"].text }
}

private struct ResearchQuiet: View {
    let text: String
    var size: CGFloat = 12
    init(_ text: String, size: CGFloat = 12) { self.text = text; self.size = size }
    var body: some View {
        PlainLabel(text, size: size, color: RelicStyle.muted).fixedSize(horizontal: false, vertical: true)
            .frame(maxWidth: .infinity, alignment: .leading)
    }
}

private struct ResearchHeading: View {
    let text: String
    var size: CGFloat = 14
    init(_ text: String, size: CGFloat = 14) { self.text = text; self.size = size }
    var body: some View {
        PlainLabel(text, size: size, weight: 600).fixedSize(horizontal: false, vertical: true)
            .frame(maxWidth: .infinity, alignment: .leading)
    }
}
