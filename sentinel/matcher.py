"""Pure helpers: host matching and text helpers."""
from __future__ import annotations

import re

_GOOGLE_CC = re.compile(r"(^|\.)google\.(?:com?\.)?[a-z]{2,3}$")
_IPV4 = re.compile(r"^\d{1,3}(?:\.\d{1,3}){3}$")




_SENSITIVE_PATH = re.compile(
    r"/(log-?in|sign-?in|sign-?up|register|checkpoint|oauth2?|authorize|auth|sso|password|reset|2fa|mfa|verify|"
    r"security|payments?|checkout|billing|wallet|bank)(/|$|\.|\?)", re.I)


def sensitive_path(path: str) -> bool:
    """Sign-in, security and payment pages never get injected code, even on a site the user listed."""
    return bool(_SENSITIVE_PATH.search(path.split("?")[0]))


def canon_host(host: str) -> str:
    """Lower-case a host, drop the trailing dot and fold Google country domains to google.com."""
    h = host.lower().rstrip(".")
    return _GOOGLE_CC.sub(r"\1google.com", h)


def host_in(host: str, entries: set[str] | frozenset[str] | dict) -> bool:
    """True if host, or any parent domain (including a bare TLD), is in entries."""
    labels = host.split(".")
    for i in range(len(labels)):
        if ".".join(labels[i:]) in entries:
            return True
    return False


def lookup_host(host: str, table: dict):
    labels = host.split(".")
    for i in range(len(labels)):
        key = ".".join(labels[i:])
        if key in table:
            return table[key]
    return None


def is_ip(host: str) -> bool:
    return bool(_IPV4.match(host)) or ":" in host
