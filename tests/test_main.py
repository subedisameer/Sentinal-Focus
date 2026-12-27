import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from sentinel import __main__ as main_module
from sentinel import winsys


def _patch_clean(monkeypatch, calls):
    monkeypatch.setattr(winsys, "stop_other_instances", lambda: calls.append("stop"))
    monkeypatch.setattr(main_module, "_remove_browser_policies", lambda: calls.append("browser_policies"))
    monkeypatch.setattr(winsys, "restore_proxy", lambda **k: calls.append("restore_proxy"))
    monkeypatch.setattr(winsys, "remove_cert", lambda cer: (calls.append("remove_cert"), (True, ""))[1])
    monkeypatch.setattr(winsys, "set_autostart", lambda on: calls.append(("set_autostart", on)))
    monkeypatch.setattr(winsys, "remove_shortcuts", lambda: calls.append("remove_shortcuts"))
    monkeypatch.setattr(winsys, "firefox_enable", lambda on: calls.append(("firefox_enable", on)))
    monkeypatch.setattr(winsys, "unregister_app", lambda: calls.append("unregister_app"))


def test_pre_update_stops_others_and_restores_proxy_but_nothing_more(monkeypatch, tmp_path):
    # install.bat's cleanup step before a fresh install/update. It must do exactly two things, in
    # this order (killing first is what stops a still-running old copy from re-applying the proxy
    # a moment later) -- and nothing else from _clean_system()'s heavier reset (no forgotten
    # protection choice, no removed browser policies/shortcuts/autostart/cert).
    monkeypatch.setenv("SENTINEL_HOME", str(tmp_path))
    calls = []
    monkeypatch.setattr(winsys, "stop_other_instances", lambda: calls.append("stop"))
    monkeypatch.setattr(winsys, "restore_proxy", lambda **k: calls.append(("restore_proxy", k)))
    monkeypatch.setattr(main_module, "_remove_browser_policies", lambda: calls.append("browser_policies"))
    monkeypatch.setattr(main_module, "_forget_protection_choice", lambda: calls.append("forget_choice"))

    assert main_module.main(["--pre-update"]) == 0

    assert calls == ["stop", ("restore_proxy", {"force_off": True})]


def test_clean_system_stops_other_instances_before_touching_anything_else(monkeypatch, tmp_path):
    monkeypatch.setenv("SENTINEL_HOME", str(tmp_path))
    calls = []
    _patch_clean(monkeypatch, calls)

    ok, msg = main_module._clean_system()

    assert (ok, msg) == (True, "")
    assert calls[0] == "stop"  # a still-running copy must be stopped before we touch the proxy/cert
    assert calls == ["stop", "browser_policies", "restore_proxy", "remove_cert",
                      ("set_autostart", False), "remove_shortcuts", ("firefox_enable", False), "unregister_app"]


def test_cancelling_the_first_confirm_changes_nothing(monkeypatch, tmp_path):
    monkeypatch.setenv("SENTINEL_HOME", str(tmp_path))
    calls = []
    _patch_clean(monkeypatch, calls)
    monkeypatch.setattr(winsys, "ask_user", lambda msg: False)
    deleted, told = [], []
    monkeypatch.setattr(winsys, "delete_later", lambda paths: deleted.extend(paths))
    monkeypatch.setattr(winsys, "tell_user", lambda msg: told.append(msg))

    assert main_module.uninstall_app(quiet=False) == 0

    assert calls == []  # _clean_system() never even ran
    assert deleted == []
    assert told == []


def test_yes_to_settings_deletes_data_dir_only_and_keeps_the_source_folder(monkeypatch, tmp_path):
    monkeypatch.setenv("SENTINEL_HOME", str(tmp_path))
    calls = []
    _patch_clean(monkeypatch, calls)
    answers = iter([True, True])  # "remove Sentinel?" -> yes, "delete settings?" -> yes
    monkeypatch.setattr(winsys, "ask_user", lambda msg: next(answers))
    deleted = []
    monkeypatch.setattr(winsys, "delete_later", lambda paths: deleted.extend(paths))
    monkeypatch.setattr(winsys, "tell_user", lambda msg: None)
    monkeypatch.setattr(sys, "frozen", False, raising=False)  # running from source in this test

    assert main_module.uninstall_app(quiet=False) == 0

    assert calls[0] == "stop"  # _clean_system() did run this time
    from sentinel.config import data_dir
    assert deleted == [data_dir()]  # only the data folder -- never a program-files path when not frozen


def test_frozen_and_yes_to_both_deletes_data_dir_and_program_files(monkeypatch, tmp_path):
    monkeypatch.setenv("SENTINEL_HOME", str(tmp_path))
    calls = []
    _patch_clean(monkeypatch, calls)
    monkeypatch.setattr(winsys, "ask_user", lambda msg: True)  # yes to everything
    deleted = []
    monkeypatch.setattr(winsys, "delete_later", lambda paths: deleted.extend(paths))
    monkeypatch.setattr(winsys, "tell_user", lambda msg: None)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    # os.path is the host's own (POSIX in this sandbox), so a fake path uses its separator, not a
    # literal Windows one -- only dirname(sys.executable) being included is what's under test here.
    monkeypatch.setattr(sys, "executable", "/fake/Program Files/Sentinel/SentinelGuard.exe", raising=False)

    assert main_module.uninstall_app(quiet=False) == 0

    from sentinel.config import data_dir
    assert deleted == [data_dir(), "/fake/Program Files/Sentinel"]


def test_quiet_mode_cleans_up_but_never_asks_or_deletes(monkeypatch, tmp_path):
    monkeypatch.setenv("SENTINEL_HOME", str(tmp_path))
    calls = []
    _patch_clean(monkeypatch, calls)
    asked = []
    monkeypatch.setattr(winsys, "ask_user", lambda msg: asked.append(msg) or True)
    deleted, told = [], []
    monkeypatch.setattr(winsys, "delete_later", lambda paths: deleted.extend(paths))
    monkeypatch.setattr(winsys, "tell_user", lambda msg: told.append(msg))

    assert main_module.uninstall_app(quiet=True) == 0

    assert calls[0] == "stop"  # system integration is still undone
    assert asked == []  # nobody there to ask
    assert deleted == []  # never destructive with no one to confirm it
    assert told == []
