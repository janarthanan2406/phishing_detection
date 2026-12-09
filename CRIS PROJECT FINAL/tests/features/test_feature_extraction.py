"""Unit tests for URL and message feature extraction (app/cris_ml/urlnorm.py, app/cris_ml/textnorm.py)."""
import os
import sys

import pytest

PROJECT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if PROJECT_DIR not in sys.path:
    sys.path.insert(0, PROJECT_DIR)

from app.cris_ml.textnorm import MAX_CHARS, char_prep, clean_message_text  # noqa: E402
from app.cris_ml.urlnorm import NUMERIC_FEATURES, normalise, split_url, url_features  # noqa: E402


@pytest.mark.parametrize(
    "url, host, rest",
    [
        ("https://www.Example.com/", "example.com", ""),
        ("http://www2.example.com/a/b?x=1", "example.com", "/a/b?x=1"),
        ("example.com/login", "example.com", "/login"),
        ("https://user:pw@shop.example.co.uk:8443/p", "shop.example.co.uk", "/p"),
    ],
)
def test_split_url_removes_scheme_www_userinfo_and_port(url, host, rest):
    h, r, _, _ = split_url(url)
    assert (h, r) == (host, rest)


def test_split_url_reports_at_symbol_and_port():
    _, _, has_at, has_port = split_url("http://user@evil.test:8080/x")
    assert has_at and has_port
    _, _, has_at, has_port = split_url("https://good.test/x")
    assert not has_at and not has_port


def test_normalise_ignores_scheme_and_www():
    assert normalise("HTTPS://WWW.Example.com/Path") == normalise("http://example.com/Path") == "example.com/path"


def test_feature_vector_has_all_24_features():
    f = url_features("https://a.example.com/x", "example.com", "com")
    assert len(NUMERIC_FEATURES) == 24
    assert set(f) == set(NUMERIC_FEATURES)


def test_lengths_counts_and_depth():
    f = url_features("https://login.secure-pay1.example.com/a/b/c.php?x=1&y=2", "example.com", "com")
    assert f["host_length"] == len("login.secure-pay1.example.com")
    assert f["path_length"] == len("/a/b/c.php")
    assert f["query_length"] == len("x=1&y=2")
    assert f["host_labels"] == 4
    assert f["subdomain_labels"] == 2
    assert f["host_hyphens"] == 1
    assert f["host_digits"] == 1
    assert f["num_params"] == 2
    assert f["path_depth"] == 3
    assert f["php_or_html"] == 1
    assert f["tld_length"] == 3


def test_suspicious_tokens_are_whole_words():
    f = url_features("https://example.com/login/verify-account", "example.com", "com")
    assert f["suspicious_tokens"] == 3
    # 'paypal' contains 'pay' but is not the whole token 'pay'
    f = url_features("https://example.com/paypalish", "example.com", "com")
    assert f["suspicious_tokens"] == 0


def test_flags_ip_punycode_executable_double_slash():
    assert url_features("http://192.168.1.10/x", "192.168.1.10", "")["is_ip_host"] == 1
    assert url_features("http://xn--pple-43d.com/", "xn--pple-43d.com", "com")["punycode"] == 1
    assert url_features("http://example.com/setup.exe", "example.com", "com")["executable_ext"] == 1
    assert url_features("http://example.com/a//b", "example.com", "com")["double_slash_in_path"] == 1


def test_brand_outside_registrable_domain():
    brands = frozenset({"paypal"})
    assert url_features("https://paypal.secure-login.test/", "secure-login.test", "test", brands)["brand_outside_domain"] == 1
    assert url_features("https://www.paypal.com/signin", "paypal.com", "com", brands)["brand_outside_domain"] == 0


def test_entropy_and_digit_ratio_ranges():
    f = url_features("https://a1b2c3.test/", "a1b2c3.test", "test")
    assert f["host_entropy"] > 0
    assert 0 < f["digit_ratio"] < 1
    assert url_features("https://aaaa.test/", "aaaa.test", "test")["digit_ratio"] == 0


def test_clean_message_text_removes_urls_emails_and_truncates():
    t = clean_message_text("Hi� visit https://evil.test/x or www.evil.test now, mail a.b@evil.test   please")
    assert "evil" not in t and "@" not in t and "�" not in t
    assert t == "Hi visit or now, mail please"
    assert len(clean_message_text("x " * (MAX_CHARS * 2))) <= MAX_CHARS


def test_char_prep_lowercases_and_limits_to_2000_chars():
    s = char_prep("AbC" * 1000)
    assert s == s.lower() and len(s) == 2000
