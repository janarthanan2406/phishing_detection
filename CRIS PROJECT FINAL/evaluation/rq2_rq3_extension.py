"""Phase 2, RQ2 + RQ3 for the Chrome-level layer (CRIS Link Guard extension).

Starts CRIS in measurement mode and the local test site, opens Chromium with the extension loaded,
and clicks links automatically (real, trusted mouse clicks through Playwright).

  RQ3  correctness: each scenario is run --repeats times; the observed outcome is compared with the
       outcome the design intends (intercepted / opened directly).
  RQ2  click delay: --runs clicks per condition
         T1 no extension               click -> cross-site page loaded (baseline)
         T2 extension, CRIS running    click -> CRIS check page painted
         T3 extension, CRIS stopped    click -> cross-site page loaded (fail-open)
         T4 extension, CRIS running    same-site click -> page loaded (links CRIS ignores)

Usage (from the project folder, with the virtual environment active):
    python evaluation/rq2_rq3_extension.py                 # Windows / macOS / Linux desktop
    xvfb-run python evaluation/rq2_rq3_extension.py         # Linux server without a screen
Results: evaluation/results/<machine>_<date>/
"""
import argparse
import csv
import json
import os
import platform
import shutil
import socket
import statistics
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from urllib.parse import parse_qs, urlparse
from urllib.request import urlopen

from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import testsite  # noqa: E402

ANALYZER = "http://127.0.0.1:5000"
P = testsite.PORT
A = f"http://a.test:{P}/"
B = f"http://b.test:{P}"

ap = argparse.ArgumentParser()
ap.add_argument("--runs", type=int, default=30, help="clicks per timing condition")
ap.add_argument("--repeats", type=int, default=5, help="runs per correctness scenario")
ap.add_argument(
    "--python", default=sys.executable, help="Python that runs CRIS (default: this one)"
)
ap.add_argument("--chromium", default=None, help="Chromium executable (default: Playwright's own)")
ap.add_argument(
    "--extension", default=None, help="extension folder (default: the project's extension/)"
)
ap.add_argument("--label", default="", help="added to the results folder name")
ap.add_argument("--only", choices=["rq2", "rq3"], help="run only one part")
ap.add_argument("--trace", action="store_true", help="record the extension's navigation events for failed runs")
ap.add_argument("--scenarios", default="", help="comma-separated scenario ids (e.g. S5): run only these")
args = ap.parse_args()

stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
OUT = os.path.join(
    HERE, "results", f"{platform.node() or 'pc'}_{stamp}{'_' + args.label if args.label else ''}"
)
os.makedirs(OUT, exist_ok=True)
LOG = os.path.join(OUT, "measure_log.jsonl")


# ── CRIS server ──────────────────────────────────────────────────────────────
def port_open(port):
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", port)) == 0


def cris_up():
    try:
        with urlopen(f"{ANALYZER}/intercept/health", timeout=1) as r:
            return r.status == 200
    except Exception:
        return False


cris = None


def cris_start():
    global cris
    env = dict(os.environ, CRIS_MEASURE_LOG=LOG)
    env.pop("CRIS_DEBUG", None)
    cris = subprocess.Popen(
        [args.python, "-m", "app"],
        cwd=PROJECT,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    for _ in range(300):
        if cris_up():
            return
        time.sleep(0.1)
    sys.exit("CRIS did not start (try: python -m app in the project folder to see the error)")


def cris_stop():
    global cris
    if cris:
        cris.terminate()
        cris.wait(10)
        cris = None
    while port_open(5000):
        time.sleep(0.1)


def read_log():
    if not os.path.exists(LOG):
        return []
    return [json.loads(l) for l in open(LOG, encoding="utf-8") if l.strip()]


# ── browser helpers ──────────────────────────────────────────────────────────
def open_browser(pw, with_extension):
    ext = os.path.abspath(args.extension or os.path.join(PROJECT, "extension"))
    flags = [
        "--host-resolver-rules=MAP *.test 127.0.0.1, MAP www.google.com 127.0.0.1",
        "--no-proxy-server",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-features=HttpsUpgrades,HttpsFirstBalancedModeAutoEnable",
    ]
    if with_extension:
        flags += [f"--disable-extensions-except={ext}", f"--load-extension={ext}"]
    profile = tempfile.mkdtemp(prefix="cris_eval_")
    ctx = pw.chromium.launch_persistent_context(
        profile,
        headless=False,
        args=flags,
        executable_path=args.chromium,
        viewport={"width": 1100, "height": 800},
    )
    if with_extension:
        if not ctx.service_workers:
            ctx.wait_for_event("serviceworker", timeout=15000)
    ctx._cris_profile = profile
    return ctx


def close_browser(ctx):
    profile = ctx._cris_profile
    ctx.close()
    shutil.rmtree(profile, ignore_errors=True)


def kind(url):
    if url.startswith(f"{ANALYZER}/intercept"):
        return "intercepted"
    if url.startswith("chrome-error://") or url == "about:blank" or not url:
        return "error_or_blank"
    return "opened"


def settle(page, start_url, timeout=5.0, quiet=0.8):
    """Wait until the page has left start_url and its URL has not changed for `quiet` seconds."""
    t_end = time.time() + timeout
    last, last_change = page.url, time.time()
    while time.time() < t_end:
        page.wait_for_timeout(
            50
        )  # unlike time.sleep, this lets Playwright process navigation events
        u = page.url
        if u != last:
            last, last_change = u, time.time()
        elif u != start_url and time.time() - last_change >= quiet:
            break
    try:
        page.wait_for_load_state("load", timeout=2000)
    except Exception:
        pass
    return page.url


def fresh_home(ctx):
    for p in ctx.pages[1:]:
        p.close()
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    if ctx.service_workers:  # also close tabs that Playwright did not see (opened by the extension)
        ctx.service_workers[0].evaluate(
            "async () => { const t = await chrome.tabs.query({}); const keep = Math.min(...t.map(x => x.id));"
            " await chrome.tabs.remove(t.filter(x => x.id !== keep).map(x => x.id)); }"
        )
        page.wait_for_timeout(100)
    for attempt in range(3):  # a late navigation from the previous test can abort this one
        try:
            page.goto(A)
            break
        except Exception:
            page.wait_for_timeout(1000)
    page.wait_for_load_state("load")
    page.wait_for_timeout(300)  # let the extension record the committed page
    return page


def sw_tabs(ctx):
    """(id, url) of every tab, as the browser itself reports them (through the extension)."""
    js = "async () => (await chrome.tabs.query({})).map(t => [t.id, t.pendingUrl || t.url || ''])"
    return [tuple(x) for x in ctx.service_workers[0].evaluate(js)]


def settle_new_tab(ctx, page, before_ids, timeout=8.0, quiet=0.8):
    """Wait for a tab that did not exist before the click and return its URL once it is stable.
    Playwright does not always see a tab that the extension redirects while it is being created,
    so the browser's own tab list is used instead of Playwright's page objects."""
    t_end = time.time() + timeout
    last, last_change = None, time.time()
    while time.time() < t_end:
        page.wait_for_timeout(50)
        new = [u for i, u in sw_tabs(ctx) if i not in before_ids]
        u = new[-1] if new else None
        if u != last:
            last, last_change = u, time.time()
        elif u and u != "about:blank" and time.time() - last_change >= quiet:
            break
    return last or "no new tab"


def act(ctx, page, how, sel):
    """Perform one user action; return (page that shows the result, final URL)."""
    if how in ("middle", "click_newtab"):
        before = {i for i, _ in sw_tabs(ctx)}
        page.click(sel, button="middle" if how == "middle" else "left")
        return None, settle_new_tab(ctx, page, before)
    if how == "goto_auto":
        page.goto(f"http://a.test:{P}/auto")
        return page, settle(page, f"http://a.test:{P}/auto")
    page.click(sel)
    return page, settle(page, A)


def shown_target(url):
    return parse_qs(urlparse(url).query).get("target", [""])[0]


# ── RQ3 scenarios ────────────────────────────────────────────────────────────
# (id, description, action, selector, outcome intended by the design, expected target for interceptions)
# Scenarios the design deliberately does not check (no link click, or same host) are listed in GAPS.
SCEN = [
    ("S1", "cross-site link", "click", "#cross", "intercepted", f"{B}/landing"),
    ("S2", "same-site link", "click", "#same", "opened", None),
    ("S3", "www. variant of same site", "click", "#www", "opened", None),
    (
        "S4",
        "other subdomain of same site",
        "click",
        "#sub",
        "intercepted",
        f"http://shop.a.test:{P}/landing",
    ),
    (
        "S5",
        "cross-site link, target=_blank",
        "click_newtab",
        "#blank",
        "intercepted",
        f"http://c.test:{P}/landing",
    ),
    ("S6", "cross-site link, middle click", "middle", "#cross", "intercepted", f"{B}/landing"),
    (
        "S7",
        "known wrapper link (google.com/url)",
        "click",
        "#wrapped",
        "intercepted",
        f"{B}/wrapped-dest",
    ),
    (
        "S7u",
        "unknown redirector with URL parameter",
        "click",
        "#unknown_wrapper",
        "intercepted",
        f"http://wrap.test:{P}/url?q={B}/wrapped-dest",
    ),
    (
        "S19",
        "other site whose query points back here",
        "click",
        "#next_same",
        "intercepted",
        f"http://evil.test:{P}/login?next=http://a.test:{P}/",
    ),
    (
        "S20",
        "sign-in link with redirect_uri",
        "click",
        "#oauth",
        "intercepted",
        f"http://login.test:{P}/auth?client_id=x&redirect_uri=http://c.test:{P}/cb",
    ),
    (
        "S9",
        "redirect link, destination in query",
        "click",
        "#redir",
        "intercepted",
        f"{B}/redirect?to=http://c.test:{P}/final",
    ),
    ("S9c", "opaque redirect link (shortener-like)", "click", "#go", "intercepted", f"{B}/go/abc"),
    ("S12", "button navigating by script", "click", "#jsnav", "opened", None),
    ("S13", "button calling window.open", "click_newtab", "#winopen", "opened", None),
    ("S14", "form submission to other site", "click", "#formbtn", "opened", None),
    ("S15", "page navigating by itself", "goto_auto", None, "opened", None),
]


GAPS = {
    "S12": "no link was clicked",
    "S13": "no link was clicked",
    "S14": "no link was clicked",
    "S15": "no click at all",
    "S18": "2 s window after an approval",
}


def continue_on(page, rest=True):
    if kind(page.url) != "intercepted":  # nothing to continue from (the click was not checked)
        return page.url
    page.click("#continueBtn")
    url = settle(page, page.url, timeout=6)
    if rest:
        page.wait_for_timeout(2500)  # let the 2 s post-approval window close before the next test
    return url


TRACE_JS = """() => {
  self.__T = [];
  const L = (...a) => self.__T.push((Date.now() % 100000) + ' ' + a.join(' '));
  chrome.webNavigation.onBeforeNavigate.addListener(d => { if (d.frameId === 0) L('before', d.tabId, d.url); });
  chrome.webNavigation.onCommitted.addListener(d => { if (d.frameId === 0) L('commit', d.tabId, d.url); });
  chrome.webNavigation.onErrorOccurred.addListener(d => { if (d.frameId === 0) L('error', d.tabId, d.url, d.error); });
  chrome.webNavigation.onCreatedNavigationTarget.addListener(d => L('newtab', d.sourceTabId, '->', d.tabId, d.url));
  chrome.runtime.onMessage.addListener(m => { if (m && m.type === 'CRIS_USER_CLICK') L('click-msg', m.targetUrl); });
}"""


def run_rq3(pw):
    rows = []
    print("RQ3: starting CRIS and the browser", flush=True)
    cris_start()
    ctx = open_browser(pw, True)
    print("RQ3: browser ready", flush=True)
    sw = ctx.service_workers[0] if (args.trace and ctx.service_workers) else None
    if sw:
        sw.evaluate(TRACE_JS)
    only = [x.strip() for x in args.scenarios.split(",") if x.strip()]
    for sid, desc, how, sel, exp, exp_target in SCEN:
        if only and sid not in only:
            continue
        for r in range(args.repeats):
            page = fresh_home(ctx)
            if sw:
                sw.evaluate("() => { self.__T = []; }")
            try:
                p, url = act(ctx, page, how, sel)
                obs = kind(url)
            except Exception as err:  # e.g. no new tab appeared: record it, keep going
                url, obs = f"harness error: {err}", "harness_error"
            ok = obs == exp and (exp != "intercepted" or shown_target(url) == exp_target)
            print(f"  {sid} run {r + 1}: {obs} {url}", flush=True)
            if sw and not ok:
                trace = sw.evaluate("() => self.__T")
                print("     trace: " + "\n            ".join(trace), flush=True)
            rows.append(
                dict(
                    scenario=sid,
                    description=desc,
                    run=r + 1,
                    expected=exp,
                    observed=obs,
                    shown_target=shown_target(url) if obs == "intercepted" else "",
                    final_url=url,
                    ok=ok,
                )
            )
    if only:  # only the selected link scenarios
        cris_stop()
        close_browser(ctx)
        return rows
    # S10 Continue opens the page once, without a second check page; S9b same through a redirect
    for sid, desc, sel, final in (
        ("S10", "Continue after a cross-site link", "#cross", f"{B}/landing"),
        ("S9b", "Continue on an opaque redirect link", "#go", f"http://c.test:{P}/final"),
        (
            "S20b",
            "Continue on a sign-in link",
            "#oauth",
            f"http://login.test:{P}/auth?client_id=x&redirect_uri=http://c.test:{P}/cb",
        ),
        ("S7b", "Continue on a known wrapper link", "#wrapped", f"{B}/wrapped-dest"),
    ):
        for r in range(args.repeats):
            page = fresh_home(ctx)
            page.click(sel)
            settle(page, A)
            url = continue_on(page)
            rows.append(
                dict(
                    scenario=sid,
                    description=desc,
                    run=r + 1,
                    expected="opened",
                    observed=kind(url),
                    shown_target="",
                    final_url=url,
                    ok=url == final,
                )
            )
    # S8 known wrapper clicked on the wrapper's own host (e.g. a link on a google.com results page)
    for r in range(args.repeats):
        page = fresh_home(ctx)
        home = f"http://www.google.com:{P}/"
        page.goto(home)
        page.wait_for_load_state("load")
        page.wait_for_timeout(300)
        page.click("#wrapped_same")
        url = settle(page, home)
        rows.append(
            dict(
                scenario="S8",
                description="known wrapper link on the wrapper's own host",
                run=r + 1,
                expected="intercepted",
                observed=kind(url),
                shown_target=shown_target(url),
                final_url=url,
                ok=kind(url) == "intercepted" and shown_target(url) == f"{B}/wrapped-same-dest",
            )
        )
    # S11 approval is one-time: the same link clicked again later is checked again
    for r in range(args.repeats):
        page = fresh_home(ctx)
        page.click("#cross")
        settle(page, A)
        continue_on(page)
        time.sleep(3)
        page = fresh_home(ctx)
        page.click("#cross")
        url = settle(page, A)
        rows.append(
            dict(
                scenario="S11",
                description="same link clicked again 3 s after Continue",
                run=r + 1,
                expected="intercepted",
                observed=kind(url),
                shown_target=shown_target(url),
                final_url=url,
                ok=kind(url) == "intercepted",
            )
        )
    # S18 a second cross-site click right after Continue (inside the extension's 2 s redirect window)
    for r in range(args.repeats):
        page = fresh_home(ctx)
        page.click("#cross")
        settle(page, A)
        continue_on(page, rest=False)
        page = fresh_home(ctx)
        page.click("#sub")
        url = settle(page, A)
        rows.append(
            dict(
                scenario="S18",
                description="other cross-site click < 1 s after Continue",
                run=r + 1,
                expected="opened",
                observed=kind(url),
                shown_target=shown_target(url),
                final_url=url,
                ok=kind(url) == "opened",
            )
        )
        page.wait_for_timeout(2500)
    # S16/S17 CRIS stopped while the browser runs: immediately, and after the 30 s health cache
    cris_stop()
    for sid, desc, wait in (
        ("S16", "CRIS stopped < 30 s ago", 0),
        ("S17", "CRIS stopped > 30 s ago", 31),
    ):
        time.sleep(wait)
        page = fresh_home(ctx)
        page.click("#cross")
        url = settle(page, A)
        rows.append(
            dict(
                scenario=sid,
                description=desc,
                run=1,
                expected="opened",
                observed=kind(url),
                shown_target="",
                final_url=url,
                ok=url == f"{B}/landing",
            )
        )
    close_browser(ctx)
    return rows


# ── RQ2 timings ──────────────────────────────────────────────────────────────
def timed_click(page, sel, until):
    t0 = time.time()
    page.click(sel)
    try:
        page.wait_for_url(lambda u: until(u), wait_until="load", timeout=8000)
    except Exception:
        pass
    return (time.time() - t0) * 1000, page.url


def run_rq2(pw):
    rows = []
    to_b = lambda u: u.startswith(f"{B}/landing")
    to_a = lambda u: u.startswith(f"http://a.test:{P}/other")
    to_check = lambda u: u.startswith(f"{ANALYZER}/intercept")

    def series(cond, ctx, sel, until):
        print(" ", cond, flush=True)
        for r in range(args.runs + 2):  # the first two clicks are warm-up and are not kept
            page = fresh_home(ctx)
            ms, url = timed_click(page, sel, until)
            page.wait_for_timeout(300)  # let the check page report its paint time
            if r >= 2:
                rows.append(
                    dict(
                        condition=cond,
                        run=r - 1,
                        harness_ms=round(ms, 1),
                        final_url=url,
                        ok=until(url),
                    )
                )

    ctx = open_browser(pw, False)  # T1
    series("T1_no_extension_cross_site", ctx, "#cross", to_b)
    close_browser(ctx)

    cris_start()
    ctx = open_browser(pw, True)
    n_before = len([e for e in read_log() if e["event"] == "intercept"])
    series("T2_extension_cris_on_cross_site", ctx, "#cross", to_check)
    series("T4_extension_cris_on_same_site", ctx, "#same", to_a)
    cris_stop()
    time.sleep(31)  # past the extension's 30 s health cache
    series("T3_extension_cris_off_cross_site", ctx, "#cross", to_b)
    close_browser(ctx)

    # click -> painted, from the browser's own clock (measurement log), for the kept T2 clicks
    time.sleep(0.5)
    ev = read_log()
    shown = {e["id"]: e for e in ev if e["event"] == "shown"}
    inter = [e for e in ev if e["event"] == "intercept"][n_before + 2 :]
    t2 = [r for r in rows if r["condition"].startswith("T2")]
    for row, e in zip(t2, inter):
        s = shown.get(e["id"])
        row["click_to_painted_ms"] = (
            round(s["t_shown_ms"] - e["t_click_ms"], 1) if s and e.get("t_click_ms") else None
        )
        row["server_ms"] = e["server_ms"]
    return rows


def stats(v):
    v = sorted(x for x in v if x is not None)
    if not v:
        return None
    p95 = v[min(len(v) - 1, int(round(0.95 * (len(v) - 1))))]
    return dict(
        n=len(v),
        median=round(statistics.median(v), 1),
        p95=round(p95, 1),
        mean=round(statistics.mean(v), 1),
        min=round(v[0], 1),
        max=round(v[-1], 1),
    )


def write_csv(name, rows):
    keys = sorted(
        {k for r in rows for k in r}, key=lambda k: list(rows[0]).index(k) if k in rows[0] else 99
    )
    with open(os.path.join(OUT, name), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)


if __name__ == "__main__":
    if port_open(5000):
        sys.exit("Port 5000 is in use: stop your running CRIS first (Ctrl+C in its window).")
    site = testsite.start()
    try:
        with sync_playwright() as pw:
            rq3 = run_rq3(pw) if args.only != "rq2" else []
            rq2 = run_rq2(pw) if args.only != "rq3" else []
    finally:
        cris_stop()
        site.shutdown()
    if rq3:
        write_csv("rq3_scenarios.csv", rq3)
    if rq2:
        write_csv("rq2_extension_timings.csv", rq2)
    by_s = {}
    for r in rq3:
        d = by_s.setdefault(
            r["scenario"],
            dict(description=r["description"], expected=r["expected"], runs=0, ok=0, observed=[]),
        )
        d["runs"] += 1
        d["ok"] += r["ok"]
        d["observed"].append(r["observed"])
    for k, d in by_s.items():
        d["design_gap"] = GAPS.get(k, "")
        d["observed"] = {o: d["observed"].count(o) for o in set(d["observed"])}
    summary = dict(
        extension=os.path.abspath(args.extension or os.path.join(PROJECT, "extension")),
        machine=platform.node(),
        system=platform.platform(),
        python=platform.python_version(),
        started=stamp,
        rq3=by_s,
        rq2={},
    )
    for cond in sorted({r["condition"] for r in rq2}):
        rr = [r for r in rq2 if r["condition"] == cond]
        summary["rq2"][cond] = dict(
            ok=sum(r["ok"] for r in rr), harness_ms=stats([r["harness_ms"] for r in rr])
        )
        if cond.startswith("T2"):
            summary["rq2"][cond]["click_to_painted_ms"] = stats(
                [r.get("click_to_painted_ms") for r in rr]
            )
            summary["rq2"][cond]["server_ms"] = stats([r.get("server_ms") for r in rr])
    json.dump(summary, open(os.path.join(OUT, "summary.json"), "w"), indent=1)
    print(json.dumps(summary, indent=1))
    print("\nResults in", OUT)
