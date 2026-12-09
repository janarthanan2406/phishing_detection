/* ════════════════════════════════════════════════
   CRIS LINK GUARD — SERVICE WORKER
   Intercepts user-clicked cross-site top-frame http(s) navigations
   and redirects them to the local analyzer's interstitial page.
   Fails open whenever the analyzer is unreachable.
   ════════════════════════════════════════════════ */

const DEFAULT_ANALYZER = 'http://127.0.0.1:5000';

const APPROVAL_TTL_MS = 60000;
const HEALTH_TTL_MS = 30000;
const HEALTH_TIMEOUT_MS = 500;
const LOOP_WINDOW_MS = 15000;
const LOOP_LIMIT = 2;
const INTENT_TTL_MS = 3000;

const SKIPPED_SCHEMES = ['chrome:', 'chrome-extension:', 'about:', 'file:', 'data:', 'blob:', 'view-source:', 'devtools:'];
const SKIPPED_HOSTS = ['chromewebstore.google.com', 'chrome.google.com'];

/** url -> expiry timestamp. One-shot: the entry is deleted when it is consumed. */
const approved = new Map();
/** tabId -> expiry timestamp for approved navigation chains (redirects). */
const approvedChains = new Map();
/** tabId -> last committed top-frame URL, used for the cross-site comparison. */
const lastCommitted = new Map();
/** `tabId|url` -> {count, first} loop guard. */
const redirects = new Map();

/** User intent tracking maps */
const sameTabIntents = new Map(); // tabId -> { targetUrl, originalUrl, timestamp }
const newTabIntents = new Map();  // targetUrl -> { originalUrl, timestamp }

let analyzerOrigin = DEFAULT_ANALYZER;
let health = { ok: false, measure: false, checkedAt: 0 };

// ─────────────────────────────────────────────
// SETUP
// ─────────────────────────────────────────────

async function loadSettings() {
    const stored = await chrome.storage.local.get('analyzerOrigin');
    if (stored.analyzerOrigin) analyzerOrigin = stored.analyzerOrigin;
}

async function restoreApprovals() {
    const stored = await chrome.storage.session.get('approved');
    const entries = stored.approved || [];
    const now = Date.now();
    entries.forEach(([url, expiry]) => {
        if (expiry > now) approved.set(url, expiry);
    });
}

async function initExistingTabs() {
    try {
        const tabs = await chrome.tabs.query({});
        for (const tab of tabs) {
            if (tab.id && tab.url && !isSkipped(tab.url)) {
                lastCommitted.set(tab.id, tab.url);
            }
        }
    } catch (err) {}
}

const ready = Promise.all([loadSettings(), restoreApprovals(), initExistingTabs()]).catch(() => {});

chrome.storage.onChanged.addListener((changes, area) => {
    if (area === 'local' && changes.analyzerOrigin) {
        analyzerOrigin = changes.analyzerOrigin.newValue || DEFAULT_ANALYZER;
        health = { ok: false, measure: false, checkedAt: 0 };
    }
});

// ─────────────────────────────────────────────
// HELPERS
// ─────────────────────────────────────────────

function persistApprovals() {
    chrome.storage.session.set({ approved: [...approved.entries()] }).catch(() => {});
}

function approve(url, tabId) {
    if (!url || typeof url !== 'string') return;
    const now = Date.now();
    for (const [key, expiry] of approved) {
        if (expiry <= now) approved.delete(key);
    }
    approved.set(url, now + APPROVAL_TTL_MS);
    if (tabId) {
        approvedChains.set(tabId, now + APPROVAL_TTL_MS);
    }
    persistApprovals();
}

/** Consume an approval or active redirect chain. */
function consumeApproval(url, tabId) {
    const now = Date.now();
    const expiry = approved.get(url);
    if (expiry) {
        approved.delete(url);
        persistApprovals();
        if (expiry > now) {
            if (tabId) approvedChains.set(tabId, now + APPROVAL_TTL_MS);
            return true;
        }
    }

    if (tabId && approvedChains.has(tabId)) {
        const chainExpiry = approvedChains.get(tabId);
        if (chainExpiry > now) {
            return true;
        } else {
            approvedChains.delete(tabId);
        }
    }

    return false;
}

const MULTI_PART_SUFFIXES = new Set(['co', 'com', 'net', 'org', 'ac', 'gov', 'edu']);

/** Best-effort registrable domain (no public suffix list bundled on purpose). */
function registrableDomain(hostname) {
    if (!hostname) return '';
    const labels = hostname.toLowerCase().split('.').filter(Boolean);
    if (labels.length <= 2) return labels.join('.');
    const [tld, sld] = [labels[labels.length - 1], labels[labels.length - 2]];
    if (tld.length === 2 && MULTI_PART_SUFFIXES.has(sld)) return labels.slice(-3).join('.');
    return labels.slice(-2).join('.');
}

/** Host name used to decide whether a navigation leaves the current site ("www." is ignored). */
function siteHost(hostname) {
    return (hostname || '').toLowerCase().replace(/^www\d*\./, '');
}

/** Any change of host counts as cross-site (e.g. mail.google.com -> docs.google.com),
 *  except a change between "www.example.com" and "example.com". */
function isCrossSite(targetUrl, currentUrl) {
    if (!currentUrl) return false;
    try {
        const targetHost = siteHost(new URL(targetUrl).hostname);
        const currentHost = siteHost(new URL(currentUrl).hostname);
        return Boolean(targetHost) && targetHost !== currentHost;
    } catch (err) {
        return false;
    }
}

/** Known link wrappers: services that send every outgoing link through a redirect URL that carries
 *  the real destination in one query parameter. Only these are unwrapped. (Before Phase 2 any
 *  query parameter holding a URL was treated as the destination, so a link such as
 *  evil.example/login?next=https://this-site/ looked like a same-site link and was not checked,
 *  and sign-in links with a redirect_uri skipped the sign-in page; found by the scenario tests.) */
const LINK_WRAPPERS = [
    { host: /(^|\.)google\.[a-z.]+$/, path: /^\/url$/, params: ['q', 'url'] },
    { host: /^(l|lm)\.facebook\.com$/, path: /^\/l\.php$/, params: ['u'] },
    { host: /^l\.instagram\.com$/, path: /^\/$/, params: ['u'] },
    { host: /(^|\.)safelinks\.protection\.outlook\.com$/, path: /.*/, params: ['url'] },
    { host: /^(www\.)?youtube\.com$/, path: /^\/redirect$/, params: ['q'] },
    { host: /^(www\.)?linkedin\.com$/, path: /^\/redir\/redirect\/?$/, params: ['url'] },
    { host: /^slack-redir\.net$/, path: /^\/link$/, params: ['url'] },
    { host: /^steamcommunity\.com$/, path: /^\/linkfilter\/?$/, params: ['url', 'u'] },
    { host: /^away\.vk\.com$/, path: /^\/away\.php$/, params: ['to'] }
];

function extractWrappedUrl(rawUrl) {
    if (!rawUrl || typeof rawUrl !== 'string') return null;
    try {
        const parsed = new URL(rawUrl);
        if (!parsed.search) return null;
        const host = parsed.hostname.toLowerCase();
        const wrapper = LINK_WRAPPERS.find((w) => w.host.test(host) && w.path.test(parsed.pathname));
        if (!wrapper) return null;
        const params = new URLSearchParams(parsed.search);
        for (const key of wrapper.params) {
            const val = params.get(key);
            if (!val) continue;
            try {
                const u = new URL(val);
                if (u.protocol === 'http:' || u.protocol === 'https:') return u.href;
            } catch (e) {}
        }
    } catch (err) {}
    return null;
}

function isSkipped(url) {
    let parsed;
    try {
        parsed = new URL(url);
    } catch (err) {
        return true;
    }
    if (SKIPPED_SCHEMES.includes(parsed.protocol)) return true;
    if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') return true;
    if (SKIPPED_HOSTS.includes(parsed.hostname)) return true;
    if (url.startsWith(analyzerOrigin)) return true;
    return false;
}

/** Guards against an interstitial <-> target ping-pong if approval ever fails. */
function loopTripped(tabId, url) {
    const key = `${tabId}|${url}`;
    const now = Date.now();
    const entry = redirects.get(key);
    if (!entry || now - entry.first > LOOP_WINDOW_MS) {
        redirects.set(key, { count: 1, first: now });
        return false;
    }
    entry.count += 1;
    return entry.count > LOOP_LIMIT;
}

/** maxAgeMs: how old a cached answer may be. Intercepted clicks pass 0, so a link is never sent to
 *  the check page of an analyzer that stopped after the last check (with a 30 s cache the link then
 *  ended on a connection-error page; found by the Phase 2 scenario tests). */
async function analyzerIsUp(maxAgeMs = HEALTH_TTL_MS) {
    const now = Date.now();
    if (now - health.checkedAt < maxAgeMs) return health.ok;
    const abort = new AbortController();
    const timer = setTimeout(() => abort.abort(), HEALTH_TIMEOUT_MS);
    try {
        const res = await fetch(`${analyzerOrigin}/intercept/health`, { cache: 'no-store', signal: abort.signal });
        let measure = false;
        try {
            measure = Boolean((await res.json()).measure);
        } catch (err) {}
        health = { ok: res.ok, measure, checkedAt: now };
    } catch (err) {
        health = { ok: false, measure: false, checkedAt: now };
    }
    clearTimeout(timer);
    setBadge(health.ok);
    return health.ok;
}

function setBadge(ok) {
    chrome.action.setBadgeText({ text: ok ? '' : 'off' }).catch(() => {});
    chrome.action.setBadgeBackgroundColor({ color: '#dc2626' }).catch(() => {});
    chrome.action
        .setTitle({ title: ok ? 'CRIS Link Guard — active' : 'CRIS Link Guard — analyzer unreachable (links pass through)' })
        .catch(() => {});
}

/** target: the URL CRIS checks; open: the URL Continue opens, when it differs (the wrapper link, so
 *  the wrapper's own redirect still runs and nothing is skipped). */
function interstitialUrl(target, clickTs, open) {
    let url = `${analyzerOrigin}/intercept?target=${encodeURIComponent(target)}`;
    if (open && open !== target) url += `&open=${encodeURIComponent(open)}`;
    // Measurement mode only (the analyzer reports it in /intercept/health): pass the click time on.
    if (health.measure && clickTs) url += `&t_click=${clickTs}`;
    return url;
}

// ─────────────────────────────────────────────
// USER CLICK INTENT TRACKING
// ─────────────────────────────────────────────

function cleanupStaleIntents() {
    const now = Date.now();
    for (const [tabId, entry] of sameTabIntents.entries()) {
        if (now - entry.timestamp > INTENT_TTL_MS) sameTabIntents.delete(tabId);
    }
    for (const [targetUrl, entry] of newTabIntents.entries()) {
        if (now - entry.timestamp > INTENT_TTL_MS) newTabIntents.delete(targetUrl);
    }
    for (const [tabId, expiry] of approvedChains.entries()) {
        if (now > expiry) approvedChains.delete(tabId);
    }
}

setInterval(cleanupStaleIntents, 5000);

function matchesIntent(storedTarget, storedOriginal, navTarget) {
    if (!navTarget || typeof navTarget !== 'string') return false;
    if (storedTarget === navTarget || storedOriginal === navTarget) return true;

    const extracted = extractWrappedUrl(navTarget);
    if (extracted && (extracted === storedTarget || extracted === storedOriginal)) return true;

    try {
        const navDom = registrableDomain(new URL(navTarget).hostname);
        const storedDom = registrableDomain(new URL(storedTarget).hostname);
        if (navDom && storedDom && navDom === storedDom) return true;
    } catch (err) {}

    return false;
}

function consumeUserClickIntent(tabId, targetUrl) {
    cleanupStaleIntents();
    const now = Date.now();

    // 1. Check Same-Tab intent
    const sameEntry = sameTabIntents.get(tabId);
    if (sameEntry && now - sameEntry.timestamp <= INTENT_TTL_MS) {
        if (matchesIntent(sameEntry.targetUrl, sameEntry.originalUrl, targetUrl)) {
            sameTabIntents.delete(tabId);
            return sameEntry;
        }
    }

    // 2. Check New-Tab intent
    for (const [urlKey, entry] of newTabIntents.entries()) {
        if (now - entry.timestamp <= INTENT_TTL_MS) {
            if (matchesIntent(urlKey, entry.originalUrl, targetUrl)) {
                newTabIntents.delete(urlKey);
                return entry;
            }
        }
    }

    return null;
}

// ─────────────────────────────────────────────
// INTERCEPTION & NAVIGATION LISTENERS
// ─────────────────────────────────────────────

/** tabId -> {target, url, until, tries}: a check page we sent the tab to. A brand-new tab (link
 *  with target="_blank") can still commit the original link after our redirect was issued; the
 *  redirect is then issued again (found by the Phase 2 scenario tests on Windows). */
const pendingChecks = new Map();

function retryCheckPage(tabId, pending) {
    if (pending.tries >= 2 || Date.now() > pending.until) {
        pendingChecks.delete(tabId);
        return;
    }
    pending.tries += 1;
    pending.started = false;
    setTimeout(() => chrome.tabs.update(tabId, { url: pending.url }).catch(() => {}), 50);
}

async function sendToCheckPage(tabId, target, url) {
    const pending = { target, url, until: Date.now() + 5000, tries: 0, started: false };
    pendingChecks.set(tabId, pending);
    try {
        await chrome.tabs.update(tabId, { url });
    } catch (err) {
        retryCheckPage(tabId, pending); // e.g. a tab that is still being created
    }
}

chrome.webNavigation.onErrorOccurred.addListener((details) => {
    if (details.frameId !== 0) return;
    const pending = pendingChecks.get(details.tabId);
    // the check-page navigation was cancelled, e.g. by the original link still loading in a new tab
    if (pending && details.url === pending.url) retryCheckPage(details.tabId, pending);
});

chrome.webNavigation.onCommitted.addListener((details) => {
    if (details.frameId !== 0) return;
    lastCommitted.set(details.tabId, details.url);
    const pending = pendingChecks.get(details.tabId);
    if (pending) {
        if (details.url.startsWith(`${analyzerOrigin}/intercept`)) {
            pendingChecks.delete(details.tabId);
        } else if (details.url === pending.target && !pending.started) {
            retryCheckPage(details.tabId, pending); // the original link won before our redirect started
        } else if (details.url !== pending.target) {
            pendingChecks.delete(details.tabId);
        }
    }
    if (approvedChains.has(details.tabId)) {
        setTimeout(() => approvedChains.delete(details.tabId), 2000);
    }
});

chrome.tabs.onRemoved.addListener((tabId) => {
    lastCommitted.delete(tabId);
    pendingChecks.delete(tabId);
    sameTabIntents.delete(tabId);
    approvedChains.delete(tabId);
    for (const key of redirects.keys()) {
        if (key.startsWith(`${tabId}|`)) redirects.delete(key);
    }
});

chrome.webNavigation.onBeforeNavigate.addListener(async (details) => {
    if (details.frameId !== 0) return;

    await ready;

    const target = details.url;
    const pending = pendingChecks.get(details.tabId);
    if (pending && target === pending.url) pending.started = true;

    if (isSkipped(target)) return;
    if (consumeApproval(target, details.tabId)) return;
    // The loop guard only concerns navigations started from the CRIS check page (a ping-pong between
    // the check page and its target). Counting every click let the third click on the same link
    // within 15 s through unchecked (found by the Phase 2 scenario tests).
    const fromCheckPage = (lastCommitted.get(details.tabId) || '').startsWith(`${analyzerOrigin}/intercept`);
    if (fromCheckPage && loopTripped(details.tabId, target)) return;

    // Verify user click intent
    let intent = consumeUserClickIntent(details.tabId, target);
    // A link opened in a new tab (target=_blank) can start navigating before the click message from
    // click_tracker.js has arrived; wait up to 250 ms for it. The navigation is not held up by this.
    const previous = lastCommitted.get(details.tabId) || '';
    const freshTab = !/^https?:/.test(previous); // new tab: nothing or about:blank committed yet
    for (let i = 0; !intent && freshTab && i < 10; i++) {
        await new Promise((resolve) => setTimeout(resolve, 25));
        intent = consumeUserClickIntent(details.tabId, target);
    }
    if (!intent) return;

    // If current committed URL is known, verify cross-site status. A known wrapper is also checked
    // when only its destination leaves the site (e.g. google.com/url?q=https://other.site/ clicked on
    // google.com; before Phase 2 such a link passed unchecked; found by the scenario tests).
    const effectiveTarget = extractWrappedUrl(target) || target;
    const currentUrl = lastCommitted.get(details.tabId);
    if (currentUrl && !isCrossSite(target, currentUrl) && !isCrossSite(effectiveTarget, currentUrl)) return;

    if (!(await analyzerIsUp(0))) return;

    try {
        // Intercept destination URL (use extracted wrapped target if present)
        await sendToCheckPage(details.tabId, target, interstitialUrl(effectiveTarget, intent.clickTs, target));
    } catch (err) {
        // Tab closed or navigation already committed: let the browser carry on.
    }
});

// ─────────────────────────────────────────────
// MESSAGING & APPROVAL CHANNEL
// ─────────────────────────────────────────────

chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
    if (!message || typeof message !== 'object') return false;

    // User click intent signal from click_tracker.js
    if (message.type === 'CRIS_USER_CLICK' && typeof message.targetUrl === 'string') {
        const timestamp = Date.now();
        const originalUrl = typeof message.originalUrl === 'string' ? message.originalUrl : message.targetUrl;
        const clickTs = typeof message.clickTs === 'number' ? message.clickTs : null;
        if (message.isNewTab) {
            newTabIntents.set(message.targetUrl, { originalUrl, timestamp, clickTs });
        } else if (sender.tab && sender.tab.id) {
            sameTabIntents.set(sender.tab.id, { targetUrl: message.targetUrl, originalUrl, timestamp, clickTs });
        }
        return false;
    }

    // Continue approval message from bridge.js
    if (message.type === 'CRIS_CONTINUE') {
        if (!sender.url || !sender.url.startsWith(`${analyzerOrigin}/intercept`)) {
            sendResponse({ ok: false });
            return false;
        }
        if (typeof message.url !== 'string' || !message.url) {
            sendResponse({ ok: false });
            return false;
        }
        approve(message.url, sender.tab?.id);
        sendResponse({ ok: true, url: message.url });
        return false;
    }

    return false;
});

chrome.runtime.onInstalled.addListener(() => {
    analyzerIsUp();
});
chrome.runtime.onStartup.addListener(() => {
    analyzerIsUp();
});
