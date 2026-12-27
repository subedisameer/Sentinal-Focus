import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from sentinel import widget


def test_parse_session_pulls_host_and_token_from_the_saved_url():
    assert widget.parse_session({"url": "http://127.0.0.1:54321/?t=abc123"}) == ("http://127.0.0.1:54321", "abc123")
    # The Focus To-Do fragment version, which also carries a query string.
    assert widget.parse_session({"url": "http://127.0.0.1:54321/focus?t=abc123"}) == ("http://127.0.0.1:54321", "abc123")


def test_parse_session_handles_missing_or_malformed_input():
    assert widget.parse_session(None) is None
    assert widget.parse_session({}) is None
    assert widget.parse_session({"url": ""}) is None
    assert widget.parse_session({"url": "not a url"}) is None


def test_load_endpoint_reads_session_json(monkeypatch):
    with tempfile.TemporaryDirectory() as d:
        monkeypatch.setenv("SENTINEL_HOME", d)
        # Not written yet (app not running, or hasn't started up far enough): no crash, just None.
        assert widget.load_endpoint() is None
        with open(os.path.join(d, "session.json"), "w", encoding="utf-8") as f:
            json.dump({"url": "http://127.0.0.1:9999/?t=tok", "pid": 123}, f)
        assert widget.load_endpoint() == ("http://127.0.0.1:9999", "tok")


def test_position_round_trips_through_data_dir(monkeypatch):
    with tempfile.TemporaryDirectory() as d:
        monkeypatch.setenv("SENTINEL_HOME", d)
        assert widget._load_position() is None  # nothing saved yet
        widget._save_position(640, 480)
        assert widget._load_position() == (640, 480)


def test_compute_display_idle_shows_the_configured_pomodoro_length():
    disp = widget.compute_display({"state": "idle"}, {"pomodoro": 25}, now_ms=0)
    assert disp == {"minutes": "25", "progress": 0.0, "color": "#e2635a", "phase_label": "Ready to focus",
                     "running": False, "paused": False, "active": False}


def test_compute_display_mid_focus_counts_down_and_tracks_progress():
    # 25 min pomodoro, started 10 minutes ago -> 15 minutes (900s) remaining, 40% elapsed.
    timer = {"state": "focus", "resume": "focus", "mode": "pomodoro", "startedAt": 0,
             "elapsedBefore": 0, "total": 1500}
    disp = widget.compute_display(timer, {"pomodoro": 25}, now_ms=10 * 60 * 1000)
    assert disp["minutes"] == "15"
    assert disp["running"] is True
    assert disp["phase_label"] == "Focus"
    assert abs(disp["progress"] - 0.4) < 1e-9


def test_compute_display_under_a_minute_shows_seconds_not_zero_minutes():
    timer = {"state": "focus", "resume": "focus", "mode": "pomodoro", "startedAt": 0,
             "elapsedBefore": 0, "total": 1500}
    disp = widget.compute_display(timer, {"pomodoro": 25}, now_ms=1499_000)  # 1s left
    assert disp["minutes"] == "1"  # ceil(1s), not ceil(1/60) == 1 min truncated to "0"


def test_compute_display_paused_freezes_on_the_already_elapsed_time():
    timer = {"state": "paused", "resume": "short", "mode": "pomodoro", "startedAt": 0,
             "elapsedBefore": 120, "total": 300}
    disp = widget.compute_display(timer, {"pomodoro": 25}, now_ms=999_000)  # time passing shouldn't matter
    assert disp["paused"] is True
    assert disp["running"] is False
    assert disp["phase_label"] == "Paused"
    assert disp["minutes"] == "3"  # ceil((300-120)/60)
    assert disp["color"] == "#65ab5a"  # break colour, since the break is what's paused


def test_compute_display_long_break_uses_green_not_red():
    timer = {"state": "long", "resume": "long", "mode": "pomodoro", "startedAt": 0, "elapsedBefore": 0, "total": 900}
    disp = widget.compute_display(timer, {"pomodoro": 25}, now_ms=0)
    assert disp["phase_label"] == "Long break"
    assert disp["color"] == "#65ab5a"


def test_toggle_pause_pause_then_resume_round_trips_without_losing_time():
    timer = {"state": "focus", "resume": "focus", "mode": "pomodoro", "startedAt": 0, "elapsedBefore": 0, "total": 1500}
    doc = {"timer": timer}
    paused = widget.toggle_pause(doc, now_ms=300_000)  # 5 minutes in
    assert paused["timer"]["state"] == "paused"
    assert paused["timer"]["resume"] == "focus"
    assert paused["timer"]["elapsedBefore"] == 300.0
    assert paused["timer"]["startedAt"] == 0
    # The original doc must be untouched (never mutate the input).
    assert doc["timer"]["state"] == "focus"

    resumed = widget.toggle_pause(paused, now_ms=500_000)
    assert resumed["timer"]["state"] == "focus"
    assert resumed["timer"]["startedAt"] == 500_000
    assert resumed["timer"]["endsAt"] == 500_000 + (1500 - 300) * 1000


def test_toggle_pause_on_an_idle_timer_is_a_no_op():
    doc = {"timer": {"state": "idle"}}
    assert widget.toggle_pause(doc, now_ms=0) == doc
