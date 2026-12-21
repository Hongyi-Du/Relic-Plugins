using System.Buffers;
using System.Security.Cryptography;
using System.Text.Encodings.Web;
using System.Text.Json;
using System.Text.Json.Nodes;

namespace Relic.Core;

// One message or notice of a chat as the server sent it, with what the App needs of it.
//
// The App goes through every loaded item again for each page of older ones, each refresh and each live update. It
// copied all of them and read their texts out of the JSON several times on every pass: reading a chat of 5,935 items
// back to its start made 1.2 GB of garbage, and collecting that stopped the window for up to 0.4 s on a slow machine.
// An item that is read again unchanged now keeps its object, and each of these is worked out once.
public sealed class ChatItem
{
    private static readonly JsonWriterOptions AsItIs = new() { Encoder = JavaScriptEncoder.UnsafeRelaxedJsonEscaping };
    private Facts? facts; private string? identity;

    public ChatItem(JsonNode? node)
    {
        Node = node; Id = node.Text("id");
        Number = long.TryParse(Id, out var number) ? number : 0;
    }
    public JsonNode? Node { get; }
    public string Id { get; }
    public long Number { get; }  // of a message; 0 for a notice
    public string Type => Read.Type;
    public string At => Read.At;
    public DateTimeOffset? Time => Read.Time;
    public double Estimate => Read.Estimate;
    // What the item says, as a short text: a row whose item keeps it does not have to be drawn again.
    public string Identity => identity ??= Digest(Json(Node));

    // Consecutive messages of one sender to the same members, at most three minutes apart, share one heading.
    public bool Continues(ChatItem? previous) => previous is { Type: "message" } && Type == "message" && !previous.Read.Threaded
        && previous.Read.From == Read.From && previous.Read.To == Read.To
        && previous.Time is { } first && Time is { } last && last >= first && last - first < TimeSpan.FromMinutes(3);

    // The rows of an answer, each as the item already shown where nothing in it changed.
    public static IReadOnlyList<ChatItem> From(IEnumerable<JsonNode?> rows, IReadOnlyList<ChatItem> shown)
    {
        var known = new Dictionary<string, ChatItem>(shown.Count, StringComparer.Ordinal);
        foreach (var item in shown) known[item.Id] = item;
        return rows.Select(row => known.TryGetValue(row.Text("id"), out var item) && JsonNode.DeepEquals(item.Node, row) ? item : Own(row)).ToArray();
    }

    // An item of an answer with a copy of its own. A node holds on to the whole answer it came in, and a chat that gets
    // its messages one by one would keep an answer of 200 messages for each of them.
    private static ChatItem Own(JsonNode? row)
    {
        var json = Json(row);
        return new ChatItem(JsonNode.Parse(json)) { identity = Digest(json) };
    }

    // Both lists in the order of the chat. For an item in both, the newer list's counts.
    public static IReadOnlyList<ChatItem> Merge(IReadOnlyList<ChatItem> older, IReadOnlyList<ChatItem> newer)
    {
        var items = new Dictionary<string, ChatItem>(older.Count + newer.Count, StringComparer.Ordinal);
        foreach (var item in older) items[item.Id] = item;
        foreach (var item in newer) items[item.Id] = item;
        return items.Values.OrderBy(item => item.At, StringComparer.Ordinal)
            .ThenBy(item => item.Type == "notice" ? 0 : 1).ThenBy(item => item.Number).ToArray();
    }

    // Whether two lists show the same: From keeps the object of every unchanged item.
    public static bool Same(IReadOnlyList<ChatItem> before, IReadOnlyList<ChatItem> after)
    {
        if (before.Count != after.Count) return false;
        for (var index = 0; index < before.Count; index++) if (!ReferenceEquals(before[index], after[index])) return false;
        return true;
    }

    private Facts Read => facts ??= new(Node);

    private sealed class Facts
    {
        internal readonly string Type, At, From, To; internal readonly DateTimeOffset? Time; internal readonly bool Threaded; internal readonly double Estimate;

        internal Facts(JsonNode? node)
        {
            Type = node.Text("type"); At = node.Text("at"); From = node.Text("from"); To = node?["to"]?.ToJsonString() ?? "";
            Time = DateTimeOffset.TryParse(At, out var time) ? time : null;
            Threaded = node?["thread"] != null;
            var body = node.Text("body"); var text = node.Text("text");
            Estimate = Type == "message" ? ConversationPresentation.EstimateMessageHeight(body.Length >= text.Length ? body : text) : 40;
        }
    }

    private static ReadOnlySpan<byte> Json(JsonNode? node)
    {
        var text = new ArrayBufferWriter<byte>(1024);
        using (var writer = new Utf8JsonWriter(text, AsItIs)) if (node == null) writer.WriteNullValue(); else node.WriteTo(writer);
        return text.WrittenSpan;
    }

    private static string Digest(ReadOnlySpan<byte> json) => Convert.ToHexString(SHA256.HashData(json).AsSpan(0, 16));
}
