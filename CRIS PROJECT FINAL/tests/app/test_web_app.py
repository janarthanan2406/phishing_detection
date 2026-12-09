"""Pages, JSON API, input validation and PDF reports of the CRIS web application."""

import os
import sys

import pytest

PROJECT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if PROJECT_DIR not in sys.path:
    sys.path.insert(0, PROJECT_DIR)

from app import ACTIVITY_LOG, app  # type: ignore[attr-defined] # noqa: E402
from app.model import validate_url_input  # noqa: E402
from app.report_generator import REPORTS_DIR  # noqa: E402


@pytest.fixture()
def client():
    app.config["TESTING"] = True
    with app.test_client() as test_client:
        yield test_client


@pytest.mark.parametrize(
    "route", ["/", "/url", "/mail", "/insights", "/reports", "/history", "/settings", "/about"]
)
def test_pages_render(client, route):
    assert client.get(route).status_code == 200


def test_about_page_describes_current_models(client):
    body = client.get("/about").get_data(as_text=True)
    assert "Random Forest" not in body
    assert "60% rule-based" not in body
    assert "Logistic Regression" in body


@pytest.mark.parametrize(
    "url",
    [
        "https://www.example.com/login",
        "example.com",
        "http://192.168.1.10:8080/a",
        "localhost:5000/x",
    ],
)
def test_valid_urls_accepted(url):
    assert validate_url_input(url) == ""


@pytest.mark.parametrize(
    "url", ["", "   ", "javascript:alert(1)", "ftp://example.com/file", "a", "not a url", 123, None]
)
def test_invalid_urls_rejected(url):
    assert validate_url_input(url) != ""


def test_url_result_page_and_invalid_input(client):
    ok = client.get("/url/result", query_string={"url": "https://bit.ly/3abc"})
    assert ok.status_code == 200
    assert "Risk Score" in ok.get_data(as_text=True)
    bad = client.get("/url/result", query_string={"url": "   "})
    assert bad.status_code == 400
    assert "Please enter a URL." in bad.get_data(as_text=True)


def test_mail_result_get_and_post(client):
    assert (
        client.get("/mail/result", query_string={"message": "Hello, see you at 5"}).status_code
        == 200
    )
    resp = client.post("/mail/result", data={"message": "Congratulations! You won. Click here!"})
    assert resp.status_code == 200
    assert "Spam / Phishing" in resp.get_data(as_text=True)
    assert client.post("/mail/result", data={"message": "  "}).status_code == 400


@pytest.mark.parametrize("path", ["/predict-url", "/predict-mail", "/generate-report"])
@pytest.mark.parametrize("body", [["a list"], {"url": 123, "message": 123}, {}])
def test_api_rejects_malformed_requests(client, path, body):
    assert client.post(path, json=body).status_code == 400


def test_api_rejects_non_json(client):
    assert client.post("/predict-url", data="x", content_type="text/plain").status_code == 400


def test_predict_url_and_mail_api(client):
    url = client.post("/predict-url", json={"url": "http://paypal.com.secure-login.xyz/signin"})
    assert url.status_code == 200
    assert url.get_json()["status"] == "Dangerous"
    mail = client.post("/predict-mail", json={"message": "Hi, are we still meeting at 5?"})
    assert mail.status_code == 200
    assert mail.get_json()["prediction"] == "Legitimate"


def test_reason_texts_state_values_instead_of_overstating(client):
    data = client.post("/predict-url", json={"url": "https://bit.ly/3abc"}).get_json()
    assert not any("Deeply nested" in r for r in data["reasons"])
    assert any("link shortener" in r for r in data["reasons"])


def test_reports_handle_special_characters_and_unique_names(client):
    names = set()
    for msg in ["Let's meet at 5 & bring <docs>", "Win <b>now</b> & <unclosed"]:
        r = client.post("/generate-report", json={"type": "mail", "message": msg})
        assert r.status_code == 200
        names.add(r.get_json()["filename"])
    r = client.post("/generate-report", json={"type": "url", "url": "https://x.com/a?b=1&c=<2>"})
    assert r.status_code == 200
    names.add(r.get_json()["filename"])
    assert len(names) == 3
    for name in names:
        path = os.path.join(REPORTS_DIR, name)
        assert os.path.getsize(path) > 1000
        assert client.get(f"/download-report/{name}").status_code == 200
        os.remove(path)


def test_report_download_cannot_leave_reports_folder(client):
    assert client.get("/download-report/../model.py").status_code == 404


def test_history_keeps_unique_ids_and_clear(client):
    for _ in range(3):
        client.post("/predict-url", json={"url": "example.org"})
    ids = [a["id"] for a in ACTIVITY_LOG]
    assert len(ids) == len(set(ids))
    assert client.post("/clear-history").get_json() == {"success": True}
    assert ACTIVITY_LOG == []
