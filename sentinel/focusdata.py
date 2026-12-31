"""Storage for the Focus To-Do section: tasks, projects, timer history, settings and backgrounds.

Everything lives in one JSON document in the user's data folder. Whatever the browser sends is rebuilt through
``sanitize_focus`` so a damaged or hostile document can never put the wrong types or sizes on disk.
"""
from __future__ import annotations

import io
import json
import os
import re
import threading
import time
import uuid
from typing import Any

from . import winsys
from .config import atomic_write, data_dir
from .edition import APP_NAME

MAX_DOC = 8 * 1024 * 1024
MAX_IMAGE = 8 * 1024 * 1024
MAX_SOUND = 20 * 1024 * 1024
# The one custom "Reset Sound" clip the user supplies themselves (see dashboard.py's /reset page).
# Sentinel never ships or bundles any audio file of its own here -- every built-in sound in
# web/focus_audio.js is generated in the browser, not a shipped recording -- precisely so a file
# like this (someone else's clip, of unclear rights) only ever exists on the user's own machine,
# never in this repository or in a release build.
RESET_SOUND_MIME_EXT = {
    "audio/mpeg": "mp3", "audio/mp3": "mp3", "audio/wav": "wav", "audio/x-wav": "wav",
    "audio/ogg": "ogg", "audio/mp4": "m4a", "audio/x-m4a": "m4a", "audio/aac": "aac",
}
# A safety copy of this document lives in the user's Downloads folder too (see FocusStore), so that
# reinstalling Sentinel -- or installing it fresh on a machine whose data folder got wiped -- can
# bring task history back automatically instead of starting empty. "schema" lets a future version
# tell a genuine backup of its own apart from an unrelated JSON file a user happens to have saved
# under the same name.
BACKUP_SCHEMA = "sentinel-focus-backup"
BACKUP_FILENAME = f"{APP_NAME} Task Backup.json"
# Keep in step with SOUNDS in web/focus_audio.js (a test checks this).
SOUND_IDS = [
    "white", "pink", "brown", "rain", "storm", "wind", "windcrickets", "crickets", "ocean", "stream", "bonfire", "frogs",
    "cafe", "library", "classroom", "wilderness", "birds", "fan", "typing", "tictac", "countdown", "metronome",
    "gamma_binaural", "alpha_iso", "theta_iso", "schumann_iso", "eightd",
]
ALARMS = ["none", "bell", "chime", "beep", "digital", "dingdong", "marimba"]
BUILTIN_BACKGROUNDS = ["fern", "shore", "forest", "nightlake", "cream", "white", "dunes", "mist", "snow", "sand", "city", "ocean"]
SMART_LISTS = ["overdue", "tomorrow", "week", "next7", "high", "medium", "low", "planned", "all", "someday", "events", "completed"]
REPEATS = ["none", "daily", "weekdays", "weekly", "monthly", "yearly"]
# Food & Recovery's own daily log (how you felt, what you ate) - a personal, local-only diary used
# to suggest gentler recipes the day after a rough one. Never a medical record or a diagnosis.
MOODS = ["great", "okay", "low", "stressed", "tired"]
GUT_FEELINGS = ["good", "bloated", "burping", "painful", "heavy"]
_ID = re.compile(r"[^A-Za-z0-9_-]")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")


def _id(v: Any) -> str:
    s = _ID.sub("", str(v or ""))[:40]
    return s or uuid.uuid4().hex[:12]


def _s(v: Any, n: int) -> str:
    return v.replace("\x00", "")[:n] if isinstance(v, str) else ""


def _i(v: Any, d: int, lo: int, hi: int) -> int:
    try:
        n = int(v)
    except (TypeError, ValueError):
        return d
    return max(lo, min(hi, n))


def _f(v: Any, d: float, lo: float, hi: float) -> float:
    try:
        n = float(v)
    except (TypeError, ValueError):
        return d
    if n != n:  # NaN
        return d
    return max(lo, min(hi, n))


def _b(v: Any, d: bool) -> bool:
    return bool(v) if isinstance(v, (bool, int)) else d


def _date(v: Any) -> str:
    return v if isinstance(v, str) and _DATE.match(v) else ""


def _time(v: Any, d: str) -> str:
    return v if isinstance(v, str) and _TIME.match(v) else d


def _enum(v: Any, d: str, allowed: list[str]) -> str:
    return v if isinstance(v, str) and v in allowed else d


def _list(v: Any, cap: int) -> list:
    return v[:cap] if isinstance(v, list) else []


def _dicts(v: Any, cap: int):
    for item in _list(v, cap):
        if isinstance(item, dict):
            yield item


def _food_log(v: Any) -> list[dict[str, Any]]:
    """One entry per calendar day: how you felt and what you ate. Keyed by date -- resaving the
    same day (the page always edits "today's" entry in place) replaces it rather than piling up
    duplicates. Returned newest-first, capped well beyond a year of daily use."""
    by_date: dict[str, dict[str, Any]] = {}
    for item in _dicts(v, 1200):
        d = _date(item.get("date"))
        if not d:
            continue
        by_date[d] = {
            "id": _id(item.get("id")), "date": d,
            "mood": _enum(item.get("mood"), "", ["", *MOODS]),
            "gut": _enum(item.get("gut"), "", ["", *GUT_FEELINGS]),
            "ate": _s(item.get("ate"), 600),
            "notes": _s(item.get("notes"), 600),
        }
    return [by_date[d] for d in sorted(by_date, reverse=True)[:400]]


def default_settings() -> dict[str, Any]:
    return {
        "pomodoro": 25, "short": 5, "long": 15, "longAfter": 4,
        "autoPomo": True, "autoBreak": True, "disableBreak": False,
        "alarm": "bell", "alarmVolume": 70, "focusSound": "none", "focusSoundVolume": 60,
        "longBreakSound": "alpha_iso", "longBreakSoundVolume": 55,
        "completionSound": True, "addOnTop": True,
        "ranking": True, "forest": True,
        "smartLists": {k: k in ("tomorrow", "week", "planned", "events", "completed") for k in SMART_LISTS},
        "mixMaster": 70, "mix": {}, "mixOn": [], "syncSoundsWithTimer": True,
        "background": "fern", "bgDim": 35, "bgBlur": 0,
        "desktopNotifications": True, "keepAwake": False, "mode": "pomodoro",
        "goalDaily": 240, "goalWeekly": 1200, "showCompleted": False, "sortBy": "manual", "sortDir": "asc",
        "projectNudges": True, "nudgeOffset": 0,
        "blueprintPanel": True, "blueprintPing": True,
        "sidebarWidth": 300,
    }


def sanitize_settings(raw: Any, bg_ids: set[str]) -> dict[str, Any]:
    d = default_settings()
    r = raw if isinstance(raw, dict) else {}
    sl = r.get("smartLists") if isinstance(r.get("smartLists"), dict) else {}
    mix = r.get("mix") if isinstance(r.get("mix"), dict) else {}
    bg = r.get("background")
    return {
        "pomodoro": _i(r.get("pomodoro"), d["pomodoro"], 1, 180), "short": _i(r.get("short"), d["short"], 1, 60),
        "long": _i(r.get("long"), d["long"], 1, 120), "longAfter": _i(r.get("longAfter"), d["longAfter"], 1, 12),
        "autoPomo": _b(r.get("autoPomo"), d["autoPomo"]), "autoBreak": _b(r.get("autoBreak"), d["autoBreak"]),
        "disableBreak": _b(r.get("disableBreak"), d["disableBreak"]),
        "alarm": _enum(r.get("alarm"), d["alarm"], ALARMS), "alarmVolume": _i(r.get("alarmVolume"), d["alarmVolume"], 0, 100),
        "focusSound": _enum(r.get("focusSound"), "none", ["none"] + SOUND_IDS), "focusSoundVolume": _i(r.get("focusSoundVolume"), d["focusSoundVolume"], 0, 100),
        "longBreakSound": _enum(r.get("longBreakSound"), d["longBreakSound"], ["none"] + SOUND_IDS),
        "longBreakSoundVolume": _i(r.get("longBreakSoundVolume"), d["longBreakSoundVolume"], 0, 100),
        "completionSound": _b(r.get("completionSound"), True), "addOnTop": _b(r.get("addOnTop"), True),
        "ranking": _b(r.get("ranking"), True), "forest": _b(r.get("forest"), True),
        "smartLists": {k: _b(sl.get(k), d["smartLists"][k]) for k in SMART_LISTS},
        "mixMaster": _i(r.get("mixMaster"), d["mixMaster"], 0, 100),
        "mix": {k: _i(mix.get(k), 50, 0, 100) for k in SOUND_IDS if k in mix},
        "mixOn": [k for k in _list(r.get("mixOn"), 40) if k in SOUND_IDS][:len(SOUND_IDS)],
        "syncSoundsWithTimer": _b(r.get("syncSoundsWithTimer"), True),
        "background": bg if isinstance(bg, str) and (bg in BUILTIN_BACKGROUNDS or (bg.startswith("custom:") and bg[7:] in bg_ids)) else "fern",
        "bgDim": _i(r.get("bgDim"), d["bgDim"], 0, 80), "bgBlur": _i(r.get("bgBlur"), 0, 0, 20),
        "desktopNotifications": _b(r.get("desktopNotifications"), True), "keepAwake": _b(r.get("keepAwake"), False),
        "mode": _enum(r.get("mode"), "pomodoro", ["pomodoro", "stopwatch"]),
        "goalDaily": _i(r.get("goalDaily"), d["goalDaily"], 10, 1440), "goalWeekly": _i(r.get("goalWeekly"), d["goalWeekly"], 10, 10080),
        "showCompleted": _b(r.get("showCompleted"), False),
        "sortBy": _enum(r.get("sortBy"), "manual", ["manual", "due", "priority", "name", "estimate", "created"]),
        "sortDir": _enum(r.get("sortDir"), "asc", ["asc", "desc"]),
        "projectNudges": _b(r.get("projectNudges"), True),
        "nudgeOffset": _i(r.get("nudgeOffset"), 0, 0, 1_000_000),
        "blueprintPanel": _b(r.get("blueprintPanel"), True),
        # Whether the evening "plan tomorrow" tray notification is on. The notification itself is
        # fired by the background app (app.py), not this page, since it has to work even when this
        # tab isn't open -- but the on/off choice is a Focus To-Do setting like the others here.
        "blueprintPing": _b(r.get("blueprintPing"), True),
        # Sidebar (Today/Tomorrow/.../Add Project) width in pixels, dragged via #sideResize.
        "sidebarWidth": _i(r.get("sidebarWidth"), d["sidebarWidth"], 220, 520),
    }


def default_blueprint() -> list[dict[str, Any]]:
    """The 'Daily Blueprint' starter set: a personal menu of recurring activities, grouped by kind,
    that gets dragged (or tapped) onto Today instead of typed out fresh every time. Entirely
    editable from the app afterwards -- this is just a sensible, specific starting point rather
    than a blank page."""
    cats = [
        ("Morning Reset", [("Wake up on time", 0), ("Make the bed", 5), ("Tidy desk, mirror & room", 15), ("Hanuman Chalisa", 10)]),
        ("Deep Work", [("Focus block", 50), ("1% Daily: application sprint", 50)]),
        ("Breaks & Resets", [("Check Instagram (timed)", 15), ("Coffee or cigarette break", 10), ("Play instrument", 20)]),
        ("People & Food", [("Meet a friend", 0), ("Cook / lunch", 40), ("Dinner", 40)]),
        ("Wind-down", [("Read 10 pages", 15), ("Plan tomorrow's blueprint", 5), ("Lights out by 12am", 0)]),
        # The four below are organized around which "feel-good" brain chemical each activity is most
        # associated with triggering (a common, well-grounded framework - sometimes called "DOSE").
        # None of this is medical advice, just a memorable way to group deliberate mood-lifting acts.
        ("Dopamine", [("Make the bed", 5), ("Sit in silence", 10), ("Write / journal", 15), ("Read for 15 minutes", 15), ("Finish one small task", 10)]),
        ("Oxytocin", [("Hug a loved one", 0), ("Give a genuine compliment", 0), ("Help someone", 15), ("Cook for someone", 40), ("Call a family member", 15), ("Pet / cuddle an animal", 5)]),
        ("Endorphins", [("Lift weights", 45), ("Go for a run", 30), ("Stretch", 10), ("Dance to music", 15), ("Play a sport", 60), ("Laugh - watch something funny", 15)]),
        ("Serotonin", [("Watch the sunset", 10), ("Play an instrument", 20), ("Garden", 30), ("Go camping", 0), ("Eat a balanced meal", 30), ("Get 10 minutes of sunlight", 10)]),
    ]
    return [{"id": uuid.uuid4().hex[:8], "name": name,
             "items": [{"id": uuid.uuid4().hex[:8], "text": text, "estimate": est} for text, est in items]}
            for name, items in cats]


def sanitize_blueprint(raw: Any) -> list[dict[str, Any]]:
    if raw is None:
        return default_blueprint()
    cats_seen: set[str] = set()
    items_seen: set[str] = set()

    def cid(v: Any) -> str:
        i = _id(v)
        while i in cats_seen:
            i = uuid.uuid4().hex[:8]
        cats_seen.add(i)
        return i

    def iid(v: Any) -> str:
        i = _id(v)
        while i in items_seen:
            i = uuid.uuid4().hex[:8]
        items_seen.add(i)
        return i

    out = []
    for c in _dicts(raw, 20):
        items = []
        for it in _dicts(c.get("items"), 30):
            text = _s(it.get("text"), 120).strip()
            if not text:
                continue
            items.append({"id": iid(it.get("id")), "text": text, "estimate": _i(it.get("estimate"), 0, 0, 600)})
        name = _s(c.get("name"), 60).strip()
        if not name and not items:
            continue  # an empty, unnamed category is noise, not a deliberate user choice
        out.append({"id": cid(c.get("id")), "name": name or "Category", "items": items})
    return out


def sanitize_focus(raw: Any, bg_ids: set[str]) -> dict[str, Any]:
    r = raw if isinstance(raw, dict) else {}
    folders, projects, tasks, events, sessions, notes = [], [], [], [], [], []
    seen: set[str] = set()

    def uid(v: Any) -> str:
        i = _id(v)
        while i in seen:
            i = uuid.uuid4().hex[:12]
        seen.add(i)
        return i

    fmap: dict[str, str] = {}
    for f in _dicts(r.get("folders"), 50):
        old = _id(f.get("id")); fid = uid(old); fmap[old] = fid
        folders.append({"id": fid, "name": _s(f.get("name"), 60).strip() or "Folder", "open": _b(f.get("open"), True)})
    pmap: dict[str, str] = {"inbox": "inbox"}
    for p in _dicts(r.get("projects"), 200):
        old = _id(p.get("id")); pid = uid(old); pmap[old] = pid
        projects.append({"id": pid, "name": _s(p.get("name"), 80).strip() or "Project",
                         "color": p.get("color") if isinstance(p.get("color"), str) and _COLOR.match(p["color"]) else "#5291f7",
                         "folder": fmap.get(_id(p.get("folder")), "") if p.get("folder") else ""})
    for t in _dicts(r.get("tasks"), 5000):
        subs = [{"id": _id(s.get("id")), "title": _s(s.get("title"), 200), "done": _b(s.get("done"), False)} for s in _dicts(t.get("subtasks"), 60)]
        tasks.append({
            "id": uid(t.get("id")), "title": _s(t.get("title"), 300).strip() or "Untitled task", "notes": _s(t.get("notes"), 4000),
            "project": pmap.get(_id(t.get("project")), "inbox"), "due": _date(t.get("due")), "priority": _i(t.get("priority"), 0, 0, 3),
            "estimate": _i(t.get("estimate"), 0, 0, 60), "done": _b(t.get("done"), False), "doneAt": _i(t.get("doneAt"), 0, 0, 4102444800000),
            "created": _i(t.get("created"), 0, 0, 4102444800000), "order": _f(t.get("order"), 0.0, -1e12, 1e12),
            "repeat": _enum(t.get("repeat"), "none", REPEATS), "elapsed": _i(t.get("elapsed"), 0, 0, 10**9), "pomos": _i(t.get("pomos"), 0, 0, 10**6),
            "someday": _b(t.get("someday"), False), "subtasks": subs,
        })
    for e in _dicts(r.get("events"), 2000):
        d = _date(e.get("date"))
        if not d:
            continue
        events.append({"id": uid(e.get("id")), "title": _s(e.get("title"), 200).strip() or "Event", "date": d,
                       "start": _time(e.get("start"), "09:00"), "end": _time(e.get("end"), "10:00"), "done": _b(e.get("done"), False)})
    task_ids = {t["id"] for t in tasks}
    for s in _dicts(r.get("sessions"), 20000):
        start, end = _i(s.get("start"), 0, 0, 4102444800000), _i(s.get("end"), 0, 0, 4102444800000)
        if not start or end < start:
            continue
        tid = _id(s.get("task")) if s.get("task") else ""
        sessions.append({"id": uid(s.get("id")), "task": tid if tid in task_ids else "", "label": _s(s.get("label"), 120),
                         "project": pmap.get(_id(s.get("project")), "inbox") if s.get("project") else "inbox",
                         "start": start, "end": end, "seconds": _i(s.get("seconds"), (end - start) // 1000, 1, 86400)})
    for n in _dicts(r.get("notifications"), 200):
        notes.append({"id": uid(n.get("id")), "ts": _i(n.get("ts"), 0, 0, 4102444800000), "title": _s(n.get("title"), 120),
                      "body": _s(n.get("body"), 300), "read": _b(n.get("read"), False)})
    fo = r.get("forest") if isinstance(r.get("forest"), dict) else {}
    forest = {"grams": _i(fo.get("grams"), 0, 0, 10**9),
              "log": [{"ts": _i(a.get("ts"), 0, 0, 4102444800000), "text": _s(a.get("text"), 120), "grams": _i(a.get("grams"), 0, 0, 10**6)}
                      for a in _dicts(fo.get("log"), 300)]}
    pr = r.get("profile") if isinstance(r.get("profile"), dict) else {}
    tm = r.get("timer") if isinstance(r.get("timer"), dict) else {}
    timer = {"state": _enum(tm.get("state"), "idle", ["idle", "focus", "short", "long", "paused"]),
             "resume": _enum(tm.get("resume"), "focus", ["focus", "short", "long"]),
             "task": _id(tm.get("task")) if tm.get("task") in task_ids else "",
             "startedAt": _i(tm.get("startedAt"), 0, 0, 4102444800000), "endsAt": _i(tm.get("endsAt"), 0, 0, 4102444800000),
             "remaining": _i(tm.get("remaining"), 0, 0, 86400), "total": _i(tm.get("total"), 0, 0, 86400),
             "elapsedBefore": _i(tm.get("elapsedBefore"), 0, 0, 86400), "mode": _enum(tm.get("mode"), "pomodoro", ["pomodoro", "stopwatch"]),
             "count": _i(tm.get("count"), 0, 0, 1000)}
    ach = [a for a in _list(r.get("achieved"), 100) if isinstance(a, str) and re.fullmatch(r"[a-z0-9_]{1,40}", a)]
    return {"version": 1, "profile": {"name": _s(pr.get("name"), 40).strip() or "You"}, "folders": folders, "projects": projects,
            "tasks": tasks, "events": events, "sessions": sessions, "notifications": notes, "forest": forest, "timer": timer,
            "achieved": ach, "settings": sanitize_settings(r.get("settings"), bg_ids), "blueprint": sanitize_blueprint(r.get("blueprint")),
            "foodLog": _food_log(r.get("foodLog"))}


class FocusStore:
    def __init__(self, home: str | None = None):
        self.home = home or data_dir()
        self.path = os.path.join(self.home, "focus.json")
        self.bgdir = os.path.join(self.home, "focus_bg")
        self.sounddir = os.path.join(self.home, "custom_sounds")
        self._lock = threading.RLock()

    def bg_ids(self) -> set[str]:
        try:
            return {f[:-4] for f in os.listdir(self.bgdir) if f.endswith(".jpg")}
        except OSError:
            return set()

    def load(self) -> dict[str, Any]:
        with self._lock:
            try:
                with open(self.path, "r", encoding="utf-8") as f:
                    return sanitize_focus(json.load(f), self.bg_ids())
            except FileNotFoundError:
                restored = self._restore_from_backup()
                return restored if restored is not None else sanitize_focus({}, self.bg_ids())
            except (OSError, ValueError):
                try:
                    os.replace(self.path, self.path + ".corrupt")
                except OSError:
                    pass
                return sanitize_focus({}, self.bg_ids())

    def save(self, raw: Any) -> dict[str, Any]:
        doc = sanitize_focus(raw, self.bg_ids())
        data = json.dumps(doc, ensure_ascii=False, separators=(",", ":"))
        if len(data.encode("utf-8")) > MAX_DOC:
            raise ValueError("That is more data than this section can store. Remove old completed tasks or history.")
        with self._lock:
            atomic_write(self.path, data)
        self._write_backup(doc)
        return doc

    # ---- Downloads-folder safety copy (survives a wiped data folder or a fresh install)
    def _backup_path(self) -> str | None:
        try:
            return os.path.join(winsys.downloads_dir(), BACKUP_FILENAME)
        except Exception:
            return None

    def _write_backup(self, doc: dict[str, Any]) -> None:
        """Best-effort only: Downloads being briefly locked by another program, redirected
        somewhere slow, or simply missing must never be allowed to fail the real save this
        followed, so every failure here is swallowed rather than raised."""
        path = self._backup_path()
        if not path:
            return
        try:
            payload = json.dumps({"schema": BACKUP_SCHEMA, "saved_at": time.time(), "focus": doc}, ensure_ascii=False)
            atomic_write(path, payload)
        except OSError:
            pass

    def _restore_from_backup(self) -> dict[str, Any] | None:
        """Called only when this install has no focus.json of its own yet -- a brand new install,
        or one whose data folder was wiped (e.g. by an uninstall that deleted it). Before settling
        for an empty start, check whether a past install's own safety copy is sitting in Downloads
        and bring it back in, so reinstalling or upgrading Sentinel doesn't have to mean losing
        everything logged so far."""
        path = self._backup_path()
        if not path:
            return None
        try:
            with open(path, "r", encoding="utf-8") as f:
                payload = json.load(f)
        except (OSError, ValueError):
            return None
        if not isinstance(payload, dict) or payload.get("schema") != BACKUP_SCHEMA:
            return None
        doc = sanitize_focus(payload.get("focus"), self.bg_ids())
        doc["notifications"].insert(0, {
            "id": uuid.uuid4().hex[:12], "ts": int(time.time() * 1000), "read": False,
            "title": "Tasks restored",
            "body": "Found a backup of your tasks in Downloads and brought them back.",
        })
        doc["notifications"] = doc["notifications"][:200]
        data = json.dumps(doc, ensure_ascii=False, separators=(",", ":"))
        if len(data.encode("utf-8")) > MAX_DOC:
            return None  # not a backup of ours we can trust -- start empty rather than risk it
        try:
            atomic_write(self.path, data)
        except OSError:
            pass
        return doc

    # ---- custom backgrounds (the user's own pictures)
    def add_background(self, raw: bytes) -> str:
        from PIL import Image
        if len(raw) > MAX_IMAGE:
            raise ValueError("Choose a picture under 8 MB.")
        try:
            with Image.open(io.BytesIO(raw)) as im:
                if im.format not in ("JPEG", "PNG", "WEBP", "GIF"):
                    raise ValueError("Use a JPEG, PNG, WebP or GIF picture.")
                im.load()
                im = im.convert("RGB")
        except ValueError:
            raise
        except Exception as exc:
            raise ValueError("That file is not a readable picture.") from exc
        if len(self.bg_ids()) >= 24:
            raise ValueError("You can keep up to 24 custom backgrounds. Remove one first.")
        im.thumbnail((1920, 1080))
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=84, optimize=True)
        bid = uuid.uuid4().hex[:16]
        os.makedirs(self.bgdir, exist_ok=True)
        atomic_write(os.path.join(self.bgdir, bid + ".jpg"), buf.getvalue())
        return bid

    def remove_background(self, bid: str) -> None:
        if re.fullmatch(r"[0-9a-f]{16}", bid or ""):
            try:
                os.unlink(os.path.join(self.bgdir, bid + ".jpg"))
            except OSError:
                pass

    def background_bytes(self, bid: str) -> bytes | None:
        if not re.fullmatch(r"[0-9a-f]{16}", bid or ""):
            return None
        try:
            with open(os.path.join(self.bgdir, bid + ".jpg"), "rb") as f:
                return f.read()
        except OSError:
            return None

    # ---- the "Reset Sound" clip (one user-supplied audio file, kept only on this machine)
    def _reset_sound_path(self) -> str | None:
        """The one reset.<ext> file on disk, if any. There is ever at most one -- a fresh upload
        replaces whatever was there before, including under a different extension."""
        try:
            for name in os.listdir(self.sounddir):
                stem, dot, ext = name.rpartition(".")
                if stem == "reset" and ext in RESET_SOUND_MIME_EXT.values():
                    return os.path.join(self.sounddir, name)
        except OSError:
            pass
        return None

    def set_reset_sound(self, raw: bytes, mime: str) -> dict:
        ext = RESET_SOUND_MIME_EXT.get((mime or "").split(";")[0].strip().lower())
        if ext is None:
            raise ValueError("Choose an MP3, WAV, OGG, M4A or AAC audio file.")
        if not raw:
            raise ValueError("That file is empty.")
        if len(raw) > MAX_SOUND:
            raise ValueError("Choose an audio clip under 20 MB.")
        self.remove_reset_sound()
        os.makedirs(self.sounddir, exist_ok=True)
        atomic_write(os.path.join(self.sounddir, f"reset.{ext}"), raw)
        return {"ext": ext}

    def remove_reset_sound(self) -> None:
        path = self._reset_sound_path()
        if path:
            try:
                os.unlink(path)
            except OSError:
                pass

    def reset_sound_info(self) -> dict | None:
        path = self._reset_sound_path()
        if path is None:
            return None
        ext = path.rpartition(".")[2]
        try:
            size = os.path.getsize(path)
        except OSError:
            size = 0
        return {"ext": ext, "bytes": size}

    def reset_sound_bytes(self) -> tuple[bytes, str] | None:
        path = self._reset_sound_path()
        if path is None:
            return None
        ext = path.rpartition(".")[2]
        mime = next((m for m, e in RESET_SOUND_MIME_EXT.items() if e == ext), "application/octet-stream")
        try:
            with open(path, "rb") as f:
                return f.read(), mime
        except OSError:
            return None
