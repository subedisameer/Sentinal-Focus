# Sentinel Focus

**One small app that calms the web in every browser on your Windows PC — plus a built-in tasks, timer and focus-sounds workspace.**
No extension to install in each browser or profile, no account, no telemetry.

Sentinel Focus runs quietly in the system tray. It turns pages grey (keeping the search bar in colour), hides feeds, Reels, Shorts
and other attention traps on the social sites you choose, lets you pick any page on the web and grey or blur it, write your own
CSS for any site (like Stylus), and covers every browser at once, private windows included. Open **Focus To-Do** from the tray for
a self-contained Pomodoro timer, task list, ambient sounds and a growing forest — no sign-in, nothing leaves your computer.

## Why

Most "focus" tools are either a single-browser extension (dead the moment you open a different browser) or a web app with an
account, a subscription and a server somewhere logging what you do. Sentinel Focus is neither: it sits beneath every browser on
the machine, keeps everything it knows about you in one file on your own disk, and is fully open source so you can read exactly
what it does before you trust it with your traffic.

## Features

- **Grey or blur any page you pick.** Paste a web address — a whole site or just part of one, like `youtube.com/shorts` — and
  choose grey, blur, both, or leave it alone. The most specific rule wins, so you can blur one section and leave the rest untouched.
- **14 social platforms, one by one:** Facebook, Instagram, X, TikTok, Reddit, LinkedIn, Pinterest, Threads, Snapchat, Tumblr,
  Twitch, Bluesky, Quora and YouTube. For each: grey it, blur photos and videos, and hide or block its feed, Reels, Stories,
  Explore pages, suggestion boxes or comments. Presets switch a whole category on across every site in one click.
- **YouTube options:** hide Shorts, the home feed, topic chips, suggested videos, comments and end screens; turn off autoplay;
  blur thumbnails or the player itself; or apply one grey/blur effect to the whole site independent of everything else.
- **Styles:** write your own CSS for any site, in every browser at once, like Stylus.
- **Every browser, one install:** Edge, Chrome, Brave, Opera, Firefox, including private windows. A built-in check page tells you
  whether each browser is covered.
- **Focus To-Do** — a full productivity workspace, built in, no account:
  - Tasks with projects, folders, priorities, due dates, subtasks and repeats, plus smart lists (Today, This Week, Overdue...)
  - A Pomodoro and stopwatch timer, a bottom-of-screen widget, and a distraction-free full-screen focus mode
  - **22 generated ambient sounds** (rain, wind, cafe, library, bonfire, forest...) that mix together freely, plus **6 alarm sounds** —
    all synthesised live, not audio files, so there's nothing to download and nothing anyone's copyright to worry about
  - **Focus frequencies:** a binaural 40Hz "gamma" tone (needs headphones), isochronic alpha/theta/Schumann-resonance tones that
    work on any speaker, and a rotating "8D audio" effect — generated tones, not a copy of any song
  - A day timeline for events, a growing forest tied to your focus time, achievements, a personal focus-time ranking, a Report
    page with charts, and 12 generated backgrounds plus your own uploaded pictures
- **Reset Sound** (tray menu) — loop one short audio clip of your own choosing, e.g. for a quick break between tasks. Unlike the
  generated sounds above, this is a real audio file, so you supply it yourself from your own computer; it is never bundled with
  Sentinel, never leaves your machine, and asks before every single repeat rather than looping unattended.
- **Cooling-off pause** before pausing, turning off or quitting, so a passing impulse does not undo your setup.
- Dark and light themes with accent colours, settings backup, starts with Windows, tray icon, Start-menu entry you can pin.

## Install

1. Open the [latest release](../../releases/latest).
2. Download **SentinelFocus-Setup-x.y.z.exe** (or the *Portable* zip).
3. Run it. No administrator rights are needed.
   - If **Windows SmartScreen** shows a notice (normal for new or unsigned software), click *More info*, then *Run anyway* — but
     only if you downloaded it from this repository and its SHA-256 matches `SHA256SUMS-*.txt`.
   - If **Smart App Control** (Windows Security > App & browser control) is turned on, it will likely block the compiled installer,
     since it is a brand-new unsigned file with no history — that is Smart App Control working as designed, not a bug here. The
     "run from source" option below avoids this entirely, with no security feature turned off; see
     [docs/SIGNING.md](docs/SIGNING.md) for exactly why, and what real code signing would take.
4. On first start the app opens its setup page. Click **Install** next to the certificate and confirm the Windows prompt. Sentinel
   then turns itself on, starts with Windows and adds itself to the Start menu (right-click it to pin it to Start or the taskbar).
5. Fully close and reopen your browsers once.

**To keep Smart App Control fully on with no exceptions, run from source instead** (Python 3.12+, already signed by the Python
Software Foundation): download the **Source code** zip from the same release, extract it, and double-click `install.bat`. It
installs into your own Python and never creates a second, unsigned executable — see [docs/SIGNING.md](docs/SIGNING.md) for why
that matters.

### If you downloaded the source code zip

You only need two things: **`README.md`** (this file) and **`install.bat`** — double-click it. `uninstall.bat` and `repair.bat`
are the other two you might ever touch (remove it, or fix the network settings if it was closed abnormally). `run.bat`,
`Sentinel.pyw`, `requirements.txt` and the `sentinel/` and `assets/` folders are what those scripts use to actually run the app —
leave them alone and in place. Everything else at the top level (`tests/`, `tools/`, `docs/`, `installer/`, `.github/`) is
developer tooling: tests, the release pipeline, and extra documentation — safe to ignore if you're just running the app.

## How it works

Sentinel runs a small proxy that only your own computer can reach and points Windows at it, so every browser follows. Almost all
traffic passes straight through untouched. Only the sites you choose are decrypted, using a certificate created on **your**
computer the first time you run it (never shipped, never shared). Sign-in, banking, payment and mail pages are never decrypted.

Check any browser at any time: System page, **Check a browser**.

## Honest limits

- It is friction, not a lock. Anyone with access to the PC can quit or uninstall it.
- Hiding menus and boxes depends on each site's layout, which changes. Blocking pages by address (for example `/reels`) is the
  dependable part. Add your own rules on the Pages or Styles page when a site changes.
- If the app is killed abnormally the Windows proxy setting can stay on and pages stop loading: run **Repair network settings**
  from the tray, or `repair.bat`.
- Apps that pin certificates are not decrypted (they tunnel through untouched).
- The binaural 40Hz track only works with headphones; through speakers the two tones just mix together.

## Privacy and security

Everything stays on your computer, including your Focus To-Do tasks, timer history and settings — one file, no account, no
server. No telemetry, no network requests of its own. See [docs/PRIVACY.md](docs/PRIVACY.md) and [.github/SECURITY.md](.github/SECURITY.md). Trouble with
Edge or private windows, or with Smart App Control? See [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) and
[docs/SIGNING.md](docs/SIGNING.md).

## Build

```
python -m pip install -r requirements.txt pytest pyinstaller
python -m pytest -q tests
pyinstaller --noconfirm installer/sentinel.spec
```
GitHub Actions builds the installer on every tag (`v*`) and attaches it, with checksums, to the release — minifying the shipped
web assets and UPX-compressing the bundled binaries along the way, with no change in behaviour. Signing: [docs/SIGNING.md](docs/SIGNING.md).

## Credits and licence

MIT licensed, see [LICENSE](LICENSE). Built on [mitmproxy](https://mitmproxy.org) (MIT). All sounds and backgrounds are generated
code, not samples or stock assets.
