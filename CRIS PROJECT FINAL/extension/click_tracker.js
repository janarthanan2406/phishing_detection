/* ════════════════════════════════════════════════
   CRIS LINK GUARD — CONTENT SCRIPT CLICK TRACKER
   Listens for physical user click events on external links,
   extracts wrapped redirect proxy targets (e.g. google.com/url?q=...),
   and relays click intent signals to background.js.
   ════════════════════════════════════════════════ */

(function () {
    /** Host name used to decide whether a link leaves the current site ("www." is ignored). */
    function siteHost(hostname) {
        return (hostname || '').toLowerCase().replace(/^www\d*\./, '');
    }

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

    function handleUserClick(event) {
        // Physical click or auxclick (middle click)
        if (!event || (!event.isTrusted && event.isTrusted !== undefined)) return;

        const targetEl = event.target;
        if (!targetEl || typeof targetEl.closest !== 'function') return;

        const link = targetEl.closest('a[href], area[href], [data-href], [data-url]');
        if (!link) return;

        let href = link.href || link.getAttribute('data-href') || link.getAttribute('data-url');
        if (!href) return;

        try {
            href = new URL(href, window.location.href).href;
        } catch (err) {
            return;
        }

        let parsed;
        try {
            parsed = new URL(href);
        } catch (err) {
            return;
        }

        if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') return;

        // Check if link is wrapped by a redirect proxy (e.g. google.com/url?q=...)
        const wrappedTarget = extractWrappedUrl(href);
        const effectiveTarget = wrappedTarget || href;

        // Check the link when it leaves the site, or when it is a known wrapper whose destination does
        if (!isCrossSite(href, window.location.href) && !isCrossSite(effectiveTarget, window.location.href)) return;

        const isNewTab =
            event.button === 1 ||
            event.ctrlKey ||
            event.metaKey ||
            (link.getAttribute && link.getAttribute('target') === '_blank') ||
            link.target === '_blank';

        try {
            chrome.runtime.sendMessage({
                type: 'CRIS_USER_CLICK',
                targetUrl: effectiveTarget,
                originalUrl: href,
                isNewTab: Boolean(isNewTab),
                clickTs: Date.now()
            });
        } catch (err) {
            // Extension context may be unloaded or inactive
        }
    }

    // Capture phase event listeners
    window.addEventListener('click', handleUserClick, { capture: true, passive: true });
    window.addEventListener('auxclick', handleUserClick, { capture: true, passive: true });

    // Listen for window.open messages from page context bridge
    window.addEventListener('message', (event) => {
        if (event.source !== window) return;
        const msg = event.data;
        if (!msg || msg.type !== 'CRIS_WINDOW_OPEN' || !msg.url) return;

        try {
            const rawUrl = new URL(msg.url, window.location.href).href;
            const wrappedTarget = extractWrappedUrl(rawUrl);
            const effectiveTarget = wrappedTarget || rawUrl;

            if (isCrossSite(rawUrl, window.location.href) || isCrossSite(effectiveTarget, window.location.href)) {
                chrome.runtime.sendMessage({
                    type: 'CRIS_USER_CLICK',
                    targetUrl: effectiveTarget,
                    originalUrl: rawUrl,
                    isNewTab: true,
                    clickTs: Date.now()
                });
            }
        } catch (err) {}
    });
})();
