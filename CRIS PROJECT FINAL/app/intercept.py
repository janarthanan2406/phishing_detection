"""Interception layer for the browser extension and Windows launcher.

Kept separate from the analyzer: this blueprint only validates an intercepted URL,
delegates to the existing ``predict_url`` model code, renders an interstitial,
and provides a focus restore endpoint for desktop applications.
"""

import json
import os
import sys
import threading
import time
import uuid
from urllib.parse import urlparse

from flask import Blueprint, jsonify, render_template, request

from .model import predict_url

MAX_URL_LENGTH = 2048
ALLOWED_SCHEMES = ("http", "https")

intercept_bp = Blueprint("intercept", __name__)

# Measurement mode (Phase 2 evaluation): off unless CRIS_MEASURE_LOG names a file. Each intercepted
# link then adds JSON lines with wall-clock times in milliseconds; nothing else changes for the user.
MEASURE_LOG = os.environ.get("CRIS_MEASURE_LOG", "")
_measure_lock = threading.Lock()


def _measure(event: dict) -> None:
    if not MEASURE_LOG:
        return
    with _measure_lock, open(MEASURE_LOG, "a", encoding="utf-8") as f:
        f.write(json.dumps(event) + "\n")


def _float_arg(name: str):
    try:
        return float(request.args.get(name, ""))
    except ValueError:
        return None


def validate_target(target: str) -> str:
    """Return an error message for an unusable target URL, or an empty string."""
    if not target:
        return "No URL was supplied for analysis."
    if len(target) > MAX_URL_LENGTH:
        return f"URL exceeds the {MAX_URL_LENGTH} character limit."
    parsed = urlparse(target)
    if parsed.scheme.lower() not in ALLOWED_SCHEMES:
        return "Only http and https URLs can be analysed."
    if not parsed.netloc:
        return "URL is missing a hostname."
    return ""


@intercept_bp.route("/intercept")
def intercept():
    target = request.args.get("target", "").strip()
    source = request.args.get("source", "browser").strip()
    caller_hwnd = request.args.get("caller_hwnd", "0").strip()
    # The link that Continue opens: the original wrapper link when the extension unwrapped it
    # (e.g. google.com/url?q=...), otherwise the checked URL itself.
    open_url = request.args.get("open", "").strip()
    if not open_url or validate_target(open_url):
        open_url = target

    error = validate_target(target)
    if error:
        return (
            render_template(
                "intercept.html",
                url=target,
                data=None,
                error=error,
                source=source,
                caller_hwnd=caller_hwnd,
            ),
            400,
        )

    t_request = time.time() * 1000
    data = predict_url(target)
    server_ms = time.time() * 1000 - t_request
    measure_id = ""
    if MEASURE_LOG:
        measure_id = uuid.uuid4().hex[:12]
        _measure(
            {
                "event": "intercept",
                "id": measure_id,
                "source": source,
                "target": target,
                "status": data["status"],
                "t_click_ms": _float_arg("t_click"),
                "t_launch_ms": _float_arg("t_launch"),
                "t_request_ms": t_request,
                "server_ms": round(server_ms, 3),
            }
        )

    from .app import add_activity

    add_activity("URL", target, data)

    return render_template(
        "intercept.html",
        url=target,
        data=data,
        error=None,
        source=source,
        caller_hwnd=caller_hwnd,
        measure_id=measure_id,
        open_url=open_url,
    )


@intercept_bp.route("/intercept/measure", methods=["POST"])
def measure():
    """Measurement mode only: the check page reports when its verdict was first painted."""
    if not MEASURE_LOG:
        return jsonify({"error": "measurement mode is off"}), 404
    body = request.get_json(silent=True) or {}
    try:
        event = {
            "event": "shown",
            "id": str(body["id"])[:32],
            "t_shown_ms": float(body["t_shown_ms"]),
            "t_nav_start_ms": float(body.get("t_nav_start_ms") or 0) or None,
        }
    except (KeyError, TypeError, ValueError):
        return jsonify({"error": "bad measurement"}), 400
    _measure(event)
    return jsonify({"status": "ok"})


@intercept_bp.route("/intercept/leave", methods=["POST"])
def leave():
    """Restore focus to the calling desktop window if a valid caller_hwnd was provided."""
    body = request.get_json(silent=True) or {}
    raw_hwnd = body.get("caller_hwnd", 0)

    try:
        hwnd = int(raw_hwnd)
    except (TypeError, ValueError):
        hwnd = 0

    focused = False
    if hwnd > 0 and sys.platform == "win32":
        try:
            import ctypes

            user32 = ctypes.windll.user32
            if user32.IsWindow(hwnd):
                user32.ShowWindow(hwnd, 9)  # SW_RESTORE = 9
                user32.SetForegroundWindow(hwnd)
                focused = True
        except Exception:
            pass

    return jsonify({"status": "ok", "focused": focused})


@intercept_bp.route("/intercept/health")
def health():
    return jsonify({"status": "ok", "measure": bool(MEASURE_LOG)})
