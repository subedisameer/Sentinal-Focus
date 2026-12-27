"""Per-platform social-media controls. CSS selectors are best-effort (sites change); path rules are the dependable part."""
from __future__ import annotations

import re
from typing import Any


def F(fid: str, label: str, desc: str, tags: tuple[str, ...] = (), css: tuple[str, ...] = (),
      home_css: tuple[str, ...] = (), paths: tuple[str, ...] = ()) -> dict[str, Any]:
    return {"id": fid, "label": label, "desc": desc, "tags": list(tags), "css": list(css), "home_css": list(home_css), "paths": list(paths)}


def P(pid: str, name: str, hue: int, hosts: tuple[str, ...], home: tuple[str, ...], *features: dict[str, Any]) -> dict[str, Any]:
    return {"id": pid, "name": name, "hue": hue, "hosts": list(hosts), "home": list(home), "features": list(features)}


PLATFORMS: list[dict[str, Any]] = [
    P("youtube", "YouTube", 4, ("youtube.com",), ("/",)),  # its own options live on the YouTube page
    P("facebook", "Facebook", 214, ("facebook.com", "fb.com"), ("/", "/home.php"),
      F("feed", "Hide the news feed", "Posts from friends, pages and groups on your home page.", ("feed",),
        home_css=('[role="feed"]', 'div[data-pagelet="FeedUnit"]')),
      F("reels", "Hide Reels and short videos", "Removes Reels from menus and blocks the Reels pages.", ("shortvideo",),
        css=('a[href*="/reel/"]', 'a[href*="/reels/"]', '[aria-label="Reels"]', 'div[data-pagelet*="Reels"]'),
        paths=(r"^/reels?(/|$)",)),
      F("watch", "Hide Watch videos", "Removes the Watch tab and blocks the Watch pages.", ("shortvideo", "explore"),
        css=('a[href^="/watch"]', 'a[href*="facebook.com/watch"]'), paths=(r"^/watch(/|$)",)),
      F("stories", "Hide Stories", "The Stories row and story pages.", ("stories",),
        css=('div[aria-label="Stories"]', '[data-pagelet="Stories"]', 'a[href*="/stories/"]'), paths=(r"^/stories(/|$)",)),
      F("marketplace", "Hide Marketplace", "Removes the Marketplace tab and pages.", ("explore",),
        css=('a[href*="/marketplace"]',), paths=(r"^/marketplace(/|$)",)),
      F("sidebar", "Hide the right sidebar", "Sponsored boxes, birthdays and contacts.", ("sidebar",),
        css=('div[role="complementary"]',))),
    P("instagram", "Instagram", 330, ("instagram.com",), ("/",),
      F("feed", "Hide the home feed", "Posts on your home page.", ("feed",), home_css=("article",)),
      F("reels", "Hide Reels", "Removes Reels from the menu and blocks the Reels pages.", ("shortvideo",),
        css=('a[href^="/reels"]', 'a[href*="/reel/"]'), paths=(r"^/reels?(/|$)",)),
      F("explore", "Hide Explore", "Removes the Explore tab and blocks the Explore pages.", ("explore",),
        css=('a[href^="/explore"]',), paths=(r"^/explore(/|$)",)),
      F("stories", "Hide Stories", "Story links and story pages.", ("stories",),
        css=('a[href^="/stories/"]',), paths=(r"^/stories(/|$)",))),
    P("x", "X (Twitter)", 203, ("x.com", "twitter.com"), ("/", "/home"),
      F("feed", "Hide the home timeline", "Posts on your For you and Following timelines.", ("feed",),
        home_css=('[data-testid="primaryColumn"] [aria-label^="Timeline"]', 'article[data-testid="tweet"]', '[data-testid="cellInnerDiv"]')),
      F("trends", "Hide trends and who to follow", "The right-hand suggestion boxes.", ("sidebar", "explore"),
        css=('[data-testid="sidebarColumn"] section[role="region"]', '[aria-label="Trending"]', '[aria-label="Who to follow"]', '[aria-label="Subscribe to Premium"]')),
      F("explore", "Hide Explore", "Removes the Explore tab and blocks the Explore pages.", ("explore",),
        css=('a[href="/explore"]',), paths=(r"^/explore(/|$)",)),
      F("promo", "Hide Premium and Grok links", "Menu entries that promote paid features.", ("sidebar",),
        css=('a[href="/i/grok"]', 'a[href="/i/premium_sign_up"]', 'a[aria-label="Grok"]'))),
    P("tiktok", "TikTok", 349, ("tiktok.com",), ("/",),
      F("foryou", "Block the For You feed", "The endless video feed on the home page.", ("feed", "shortvideo"),
        home_css=('[data-e2e="recommend-list-item-container"]',), paths=(r"^/$", r"^/foryou(/|$)")),
      F("explore", "Block Explore", "The Explore and discover pages.", ("explore",),
        css=('a[href="/explore"]',), paths=(r"^/explore(/|$)", r"^/discover(/|$)")),
      F("live", "Block LIVE", "Live streams.", ("shortvideo",), css=('a[href="/live"]',), paths=(r"^/live(/|$)",)),
      F("videos", "Block every video page", "Any page for a single video. Search and profiles still open.", ("shortvideo",),
        paths=(r"^/@[^/]+/video/",))),
    P("reddit", "Reddit", 16, ("reddit.com",), ("/", "/best", "/hot", "/new", "/top", "/rising", "/popular", "/all", "/r/popular", "/r/all"),
      F("feed", "Hide the home feed", "Posts on the home, Popular and All pages.", ("feed",),
        home_css=("shreddit-feed", "shreddit-post", "#siteTable")),
      F("popular", "Hide Popular and All", "Removes the links and blocks those pages.", ("explore",),
        css=('a[href="/r/popular/"]', 'a[href="/r/all/"]', 'a[href="/explore/"]'),
        paths=(r"^/r/(popular|all)(/|$)", r"^/(popular|all)(/|$)", r"^/explore(/|$)")),
      F("comments", "Hide comments", "Comment threads under posts.", ("comments",), css=("shreddit-comment-tree", "#commentarea")),
      F("sidebar", "Hide the right sidebar", "Community boxes and recent posts.", ("sidebar",),
        css=("#right-sidebar-container", "div.side"))),
    P("linkedin", "LinkedIn", 201, ("linkedin.com",), ("/", "/feed"),
      F("feed", "Hide the feed", "Posts on your home page.", ("feed",),
        home_css=(".scaffold-finite-scroll", "div.feed-shared-update-v2")),
      F("news", "Hide LinkedIn News", "The trending news box.", ("sidebar", "explore"),
        css=("#feed-news-module", ".news-module", "section.news-module")),
      F("chat", "Hide the chat bubble", "The messaging window pinned to the corner.", ("sidebar",),
        css=("#msg-overlay", ".msg-overlay-container"))),
    P("pinterest", "Pinterest", 355, ("pinterest.com",), ("/",),
      F("feed", "Hide the home feed", "The endless grid of pins on the home page.", ("feed",),
        home_css=('[data-test-id="homefeed-feed"]', '[data-test-id="pinWrapper"]')),
      F("ideas", "Hide Ideas and Today", "Removes the links and blocks those pages.", ("explore",),
        css=('a[href="/ideas/"]', 'a[href="/today/"]'), paths=(r"^/ideas(/|$)", r"^/today(/|$)")),
      F("shopping", "Hide Shopping", "Removes the links and blocks the shopping pages.", ("explore",),
        css=('a[href^="/shopping"]',), paths=(r"^/shopping(/|$)",))),
    P("threads", "Threads", 0, ("threads.net", "threads.com"), ("/",),
      F("feed", "Block the home feed", "The home page feed.", ("feed",), paths=(r"^/$",)),
      F("search", "Block Search", "The search and discover pages.", ("explore",), paths=(r"^/search(/|$)",))),
    P("snapchat", "Snapchat", 52, ("snapchat.com",), ("/",),
      F("spotlight", "Block Spotlight", "Short videos.", ("shortvideo",), css=('a[href*="/spotlight"]',), paths=(r"^/spotlight(/|$)",)),
      F("discover", "Block Discover and Stories", "Publisher stories and discovery.", ("stories", "explore"),
        css=('a[href*="/discover"]',), paths=(r"^/discover(/|$)", r"^/stories(/|$)"))),
    P("tumblr", "Tumblr", 213, ("tumblr.com",), ("/", "/dashboard"),
      F("feed", "Hide the dashboard feed", "Posts on your dashboard.", ("feed",),
        home_css=('[data-testid="timeline"]', "article")),
      F("explore", "Hide Explore", "Removes the link and blocks Explore.", ("explore",),
        css=('a[href="/explore"]',), paths=(r"^/explore(/|$)",)),
      F("radar", "Hide Radar", "The suggested-post box.", ("sidebar",), css=('aside[aria-label="Radar"]', ".radar"))),
    P("twitch", "Twitch", 265, ("twitch.tv",), ("/",),
      F("home", "Block the home page", "Recommended streams and videos.", ("feed",), paths=(r"^/$",)),
      F("browse", "Block Browse", "The category and directory pages.", ("explore",),
        css=('a[href="/directory"]',), paths=(r"^/directory(/|$)",)),
      F("sidebar", "Hide the channel sidebar", "Recommended channels on the left.", ("sidebar",),
        css=("#side-nav", '[data-test-selector="side-nav"]')),
      F("chat", "Hide chat", "The live chat panel.", ("comments",),
        css=('[data-test-selector="chat-room-component-layout"]', "div.chat-shell"))),
    P("bluesky", "Bluesky", 205, ("bsky.app",), ("/",),
      F("feed", "Hide the feed", "Posts on the home page.", ("feed",),
        home_css=('div[data-testid^="feedItem-by-"]', '[data-testid="followingFeedPage-feed-flatlist"]')),
      F("trending", "Hide trending topics", "Trending boxes in the sidebar.", ("sidebar", "explore"),
        css=('[aria-label="Trending"]',))),
    P("quora", "Quora", 8, ("quora.com",), ("/",),
      F("feed", "Block the home feed", "The endless feed of answers on the home page.", ("feed",),
        home_css=('[class*="paged_list_wrapper"]',), paths=(r"^/$",))),
]

_BY_ID = {p["id"]: p for p in PLATFORMS}
_HOSTS: dict[str, dict[str, Any]] = {h: p for p in PLATFORMS for h in p["hosts"]}
for _p in PLATFORMS:  # fail at import, not in the field, if a rule is malformed
    for _f in _p["features"]:
        for _rx in _f["paths"]:
            re.compile(_rx)
        for _sel in (*_f["css"], *_f["home_css"]):
            assert not re.search(r"[{}<>;\\]", _sel), _sel


def platform(pid: str) -> dict[str, Any] | None:
    return _BY_ID.get(pid)


def platform_for_host(host: str) -> dict[str, Any] | None:
    labels = host.split(".")
    for i in range(len(labels)):
        p = _HOSTS.get(".".join(labels[i:]))
        if p:
            return p
    return None


def all_hosts() -> list[str]:
    return list(_HOSTS)


def public_registry() -> list[dict[str, Any]]:
    """What the dashboard needs to draw the controls. Selectors and rules stay on the server."""
    return [
        {"id": p["id"], "name": p["name"], "hue": p["hue"], "hosts": p["hosts"],
         "features": [{"id": f["id"], "label": f["label"], "desc": f["desc"], "tags": f["tags"]} for f in p["features"]]}
        for p in PLATFORMS
    ]
