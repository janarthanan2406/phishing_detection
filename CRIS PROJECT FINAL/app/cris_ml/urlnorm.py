"""URL normalisation + lexical features shared by training and the CRIS app (copied into app/url_features.py)."""
import math
import re
from urllib.parse import urlsplit

_IP_RE = re.compile(r"^(?:\d{1,3}\.){3}\d{1,3}$")
SUSPICIOUS_TOKENS = {
    "login",
    "logon",
    "signin",
    "verify",
    "verification",
    "secure",
    "security",
    "account",
    "update",
    "confirm",
    "password",
    "banking",
    "bank",
    "wallet",
    "suspend",
    "suspended",
    "unlock",
    "restore",
    "billing",
    "invoice",
    "webscr",
    "auth",
    "validate",
    "recover",
    "support",
    "customer",
    "service",
    "alert",
    "payment",
    "pay",
}
EXEC_EXT = (
    ".exe",
    ".apk",
    ".scr",
    ".zip",
    ".rar",
    ".js",
    ".msi",
    ".bat",
    ".cmd",
    ".jar",
    ".vbs",
    ".iso",
)


def split_url(url: str):
    """Return (host, rest) of a URL with scheme, user-info, port and leading 'www.' removed; lower-cased host."""
    u = str(url or "").strip()
    if not re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", u):
        u = "http://" + u
    try:
        p = urlsplit(u)
        netloc = p.netloc
    except ValueError:
        netloc, p = u.split("://", 1)[-1].split("/", 1)[0], None
    has_at = "@" in netloc
    host = netloc.rsplit("@", 1)[-1]
    port = ""
    if host.startswith("["):
        port = ""
    elif ":" in host:
        host, port = host.rsplit(":", 1)
    host = host.lower().strip(".")
    host = re.sub(r"^www\d?\.", "", host)
    if p is not None:
        rest = p.path or ""
        if p.query:
            rest += "?" + p.query
    else:
        rest = "/" + u.split("://", 1)[-1].split("/", 1)[-1] if "/" in u.split("://", 1)[-1] else ""
    if rest == "/":
        rest = ""
    return host, rest, has_at, bool(port)


def normalise(url: str) -> str:
    """Scheme-free, www-free, lower-cased form used as the model input (e.g. 'example.com/a/b?x=1')."""
    host, rest, _, _ = split_url(url)
    return (host + rest).lower()


def _entropy(s):
    if not s:
        return 0.0
    n = len(s)
    return -sum(c / n * math.log2(c / n) for c in (s.count(ch) for ch in set(s)))


NUMERIC_FEATURES = [
    "url_length",
    "host_length",
    "path_length",
    "query_length",
    "host_labels",
    "subdomain_labels",
    "host_hyphens",
    "host_digits",
    "path_digits",
    "is_ip_host",
    "has_at_symbol",
    "double_slash_in_path",
    "num_params",
    "has_port",
    "punycode",
    "suspicious_tokens",
    "brand_outside_domain",
    "host_entropy",
    "path_depth",
    "executable_ext",
    "php_or_html",
    "digit_ratio",
    "longest_token",
    "tld_length",
]


def url_features(url: str, registrable: str, suffix: str, brands=frozenset()) -> dict:
    """Lexical features of a URL. `registrable` and `suffix` come from the public-suffix list (tldextract)."""
    host, rest, has_at, has_port = split_url(url)
    norm = (host + rest).lower()
    path = rest.split("?", 1)[0]
    query = rest.split("?", 1)[1] if "?" in rest else ""
    labels = [x for x in host.split(".") if x]
    reg_labels = len(registrable.split(".")) if registrable else len(labels)
    tokens = [t for t in re.split(r"[^a-z0-9]+", norm) if t]
    sub_part = (
        host[: -len(registrable)].rstrip(".") if registrable and host.endswith(registrable) else ""
    )
    reg_name = (
        registrable[: -len(suffix)].rstrip(".")
        if registrable and suffix and registrable.endswith(suffix)
        else registrable
    )
    outside = set(re.split(r"[^a-z0-9]+", sub_part + " " + path.lower())) - {""}
    brand_out = int(any(b in outside and b != reg_name for b in brands))
    digits = sum(c.isdigit() for c in norm)
    return {
        "url_length": len(norm),
        "host_length": len(host),
        "path_length": len(path),
        "query_length": len(query),
        "host_labels": len(labels),
        "subdomain_labels": max(0, len(labels) - reg_labels),
        "host_hyphens": host.count("-"),
        "host_digits": sum(c.isdigit() for c in host),
        "path_digits": sum(c.isdigit() for c in rest),
        "is_ip_host": int(bool(_IP_RE.match(host)) or host.startswith("[")),
        "has_at_symbol": int(has_at or "@" in rest),
        "double_slash_in_path": int("//" in path),
        "num_params": len([q for q in query.split("&") if q]) if query else 0,
        "has_port": int(has_port),
        "punycode": int("xn--" in host),
        "suspicious_tokens": sum(t in SUSPICIOUS_TOKENS for t in tokens),
        "brand_outside_domain": brand_out,
        "host_entropy": round(_entropy(host), 4),
        "path_depth": len([x for x in path.split("/") if x]),
        "executable_ext": int(path.lower().endswith(EXEC_EXT)),
        "php_or_html": int(bool(re.search(r"\.(php|html?|aspx?)$", path.lower()))),
        "digit_ratio": round(digits / max(1, len(norm)), 4),
        "longest_token": max((len(t) for t in tokens), default=0),
        "tld_length": len(suffix or ""),
    }
