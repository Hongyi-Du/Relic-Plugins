import XCTest
import Foundation
@testable import RelicCore

final class ResearchWorkbenchTests: XCTestCase {
    private func fixture(_ name: String) throws -> Any {
        let mac = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
        let path = mac.deletingLastPathComponent().appendingPathComponent("fixtures/" + name)
        return try JSONSerialization.jsonObject(with: Data(contentsOf: path))
    }

    /// The elements this client draws from the workbench view are the ones both clients must draw, in the same order,
    /// with the same ids and texts (scripts/research_workbench_fixture.py wrote both files from the real kernel).
    func testThePlanIsTheSharedElementList() throws {
        for language in ["zh-CN", "en-US"] {
            let view = Node(try fixture("research-workbench." + language + ".json"))
            let expected = Node(try fixture("research-workbench." + language + ".plan.json")).rows
            let plan = ResearchWorkbench.plan(view)
            XCTAssertEqual(plan.count, expected.count, language)
            for (element, want) in zip(plan, expected) {
                XCTAssertEqual(element, WorkbenchElement(want["kind"].text, want["id"].text, want["text"].text, dot: want["dot"].text), language)
            }
        }
    }

    func testAnEmptySectionSaysSoAndAButtonPostsToItsPath() throws {
        let view = Node(try JSONSerialization.jsonObject(with: Data("""
        {"subtitle":"s","summary":[],"actions":[],"sections":[{"id":"rounds","title":"盲审轮次","empty":"还没有","rows":[]}]}
        """.utf8)))
        XCTAssertTrue(ResearchWorkbench.plan(view).contains(WorkbenchElement("empty", "research-empty-rounds", "还没有")))
        let action = Node(try JSONSerialization.jsonObject(with: Data("{\"id\":\"trust\",\"path\":\"trust\"}".utf8)))
        XCTAssertEqual(ResearchWorkbench.actionPath("org_1", action), "/api/org/org_1/research/trust")
    }
}
