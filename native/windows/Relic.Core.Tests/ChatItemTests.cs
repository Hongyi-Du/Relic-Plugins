using System.Text.Json.Nodes;
using Relic.Core;
using Xunit;

namespace Relic.Core.Tests;

public sealed class ChatItemTests
{
    private static readonly DateTimeOffset Start = new(2026, 12, 20, 9, 0, 0, TimeSpan.Zero);
    private static JsonObject Message(int id, string body = "body") => new()
    {
        ["id"] = id, ["type"] = "message", ["from"] = "agent" + id % 7, ["to"] = new JsonArray("all"),
        ["at"] = Start.AddMinutes(id).ToString("O"), ["body"] = body
    };
    // What one answer of the server holds: parsed, so every read makes new nodes.
    private static JsonArray Page(IEnumerable<JsonObject> rows) => JsonNode.Parse(new JsonArray(rows.ToArray<JsonNode>()).ToJsonString())!.AsArray();

    [Fact]
    public void AnUnchangedItemKeepsItsObjectAndAChangedOneIsReplaced()
    {
        var shown = ChatItem.From(Page([Message(1), Message(2), Message(3)]), []);
        var again = ChatItem.From(Page([Message(1), Message(2, "edited"), Message(3), Message(4)]), shown);
        Assert.Same(shown[0], again[0]); Assert.Same(shown[2], again[2]);
        Assert.NotSame(shown[1], again[1]); Assert.Equal("edited", again[1].Node.Text("body"));
        Assert.True(ChatItem.Same(shown, ChatItem.From(Page([Message(1), Message(2), Message(3)]), shown)));
        Assert.False(ChatItem.Same(shown, again)); Assert.False(ChatItem.Same(shown, again.Take(3).ToArray()));
        // Another read of the same chat, as after leaving it and coming back: the rows may stay as they are drawn.
        var reopened = ChatItem.From(Page([Message(1), Message(2, "edited")]), []);
        Assert.NotSame(shown[0], reopened[0]); Assert.Equal(shown[0].Identity, reopened[0].Identity);
        Assert.NotEqual(shown[1].Identity, reopened[1].Identity);
    }

    [Fact]
    public void ItemsStandInTheOrderOfTheChatAndTheNewerReadCounts()
    {
        var notice = new JsonObject { ["id"] = "e9", ["type"] = "notice", ["at"] = Message(2)["at"]!.ToString(), ["text"] = "joined" };
        var shown = ChatItem.From(Page([Message(2, "now"), Message(3), Message(10)]), []);
        var older = ChatItem.From(Page([Message(1), notice, Message(2, "then")]), shown);
        var merged = ChatItem.Merge(older, shown);
        Assert.Equal(["1", "e9", "2", "3", "10"], merged.Select(item => item.Id));
        Assert.Equal([1, 0, 2, 3, 10], merged.Select(item => item.Number));
        Assert.Same(shown[0], merged[2]); // an older page that was asked for before a refresh does not take back what the refresh brought
    }

    [Fact]
    public void APageOfALongChatCostsWhatIsNewInIt()
    {
        var body = string.Concat(Enumerable.Repeat("一条普通长度的消息，中文和 English 都有。", 24));
        var words = new ConversationPresentationWords("zh-CN", "今天", "昨天", "你", "", "", "", "{name}");
        IReadOnlyList<ConversationPresentationRow> Prepare(IReadOnlyList<ChatItem> items) => ConversationPresentation.Prepare(new("org", "", items,
            new JsonObject(), new JsonObject(), new JsonObject(), words, Start.Date, false, new HashSet<string>(), new Dictionary<string, string>(), new HashSet<string>()));
        var shown = ChatItem.From(Page(Enumerable.Range(201, 5000).Select(id => Message(id, body))), []); Prepare(shown);
        var page = Page(Enumerable.Range(1, 200).Select(id => Message(id, body)));
        var before = GC.GetAllocatedBytesForCurrentThread();
        var merged = ChatItem.Merge(ChatItem.From(page, shown), shown); var rows = Prepare(merged);
        var used = GC.GetAllocatedBytesForCurrentThread() - before;
        Assert.Equal(5200, rows.Count);
        // Copying the whole chat and reading its texts again took more than 60 MB for this page.
        Assert.True(used < 12_000_000, $"one page of 200 messages on top of 5,000 made {used / 1048576.0:0.0} MB of garbage");
    }
}
