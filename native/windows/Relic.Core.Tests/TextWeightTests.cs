using Relic.Core;
using Xunit;

namespace Relic.Core.Tests;

public class TextWeightTests
{
    [Theory]
    [InlineData("组织成员", 600, 650)]
    [InlineData("群聊", 550, 650)]
    [InlineData("Relic 研发部", 600, 650)]
    [InlineData("（已读）", 600, 650)]
    [InlineData("멤버", 600, 650)]
    [InlineData("𠮷野家", 600, 650)]
    public void EastAsianTextAsksForAWeightThatGetsTheRealBoldFace(string text, int weight, int drawn) =>
        Assert.Equal(drawn, TextWeight.Drawn(text, (ushort)weight));

    [Theory]
    [InlineData("组织成员", 400)]
    [InlineData("组织成员", 500)]
    [InlineData("组织成员", 650)]
    [InlineData("组织成员", 700)]
    [InlineData("Members → ✓ … “quoted” · 12", 600)]
    [InlineData("director", 550)]
    [InlineData("📌 Pinned 🚀", 600)]
    [InlineData("", 600)]
    [InlineData(null, 600)]
    public void OtherWeightsAndOtherTextStayAsAsked(string? text, int weight) =>
        Assert.Equal(weight, TextWeight.Drawn(text, (ushort)weight));
}
