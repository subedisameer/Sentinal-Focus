"""Wires everything together: engine, dashboard, tray, system integration and clean shutdown."""
from __future__ import annotations

import atexit
import json
import os
import signal
import subprocess
import sys
import threading
import time
import webbrowser
from datetime import datetime

from . import __version__, winsys
from .config import data_dir


def widget_launch_command(executable: str, frozen: bool) -> list[str]:
    """How to start the floating widget as its own process, from either distribution shape:
    - Frozen (PyInstaller): `executable` IS SentinelGuard.exe/SentinelFocus.exe - there's no
      separate interpreter to hand a module name to, so the only way to get the widget's code
      running in a new process is to re-launch that same .exe with a flag it recognizes.
    - From source: `executable` is python.exe/pythonw.exe, which understands -m perfectly well.
    Kept as its own function (no subprocess, no sys.frozen check inside it) so the frozen-vs-source
    branch is covered by a plain unit test instead of only ever being exercised by an actual
    compiled build.
    """
    return [executable, "--widget"] if frozen else [executable, "-m", "sentinel.widget"]


def blueprint_ping_due(now: datetime, last_pinged: str) -> bool:
    """True once a day, from 22:00 local time onward, for the 'plan tomorrow' nudge. Checked by
    hour rather than exact minute, since the watch loop only ticks every 20 seconds and a precise
    22:00:00 match could be missed entirely; "any time from 22:00 to midnight, once" is what the
    person actually wants, not a specific second."""
    return now.hour >= 22 and now.strftime("%Y-%m-%d") != last_pinged


def firefox_needs_enable(status: dict) -> bool:
    """True when winsys.firefox_status() shows a Firefox profile that isn't covered yet - a brand
    new profile (just-installed or just-opened-for-the-first-time Firefox), or one that predates
    Sentinel ever running. Pulled out as its own function so the "did setup miss a profile"
    decision is unit-testable without needing a whole App instance and real Windows calls."""
    return bool(status.get("profiles")) and status.get("enabled", 0) < status["profiles"]
from .dashboard import Dashboard
from .browserlock import BrowserLock, WinRegistry
from .edition import APP_NAME
from .engine import Engine
from .runtime import Runtime

_cleanup_lock = threading.Lock()
_cleaned = False


def _autoopen_marker_fires_today(home: str) -> bool:
    """True the first time this is called on a given calendar day for this data folder, False after."""
    path = os.path.join(home, "autoopen.json")
    today = time.strftime("%Y-%m-%d")
    try:
        with open(path, "r", encoding="utf-8") as f:
            last = json.load(f).get("date", "")
    except (OSError, ValueError, KeyError):
        last = ""
    if last == today:
        return False
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"date": today}, f)
    except OSError:
        pass
    return True


def _browser_app_window(url: str) -> None:
    """Open the dashboard in a chromeless app window (Edge/Chrome), falling back to the default
    browser. Two things kept in mind from a real incident where this window got stuck (invisible
    cursor, un-closable, no trace in Task Manager -- almost certainly Windows' own DWM leaving a
    "ghost" of a window behind after its process died or hung, which no app can fully prevent):
    - A dedicated profile folder (--user-data-dir), separate from the user's own browsing profile,
      so this window's process never shares a process pool with -- and so never gets disturbed by --
      whatever the user's regular Edge/Chrome is doing (an update, a relaunch, a crash elsewhere).
      This also makes its process reliably identifiable, which the next point depends on.
    - Before opening a new one, ask any previous dashboard window we (or the floating widget, which
      calls this independently) already launched to close first, so repeatedly opening the
      dashboard never silently piles up extra browser processes next to ones still running.
    - --disable-sync, so this window's underlying browser process never offers to sign the user into
      their Microsoft/Google account or sync their real browsing data -- that offer can otherwise
      appear here even in a fresh, isolated profile, because it's driven by the Windows-level signed-in
      account, not by anything stored in this profile folder. This can't guarantee every Edge-authored
      popup is suppressed (Edge adds new ones over time), but it addresses the sync/account-linking
      ones, which are what make this window look and feel like a browser instead of this app."""
    if winsys.IS_WINDOWS:
        winsys.close_previous_dashboard_window()
        candidates = []
        for env in ("PROGRAMFILES(X86)", "PROGRAMFILES", "LOCALAPPDATA"):
            base = os.environ.get(env)
            if base:
                candidates += [os.path.join(base, "Microsoft", "Edge", "Application", "msedge.exe"),
                               os.path.join(base, "Google", "Chrome", "Application", "chrome.exe")]
        profile_dir = os.path.join(data_dir(), "dashboard-profile")
        for exe in candidates:
            if os.path.exists(exe):
                try:
                    proc = subprocess.Popen(
                        [exe, f"--app={url}", "--window-size=1180,820", f"--user-data-dir={profile_dir}",
                         "--no-first-run", "--no-default-browser-check", "--disable-sync"],
                        creationflags=0x08000000)
                    winsys.remember_dashboard_pid(proc.pid)
                    return
                except OSError:
                    continue
    webbrowser.open(url)


class App:
    def __init__(self, headless: bool = False):
        self.rt = Runtime()
        self.headless = headless
        self.engine = Engine(self.rt)
        self.lock = BrowserLock(WinRegistry()) if winsys.IS_WINDOWS else None
        self.dashboard: Dashboard | None = None
        self.tray = None
        self.widget_proc: subprocess.Popen | None = None
        self._stop = threading.Event()
        self._proxy_was_ours = False  # tracks whether *we* last set the Windows proxy -- see apply_system()

    # ---------------------------------------------------------------- system state
    def apply_system(self) -> None:
        """Keep Windows' proxy setting in step with reality: on only when the engine runs and the certificate is trusted."""
        if not winsys.IS_WINDOWS:
            return
        try:
            sysconf = self.rt.config()["system"]
            want = (self.rt.engine_running and sysconf["manage_proxy"] and sysconf["protection_enabled"]
                    and winsys.cert_installed(self.engine.ca_cert_path))
            ours_now = winsys.proxy_is_ours(self.engine.port)
            if want and self._proxy_was_ours and not ours_now:
                # We had it set, and now it's not pointing at us anymore -- nobody else does this,
                # so the user must have turned it off themselves in Windows Settings. Respect that:
                # treat it the same as if they'd turned protection off here, rather than silently
                # putting it back within the next tick, which would just be fighting the user.
                cfg = self.rt.config()
                cfg["system"]["protection_enabled"] = False
                self.rt.update_config(cfg)  # re-enters apply_system(); safe (see tests)
                want = False
                if self.tray:
                    self.tray.notify("You turned the Windows proxy off, so Sentinel protection is now off. "
                                     "Turn it back on from Sentinel's System page.")
            if want and not ours_now:
                winsys.set_proxy(self.engine.port)
                ours_now = winsys.proxy_is_ours(self.engine.port)
            elif not want and winsys.proxy_is_ours():
                # Broad check here (any 127.0.0.1:* proxy, not just our current port) rather than
                # winsys.proxy_is_ours(self.engine.port): a previous instance that got killed
                # non-gracefully (Task Manager, crash, power loss) while protection was on, followed
                # by a restart on a *different* port, would otherwise leave a stale proxy entry this
                # loop could never recognize as ours to heal -- it would just sit broken until the
                # user ran repair.bat. restore_proxy() already uses this same broad check internally
                # (it's what the graceful-shutdown and repair.bat paths rely on), so this just makes
                # the live watch loop as capable of self-healing as those already are.
                winsys.restore_proxy()
                ours_now = False
            self._proxy_was_ours = bool(want and ours_now)
            if want:
                # Firefox keeps its own certificate trust setting rather than using Windows', so it
                # needs this one extra step. Checked here too (not just once during setup) so a
                # Firefox installed - or opened for the very first time, which is when its profile
                # folder actually gets created - *after* setup still ends up covered on its own,
                # within one tick of this loop, instead of silently working everywhere except Firefox.
                if firefox_needs_enable(winsys.firefox_status()):
                    winsys.firefox_enable(True)
            if self.lock:
                sc = self.rt.config()["system"]
                up = self.rt.engine_running
                self.lock.apply(self.engine.port, sc["lock_browsers"] and up, sc["block_private_windows"] and up)
        except Exception as exc:
            self.rt.engine_error = f"System setup: {exc}"
        if self.tray:
            self.tray.refresh()

    def _check_blueprint_ping(self) -> None:
        """Once a day, from 22:00 onward, nudge the person to set tomorrow's Daily Blueprint --
        fired from here (not Focus To-Do's own page) so it still happens even if that tab isn't
        open. Reads focus.json for the on/off choice (that's where the rest of Focus To-Do's
        settings live), but keeps its own "already pinged today" marker in config.json instead of
        writing it back into focus.json -- that file gets wholly overwritten by the browser tab on
        every save, so a value only this loop ever sets would otherwise race with that."""
        if not winsys.IS_WINDOWS or not self.tray:  # no tray (e.g. headless) means nowhere to show it
            return
        from .focusdata import FocusStore
        if not FocusStore(self.rt.home).load()["settings"]["blueprintPing"]:
            return
        cfg = self.rt.config()
        now = datetime.now()
        if blueprint_ping_due(now, cfg["system"]["blueprint_last_pinged"]):
            cfg["system"]["blueprint_last_pinged"] = now.strftime("%Y-%m-%d")
            self.rt.update_config(cfg)
            self.tray.notify("Two minutes now sets a day you don't have to think your way through tomorrow.",
                              "Plan tomorrow's blueprint")

    def status(self) -> tuple[str, str]:
        rt = self.rt
        if not rt.policy.enabled:
            return "Protection off", "bad"
        if rt.paused_until > time.time():
            return f"Paused for {int((rt.paused_until - time.time()) / 60) + 1} min", "warn"
        if not rt.engine_running:
            return "Engine stopped", "bad"
        if winsys.IS_WINDOWS and not rt.config()["system"]["protection_enabled"]:
            return "Protection off (click to turn on)", "warn"
        if winsys.IS_WINDOWS and not winsys.proxy_is_ours(self.engine.port):
            return "Setup unfinished", "warn"
        return "Protection active", "ok"

    # ---------------------------------------------------------------- lifecycle
    def open_dashboard(self, fragment: str = "") -> None:
        if self.dashboard:
            _browser_app_window(self.dashboard.url(fragment))

    def _should_autoopen_focus(self) -> bool:
        """True once per calendar day, so a normal start-up (including from autostart) brings
        Focus To-Do's Today list to the front without popping a window on every single relaunch."""
        return _autoopen_marker_fires_today(data_dir())

    def repair(self) -> None:
        cfg = self.rt.config()
        cfg["system"]["protection_enabled"] = False  # remembered, so the next autostart launch stays off too
        self.rt.update_config(cfg)
        winsys.restore_proxy(force_off=True)
        if self.lock:
            self.lock.remove()
        if self.tray:
            self.tray.notify("Network settings restored. Re-open Sentinel's System page to switch protection back on.")

    def shutdown(self, *_a) -> None:
        global _cleaned
        with _cleanup_lock:
            if _cleaned:
                return
            _cleaned = True
        try:
            if self.lock:
                self.lock.remove()
            winsys.restore_proxy()
        finally:
            for fn in (self._stop_widget, self.engine.stop, lambda: self.dashboard and self.dashboard.stop(), lambda: self.tray and self.tray.stop()):
                try:
                    fn()
                except Exception:
                    pass
            self._stop.set()

    def _start_widget(self) -> None:
        """Launches the floating mini-timer as its own small process (see widget.py for why it's
        separate). Best-effort: if it can't start for any reason, Sentinel itself is unaffected --
        this is a nice-to-have, not core to the app."""
        if self.headless or not winsys.IS_WINDOWS or not self.rt.config()["system"]["floating_widget"]:
            return
        try:
            flags = subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0
            cmd = widget_launch_command(sys.executable, frozen=getattr(sys, "frozen", False))
            self.widget_proc = subprocess.Popen(cmd, creationflags=flags)
        except Exception:
            self.widget_proc = None

    def _stop_widget(self) -> None:
        if self.widget_proc and self.widget_proc.poll() is None:
            try:
                self.widget_proc.terminate()
            except Exception:
                pass

    def _write_session(self) -> None:
        """Lets a second launch find this instance. Lives in the user's private data folder."""
        path = os.path.join(data_dir(), "session.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"url": self.dashboard.url() if self.dashboard else "", "pid": os.getpid()}, f)
        if os.name != "nt":
            os.chmod(path, 0o600)

    def run(self) -> int:
        rt = self.rt
        rt.on_quit = self.shutdown
        rt.on_system_change = self.apply_system
        atexit.register(self.shutdown)
        for sig in (signal.SIGINT, signal.SIGTERM, getattr(signal, "SIGBREAK", None)):
            if sig is not None:
                try:
                    signal.signal(sig, self.shutdown)
                except (ValueError, OSError):
                    pass
        try:
            self.engine.start()
        except Exception as exc:
            winsys.tell_user(f"{APP_NAME} could not start its engine: {exc}")
            return 2
        winsys.first_run_setup()
        self.dashboard = Dashboard(rt, self.engine.ca_cert_path)
        self.dashboard.start()
        self._write_session()
        self._start_widget()
        self.apply_system()
        first_run = not winsys.IS_WINDOWS or not winsys.cert_installed(self.engine.ca_cert_path)

        if self.headless:
            print(f"{APP_NAME} {__version__} running. Proxy 127.0.0.1:{self.engine.port}. Dashboard: {self.dashboard.url()}")
            try:
                while not self._stop.is_set():
                    time.sleep(0.5)
            except KeyboardInterrupt:
                self.shutdown()
            return 0

        from .tray import Tray
        self.tray = Tray(self.status, self.open_dashboard, self.shutdown,
                         winsys.autostart_enabled, winsys.set_autostart, self.repair)
        # Lets pages served by the dashboard (Focus To-Do's timer, mainly) raise a real tray
        # notification instead of a browser Notification -- the native one shows this app's own
        # name and icon, rather than Edge's and the local page's bare address.
        rt.on_notify = lambda title, body: self.tray.notify(body, title)

        def after_start() -> None:
            if first_run:
                self.open_dashboard("system")
            elif self._should_autoopen_focus():
                self.open_dashboard("focus")
            else:
                self.tray.notify(f"{APP_NAME} is running. Find it in the tray, bottom right.")
            threading.Thread(target=self._watch, daemon=True).start()

        self.tray.run(after_start)
        self.shutdown()
        return 0

    def _watch(self) -> None:
        """Refresh the tray icon and keep system state honest (e.g. paused, certificate removed)."""
        while not self._stop.is_set():
            try:
                self.apply_system()
            except Exception:
                pass
            try:
                self._check_blueprint_ping()
            except Exception:
                pass
            self._stop.wait(20)
