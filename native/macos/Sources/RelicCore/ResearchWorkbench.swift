import Foundation

// The research workbench (GET /api/org/<org>/research, its "view"): sections of rows that the server writes in the
// person's language, each row with a state dot, a title, badges, lines, a warning, buttons and lines shown when it is
// opened. plan lists the elements a client draws, in order. The macOS and Windows clients draw exactly this list:
// native/fixtures/research-workbench.<lang>.plan.json, written by scripts/research_workbench_fixture.py, is checked
// against both (ResearchWorkbenchTests here, ResearchWorkbenchTests.cs on Windows).
public struct WorkbenchElement: Equatable, Sendable {
    public let kind: String
    public let id: String
    public let text: String
    public let dot: String
    public init(_ kind: String, _ id: String, _ text: String, dot: String = "") {
        self.kind = kind; self.id = id; self.text = text; self.dot = dot
    }
}

public enum ResearchWorkbench {
    public static func plan(_ view: Node) -> [WorkbenchElement] {
        var plan = [WorkbenchElement("subtitle", "research-subtitle", view["subtitle"].text)]
        for (n, line) in view["summary"].rows.enumerated() { plan.append(WorkbenchElement("summary", "research-summary-\(n)", line.text)) }
        for action in view["actions"].rows {
            plan.append(WorkbenchElement("action", "research-action-" + action["id"].text, action["label"].text))
        }
        for section in view["sections"].rows {
            plan.append(WorkbenchElement("section", "research-section-" + section["id"].text, section["title"].text))
            let rows = section["rows"].rows
            if rows.isEmpty { plan.append(WorkbenchElement("empty", "research-empty-" + section["id"].text, section["empty"].text)) }
            for row in rows { plan.append(contentsOf: self.row(row)) }
        }
        return plan
    }

    public static func row(_ row: Node) -> [WorkbenchElement] {
        let id = rowId(row)
        var plan = [WorkbenchElement("row", id, row["title"].text, dot: row["dot"].text)]
        for (n, badge) in row["badges"].rows.enumerated() { plan.append(WorkbenchElement("badge", id + "-badge-\(n)", badge.text)) }
        for (n, line) in row["lines"].rows.enumerated() { plan.append(WorkbenchElement("line", id + "-line-\(n)", line.text)) }
        if !row["warn"].text.isEmpty { plan.append(WorkbenchElement("warn", id + "-warn", row["warn"].text)) }
        for action in row["actions"].rows {
            plan.append(WorkbenchElement("row-action", id + "-action-" + action["id"].text, action["label"].text))
        }
        let more = row["more"].rows
        if hasMore(row) {
            plan.append(WorkbenchElement("more-toggle", id + "-more", "more"))
            for (n, line) in more.enumerated() { plan.append(WorkbenchElement("more", id + "-more-\(n)", line.text)) }
        }
        return plan
    }

    public static func rowId(_ row: Node) -> String { "research-row-" + row["id"].text }

    /// A row opens when it has lines of its own to show, or a result whose lines are loaded when it is opened.
    public static func hasMore(_ row: Node) -> Bool { !row["more"].rows.isEmpty || !row["detail"].text.isEmpty }

    /// A button's request: POST /api/org/<org>/research/<path> with its body.
    public static func actionPath(_ organization: String, _ action: Node) -> String {
        let org = organization.addingPercentEncoding(withAllowedCharacters: .alphanumerics.union(CharacterSet(charactersIn: "-._~"))) ?? organization
        return "/api/org/" + org + "/research/" + action["path"].text
    }
}
