"""CI only: runs one phase again and again and says what the window did when the App ended by itself."""
import json, os, re, shutil, subprocess, sys, time
from pathlib import Path
version, profile, phase, scale, minutes = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4]), float(sys.argv[5])
CDB = r"C:\Program Files (x86)\Windows Kits\10\Debuggers\x64\cdb.exe"; dumps = Path("performance/crash-dumps")
where = dict(version=version, profile=profile, phase=phase, scale=scale); end = time.time() + minutes * 60
def say(kind, **more): print(kind + "|" + json.dumps(dict(where, **more)), flush=True)
def quiet():  # Windows Error Reporting is still writing
    for _ in range(60):
        if "WerFault" not in subprocess.run(["tasklist"], capture_output=True, text=True, errors="replace").stdout: return
        time.sleep(1)
rounds = died = other = 0; seen = set()
while time.time() < end:
    rounds += 1; out = Path("measured") / str(rounds); began = time.time()
    subprocess.run([sys.executable, "-X", "utf8", "scripts/performance/run.py", "--client", "windows", "--exe", "native-build/app/Relic.exe", "--output", str(out),
                    "--profile", profile, "--phase", phase], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try: errors = [str(e)[:240] for e in json.loads((out / phase / "responsiveness-report.json").read_text(encoding="utf-8"))["errors"]]
    except (OSError, ValueError) as error: errors = [repr(error)[:200]]
    for extra in sorted((out / phase).glob("history-*.json")):
        say("FIRST", file=extra.name, first=json.loads(extra.read_text(encoding="utf-8")).get("first_page_round"))
    if errors:
        crash = any("exited" in e for e in errors); died += crash; other += not crash
        try: beat = json.loads((out / phase / "heartbeat.json").read_text(encoding="utf-8"))
        except (OSError, ValueError): beat = {}
        say("HUNT", round=rounds, seconds=round(time.time() - began, 1), errors=errors[:4], action=str(beat.get("action"))[:80], files=sorted(p.name for p in (out / phase).glob("history-*.json"))[:6])
        for extra in sorted((out / phase).glob("history-*.json"))[-1:]:
            d = json.loads(extra.read_text(encoding="utf-8"))
            moved = d.get("anchor_moves")
            if moved:
                say("MOVED", page=moved["page"], key=moved["key"], before=moved["before"], after=moved["after"], lines=len(moved["log"]))
                for line in moved["log"][-500:]: print("LOG|" + line[:420], flush=True)
            say("LAST", checkpoint=str(d.get("checkpoint"))[:80], wheel=d.get("wheel_up"), pages=len(d.get("pages") or []), keys=list(d)[:20])
        if crash:
            quiet()
            for dump in sorted(dumps.glob("*.dmp")):
                if dump.name in seen: continue
                seen.add(dump.name); say("DUMP", name=dump.name, megabytes=round(dump.stat().st_size / 1e6))
                text = subprocess.run([CDB, "-y", r"srv*c:\symcache*https://msdl.microsoft.com/download/symbols", "-z", str(dump), "-c", "!analyze -v; .ecxr; kc 80; ~*kc 30; q"],
                                      capture_output=True, text=True, errors="replace", timeout=900).stdout
                for line in text.splitlines()[:700]: print("CDB|" + line[:220], flush=True)
                dump.unlink()
    shutil.rmtree(out, ignore_errors=True)
events = subprocess.run(["powershell", "-NoProfile", "-Command", "Get-WinEvent -FilterHashtable @{LogName='Application'; StartTime=(Get-Date).AddHours(-2)} -ErrorAction SilentlyContinue | Where-Object { $_.ProviderName -in @('Application Error','.NET Runtime') -and $_.Message -match 'Relic' } | Select-Object -First 6 | ForEach-Object { $_.Message }"], capture_output=True, text=True, errors="replace").stdout
for line in events.splitlines()[:80]: print("EVENT|" + line[:240], flush=True)
say("TOTAL", rounds=rounds, crashes=died, other_errors=other)
