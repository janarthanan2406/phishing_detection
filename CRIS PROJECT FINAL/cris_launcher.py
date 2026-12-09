"""CRIS Windows URL Interception Launcher.

Routes HTTP/HTTPS URLs through CRIS when the CRIS Flask application is
running. If CRIS is not running, the original URL is opened normally.
"""

import json
import os
import subprocess
import sys
import time
import urllib.parse
import urllib.request

DEFAULT_FLASK_ORIGIN = "http://127.0.0.1:5000"
CONFIG_FILE_NAME = "cris_config.json"
HEALTH_ENDPOINT = "/intercept/health"
HEALTH_TIMEOUT = 0.3


def get_config_path() -> str:
    """Return absolute path to the local cris_config.json file."""
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), CONFIG_FILE_NAME)


def get_foreground_hwnd() -> int:
    """Return HWND of the active foreground window on Windows."""
    if sys.platform == "win32":
        try:
            import ctypes

            hwnd = ctypes.windll.user32.GetForegroundWindow()
            return int(hwnd) if hwnd else 0
        except Exception:
            return 0
    return 0


def cris_health(flask_origin: str = DEFAULT_FLASK_ORIGIN) -> dict | None:
    """Return the CRIS health response, or None when CRIS is not reachable."""
    health_url = f"{flask_origin.rstrip('/')}{HEALTH_ENDPOINT}"

    try:
        with urllib.request.urlopen(health_url, timeout=HEALTH_TIMEOUT) as response:
            if response.status != 200:
                return None

            data = json.loads(response.read().decode("utf-8"))
            return data if data.get("status") == "ok" else None

    except Exception:
        return None


def is_cris_running(flask_origin: str = DEFAULT_FLASK_ORIGIN) -> bool:
    """Return True only when the CRIS Flask health endpoint is reachable."""
    return cris_health(flask_origin) is not None


def measurement_mode(flask_origin: str = DEFAULT_FLASK_ORIGIN) -> bool:
    """True when CRIS runs in measurement mode (Phase 2 evaluation; see app/intercept.py)."""
    health = cris_health(flask_origin)
    return bool(health and health.get("measure"))


def process_start_ms() -> float:
    """Wall-clock time (ms) at which this launcher process was created, i.e. right after Windows
    handed it the clicked link. Falls back to the current time on other systems."""
    if sys.platform == "win32":
        try:
            import ctypes
            from ctypes import wintypes

            creation, exit_, kernel, user = (wintypes.FILETIME() for _ in range(4))
            handle = ctypes.windll.kernel32.GetCurrentProcess()
            if ctypes.windll.kernel32.GetProcessTimes(
                handle,
                ctypes.byref(creation),
                ctypes.byref(exit_),
                ctypes.byref(kernel),
                ctypes.byref(user),
            ):
                ticks = (
                    creation.dwHighDateTime << 32
                ) | creation.dwLowDateTime  # 100 ns since 1601
                return ticks / 10_000 - 11_644_473_600_000
        except Exception:
            pass
    return time.time() * 1000


def validate_target_url(target_url: str) -> str:
    """Validate and normalize an HTTP/HTTPS target URL."""
    if not target_url or not isinstance(target_url, str):
        raise ValueError("Target URL must be a non-empty string.")

    cleaned = target_url.strip()

    if not cleaned:
        raise ValueError("Target URL cannot be empty or whitespace.")

    parsed = urllib.parse.urlparse(cleaned)

    if parsed.scheme.lower() not in ("http", "https"):
        raise ValueError(
            f"Unsupported URL scheme '{parsed.scheme}'. " "Only http and https are allowed."
        )

    if not parsed.netloc:
        raise ValueError("Target URL is missing a valid hostname/netloc.")

    return cleaned


def build_intercept_url(
    target_url: str,
    flask_origin: str = DEFAULT_FLASK_ORIGIN,
    caller_hwnd: int = 0,
    t_launch_ms: float | None = None,
) -> str:
    """Build the CRIS Flask intercept URL."""
    cleaned = validate_target_url(target_url)

    encoded = urllib.parse.quote(cleaned, safe="")
    origin = flask_origin.rstrip("/")

    base_url = f"{origin}/intercept?target={encoded}&source=desktop"

    if caller_hwnd and caller_hwnd > 0:
        base_url += f"&caller_hwnd={caller_hwnd}"

    if t_launch_ms is not None:
        base_url += f"&t_launch={t_launch_ms:.1f}"

    return base_url


def find_real_browser() -> list[str]:
    """Locate the downstream real web browser executable."""
    # 1. Check local config created by the registration script.
    cfg_path = get_config_path()

    if os.path.exists(cfg_path):
        try:
            with open(cfg_path, "r", encoding="utf-8") as f:
                cfg = json.load(f)

            browser_path = cfg.get("real_browser_path")

            if browser_path and os.path.isfile(browser_path):
                return [browser_path]

        except Exception:
            pass

    # 2. Check common Windows browser locations.
    candidates = [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Mozilla Firefox\firefox.exe",
        r"C:\Program Files (x86)\Mozilla Firefox\firefox.exe",
        r"C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe",
    ]

    for exe in candidates:
        if exe and os.path.isfile(exe):
            return [exe]

    # 3. No browser found. The Windows default-browser command is deliberately not used: once CRIS
    #    is the default browser it would call this launcher again, and "cmd /c start" would also
    #    misread URLs that contain "&".
    return []


NO_BROWSER_MESSAGE = (
    "CRIS Launcher could not find Chrome, Edge, Firefox or Brave. "
    'Add "real_browser_path" with the full path of your browser to cris_config.json '
    "(or run register_windows_handler.py again)."
)


def open_in_browser(url: str) -> None:
    """Open a URL in the real browser found by find_real_browser()."""
    browser_cmd = find_real_browser()
    if not browser_cmd:
        raise RuntimeError(NO_BROWSER_MESSAGE)
    subprocess.Popen(browser_cmd + [url])


def open_original_url(target_url: str) -> str:
    """Open the original URL directly in the real browser."""
    cleaned = validate_target_url(target_url)
    open_in_browser(cleaned)
    return cleaned


def launch_url(
    target_url: str,
    flask_origin: str = DEFAULT_FLASK_ORIGIN,
    caller_hwnd: int | None = None,
) -> str:
    """Route URL through CRIS when running, otherwise open it normally."""

    if caller_hwnd is None:
        caller_hwnd = get_foreground_hwnd()

    # CRIS is the ON/OFF switch for Windows-level interception.
    if not is_cris_running(flask_origin):
        return open_original_url(target_url)

    # measurement mode only: tell CRIS when the launcher was started
    t_launch_ms = process_start_ms() if measurement_mode(flask_origin) else None

    intercept_url = build_intercept_url(
        target_url,
        flask_origin,
        caller_hwnd=caller_hwnd,
        t_launch_ms=t_launch_ms,
    )

    open_in_browser(intercept_url)

    return intercept_url


def show_error(message: str) -> None:
    """Report an error; the launcher normally runs without a console (pythonw), so use a dialog."""
    print(f"[CRIS Launcher] Error: {message}", file=sys.stderr)
    if sys.platform == "win32":
        try:
            import ctypes

            ctypes.windll.user32.MessageBoxW(0, message, "CRIS Launcher", 0x10)
        except Exception:
            pass


def main():
    if len(sys.argv) < 2:
        print("CRIS Launcher - Windows System-Level URL Interceptor")
        print("Usage: python cris_launcher.py <URL>")
        sys.exit(1)

    # Capture the calling application's foreground window before
    # launching the downstream browser.
    hwnd = get_foreground_hwnd()
    raw_url = sys.argv[1]

    try:
        destination = launch_url(raw_url, caller_hwnd=hwnd)

        if destination.startswith(f"{DEFAULT_FLASK_ORIGIN}/intercept"):
            print(f"[CRIS Launcher] CRIS running -> " f"intercepted '{raw_url}'")
        else:
            print(f"[CRIS Launcher] CRIS not running -> " f"opened normally '{raw_url}'")

    except Exception as err:
        show_error(str(err))
        sys.exit(1)


if __name__ == "__main__":
    main()
