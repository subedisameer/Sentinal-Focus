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
