import os
import sys
import tempfile
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from sentinel import app as app_module


def test_autoopen_marker_fires_once_per_day(monkeypatch):
    with tempfile.TemporaryDirectory() as d:
        monkeypatch.setattr(app_module.time, "strftime", lambda fmt: "2026-12-13")
        assert app_module._autoopen_marker_fires_today(d) is True
        # Same day, same data folder: must not fire again (no repeated pop-ups on relaunch).
        assert app_module._autoopen_marker_fires_today(d) is False
        assert app_module._autoopen_marker_fires_today(d) is False

        # A new calendar day: fires again.
        monkeypatch.setattr(app_module.time, "strftime", lambda fmt: "2026-12-14")
        assert app_module._autoopen_marker_fires_today(d) is True
        assert app_module._autoopen_marker_fires_today(d) is False


def test_autoopen_marker_survives_corrupt_file(monkeypatch):
    with tempfile.TemporaryDirectory() as d:
        monkeypatch.setattr(app_module.time, "strftime", lambda fmt: "2026-12-13")
        with open(os.path.join(d, "autoopen.json"), "w", encoding="utf-8") as f:
            f.write("{not json")
        assert app_module._autoopen_marker_fires_today(d) is True


def test_widget_launch_command_differs_for_a_frozen_exe_vs_running_from_source():
    # From source: python.exe/pythonw.exe understands -m fine.
    assert app_module.widget_launch_command("pythonw.exe", frozen=False) == ["pythonw.exe", "-m", "sentinel.widget"]
    # Compiled (PyInstaller): "pythonw.exe" here is actually SentinelGuard.exe itself - there's no
    # interpreter to hand "-m sentinel.widget" to, so it has to be re-launched with a flag instead.
    assert app_module.widget_launch_command("SentinelGuard.exe", frozen=True) == ["SentinelGuard.exe", "--widget"]


def test_browser_app_window_closes_any_previous_one_first_and_uses_its_own_profile(monkeypatch, tmp_path):
    # Real incident this guards against: a dashboard window got stuck (invisible cursor, unclosable,
    # not even in Task Manager). A dedicated --user-data-dir keeps this window's process from
    # sharing a pool with the user's own browsing Edge/Chrome, and closing any previous one we
    # launched before opening a new one stops repeated opens from silently piling up stale processes.
    monkeypatch.setenv("SENTINEL_HOME", str(tmp_path))
    monkeypatch.setattr(app_module.winsys, "IS_WINDOWS", True)
    monkeypatch.setenv("PROGRAMFILES", "C:\\Program Files")
    monkeypatch.delenv("PROGRAMFILES(X86)", raising=False)
    monkeypatch.delenv("LOCALAPPDATA", raising=False)
    edge_path = os.path.join("C:\\Program Files", "Microsoft", "Edge", "Application", "msedge.exe")
    monkeypatch.setattr(app_module.os.path, "exists", lambda p: p == edge_path)

    calls = []
    monkeypatch.setattr(app_module.winsys, "close_previous_dashboard_window", lambda: calls.append("close_previous"))
    monkeypatch.setattr(app_module.winsys, "remember_dashboard_pid", lambda pid: calls.append(("remember", pid)))

    class FakeProc:
        pid = 777

    popen_args = []

    def fake_popen(args, **kw):
        popen_args.append(args)
        calls.append("popen")
        return FakeProc()

    monkeypatch.setattr(app_module.subprocess, "Popen", fake_popen)

    app_module._browser_app_window("http://127.0.0.1:8878/focus?t=abc")

    # Closes any previous window before launching a new one, not after.
    assert calls == ["close_previous", "popen", ("remember", 777)]

    args = popen_args[0]
    assert args[0] == edge_path
    assert args[1] == "--app=http://127.0.0.1:8878/focus?t=abc"
    assert any(a.startswith("--user-data-dir=") for a in args)
    assert "--no-first-run" in args
    assert "--no-default-browser-check" in args
    assert "--disable-sync" in args


def test_blueprint_ping_due_fires_once_per_day_from_10pm():
    before_10 = datetime(2026, 12, 26, 21, 59)
    at_10 = datetime(2026, 12, 26, 22, 0)
    late = datetime(2026, 12, 26, 23, 45)
    assert app_module.blueprint_ping_due(before_10, "") is False
    assert app_module.blueprint_ping_due(at_10, "") is True
    assert app_module.blueprint_ping_due(late, "") is True
    assert app_module.blueprint_ping_due(late, "2026-12-26") is False  # already pinged today
    assert app_module.blueprint_ping_due(late, "2026-12-25") is True  # a new day


def _make_app(d, monkeypatch):
    monkeypatch.setenv("SENTINEL_HOME", d)
    monkeypatch.setattr(app_module.winsys, "IS_WINDOWS", False)  # keep __init__'s self.lock at None (needs real winreg)
    a = app_module.App(headless=True)
    monkeypatch.setattr(app_module.winsys, "IS_WINDOWS", True)  # apply_system() re-reads this fresh every call
    monkeypatch.setattr(app_module.winsys, "cert_installed", lambda *_a, **_k: True)
    monkeypatch.setattr(app_module.winsys, "firefox_status", lambda: {"profiles": 0, "enabled": 0})
    monkeypatch.setattr(app_module.winsys, "firefox_enable", lambda *_a, **_k: None)
    a.rt.engine_running = True
    cfg = a.rt.config()
    cfg["system"]["manage_proxy"] = True
    cfg["system"]["protection_enabled"] = True
    a.rt.update_config(cfg)
    notes = []
    a.tray = type("FakeTray", (), {"notify": lambda self, msg, title=None: notes.append(msg), "refresh": lambda self: None})()
    return a, notes


def test_turning_off_the_windows_proxy_by_hand_is_treated_as_turning_protection_off(monkeypatch):
    # (a) from the spec: proxy set at start-up, user switches it off in Windows Settings, two more
    # ticks of the watch loop -> stays off, protection_enabled persisted False, exactly one notice.
    with tempfile.TemporaryDirectory() as d:
        a, notes = _make_app(d, monkeypatch)
        set_calls = []
        monkeypatch.setattr(app_module.winsys, "set_proxy", lambda port: set_calls.append(port))
        monkeypatch.setattr(app_module.winsys, "restore_proxy", lambda *_a, **_k: None)

        monkeypatch.setattr(app_module.winsys, "proxy_is_ours", lambda *_a, **_k: True)
        a.apply_system()  # start-up tick: already ours, nothing to do
        assert a._proxy_was_ours is True
        assert set_calls == []

        monkeypatch.setattr(app_module.winsys, "proxy_is_ours", lambda *_a, **_k: False)
        a.apply_system()
        a.apply_system()

        assert set_calls == []  # never silently put back
        assert a.rt.config()["system"]["protection_enabled"] is False
        assert notes == ["You turned the Windows proxy off, so Sentinel protection is now off. "
                          "Turn it back on from Sentinel's System page."]


def test_proxy_off_at_startup_with_protection_wanted_is_set_once(monkeypatch):
    # (b) from the spec: protection on and proxy off at start-up (ordinary first run, nothing the
    # user did) -> set once, no "you turned it off" notice.
    with tempfile.TemporaryDirectory() as d:
        a, notes = _make_app(d, monkeypatch)
        set_calls = []
        monkeypatch.setattr(app_module.winsys, "set_proxy", lambda port: set_calls.append(port))
        monkeypatch.setattr(app_module.winsys, "restore_proxy", lambda *_a, **_k: None)
        monkeypatch.setattr(app_module.winsys, "proxy_is_ours", lambda *_a, **_k: bool(set_calls))

        a.apply_system()

        assert set_calls == [a.engine.port]
        assert a.rt.config()["system"]["protection_enabled"] is True
        assert notes == []


def test_a_stale_proxy_on_a_different_port_is_healed_even_though_its_not_our_current_port(monkeypatch):
    # A previous instance got killed non-gracefully (Task Manager, crash, power loss) while
    # protection was on, then this instance started up on a *different* port. The registry proxy
    # is still pointing at that old, now-dead port -- not our current one -- but apply_system()
    # must still recognize it as ours to heal when protection is off, the same way restore_proxy()
    # itself already would.
    with tempfile.TemporaryDirectory() as d:
        a, notes = _make_app(d, monkeypatch)
        cfg = a.rt.config()
        cfg["system"]["protection_enabled"] = False  # protection off -> cleanup branch, not set branch
        a.rt.update_config(cfg)

        restore_calls = []
        monkeypatch.setattr(app_module.winsys, "restore_proxy", lambda *_a, **_k: restore_calls.append(1))
        monkeypatch.setattr(app_module.winsys, "set_proxy", lambda port: (_ for _ in ()).throw(AssertionError("should not set")))
        # Exact-port check says "not ours" (different port); broad (no-port) check says "ours".
        monkeypatch.setattr(app_module.winsys, "proxy_is_ours", lambda port=None: port is None)

        a.apply_system()

        assert restore_calls == [1]


def test_check_blueprint_ping_fires_once_a_day_and_respects_the_focus_toggle(monkeypatch):
    from sentinel.focusdata import FocusStore

    with tempfile.TemporaryDirectory() as d:
        a, notes = _make_app(d, monkeypatch)

        class FixedNow(datetime):
            @classmethod
            def now(cls, tz=None):
                return datetime(2026, 12, 26, 22, 30)
        monkeypatch.setattr(app_module, "datetime", FixedNow)

        a._check_blueprint_ping()
        assert notes == ["Two minutes now sets a day you don't have to think your way through tomorrow."]
        assert a.rt.config()["system"]["blueprint_last_pinged"] == "2026-12-26"

        notes.clear()
        a._check_blueprint_ping()  # same day, already pinged -> nothing more
        assert notes == []

        # Turning the Focus To-Do setting off stops it, even on what would otherwise be a new day.
        FocusStore(a.rt.home).save({"settings": {"blueprintPing": False}})
        cfg = a.rt.config()
        cfg["system"]["blueprint_last_pinged"] = "2026-12-25"
        a.rt.update_config(cfg)
        a._check_blueprint_ping()
        assert notes == []


def test_firefox_needs_enable_catches_a_profile_setup_missed():
    # No Firefox on this machine at all: nothing to do.
    assert app_module.firefox_needs_enable({"profiles": 0, "enabled": 0}) is False
    # Everything already covered (the normal steady state, checked every 20s): no-op.
    assert app_module.firefox_needs_enable({"profiles": 1, "enabled": 1}) is False
    # A second profile (or Firefox installed/opened for the first time after setup_all ran) that
    # isn't covered yet: this is the gap this check exists to close.
    assert app_module.firefox_needs_enable({"profiles": 2, "enabled": 1}) is True
    assert app_module.firefox_needs_enable({"profiles": 1, "enabled": 0}) is True
