import os
import sys

import pytest

PROJECT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if PROJECT_DIR not in sys.path:
    sys.path.insert(0, PROJECT_DIR)

from app import ACTIVITY_LOG, app  # type: ignore[attr-defined] # noqa: E402
from app.intercept import validate_target  # noqa: E402


@pytest.fixture()
def client():
    app.config["TESTING"] = True
    with app.test_client() as test_client:
        yield test_client


def test_health(client):
    response = client.get("/intercept/health")
    assert response.status_code == 200
    assert response.get_json() == {"status": "ok", "measure": False}


@pytest.mark.parametrize(
    "target",
    ["", "javascript:alert(1)", "ftp://example.com", "https://", "https://" + "a" * 3000 + ".com"],
)
def test_invalid_targets_are_rejected(target):
    assert validate_target(target) != ""


def test_valid_target_accepted():
    assert validate_target("https://example.com/path?q=1") == ""


def test_intercept_renders_analysis(client):
    response = client.get("/intercept", query_string={"target": "https://example.com/login"})
    assert response.status_code == 200
    body = response.get_data(as_text=True)
    assert "https://example.com/login" in body
    assert "continueBtn" in body


def test_intercept_rejects_bad_scheme(client):
    response = client.get("/intercept", query_string={"target": "javascript:alert(1)"})
    assert response.status_code == 400
    assert "continueBtn" not in response.get_data(as_text=True)


def test_intercept_logs_activity(client):
    before = len(ACTIVITY_LOG)
    client.get("/intercept", query_string={"target": "https://example.com/logged"})
    assert len(ACTIVITY_LOG) == before + 1
    assert ACTIVITY_LOG[0]["input"] == "https://example.com/logged"


def test_existing_routes_still_work(client):
    for route in ["/", "/url", "/mail", "/history"]:
        assert client.get(route).status_code == 200
    response = client.post("/predict-url", json={"url": "https://example.com"})
    assert response.status_code == 200
    assert "risk_score" in response.get_json()


def test_measurement_mode_off_by_default(client):
    assert client.post("/intercept/measure", json={"id": "x", "t_shown_ms": 1}).status_code == 404
    body = client.get("/intercept", query_string={"target": "https://example.org/"}).get_data(
        as_text=True
    )
    assert 'data-measure-id=""' in body


def test_measurement_mode_logs_times(client, tmp_path, monkeypatch):
    import json

    from app import intercept

    log = tmp_path / "m.jsonl"
    monkeypatch.setattr(intercept, "MEASURE_LOG", str(log))
    assert client.get("/intercept/health").get_json()["measure"] is True
    r = client.get(
        "/intercept", query_string={"target": "https://example.org/a", "t_click": "1700000000000.5"}
    )
    assert r.status_code == 200
    first = json.loads(log.read_text().splitlines()[0])
    assert first["event"] == "intercept" and first["t_click_ms"] == 1700000000000.5
    assert first["t_launch_ms"] is None and first["server_ms"] >= 0
    assert f'data-measure-id="{first["id"]}"' in r.get_data(as_text=True)
    ok = client.post("/intercept/measure", json={"id": first["id"], "t_shown_ms": 1700000000100})
    assert ok.status_code == 200
    assert json.loads(log.read_text().splitlines()[1])["event"] == "shown"
    assert client.post("/intercept/measure", json={"id": "x"}).status_code == 400


def test_continue_opens_the_wrapper_link_when_given(client):
    wrapper = "https://www.google.com/url?q=https://example.org/x"
    r = client.get("/intercept", query_string={"target": "https://example.org/x", "open": wrapper})
    body = r.get_data(as_text=True)
    assert 'data-target="https://www.google.com/url?q=https://example.org/x"' in body
    assert "goes through www.google.com first" in body


def test_invalid_open_url_falls_back_to_target(client):
    r = client.get(
        "/intercept",
        query_string={"target": "https://example.org/x", "open": "javascript:alert(1)"},
    )
    body = r.get_data(as_text=True)
    assert 'data-target="https://example.org/x"' in body
    assert "javascript:" not in body
