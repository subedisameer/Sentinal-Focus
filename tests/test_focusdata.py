import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from sentinel import winsys
from sentinel.focusdata import (
    BACKUP_FILENAME, BACKUP_SCHEMA, FocusStore, SOUND_IDS, default_blueprint, sanitize_blueprint,
    sanitize_focus, sanitize_settings,
)


def test_food_log_keeps_one_entry_per_day_newest_write_wins():
    doc = sanitize_focus({"foodLog": [
        {"date": "2026-12-29", "mood": "low", "gut": "bloated", "ate": "rice"},
        {"date": "2026-12-29", "mood": "okay", "gut": "good", "ate": "khichdi"},  # same day, resaved
        {"date": "2026-12-30", "mood": "great", "ate": "oats"},
    ]}, set())
    assert [e["date"] for e in doc["foodLog"]] == ["2026-12-30", "2026-12-29"]  # newest first
    assert doc["foodLog"][1] == {"id": doc["foodLog"][1]["id"], "date": "2026-12-29",
                                  "mood": "okay", "gut": "good", "ate": "khichdi", "notes": ""}


def test_food_log_drops_junk_rather_than_crashing():
    doc = sanitize_focus({"foodLog": [
        {"date": "not-a-date", "mood": "great"},  # no date -> dropped entirely
        {"date": "2026-12-30", "mood": "ecstatic", "gut": "fine"},  # not real options -> blanked
    ]}, set())
    assert len(doc["foodLog"]) == 1
    assert doc["foodLog"][0]["mood"] == "" and doc["foodLog"][0]["gut"] == ""

def test_sound_ids_match_the_js_sound_list():
    # SOUND_IDS (Python) and SOUNDS (JS) drifting apart silently is exactly the kind of bug this
    # repo already hit once (the 2.17 release-pipeline incidents were a different kind of silent
    # mismatch, but the lesson -- verify two files that must agree actually agree -- is the same
    # one that applies here): parse the real SOUNDS array out of focus_audio.js and require exact
    # equality, not just a loose subset check.
    #
    # Works against either the readable source (master tree) or a minified build (public repo):
    # object property keys like `id:` and string values like "none" survive minification even
    # though variable/function names get mangled, so this doesn't depend on any particular
    # minifier output. SOUNDS always comes first in the file and ALARMS' first entry is always
    # {id:"none", ...}, so every id up to that first "none" belongs to SOUNDS.
    import re
    js = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                            "sentinel", "web", "focus_audio.js"), encoding="utf-8").read()
    all_ids = re.findall(r'id:\s*"(\w+)"', js)
    assert all_ids, "could not find any sound/alarm ids in focus_audio.js -- parsing broke"
    assert "none" in all_ids, "expected the alarms list (starting with \"none\") after SOUNDS"
    js_ids = all_ids[:all_ids.index("none")]
    assert js_ids == SOUND_IDS


def test_new_sound_ids_are_recognised():
    s = sanitize_settings({"focusSound": "waterfall", "mixOn": ["lofi", "crickets", "not-a-real-id"],
                            "mix": {"lofi": 80, "waterfall": 999, "bogus": 50}}, set())
    assert s["focusSound"] == "waterfall"
    assert s["mixOn"] == ["lofi", "crickets"]
    assert s["mix"] == {"lofi": 80, "waterfall": 100}


def test_full_document_round_trip_keeps_new_ids():
    doc = sanitize_focus({"settings": {"mixOn": ["lofi"], "mix": {"lofi": 60}}}, set())
    again = sanitize_focus(doc, set())
    assert again == doc
    assert doc["settings"]["mixOn"] == ["lofi"]


def test_long_break_sound_defaults_to_rain_and_is_sanitized():
    # On by default (Rain) since this is meant to just work, not be one more setting someone has
    # to go find and turn on first.
    defaults = sanitize_settings({}, set())
    assert defaults["longBreakSound"] == "rain"
    assert 0 <= defaults["longBreakSoundVolume"] <= 100

    s = sanitize_settings({"longBreakSound": "waterfall", "longBreakSoundVolume": 999}, set())
    assert s["longBreakSound"] == "waterfall"
    assert s["longBreakSoundVolume"] == 100

    # An unrecognised or missing id falls back to the default rather than silently breaking.
    s = sanitize_settings({"longBreakSound": "not-a-real-id"}, set())
    assert s["longBreakSound"] == "rain"
    s = sanitize_settings({"longBreakSound": "none"}, set())
    assert s["longBreakSound"] == "none"  # explicitly turning it off is respected


def test_sidebar_width_defaults_and_clamps():
    assert sanitize_settings({}, set())["sidebarWidth"] == 300
    assert sanitize_settings({"sidebarWidth": 420}, set())["sidebarWidth"] == 420
    assert sanitize_settings({"sidebarWidth": 10}, set())["sidebarWidth"] == 220  # clamped to the min
    assert sanitize_settings({"sidebarWidth": 9999}, set())["sidebarWidth"] == 520  # clamped to the max
    assert sanitize_settings({"sidebarWidth": "not-a-number"}, set())["sidebarWidth"] == 300


def _shape(cats):
    # ids are freshly random each time default_blueprint()/sanitize_blueprint() runs, by design
    # (it's seeding a brand-new document) -- compare everything else about the shape instead.
    return [(c["name"], [(it["text"], it["estimate"]) for it in c["items"]]) for c in cats]


def test_blueprint_is_seeded_with_the_default_categories_when_never_set():
    doc = sanitize_focus({}, set())
    assert _shape(doc["blueprint"]) == _shape(default_blueprint())
    assert doc["settings"]["blueprintPanel"] is True
    assert doc["settings"]["blueprintPing"] is True
    names = [c["name"] for c in doc["blueprint"]]
    assert names == ["Morning Reset", "Deep Work", "Breaks & Resets", "People & Food", "Wind-down",
                      "Dopamine", "Oxytocin", "Endorphins", "Serotonin"]
    # Every id, at both levels, is unique and non-empty.
    cat_ids = [c["id"] for c in doc["blueprint"]]
    item_ids = [it["id"] for c in doc["blueprint"] for it in c["items"]]
    assert len(cat_ids) == len(set(cat_ids)) and all(cat_ids)
    assert len(item_ids) == len(set(item_ids)) and all(item_ids)


def test_blueprint_an_explicitly_emptied_list_stays_empty_not_reset_to_defaults():
    # None (key never set) means "seed it"; [] (the user deleted everything) must stick.
    assert _shape(sanitize_blueprint(None)) == _shape(default_blueprint())
    assert sanitize_blueprint([]) == []


def test_blueprint_drops_junk_and_clamps_values():
    raw = [
        {"name": "Keep me", "items": [{"text": "  Valid item  ", "estimate": 99999}, {"text": "   "}, {"text": 123}]},
        {"name": "", "items": []},  # empty and unnamed -> dropped
        {"name": "", "items": [{"text": "Still counts"}]},  # no name but has a real item -> kept, named "Category"
        "not a dict",
    ]
    out = sanitize_blueprint(raw)
    assert len(out) == 2
    assert out[0]["name"] == "Keep me"
    assert out[0]["items"] == [{"id": out[0]["items"][0]["id"], "text": "Valid item", "estimate": 600}]
    assert out[1]["name"] == "Category"
    assert out[1]["items"][0]["text"] == "Still counts"


def test_blueprint_duplicate_ids_in_the_input_are_made_unique():
    raw = [
        {"id": "same", "name": "A", "items": [{"id": "x", "text": "one"}]},
        {"id": "same", "name": "B", "items": [{"id": "x", "text": "two"}]},
    ]
    out = sanitize_blueprint(raw)
    assert out[0]["id"] != out[1]["id"]
    assert out[0]["items"][0]["id"] != out[1]["items"][0]["id"]


def test_project_nudges_default_on_with_a_zero_offset():
    defaults = sanitize_settings({}, set())
    assert defaults["projectNudges"] is True
    assert defaults["nudgeOffset"] == 0

    s = sanitize_settings({"projectNudges": False, "nudgeOffset": 2}, set())
    assert s["projectNudges"] is False
    assert s["nudgeOffset"] == 2

    # A negative offset isn't a real state (the UI only ever increments it) -- clamp rather than
    # let a corrupted file crash the page.
    s = sanitize_settings({"nudgeOffset": -5}, set())
    assert s["nudgeOffset"] == 0


# ---- Downloads-folder task backup: survives a wiped data folder / a fresh install -------------

def test_saving_writes_a_backup_copy_to_downloads(monkeypatch):
    with tempfile.TemporaryDirectory() as home, tempfile.TemporaryDirectory() as downloads:
        monkeypatch.setattr(winsys, "downloads_dir", lambda: downloads)
        store = FocusStore(home)
        doc = store.load()
        doc["tasks"] = [{"id": "t1", "title": "Pay rent", "due": "", "done": False}]
        store.save(doc)

        backup_path = os.path.join(downloads, BACKUP_FILENAME)
        assert os.path.exists(backup_path)
        with open(backup_path, encoding="utf-8") as f:
            payload = json.load(f)
        assert payload["schema"] == BACKUP_SCHEMA
        assert payload["focus"]["tasks"][0]["title"] == "Pay rent"


def test_a_fresh_install_recovers_tasks_from_a_downloads_backup(monkeypatch):
    with tempfile.TemporaryDirectory() as old_home, tempfile.TemporaryDirectory() as new_home, \
            tempfile.TemporaryDirectory() as downloads:
        monkeypatch.setattr(winsys, "downloads_dir", lambda: downloads)

        old_store = FocusStore(old_home)
        doc = old_store.load()
        doc["tasks"] = [{"id": "t1", "title": "Renew passport", "due": "", "done": False}]
        old_store.save(doc)  # writes old_home/focus.json AND the Downloads safety copy

        # Simulate a reinstall: a brand new, empty data folder, same Downloads backup still there.
        new_store = FocusStore(new_home)
        restored = new_store.load()
        assert [t["title"] for t in restored["tasks"]] == ["Renew passport"]
        assert restored["notifications"][0]["title"] == "Tasks restored"
        # Adopted as this install's own data from now on, not re-imported forever.
        assert os.path.exists(os.path.join(new_home, "focus.json"))
        assert new_store.load()["tasks"][0]["title"] == "Renew passport"


def test_no_backup_in_downloads_is_a_silent_no_op(monkeypatch):
    with tempfile.TemporaryDirectory() as home, tempfile.TemporaryDirectory() as downloads:
        monkeypatch.setattr(winsys, "downloads_dir", lambda: downloads)
        assert FocusStore(home).load()["tasks"] == []


def test_a_garbled_or_foreign_downloads_file_is_ignored_not_crashed_on(monkeypatch):
    with tempfile.TemporaryDirectory() as home, tempfile.TemporaryDirectory() as downloads:
        monkeypatch.setattr(winsys, "downloads_dir", lambda: downloads)
        backup_path = os.path.join(downloads, BACKUP_FILENAME)

        with open(backup_path, "w", encoding="utf-8") as f:
            f.write("{not even json")
        assert FocusStore(home).load()["tasks"] == []

        # Some other, unrelated file a user happens to keep under the exact same name.
        with open(backup_path, "w", encoding="utf-8") as f:
            json.dump({"hello": "world"}, f)
        assert FocusStore(home).load()["tasks"] == []


def test_reset_sound_round_trips_and_a_new_upload_replaces_the_old_one():
    with tempfile.TemporaryDirectory() as home:
        store = FocusStore(home)
        assert store.reset_sound_info() is None
        assert store.reset_sound_bytes() is None

        info = store.set_reset_sound(b"fake mp3 bytes", "audio/mpeg")
        assert info == {"ext": "mp3"}
        assert store.reset_sound_info() == {"ext": "mp3", "bytes": len(b"fake mp3 bytes")}
        data, mime = store.reset_sound_bytes()
        assert data == b"fake mp3 bytes" and mime == "audio/mpeg"

        # Uploading a different format replaces it -- there is only ever one, and the old
        # extension's file does not linger on disk next to the new one.
        store.set_reset_sound(b"fake wav bytes", "audio/wav")
        assert store.reset_sound_info()["ext"] == "wav"
        assert sorted(os.listdir(store.sounddir)) == ["reset.wav"]

        store.remove_reset_sound()
        assert store.reset_sound_info() is None
        assert store.reset_sound_bytes() is None
        store.remove_reset_sound()  # removing twice is a no-op, not an error


def test_reset_sound_rejects_bad_type_empty_or_oversized_files():
    import pytest
    from sentinel.focusdata import MAX_SOUND

    with tempfile.TemporaryDirectory() as home:
        store = FocusStore(home)
        with pytest.raises(ValueError):
            store.set_reset_sound(b"not audio", "text/plain")
        with pytest.raises(ValueError):
            store.set_reset_sound(b"", "audio/mpeg")
        with pytest.raises(ValueError):
            store.set_reset_sound(b"x" * (MAX_SOUND + 1), "audio/mpeg")
        assert store.reset_sound_info() is None  # none of the above left anything behind
