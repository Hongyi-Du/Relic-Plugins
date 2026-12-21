"""CI only: the longest waits of the window in the history phase, by version, data and the budget of a collection."""
import json, os, shutil, subprocess, sys
from pathlib import Path
scale, minutes = sys.argv[1], float(sys.argv[2])
import time
end = time.time() + minutes * 60; number = 0
while time.time() < end:
    number += 1
    for profile in ("person-shape", "large"):
        for budget in ("1000000", "3C00000"):
            for version in ("app", "main"):
                if time.time() > end: break
                out = Path("measured") / f"{number}-{profile}-{budget}-{version}"
                env = dict(os.environ, DOTNET_GCgen0size=budget)
                subprocess.run([sys.executable, "-X", "utf8", "scripts/performance/run.py", "--client", "windows", "--exe", f"native-build/{version}/Relic.exe", "--output", str(out),
                                "--profile", profile, "--phase", "history"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                row = dict(round=number, version=version, profile=profile, megabytes=int(budget, 16) >> 20, scale=scale)
                try:
                    report = json.loads((out / "history" / "responsiveness-report.json").read_text(encoding="utf-8")); row.update(errors=[str(e)[:160] for e in report["errors"]][:3], worst=report["worst_ui_stall_ms"])
                    rows = [json.loads(l) for l in (out / "history" / "timings.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
                    gc = [(r["unix_ms"], max(r["pauses_ms"]), r["generation"], r["concurrent"], round(r["heap_bytes"] / 1e6), r["finalizers_pending"]) for r in rows if r["name"] == "gc.collection"]
                    waits = sorted(((r["value"], r["unix_ms"]) for r in rows if r["name"] == "ui.dispatch"), reverse=True)
                    row.update(over50=sum(w >= 50 for w, _ in waits), over100=sum(w >= 100 for w, _ in waits), collections=len(gc), longest_pauses=[round(p[1]) for p in sorted(gc, key=lambda p: -p[1])[:4]])
                    near = []
                    for wait, at in waits[:4]:
                        inside = [(r["name"], round(r["value"])) for r in rows if r["name"] != "ui.dispatch" and isinstance(r.get("value"), (int, float)) and at - wait - 5 <= r["unix_ms"] <= at + 5 and r["value"] >= 8 and not r["name"].endswith((".worker", ".glyphs", "wheel_up", "request", "on_screen"))]
                        near.append(dict(wait=round(wait), during=sorted(inside, key=lambda x: -x[1])[:5], gc=[(round(p[1]), p[2], p[3], p[5]) for p in gc if at - wait - 5 <= p[0] <= at + 5]))
                    row["longest"] = near
                except (OSError, ValueError, KeyError) as error: row["failed"] = repr(error)[:200]
                print("WAITS|" + json.dumps(row), flush=True); shutil.rmtree(out, ignore_errors=True)
