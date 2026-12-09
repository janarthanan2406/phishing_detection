"""Shared helpers for the Phase 2 measurement scripts: start/stop CRIS in measurement mode, read its log."""
import json
import os
import socket
import subprocess
import sys
import time
from urllib.request import urlopen

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(HERE)
ANALYZER = "http://127.0.0.1:5000"


def port_open(port=5000):
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", port)) == 0


def health():
    try:
        with urlopen(f"{ANALYZER}/intercept/health", timeout=1) as r:
            return json.loads(r.read().decode())
    except Exception:
        return None


class Cris:
    """CRIS web application started as a child process in measurement mode."""

    def __init__(self, log_path, python=sys.executable):
        self.log, self.python, self.proc = log_path, python, None

    def start(self):
        if port_open():
            sys.exit("Port 5000 is in use: stop your running CRIS first (Ctrl+C in its window).")
        env = dict(os.environ, CRIS_MEASURE_LOG=self.log)
        env.pop("CRIS_DEBUG", None)
        self.proc = subprocess.Popen(
            [self.python, "-m", "app"],
            cwd=PROJECT,
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        for _ in range(300):
            h = health()
            if h and h.get("measure"):
                return
            time.sleep(0.1)
        sys.exit("CRIS did not start (run: python -m app  in the project folder to see the error)")

    def stop(self):
        if self.proc:
            self.proc.terminate()
            self.proc.wait(10)
            self.proc = None
        while port_open():
            time.sleep(0.1)

    def events(self):
        if not os.path.exists(self.log):
            return []
        return [json.loads(l) for l in open(self.log, encoding="utf-8") if l.strip()]

    def wait_for(self, target, after_index=0, timeout=20.0, need_shown=True):
        """Wait until CRIS checked `target` (and the check page was painted). Returns (intercept, shown)."""
        t_end = time.time() + timeout
        while time.time() < t_end:
            ev = self.events()[after_index:]
            hit = next((e for e in ev if e["event"] == "intercept" and e["target"] == target), None)
            if hit:
                shown = next(
                    (e for e in ev if e["event"] == "shown" and e["id"] == hit["id"]), None
                )
                if shown or not need_shown:
                    return hit, shown
            time.sleep(0.05)
        hit = next(
            (
                e
                for e in self.events()[after_index:]
                if e["event"] == "intercept" and e["target"] == target
            ),
            None,
        )
        return hit, None
