"""Local settings dashboard: a tiny HTTP server on 127.0.0.1 guarded by a per-session token."""
from __future__ import annotations

import base64
import hmac
import html
import json
import os
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable
from urllib.parse import parse_qs, urlparse


from . import __version__, winsys
from .edition import APP_NAME, EDITION
from .focusdata import FocusStore
from .platforms import public_registry
from .policy import CHECK_HOST
from .config import sanitize
from .runtime import Runtime
from .tray import make_icon

WEB = os.path.join(os.path.dirname(__file__), "web")
MAX_BODY = 9 * 1024 * 1024


def _favicon_bytes() -> bytes:
    """PNG bytes of the same shield+clock mark the tray icon uses, for the browser-tab/taskbar
    icon of the app windows (dashboard.html, focus.html) - drawn once from tray.py's make_icon()
    so the two can never drift apart again."""
    import io
    buf = io.BytesIO()
    make_icon(size=64).save(buf, format="PNG")
    return buf.getvalue()


class Gated(ValueError):
    """The change weakens protection and needs the cooling-off step first."""


class Api:
    """All state-changing operations. Each handler returns a JSON-serialisable dict or raises ValueError."""

    def __init__(self, rt: Runtime, ca_cer: str):
        self.rt, self.ca_cer = rt, ca_cer
        self.focus = FocusStore(rt.home)
        self.routes: dict[tuple[str, str], Callable[[dict], Any]] = {
            ("GET", "/api/state"): self.state,
            ("POST", "/api/config"): self.save_config,
            ("POST", "/api/gate/request"): self.gate_request,
            ("POST", "/api/pause"): self.pause,
            ("POST", "/api/resume"): self.resume,
            ("POST", "/api/protection"): self.protection,
            ("POST", "/api/system"): self.system,
            ("POST", "/api/quit"): self.quit,
            ("POST", "/api/notify"): self.notify,
            ("GET", "/api/focus"): self.focus_get,
            ("POST", "/api/focus"): self.focus_save,
            ("POST", "/api/focus/bg"): self.focus_bg_add,
            ("POST", "/api/focus/bg/delete"): self.focus_bg_delete,
            ("POST", "/api/focus/reset-sound"): self.reset_sound_set,
            ("POST", "/api/focus/reset-sound/delete"): self.reset_sound_clear,
        }

    def _health(self) -> dict:
        now = time.time()
        if now - getattr(self, "_h_at", 0) > 8 or getattr(self, "_h_key", None) != self.rt.proxy_port:
            self._h, self._h_at, self._h_key = winsys.health(self.ca_cer, self.rt.proxy_port), now, self.rt.proxy_port
        return self._h

    # -- reads
    def state(self, _b: dict) -> dict:
        rt = self.rt
        cfg = rt.config()
        h = self._health()
        recent_fail = len([t for t in rt.tls_failures if time.time() - t < 300])
        return {
            "version": __version__,
            "edition": EDITION,
            "app_name": APP_NAME,
            "platforms": public_registry(),
            "browsers_seen": rt.browsers_seen(),
            "check_url": f"https://{CHECK_HOST}/",
            "config": cfg,
            "paused_for": max(0, int(rt.paused_until - time.time())),
            "engine": {"running": rt.engine_running, "port": rt.proxy_port, "error": rt.engine_error, "tls_failures": recent_fail},
            "system": {**h, "protection_enabled": cfg["system"]["protection_enabled"], "floating_widget": cfg["system"]["floating_widget"]} if h.get("supported") else h,
            "platform": "windows" if winsys.IS_WINDOWS else "other",
            "now": time.time(),
        }

    # -- config & content
    def save_config(self, b: dict) -> dict:
        cfg = b.get("config")
        if not isinstance(cfg, dict):
            raise ValueError("Missing config.")
        old = self.rt.config()
        if old["enabled"] and not cfg.get("enabled", True):
            raise ValueError("Turning protection off needs the cooling-off step.")
        new = sanitize(cfg)
        return {"config": self.rt.update_config(new)}


    # -- cooling-off gates
    def gate_request(self, b: dict) -> dict:
        kind = b.get("kind")
        if kind not in ("pause", "disable", "quit", "weaken"):
            raise ValueError("Unknown action.")
        return {"wait": self.rt.gate_request(kind)}

    def pause(self, b: dict) -> dict:
        if not self.rt.gate_confirm("pause"):
            raise ValueError("Please finish the pause first.")
        self.rt.pause_for(int(b.get("minutes", 15)))
        return {"paused_for": int(self.rt.paused_until - time.time())}

    def resume(self, _b: dict) -> dict:
        self.rt.resume()  # resuming protection never needs friction
        return {"paused_for": 0}

    def protection(self, b: dict) -> dict:
        on = bool(b.get("on"))
        cfg = self.rt.config()
        if not on and not self.rt.gate_confirm("disable"):
            raise ValueError("Please finish the pause first.")
        cfg["enabled"] = on
        return {"config": self.rt.update_config(cfg)}

    # -- Focus To-Do section
    def focus_get(self, _b: dict) -> dict:
        return {"doc": self.focus.load(), "backgrounds": sorted(self.focus.bg_ids()), "resetSound": self.focus.reset_sound_info()}

    def focus_save(self, b: dict) -> dict:
        if not isinstance(b.get("doc"), dict):
            raise ValueError("Missing data.")
        self.focus.save(b["doc"])
        return {"saved": True, "backgrounds": sorted(self.focus.bg_ids())}

    def focus_bg_add(self, b: dict) -> dict:
        data = b.get("data")
        if not isinstance(data, str) or "," not in data:
            raise ValueError("No picture received.")
        try:
            raw = base64.b64decode(data.split(",", 1)[1], validate=False)
        except Exception as exc:
            raise ValueError("Could not read the picture.") from exc
        return {"id": self.focus.add_background(raw)}

    def focus_bg_delete(self, b: dict) -> dict:
        self.focus.remove_background(str(b.get("id", "")))
        return {"backgrounds": sorted(self.focus.bg_ids())}

    def reset_sound_set(self, b: dict) -> dict:
        data = b.get("data")
        mime = b.get("mime")
        if not isinstance(data, str) or "," not in data:
            raise ValueError("No audio file received.")
        if not isinstance(mime, str):
            raise ValueError("Missing audio type.")
        try:
            raw = base64.b64decode(data.split(",", 1)[1], validate=False)
        except Exception as exc:
            raise ValueError("Could not read that file.") from exc
        return {"resetSound": self.focus.set_reset_sound(raw, mime)}

    def reset_sound_clear(self, _b: dict) -> dict:
        self.focus.remove_reset_sound()
        return {"resetSound": None}

    def notify(self, b: dict) -> dict:
        title = str(b.get("title", "")).strip()[:200]
        if not title:
            raise ValueError("Missing title.")
        self.rt.notify(title, str(b.get("body", ""))[:500])
        return {"ok": True}

    def quit(self, _b: dict) -> dict:
        if not self.rt.gate_confirm("quit"):
            raise ValueError("Please finish the pause first.")
        if self.rt.on_quit:
            threading.Timer(0.4, self.rt.on_quit).start()
        return {"ok": True}

    # -- system integration
    def _set_protection_enabled(self, on: bool) -> None:
        """Persist the user's own choice so a later autostart launch doesn't override it."""
        cfg = self.rt.config()
        cfg["system"]["protection_enabled"] = bool(on)
        self.rt.update_config(cfg)

    def system(self, b: dict) -> dict:
        action = b.get("action")
        rt = self.rt
        if not winsys.IS_WINDOWS:
            raise ValueError("System integration is available on Windows only.")
        msg = ""
        weakening = action in ("remove_cert", "proxy_off") or (action == "autostart" and not b.get("on", True))
        if weakening and not rt.gate_confirm("weaken"):
            raise Gated("This lowers how well your browsers are covered, so it needs the cooling-off step.")
        if action == "setup_all":
            if not winsys.cert_installed(self.ca_cer):
                ok, msg = winsys.install_cert(self.ca_cer)
                if not ok:
                    raise ValueError(msg or "The certificate was not installed. Confirm the Windows prompt to continue.")
            winsys.set_autostart(True)
            winsys.create_shortcuts(desktop=False)
            if winsys.firefox_status()["profiles"]:
                winsys.firefox_enable(True)
            self._set_protection_enabled(True)  # explicit one-click consent: remembered across restarts,
            # and this already turns the system proxy on now that the certificate is trusted (update_config
            # calls on_system_change for us) -- no separate call needed here.
        elif action == "install_cert":
            ok, msg = winsys.install_cert(self.ca_cer)
            if not ok:
                raise ValueError(msg or "The certificate was not installed.")
            if rt.on_system_change:
                rt.on_system_change()
        elif action == "remove_cert":
            winsys.restore_proxy()
            self._set_protection_enabled(False)
            ok, msg = winsys.remove_cert(self.ca_cer)
            if not ok:
                raise ValueError(msg or "Could not remove the certificate.")
        elif action == "proxy_on":
            if not winsys.cert_installed(self.ca_cer):
                raise ValueError("Install the certificate first.")
            self._set_protection_enabled(True)  # remembered: stays on through the next restart too
            winsys.set_proxy(int(rt.proxy_port or 0))
        elif action == "proxy_off":
            self._set_protection_enabled(False)  # remembered: a later autostart launch will NOT turn this back on
            winsys.restore_proxy(force_off=True)
        elif action == "firefox":
            winsys.firefox_enable(bool(b.get("on", True)))
        elif action == "shortcuts":
            ok, msg = winsys.create_shortcuts(desktop=bool(b.get("desktop", True)))
            if not ok:
                raise ValueError(msg)
        elif action == "autostart":
            winsys.set_autostart(bool(b.get("on", True)))
        elif action == "floating_widget":
            cfg = rt.config()
            cfg["system"]["floating_widget"] = bool(b.get("on", True))
            rt.update_config(cfg)
        else:
            raise ValueError("Unknown action.")
        self._h_at = 0
        return {"system": self._health()}


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def make_handler(rt: Runtime, api: Api) -> type[BaseHTTPRequestHandler]:
    with open(os.path.join(WEB, "dashboard.html"), "r", encoding="utf-8") as f:
        page_template = f.read()
    with open(os.path.join(WEB, "focus.html"), "r", encoding="utf-8") as f:
        focus_template = f.read()
    with open(os.path.join(WEB, "reset.html"), "r", encoding="utf-8") as f:
        reset_template = f.read()
    with open(os.path.join(WEB, "focus_audio.js"), "rb") as f:
        audio_js = f.read()
    favicon = _favicon_bytes()

    class Handler(BaseHTTPRequestHandler):
        server_version = "Sentinel"
        sys_version = ""
        protocol_version = "HTTP/1.1"

        def log_message(self, *a: Any) -> None:  # silence
            pass

        # ---- guards
        def _host_ok(self) -> bool:
            host = (self.headers.get("Host") or "").lower()
            port = rt.dashboard_port
            return host in (f"127.0.0.1:{port}", f"localhost:{port}")

        def _origin_ok(self) -> bool:
            origin = self.headers.get("Origin")
            if origin is None:
                return self.headers.get("Sec-Fetch-Site", "same-origin") in ("same-origin", "none")
            return origin in (f"http://127.0.0.1:{rt.dashboard_port}", f"http://localhost:{rt.dashboard_port}")

        def _token_ok(self, supplied: str | None) -> bool:
            return bool(supplied) and hmac.compare_digest(supplied.encode(), rt.session_token.encode())

        def _send(self, status: int, body: bytes, ctype: str, extra: dict[str, str] | None = None) -> None:
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Frame-Options", "DENY")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def _json(self, status: int, obj: Any) -> None:
            self._send(status, json.dumps(obj).encode(), "application/json; charset=utf-8")

        def _csp(self, nonce: str) -> str:
            return (
                f"default-src 'none'; style-src 'nonce-{nonce}'; script-src 'nonce-{nonce}'; img-src 'self' data:; "
                "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
            )

        # ---- routes
        def do_GET(self) -> None:
            if not self._host_ok():
                return self._send(421, b"Bad host", "text/plain")
            u = urlparse(self.path)
            qs = parse_qs(u.query)
            if u.path == "/":
                if not self._token_ok((qs.get("t") or [None])[0]):
                    return self._send(403, b"Open Sentinel from its tray icon to get a valid link.", "text/plain")
                nonce = secrets.token_urlsafe(16)
                body = page_template.replace("__NONCE__", nonce).replace("__TOKEN__", rt.session_token)
                return self._send(200, body.encode(), "text/html; charset=utf-8", {"Content-Security-Policy": self._csp(nonce)})
            if u.path == "/focus":
                if not self._token_ok((qs.get("t") or [None])[0]):
                    return self._send(403, b"Open the app from its tray icon to get a valid link.", "text/plain")
                nonce = secrets.token_urlsafe(16)
                body = (focus_template.replace("__NONCE__", nonce).replace("__TOKEN__", rt.session_token)
                        .replace("__APPNAME__", html.escape(APP_NAME)))
                csp = (f"default-src 'none'; style-src 'nonce-{nonce}'; script-src 'self' 'nonce-{nonce}'; img-src 'self' data: blob:; "
                       "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'; worker-src 'none'")
                return self._send(200, body.encode(), "text/html; charset=utf-8", {"Content-Security-Policy": csp})
            if u.path == "/static/focus_audio.js":
                return self._send(200, audio_js, "application/javascript; charset=utf-8")
            if u.path == "/favicon.png":
                return self._send(200, favicon, "image/png")
            if u.path.startswith("/bg/"):
                if not self._token_ok((qs.get("t") or [None])[0]):
                    return self._send(403, b"Forbidden", "text/plain")
                data = api.focus.background_bytes(u.path[4:])
                if data is None:
                    return self._send(404, b"Not found", "text/plain")
                return self._send(200, data, "image/jpeg")
            if u.path == "/reset":
                if not self._token_ok((qs.get("t") or [None])[0]):
                    return self._send(403, b"Open Sentinel from its tray icon to get a valid link.", "text/plain")
                nonce = secrets.token_urlsafe(16)
                body = (reset_template.replace("__NONCE__", nonce).replace("__TOKEN__", rt.session_token)
                        .replace("__APPNAME__", html.escape(APP_NAME)))
                csp = (f"default-src 'none'; style-src 'nonce-{nonce}'; script-src 'self' 'nonce-{nonce}'; "
                       "media-src 'self'; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
                return self._send(200, body.encode(), "text/html; charset=utf-8", {"Content-Security-Policy": csp})
            if u.path == "/reset-sound-file":
                if not self._token_ok((qs.get("t") or [None])[0]):
                    return self._send(403, b"Forbidden", "text/plain")
                got = api.focus.reset_sound_bytes()
                if got is None:
                    return self._send(404, b"No reset sound set.", "text/plain")
                data, mime = got
                return self._send(200, data, mime, {"Accept-Ranges": "none"})
            if u.path in ("/api/state", "/api/focus"):
               return self._api("GET", u.path, {})
            self._send(404, b"Not found", "text/plain")

        def do_POST(self) -> None:
            if not self._host_ok():
                return self._send(421, b"Bad host", "text/plain")
            try:
                n = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                n = -1
            if n < 0 or n > MAX_BODY:
                return self._json(413, {"error": "Request too large."})
            raw = self.rfile.read(n) if n else b""
            try:
                body = json.loads(raw or b"{}")
                if not isinstance(body, dict):
                    raise ValueError
            except ValueError:
                return self._json(400, {"error": "Invalid JSON."})
            self._api("POST", urlparse(self.path).path, body)

        def _api(self, method: str, path: str, body: dict) -> None:
            if not self._origin_ok() or not self._token_ok(self.headers.get("X-Sentinel-Token")):
                return self._json(403, {"error": "Not authorised. Re-open Sentinel from the tray icon."})
            fn = api.routes.get((method, path))
            if fn is None:
                return self._json(404, {"error": "Unknown endpoint."})
            try:
                self._json(200, fn(body))
            except Gated as exc:
                self._json(409, {"error": str(exc), "needs_gate": True})
            except ValueError as exc:
                self._json(400, {"error": str(exc)})
            except Exception as exc:  # never leak a stack trace to the page
                self._json(500, {"error": f"{type(exc).__name__}: {exc}"})

    return Handler


class Dashboard:
    def __init__(self, rt: Runtime, ca_cer: str, port: int = 8878):
        self.rt = rt
        self.api = Api(rt, ca_cer)
        last: Exception | None = None
        self.httpd = None
        for p in list(range(port, port + 20)) + [0]:
            try:
                self.httpd = _Server(("127.0.0.1", p), BaseHTTPRequestHandler)
                break
            except OSError as exc:
                last = exc
        if self.httpd is None:
            raise OSError(f"Could not open the dashboard port: {last}")
        rt.dashboard_port = self.httpd.server_address[1]
        self.httpd.RequestHandlerClass = make_handler(rt, self.api)
        self._thread = threading.Thread(target=self.httpd.serve_forever, name="sentinel-dashboard", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()

    def url(self, fragment: str = "") -> str:
        if fragment in ("focus", "reset"):  # these sections are their own pages
            return f"http://127.0.0.1:{self.rt.dashboard_port}/{fragment}?t={self.rt.session_token}"
        return f"http://127.0.0.1:{self.rt.dashboard_port}/?t={self.rt.session_token}" + (f"#{fragment}" if fragment else "")
