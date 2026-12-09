"""CRIS detection core: loads the v3.1 models and scores URLs and messages.

Model files (trained offline, see app/models/README.md):
  app/models/url_model_v3.joblib   URL vectoriser (host character 3-5-grams, path/query words,
                                   24 lexical features) + logistic regression
  app/models/url_popularity.json   well-established hosts/domains (Tranco lists), excluded popular
                                   hosts and link shorteners
  app/models/url_card.json         decision threshold, 'Dangerous' cut-off, popularity settings
  app/models/mail_model_v3.joblib  word + character TF-IDF + logistic regression
  app/models/mail_card.json        decision threshold
"""

import json
import os
import re
import sys

import joblib
import numpy as np
from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS

# ═══════════════════════════════════════════════
# MODEL FILES
# ═══════════════════════════════════════════════

MODEL_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "models")
MODEL_FILES = {
    "url_model": os.path.join(MODEL_DIR, "url_model_v3.joblib"),
    "url_popularity": os.path.join(MODEL_DIR, "url_popularity.json"),
    "url_card": os.path.join(MODEL_DIR, "url_card.json"),
    "mail_model": os.path.join(MODEL_DIR, "mail_model_v3.joblib"),
    "mail_card": os.path.join(MODEL_DIR, "mail_card.json"),
}
MODEL_SOURCE = "real-data-v3"

# ═══════════════════════════════════════════════
# EXPLANATION TEXTS
# ═══════════════════════════════════════════════

NUMERIC_LABELS = {
    "url_length": "URL length",
    "host_length": "Host name length",
    "path_length": "Path length",
    "query_length": "Query length",
    "host_labels": "Labels in host name",
    "subdomain_labels": "Subdomain levels",
    "host_hyphens": "Hyphens in host name",
    "host_digits": "Digits in host name",
    "path_digits": "Digits in path/query",
    "is_ip_host": "IP address as host",
    "has_at_symbol": "Contains @ symbol",
    "double_slash_in_path": "Redirect pattern (//) in path",
    "num_params": "Query parameters",
    "has_port": "Explicit port",
    "punycode": "Punycode (xn--) host",
    "suspicious_tokens": "Phishing-related words",
    "brand_outside_domain": "Brand name outside the domain",
    "host_entropy": "Host name randomness",
    "path_depth": "Path depth",
    "executable_ext": "Executable/archive file",
    "php_or_html": "Ends in .php/.html/.asp",
    "digit_ratio": "Share of digits",
    "longest_token": "Longest word in URL",
    "tld_length": "Top-level domain length",
}

# A reason is shown when a feature is above its average in the training data and pushes the score
# towards phishing. Count-type reasons therefore state the actual value instead of words such as
# "deeply" or "many", which would overstate a value that is only above average.
REASON_TEXT = {
    "url_length": "URL length: {v} characters",
    "host_length": "Host name length: {v} characters",
    "path_length": "Path length: {v} characters",
    "query_length": "Query string length: {v} characters",
    "host_labels": "Host name has {v} parts",
    "subdomain_labels": "Subdomain levels before the registered domain: {v}",
    "host_hyphens": "Hyphens in the host name",
    "host_digits": "Digits in the host name: {v}",
    "path_digits": "Digits in the path or query: {v}",
    "is_ip_host": "Uses an IP address instead of a domain name",
    "has_at_symbol": "Contains an @ symbol (can hide the real destination)",
    "double_slash_in_path": "Redirect pattern (//) in the path",
    "num_params": "Query parameters: {v}",
    "has_port": "Uses an explicit port number",
    "punycode": "Internationalised (punycode) host name, possible look-alike",
    "suspicious_tokens": "Contains words common in phishing URLs",
    "brand_outside_domain": "A well-known brand name appears outside the real domain",
    "host_entropy": "Host name looks random",
    "path_depth": "Path depth: {v} level(s)",
    "executable_ext": "Points to an executable or archive file",
    "php_or_html": "Points directly to a .php/.html/.asp page",
    "digit_ratio": "Share of digits in the URL: {pct}",
    "longest_token": "Longest unbroken string in the URL: {v} characters",
    "tld_length": "Long public suffix (often a shared hosting platform such as *.amplifyapp.com)",
}


def _reason(feature: str, value) -> str:
    pct = f"{float(value) * 100:.0f}%" if feature == "digit_ratio" else ""
    return REASON_TEXT[feature].format(v=value, pct=pct)


# ═══════════════════════════════════════════════
# LOAD MODELS
# ═══════════════════════════════════════════════


def _register_model_modules():
    """The models were pickled with these modules imported at top level; make the same names resolvable."""
    from .cris_ml import reputation, textnorm, urlmodel, urlnorm

    for name, mod in (
        ("urlnorm", urlnorm),
        ("urlmodel", urlmodel),
        ("textnorm", textnorm),
        ("reputation", reputation),
    ):
        sys.modules.setdefault(name, mod)
    return urlnorm, textnorm


def load_models() -> dict:
    missing = [p for p in MODEL_FILES.values() if not os.path.exists(p)]
    if missing:
        raise FileNotFoundError(
            "CRIS model files are missing: "
            + ", ".join(os.path.basename(p) for p in missing)
            + f". They must be in {MODEL_DIR}."
        )
    urlnorm_mod, textnorm_mod = _register_model_modules()
    import tldextract

    with open(MODEL_FILES["url_card"], "r", encoding="utf-8") as f:
        url_card = json.load(f)
    with open(MODEL_FILES["mail_card"], "r", encoding="utf-8") as f:
        mail_card = json.load(f)
    with open(MODEL_FILES["url_popularity"], "r", encoding="utf-8") as f:
        popularity = json.load(f)
    return {
        "url": joblib.load(MODEL_FILES["url_model"]),
        "mail": joblib.load(MODEL_FILES["mail_model"]),
        "url_card": url_card,
        "mail_card": mail_card,
        "trusted_hosts": popularity["hosts"],
        "trusted_domains": popularity["domains"],
        "excluded_hosts": popularity.get("excluded_hosts", {}),
        "shorteners": set(popularity.get("shorteners", [])),
        # offline public-suffix list bundled with tldextract (no network access at start-up)
        "tld": tldextract.TLDExtract(
            suffix_list_urls=(), include_psl_private_domains=True, cache_dir=None
        ),
        "urlnorm": urlnorm_mod,
        "textnorm": textnorm_mod,
    }


V3 = load_models()
URL_THRESHOLD = float(V3["url_card"]["threshold"])
URL_DANGEROUS = float(V3["url_card"]["dangerous_from"])
MAIL_THRESHOLD = float(V3["mail_card"]["threshold"])
_url_vec, _url_lr = V3["url"]["vectorizer"], V3["url"]["model"]
_mail_word, _mail_char, _mail_lr = V3["mail"]["word"], V3["mail"]["char"], V3["mail"]["model"]
_blocks = _url_vec.blocks()
_coef = _url_lr.coef_[0]
_nb0, _nb1 = _blocks["numeric"]
_num_coef = _coef[_nb0:_nb1]
_num_importance = np.abs(_num_coef) / np.abs(_num_coef).sum() * 100
_rest_vocab_inv = {i: w for w, i in _url_vec.rest_vec_.vocabulary_.items()}
_mail_vocab_inv = {i: w for w, i in _mail_word.vocabulary_.items()}
_n_word = len(_mail_word.vocabulary_)

# Phishing-related URL words used by the model (shown on the Threat Insights page)
SUSPICIOUS_KEYWORDS = sorted(V3["urlnorm"].SUSPICIOUS_TOKENS)
print("[OK] Loaded CRIS v3.1 models from app/models")


# ═══════════════════════════════════════════════
# URL PREDICTION
# ═══════════════════════════════════════════════


def _display_score(p: float) -> int:
    """Monotone mapping of the phishing probability onto the 0-100 risk scale used by the interface:
    below the decision threshold -> 0-30 (Safe), threshold..'Dangerous' cut-off -> 31-60
    (Suspicious), above -> 61-100 (Dangerous)."""
    t, d = URL_THRESHOLD, URL_DANGEROUS
    if p < t:
        return int(round(30 * p / t))
    if p < d:
        return int(round(31 + 29 * (p - t) / max(d - t, 1e-9)))
    return int(round(61 + 39 * (p - d) / max(1 - d, 1e-9)))


def _trust(host: str, registrable: str):
    """(trusted, rank, level): exact host in the popular-host list, else registrable domain in the
    popular-domain list."""
    keys = [host, host[4:]] if host.startswith("www.") else [host, "www." + host]
    ranks = [V3["trusted_hosts"][k] for k in keys if k in V3["trusted_hosts"]]
    if ranks:
        return True, min(ranks), "host"
    if registrable in V3["trusted_domains"]:
        return True, V3["trusted_domains"][registrable], "domain"
    return False, None, None


def predict_url(url: str) -> dict:
    un = V3["urlnorm"]
    host, rest, _, _ = un.split_url(url)
    ext = V3["tld"](host)
    registrable = ext.top_domain_under_public_suffix or host
    record = (url, registrable, ext.suffix)
    X = _url_vec.transform([record])
    p = float(_url_lr.predict_proba(X)[0, 1])
    trusted, rank, level = _trust(host, registrable)
    final_p = 0.0 if trusted else p
    redirect_note = None
    if trusted:
        # a trusted URL that carries another, non-trusted URL (e.g. ?continue=https://...) is
        # judged on that destination
        from .cris_ml.reputation import embedded_urls

        for e in embedded_urls(url):
            eh = un.split_url(e)[0]
            if eh == host:
                continue
            ee = V3["tld"](eh)
            ereg = ee.top_domain_under_public_suffix or eh
            if not _trust(eh, ereg)[0]:
                pe = float(_url_lr.predict_proba(_url_vec.transform([(e, ereg, ee.suffix)]))[0, 1])
                if pe > final_p:
                    final_p, redirect_note = pe, eh
    risk_score = _display_score(final_p)
    if final_p >= URL_DANGEROUS:
        status = "Dangerous"
    elif final_p >= URL_THRESHOLD:
        status = "Suspicious"
    else:
        status = "Safe"

    # explanation: per-feature contributions to the logistic-regression score
    contrib = X.multiply(_coef).tocsr()
    nums = un.url_features(url, registrable, ext.suffix, _url_vec._brands)
    num_contrib = contrib[:, _nb0:_nb1].toarray()[0]
    reasons = []
    if trusted:
        where = host if level == "host" else registrable
        reasons.append(
            f"Well-established site: {where} is ranked #{rank:,} in the Tranco list of "
            "most-visited sites"
        )
        if redirect_note:
            reasons.append(
                f"But it forwards to another site ({redirect_note}) that is not "
                "well-established; that destination was scored instead"
            )
        else:
            reasons.append(
                f"The URL-pattern model alone estimated {p * 100:.1f}% "
                "(not used for well-established sites)"
            )
    else:
        x_scaled = X[:, _nb0:_nb1].toarray()[0]
        order = np.argsort(-num_contrib)
        for j in order[:4]:
            # only features that are above average for this URL and push the score towards phishing
            if num_contrib[j] > 0.15 and x_scaled[j] > 0 and _num_coef[j] > 0:
                feature = un.NUMERIC_FEATURES[j]
                reasons.append(_reason(feature, nums[feature]))
        h0, h1 = _blocks["host"]
        r0, r1 = _blocks["rest"]
        host_sum = float(contrib[:, h0:h1].sum())
        row = contrib[:, r0:r1]
        words = sorted(
            ((row.data[k], _rest_vocab_inv[row.indices[k]]) for k in range(row.nnz)),
            reverse=True,
        )
        top_words = [w for v, w in words[:3] if v > 0.3]
        if host_sum > 0.5:
            reasons.append("Host name resembles host names seen in phishing URLs")
        elif host_sum < -0.5 and final_p < URL_THRESHOLD:
            reasons.append("Host name resembles host names of legitimate sites")
        if top_words:
            reasons.append("Path/query words common in phishing URLs: " + ", ".join(top_words))
        if status == "Safe":
            reasons = ["No strong phishing indicators in the URL"] + [
                r for r in reasons if r.startswith("Host name resembles host names of legitimate")
            ]
        keys = [host, host[4:]] if host.startswith("www.") else [host, "www." + host]
        excluded = [V3["excluded_hosts"][k] for k in keys if k in V3["excluded_hosts"]]
        if any(k in V3["shorteners"] for k in keys) or registrable in V3["shorteners"]:
            reasons.append(
                f"{host} is a link shortener: the real destination is hidden, so it is never "
                "trusted automatically and the URL pattern decides"
            )
        elif excluded:
            reasons.append(
                f"{host} is a popular host (Tranco rank #{min(excluded):,}) but URLs on it "
                "appeared in phishing reports in the training data, so it is not trusted "
                "automatically and the URL pattern decides"
            )
        else:
            reasons.append(
                "Site is not on the list of well-established sites, so the score comes from "
                "the URL pattern alone"
            )

    order = np.argsort(-_num_importance)[:12]
    breakdown = [
        {
            "name": NUMERIC_LABELS[un.NUMERIC_FEATURES[j]],
            "value": nums[un.NUMERIC_FEATURES[j]],
            "importance": round(float(_num_importance[j]), 1),
        }
        for j in order
    ]
    ml_pred = int(p >= URL_THRESHOLD)
    return {
        "risk_score": risk_score,
        "status": status,
        "reasons": reasons,
        "features": breakdown,
        "ml_prediction": "Phishing" if ml_pred == 1 else "Legitimate",
        "ml_confidence": round((p if ml_pred else 1 - p) * 100, 1),
        "phishing_probability": round(p * 100, 1),
        "trusted_site": bool(trusted and redirect_note is None),
        "popularity_rank": rank,
        "model_source": MODEL_SOURCE,
    }


# ═══════════════════════════════════════════════
# MESSAGE PREDICTION
# ═══════════════════════════════════════════════


def _mail_proba(text: str):
    from scipy import sparse

    W = _mail_word.transform([text])
    X = sparse.hstack([W, _mail_char.transform([text])]).tocsr()
    return float(_mail_lr.predict_proba(X)[0, 1]), W


def predict_mail(message: str) -> dict:
    text = V3["textnorm"].clean_message_text(message)
    spam_p, W = _mail_proba(text)
    coef = _mail_lr.coef_[0][:_n_word]
    contrib = sorted(
        ((W.data[k] * coef[W.indices[k]], _mail_vocab_inv[W.indices[k]]) for k in range(W.nnz)),
        reverse=True,
    )
    # words are listed only when the message is at least moderately suspicious; terms made only of
    # stop words are skipped
    contrib = [(v, w) for v, w in contrib if not all(t in ENGLISH_STOP_WORDS for t in w.split())]
    found_alert = [w for v, w in contrib[:8] if v > 0.05] if spam_p >= 0.3 else []
    pred = int(spam_p >= MAIL_THRESHOLD)
    label = "Spam / Phishing" if pred == 1 else "Legitimate"
    confidence = round((spam_p if pred else 1 - spam_p) * 100, 1)
    reasons = []
    if found_alert:
        reasons.append(f"Words that raised the spam/phishing score: {', '.join(found_alert[:8])}")
    if pred == 1:
        reasons.append(
            "Wording is closer to spam/phishing messages than to legitimate ones in the training data"
        )
        if spam_p > 0.9:
            reasons.append("Very high spam/phishing probability")
    else:
        reasons.append("Wording is closer to legitimate messages in the training data")
    # two simple observations shown to the user; they do not change the model's verdict
    if message.count("!") > 2:
        reasons.append("Excessive use of exclamation marks")
    if any(w in message.lower() for w in ["click here", "act now", "limited time"]):
        reasons.append("Contains urgency cues commonly used in phishing")
    return {
        "prediction": label,
        "confidence": confidence,
        "spam_probability": round(spam_p * 100, 1),
        "suspicious_words": found_alert,
        "reasons": reasons,
        "is_spam": bool(pred == 1),
        "model_source": MODEL_SOURCE,
    }


# ═══════════════════════════════════════════════
# INPUT VALIDATION (shared by the pages and the JSON API)
# ═══════════════════════════════════════════════

MAX_URL_LENGTH = 2048
MAX_MESSAGE_LENGTH = 100_000
_HOST_RE = re.compile(r"^[^\s/?#@]+$")


def validate_url_input(url) -> str:
    """Return an error message for input that is not a web address, or an empty string.

    A missing scheme is allowed (e.g. 'example.com/login'); other schemes such as javascript: or
    ftp: are rejected, as are inputs without a host name.
    """
    if not isinstance(url, str) or not url.strip():
        return "Please enter a URL."
    url = url.strip()
    if len(url) > MAX_URL_LENGTH:
        return f"The URL is longer than {MAX_URL_LENGTH} characters."
    if any(c.isspace() for c in url):
        return "A URL cannot contain spaces."
    scheme = re.match(r"^([a-zA-Z][a-zA-Z0-9+.-]*):", url)
    if scheme and not url.lower().startswith(("http://", "https://")):
        # 'host:port/path' has a scheme-like prefix; anything else (javascript:, ftp:, ...) is rejected
        if not re.match(r"^[^:/]+:\d+(/|$)", url):
            return "Only http and https web addresses can be analysed."
    host = V3["urlnorm"].split_url(url)[0]
    if not host or not _HOST_RE.match(host):
        return "This does not look like a web address (no valid host name)."
    if "." not in host and host != "localhost" and not host.startswith("["):
        return "This does not look like a web address (no valid host name)."
    return ""


def validate_message_input(message) -> str:
    if not isinstance(message, str) or not message.strip():
        return "Please enter a message."
    if len(message) > MAX_MESSAGE_LENGTH:
        return f"The message is longer than {MAX_MESSAGE_LENGTH:,} characters."
    return ""
