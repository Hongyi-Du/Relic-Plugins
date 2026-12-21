namespace Relic.Core;

// The weight to ask XAML for, so that Chinese comes from the face the reference draws.
//
// At every weight above 500 the reference (a browser) takes the bold face of Microsoft YaHei UI. XAML does not: it
// counts a light face that it thickens itself as that face's weight plus 300. At 600 YaHei UI Light (290 + 300) is
// then nearer than the bold face (700), and at 550 it takes the regular one. Names, headings and buttons were drawn
// thinner and set wider than in the reference. The light face is used nowhere else, so nothing had loaded it: the
// first time each character was measured, the UI thread read it from disk (13 reads held it for 1.06 s in run
// 50705664873), however well the font warm-up had prepared the bold face.
//
// From 650 on XAML takes the bold face as well. Text without such characters keeps its weight. Latin letters next to
// Chinese ones come out at 650 instead of 600, less than a tenth of a pixel wider in a stem. Giving them a run of
// their own would keep 600, but XAML sets a text of several runs half a pixel lower.
public static class TextWeight
{
    public static ushort Drawn(string? text, ushort weight) =>
        weight is > 500 and < 650 && HasEastAsian(text) ? (ushort)650 : weight;

    // Characters the fallback takes from an East Asian face: Han, kana, hangul and their full-width punctuation
    // (D840 to D8BF begin the pairs of the rarer Han characters). Arrows, check marks and emoji come from symbol fonts
    // with one weight only.
    public static bool HasEastAsian(string? text)
    {
        foreach (var c in text ?? "")
            if (c is >= '\u1100' and <= '\u11FF' or >= '\u2E80' and <= '\uA4CF' or >= '\uAC00' and <= '\uD7FF' or >= '\uD840' and <= '\uD8BF'
                or >= '\uF900' and <= '\uFAFF' or >= '\uFE30' and <= '\uFE4F' or >= '\uFF00' and <= '\uFFEF') return true;
        return false;
    }
}
