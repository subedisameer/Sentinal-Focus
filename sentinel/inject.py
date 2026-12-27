"""Builds the HTML injected into pages and rewrites Content-Security-Policy so it can run."""
from __future__ import annotations

import base64
import json
import os
import re
from typing import Any

from .matcher import host_in
from .platforms import platform_for_host

_WEB = os.path.join(os.path.dirname(__file__), "web")
_JS_TEMPLATE: str | None = None
MARKER = "data-sentinel"

SEARCH_BOX = [
    'input[type="search"]', 'input[name="q"]', 'textarea[name="q"]', 'input[name="search_query"]',
    'input[name="query"]', 'input[name="p"]', 'input[name="text"]', 'input[name="wd"]', 'input[name="search"]',
    'form[role="search"]', '[role="search"]', 'ytd-searchbox', 'yt-searchbox', '#search-form',
]
POPUP = ['[role="listbox"]', '.sbsb_a', '.sbsb_b', 'ul.sbct']

YT_RULES = {
    "hide_shorts": [
        "ytd-rich-shelf-renderer[is-shorts]", "ytd-reel-shelf-renderer", 'ytd-guide-entry-renderer:has(a[title="Shorts"])',
        'ytd-mini-guide-entry-renderer[aria-label="Shorts"]', 'ytd-rich-item-renderer:has(a[href^="/shorts/"])',
        'ytd-video-renderer:has(a[href^="/shorts/"])', 'ytd-grid-video-renderer:has(a[href^="/shorts/"])',
        'yt-lockup-view-model:has(a[href^="/shorts/"])', 'ytd-compact-video-renderer:has(a[href^="/shorts/"])',
        "grid-shelf-view-model", 'ytd-rich-section-renderer:has(ytd-rich-shelf-renderer[is-shorts])',
        'yt-tab-shape[tab-title="Shorts"]',
    ],
    "hide_home_feed": [
        'ytd-browse[page-subtype="home"] ytd-rich-grid-renderer', 'ytd-browse[page-subtype="home"] #contents.ytd-rich-grid-renderer',
    ],
    "hide_chips": ["ytd-feed-filter-chip-bar-renderer", "#chips-wrapper", "yt-chip-cloud-renderer"],
    "hide_related": ["#related", "ytd-watch-next-secondary-results-renderer", "#secondary.ytd-watch-flexy"],
    "hide_comments": ["ytd-comments#comments", "#comments.ytd-watch-flexy"],
    "hide_end_cards": [
        ".ytp-ce-element", ".ytp-endscreen-content", ".ytp-endscreen-previous", ".ytp-endscreen-next",
        ".videowall-endscreen", ".ytp-pause-overlay", ".ytp-suggested-action",
    ],
    "hide_guide_extras": [
        'ytd-guide-section-renderer:has(a[title="Trending"])', 'ytd-guide-entry-renderer:has(a[title="Explore"])',
        'ytd-guide-entry-renderer:has(a[title="Trending"])', 'ytd-guide-entry-renderer:has(a[title="Shopping"])',
        'ytd-guide-entry-renderer:has(a[title="Music"])', 'ytd-guide-entry-renderer:has(a[title="Live"])',
        'ytd-guide-entry-renderer:has(a[title="Gaming"])', 'ytd-guide-entry-renderer:has(a[title="News"])',
        'ytd-guide-entry-renderer:has(a[title="Sports"])', 'ytd-guide-entry-renderer:has(a[title="Learning"])',
        "ytd-guide-section-renderer:has(a[href^='/premium'])", "ytd-guide-renderer #footer",
    ],
    "hide_topbar_buttons": ["ytd-masthead #buttons ytd-notification-topbar-button-renderer", "ytd-masthead ytd-topbar-menu-button-renderer#create-icon", "ytd-masthead #voice-search-button"],
}

THUMBS = [
    "ytd-thumbnail img", "yt-thumbnail-view-model img", ".yt-core-image", "ytd-playlist-thumbnail img",
    "ytd-moving-thumbnail-renderer img", ".ytp-videowall-still-image", "ytd-moving-thumbnail-renderer video",
]


def yt_css(y: dict[str, Any]) -> str:
    parts: list[str] = []
    for flag, selectors in YT_RULES.items():
        if y.get(flag):
            parts.append(",".join(selectors) + "{display:none!important}")
    if y.get("blur_player"):
        px = int(y["blur_px"])
        parts.append(f"#movie_player video{{filter:blur({px}px)!important;transition:filter .2s}}"
                     "#movie_player:hover video,#movie_player:focus-within video{filter:none!important}")
    if y.get("blur_thumbnails"):
        blur = int(y["blur_px"])
        parts.append(",".join(THUMBS) + f"{{filter:blur({blur}px)!important;transition:filter .2s}}")
        parts.append(",".join(f"{t}:hover" for t in THUMBS) + "{filter:none!important}")
    return "\n".join(parts)


def _js_template() -> str:
    global _JS_TEMPLATE
    if _JS_TEMPLATE is None:
        with open(os.path.join(_WEB, "inject.js"), "r", encoding="utf-8") as f:
            _JS_TEMPLATE = f.read()
    return _JS_TEMPLATE


def safe_json(obj: Any) -> str:
    """JSON that is safe to embed inside a <script> element."""
    return (
        json.dumps(obj, separators=(",", ":"), ensure_ascii=True)
        .replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    )


def _css_safe(css: str) -> str:
    return re.sub(r"</(style)", r"<\\/\1", css, flags=re.I)


def new_nonce() -> str:
    return base64.b64encode(os.urandom(16)).decode()


def style_hosts_match(host: str, hosts: list[str]) -> bool:
    return (not hosts) or host_in(host, set(hosts))


def platform_css(plat: dict[str, Any], pc: dict[str, Any]) -> str:
    parts: list[str] = []
    for f in plat["features"]:
        if not pc["features"].get(f["id"]):
            continue
        if f["css"]:
            parts.append(",".join(f["css"]) + "{display:none!important}")
        if f["home_css"]:
            parts.append(",".join("html[data-sentinel-home] " + sel for sel in f["home_css"]) + "{display:none!important}")
    if pc["blur"]:
        px = int(pc["blur_px"])
        parts.append(f"[data-sentinel-blur]{{filter:blur({px}px)!important;transition:filter .2s}}[data-sentinel-blur]:hover{{filter:none!important}}")
    return "\n".join(parts)


def build_injection(cfg: dict[str, Any], host: str, nonce: str, check_params: list[str] | None, check_enabled: bool) -> str:
    a, y = cfg["appearance"], cfg["youtube"]
    is_yt = host_in(host, {"youtube.com"})
    plat = platform_for_host(host)
    pc = cfg["social"].get(plat["id"]) if plat else None
    in_list = a["scope"] == "all" or host_in(host, set(a["sites"]))
    gray_on = bool(a["grayscale"] and in_list)
    if pc and pc["gray"] != "default":
        gray_on = pc["gray"] == "on"
    css_chunks: list[str] = []
    if gray_on:
        css_chunks.append(f"*:fullscreen{{filter:grayscale({a['intensity'] / 100:.2f})!important}}")
    if is_yt:
        css_chunks.append(yt_css(y))
    if plat and pc:
        css_chunks.append(platform_css(plat, pc))
    for st in cfg["custom_styles"]:
        if st["enabled"] and st["css"].strip() and style_hosts_match(host, st["hosts"]):
            css_chunks.append(st["css"])
    rules: list[dict[str, Any]] = []   # grey / blur / none rules for this site, chosen by the user; the longest matching path wins
    if is_yt and y["page_effect"] != "default":
        rules.append({"p": "/", "e": y["page_effect"], "g": y["page_grey"], "b": y["page_blur"], "k": bool(a["keep_search_color"])})
    for pg in cfg["custom_pages"]:
        if pg["enabled"] and host_in(host, {pg["host"]}):
            rules.append({"p": pg["path"] or "/", "e": pg["effect"], "g": pg["grey_pct"], "b": pg["blur_px"], "k": pg["keep_search"]})
    site: dict[str, Any] = {"home": [], "cover": [], "blur": {"on": False}}
    if plat and pc:
        site["home"] = plat["home"]
        site["blur"] = {"on": bool(pc["blur"])}
        for f in plat["features"]:
            if pc["features"].get(f["id"]):
                site["cover"] += [{"re": rx, "msg": f["label"]} for rx in f["paths"]]
    conf = {
        "gray": {
            "on": gray_on, "i": a["intensity"], "dim": a["dim"], "keep": bool(a["keep_search_color"]),
            "search": SEARCH_BOX, "popup": POPUP, "user": a["keep_selectors"],
        },
        "yt": {"noAutoplay": bool(is_yt and y["disable_autoplay"])},
        "site": site,
        "pages": rules,
    }
    js = _js_template().replace("/*__CONFIG__*/null", safe_json(conf))
    css = _css_safe("\n".join(c for c in css_chunks if c))
    out = ""
    if css:
        out += f'<style nonce="{nonce}" {MARKER}>{css}</style>'
    out += f'<script nonce="{nonce}" {MARKER}>{js}</script>'
    return out


_HEAD = re.compile(rb"<head[^>]*>", re.I)


def inject_into_html(html: str, payload: str) -> str:
    if MARKER in html[:200_000]:
        return html
    m = re.search(r"<head[^>]*>", html, re.I)
    if m:
        return html[: m.end()] + payload + html[m.end():]
    m = re.search(r"<html[^>]*>", html, re.I)
    if m:
        return html[: m.end()] + payload + html[m.end():]
    m = re.match(r"\s*<!doctype[^>]*>", html, re.I)
    if m:
        return html[: m.end()] + payload + html[m.end():]
    return payload + html


# ------------------------------------------------------------------ CSP rewriting

def _patch_directive(tokens: list[str], nonce: str) -> list[str]:
    low = [t.lower() for t in tokens[1:]]
    has_guard = any(t.startswith("'nonce-") or t.startswith("'sha") or t == "'strict-dynamic'" for t in low)
    if "'unsafe-inline'" in low and not has_guard:
        return tokens  # inline already allowed
    out = [tokens[0]] + [t for t in tokens[1:] if t.lower() != "'none'"]
    out.append(f"'nonce-{nonce}'")
    return out


def add_nonce_to_csp(value: str, nonce: str) -> str:
    """Allow our inline <script>/<style> (and only those) by adding a per-response nonce."""
    policies = []
    for policy in value.split(","):
        directives = [d.split() for d in policy.split(";") if d.strip()]
        index = {d[0].lower(): i for i, d in enumerate(directives)}
        patched: set[int] = set()
        for chain in (("script-src-elem", "script-src", "default-src"), ("style-src-elem", "style-src", "default-src")):
            for name in chain:
                if name in index:
                    i = index[name]
                    if i not in patched:
                        directives[i] = _patch_directive(directives[i], nonce)
                        patched.add(i)
                    break
        policies.append("; ".join(" ".join(d) for d in directives))
    return ", ".join(policies)
