"""What the App's UI thread waited for on disk and what it ran, from RelicTrace's record and each phase's report.

A stall longer than 250 ms showed up in about 8% of the phases, always with an idle processor and the UI thread
waiting (2026-12-20). Counting stalls therefore needs dozens of runs to compare two versions. The waits themselves are
in every run: this lists them per phase and per file, so one run before and one after a change can be compared. With
processor samples it also says what the UI thread ran while the slowest chats opened.

    python trace_report.py --trace trace.json --output performance/windows
"""
import argparse
import collections
import json
from pathlib import Path


def ui_thread(report, trace):
    """(process, thread) of one phase's App: the report has the thread, the trace the processes with that UI thread."""
    probe = next((p for p in report.get("window_probes") or [] if p.get("ui_thread_id")), None)
    if not probe:
        return None
    thread = probe["ui_thread_id"]
    owners = [int(pid) for pid, tid in (trace.get("ui_threads") or {}).items() if tid == thread]
    if len(owners) == 1:
        return owners[0], thread
    # Windows reuses thread ids across processes: the process with most of this thread's faults
    pids = collections.Counter(f["pid"] for f in trace["faults"] if f["tid"] == thread)
    return (pids.most_common(1)[0][0] if pids else None), thread


def waits(trace, owner):
    pid, thread = owner
    mine = [f for f in trace["faults"] if f["tid"] == thread and f["pid"] == pid]
    files = collections.defaultdict(lambda: [0, 0.0, 0.0])
    for fault in mine:
        row = files[fault["file"].replace("\\", "/").rsplit("/", 1)[-1].lower() or "(unnamed)"]
        row[0] += 1
        row[1] += fault["wait_ms"]
        row[2] = max(row[2], fault["wait_ms"])
    return {"pid": pid, "ui_thread_id": thread, "faults": len(mine),
            "wait_ms": round(sum(f["wait_ms"] for f in mine), 1),
            "longest_ms": round(max((f["wait_ms"] for f in mine), default=0), 1),
            "files": [{"file": name, "faults": n, "wait_ms": round(total, 1), "longest_ms": round(longest, 1)}
                      for name, (n, total, longest) in sorted(files.items(), key=lambda x: -x[1][1])]}


def work(trace, pid, spans, top=40):
    """What the UI thread ran within spans [(start, end)] (Unix ms): one sample is about a millisecond.
    modules: where it was; functions: what it was inside of, each counted once a sample however deep."""
    nodes, frames = trace["nodes"], trace["frames"]
    memo = {}

    def inside(node):
        """The frames of a stack, innermost first."""
        if node not in memo:
            out, at = [], node
            while at >= 0:
                at, frame = nodes[at]
                out.append(frame)
            memo[node] = out
        return memo[node]

    modules, functions, taken = collections.Counter(), collections.Counter(), 0
    for at, sample_pid, node in trace["samples"]:
        if sample_pid != pid or node < 0 or not any(start <= at <= end for start, end in spans):
            continue
        taken += 1
        stack = inside(node)
        modules[frames[stack[0]].split("!")[0]] += 1
        for frame in set(stack):
            functions[frames[frame]] += 1
    return {"samples": taken, "modules": modules.most_common(12), "functions": functions.most_common(top)}


def openings(actions):
    """[(milliseconds, name, start, end)] of every chat opened, slowest first."""
    out = []
    for action in actions:
        for click in action.get("navigation_clicks") or []:
            if click.get("input_unix_ms") and click.get("open_ms"):
                out.append((click["open_ms"], action["id"] + " " + str(click.get("target")), click["input_unix_ms"],
                            click["input_unix_ms"] + click["open_ms"]))
    return sorted(out, reverse=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--trace", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True, help="The measured output: one folder per phase")
    args = parser.parse_args()
    trace = json.loads(args.trace.read_text(encoding="utf-8"))
    summary = {"events_lost": trace.get("events_lost"), "phases": {}}
    for path in sorted(args.output.glob("*/responsiveness-report.json")):
        name = path.parent.name
        owner = ui_thread(json.loads(path.read_text(encoding="utf-8")), trace)
        if not owner:
            continue
        row = summary["phases"][name] = waits(trace, owner)
        print(f"{name}: UI thread read {row['faults']} pages from disk, waited {row['wait_ms']} ms, longest {row['longest_ms']} ms")
        for file in row["files"][:12]:
            print(f"    {file['file']:<40} {file['faults']:>4}  {file['wait_ms']:>8} ms  longest {file['longest_ms']} ms")
        actions = path.parent / "performance-actions.json"
        slowest = openings(json.loads(actions.read_text(encoding="utf-8"))["actions"])[:10] if actions.exists() else []
        if trace.get("samples") and slowest:
            row["slowest_openings"] = [[round(ms), what] for ms, what, _, _ in slowest]
            row["work"] = work(trace, owner[0], [(start, end) for _, _, start, end in slowest])
            print(f"  ten slowest openings, {round(slowest[-1][0])}-{round(slowest[0][0])} ms: {row['work']['samples']} samples of the UI thread")
            for what, n in row["work"]["modules"]:
                print(f"    {n:>6}  in {what}")
            for what, n in row["work"]["functions"]:
                print(f"    {n:>6}  under {what[:150]}")
    (args.output / "trace-summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
