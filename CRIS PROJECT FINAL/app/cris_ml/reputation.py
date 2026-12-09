"""Popularity check used by CRIS v3 (Tranco lists), shared by training and the app.

A URL is 'trusted' when
  (a) its exact host is among the top_n hosts of the Tranco list that includes subdomains and that host never
      served phishing in the training data, or
  (b) its registrable domain is among the top_n domains of the standard Tranco list and no host under that
      registrable domain served phishing in the training data (this excludes hosting platforms such as weebly.com).
"""


def host_keys(host: str):
    host = host.lower().strip(".")
    return [host, host[4:]] if host.startswith("www.") else [host, "www." + host]


def lookup_rank(host: str, ranks: dict):
    r = [ranks[k] for k in host_keys(host) if k in ranks]
    return min(r) if r else None


def trust_reason(host, registrable, host_ranks, domain_ranks, top_n, abused_hosts, abused_domains):
    """Return (trusted: bool, rank or None, level 'host'/'domain'/None)."""
    if not any(k in abused_hosts for k in host_keys(host)):
        r = lookup_rank(host, host_ranks)
        if r is not None and r <= top_n:
            return True, r, "host"
    if registrable and registrable not in abused_domains:
        r = domain_ranks.get(registrable)
        if r is not None and r <= top_n:
            return True, r, "domain"
    return False, None, None


import re as _re
from urllib.parse import unquote as _unquote

_EMBED_RE = _re.compile(r"(?i)https?://[^\s&\"'<>#]+")


def embedded_urls(url: str):
    """URLs embedded in another URL (e.g. ...?continue=https://evil.example/...), after percent-decoding twice."""
    s = str(url or "")
    for _ in range(2):
        s = _unquote(s)
    start = s.find("://")
    rest = s[start + 3 :] if start >= 0 else s
    return _EMBED_RE.findall(rest)
