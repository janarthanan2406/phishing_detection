# CRIS — Cyber Risk Analysis and Intelligence System

CRIS detects phishing URLs and spam or phishing messages (email and SMS) and explains every verdict.
It consists of:

- **Web application** (Flask): URL Inspector, Mail Analyzer, Control Center, Threat Insights,
  Activity Vault, PDF reports and settings.
- **Chrome-level interception**: the *CRIS Link Guard* extension checks a clicked external link with
  CRIS before the browser opens it.
- **Windows-level interception**: `cris_launcher.py`, registered as the Windows link handler, sends
  links opened from desktop applications (WhatsApp, Word, Outlook, PDF readers, ...) through CRIS.

The detection models (v3.1) are a logistic regression over URL character n-grams, path words and
24 lexical features combined with a check against well-established sites (Tranco list), and a logistic
regression over word and character TF-IDF features for messages.

---

## 1. Requirements

- Windows 10 or 11 for the Windows-level interception (the web app and the Chrome extension also run
  on Linux and macOS)
- Python 3.10 (tested with 3.10.3)
- Google Chrome, Microsoft Edge or Brave for the extension
- An internet connection only for the interface fonts and icons (Google Fonts); all analysis runs locally

## 2. Set-up (once)

Open PowerShell or Command Prompt **in the project folder** (the folder that contains `app`):

```bat
python -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements-dev.txt
```

Check that the models give the reference results:

```bat
python tests\reference\check_models.py
```

The last line must read `Verdicts identical to the reference run: 39/39`.

## 3. Run the web application

```bat
.venv\Scripts\activate
python -m app
```

(`python -m app.app` also works.)

Open <http://127.0.0.1:5000>. Stop the app with `Ctrl+C`.
(For development with auto-reload, set `set CRIS_DEBUG=1` before starting.)

## 4. Chrome-level interception (extension)

1. Start the web application (section 3).
2. Open `chrome://extensions` (or `edge://extensions`) and switch on **Developer mode**.
3. Click **Load unpacked** and select the `extension` folder of this project.
4. Click an external link on any web page: the CRIS check page appears before the site opens.
   **Continue** opens the link, **Leave** goes back.

When CRIS is not running, the extension lets links open normally (its badge shows `off`).
Details: [`extension/README.md`](extension/README.md).

## 5. Windows-level interception (desktop links)

1. Activate the virtual environment and register the launcher (no administrator rights needed):

   ```bat
   .venv\Scripts\activate
   python register_windows_handler.py
   ```

   This records your real browser in `cris_config.json` and registers `cris_launcher.py` for
   `http` and `https` links under `HKEY_CURRENT_USER`.
2. Open **Windows Settings → Apps → Default apps**, search for **CRIS Link Guard Launcher**, and set
   it as the default for **HTTP** and **HTTPS**.
3. Start the web application (section 3) and click a link in a desktop application. The CRIS check
   page opens in your browser; **Leave** returns to the application.

When CRIS is not running, links open directly in your browser.
Check the registration with `python register_windows_handler.py --status`; remove it with
`python register_windows_handler.py --unregister` (then choose your normal browser again as default).

> **After moving or replacing the project folder** the old registration and the loaded extension
> still point to the old folder. In the new folder: create the virtual environment (section 2), run
> `python register_windows_handler.py` again, and in `chrome://extensions` remove *CRIS Link Guard*
> and load the `extension` folder again.

## 6. Automated tests

```bat
.venv\Scripts\activate
python -m pytest
```

On Windows all tests run; on other systems the Windows-only test is skipped.

The scripts that measure the interception layer for the Phase 2 paper (coverage, click delay,
scenario tests) are in `evaluation/`; see [`evaluation/README.md`](evaluation/README.md).

## 7. Project structure

```
app/                     Flask web application
  app.py                 pages, JSON API, reports, activity log
  model.py               loads the v3.1 models; predict_url(), predict_mail(), input validation
  intercept.py           /intercept check page, /intercept/health, /intercept/leave
  report_generator.py    PDF reports (ReportLab)
  cris_ml/               feature code the saved models need (URL normalisation, vectoriser, text cleaning)
  models/                trained models and their settings (see models/README.md)
  templates/, static/    pages, styles and scripts; static/reports/ holds generated PDF reports
extension/               Chrome / Edge extension (CRIS Link Guard)
cris_launcher.py         Windows link handler: routes desktop links through CRIS
register_windows_handler.py  registers / unregisters the launcher in the Windows registry
cris_config.json         your real browser path (created by register_windows_handler.py)
tests/                   automated tests; tests/reference/ holds the 39-item model check
docs/                    interception design report (PDF) and the script that generates it
evaluation/              Phase 2 measurement scripts and their results
requirements-dev.txt     app dependencies + pytest  (app/requirements.txt: app only)
```

## 8. How a verdict is made

- **URLs**: the score is the model's phishing probability, shown on a 0–100 scale. Below 0.53 is
  *Safe* (0–30), from 0.53 *Suspicious* (31–60), from 0.76 *Dangerous* (61–100). Hosts among the
  100,000 most popular (Tranco) score 0, unless they served phishing in the training data or are link
  shorteners, or the URL forwards to another, unknown site (that site is then scored instead).
- **Messages**: *Spam / Phishing* from a probability of 0.56. Links and email addresses are removed
  first; links are checked separately in the URL Inspector.
- The reasons list the features and words that raised the score most.

JSON API (used by the pages and the extension): `POST /predict-url {"url": ...}`,
`POST /predict-mail {"message": ...}`, `POST /generate-report {"type": "url"|"mail", ...}`.

## 9. Troubleshooting

| Problem | Fix |
|---|---|
| `ModuleNotFoundError` (flask, tldextract, ...) | activate `.venv` and run `python -m pip install -r requirements-dev.txt` |
| "CRIS model files are missing" | `app/models` must contain the five model files |
| `ImportError: attempted relative import` | start with `python -m app` from the project folder, not `python app.py` |
| Desktop links do not reach CRIS | check `python register_windows_handler.py --status` and the default apps (section 5) |
| Message box "could not find Chrome, Edge, Firefox or Brave" | put your browser's full path in `cris_config.json` as `real_browser_path` |
| Icons show as words | the interface icons need an internet connection |

## 10. Authors and licence

Salman Latheef T A, Vinothagan K, Janarthanan B, Praveen S, Poovarasan T —
Department of Computer Science and Engineering, Rajalakshmi Engineering College, Chennai.

MIT licence (see `LICENSE`). The repository was started from the MIT-licensed
"web3-phishing-detection" template by Vince Lam; the CRIS application, models, extension and launcher
were written by the authors.
