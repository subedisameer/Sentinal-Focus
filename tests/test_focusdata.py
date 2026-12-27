import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from sentinel.focusdata import SOUND_IDS, default_blueprint, sanitize_blueprint, sanitize_focus, sanitize_settings

NEW_IDS = {"gamma_binaural", "alpha_iso", "theta_iso", "schumann_iso", "eightd"}


def test_new_frequency_tracks_are_recognised():
    assert NEW_IDS <= set(SOUND_IDS)
    s = sanitize_settings({"focusSound": "gamma_binaural", "mixOn": ["alpha_iso", "eightd", "not-a-real-id"],
                            "mix": {"theta_iso": 80, "schumann_iso": 999, "bogus": 50}}, set())
    assert s["focusSound"] == "gamma_binaural"
    assert s["mixOn"] == ["alpha_iso", "eightd"]
    assert s["mix"] == {"theta_iso": 80, "schumann_iso": 100}


def test_full_document_round_trip_keeps_new_ids():
    doc = sanitize_focus({"settings": {"mixOn": ["gamma_binaural"], "mix": {"gamma_binaural": 60}}}, set())
    again = sanitize_focus(doc, set())
    assert again == doc
    assert doc["settings"]["mixOn"] == ["gamma_binaural"]


def test_long_break_sound_defaults_to_a_calming_frequency_and_is_sanitized():
    # On by default (alpha_iso, "Alpha Calm") since this is meant to just work, not be one more
    # setting someone has to go find and turn on first.
    defaults = sanitize_settings({}, set())
    assert defaults["longBreakSound"] == "alpha_iso"
    assert 0 <= defaults["longBreakSoundVolume"] <= 100

    s = sanitize_settings({"longBreakSound": "theta_iso", "longBreakSoundVolume": 999}, set())
    assert s["longBreakSound"] == "theta_iso"
    assert s["longBreakSoundVolume"] == 100

    # An unrecognised or missing id falls back to the default rather than silently breaking.
    s = sanitize_settings({"longBreakSound": "not-a-real-id"}, set())
    assert s["longBreakSound"] == "alpha_iso"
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
