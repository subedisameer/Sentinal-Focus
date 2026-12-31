import os
import sys
import tempfile
import urllib.error
import urllib.request

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from sentinel import winsys
from sentinel.dashboard import Api, Dashboard, Gated, _favicon_bytes
from sentinel.tray import make_icon
from sentinel.matcher import sensitive_path
from sentinel.runtime import Runtime


def make(tmp):
    rt = Runtime(tmp)
    cfg = rt.config()
    cfg["safety"]["cooldown_seconds"] = 0
    rt.update_config(cfg)
    return rt, Api(rt, "ca.cer")


def pass_gate(rt, kind):
    rt.gate_request(kind)
    rt._gates[kind] -= 5  # pretend the cooling-off wait has elapsed


def test_state_has_what_the_ui_needs():
    with tempfile.TemporaryDirectory() as d:
        rt, api = make(d)
        s = api.state({})
        for key in ("version", "edition", "app_name", "platforms", "browsers_seen", "check_url", "config", "engine", "system", "paused_for"):
            assert key in s
        assert len(s["platforms"]) >= 14 and "selector" not in repr(s["platforms"]).lower()


def test_pause_and_turning_off_need_the_cooling_off_step():
    with tempfile.TemporaryDirectory() as d:
        rt, api = make(d)
        with pytest.raises(ValueError):
            api.pause({"minutes": 5})
        with pytest.raises(ValueError):
            api.protection({"on": False})
        pass_gate(rt, "pause")
        assert api.pause({"minutes": 5})["paused_for"] > 0
        assert not rt.gate_confirm("pause")                       # a pass is single-use
        pass_gate(rt, "disable")
        assert api.protection({"on": False})["config"]["enabled"] is False
        assert api.protection({"on": True})["config"]["enabled"] is True   # turning it back on is never gated


def test_switching_protection_off_through_settings_is_blocked():
    with tempfile.TemporaryDirectory() as d:
        rt, api = make(d)
        cfg = rt.config()
        cfg["enabled"] = False
        with pytest.raises(ValueError):
            api.save_config({"config": cfg})


def test_system_actions_that_weaken_coverage_are_gated(monkeypatch):
    calls = []
    monkeypatch.setattr(winsys, "IS_WINDOWS", True)
    monkeypatch.setattr(winsys, "restore_proxy", lambda force_off=False: calls.append("proxy_off"))
    monkeypatch.setattr(winsys, "remove_cert", lambda p: (calls.append("remove_cert") or (True, "")))
    monkeypatch.setattr(winsys, "set_autostart", lambda on: calls.append(f"autostart:{on}"))
    monkeypatch.setattr(winsys, "health", lambda *a, **k: {"supported": True})
    with tempfile.TemporaryDirectory() as d:
        rt, api = make(d)
        for body in ({"action": "remove_cert"}, {"action": "proxy_off"}, {"action": "autostart", "on": False}):
            with pytest.raises(Gated):
                api.system(body)
        assert calls == []                                          # nothing happened without the pause
        api.system({"action": "autostart", "on": True})            # strengthening is free
        assert calls == ["autostart:True"]
        pass_gate(rt, "weaken")
        api.system({"action": "proxy_off"})
        assert calls[-1] == "proxy_off"


def test_one_click_setup_does_every_step(monkeypatch):
    calls = []
    monkeypatch.setattr(winsys, "IS_WINDOWS", True)
    monkeypatch.setattr(winsys, "cert_installed", lambda p: False)
    monkeypatch.setattr(winsys, "install_cert", lambda p: (calls.append("cert") or (True, "")))
    monkeypatch.setattr(winsys, "set_autostart", lambda on: calls.append("autostart"))
    monkeypatch.setattr(winsys, "create_shortcuts", lambda desktop=False: (calls.append("shortcuts") or (True, "")))
    monkeypatch.setattr(winsys, "firefox_status", lambda: {"profiles": 1, "enabled": 0})
    monkeypatch.setattr(winsys, "firefox_enable", lambda on: calls.append("firefox"))
    monkeypatch.setattr(winsys, "health", lambda *a, **k: {"supported": True})
    with tempfile.TemporaryDirectory() as d:
        rt, api = make(d)
        rt.on_system_change = lambda: calls.append("proxy")
        api.system({"action": "setup_all"})
        assert calls == ["cert", "autostart", "shortcuts", "firefox", "proxy"]
        monkeypatch.setattr(winsys, "install_cert", lambda p: (False, "declined"))
        calls.clear()
        with pytest.raises(ValueError):
            api.system({"action": "setup_all"})
        assert calls == []                                          # stops at the first failure


def test_protection_defaults_off_and_is_not_silently_reenabled(monkeypatch):
    """Regression test for a real bug: the app used to switch the Windows proxy on every single
    launch (including from autostart) with no per-session consent, and turning it off from the
    dashboard did not survive a restart. protection_enabled must now be a persisted, explicit
    choice that a fresh process load (simulating the next autostart launch) still honours."""
    monkeypatch.setattr(winsys, "IS_WINDOWS", True)
    monkeypatch.setattr(winsys, "cert_installed", lambda p: True)
    monkeypatch.setattr(winsys, "set_proxy", lambda port: None)
    monkeypatch.setattr(winsys, "restore_proxy", lambda *a, **k: None)
    monkeypatch.setattr(winsys, "health", lambda *a, **k: {"supported": True})
    with tempfile.TemporaryDirectory() as d:
        rt, api = make(d)
        assert rt.config()["system"]["protection_enabled"] is False  # fresh install: nothing turned on yet

        api.system({"action": "proxy_on"})
        assert rt.config()["system"]["protection_enabled"] is True

        # Simulate the app being relaunched (e.g. by Windows autostart) by loading a brand new
        # Runtime from the same data directory: the explicit "on" choice must still be there.
        rt2, _ = make(d)
        assert rt2.config()["system"]["protection_enabled"] is True

        pass_gate(rt2, "weaken")
        Api(rt2, "ca.cer").system({"action": "proxy_off"})
        assert rt2.config()["system"]["protection_enabled"] is False

        # And the "off" choice must likewise survive the next relaunch, instead of the proxy
        # quietly coming back the way it used to.
        rt3, _ = make(d)
        assert rt3.config()["system"]["protection_enabled"] is False


@pytest.mark.parametrize("path,expected", [
    ("/login", True), ("/accounts/login/", True), ("/signin?next=/", True), ("/oauth/authorize", True), ("/checkpoint/1/", True),
    ("/settings/security", True), ("/checkout", True), ("/payments/methods", True), ("/password/reset", True),
    ("/", False), ("/results", False), ("/reels/abc", False), ("/watch", False), ("/@someone/video/1", False), ("/loginfo-about", False),
])
def test_sensitive_paths_never_get_injected_code(path, expected):
    assert sensitive_path(path) is expected


def test_notify_calls_the_runtime_hook_not_a_browser_notification():
    with tempfile.TemporaryDirectory() as d:
        rt, api = make(d)
        seen = []
        rt.on_notify = lambda title, body: seen.append((title, body))
        assert api.notify({"title": "Break over", "body": "Ready for the next focus session."}) == {"ok": True}
        assert seen == [("Break over", "Ready for the next focus session.")]


def test_notify_requires_a_title():
    with tempfile.TemporaryDirectory() as d:
        rt, api = make(d)
        with pytest.raises(ValueError):
            api.notify({"body": "no title given"})


def test_notify_is_a_safe_no_op_with_no_tray_yet():
    # e.g. headless mode, or called before the tray exists -- must not raise.
    with tempfile.TemporaryDirectory() as d:
        rt, api = make(d)
        assert api.notify({"title": "x"}) == {"ok": True}


def test_favicon_is_a_real_png_matching_the_tray_icon():
    # Regression test: the dashboard/focus windows used to have no favicon at all, so the
    # app-mode browser window fell back to a generic icon on the taskbar instead of Sentinel's
    # own shield+clock mark. This should always be drawn from the same make_icon() the tray
    # uses, never a separately maintained image that can go stale again.
    data = _favicon_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n"  # PNG file signature
    assert data == _favicon_bytes()  # deterministic, so it's safe to not cache per-request

    import io
    from PIL import Image
    icon = Image.open(io.BytesIO(data))
    icon.load()
    reference = make_icon(size=icon.size[0])
    assert icon.size == reference.size
    assert icon.tobytes() == reference.convert(icon.mode).tobytes()


def _data_url(raw: bytes, mime: str) -> str:
    import base64
    return f"data:{mime};base64,{base64.b64encode(raw).decode()}"


def test_reset_sound_set_and_clear_through_the_api():
    with tempfile.TemporaryDirectory() as d:
        rt, api = make(d)
        assert api.focus_get({})["resetSound"] is None

        out = api.reset_sound_set({"data": _data_url(b"clip bytes", "audio/mpeg"), "mime": "audio/mpeg"})
        assert out == {"resetSound": {"ext": "mp3"}}
        assert api.focus_get({})["resetSound"] == {"ext": "mp3", "bytes": len(b"clip bytes")}

        out = api.reset_sound_clear({})
        assert out == {"resetSound": None}
        assert api.focus_get({})["resetSound"] is None


def test_reset_sound_set_rejects_bad_input_without_touching_existing_state():
    with tempfile.TemporaryDirectory() as d:
        rt, api = make(d)
        with pytest.raises(ValueError):
            api.reset_sound_set({"data": "not-a-data-url", "mime": "audio/mpeg"})
        with pytest.raises(ValueError):
            api.reset_sound_set({"data": _data_url(b"x", "audio/mpeg")})  # no mime field
        with pytest.raises(ValueError):
            api.reset_sound_set({"data": _data_url(b"x", "video/mp4"), "mime": "video/mp4"})
        assert api.focus_get({})["resetSound"] is None


def test_reset_page_and_sound_file_are_served_over_real_http():
    with tempfile.TemporaryDirectory() as d:
        rt = Runtime(d)
        dash = Dashboard(rt, "ca.cer", port=0)
        dash.start()
        try:
            base = f"http://127.0.0.1:{rt.dashboard_port}"
            tok = rt.session_token

            # Wrong or missing token: refused, same as /focus.
            with pytest.raises(urllib.error.HTTPError) as exc:
                urllib.request.urlopen(f"{base}/reset")
            assert exc.value.code == 403
            with pytest.raises(urllib.error.HTTPError) as exc:
                urllib.request.urlopen(f"{base}/reset-sound-file")
            assert exc.value.code == 403

            # No sound set yet: the page loads, but the file route 404s.
            page = urllib.request.urlopen(f"{base}/reset?t={tok}").read().decode()
            assert "__TOKEN__" not in page and "__NONCE__" not in page and "__APPNAME__" not in page
            assert "Reset Sound" in page
            with pytest.raises(urllib.error.HTTPError) as exc:
                urllib.request.urlopen(f"{base}/reset-sound-file?t={tok}")
            assert exc.value.code == 404

            # Set one through the Api (as the page's own upload would), then fetch it back.
            dash.api.reset_sound_set({"data": _data_url(b"clip bytes", "audio/mpeg"), "mime": "audio/mpeg"})
            resp = urllib.request.urlopen(f"{base}/reset-sound-file?t={tok}")
            assert resp.read() == b"clip bytes"
            assert resp.headers.get("Content-Type") == "audio/mpeg"
        finally:
            dash.stop()
