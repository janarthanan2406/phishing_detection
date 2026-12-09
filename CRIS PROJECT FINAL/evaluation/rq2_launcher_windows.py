"""Phase 2, RQ2 for the Windows-level layer (cris_launcher.py as the default http/https handler).

Before running: register the launcher and set "CRIS Link Guard Launcher" as the default app for
HTTP and HTTPS (README section 5), and close your running CRIS. This script starts CRIS itself.

  L1  link opened through Windows (os.startfile, as a desktop app does) -> CRIS check page painted.
      Split: Windows starts the launcher | launcher reaches CRIS | model | page painted.
  L2  launcher run directly, CRIS running   -> time until the launcher has handed over to the browser
  L3  launcher run directly, CRIS stopped   -> same, fail-open path (the page opens directly)

Each L1 run opens a check-page tab in your browser; close them afterwards. L3 opens example.com.
Usage:  python evaluation\\rq2_launcher_windows.py --runs 30
"""
import argparse
import csv
import json
import os
import platform
import statistics
import subprocess
import sys
import time
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cris_measure import PROJECT, Cris  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--runs", type=int, default=30)
ap.add_argument("--direct-runs", type=int, default=10)
ap.add_argument("--pause", type=float, default=2.0, help="seconds between runs")
args = ap.parse_args()
if sys.platform != "win32":
    sys.exit("This script needs Windows (it uses the Windows link handler).")

stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
OUT = os.path.join(PROJECT, "evaluation", "results", f"{platform.node()}_{stamp}_launcher")
os.makedirs(OUT, exist_ok=True)
cris = Cris(os.path.join(OUT, "measure_log.jsonl"))
pythonw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
launcher = os.path.join(PROJECT, "cris_launcher.py")
rows = []

cris.start()
try:
    for i in range(args.runs + 2):  # two warm-up runs are not kept
        url = f"https://example.com/?cris_rq2_run={stamp}_{i}"
        n = len(cris.events())
        t0 = time.time() * 1000
        os.startfile(url)
        hit, shown = cris.wait_for(url, n, timeout=20)
        if i >= 2:
            row = dict(condition="L1_windows_link_to_check_page", run=i - 1, ok=bool(hit and shown))
            if hit and shown:
                row.update(
                    total_ms=round(shown["t_shown_ms"] - t0, 1),
                    windows_to_launcher_ms=round(hit["t_launch_ms"] - t0, 1)
                    if hit.get("t_launch_ms")
                    else None,
                    launcher_to_cris_ms=round(hit["t_request_ms"] - hit["t_launch_ms"], 1)
                    if hit.get("t_launch_ms")
                    else None,
                    server_ms=hit["server_ms"],
                    cris_to_painted_ms=round(
                        shown["t_shown_ms"] - hit["t_request_ms"] - hit["server_ms"], 1
                    ),
                )
            rows.append(row)
            print(row, flush=True)
        time.sleep(args.pause)
    for i in range(args.direct_runs):
        url = f"https://example.com/?cris_rq2_direct_on={stamp}_{i}"
        t0 = time.perf_counter()
        subprocess.run([pythonw, launcher, url], cwd=PROJECT)
        rows.append(
            dict(
                condition="L2_launcher_process_cris_on",
                run=i + 1,
                ok=True,
                total_ms=round((time.perf_counter() - t0) * 1000, 1),
            )
        )
        time.sleep(args.pause)
finally:
    cris.stop()

for i in range(args.direct_runs):
    url = f"https://example.com/?cris_rq2_direct_off={stamp}_{i}"
    t0 = time.perf_counter()
    subprocess.run([pythonw, launcher, url], cwd=PROJECT)
    rows.append(
        dict(
            condition="L3_launcher_process_cris_off",
            run=i + 1,
            ok=True,
            total_ms=round((time.perf_counter() - t0) * 1000, 1),
        )
    )
    time.sleep(args.pause)


def stats(v):
    v = sorted(x for x in v if x is not None)
    if not v:
        return None
    return dict(
        n=len(v),
        median=round(statistics.median(v), 1),
        p95=round(v[min(len(v) - 1, int(round(0.95 * (len(v) - 1))))], 1),
        mean=round(statistics.mean(v), 1),
        min=v[0],
        max=v[-1],
    )


keys = [
    "condition",
    "run",
    "ok",
    "total_ms",
    "windows_to_launcher_ms",
    "launcher_to_cris_ms",
    "server_ms",
    "cris_to_painted_ms",
]
with open(os.path.join(OUT, "rq2_launcher_timings.csv"), "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=keys)
    w.writeheader()
    w.writerows(rows)
summary = dict(
    machine=platform.node(),
    system=platform.platform(),
    python=platform.python_version(),
    started=stamp,
)
for cond in sorted({r["condition"] for r in rows}):
    rr = [r for r in rows if r["condition"] == cond]
    summary[cond] = {
        k: stats([r.get(k) for r in rr]) for k in keys[3:] if any(r.get(k) is not None for r in rr)
    }
    summary[cond]["ok"] = f'{sum(r["ok"] for r in rr)}/{len(rr)}'
json.dump(summary, open(os.path.join(OUT, "summary.json"), "w"), indent=1)
print(json.dumps(summary, indent=1))
print("\nResults in", OUT, "\nYou can now close the CRIS check-page tabs in your browser.")
