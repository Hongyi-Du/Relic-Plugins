using System.Diagnostics;
using System.Runtime.InteropServices;

namespace Relic;

// A cold start (after a restart of the computer; the first start on a fresh CI
// machine) reads the code of its modules from disk a few pages at a time,
// whenever a thread first runs that code. In CI the first load's 213 ms UI
// stall held 130 reads from disk while the UI thread used 78 ms of CPU (run
// 41679770563), and a first settings dialog held the UI thread 815 ms on 39 ms
// of CPU (run 41676800421). A background thread asks Windows to read whole
// modules in large reads instead (PrefetchVirtualMemory). The pages wait in
// memory (not in the working set) until code needs them; pages already in
// memory cost nothing. The reads have the normal priority: in background mode
// Windows held them back until the first chat was being drawn (run
// 50724377005; docs/native-responsiveness.md, "Cold starts").
internal static class StartupPrefetch
{
    // What the window's thread loads, or first runs, only when the window is up: the first line while the first chat is laid
    // out and drawn, the others when a wheel first turns, a key is first pressed or a menu first opens. With its files out of
    // memory the App waited 2.5 s for ninput.dll in the first menu, up to 1.4 s for it in the first wheel turn, and up to
    // 177 ms for WinUI's Internal.dll in the first chat (runs 50724377005, 50731328225 and 50722266783). UIAnimation.dll is
    // read by another thread of the App in the first scroll, while the window's thread waits for its lock: up to 175 ms.
    private static readonly string[] later =
    [
        "Microsoft.UI.Xaml.Internal.dll", "Microsoft.ui.xaml.resources.19h1.dll", "wintypes.dll", "d2d1.dll", "rometadata.dll", "threadpoolwinrt.dll", "dwrite.dll", "shcore.dll", "combase.dll",
        "msctf.dll", "imm32.dll", "user32.dll", "TextInputFramework.dll", "Microsoft.DirectManipulation.dll", "ninput.dll", "UIAnimation.dll",
        "Microsoft.UI.Input.dll", "Microsoft.InputStateManager.dll", "InputHost.dll", "WinUIEdit.dll",
        "windows.ui.dll", "windows.ui.immersive.dll", "windows.graphics.dll", "dwmapi.dll", "shlwapi.dll", "iertutil.dll",
    ];
    private static readonly HashSet<IntPtr> prefetched = [];
    private static bool started;

    // Safe to call again later: modules loaded since are prefetched then.
    internal static void Start()
    {
        new Thread(Prefetch) { IsBackground = true, Name = "Relic prefetch", Priority = ThreadPriority.BelowNormal }.Start();
    }

    private static void Prefetch()
    {
        using var timing = PerformanceTrace.Measure("startup.prefetch.worker");
        try
        {
            bool first;
            lock (prefetched) { first = !started; started = true; }
            var folder = AppContext.BaseDirectory;
            var loaded = new List<(string File, IntPtr Address, int Bytes)>();
            using (var process = Process.GetCurrentProcess())
                foreach (ProcessModule module in process.Modules)
                    using (module)
                        if (module.FileName is { } file) loaded.Add((file, module.BaseAddress, module.ModuleMemorySize));
            int asked = 0, mapped = 0; long bytes = 0, read = 0;
            if (first)
            {
                // The first chat also looks types up in XAML's metadata.
                read = Read(fonts.Select(name => Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Fonts), name))
                    .Append(Path.Combine(folder, "Microsoft.UI.Xaml.winmd")));
                foreach (var name in later)
                {
                    var here = loaded.FindIndex(module => Path.GetFileName(module.File).Equals(name, StringComparison.OrdinalIgnoreCase));
                    if (here >= 0) { Loaded(loaded[here].Address, loaded[here].Bytes); continue; }
                    var own = Path.Combine(folder, name);
                    var size = Mapped(File.Exists(own) ? own : Path.Combine(Environment.SystemDirectory, name));
                    if (size > 0) { mapped++; bytes += size; }
                }
                Dates();
            }
            // The software renderer is loaded only where no graphics card draws the window: CI, virtual machines. The window
            // waited 379 ms while the thread that draws read a part of it for the first time (run 50731328225).
            foreach (var (file, address, size) in loaded)
                if (file.StartsWith(folder, StringComparison.OrdinalIgnoreCase) || Path.GetFileName(file).Equals("d3d10warp.dll", StringComparison.OrdinalIgnoreCase))
                    Loaded(address, size);
            if (first) read += Read(Directory.EnumerateFiles(folder, "*.pri"));  // the resource indexes
            PerformanceTrace.Note("startup.prefetch", new { modules = asked, mapped, bytes, resources_read = read });

            void Loaded(IntPtr address, int size)
            {
                lock (prefetched) if (!prefetched.Add(address)) return;
                Ask(address, size); asked++; bytes += size;
            }
        }
        catch (Exception error) { PerformanceTrace.Note("startup.prefetch.error", error.Message); }
    }

    // A module that is not loaded yet: mapped as the loader maps it, so that it finds these pages in memory later, but
    // nothing in it runs. Returns its size, 0 without such a file.
    private static int Mapped(string file)
    {
        var handle = LoadLibraryExW(file, 0, 0x20 /* LOAD_LIBRARY_AS_IMAGE_RESOURCE */);
        if (handle == 0) return 0;
        try
        {
            var start = handle & ~(IntPtr)3;                                                    // the low bits only mark the kind of mapping
            var size = Marshal.ReadInt32(start, Marshal.ReadInt32(start, 0x3C) + 0x50);         // SizeOfImage of the PE header
            Ask(start, size);
            return size;
        }
        finally { FreeLibrary(handle); }
    }

    private static void Ask(IntPtr address, int bytes) =>
        PrefetchVirtualMemory(GetCurrentProcess(), 1, [new MemoryRange { Address = address, Bytes = (nuint)bytes }], 0);

    // .NET reads the time zone, the calendar of the culture and the words it finds in dates from the data files of ICU
    // at first use. In a cold start the first chat waited 0.9 s for the time zones (run 50724377005).
    private static void Dates()
    {
        _ = DateTimeOffset.TryParse(DateTimeOffset.UtcNow.ToString("O"), out var now);
        _ = now.ToLocalTime().ToString("f") + "Relic".ToUpper();
    }

    // Fonts the window's thread reads itself, 4.4 MB in all; the warm-up (StartupFontWarmup) only touches what its sample
    // needs. The first chat reads a page of the shaping tables of Segoe UI Variable, and waited 25 to 518 ms for it in 10 of
    // 72 cold starts (runs 50724377005 and 50726115207). XAML takes the "…" of a label that is cut off from Segoe UI, not
    // from the variable face the text has: Semibold at 550 and 600, Semilight at 650. Nothing else loads those two, so the
    // first cut-off label read them, 54 ms of it when every chat was opened once (run 50705664873).
    private static readonly string[] fonts = ["SegUIVar.ttf", "segoeui.ttf", "seguisb.ttf", "segoeuisl.ttf"];

    private static long Read(IEnumerable<string> files)
    {
        var buffer = new byte[1 << 20]; long read = 0;
        foreach (var file in files.Where(File.Exists))
        {
            using var stream = new FileStream(file, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete, 1, FileOptions.SequentialScan);
            int count;
            while ((count = stream.Read(buffer, 0, buffer.Length)) > 0) read += count;
        }
        return read;
    }

    [StructLayout(LayoutKind.Sequential)] private struct MemoryRange { public IntPtr Address; public nuint Bytes; }
    [DllImport("kernel32.dll", SetLastError = true)] private static extern bool PrefetchVirtualMemory(IntPtr process, nuint count, MemoryRange[] ranges, uint flags);
    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)] private static extern IntPtr LoadLibraryExW(string file, IntPtr reserved, uint flags);
    [DllImport("kernel32.dll")] private static extern bool FreeLibrary(IntPtr module);
    [DllImport("kernel32.dll")] private static extern IntPtr GetCurrentProcess();
}
