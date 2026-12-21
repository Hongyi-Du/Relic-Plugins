using System.Text.Json;
using Microsoft.Diagnostics.Tracing.Etlx;
using Microsoft.Diagnostics.Tracing.Parsers;
using Microsoft.Diagnostics.Tracing.Parsers.Kernel;
using Microsoft.Diagnostics.Tracing.Session;

// A hard page fault is a page of a mapped file (a module, a font) that is not in memory: the thread that touches it
// waits for the disk. The kernel logs each one with the file, the thread and how long it waited.
//   HardFaults start TRACE.etl            starts the kernel session and returns
//   HardFaults stop  TRACE.etl OUT.json   ends it and writes the faults of every process named Relic
// Needs an elevated process, as GitHub's Windows runners are.
const string session = KernelTraceEventParser.KernelSessionName;

if (args is ["start", var trace])
{
    TraceEventSession.GetActiveSession(session)?.Stop(noThrow: true);
    var started = new TraceEventSession(session, trace) { StopOnDispose = false, BufferSizeMB = 128 };
    started.EnableKernelProvider(KernelTraceEventParser.Keywords.MemoryHardFaults | KernelTraceEventParser.Keywords.DiskFileIO
        | KernelTraceEventParser.Keywords.Process | KernelTraceEventParser.Keywords.Thread);
    started.Dispose();
    Console.WriteLine("recording hard page faults to " + trace);
    return 0;
}
if (args is not ["stop", var recorded, var output]) { Console.Error.WriteLine("usage: HardFaults start TRACE | stop TRACE OUT"); return 2; }

using (var active = new TraceEventSession(session, TraceEventSessionOptions.Attach)) active.Stop();
var names = new Dictionary<ulong, string>();
var faults = new List<object>();
var lost = 0;
using (var log = new TraceLog(TraceLog.CreateFromEventTraceLogFile(recorded)))
{
    lost = log.EventsLost;
    // A file opened before the session is named only by the rundown at its end.
    foreach (var data in log.Events)
        if (data is FileIONameTraceData name && name.FileName.Length > 0) names[(ulong)name.FileKey] = name.FileName;
    foreach (var data in log.Events)
        if (data is MemoryHardFaultTraceData fault && string.Equals(fault.ProcessName, "Relic", StringComparison.OrdinalIgnoreCase))
            faults.Add(new
            {
                unix_ms = Math.Round((fault.TimeStamp.ToUniversalTime() - DateTime.UnixEpoch).TotalMilliseconds, 3),
                pid = fault.ProcessID, tid = fault.ThreadID, wait_ms = Math.Round(fault.ElapsedTimeMSec, 3),
                bytes = fault.ByteCount, offset = fault.ReadOffset,
                file = fault.FileName.Length > 0 ? fault.FileName : names.GetValueOrDefault((ulong)fault.FileKey, "")
            });
}
File.WriteAllText(output, JsonSerializer.Serialize(new { events_lost = lost, faults }));
Console.WriteLine($"{faults.Count} hard page faults of Relic, {lost} events lost");
return 0;
