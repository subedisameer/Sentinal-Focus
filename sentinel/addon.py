"""mitmproxy addon: decides what to decrypt, hides or blocks pages, and injects styles."""
from __future__ import annotations

import time

from mitmproxy import http, tls

from . import hidden
from .edition import APP_NAME
from .inject import add_nonce_to_csp, build_injection, inject_into_html, new_nonce
from .matcher import canon_host, sensitive_path
from .policy import CHECK_HOST
from .runtime import Runtime

MAX_HTML = 8 * 1024 * 1024
SKIP_TTL = 600


def is_navigation(req: http.Request) -> bool:
    h = req.headers
    dest = h.get("sec-fetch-dest")
    if dest is not None:
        return dest == "document" and h.get("sec-fetch-mode", "navigate") == "navigate"
    return req.method == "GET" and "text/html" in h.get("accept", "")




class SentinelAddon:
    def __init__(self, rt: Runtime):
        self.rt = rt
        self._skip: dict[str, float] = {}

    # ------------------------------------------------------------------ TLS decisions
    def tls_clienthello(self, data: tls.ClientHelloData) -> None:
        sni = data.client_hello.sni
        if sni and canon_host(sni) == CHECK_HOST:
            return
        if not sni or not self.rt.active():
            data.ignore_connection = True
            return
        host = canon_host(sni)
        if host == CHECK_HOST:
            return  # always decrypted so the check page can load
        exp = self._skip.get(host)
        if exp and exp > time.time():
            data.ignore_connection = True
            return
        if not self.rt.policy.intercept(host):
            data.ignore_connection = True

    def tls_failed_client(self, data: tls.TlsData) -> None:
        """A client refused our certificate (pinned app, or CA not trusted yet): stop decrypting that host for a while."""
        err = (getattr(data.conn, "error", None) or "").lower()
        if not err or "disconnected" in err or "closed" in err:
            # Chrome and Edge open speculative connections and hang up mid-handshake all the time. That says nothing
            # about trust, and treating it as a refusal would silently let the next real visit through unfiltered.
            return
        sni = getattr(data.conn, "sni", None)
        now = time.time()
        host = canon_host(sni) if sni else ""
        self.rt.tls_failures = [t for t in self.rt.tls_failures if now - t < 600][-50:] + [now]
        if host and not self.rt.policy.explicit(host):  # only wildcard-mode hosts (e.g. certificate-pinned apps) are exempted
            if len(self._skip) > 5000:
                self._skip.clear()
            self._skip[host] = now + SKIP_TTL

    # ------------------------------------------------------------------ requests
    def request(self, flow: http.HTTPFlow) -> None:
        rt, req = self.rt, flow.request
        host = canon_host(req.pretty_host)
        if host == CHECK_HOST:
            self._check_page(flow)
            return
        if not rt.active():
            return
        pol = rt.policy
        nav = is_navigation(req)
        prefetch = bool(req.headers.get("sec-purpose"))
        if nav and not prefetch:
            rt.note_browser(req.headers.get("user-agent", ""))
            label = pol.path_block(host, req.path)
            if label:
                page, nonce = hidden.render_hidden(rt.config(), label, APP_NAME)
                self._respond(flow, 200, page.encode("utf-8"), "text/html; charset=utf-8", {
                    "Content-Security-Policy": hidden.csp(nonce), "X-Frame-Options": "DENY", "Referrer-Policy": "no-referrer"})
                return


    def _check_page(self, flow: http.HTTPFlow) -> None:
        rt = self.rt
        ua = flow.request.headers.get("user-agent", "")
        rt.note_browser(ua)
        from .runtime import browser_name
        state = "Off" if not rt.policy.enabled else ("Paused" if not rt.active() else "Active")
        page, nonce = hidden.render_check(rt.config(), APP_NAME, browser_name(ua) or "Unknown browser", state)
        self._respond(flow, 200, page.encode("utf-8"), "text/html; charset=utf-8", {
            "Content-Security-Policy": hidden.csp(nonce), "X-Frame-Options": "DENY", "Referrer-Policy": "no-referrer"})

    # ------------------------------------------------------------------ responses we generate
    def _respond(self, flow: http.HTTPFlow, status: int, body: bytes, ctype: str, extra: dict[str, str] | None = None) -> None:
        headers = {"Content-Type": ctype, "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}
        if extra:
            headers.update(extra)
        flow.response = http.Response.make(status, body, headers)
        flow.metadata["sentinel"] = True

    # ------------------------------------------------------------------ responses from the web
    def response(self, flow: http.HTTPFlow) -> None:
        rt = self.rt
        if flow.metadata.get("sentinel") or flow.response is None or not rt.active():
            return
        req, resp = flow.request, flow.response
        host = canon_host(req.pretty_host)
        pol = rt.policy
        if not pol.wants_inject(host) or not is_navigation(req) or sensitive_path(req.path):
            return
        if resp.status_code < 200 or resp.status_code in (204, 205, 304):
            return
        if "text/html" not in resp.headers.get("content-type", "").lower():
            return
        if "attachment" in resp.headers.get("content-disposition", "").lower():
            return
        if resp.content is None or len(resp.content) > MAX_HTML:
            return
        try:
            html = resp.get_text(strict=True)
        except (ValueError, LookupError):
            return
        if not html:
            return
        cfg = rt.config()
        nonce = new_nonce()
        payload = build_injection(cfg, host, nonce, *pol.check_args(host))
        resp.text = inject_into_html(html, payload)
        for name in ("content-security-policy",):
            values = resp.headers.get_all(name)
            if values:
                resp.headers.set_all(name, [add_nonce_to_csp(v, nonce) for v in values])
