import os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from sentinel.config import sanitize, clean_host
from sentinel.matcher import canon_host, host_in
from sentinel.policy import Policy
from sentinel.inject import add_nonce_to_csp, inject_into_html, build_injection, safe_json, yt_css




def test_clean_host():
    assert clean_host("https://www.Example.com:8080/a?b") == "www.example.com"
    assert clean_host("") is None and clean_host("a b") is None and clean_host("a..b") is None


def test_floating_widget_defaults_on_and_is_sanitized():
    # On by default (that's the point of the feature), both editions, and survives garbage input
    # instead of raising -- same contract as every other system toggle.
    c = sanitize({})
    assert c["system"]["floating_widget"] is True
    off = sanitize({"system": {"floating_widget": False}})
    assert off["system"]["floating_widget"] is False
    garbage = sanitize({"system": {"floating_widget": "nonsense"}})
    assert garbage["system"]["floating_widget"] is True  # falls back to the default, not "nonsense"






def test_hosts():
    assert canon_host("www.google.co.in") == "www.google.com" and canon_host("google.com.np") == "google.com"
    assert canon_host("notgoogle.com") == "notgoogle.com" and canon_host("docs.google.com") == "docs.google.com"
    assert host_in("a.b.example.com", {"example.com"}) and host_in("x.net", {"net"}) and not host_in("example.com.evil.io", {"example.com"})




def test_csp():
    n = "N0nce"
    out = add_nonce_to_csp("default-src 'self'; script-src 'nonce-abc' 'strict-dynamic'; style-src 'unsafe-inline'", n)
    assert "'nonce-N0nce'" in out.split("script-src")[1].split(";")[0]
    assert "nonce-N0nce" not in out.split("style-src")[1]            # unsafe-inline left alone
    assert "nonce-N0nce" not in out.split("default-src")[1].split(";")[0]  # script-src shadows default for scripts, style has own
    out2 = add_nonce_to_csp("default-src 'none'", n)
    assert out2 == "default-src 'nonce-N0nce'"
    out3 = add_nonce_to_csp("script-src-elem 'self'; script-src 'self' 'unsafe-eval'", n)
    assert "script-src-elem 'self' 'nonce-N0nce'" in out3 and "script-src 'self' 'unsafe-eval';" in out3 + ";"
    assert add_nonce_to_csp("img-src *", n) == "img-src *"
    multi = add_nonce_to_csp("script-src 'self', script-src 'sha256-x'", n)
    assert multi.count("nonce-N0nce") == 2


def test_injection_safety():
    cfg = sanitize({"custom_styles": [{"name": "x", "enabled": True, "hosts": [], "css": "a{}</style><script>alert(1)</script>"}],
                    "appearance": {"keep_selectors": ["#a"]}})
    payload = build_injection(cfg, "www.youtube.com", "NN", ["q"], True)
    assert "</style><script>" not in payload
    assert "<\\/style>" in payload
    js = payload.split("<script")[1]
    assert "</script>" in js and js.count("</script>") == 1
    html = inject_into_html("<html><head><title>x</title></head><body></body></html>", payload)
    assert html.index("data-sentinel") < html.index("<title>")
    assert inject_into_html(html, payload) == html  # idempotent
    assert "\\u003c" in safe_json({"a": "</script>"})


def test_yt_css():
    css = yt_css({"hide_shorts": True, "blur_thumbnails": True, "blur_px": 12})
    assert "display:none!important" in css and "blur(12px)" in css








class FakeReg:
    def __init__(self, user=None, machine=None):
        self.user, self.machine = dict(user or {}), dict(machine or {})
    def get(self, p, n): return self.user.get((p, n))
    def get_machine(self, p, n): return self.machine.get((p, n))
    def set(self, p, n, v, t): self.user[(p, n)] = (v, t)
    def delete(self, p, n): self.user.pop((p, n), None)


def test_browser_lock_applies_and_restores_exactly():
    from sentinel.browserlock import BrowserLock, BROWSERS
    edge = BROWSERS["Microsoft Edge"][0]
    with tempfile.TemporaryDirectory() as d:
        reg = FakeReg(user={(edge, "ProxyServer"): ("corp.example:8080", 1)})       # someone else's value
        lock = BrowserLock(reg, os.path.join(d, "s.json"))
        rep = lock.apply(18877, lock_proxy=True, block_private=True)
        assert reg.user[(edge, "ProxyServer")][0] == "corp.example:8080"            # never overwritten
        assert any("ProxyServer" in k for k in rep["skipped"])
        assert reg.user[(edge, "ProxyMode")][0] == "fixed_servers" and reg.user[(edge, "InPrivateModeAvailability")][0] == 1
        chrome = BROWSERS["Google Chrome"][0]
        assert reg.user[(chrome, "ProxyServer")][0] == "127.0.0.1:18877" and reg.user[(chrome, "IncognitoModeAvailability")][0] == 1
        lock.apply(18999, lock_proxy=True, block_private=False)                     # port moved, private windows allowed again
        assert reg.user[(chrome, "ProxyServer")][0] == "127.0.0.1:18999" and (chrome, "IncognitoModeAvailability") not in reg.user
        lock.remove()
        assert reg.user == {(edge, "ProxyServer"): ("corp.example:8080", 1)}        # back to exactly how we found it
        assert not lock.active()


def test_browser_lock_reports_machine_policy_override():
    from sentinel.browserlock import BrowserLock, BROWSERS
    chrome = BROWSERS["Google Chrome"][0]
    reg = FakeReg(machine={(chrome, "ProxyMode"): ("direct", 1)})
    with tempfile.TemporaryDirectory() as d:
        rep = BrowserLock(reg, os.path.join(d, "s.json")).apply(18877, True, False)
        assert any("ProxyMode" in k for k in rep["overridden"])


def test_platform_registry_is_sane():
    import re
    from sentinel.platforms import PLATFORMS, public_registry
    assert len({p["id"] for p in PLATFORMS}) == len(PLATFORMS) >= 14
    for p in PLATFORMS:
        assert len({f["id"] for f in p["features"]}) == len(p["features"])
        for f in p["features"]:
            for rx in f["paths"]:
                re.compile(rx)
            for sel in (*f["css"], *f["home_css"]):
                assert not re.search(r"[{}<>;\\]", sel), sel
    blob = repr(public_registry())
    assert "home_css" not in blob and "paths" not in blob and "[role=" not in blob      # selectors stay server-side


def _social_cfg(**features):
    c = sanitize({})
    c["social"]["instagram"]["features"].update(features)
    return sanitize(c)


def test_social_policy_and_paths():
    c = _social_cfg(reels=True)
    p = Policy(c)
    assert p.platform_active("www.instagram.com") and p.intercept("www.instagram.com")
    assert p.path_block("www.instagram.com", "/reels/abc/") == "Hide Reels"
    assert p.path_block("www.instagram.com", "/reel/abc/") == "Hide Reels"
    assert p.path_block("www.instagram.com", "/explore/") is None          # that option is off
    assert p.path_block("www.instagram.com", "/someone/") is None
    assert p.path_block("www.example.com", "/reels/") is None
    c2 = sanitize({})
    c2["social"]["facebook"]["gray"] = "on"
    assert Policy(sanitize(c2)).platform_active("m.facebook.com")
    assert not Policy(sanitize({})).platform_active("www.instagram.com")


def test_social_injection():
    c = _social_cfg(feed=True, reels=True)
    c["social"]["instagram"]["blur"] = True
    c["social"]["instagram"]["gray"] = "off"
    payload = build_injection(sanitize(c), "www.instagram.com", "NN", None, False)
    assert "html[data-sentinel-home] article{display:none!important}" in payload
    assert 'a[href^="/reels"]' in payload and "data-sentinel-blur" in payload
    assert '"gray":{"on":false' in payload and '"re":"^/reels?(/|$)"' in payload
    assert "</script><" not in payload.split("<script", 1)[1].replace("</script>", "", 1)




