using System.Text.Json;
using Microsoft.Diagnostics.Symbols;
using Microsoft.Diagnostics.Tracing;
using Microsoft.Diagnostics.Tracing.Etlx;
using Microsoft.Diagnostics.Tracing.Parsers;
using Microsoft.Diagnostics.Tracing.Parsers.Kernel;
using Microsoft.Diagnostics.Tracing.Session;
using Clr = Microsoft.Diagnostics.Tracing.Parsers.ClrTraceEventParser.Keywords;
using Kernel = Microsoft.Diagnostics.Tracing.Parsers.KernelTraceEventParser.Keywords;

// What the App waits for and works on, from the kernel's own records.
//   RelicTrace start TRACE.etl [--cpu]     starts recording and returns
//   RelicTrace stop  TRACE.etl OUT.json    ends it and writes what every process named Relic did
// A hard page fault is a page of a mapped file (a module, a font) that is not in memory: the thread that touches it
// waits for the disk. Each is written with its file, thread, wait and stack. --cpu also samples, a thousand times a
// second, what the UI thread runs. Needs an elevated process, as GitHub's Windows runners are.
const string session = "RelicTrace";

if (args.Length >= 2 && args[0] == "start")
{
    var cpu = args.Contains("--cpu");
    TraceEventSession.GetActiveSession(session)?.Stop(noThrow: true);
    var started = new TraceEventSession(session, args[1]) { StopOnDispose = false, BufferSizeMB = 256 };
    var flags = Kernel.MemoryHardFaults | Kernel.DiskFileIO | Kernel.Process | Kernel.Thread | Kernel.ImageLoad;
    started.EnableKernelProvider(cpu ? flags | Kernel.Profile : flags, cpu ? Kernel.MemoryHardFaults | Kernel.Profile : Kernel.MemoryHardFaults);
    // The names of the App's own methods come from the runtime.
    started.EnableProvider(ClrTraceEventParser.ProviderGuid, TraceEventLevel.Verbose, (ulong)(Clr.Jit | Clr.NGen | Clr.Loader));
    started.Dispose();
    Console.WriteLine("recording to " + args[1] + (cpu ? " with processor samples" : ""));
    return 0;
}
if (args is not ["stop", var recorded, var output]) { Console.Error.WriteLine("usage: RelicTrace start TRACE [--cpu] | stop TRACE OUT"); return 2; }

using (var active = new TraceEventSession(session, TraceEventSessionOptions.Attach)) active.Stop();
TraceEventSession.MergeInPlace(recorded, TextWriter.Null);
using var log = new TraceLog(TraceLog.CreateFromEventTraceLogFile(recorded));

var names = new Dictionary<ulong, string>(); // a file opened before the recording is named only by the rundown at its end
var faultEvents = new List<MemoryHardFaultTraceData>();
var samples = new List<(double At, int Pid, int Tid, CallStackIndex Stack)>();
var modules = new Dictionary<TraceModuleFile, int>();
var first = new Dictionary<int, (int Tid, double Start)>(); // the UI thread is the process's first one
foreach (var process in log.Processes)
    if (IsRelic(process.Name))
        foreach (var thread in process.Threads)
            if (!first.TryGetValue(process.ProcessID, out var known) || thread.StartTimeRelativeMSec < known.Start)
                first[process.ProcessID] = (thread.ThreadID, thread.StartTimeRelativeMSec);
foreach (var data in log.Events)
{
    if (data is FileIONameTraceData name) { if (name.FileName.Length > 0) names[(ulong)name.FileKey] = name.FileName; }
    else if (!IsRelic(data.ProcessName)) continue;
    else if (data is MemoryHardFaultTraceData fault) { faultEvents.Add((MemoryHardFaultTraceData)fault.Clone()); Count(fault.CallStackIndex()); }
    else if (data is SampledProfileTraceData sample && first.TryGetValue(sample.ProcessID, out var ui) && ui.Tid == sample.ThreadID)
    { samples.Add((Unix(sample), sample.ProcessID, sample.ThreadID, sample.CallStackIndex())); Count(sample.CallStackIndex()); }
}

// Names for the native frames: the public symbols of the modules that matter here.
var symbols = new StringWriter();
using (var reader = new SymbolReader(symbols, "SRV*" + Path.Combine(Path.GetTempPath(), "symbols") + "*https://msdl.microsoft.com/download/symbols") { SecurityCheck = _ => true })
    foreach (var (module, seen) in modules.OrderByDescending(item => item.Value).Take(14))
        try { log.CallStacks.CodeAddresses.LookupSymbolsForModule(reader, module); Console.WriteLine($"symbols {module.Name}: {seen}"); }
        catch (Exception error) { Console.WriteLine($"no symbols for {module.Name}: {error.Message}"); }

// Stacks as a tree: each node is [caller node, frame]; the same callers are written once.
var frames = new Dictionary<string, int>(); var nodes = new List<int[]>(); var written = new Dictionary<CallStackIndex, int>();
var result = new
{
    events_lost = log.EventsLost,
    ui_threads = first.ToDictionary(item => item.Key.ToString(), item => item.Value.Tid),
    faults = faultEvents.Select(fault => new
    {
        unix_ms = Unix(fault), pid = fault.ProcessID, tid = fault.ThreadID, wait_ms = Math.Round(fault.ElapsedTimeMSec, 3),
        bytes = fault.ByteCount, offset = fault.ReadOffset,
        file = fault.FileName.Length > 0 ? fault.FileName : names.GetValueOrDefault((ulong)fault.FileKey, ""),
        stack = Node(fault.CallStackIndex())
    }).ToArray(),
    samples = samples.Select(sample => new object[] { sample.At, sample.Pid, Node(sample.Stack) }).ToArray(),
    nodes, frames = frames.OrderBy(item => item.Value).Select(item => item.Key)
};
File.WriteAllText(output, JsonSerializer.Serialize(result));
Console.WriteLine($"{faultEvents.Count} hard page faults and {samples.Count} UI-thread samples of Relic, {log.EventsLost} events lost");
return 0;

static bool IsRelic(string name) => string.Equals(name, "Relic", StringComparison.OrdinalIgnoreCase);
static double Unix(TraceEvent data) => Math.Round((data.TimeStamp.ToUniversalTime() - DateTime.UnixEpoch).TotalMilliseconds, 3);

void Count(CallStackIndex stack)
{
    var seen = new HashSet<TraceModuleFile>();
    for (; stack != CallStackIndex.Invalid; stack = log.CallStacks.Caller(stack))
        if (log.CallStacks.CodeAddresses.ModuleFile(log.CallStacks.CodeAddressIndex(stack)) is { } module && seen.Add(module))
            modules[module] = modules.GetValueOrDefault(module) + 1;
}

int Node(CallStackIndex stack)
{
    if (stack == CallStackIndex.Invalid) return -1;
    if (written.TryGetValue(stack, out var known)) return known;
    var pending = new Stack<CallStackIndex>(); // from the innermost frame out to one already written
    for (; stack != CallStackIndex.Invalid && !written.ContainsKey(stack); stack = log.CallStacks.Caller(stack)) pending.Push(stack);
    var node = stack == CallStackIndex.Invalid ? -1 : written[stack];
    while (pending.TryPop(out var next))
    {
        var address = log.CallStacks.CodeAddresses[log.CallStacks.CodeAddressIndex(next)];
        var frame = (address.ModuleFile?.Name ?? "?") + "!" + (address.FullMethodName.Length > 0 ? address.FullMethodName : "?");
        if (!frames.TryGetValue(frame, out var id)) frames[frame] = id = frames.Count;
        nodes.Add([node, id]); node = written[next] = nodes.Count - 1;
    }
    return node;
}
