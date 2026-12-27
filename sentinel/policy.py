"""Immutable decision object built from a config snapshot. Swapped atomically on change."""
from __future__ import annotations

import re
from typing import Any, Iterable

from .matcher import host_in, is_ip
from .platforms import PLATFORMS, platform_for_host

CHECK_HOST = "check.sentinel.test"
_YOUTUBE = frozenset({"youtube.com"})


class Policy:
    def __init__(self, cfg: dict[str, Any], extra_blocked: Iterable[str] = ()):
        a, y = cfg["appearance"], cfg["youtube"]
        self.enabled: bool = cfg["enabled"]
        self.scope_all: bool = a["scope"] == "all"
        self.paint_sites = frozenset(a["sites"])
        self.never = tuple(a["never_patterns"])
        yt_flags = any(v for k, v in y.items() if isinstance(v, bool))
        styles_on = any(st["enabled"] for st in cfg["custom_styles"])
        self.yt_active: bool = bool(yt_flags or y["page_effect"] != "default")
        self.page_hosts = frozenset(pg["host"] for pg in cfg["custom_pages"] if pg["enabled"])
        self.visual_on: bool = bool(a["grayscale"] or yt_flags or styles_on)
        self.social = cfg["social"]
        self._paths: dict[str, list[tuple[re.Pattern[str], str]]] = {}
        for p in PLATFORMS:
            pc = self.social.get(p["id"], {})
            rules = [(re.compile(rx, re.I), f["label"]) for f in p["features"] if pc.get("features", {}).get(f["id"]) for rx in f["paths"]]
            if rules:
                self._paths[p["id"]] = rules

    # -- host classification -------------------------------------------------
    def check_args(self, host: str) -> tuple[None, bool]:
       return None, False
    
    def never_match(self, host: str) -> bool:
        return any(p in host for p in self.never)

    def platform_active(self, host: str) -> bool:
        """True if the user switched anything on for this social site (grayscale forced on, blur, or any hide option)."""
        p = platform_for_host(host)
        if not p:
            return False
        pc = self.social.get(p["id"])
        return bool(pc and (pc["gray"] == "on" or pc["blur"] or any(pc["features"].values())))

    def path_block(self, host: str, path: str) -> str | None:
        """Label of the hide-option that blocks this page, if any."""
        p = platform_for_host(host)
        if not p or p["id"] not in self._paths or self.never_match(host):
            return None
        for rx, label in self._paths[p["id"]]:
            if rx.search(path.split("?")[0]):
                return label
        return None

    def custom_active(self, host: str) -> bool:
        """True if the user picked this site on the Pages page, or turned on a YouTube option and this is YouTube."""
        return host_in(host, self.page_hosts) or (self.yt_active and host_in(host, _YOUTUBE))

    def wants_inject(self, host: str) -> bool:
        if self.never_match(host) or is_ip(host):
            return False
        if self.platform_active(host) or self.custom_active(host):
            return True
        return self.visual_on and (self.scope_all or host_in(host, self.paint_sites))

    def explicit(self, host: str) -> bool:
       """True if the user (or the defaults) named this host. Such hosts are never exempted, whatever the TLS handshake does."""
       return host_in(host, self.paint_sites) or self.platform_active(host) or self.custom_active(host)
    
    def intercept(self, host: str) -> bool:
       """Should the proxy decrypt traffic to this host? Everything else is a blind tunnel."""
       if host == CHECK_HOST:
           return True  # the "is this browser protected?" page works even while paused
       if not self.enabled or not host or is_ip(host) or self.never_match(host):
           return False
       return self.wants_inject(host)
