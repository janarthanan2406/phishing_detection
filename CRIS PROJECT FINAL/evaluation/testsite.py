"""Small local test site for the Phase 2 interception experiments (RQ2, RQ3).

One server on 127.0.0.1:8800 answers for several host names (a.test, www.a.test, b.test, c.test,
wrap.test, ...; and www.google.com, standing in for a known link wrapper); the test browser maps
these names to 127.0.0.1 (see rq2_rq3_extension.py), so links between these
hosts are cross-site exactly as on the real web. Nothing here leaves the computer.
"""
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

PORT = 8800
B = f"http://b.test:{PORT}"

HOME = f"""<!doctype html><html><head><meta charset="utf-8"><title>CRIS test site</title></head><body>
<h1>CRIS interception test page</h1>
<p><a id="cross" href="{B}/landing">cross-site link</a></p>
<p><a id="same" href="/other">same-site link</a></p>
<p><a id="www" href="http://www.a.test:{PORT}/landing">www. variant of this site</a></p>
<p><a id="sub" href="http://shop.a.test:{PORT}/landing">other subdomain of this site</a></p>
<p><a id="blank" target="_blank" href="http://c.test:{PORT}/landing">cross-site link, new tab</a></p>
<p><a id="wrapped" href="http://www.google.com:{PORT}/url?q={B}/wrapped-dest">known wrapper link (google.com/url)</a></p>
<p><a id="unknown_wrapper" href="http://wrap.test:{PORT}/url?q={B}/wrapped-dest">unknown redirector with a URL parameter</a></p>
<p><a id="next_same" href="http://evil.test:{PORT}/login?next=http://a.test:{PORT}/">other site whose query points back to this site</a></p>
<p><a id="oauth" href="http://login.test:{PORT}/auth?client_id=x&amp;redirect_uri=http://c.test:{PORT}/cb">sign-in link with redirect_uri</a></p>
<p><a id="redir" href="{B}/redirect?to=http://c.test:{PORT}/final">redirect link with the destination in its query</a></p>
<p><a id="go" href="{B}/go/abc">opaque redirect link (like a link shortener)</a></p>
<p><button id="jsnav" onclick="location.href='{B}/jsnav'">button that navigates by script</button></p>
<p><button id="winopen" onclick="window.open('{B}/winopen')">button that calls window.open</button></p>
<form id="form" action="{B}/form" method="get"><input name="q" value="x"><button id="formbtn">submit form</button></form>
</body></html>"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _send(self, code, body="", headers=()):
        data = body.encode()
        self.send_response(code)
        for k, v in headers:
            self.send_header(k, v)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(data)
        except ConnectionError:  # the browser cancelled the request (e.g. CRIS took over the tab)
            pass

    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        host = (self.headers.get("Host") or "").split(":")[0]
        if u.path == "/" and host in ("a.test", "www.a.test"):
            return self._send(200, HOME)
        if (
            u.path == "/" and host == "www.google.com"
        ):  # stands in for a results page with wrapped links
            return self._send(
                200,
                f"<!doctype html><title>wrapper home</title><p><a id='wrapped_same' "
                f"href='/url?q={B}/wrapped-same-dest'>wrapped link on the wrapper's own host</a></p>",
            )
        if u.path == "/auto":  # navigates away by itself, without any click
            return self._send(
                200, f"<script>setTimeout(()=>location.href='{B}/auto-dest',300)</script>auto"
            )
        if u.path.startswith("/go/"):
            return self._send(302, "", [("Location", f"http://c.test:{PORT}/final")])
        if u.path in ("/url", "/redirect"):
            dest = (q.get("q") or q.get("to") or [""])[0]
            return self._send(302, "", [("Location", dest)])
        return self._send(
            200, f"<!doctype html><title>{host}{u.path}</title><p id='landed'>{host}{u.path}</p>"
        )


def start(port: int = PORT) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


if __name__ == "__main__":
    start()
    print(f"Test site on http://a.test:{PORT}/ (map *.test to 127.0.0.1). Ctrl+C to stop.")
    threading.Event().wait()
