"""Phase 2, comparison with Google Safe Browsing on fresh phishing URLs.

Run twice a day (about 6-7 AM and 6-7 PM India time) for two weeks:
    python evaluation\\rq5_safebrowsing.py

Each run:
  1. downloads the current OpenPhish community feed (github.com/openphish/public_feed);
  2. scores every URL it has not seen before with the CRIS URL check (frozen model, local, no visit);
  3. asks Google Safe Browsing (Lookup API v5, urls:search) whether each URL first seen in the last
     72 hours is on Google's lists, and logs the answer with the time.
The URLs are never opened. Your API key is read from the environment variable CRIS_GSB_KEY or from
the file evaluation\\gsb_key.txt and is never printed or saved in the results.

Results: evaluation/results/safebrowsing/ (seen.jsonl, cris.jsonl, checks.jsonl, summary.json)
"""
import argparse, json, os, sys, time, urllib.error, urllib.parse, urllib.request
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(HERE)
OUT = os.path.join(HERE, "results", "safebrowsing")
FEED = "https://raw.githubusercontent.com/openphish/public_feed/HEAD/feed.txt"
GSB = "https://safebrowsing.googleapis.com/v5/urls:search"
WINDOW_H = 72
# Google's own test page, always on the phishing list: asked first on every run to prove the lookup works
SELF_TEST = "http://testsafebrowsing.appspot.com/s/phishing.html"

ap = argparse.ArgumentParser()
ap.add_argument("--feed-file", help="use a local feed.txt instead of downloading (testing only)")
ap.add_argument("--no-gsb", action="store_true", help="skip Safe Browsing (testing only)")
ap.add_argument("--log", action="store_true", help="write all output to results/safebrowsing/run_log.txt "
                "(for runs started by Windows Task Scheduler with pythonw, which has no window)")
args = ap.parse_args()
os.makedirs(OUT, exist_ok=True)
if args.log:
    sys.stdout = sys.stderr = open(os.path.join(OUT, "run_log.txt"), "a", encoding="utf-8", buffering=1)
    print(f"\n=== run started {datetime.now(timezone.utc).isoformat(timespec='seconds')} ===")


def now():
    return datetime.now(timezone.utc)


def load(name):
    p = os.path.join(OUT, name)
    return [json.loads(l) for l in open(p, encoding="utf-8") if l.strip()] if os.path.exists(p) else []


def append(name, rows):
    with open(os.path.join(OUT, name), "a", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")


def api_key():
    k = os.environ.get("CRIS_GSB_KEY", "").strip()
    p = os.path.join(HERE, "gsb_key.txt")
    if not k and os.path.exists(p):
        k = open(p, encoding="utf-8").read().strip()
    if not k:
        sys.exit("No API key: put it in evaluation\\gsb_key.txt (one line) or set CRIS_GSB_KEY.")
    return k


def _varint(b, i):
    n = shift = 0
    while True:
        c = b[i]
        i += 1
        n |= (c & 0x7F) << shift
        shift += 7
        if c < 0x80:
            return n, i


def _fields(b):
    """Minimal protobuf reader: yields (field number, wire type, value)."""
    i = 0
    while i < len(b):
        tag, i = _varint(b, i)
        f, w = tag >> 3, tag & 7
        if w == 0:
            v, i = _varint(b, i)
        elif w == 2:
            ln, i = _varint(b, i)
            v, i = b[i:i + ln], i + ln
        elif w == 1:
            v, i = b[i:i + 8], i + 8
        elif w == 5:
            v, i = b[i:i + 4], i + 4
        else:
            raise ValueError("unexpected protobuf wire type")
        yield f, w, v


def _parse_response(raw):
    """{url: [threat type numbers or names]} from a JSON or a binary (protobuf) urls:search answer."""
    try:
        body = json.loads(raw.decode("utf-8") or "{}")
        return {t["url"]: t.get("threatTypes", []) for t in body.get("threats", [])}
    except (UnicodeDecodeError, json.JSONDecodeError):
        pass
    out = {}
    for f, w, v in _fields(raw):
        if f == 1 and w == 2:  # ThreatUrl
            url, types = None, []
            for g, w2, v2 in _fields(v):
                if g == 1 and w2 == 2:
                    url = v2.decode("utf-8", "replace")
                elif g == 2 and w2 == 0:
                    types.append(v2)
                elif g == 2 and w2 == 2:  # packed enums
                    j = 0
                    while j < len(v2):
                        t, j = _varint(v2, j)
                        types.append(t)
            if url:
                out[url] = types
    return out


def _norm(u):
    """Canonical form of a URL, close to Safe Browsing's own canonicalisation (fragment removed,
    repeated percent-unescaping, host lower-cased without stray dots, ./ and ../ resolved, // collapsed,
    default ports and trailing slash ignored), so Google's rewritten answer matches the URL we sent."""
    u = u.strip().replace("\t", "").replace("\r", "").replace("\n", "").split("#")[0]
    for _ in range(5):
        v = urllib.parse.unquote(u)
        if v == u:
            break
        u = v
    if "://" not in u:
        u = "http://" + u
    scheme, rest = u.split("://", 1)
    host, sep, path = rest.partition("/")
    path = "/" + path if sep else "/"
    query = ""
    if "?" in host:
        host, query = host.split("?", 1)
        query = "?" + query
    elif "?" in path:
        path, q = path.split("?", 1)
        query = "?" + q
    host = host.split("@")[-1].lower().strip(".")
    while ".." in host:
        host = host.replace("..", ".")
    if host.endswith(":80") or host.endswith(":443"):
        host = host.rsplit(":", 1)[0]
    parts = []
    for seg in path.split("/"):
        if seg in ("", "."):
            continue
        if seg == "..":
            if parts:
                parts.pop()
            continue
        parts.append(seg)
    path = "/" + "/".join(parts)
    return (host + path).rstrip("/") + query


class QuotaStop(Exception):
    """Google refused further requests (e.g. the daily quota): stop asking, keep what was answered."""


REQUESTS = {"n": 0}
MAX_REQUESTS_PER_RUN = 300  # stays well inside the API's daily request quota at two runs a day


def _ask(urls, key):
    if REQUESTS["n"] >= MAX_REQUESTS_PER_RUN:
        raise QuotaStop(f"request cap of {MAX_REQUESTS_PER_RUN} per run reached")
    q = urllib.parse.urlencode([("urls", u) for u in urls] + [("key", key)])
    req = urllib.request.Request(f"{GSB}?{q}", method="GET")  # v5 answers in protobuf; alt=json is refused
    REQUESTS["n"] += 1
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            raw = r.read()
    except urllib.error.HTTPError as e:
        msg = e.read().decode("utf-8", "replace")[:200]
        if e.code == 429:
            raise QuotaStop(f"HTTP 429 (quota): {msg}")
        sys.exit(f"Safe Browsing request failed (HTTP {e.code}): {msg}")
    time.sleep(0.2)
    return _parse_response(raw)


def _lookup_part(part, key, listed):
    """Ask about up to 50 URLs. An answer that cannot be matched to a URL we sent (Google rewrites
    URLs) is resolved by splitting the batch in halves, so only the part holding it is asked again."""
    found = _ask(part, key)
    by_norm = {_norm(u): u for u in part}
    unmatched = []
    for t_url, types in found.items():
        if t_url in part:
            listed[t_url] = types
        elif _norm(t_url) in by_norm:
            listed[by_norm[_norm(t_url)]] = types
        else:
            unmatched.append(t_url)
    if not unmatched:
        return
    rest = [u for u in part if u not in listed]
    if len(rest) == 1:
        listed[rest[0]] = next(iter(found.values())) if len(found) == 1 else found.get(unmatched[0], [])
        append("gsb_unmatched.jsonl", [{"sent": rest[0], "answer": t} for t in unmatched])
        return
    half = len(rest) // 2
    for sub in (rest[:half], rest[half:]):
        _lookup_part(sub, key, listed)


def gsb_lookup(urls, key):
    """{url we sent: [threat types]} for the URLs on Google's lists (50 URLs per request)."""
    listed = {}
    for i in range(0, len(urls), 50):
        _lookup_part(urls[i:i + 50], key, listed)
    return listed


# 1. feed
if args.feed_file:
    feed = open(args.feed_file, encoding="utf-8").read()
else:
    with urllib.request.urlopen(FEED, timeout=60) as r:
        feed = r.read().decode("utf-8", "replace")
current = [u.strip() for u in feed.splitlines() if u.strip()]
t_run = now()
seen = {r["url"]: r for r in load("seen.jsonl")}
first_run = not seen  # URLs already in the feed at the first run may be days old: kept out of the comparison
new = [u for u in dict.fromkeys(current) if u not in seen]
new_rows = [{"url": u, "first_seen": t_run.isoformat(timespec="seconds"), "baseline": first_run} for u in new]
append("seen.jsonl", new_rows)
for r in new_rows:
    seen[r["url"]] = r

# 2. CRIS (frozen model, scored once per URL)
sys.path.insert(0, PROJECT)
from app import model as M  # noqa: E402

cris_rows = []
for u in new:
    r = M.predict_url(u)
    cris_rows.append({"url": u, "status": r["status"], "p_model": r["phishing_probability"] / 100,
                      "scored_at": t_run.isoformat(timespec="seconds")})
append("cris.jsonl", cris_rows)

# 3. Safe Browsing: each URL is asked about twice at most — at first sight, and once again when it
#    is 20 to 72 hours old (to see whether Google listed it later). This keeps the requests per day low.
prev = {}
for c in load("checks.jsonl"):
    prev.setdefault(c["url"], []).append(c["hours_since_first_seen"])


def age_h(u):
    return (t_run - datetime.fromisoformat(seen[u]["first_seen"])).total_seconds() / 3600


todo = [u for u in seen if u not in prev and age_h(u) <= WINDOW_H]                       # never checked
todo += [u for u in seen if u in prev and max(prev[u]) < 20 and 20 <= age_h(u) <= WINDOW_H]  # day-later check
self_test = None
stopped = ""
checked = []
if not args.no_gsb:
    key = api_key()
    try:
        self_test = bool(gsb_lookup([SELF_TEST], key))
        if not self_test:
            sys.exit("Self-test failed: Google's test phishing page was not reported as listed. "
                     "Nothing was recorded; send this message to Claude.")
        for i in range(0, len(todo), 50):
            part = todo[i:i + 50]
            listed = gsb_lookup(part, key)
            append("checks.jsonl", [{"url": u, "checked_at": t_run.isoformat(timespec="seconds"),
                                     "hours_since_first_seen": round(age_h(u), 2),
                                     "listed": u in listed, "threat_types": listed.get(u, [])} for u in part])
            checked += part
    except QuotaStop as e:
        stopped = str(e)
        print(f"Stopped asking Google this run ({stopped}); {len(checked)} URLs were checked and saved. "
              "The rest are asked in the next run.")
recent = checked

# summary over everything collected so far
cris = {r["url"]: r for r in load("cris.jsonl")}
checks = load("checks.jsonl")
first_check = {}
for c in checks:
    if c["url"] not in first_check:
        first_check[c["url"]] = c
at_first = [u for u, c in first_check.items()
            if c["hours_since_first_seen"] < 1 and not seen.get(u, {}).get("baseline")]


def share(xs):
    return round(sum(xs) / len(xs), 4) if xs else None


later = {}
for c in checks:
    if c["hours_since_first_seen"] >= 20 and not seen.get(c["url"], {}).get("baseline"):
        later.setdefault(c["url"], c)
summary = {
    "updated": t_run.isoformat(timespec="seconds"), "runs_feed_urls_now": len(current),
    "self_test_listed": self_test, "urls_seen": len(seen), "new_this_run": len(new), "checked_this_run": len(checked),
    "requests_this_run": REQUESTS["n"], "stopped_early": stopped,
    "at_first_sight": {"n": len(at_first),
                       "listed_by_safe_browsing": share([first_check[u]["listed"] for u in at_first]),
                       "flagged_by_cris": share([cris[u]["status"] != "Safe" for u in at_first if u in cris]),
                       "flagged_by_cris_not_listed": sum(1 for u in at_first if u in cris and cris[u]["status"] != "Safe" and not first_check[u]["listed"]),
                       "listed_not_flagged_by_cris": sum(1 for u in at_first if u in cris and cris[u]["status"] == "Safe" and first_check[u]["listed"])},
    "about_a_day_later": {"n": len(later), "listed_by_safe_browsing": share([c["listed"] for c in later.values()])},
}
json.dump(summary, open(os.path.join(OUT, "summary.json"), "w"), indent=1)
print(json.dumps(summary, indent=1))
print("\nDone. Run again in about 12 hours.")
