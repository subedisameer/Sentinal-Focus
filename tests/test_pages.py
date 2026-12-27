import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from sentinel.config import sanitize
from sentinel.inject import build_injection, yt_css
from sentinel.policy import Policy


def test_only_youtube_is_grey_by_default():
    c = sanitize({})
    assert c["appearance"]["sites"] == ["youtube.com"]
    p = Policy(c)
    assert p.wants_inject("www.youtube.com")
    for host in ("www.google.com", "www.bing.com", "www.facebook.com", "www.reddit.com", "x.com", "en.wikipedia.org"):
        assert not p.wants_inject(host), host


def test_old_configs_are_cleaned_once_but_keep_the_users_own_sites():
    old = sanitize({"version": 1, "appearance": {"sites": ["youtube.com", "google.com", "bing.com", "reddit.com", "mysite.org"]}})
    assert old["appearance"]["sites"] == ["youtube.com", "mysite.org"] and old["version"] == 2
    again = sanitize(old)
    assert again == old
    chosen = sanitize({"version": 2, "appearance": {"sites": ["google.com"]}})
    assert chosen["appearance"]["sites"] == ["google.com"]


def test_custom_pages_are_validated():
    c = sanitize({"custom_pages": [
        {"host": "https://www.Reddit.com/r/all", "path": "r/all/?x=1", "effect": "blur", "grey_pct": 999, "blur_px": 0},
        {"host": "bad host"}, {"host": ""}, "junk", {"host": "a.com", "effect": "evil", "path": "/<script>"}]})
    pages = c["custom_pages"]
    assert [p["host"] for p in pages] == ["www.reddit.com", "a.com"]
    assert pages[0]["path"] == "/r/all" and pages[0]["effect"] == "blur" and pages[0]["grey_pct"] == 100 and pages[0]["blur_px"] == 2
    assert pages[1]["effect"] == "grey" and pages[1]["path"] == ""
    assert sanitize(c) == c


def test_a_picked_page_makes_that_site_active_and_nothing_else():
    c = sanitize({"custom_pages": [{"host": "reddit.com", "path": "/r/all", "effect": "blur"}]})
    p = Policy(c)
    assert p.wants_inject("www.reddit.com") and p.intercept("old.reddit.com")
    assert not p.wants_inject("www.google.com")
    c["custom_pages"][0]["enabled"] = False
    assert not Policy(c).wants_inject("www.reddit.com")


def test_sensitive_hosts_cannot_be_customised():
    c = sanitize({"custom_pages": [{"host": "accounts.google.com", "effect": "blur"}, {"host": "mybank.com", "effect": "grey"}]})
    p = Policy(c)
    assert not p.wants_inject("accounts.google.com") and not p.wants_inject("www.mybank.com")


def test_page_rules_reach_the_page_script():
    c = sanitize({"custom_pages": [
        {"host": "reddit.com", "path": "/r/all", "effect": "blur", "blur_px": 12},
        {"host": "reddit.com", "path": "", "effect": "grey", "grey_pct": 70}]})
    c["appearance"]["sites"] = []
    payload = build_injection(c, "www.reddit.com", "NN", None, False)
    assert '"pages":[{"p":"/r/all","e":"blur","g":100,"b":12,"k":true},{"p":"/","e":"grey","g":70,"b":10,"k":true}]' in payload
    other = build_injection(c, "www.example.com", "NN", None, False)
    assert '"pages":[]' in other


def test_youtube_page_effect_and_player_blur():
    c = sanitize({"youtube": {"page_effect": "both", "page_grey": 80, "page_blur": 6, "blur_player": True, "blur_px": 12}})
    payload = build_injection(c, "www.youtube.com", "NN", None, False)
    assert '"pages":[{"p":"/","e":"both","g":80,"b":6,"k":true}]' in payload
    assert "#movie_player video{filter:blur(12px)!important" in yt_css(c["youtube"])
    off = sanitize({"youtube": {"page_effect": "none"}})
    assert '"e":"none"' in build_injection(off, "www.youtube.com", "NN", None, False)
    default = build_injection(sanitize({}), "www.youtube.com", "NN", None, False)
    assert '"pages":[]' in default
    other = build_injection(c, "www.reddit.com", "NN", None, False)
    assert "#movie_player" not in other and '"e":"both"' not in other


def test_youtube_options_work_even_if_youtube_is_not_in_the_grey_list():
    c = sanitize({"appearance": {"sites": []}, "youtube": {"blur_player": True}})
    assert Policy(c).wants_inject("www.youtube.com")
