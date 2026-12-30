import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from sentinel import winsys
from sentinel.edition import APP_NAME


def test_uninstall_entry_values():
    e = winsys.uninstall_entry("9.9.9")
    assert e["DisplayName"] == APP_NAME
    assert e["DisplayVersion"] == "9.9.9"
    assert e["Publisher"] == "RUDRA LLC."
    assert e["UninstallString"].endswith("--uninstall-app")
    assert e["QuietUninstallString"].endswith("--uninstall-app --quiet")
    assert e["NoModify"] == 1 and e["NoRepair"] == 1
    assert e["EstimatedSize"] >= 1
    assert e["InstallDate"].isdigit() and len(e["InstallDate"]) == 8
    assert os.path.isdir(e["InstallLocation"])


def test_uninstall_entry_icon_is_the_exe_itself_when_frozen_else_the_edition_asset(monkeypatch):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    try:
        assert winsys.uninstall_entry("1.0")["DisplayIcon"].endswith(",0")
    finally:
        monkeypatch.delattr(sys, "frozen", raising=False)
    assert winsys.uninstall_entry("1.0")["DisplayIcon"].endswith(".ico")


def test_register_app_is_a_no_op_for_a_compiled_build(monkeypatch):
    # A frozen build already gets its own entry from the Inno Setup installer (under its own AppId,
    # not RUN_NAME) -- writing a second one here would just show Sentinel twice in Settings > Apps.
    # IS_WINDOWS is mocked True so this actually reaches (and returns from) the frozen check, rather
    # than exiting one line earlier for being off Windows.
    monkeypatch.setattr(winsys, "IS_WINDOWS", True)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    winsys.register_app()  # must return before ever touching winreg (which doesn't exist here)


def test_uninstall_app_actions_are_safe_no_ops_off_windows():
    # This whole feature is Windows-only; every entry point must still be harmless to call elsewhere.
    assert winsys.app_registered() is False
    winsys.register_app()
    winsys.unregister_app()
    assert winsys.ask_user("Remove it?") is False
    winsys.stop_other_instances()
    winsys.delete_later(["/nonexistent/path"])


def test_downloads_dir_falls_back_to_the_plain_default_off_windows(real_downloads_dir):
    # Off Windows (and in a unit test, always) there's no real known-folder API to ask, so this
    # must fall back to the plain ~/Downloads rather than raise or return something empty.
    assert real_downloads_dir() == os.path.join(os.path.expanduser("~"), "Downloads")


def test_downloads_dir_survives_the_windows_lookup_itself_throwing(monkeypatch, real_downloads_dir):
    # Even pretending to be Windows, this environment has no real shell32/ole32 to call -- so the
    # lookup is expected to raise, and that must be swallowed down to the same safe fallback rather
    # than crash whatever asked for the Downloads folder.
    monkeypatch.setattr(winsys, "IS_WINDOWS", True)
    assert real_downloads_dir() == os.path.join(os.path.expanduser("~"), "Downloads")


def test_dashboard_window_tracking_is_a_safe_no_op_off_windows():
    # pid_is_running and close_window_by_pid are Windows-only (ctypes.windll doesn't exist
    # elsewhere); every entry point must still be harmless to call off Windows.
    assert winsys._pid_is_running(12345) is False
    assert winsys.close_window_by_pid(12345) is False
    winsys.close_previous_dashboard_window()  # must not raise


def test_dashboard_window_helpers_survive_the_real_windows_calls_throwing(monkeypatch):
    # Even pretending to be Windows, this environment has no real kernel32/user32 to call -- so the
    # calls are expected to raise, and that must be swallowed down to a safe False rather than crash
    # whatever asked (same resilience convention as downloads_dir's own Windows lookup).
    monkeypatch.setattr(winsys, "IS_WINDOWS", True)
    assert winsys._pid_is_running(12345) is False
    assert winsys.close_window_by_pid(12345) is False


def test_remember_and_close_previous_dashboard_window(tmp_path, monkeypatch):
    monkeypatch.setenv("SENTINEL_HOME", str(tmp_path))
    monkeypatch.setattr(winsys, "IS_WINDOWS", True)

    # Nothing recorded yet -> nothing to do, no crash.
    winsys.close_previous_dashboard_window()

    winsys.remember_dashboard_pid(4242)
    with open(os.path.join(str(tmp_path), winsys._DASHBOARD_PID_FILE), encoding="utf-8") as f:
        assert json.load(f) == {"pid": 4242}

    # Recorded PID is still running -> ask it (specifically) to close.
    close_calls = []
    monkeypatch.setattr(winsys, "_pid_is_running", lambda pid: pid == 4242)
    monkeypatch.setattr(winsys, "close_window_by_pid", lambda pid: close_calls.append(pid))
    winsys.close_previous_dashboard_window()
    assert close_calls == [4242]

    # Recorded PID has already exited on its own -> nothing to close, no call made.
    close_calls.clear()
    monkeypatch.setattr(winsys, "_pid_is_running", lambda pid: False)
    winsys.close_previous_dashboard_window()
    assert close_calls == []


def test_close_previous_dashboard_window_ignores_a_garbled_or_missing_record(tmp_path, monkeypatch):
    monkeypatch.setenv("SENTINEL_HOME", str(tmp_path))
    monkeypatch.setattr(winsys, "IS_WINDOWS", True)
    close_calls = []
    monkeypatch.setattr(winsys, "close_window_by_pid", lambda pid: close_calls.append(pid))

    winsys.close_previous_dashboard_window()  # file doesn't exist at all
    assert close_calls == []

    with open(os.path.join(str(tmp_path), winsys._DASHBOARD_PID_FILE), "w", encoding="utf-8") as f:
        f.write("{not json")
    winsys.close_previous_dashboard_window()  # corrupt file
    assert close_calls == []
