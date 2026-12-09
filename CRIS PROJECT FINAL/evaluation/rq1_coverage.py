"""Phase 2, RQ1: which link sources does each interception layer catch?

Interactive. CRIS runs in measurement mode; for every link source you click one test link and the
script records whether CRIS checked it, through which layer (browser extension or Windows
launcher), and how long it took from the click to the check page (when the layer reports it).

Before running:
  * Chrome with the CRIS Link Guard extension loaded (README section 4)
  * the Windows launcher registered and set as default for HTTP/HTTPS (README section 5)
  * close your running CRIS (this script starts it)
  * send yourself the test links (the script prints them) in each app: WhatsApp, Telegram, an e-mail
    to yourself, a Word document, a PDF ...  Use one link per source, so every source has its own link.

Usage:  python evaluation\\rq1_coverage.py            (add --sources my_sources.txt to change the list)
"""
import argparse
import csv
import json
import os
import platform
import sys
import time
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cris_measure import PROJECT, Cris  # noqa: E402

DEFAULT_SOURCES = [
    # (id, where the link is clicked, layer expected to catch it)
    ("gmail_web", "Gmail in Chrome (e-mail to yourself)", "browser"),
    ("outlook_web", "Outlook.com in Chrome (e-mail to yourself)", "browser"),
    ("whatsapp_web", "WhatsApp Web in Chrome", "browser"),
    ("web_page", "Ordinary web page in Chrome (e.g. a link in a Wikipedia article)", "browser"),
    ("whatsapp_desktop", "WhatsApp Desktop app", "desktop"),
    ("telegram_desktop", "Telegram Desktop app", "desktop"),
    ("word", "Microsoft Word document (Ctrl+click on the link)", "desktop"),
    ("pdf_reader", "PDF opened in Adobe Acrobat Reader", "desktop"),
    ("pdf_in_edge", "PDF opened in Microsoft Edge", "desktop"),
    ("outlook_desktop", "Outlook desktop app (if installed)", "desktop"),
    ("teams_desktop", "Microsoft Teams desktop app (if installed)", "desktop"),
    ("run_dialog", "Windows Run dialog (Win+R, paste the link, Enter)", "desktop"),
]

ap = argparse.ArgumentParser()
ap.add_argument("--sources", help="text file: one 'id|description|expected layer' per line")
ap.add_argument("--wait", type=float, default=20.0, help="seconds to wait for CRIS after you click")
ap.add_argument("--only", default="", help="comma-separated source ids to test (default: all)")
ap.add_argument("--repeats", type=int, default=1, help="clicks per source")
args = ap.parse_args()
sources = DEFAULT_SOURCES
if args.sources:
    sources = [
        tuple(x.strip() for x in l.split("|"))
        for l in open(args.sources, encoding="utf-8")
        if l.strip()
    ]

stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
OUT = os.path.join(PROJECT, "evaluation", "results", f"{platform.node()}_{stamp}_coverage")
os.makedirs(OUT, exist_ok=True)


if args.only:
    wanted = [x.strip() for x in args.only.split(",") if x.strip()]
    known = {s[0] for s in sources}
    for w in wanted:
        if w not in known:
            sources.append((w, w, "unknown"))
    sources = [s for s in sources if s[0] in wanted]


def link(sid):
    return f"https://example.org/?cris_rq1={sid}"


print("Test links (send each one to yourself in its app before you start):")
for sid, desc, _ in sources:
    print(f"  {desc:62s} {link(sid)}")
input("\nPress Enter when the links are ready ... ")

cris = Cris(os.path.join(OUT, "measure_log.jsonl"))
cris.start()
rows = []
try:
    for sid, desc, expected, run in [(*s, r + 1) for s in sources for r in range(args.repeats)]:
        print(f"\n== {desc} (click {run} of {args.repeats})\n   link: {link(sid)}")
        ans = input(
            "   Press Enter, then click the link within %d s (or type s + Enter to skip): "
            % args.wait
        )
        if ans.strip().lower() == "s":
            rows.append(
                dict(source=sid, run=run, description=desc, expected_layer=expected, result="skipped")
            )
            continue
        n = len(cris.events())
        hit, shown = cris.wait_for(link(sid), n, timeout=args.wait)
        if hit:
            layer = "desktop" if hit["source"] == "desktop" else "browser"
            t0 = hit.get("t_launch_ms") or hit.get("t_click_ms")
            delay = round(shown["t_shown_ms"] - t0, 1) if (shown and t0) else None
            print(
                f"   CHECKED by CRIS via the {layer} layer"
                + (f", {delay} ms after the click" if delay else "")
            )
            rows.append(
                dict(
                    source=sid,
                    run=run,
                    description=desc,
                    expected_layer=expected,
                    result="checked",
                    layer=layer,
                    verdict=hit["status"],
                    click_to_check_page_ms=delay,
                )
            )
        else:
            what = input(
                "   CRIS did not see this link. What happened? (o = opened without check, n = nothing opened, other text = describe): "
            )
            res = {"o": "opened_unchecked", "n": "nothing_opened"}.get(
                what.strip().lower(), "other"
            )
            rows.append(
                dict(
                    source=sid,
                    run=run,
                    description=desc,
                    expected_layer=expected,
                    result=res,
                    note="" if res != "other" else what.strip(),
                )
            )
        if rows[-1]["result"] != "checked":
            note = input(
                "   Any remark (e.g. app opened the link in its own browser)? Enter to skip: "
            ).strip()
            if note:
                rows[-1]["note"] = (rows[-1].get("note", "") + " " + note).strip()
finally:
    cris.stop()

keys = [
    "source",
    "run",
    "description",
    "expected_layer",
    "result",
    "layer",
    "verdict",
    "click_to_check_page_ms",
    "note",
]
with open(os.path.join(OUT, "rq1_coverage.csv"), "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=keys)
    w.writeheader()
    w.writerows(rows)
json.dump(
    dict(machine=platform.node(), system=platform.platform(), started=stamp, rows=rows),
    open(os.path.join(OUT, "summary.json"), "w"),
    indent=1,
)
print(
    "\nChecked:",
    sum(r["result"] == "checked" for r in rows),
    "of",
    sum(r["result"] != "skipped" for r in rows),
)
print("Results in", OUT)
