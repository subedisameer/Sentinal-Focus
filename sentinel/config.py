"""Configuration: location on disk, defaults, strict sanitising and atomic persistence.

Every value that enters the config (from disk, from the dashboard, from an imported
backup) goes through ``sanitize`` so the rest of the program can trust its shape.
"""
from __future__ import annotations

import copy
import json
import os
import re
import tempfile
import threading
import uuid
from typing import Any, Callable

from .edition import DATA_FOLDER
from .platforms import PLATFORMS
from .theme import ACCENTS, THEMES


APP_NAME = DATA_FOLDER


def data_dir() -> str:
    override = os.environ.get("SENTINEL_HOME")
    if override:
        base = override
    elif os.name == "nt":
        base = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~\\AppData\\Local"), DATA_FOLDER)
    else:
        base = os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"), DATA_FOLDER.lower())
    os.makedirs(base, exist_ok=True)
    return base


def atomic_write(path: str, data: str | bytes, private: bool = True) -> None:
    mode = "wb" if isinstance(data, bytes) else "w"
    d = os.path.dirname(path) or "."
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=d, prefix=".tmp-")
    try:
        with os.fdopen(fd, mode, **({} if mode == "wb" else {"encoding": "utf-8"})) as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        if private and os.name != "nt":
            os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


# --------------------------------------------------------------------------- defaults



DEFAULT_PAINT_SITES = ["youtube.com"]   # only YouTube is grey out of the box; add more on Appearance or the Pages page

# Versions before 2 shipped this long list. A config that still has it is cleaned up once, keeping only YouTube
# plus anything the user added themselves.
_OLD_DEFAULT_PAINT_SITES = frozenset([
    "youtube.com", "google.com", "bing.com", "duckduckgo.com", "search.brave.com", "reddit.com", "x.com",
    "twitter.com", "facebook.com", "instagram.com", "pinterest.com", "tumblr.com", "wikipedia.org",
    "tiktok.com", "linkedin.com", "threads.net", "threads.com", "snapchat.com", "twitch.tv", "bsky.app", "quora.com",
])

# Hosts containing any of these fragments are never decrypted (sign-in, banking, mail, payments).
DEFAULT_NEVER = [
    "accounts.", "login", "signin", "sign-in", "auth", "sso.", "secure.", "bank", "pay", "wallet",
    "esewa", "khalti", "fonepay", "connectips", "mail.", "drive.google", "docs.google", "myaccount.",
    "passwords.", "1password", "bitwarden", "lastpass", "gov.",
]

DEFAULTS: dict[str, Any] = {
    "version": 2,
    "enabled": True,
    "appearance": {
        "grayscale": True,
        "intensity": 100,
        "dim": 0,
        "keep_search_color": True,
        "keep_selectors": [],
        "scope": "listed",
        "sites": DEFAULT_PAINT_SITES,
        "never_patterns": DEFAULT_NEVER,
    },
    "youtube": {
        "hide_shorts": True,
        "hide_home_feed": False,
        "hide_chips": False,
        "hide_related": False,
        "hide_comments": False,
        "hide_end_cards": True,
        "disable_autoplay": True,
        "blur_thumbnails": False,
        "blur_px": 10,
        "blur_player": False,
        "hide_guide_extras": False,
        "hide_topbar_buttons": False,
        "page_effect": "default",
        "page_grey": 100,
        "page_blur": 8,
    },
    "safety": {
        "cooldown_seconds": 45,
    },
    "system": {"manage_proxy": True, "protection_enabled": False, "lock_browsers": False, "block_private_windows": False, "floating_widget": True,
               "blueprint_last_pinged": ""},
    "ui": {"theme": "black", "accent": "red"},
    "social": {
        p["id"]: {"gray": "default", "blur": False, "blur_px": 12, "features": {f["id"]: False for f in p["features"]}}
        for p in PLATFORMS
    },
    "custom_pages": [],
    "custom_styles": [],
}

SCOPES = ("listed", "all")
GRAY_MODES = ("default", "on", "off")
EFFECTS = ("grey", "blur", "both", "none")
YT_EFFECTS = ("default",) + EFFECTS

# --------------------------------------------------------------------------- sanitising helpers

_HOST_RE = re.compile(r"^[a-z0-9](?:[a-z0-9.-]{0,251}[a-z0-9])?$")
_NEVER_RE = re.compile(r"^[a-z0-9.-]{2,60}$")
_SELECTOR_BAD = re.compile(r"[{}<>\\;]")


def clean_host(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    s = value.strip().lower()
    s = re.sub(r"^[a-z]+://", "", s)
    s = s.split("/")[0].split("?")[0].split("#")[0].split("@")[-1]
    s = re.sub(r":\d+$", "", s).strip(".")
    if s.startswith("*."):
        s = s[2:]
    s = s.lstrip(".")
    return s if _HOST_RE.match(s) and ".." not in s else None


def _b(v: Any, d: bool) -> bool:
    return bool(v) if isinstance(v, (bool, int)) else d


def _i(v: Any, d: int, lo: int, hi: int) -> int:
    try:
        n = int(v)
    except (TypeError, ValueError):
        return d
    return max(lo, min(hi, n))


def _s(v: Any, d: str, maxlen: int) -> str:
    return v.replace("\x00", "")[:maxlen] if isinstance(v, str) else d


def _enum(v: Any, d: str, allowed: tuple[str, ...]) -> str:
    return v if isinstance(v, str) and v in allowed else d


def _list(v: Any, d: list, maxn: int, fn: Callable[[Any], Any]) -> list:
    if not isinstance(v, list):
        return list(d)
    out: list = []
    seen = set()
    for item in v:
        x = fn(item)
        if x is None or x in seen:
            continue
        seen.add(x)
        out.append(x)
        if len(out) >= maxn:
            break
    return out


def _text_item(maxlen: int) -> Callable[[Any], str | None]:
    def f(x: Any) -> str | None:
        if not isinstance(x, str):
            return None
        x = x.replace("\x00", "").strip()
        return x[:maxlen] if x else None
    return f




def _never(x: Any) -> str | None:
    if not isinstance(x, str):
        return None
    t = x.strip().lower()
    return t if _NEVER_RE.match(t) else None


def _selector(x: Any) -> str | None:
    t = _text_item(200)(x)
    return t if t and not _SELECTOR_BAD.search(t) else None




_PATH_RE = re.compile(r"^/[A-Za-z0-9/_\-.~%:@!$&'()*+,=]*$")


def _path(v: Any) -> str:
    if not isinstance(v, str):
        return ""
    s = v.strip().split("?")[0].split("#")[0]
    if s in ("", "/"):
        return ""
    if not s.startswith("/"):
        s = "/" + s
    s = s.rstrip("/")[:120]
    return s if _PATH_RE.match(s) else ""


def _pages(v: Any) -> list[dict]:
    """Pages (a whole site, or part of one) the user chose to grey or blur."""
    if not isinstance(v, list):
        return []
    out = []
    for item in v[:100]:
        if not isinstance(item, dict):
            continue
        host = clean_host(item.get("host"))
        if not host:
            continue
        out.append({
            "id": re.sub(r"[^a-z0-9-]", "", str(item.get("id", "")).lower())[:40] or uuid.uuid4().hex[:12],
            "host": host,
            "path": _path(item.get("path")),
            "effect": _enum(item.get("effect"), "grey", EFFECTS),
            "grey_pct": _i(item.get("grey_pct"), 100, 10, 100),
            "blur_px": _i(item.get("blur_px"), 10, 2, 40),
            "keep_search": _b(item.get("keep_search"), True),
            "enabled": _b(item.get("enabled"), True),
        })
    return out


def _styles(v: Any) -> list[dict]:
    if not isinstance(v, list):
        return []
    out = []
    for item in v[:60]:
        if not isinstance(item, dict):
            continue
        sid = re.sub(r"[^a-z0-9-]", "", str(item.get("id", "")).lower())[:40] or uuid.uuid4().hex[:12]
        out.append({
            "id": sid,
            "name": _s(item.get("name"), "Untitled style", 80).strip() or "Untitled style",
            "enabled": _b(item.get("enabled"), True),
            "hosts": _list(item.get("hosts"), [], 40, clean_host),
            "css": _s(item.get("css"), "", 200_000),
        })
    return out


def _migrate_sites(sites: Any, version: Any) -> Any:
    """Older configs listed many sites as grey by default (including Google). Drop those, keep YouTube and the user's own."""
    if not isinstance(sites, list) or (isinstance(version, int) and version >= 2):
        return sites
    kept = []
    for s in sites:
        h = clean_host(s)
        if h == "youtube.com" or (h and h not in _OLD_DEFAULT_PAINT_SITES):
            kept.append(s)
    return kept


def _social(v: Any) -> dict[str, Any]:
    v = v if isinstance(v, dict) else {}
    out: dict[str, Any] = {}
    for p in PLATFORMS:
        r = v.get(p["id"]) if isinstance(v.get(p["id"]), dict) else {}
        rf = r.get("features") if isinstance(r.get("features"), dict) else {}
        out[p["id"]] = {
            "gray": _enum(r.get("gray"), "default", GRAY_MODES),
            "blur": _b(r.get("blur"), False),
            "blur_px": _i(r.get("blur_px"), 12, 2, 40),
            "features": {f["id"]: _b(rf.get(f["id"]), False) for f in p["features"]},
        }
    return out




def sanitize(raw: Any) -> dict[str, Any]:
    """Return a complete, validated config. Unknown keys are dropped; bad values fall back."""
    D = DEFAULTS
    raw = raw if isinstance(raw, dict) else {}
    a = raw.get("appearance") if isinstance(raw.get("appearance"), dict) else {}
    y = raw.get("youtube") if isinstance(raw.get("youtube"), dict) else {}
    s = raw.get("safety") if isinstance(raw.get("safety"), dict) else {}
    sy = raw.get("system") if isinstance(raw.get("system"), dict) else {}
    ui = raw.get("ui") if isinstance(raw.get("ui"), dict) else {}
    da, dy, ds = D["appearance"], D["youtube"], D["safety"]
    out = {
        "version": 2,
        "enabled": _b(raw.get("enabled"), D["enabled"]),
        "appearance": {
            "grayscale": _b(a.get("grayscale"), da["grayscale"]),
            "intensity": _i(a.get("intensity"), da["intensity"], 10, 100),
            "dim": _i(a.get("dim"), da["dim"], 0, 60),
            "keep_search_color": _b(a.get("keep_search_color"), da["keep_search_color"]),
            "keep_selectors": _list(a.get("keep_selectors"), da["keep_selectors"], 30, _selector),
            "scope": _enum(a.get("scope"), da["scope"], SCOPES),
            "sites": _list(_migrate_sites(a.get("sites"), raw.get("version")), da["sites"], 500, clean_host),
            "never_patterns": _list(a.get("never_patterns"), da["never_patterns"], 200, _never),
        },
        "youtube": {
            **{k: _b(y.get(k), dy[k]) for k in dy if isinstance(dy[k], bool)},
            "blur_px": _i(y.get("blur_px"), dy["blur_px"], 2, 40),
            "page_effect": _enum(y.get("page_effect"), "default", YT_EFFECTS),
            "page_grey": _i(y.get("page_grey"), dy["page_grey"], 10, 100),
            "page_blur": _i(y.get("page_blur"), dy["page_blur"], 2, 40),
        },
        "safety": {
            "cooldown_seconds": _i(s.get("cooldown_seconds"), ds["cooldown_seconds"], 0, 600),
        },
        "system": {
            "manage_proxy": _b(sy.get("manage_proxy"), D["system"]["manage_proxy"]),
            # Whether Sentinel is allowed to switch the Windows proxy on right now. This is the
            # user's own explicit, persisted choice -- it defaults to False (even for a config
            # that predates this field) so a fresh install or an upgrade never turns the system
            # proxy on by itself. It only becomes True when the user clicks "Turn protection on"
            # (or runs the one-click setup), and it stays False after they turn it off, so a
            # later autostart launch does not silently switch it back on.
            "protection_enabled": _b(sy.get("protection_enabled"), False),
            "lock_browsers": _b(sy.get("lock_browsers"), False),
            "block_private_windows": _b(sy.get("block_private_windows"), False),
            # Small always-on-top mini timer that floats over other windows, so the Pomodoro
            # countdown stays visible while you're working in something else. On by default since
            # that's the point of it; a restart is needed after switching this (it's spawned once
            # at startup, not watched live).
            "floating_widget": _b(sy.get("floating_widget"), True),
            # Internal bookkeeping only (no UI toggle): the local date (YYYY-MM-DD) the evening
            # "plan tomorrow" notification last fired, so it fires once a day, not every 20 seconds
            # after 10pm. Deliberately kept here (config.json) rather than in focus.json, since the
            # Focus To-Do browser tab overwrites the whole of focus.json on every save -- a value
            # only this background loop ever writes would otherwise race with that.
            "blueprint_last_pinged": _s(sy.get("blueprint_last_pinged"), "", 10),
        },
        "ui": {
            "theme": _enum(ui.get("theme"), "black", THEMES),
            "accent": _enum(ui.get("accent"), "red", tuple(ACCENTS)),
        },
        "social": _social(raw.get("social")),
        "custom_pages": _pages(raw.get("custom_pages")),
        "custom_styles": _styles(raw.get("custom_styles")),
    }
    return out


class ConfigStore:
    """Thread-safe config holder with atomic persistence."""

    def __init__(self, path: str | None = None):
        self.path = path or os.path.join(data_dir(), "config.json")
        self._lock = threading.RLock()
        self._cfg = self._load()

    def _load(self) -> dict[str, Any]:
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                return sanitize(json.load(f))
        except FileNotFoundError:
            cfg = sanitize({})
            self._save(cfg)
            return cfg
        except (OSError, ValueError):
            # Corrupt file: keep a copy for the user and start from defaults.
            try:
                os.replace(self.path, self.path + ".corrupt")
            except OSError:
                pass
            cfg = sanitize({})
            self._save(cfg)
            return cfg

    def _save(self, cfg: dict[str, Any]) -> None:
        atomic_write(self.path, json.dumps(cfg, indent=2, ensure_ascii=False))

    def get(self) -> dict[str, Any]:
        with self._lock:
            return copy.deepcopy(self._cfg)

    def replace(self, raw: Any) -> dict[str, Any]:
        cfg = sanitize(raw)
        with self._lock:
            self._cfg = cfg
            self._save(cfg)
            return copy.deepcopy(cfg)
