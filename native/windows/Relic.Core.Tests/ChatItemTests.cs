using System.Text.Json.Nodes;
using Relic.Core;
using Xunit;

namespace Relic.Core.Tests;

// One test here measures the memory of the whole process, so nothing else may run beside it: xUnit runs this after the
// other tests. Beside them it once counted 5.2 MB of theirs (run 50721539513).
[CollectionDefinition("Alone", DisableParallelization = true)]
public sealed class Alone;

[Collection("Alone")]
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
        // An item keeps a copy of what was sent; that has to compare equal to the next read, however the text is written.
        JsonArray Odd(string number) => JsonNode.Parse("[{\"id\":5,\"type\":\"message\",\"at\":\"\",\"body\":\"\\u4e2d\\/<b>&'\\\"\\ud83d\\ude00\\n\",\"n\":" + number + ",\"none\":null,\"to\":[]}]")!.AsArray();
        var odd = ChatItem.From(Odd("1.50"), []);
        Assert.Equal("中/<b>&'\"😀\n", odd[0].Node.Text("body"));
        Assert.Same(odd[0], ChatItem.From(Odd("1.50"), odd)[0]); Assert.NotSame(odd[0], ChatItem.From(Odd("2.50"), odd)[0]);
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
    public void AChatThatGetsItsMessagesOneByOneKeepsOnlyThem()
    {
        var body = string.Concat(Enumerable.Repeat("一条普通长度的消息，中文和 English 都有。", 24));
        IReadOnlyList<ChatItem> Refresh(int newest, IReadOnlyList<ChatItem> shown)
        {
            var items = ChatItem.From(Page(Enumerable.Range(newest - 199, 200).Select(id => Message(id, body))), shown);
            foreach (var item in items) _ = item.Identity + item.Estimate;
            return items;
        }
        var shown = Refresh(200, []); var before = GC.GetTotalMemory(true);
        for (var newest = 201; newest <= 400; newest++) shown = Refresh(newest, shown);
        var kept = GC.GetTotalMemory(true) - before;
        Assert.Equal("400", shown[^1].Id);
        // Each answer has 200 messages. With one new message out of each, all 200 answers used to stay: more than 60 MB.
        Assert.True(kept < 2_000_000, $"200 refreshes with one new message each left {kept / 1048576.0:0.0} MB more in memory");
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
