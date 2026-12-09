# CRIS Link Guard (Chrome extension)

Chromium (Chrome / Edge / Brave) Manifest V3 extension that intercepts **cross-site, top-frame
http/https navigations** on desktop and routes them through the local Flask analyzer before the
browser opens them.

## How it works

1. `click_tracker.js` records physical clicks on links and tells `background.js` which link the user
   clicked. Links of known link wrappers (Google `/url`, Facebook and Instagram link shims, Outlook
   Safe Links, YouTube, LinkedIn, Slack, Steam and VK redirects) are judged by the destination they
   carry; any other link is judged as it is.
2. `background.js` listens to `chrome.webNavigation.onBeforeNavigate` (`frameId === 0`). A navigation
   is intercepted only if it follows such a click and the link (or a known wrapper's destination)
   leaves the current site. Any change of host
   counts as leaving the site (for example `mail.google.com` → `docs.google.com`), except a change
   between `www.example.com` and `example.com`. Navigations are also skipped when the scheme is not
   http/https, the host is the analyzer itself, an approval is pending for that exact URL, a
   check-page loop is detected, or the analyzer does not answer within 0.5 s (**fail open**; the
   analyzer is asked again on every intercepted click).
3. Otherwise the tab is redirected to `http://127.0.0.1:5000/intercept?target=<encoded url>`
   (plus `&open=<clicked link>` for a wrapper link), which renders the risk score, classification,
   reasons and feature breakdown.
4. **Continue** → the page posts a message, `bridge.js` forwards it to the service worker, the exact URL
   is added to a one-shot 60-second allowlist, and only after the acknowledgement does the page
   `location.replace()` to the link that was clicked. For about 2 s after that page loads, further
   navigations in the tab are let through (so redirects of the approved link are not checked again).
5. **Leave** → goes back in history.

No blocking is performed: the interstitial is advisory, and every navigation ultimately remains the
user's choice.

## Install (development)

1. Start the analyzer first, from the project folder (the one that contains `app/`):
   ```bash
   python -m app               # http://127.0.0.1:5000
   ```
2. Open `chrome://extensions`, enable **Developer mode**.
3. **Load unpacked** → select this `extension/` directory. If you move or replace the project folder,
   remove the old entry and load the extension again from the new folder.
4. Click any external link. The interstitial should appear before the site loads.

The toolbar badge shows `off` when the analyzer cannot be reached; links then navigate normally.

## Configuration

`chrome://extensions` → CRIS Link Guard → **Extension options** lets you change the analyzer origin.
Any change also requires editing `host_permissions` and the content-script `matches` pattern in
`manifest.json`, because Chrome grants those at install time.

## Known limitations

- Navigation within the same host (ignoring `www.`) is intentionally never intercepted.
- Only navigations that follow a click on a link are checked: script navigations, `window.open`
  from a button, form submissions and pages that navigate by themselves are not.
- Redirect services other than the known wrappers are checked as the redirect link itself; where the
  redirect leads is not known before it is opened.
- `POST` form submissions cannot be replayed, so any intercepted navigation is re-issued as a `GET`;
  same-site submissions (the common case) are unaffected because they are not intercepted.
- Incognito windows require explicitly allowing the extension there.
- Every intercepted URL is sent to the local analyzer and appended to its in-memory activity log.
