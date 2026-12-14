import XCTest
import Foundation
@testable import RelicCore

final class OrganizationLayoutTests: XCTestCase {
    private func fixture() throws -> Node {
        let mac = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
        let path = mac.deletingLastPathComponent().appendingPathComponent("fixtures/orgchart-layout.json")
        return Node(try JSONSerialization.jsonObject(with: Data(contentsOf: path)))
    }

    private func number(_ node: Node) -> CGFloat { CGFloat(Double(node.text) ?? .nan) }

    private func near(_ expected: CGFloat, _ actual: CGFloat, _ what: String) {
        XCTAssertLessThanOrEqual(abs(expected - actual), 0.006, what + ": expected \(expected), got \(actual)")
    }

    /// scripts/orgchart_layout.py wrote these cases; this client must lay every one out exactly as it did: the same
    /// choice of layout, the same cards in the same order, the same lines, the same first view and link curves.
    func testEveryCaseIsLaidOutAsTheReferenceLaysItOut() throws {
        let fixture = try fixture()
        XCTAssertEqual(OrganizationLayout.card.width, number(fixture["constants"]["card_w"]))
        XCTAssertEqual(OrganizationLayout.card.height, number(fixture["constants"]["card_h"]))
        XCTAssertEqual(OrganizationLayout.readable, number(fixture["constants"]["readable"]))
        for item in fixture["cases"].rows {
            let name = item["name"].text, viewport = CGSize(width: number(item["viewport"].rows[0]), height: number(item["viewport"].rows[1]))
            let graph = OrganizationLayout(item["orgs"].rows, viewport: viewport)
            XCTAssertEqual(graph.k, item["k"].integer, name + " k")
            XCTAssertEqual(graph.rows, item["rows"].integer, name + " rows")
            near(number(item["size"].rows[0]), graph.size.width, name + " width"); near(number(item["size"].rows[1]), graph.size.height, name + " height")
            let cards = item["cards"].rows
            XCTAssertEqual(cards.count, graph.cards.count, name + " cards")
            for (want, card) in zip(cards, graph.cards) {
                XCTAssertEqual(want["id"].text, card.id, name); XCTAssertEqual(want["depth"].integer, card.depth, name + " " + card.id)
                near(number(want["x"]), card.x, name + " " + card.id + " x"); near(number(want["y"]), card.y, name + " " + card.id + " y")
            }
            let lines = item["lines"].rows
            XCTAssertEqual(lines.count, graph.lines.count, name + " lines")
            for (index, (want, line)) in zip(lines, graph.lines).enumerated() {
                XCTAssertEqual(want["ended"].flag, line.ended, name + " line \(index) ended")
                let points = want["points"].rows
                XCTAssertEqual(points.count, line.points.count, name + " line \(index) points")
                for (p, point) in zip(points, line.points) { near(number(p.rows[0]), point.x, name + " line \(index)"); near(number(p.rows[1]), point.y, name + " line \(index)") }
            }
            let links = item["links"].rows
            let view = OrganizationLayout.firstView(graph.bounds(links: !links.isEmpty), viewport: viewport)
            near(number(item["view"]["scale"]), view.scale, name + " scale"); near(number(item["view"]["x"]), view.x, name + " view x"); near(number(item["view"]["y"]), view.y, name + " view y")
            if !item["focus"]["id"].text.isEmpty {
                let focused = OrganizationLayout.firstView(graph.bounds(focus: item["focus"]["id"].text), viewport: viewport)
                near(number(item["focus"]["view"]["scale"]), focused.scale, name + " focus scale")
                near(number(item["focus"]["view"]["x"]), focused.x, name + " focus x"); near(number(item["focus"]["view"]["y"]), focused.y, name + " focus y")
            }
            for link in links {
                let a = graph.cards.first { $0.id == link["a"].text }!, b = graph.cards.first { $0.id == link["b"].text }!
                let curve = OrganizationLayout.link(CGPoint(x: a.x, y: a.y), CGPoint(x: b.x, y: b.y))
                for (p, point) in zip(link["points"].rows, curve) { near(number(p.rows[0]), point.x, name + " link"); near(number(p.rows[1]), point.y, name + " link") }
            }
        }
    }

    /// The person's tree (16 organizations) no longer makes a strip: its departments' groups hang in columns and the
    /// whole chart shows at a readable scale on the person's screen (1667 x 814 points at 150%).
    func testThePersonsTreeFitsOneScreenWithHangingGroups() throws {
        let item = try fixture()["cases"].rows.first { $0["name"].text == "person-150" }!
        let graph = OrganizationLayout(item["orgs"].rows, viewport: CGSize(width: 1667, height: 814))
        XCTAssertEqual(graph.k, 1)
        XCTAssertLessThan(graph.size.width, graph.size.height * 2)
        XCTAssertGreaterThanOrEqual(OrganizationLayout.firstView(graph.bounds(), viewport: CGSize(width: 1667, height: 814)).scale, OrganizationLayout.readable)
    }
}
