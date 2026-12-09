# Phase 2 changes (October 2026)

The trained models in `app/models/` are unchanged. All changes concern the interception layer and
its measurement.

## Interception fixes (found by the automated scenario tests in `evaluation/`)

| Problem in the Phase 1 version | Fix |
|---|---|
| The third click on the same link within 15 s opened without a check (the guard against a check-page loop counted every click) | the loop guard now only counts navigations that start from the CRIS check page (`extension/background.js`) |
| For up to 30 s after CRIS was stopped, a clicked link was sent to the stopped CRIS and ended on a connection-error page instead of opening (the "CRIS is running" answer was cached for 30 s) | every intercepted click asks CRIS again (500 ms time-out), so links open normally as soon as CRIS stops |
| Any query parameter that held a URL was treated as the real destination: a link such as `evil.example/login?next=https://this-site/` counted as same-site and was **not checked**, and sign-in links with a `redirect_uri` skipped the sign-in page after **Continue** | only known link wrappers (Google, Facebook, Instagram, Outlook Safe Links, YouTube, LinkedIn, Slack, Steam, VK) are unwrapped; a link is checked when the link itself or a known wrapper's destination leaves the site; **Continue** opens the link that was clicked (the check page names the wrapper) |

| A link opened in a new tab (`target="_blank"`) sometimes opened without a check on Windows (8 of 20 runs in the first re-test) | for a new tab without a matching click yet, the service worker waits up to 250 ms for the click message; if the redirect to the check page is cancelled or fails while the new tab is still loading the original link, it is issued again (at most twice) |

## Measurement mode (for the Phase 2 evaluation only)

Off unless the environment variable `CRIS_MEASURE_LOG` names a file. Then `/intercept` logs the
time of the click (sent by the extension) or of the launcher start (sent by the launcher), the
model time, and the time the check page was painted (`POST /intercept/measure`); `/intercept/health`
reports `"measure": true`. Nothing changes for a normal user.

## New files

`evaluation/` — scripts that produce the Phase 2 results (see `evaluation/README.md`).

---

# Changes in this version (11 October 2026)

Clean-up and fixes of the CRIS project folder. **The trained models in `app/models/` are byte-for-byte
unchanged** and give exactly the same verdicts as before:

- `python tests\reference\check_models.py` → 39/39 identical to the reference run
- 100% decision agreement with the evaluation code on 1,549 URLs and 300 messages
  (the check behind the paper's Section V-C)
- the seven example outputs in the paper's Table V are reproduced unchanged

## Tested before delivery

| Check | Result |
|---|---|
| Automated tests (`python -m pytest`) | 77 passed, 1 skipped on Linux (the skipped test needs a Windows browser installation; on Windows all 78 run) |
| Every page and API route on the running server | all work; invalid input now gives a clear message instead of a crash |
| Chrome extension loaded in Chromium, real clicks | same-site link not intercepted; cross-site link → CRIS check page; **Continue** opens the original URL (also with `&`); **Leave** goes back; typed addresses not intercepted; with CRIS stopped, links open normally. Identical behaviour to the previous version. |
| Windows launcher | health check, intercept URL, "CRIS not running" path and `&` in URLs tested with the test suite; the registry part can only run on Windows (see "Test on Windows" below) |
| Code checks of the GitHub workflow (Black, isort, mypy) | all pass (before: 9 files failed formatting, 5 type errors) |

## Removed (not used by CRIS)

| Removed | Why |
|---|---|
| `ml_dev/` (training scripts, notebook, config) and `tests/ml_dev/` | left over from the template the repository was started from (a transformer model for Web3 messages); not used by CRIS. The CRIS training scripts are in the separate "ML Details" folder. |
| `README.md` (old), `pyproject.toml` (old), `poetry.lock` | described the template project ("Web3 Phishing Detection", Docker, torch); replaced by CRIS versions |
| `app/Dockerfile`, `app/docker-compose.yaml` | template files that could not build CRIS (wrong port, missing model files) |
| `cris_launcher.py.before-healthcheck.bak` | old backup copy |
| `app/static/reports/*.pdf` | six old reports generated during development (new ones are created when you click "Download Report") |
| about 280 lines of `app/model.py` | the synthetic-data "fallback" models of the first version, which were never used once the real models are present |
| `__pycache__/`, `.pytest_cache/`, `.venv/` | generated files; create the virtual environment again as described in README.md |

## Moved

| From | To |
|---|---|
| `test_cris_v3.py` | `tests/reference/check_models.py` (run: `python tests\reference\check_models.py`) |
| `test_items.json`, `expected_results.json` | `tests/reference/` |
| `CRIS_Interception_Development_Report.pdf`, `generate_pdf_report.py` | `docs/` |

## Added

| File | Content |
|---|---|
| `README.md` | set-up, running the app, both interception layers, tests, project structure, troubleshooting |
| `requirements-dev.txt` | app dependencies + pytest, for one-step installation |
| `pyproject.toml` | settings for Black, isort, pytest and mypy only |
| `app/__main__.py` | lets you start CRIS with `python -m app` |
| `tests/app/test_web_app.py` | 38 tests: all pages, API, input validation, reports, history |
| `tests/reference/test_reference_verdicts.py` | the 39/39 reference check as an automated test |
| `CHANGES.md` | this file |

## Fixed and improved

### Web application
- **Pages described the old models.** About, URL Inspector and Settings said "Random Forest", "13 features",
  "Score blends 60% rule-based heuristics + 40% ML" and "Version 2.0". They now describe the v3.1 models
  (logistic regression, popularity check, thresholds 0.53/0.76) and show version 3.1. The About page also
  lists the link interception.
- **System name** made consistent with the paper: "Cyber Risk Analysis and Intelligence System" (page
  titles, Control Center, reports, extension description).
- **Input validation.** Blank input, `javascript:` or `ftp:` addresses and text without a host name are
  rejected with a message instead of being scored as URLs. Over-long input is rejected.
- **API errors.** Malformed requests (not JSON, a list, numbers instead of text) now return a clear
  400 error instead of a 500 server error.
- **Mail Analyzer** sends the message with POST, so long emails are no longer limited by the browser's
  address length; after an error the typed text is kept.
- **Explanation texts** state the actual value instead of overstating it, e.g. "Path depth: 1 level(s)"
  instead of "Deeply nested path", "Subdomain levels before the registered domain: 3" instead of
  "Several subdomain levels". The verdicts, scores and the other reason texts are unchanged.
- The result pages label the model figures "URL-pattern model" and "Pattern-model phishing prob.", because
  for well-established sites the final score differs from the pattern model's estimate.
- **Threat Insights** counts the 30 phishing-related words the model actually uses, as whole words
  (before, an old list of 20 words was matched inside other words).
- **History** entries have unique IDs; the page says that it keeps the last 50 scans until the app restarts.
- **Intercepted links now appear in History** also when the app is started with `python -m app.app`
  (before, that start command created two separate activity logs).
- Debug mode is off by default (it loaded the models twice and exposed the debugger); set
  `CRIS_DEBUG=1` to turn it on. The unused secret key was removed.
- If a model file is missing the app stops with a clear message, instead of silently using demonstration models.

### PDF reports
- Text containing `<`, `>` or `&` no longer loses content or crashes report generation.
- Two reports created in the same second no longer overwrite each other (unique file names).
- The 🛡️/📧 emoji in the titles (printed as black boxes) were removed; long URLs wrap inside the page.
- The report is computed on the server from the URL or message itself, so it always shows the model's result.
- Footer and table labels describe the v3.1 models.

### Chrome extension
- `www.example.com` → `example.com` is no longer treated as leaving the site. All other host changes are
  still intercepted, exactly as before (including the Gmail → Google Groups/Forms cases).
- Removed an unused function from `click_tracker.js`; updated the description and its README
  (correct start command; reload the extension after moving the folder).

### Windows launcher
- When no browser is found, the launcher no longer falls back to `cmd /c start`. That fallback could
  call the launcher again once CRIS is the default browser, and broke URLs containing `&`. It now shows a
  message asking for the browser path in `cris_config.json`. Brave is also detected during registration.
- Errors are shown in a message box (the launcher runs without a console window).

### Code quality
- All Python files formatted with Black/isort; type errors fixed; unused imports removed.
- `docs/generate_pdf_report.py` writes the report next to itself; the report mentions the v3.1 models.
- Files use Windows (CRLF) line endings.

## Test on Windows (please)

1. Create the virtual environment and install: see README.md, section 2.
2. `python tests\reference\check_models.py` → last line `39/39`.
3. `python -m pytest` → all tests pass.
4. `python -m app` → try every page, both Download Report buttons, and Clear History in Settings.
5. Chrome: remove the old *CRIS Link Guard* in `chrome://extensions` and load the `extension` folder of
   this new project; click an external link (e.g. in Gmail).
6. Windows: in the new folder run `python register_windows_handler.py`, then click a link in WhatsApp or
   Word; **Leave** should return to that application.
