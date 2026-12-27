"""A small always-on-top floating window that mirrors Focus To-Do's timer, so the countdown stays
visible while you're working in another app. Runs as its own process (started by app.py, stopped
when Sentinel quits) and never touches focus.json directly -- it's just another client of the
same local dashboard server the browser window already uses, so it can't race a save coming from
an open Focus To-Do tab.

Kept intentionally light: stdlib + tkinter (ships with the regular Windows Python install) and one
PNG from tray.py's make_icon(), polled every couple of seconds over plain HTTP on 127.0.0.1. No new
dependency, no new server-side route.

The math in compute_display()/toggle_pause() is a deliberate line-for-line port of the timer logic
in web/focus.html (phaseOf/isRunning/elapsedSec/remainingSec/updateWidget, pauseTimer/resumeTimer)
-- so the widget always agrees with what the app itself would show, and pausing from here behaves
exactly like clicking the in-app pause button.
"""
from __future__ import annotations

import copy
import json
import math
import os
import re
import time
import urllib.error
import urllib.request
from typing import Any
from urllib.parse import unquote

from .config import data_dir

POLL_MS = 1500
RUNNING_STATES = ("focus", "short", "long")


# ---------------------------------------------------------------- pure logic (unit-testable, no Tk/network)
def parse_session(session: dict[str, Any] | None) -> tuple[str, str] | None:
    """Pulls (base_url, token) out of session.json's saved URL, e.g.
    'http://127.0.0.1:PORT/?t=TOKEN' -> ('http://127.0.0.1:PORT', 'TOKEN')."""
    url = (session or {}).get("url") or ""
    m = re.match(r"^(https?://[^/]+)/[^?]*\?t=([^&#]+)", url)
    if not m:
        return None
    return m.group(1), unquote(m.group(2))


def load_endpoint() -> tuple[str, str] | None:
    """Reads the main app's session.json. None means Sentinel isn't running (or hasn't written it
    yet) -- the caller just keeps polling, it may come up at any moment."""
    path = os.path.join(data_dir(), "session.json")
    try:
        with open(path, "r", encoding="utf-8") as f:
            session = json.load(f)
    except (OSError, ValueError):
        return None
    return parse_session(session)


def compute_display(timer: dict[str, Any], settings: dict[str, Any], now_ms: float) -> dict[str, Any]:
    """Line-for-line port of phaseOf()/isRunning()/elapsedSec()/remainingSec()/updateWidget()/
    phaseLabel() in web/focus.html. Returns everything the widget needs to draw one frame."""
    state = timer.get("state", "idle")
    resume = timer.get("resume", state)
    phase = resume if state == "paused" else state
    active = state != "idle"
    running = state in RUNNING_STATES
    mode = timer.get("mode", "pomodoro")
    stopwatch_now = mode == "stopwatch" and phase == "focus"
    started_at = timer.get("startedAt") or 0
    elapsed_before = timer.get("elapsedBefore", 0)
    elapsed = 0.0 if state == "idle" else elapsed_before + ((now_ms - started_at) / 1000 if running else 0)
    total = timer.get("total", 0)
    remaining = 0.0 if stopwatch_now else max(0.0, total - elapsed)
    pomodoro_min = settings.get("pomodoro", 25)

    secs = pomodoro_min * 60 if not active else (elapsed if stopwatch_now else remaining)
    if not active:
        minutes_label = str(pomodoro_min)
    elif stopwatch_now:
        minutes_label = str(int(elapsed // 60))
    else:
        minutes_label = str(math.ceil(secs) if secs < 60 else math.ceil(secs / 60))

    if not active or stopwatch_now:
        progress = (elapsed % 3600) / 3600 if stopwatch_now else 0.0
    else:
        progress = min(1.0, elapsed / max(1, total))

    color = "#e2635a" if (phase == "focus" or not active) else "#65ab5a"
    label = ("Ready to focus" if not active else "Paused" if state == "paused" else
             {"focus": "Focus", "short": "Short break", "long": "Long break"}.get(phase, "Focus"))
    return {"minutes": minutes_label, "progress": progress, "color": color, "phase_label": label,
            "running": running, "paused": state == "paused", "active": active}


def toggle_pause(doc: dict[str, Any], now_ms: float) -> dict[str, Any]:
    """Returns a NEW doc with the timer paused or resumed -- mirrors pauseTimer()/resumeTimer() in
    web/focus.html exactly. Never mutates the input, so a failed save can't leave local state out
    of step with what actually got written."""
    doc = copy.deepcopy(doc)
    t = doc.setdefault("timer", {})
    state = t.get("state", "idle")
    if state in RUNNING_STATES:
        started_at = t.get("startedAt")
        started_at = now_ms if started_at is None else started_at
        t["elapsedBefore"] = t.get("elapsedBefore", 0) + (now_ms - started_at) / 1000
        t["resume"] = state
        t["state"] = "paused"
        t["startedAt"] = 0
    elif state == "paused":
        total = t.get("total", 0)
        t["state"] = t.get("resume", "focus")
        t["startedAt"] = now_ms
        t["endsAt"] = now_ms + max(0, total - t.get("elapsedBefore", 0)) * 1000
    return doc


# ---------------------------------------------------------------- the one bit of real network I/O
def _request(base_url: str, token: str, path: str, data: dict[str, Any] | None = None, timeout: float = 3.0) -> dict[str, Any] | None:
    body = None
    headers = {"X-Sentinel-Token": token}
    if data is not None:
        body = json.dumps(data).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(base_url + path, data=body, headers=headers, method="POST" if data is not None else "GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, OSError, ValueError, TimeoutError):
        return None


# ---------------------------------------------------------------- the actual window (not covered by unit tests)
def _position_path() -> str:
    return os.path.join(data_dir(), "widget_pos.json")


def _load_position() -> tuple[int, int] | None:
    try:
        with open(_position_path(), "r", encoding="utf-8") as f:
            p = json.load(f)
        return int(p["x"]), int(p["y"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _save_position(x: int, y: int) -> None:
    try:
        with open(_position_path(), "w", encoding="utf-8") as f:
            json.dump({"x": x, "y": y}, f)
    except OSError:
        pass


def main() -> None:
    try:
        import tkinter as tk
        from PIL import ImageTk
    except ImportError:
        return  # Tk (or Pillow's Tk helper) isn't available -- the main app works fine without this

    from .tray import make_icon

    try:
        _run(tk, ImageTk, make_icon)
    except tk.TclError:
        return  # no display to draw on (e.g. not in an interactive desktop session yet) -- skip quietly


def _run(tk: Any, ImageTk: Any, make_icon: Any) -> None:
    W, H = 180, 60
    root = tk.Tk()
    root.overrideredirect(True)
    root.attributes("-topmost", True)
    pos = _load_position()
    if pos is None:
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        pos = (sw - W - 24, sh - H - 90)  # bottom-right, clear of the system tray clock
    root.geometry(f"{W}x{H}+{pos[0]}+{pos[1]}")

    canvas = tk.Canvas(root, width=W, height=H, bg="#15161a", highlightthickness=0)
    canvas.pack(fill="both", expand=True)

    icon_img = ImageTk.PhotoImage(make_icon(size=30))
    state: dict[str, Any] = {"base_url": None, "token": None, "doc": None}
    ep = load_endpoint()
    if ep:
        state["base_url"], state["token"] = ep

    drag = {"x": 0, "y": 0, "moved": False}

    def start_drag(e: Any) -> None:
        drag["x"], drag["y"], drag["moved"] = e.x, e.y, False

    def do_drag(e: Any) -> None:
        drag["moved"] = True
        nx, ny = root.winfo_pointerx() - drag["x"], root.winfo_pointery() - drag["y"]
        root.geometry(f"+{nx}+{ny}")

    def end_drag(_e: Any) -> None:
        if drag["moved"]:
            _save_position(root.winfo_x(), root.winfo_y())

    def open_app(e: Any) -> None:
        if drag["moved"]:
            return
        if state["base_url"] and state["token"]:
            from .app import _browser_app_window
            _browser_app_window(f"{state['base_url']}/focus?t={state['token']}")

    def do_toggle(e: Any) -> None:
        if drag["moved"] or not (state["base_url"] and state["token"] and state["doc"]):
            return
        new_doc = toggle_pause(state["doc"], time.time() * 1000)
        if _request(state["base_url"], state["token"], "/api/focus", {"doc": new_doc}) is not None:
            state["doc"] = new_doc
        draw()

    def show_menu(e: Any) -> None:
        m = tk.Menu(root, tearoff=0)
        m.add_command(label="Open Sentinel", command=open_app)
        m.add_command(label="Hide floating timer", command=root.destroy)
        m.tk_popup(e.x_root, e.y_root)

    def draw() -> None:
        canvas.delete("all")
        doc = state["doc"] or {}
        disp = compute_display(doc.get("timer", {}), doc.get("settings", {}), time.time() * 1000)
        cx, cy, r = 30, H // 2, 22
        canvas.create_oval(cx - r, cy - r, cx + r, cy + r, outline="#33343a", width=4)
        if disp["progress"] > 0:
            canvas.create_arc(cx - r, cy - r, cx + r, cy + r, start=90, extent=-360 * disp["progress"],
                               style="arc", outline=disp["color"], width=4)
        canvas.create_text(cx, cy, text=disp["minutes"], fill="#ececf1", font=("Segoe UI", 13, "bold"))
        canvas.create_image(W // 2 + 6, H // 2, image=icon_img, tags=("icon",))
        bx, by = W - 26, H // 2
        canvas.create_oval(bx - 15, by - 15, bx + 15, by + 15, fill="#1c1d22", outline="#55565c", tags=("btn",))
        glyph = "▌▌" if disp["running"] else "▶"
        canvas.create_text(bx, by, text=glyph, fill="#ececf1", font=("Segoe UI", 9), tags=("btn",))
        for tag, handler in (("icon", open_app), ("btn", do_toggle)):
            canvas.tag_bind(tag, "<ButtonRelease-1>", handler)

    canvas.bind("<ButtonPress-1>", start_drag)
    canvas.bind("<B1-Motion>", do_drag)
    canvas.bind("<ButtonRelease-1>", end_drag)
    canvas.bind("<ButtonPress-3>", show_menu)

    def poll() -> None:
        try:
            if not root.winfo_exists():
                return
        except tk.TclError:
            return  # window was destroyed (e.g. "Hide floating timer") while this was scheduled
        if not (state["base_url"] and state["token"]):
            ep2 = load_endpoint()
            if ep2:
                state["base_url"], state["token"] = ep2
        if state["base_url"] and state["token"]:
            result = _request(state["base_url"], state["token"], "/api/focus")
            if result and isinstance(result.get("doc"), dict):
                state["doc"] = result["doc"]
        draw()
        root.after(POLL_MS, poll)

    poll()
    root.mainloop()


if __name__ == "__main__":
    main()
