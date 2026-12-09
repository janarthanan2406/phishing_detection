# Phase 2 evaluation scripts

These scripts produce every number of the Phase 2 paper. They only measure; they do not change the
models. All of them start CRIS themselves in **measurement mode** (environment variable
`CRIS_MEASURE_LOG`), so **close your own running CRIS first**. Results go to
`evaluation/results/<computer>_<date>_<time>[_label]/`; send those folders back as a ZIP.

Measurement mode only adds timing lines to a log file; for a normal user nothing changes, and it
is off unless the environment variable is set.

## One-time set-up (Windows, in the project folder)

```bat
.venv\Scripts\activate
python -m pip install -r requirements-dev.txt
python -m pip install playwright==1.56.0
python -m playwright install chromium
python -m pytest
```

All tests must pass (one is skipped on non-Windows systems only).

## 1. Extension: correctness (RQ3) and click delay (RQ2) — automatic, about 15 minutes

```bat
python evaluation\rq2_rq3_extension.py
```

Options: `--trace` prints the extension's navigation events for any run that does not behave as
expected; `--only rq3 --scenarios S5,S6 --repeats 20` re-runs selected scenarios only.

A separate Chromium window opens and clicks by itself. **Do not use the mouse or keyboard while it
runs** and keep the window visible (not minimised). It uses a small local test site
(`testsite.py`), so no real website is visited.

## 2. Windows launcher: click delay (RQ2) — automatic, about 5 minutes

Requires the launcher to be registered and set as default for HTTP and HTTPS (main README,
section 5).

```bat
python evaluation\rq2_launcher_windows.py
```

About 45 browser tabs open (CRIS check pages and example.com); close them when it finishes.
Again, do not touch the mouse or keyboard while it runs.

## 3. Coverage of link sources (RQ1) — interactive, about 20 minutes

Requires both layers set up (extension in Chrome and the launcher as default handler).

```bat
python evaluation\rq1_coverage.py
```

The script prints one test link per source (Gmail, Outlook web, WhatsApp, Telegram, Word, PDF, ...).
Send each link to yourself in that app first, then follow the prompts: for each source press
Enter and click the link. Skip sources you do not have with `s`. Answer the questions honestly:
a source that CRIS misses is a result too.

## Files

| File | Purpose |
|---|---|
| `cris_measure.py` | starts/stops CRIS in measurement mode, reads its log |
| `testsite.py` | local multi-host test site (a.test, b.test, ... mapped to 127.0.0.1) |
| `rq2_rq3_extension.py` | extension scenarios S1–S18 and timing conditions T1–T4 |
| `rq2_launcher_windows.py` | launcher timing conditions L1–L3 |
| `rq1_coverage.py` | interactive coverage test |

## 4. Coverage again, with repeats

```bat
python evaluation\rq1_coverage.py --only gmail_web,whatsapp_web,whatsapp_desktop,telegram_desktop,word,run_dialog --repeats 5
```

Each source is asked 5 times in a row; click its link once each time.

## 5. Comparison with Google Safe Browsing (twice a day for two weeks)

One-time: put your Google Safe Browsing API key in `evaluation\gsb_key.txt` (one line, nothing
else). Do not share this file or paste the key anywhere.

```bat
python evaluation\rq5_safebrowsing.py
```

Run it about 6-7 AM and 6-7 PM. Results collect in `evaluation\results\safebrowsing\`.
The first run only records the URLs already in the feed; the comparison starts from the second run.

## Files (added)

| File | Purpose |
|---|---|
| `rq5_safebrowsing.py` | fresh OpenPhish URLs: CRIS verdict vs Google Safe Browsing listing |
