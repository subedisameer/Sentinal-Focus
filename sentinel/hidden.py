"""Pages Sentinel shows itself: a hidden-by-your-settings page and the browser check page."""
from __future__ import annotations

import html
import secrets
from typing import Any

from .theme import ACCENTS

_BASE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex,nofollow"><meta name="referrer" content="no-referrer"><title>{title}</title>
<style nonce="{nonce}">:root{{color-scheme:dark;--acc:{acc};--acc2:{acc2};--on:{on}}}
*{{box-sizing:border-box}}html,body{{margin:0;min-height:100%;background:#0a0e1a}}
body{{font:17px/1.6 "Segoe UI Variable Text","Segoe UI",system-ui,sans-serif;color:#eaf0ff;display:grid;place-items:center;min-height:100vh;padding:28px;
background:radial-gradient(900px 520px at 50% -10%,color-mix(in srgb,var(--acc) 22%,#0a0e1a) 0,transparent 65%),#0a0e1a}}
main{{width:min(560px,100%);text-align:center}}
.badge{{width:68px;height:68px;margin:0 auto 22px;border-radius:20px;display:grid;place-items:center;background:color-mix(in srgb,var(--acc) 16%,transparent);border:1px solid color-mix(in srgb,var(--acc) 45%,transparent)}}
.badge svg{{width:34px;height:34px;color:var(--acc2)}}
h1{{font:600 30px/1.2 "Iowan Old Style","Palatino Linotype",Georgia,serif;margin:0 0 10px;color:var(--acc2)}}
p{{margin:0 0 10px;color:#a8b4d2}}.kv{{margin:22px auto 0;text-align:left;border:1px solid #26314d;border-radius:14px;padding:6px 18px;background:#101729}}
.kv div{{display:flex;justify-content:space-between;gap:16px;padding:10px 0;border-top:1px solid #1f2a45}}.kv div:first-child{{border-top:0}}.kv span{{color:#8c9abd}}.kv b{{font-weight:600;text-align:right}}
button{{margin-top:22px;font:600 16px "Segoe UI",sans-serif;border:0;border-radius:12px;padding:13px 26px;cursor:pointer;background:var(--acc);color:var(--on)}}
button:focus-visible{{outline:3px solid var(--acc2);outline-offset:3px}}</style></head><body><main>{body}</main>{script}</body></html>"""

_SHIELD = '<div class="badge"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z"/>{inner}</svg></div>'


def _render(cfg: dict[str, Any], title: str, body: str, script: str = "") -> tuple[str, str]:
    acc, acc2, on = ACCENTS.get(cfg["ui"]["accent"], ACCENTS["teal"])
    nonce = secrets.token_urlsafe(16)
    return _BASE.format(title=html.escape(title), nonce=nonce, acc=acc, acc2=acc2, on=on, body=body,
                        script=f'<script nonce="{nonce}">{script}</script>' if script else ""), nonce


def csp(nonce: str) -> str:
    return (f"default-src 'none'; style-src 'nonce-{nonce}'; script-src 'nonce-{nonce}'; img-src data:; "
            "base-uri 'none'; form-action 'none'; frame-ancestors 'none'")


def render_hidden(cfg: dict[str, Any], label: str, app_name: str) -> tuple[str, str]:
    body = (_SHIELD.format(inner='<path d="M9 9l6 6M15 9l-6 6"/>') + f"<h1>Hidden by your settings</h1><p>{html.escape(label)}.</p>"
            f"<p>This page is switched off in {html.escape(app_name)}. You can change that on the Social page.</p>"
            '<button id="b" type="button">Go back</button>')
    script = "document.getElementById('b').addEventListener('click',function(){if(history.length>1){history.back();setTimeout(function(){location.replace('about:blank')},700)}else{location.replace('about:blank')}})"
    return _render(cfg, "Hidden by your settings", body, script)


def render_check(cfg: dict[str, Any], app_name: str, browser: str, state: str) -> tuple[str, str]:
    rows = "".join(f"<div><span>{html.escape(k)}</span><b>{html.escape(v)}</b></div>" for k, v in
                   (("Browser", browser), ("Protection", state), ("Certificate", "Trusted (this page loaded securely)")))
    body = (_SHIELD.format(inner='<path d="M8.500 12.500l2.500 2.500 4.500-5"/>') + f"<h1>This browser is protected</h1>"
            f"<p>{html.escape(app_name)} is handling this browser's traffic, including private windows opened with the same browser.</p>"
            f'<div class="kv">{rows}</div>')
    return _render(cfg, "Sentinel check", body)
