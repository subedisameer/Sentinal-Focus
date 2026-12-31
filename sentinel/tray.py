"""System-tray icon (bottom-right of the Windows taskbar)."""
from __future__ import annotations

import math
from typing import Callable

from PIL import Image, ImageDraw

from .edition import APP_NAME

NAVY = (9, 14, 28, 255)
NAVY2 = (15, 24, 48, 255)
GREY = (140, 148, 170, 255)
ALERT = (240, 150, 40, 255)  # tray icon colour while something's actively blocked - distinct from ACCENT below
WHITE = (250, 250, 252, 255)
ACCENT = (70, 140, 235, 255)  # blue

# A shield silhouette (proportions chosen so it still reads clearly at 16x16), rounded at every
# corner and filled with a soft top-to-bottom sheen, with a small clock face in the centre -
# standing watch over the thing Sentinel is actually protecting: your time.
_SHIELD_BASE = [(128, 30), (210, 62), (210, 126), (198, 166), (128, 230), (58, 166), (46, 126), (46, 62)]


def _hand(d: ImageDraw.ImageDraw, cx: float, cy: float, angle_deg: float, length: float, width: float, color) -> None:
    """One clock hand with rounded ends (a line plus a disc capping each end)."""
    rad = math.radians(angle_deg - 90)
    ex, ey = cx + length * math.cos(rad), cy + length * math.sin(rad)
    d.line((cx, cy, ex, ey), fill=color, width=max(1, int(width)))
    r = width / 2
    d.ellipse((ex - r, ey - r, ex + r, ey + r), fill=color)


def _round_corners(points: list[tuple[float, float]], frac: float = 0.16, n: int = 14) -> list[tuple[float, float]]:
    out: list[tuple[float, float]] = []
    m = len(points)
    for i in range(m):
        p0, p1, p2 = points[i - 1], points[i], points[(i + 1) % m]
        a = (p1[0] + (p0[0] - p1[0]) * frac, p1[1] + (p0[1] - p1[1]) * frac)
        b = (p1[0] + (p2[0] - p1[0]) * frac, p1[1] + (p2[1] - p1[1]) * frac)
        for t in range(n + 1):
            tt = t / n
            x = (1 - tt) ** 2 * a[0] + 2 * (1 - tt) * tt * p1[0] + tt ** 2 * b[0]
            y = (1 - tt) ** 2 * a[1] + 2 * (1 - tt) * tt * p1[1] + tt ** 2 * b[1]
            out.append((x, y))
    return out


def _gradient_background(s: int, radius: int) -> Image.Image:
    base = Image.new("RGB", (s, s), NAVY)
    top = Image.new("RGB", (s, s), NAVY2)
    mask = Image.new("L", (s, s))
    px = mask.load()
    for y in range(s):
        v = int(255 * ((y / (s - 1)) ** 1.05))
        for x in range(s):
            px[x, y] = v
    base = Image.composite(top, base, mask)
    rounded = Image.new("L", (s, s), 0)
    ImageDraw.Draw(rounded).rounded_rectangle((0, 0, s - 1, s - 1), radius=radius, fill=255)
    out = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    out.paste(base, (0, 0), rounded)
    return out


def make_icon(color: tuple[int, int, int, int] = ACCENT, size: int = 64) -> Image.Image:
    s = 1024  # drawn large and downsampled, for clean anti-aliased edges at every target size
    im = _gradient_background(s, int(s * 0.225))
    scale = s / 256
    pts = _round_corners([(x * scale, y * scale) for x, y in _SHIELD_BASE])
    d = ImageDraw.Draw(im)
    d.polygon(pts, fill=color)
    sheen = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    ImageDraw.Draw(sheen).polygon(pts, fill=(255, 255, 255, 46))
    band = Image.new("L", (s, s), 0)
    ImageDraw.Draw(band).rectangle((0, 0, s, int(s * 0.46)), fill=255)
    im = Image.composite(Image.alpha_composite(im, sheen), im, band)
    d = ImageDraw.Draw(im)
    cx, cy = s * 0.5, s * 0.485
    r_out, ring_w = s * 0.135, int(s * 0.026)
    d.ellipse((cx - r_out, cy - r_out, cx + r_out, cy + r_out), outline=WHITE, width=ring_w)
    for angle in (0, 90, 180, 270):  # the four cardinal ticks read clearly even at tray-icon sizes
        rad = math.radians(angle - 90)
        tx, ty = cx + r_out * 0.78 * math.cos(rad), cy + r_out * 0.78 * math.sin(rad)
        d.ellipse((tx - ring_w * 0.4, ty - ring_w * 0.4, tx + ring_w * 0.4, ty + ring_w * 0.4), fill=WHITE)
    _hand(d, cx, cy, 300, r_out * 0.5, s * 0.034, WHITE)   # hour hand, toward 10 o'clock
    _hand(d, cx, cy, 70, r_out * 0.8, s * 0.024, WHITE)    # minute hand, toward 2 o'clock
    hub = s * 0.02
    d.ellipse((cx - hub, cy - hub, cx + hub, cy + hub), fill=WHITE)
    return im.resize((size, size), Image.LANCZOS)


class Tray:
    def __init__(self, status: Callable[[], tuple[str, str]], on_open: Callable[[str], None], on_quit: Callable[[], None],
                 get_autostart: Callable[[], bool], set_autostart: Callable[[bool], None], on_repair: Callable[[], None]):
        import pystray

        self._pystray = pystray
        self._status = status
        self._on_open = on_open
        self._icons = {"ok": make_icon(ACCENT), "warn": make_icon(GREY), "bad": make_icon(ALERT)}
        menu = pystray.Menu(
            pystray.MenuItem(f"Open {APP_NAME}", lambda *_: on_open(""), default=True),
            pystray.MenuItem(lambda item: self._status()[0], None, enabled=False),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Focus To-Do", lambda *_: on_open("focus")),
            pystray.MenuItem("Reset Sound\u2026", lambda *_: on_open("reset")),
            pystray.MenuItem("Pause\u2026", lambda *_: on_open("pause")),
            pystray.MenuItem("Run at startup", lambda *_: set_autostart(not get_autostart()), checked=lambda item: get_autostart()),
            pystray.MenuItem("Repair network settings", lambda *_: on_repair()),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(f"Quit {APP_NAME}\u2026", lambda *_: on_open("quit")),
        )
        self.icon = pystray.Icon(APP_NAME, self._icons["ok"], APP_NAME, menu)

    def refresh(self) -> None:
        text, level = self._status()
        self.icon.icon = self._icons.get(level, self._icons["ok"])
        self.icon.title = f"{APP_NAME} \u2013 {text}"
        try:
            self.icon.update_menu()
        except Exception:
            pass

    def notify(self, message: str, title: str | None = None) -> None:
        try:
            self.icon.notify(message, title or APP_NAME)
        except Exception:
            pass

    def run(self, setup: Callable[[], None]) -> None:
        self.icon.run(setup=lambda icon: (setattr(icon, "visible", True), setup()))

    def stop(self) -> None:
        try:
            self.icon.stop()
        except Exception:
            pass
