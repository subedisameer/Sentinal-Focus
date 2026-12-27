"""Shared in-process state used by the proxy addon, the dashboard and the tray."""
from __future__ import annotations

import os
import secrets
import threading
import time
from typing import Any, Callable

from .config import ConfigStore, data_dir
from .policy import Policy

GATE_WINDOW = 10 * 60




def browser_name(ua: str) -> str | None:
    if "Edg/" in ua or "EdgA/" in ua or "EdgiOS/" in ua:
        return "Microsoft Edge"
    if "OPR/" in ua:
        return "Opera"
    if "Vivaldi/" in ua:
        return "Vivaldi"
    if "Firefox/" in ua:
        return "Firefox"
    if "Chrome/" in ua:
        return "Chrome, Brave or another Chromium browser"
    if "Safari/" in ua:
        return "Safari"
    return None


class Runtime:
    def __init__(self, home: str | None = None):
        self.home = home or data_dir()
        os.makedirs(self.home, exist_ok=True)
        self.store = ConfigStore(os.path.join(self.home, "config.json"))
        self.lock = threading.RLock()
        self.session_token = secrets.token_urlsafe(32)
        self.proxy_port: int | None = None
        self.dashboard_port: int | None = None
        self.engine_running = False
        self.engine_error: str | None = None
        self.tls_failures: list[float] = []
        self._browsers: dict[str, float] = {}
        self.paused_until = 0.0
        self._gates: dict[str, float] = {}
        self.policy = Policy(self.store.get())
        self.on_quit: Callable[[], None] | None = None
        self.on_system_change: Callable[[], None] | None = None
        self.on_notify: Callable[[str, str], None] | None = None

    # ---------------------------------------------------------------- desktop notifications
    def notify(self, title: str, body: str) -> None:
        """A native tray notification (shows as this app, with its own icon) rather than one raised
        from inside a browser window, which Windows/Edge would show as coming from "127.0.0.1" -
        technically accurate (it IS a local page) but reads as an unrelated website, not this app.
        """
        if self.on_notify:
            self.on_notify(title, body)

    # ---------------------------------------------------------------- browsers seen using the proxy
    def note_browser(self, ua: str) -> None:
        name = browser_name(ua or "")
        if name:
            self._browsers[name] = time.time()

    def browsers_seen(self) -> list[dict[str, Any]]:
        now = time.time()
        return [{"name": n, "ago": int(now - t)} for n, t in sorted(self._browsers.items(), key=lambda kv: -kv[1]) if now - t < 6 * 3600]

    # ---------------------------------------------------------------- config
    def config(self) -> dict[str, Any]:
        return self.store.get()

    def update_config(self, raw: Any) -> dict[str, Any]:
        cfg = self.store.replace(raw)
        with self.lock:
            self.policy = Policy(cfg)
        if self.on_system_change:
            self.on_system_change()
        return cfg

    # ---------------------------------------------------------------- pause / enable
    def active(self) -> bool:
        return self.policy.enabled and time.time() >= self.paused_until

    def pause_for(self, minutes: int) -> None:
        self.paused_until = time.time() + max(1, min(240, int(minutes))) * 60

    def resume(self) -> None:
        self.paused_until = 0.0

    # ---------------------------------------------------------------- cooling-off gates
    def gate_request(self, kind: str) -> int:
        wait = self.config()["safety"]["cooldown_seconds"]
        with self.lock:
            self._gates[kind] = time.time() + wait
        return wait

    def gate_confirm(self, kind: str) -> bool:
        with self.lock:
            ready = self._gates.get(kind)
            now = time.time()
            if ready is None or now < ready - 0.5 or now > ready + GATE_WINDOW:
                return False
            del self._gates[kind]
            return True

