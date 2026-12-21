"""Which files the App's UI thread waited for: joins the kernel's hard page faults with each phase's report.

A stall longer than 250 ms showed up in about 8% of the phases, always with an idle processor and the UI thread
waiting (2026-12-20). Counting stalls therefore needs dozens of runs to compare two versions. The waits themselves are
in every run: this lists them per phase and per file, so one run before and one after a change can be compared.

    python hard_faults.py --faults hard-faults.json --output performance/windows
"""
import argparse
import collections
import json
from pathlib import Path


def summarise(faults, reports):
    """reports: {phase: responsiveness-report.json}. A phase is one App process; its UI thread id is in the report."""
    phases = {}
    for name, report in reports.items():
        probe = next((p for p in report.get("window_probes") or [] if p.get("ui_thread_id")), None)
        if not probe:
            continue
        thread = probe["ui_thread_id"]
        pids = collections.Counter(f["pid"] for f in faults if f["tid"] == thread)
        if not pids:
            phases[name] = {"ui_thread_id": thread, "faults": 0, "wait_ms": 0.0, "longest_ms": 0.0, "files": []}
            continue
        # Windows reuses thread ids across processes: keep the process that owns most of this thread's faults
        pid = pids.most_common(1)[0][0]
        mine = [f for f in faults if f["tid"] == thread and f["pid"] == pid]
        files = collections.defaultdict(lambda: [0, 0.0, 0.0])
        for fault in mine:
            row = files[fault["file"].replace("\\", "/").rsplit("/", 1)[-1].lower() or "(unnamed)"]
            row[0] += 1
            row[1] += fault["wait_ms"]
            row[2] = max(row[2], fault["wait_ms"])
        phases[name] = {
            "ui_thread_id": thread, "pid": pid, "faults": len(mine),
            "wait_ms": round(sum(f["wait_ms"] for f in mine), 1),
            "longest_ms": round(max(f["wait_ms"] for f in mine), 1),
            "files": [{"file": name_, "faults": n, "wait_ms": round(total, 1), "longest_ms": round(longest, 1)}
                      for name_, (n, total, longest) in sorted(files.items(), key=lambda x: -x[1][1])]}
    return phases


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--faults", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True, help="The measured output: one folder per phase")
    args = parser.parse_args()
    recorded = json.loads(args.faults.read_text(encoding="utf-8"))
    reports = {}
    for path in sorted(args.output.glob("*/responsiveness-report.json")):
        reports[path.parent.name] = json.loads(path.read_text(encoding="utf-8"))
    phases = summarise(recorded["faults"], reports)
    (args.output / "hard-faults-summary.json").write_text(
        json.dumps({"events_lost": recorded.get("events_lost"), "phases": phases}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    for name, row in phases.items():
        print(f"{name}: UI thread read {row['faults']} pages from disk, waited {row['wait_ms']} ms, longest {row['longest_ms']} ms")
        for file in row["files"][:12]:
            print(f"    {file['file']:<40} {file['faults']:>4}  {file['wait_ms']:>8} ms  longest {file['longest_ms']} ms")


if __name__ == "__main__":
    main()
