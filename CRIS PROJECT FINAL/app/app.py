"""CRIS web application (Flask): pages, JSON API, PDF reports and the interception blueprint.

Start from the project folder with:  python -m app   (or: python -m app.app)
"""

import itertools
import os
import re
from datetime import datetime

from flask import Flask, jsonify, render_template, request, send_from_directory

from .intercept import intercept_bp
from .model import (
    SUSPICIOUS_KEYWORDS,
    predict_mail,
    predict_url,
    validate_message_input,
    validate_url_input,
)
from .report_generator import REPORTS_DIR, generate_mail_report, generate_url_report

app = Flask(__name__)
app.register_blueprint(intercept_bp)

# ═══════════════════════════════════════════════
# ACTIVITY VAULT (in memory; cleared when the application restarts)
# ═══════════════════════════════════════════════

ACTIVITY_LOG: list[dict] = []
MAX_HISTORY = 50
_activity_ids = itertools.count(1)


def add_activity(scan_type: str, input_text: str, result: dict):
    entry = {
        "id": next(_activity_ids),
        "type": scan_type,
        "input": input_text[:120],
        "status": result.get("status", result.get("prediction", "—")),
        "score": result.get("risk_score", result.get("spam_probability", "—")),
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    ACTIVITY_LOG.insert(0, entry)
    if len(ACTIVITY_LOG) > MAX_HISTORY:
        ACTIVITY_LOG.pop()


def _json_body() -> dict:
    """Request body as a dict; malformed or non-object JSON gives an empty dict."""
    body = request.get_json(silent=True)
    return body if isinstance(body, dict) else {}


# ═══════════════════════════════════════════════
# PAGE ROUTES
# ═══════════════════════════════════════════════


@app.route("/")
def control_center():
    stats = {
        "total_scans": len(ACTIVITY_LOG),
        "url_scans": sum(1 for a in ACTIVITY_LOG if a["type"] == "URL"),
        "mail_scans": sum(1 for a in ACTIVITY_LOG if a["type"] == "Email"),
        "threats_found": sum(
            1 for a in ACTIVITY_LOG if a["status"] in ["Dangerous", "Spam / Phishing"]
        ),
        "recent": ACTIVITY_LOG[:5],
    }
    return render_template("control_center.html", stats=stats)


@app.route("/url")
def url_inspector():
    return render_template("url_inspector.html")


@app.route("/url/result")
def url_result():
    url = request.args.get("url", "").strip()
    error = validate_url_input(url)
    if error:
        return render_template("url_inspector.html", error=error, value=url), 400
    data = predict_url(url)
    add_activity("URL", url, data)
    return render_template("url_result.html", url=url, data=data)


@app.route("/mail")
def mail_analyzer():
    return render_template("mail_analyzer.html")


@app.route("/mail/result", methods=["GET", "POST"])
def mail_result():
    # POST is used by the form so that long messages are not limited by the URL length
    msg = request.values.get("message", "")
    error = validate_message_input(msg)
    if error:
        return render_template("mail_analyzer.html", error=error, value=msg), 400
    data = predict_mail(msg)
    add_activity("Email", msg, data)
    return render_template("mail_result.html", message=msg, data=data)


@app.route("/insights")
def insights():
    kw_freq: dict[str, int] = {}
    for entry in ACTIVITY_LOG:
        if entry["type"] == "URL":
            tokens = set(re.split(r"[^a-z0-9]+", entry["input"].lower()))
            for kw in SUSPICIOUS_KEYWORDS:
                if kw in tokens:
                    kw_freq[kw] = kw_freq.get(kw, 0) + 1

    risk_dist = {"Safe": 0, "Suspicious": 0, "Dangerous": 0}
    mail_dist = {"Legitimate": 0, "Spam / Phishing": 0}
    for entry in ACTIVITY_LOG:
        status = entry.get("status", "")
        if status in risk_dist:
            risk_dist[status] += 1
        if status in mail_dist:
            mail_dist[status] += 1

    return render_template(
        "insights.html",
        kw_freq=kw_freq,
        risk_dist=risk_dist,
        mail_dist=mail_dist,
        total=len(ACTIVITY_LOG),
    )


@app.route("/reports")
def reports():
    report_files = []
    if os.path.exists(REPORTS_DIR):
        for f in sorted(os.listdir(REPORTS_DIR), reverse=True):
            if f.endswith(".pdf"):
                stat = os.stat(os.path.join(REPORTS_DIR, f))
                report_files.append(
                    {
                        "name": f,
                        "size": f"{stat.st_size / 1024:.1f} KB",
                        "date": datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M"),
                    }
                )
    return render_template("reports.html", reports=report_files)


@app.route("/history")
def history():
    return render_template("history.html", activities=ACTIVITY_LOG, max_history=MAX_HISTORY)


@app.route("/settings")
def settings():
    return render_template("settings.html")


@app.route("/about")
def about():
    return render_template("about.html")


# ═══════════════════════════════════════════════
# API ENDPOINTS
# ═══════════════════════════════════════════════


@app.route("/predict-url", methods=["POST"])
def api_predict_url():
    url = _json_body().get("url", "")
    error = validate_url_input(url)
    if error:
        return jsonify({"error": error}), 400
    url = url.strip()
    data = predict_url(url)
    add_activity("URL", url, data)
    return jsonify(data)


@app.route("/predict-mail", methods=["POST"])
def api_predict_mail():
    msg = _json_body().get("message", "")
    error = validate_message_input(msg)
    if error:
        return jsonify({"error": error}), 400
    data = predict_mail(msg)
    add_activity("Email", msg, data)
    return jsonify(data)


@app.route("/generate-report", methods=["POST"])
def api_generate_report():
    """Create a PDF report. The analysis is recomputed on the server, so the report always shows
    the model's own result for the given URL or message."""
    body = _json_body()
    rtype = body.get("type", "url")

    if rtype == "url":
        url = body.get("url", "")
        error = validate_url_input(url)
        if error:
            return jsonify({"error": error}), 400
        url = url.strip()
        filename = generate_url_report(url, predict_url(url))
    elif rtype == "mail":
        message = body.get("message", "")
        error = validate_message_input(message)
        if error:
            return jsonify({"error": error}), 400
        filename = generate_mail_report(message, predict_mail(message))
    else:
        return jsonify({"error": "Invalid report type"}), 400

    return jsonify({"filename": filename, "download_url": f"/download-report/{filename}"})


@app.route("/download-report/<filename>")
def download_report(filename):
    return send_from_directory(REPORTS_DIR, filename, as_attachment=True)


@app.route("/clear-history", methods=["POST"])
def clear_history():
    ACTIVITY_LOG.clear()
    return jsonify({"success": True})


def run_server() -> None:
    """Start the development server on http://127.0.0.1:5000 (the address the extension and the
    Windows launcher use). Debug mode (auto-reload, interactive debugger) only when CRIS_DEBUG=1."""
    debug = os.environ.get("CRIS_DEBUG") == "1"
    app.run(host="127.0.0.1", port=5000, debug=debug)


if __name__ == "__main__":
    # "python -m app.app" runs this file as __main__, a second copy of the module. Start the server
    # from the package's copy instead, so that pages and the interception blueprint share one
    # activity log (otherwise intercepted links would not appear in History).
    from app.app import run_server as _run_server

    _run_server()
