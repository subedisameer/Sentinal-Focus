# Changelog

## 2.19
- Curated the Ambient Sound list: fewer, more natural-sounding options instead of a long menu.
  Removed the five generated "focus frequency" tracks (binaural/isochronic tones, 8D rotating
  audio) along with Thunderstorm, Wind, Wind With Crickets, Bonfire, Frogs At Night, Library,
  Class Room and Wilderness. Added **Waterfall** (a continuous broadband roar, distinct from the
  gentler Stream) and **Lo-fi Study Loop** (a simple original procedural chord loop with a soft
  vinyl-crackle texture, built the same way every other sound here is - not a recording of, or
  modelled on, any real song). Rain also got a quieter low rumble layer and a slow gain "breathing"
  wobble so it sounds less flat. The quick-mix presets were updated to match (two retired presets
  that leaned on Bonfire/Wind are now "Waterfall calm" and "Lo-fi study"), and the long-break sound
  now defaults to Rain instead of a generated tone.

## 2.18
- New: **Reset Sound**, from the tray menu. Loop one short audio clip of your own choosing (for a
  break between tasks, say). This is a real audio file rather than a generated sound, so you supply
  it yourself from your own computer through a new page (tray icon → Reset Sound...) - it is never
  bundled with Sentinel and never leaves your machine. It asks before every single repeat rather than
  looping on its own, so it never runs unattended.

## 2.17.2
- No app changes. v2.17.1's build got past the spec-path bug but then failed one step later: the
  checksum-writing script in the release pipeline listed the files in `release/` while also writing
  a new file into that same folder, so it sometimes tried to hash the checksums file while still
  writing it ("used by another process"). The checksums are now computed fully in memory first,
  then written once, so the race can't happen. This release exists only to get a real installer out;
  the actual fixes are the ones listed under 2.17 and 2.17.1 below.

## 2.17.1
- Fix: the Windows build (`installer/sentinel.spec`) referenced its own files with paths that
  PyInstaller silently doubled up (e.g. `installer/installer/run_sentinel.py`), so the very first
  real release built from this repository failed before it could produce an installer. All paths in
  the spec are now anchored to the repository root instead, and the fix was verified with a real
  local build before being pushed.
- Fix: the dashboard window no longer offers to sign you into your Microsoft/Google account or sync
  your real browsing data into it (`--disable-sync`) - that offer could appear even in the window's
  own isolated profile, because it's driven by the Windows-level signed-in account rather than
  anything stored in that profile. This can't guarantee every Edge-authored popup is suppressed, but
  it stops the sync/account-linking one, which is what made this window look like a browser instead
  of Sentinel's own app.

## 2.17
- Fix: the dashboard window now opens in its own dedicated browser profile, separate from your
  regular Edge/Chrome - it no longer shares a process pool with (and so can't be disturbed by) your
  own browsing, and it's reliably identifiable as Sentinel's. Opening the dashboard also now asks
  any previous dashboard window still running to close first, so repeated opens never silently
  stack up extra browser processes. This targets the kind of stuck, invisible-cursor, un-closable
  window one of these could turn into (most likely Windows itself leaving a "ghost" of a crashed or
  hung window behind) - it reduces real contributing causes, but a Windows-level compositor glitch
  like that can in principle still happen to any app's window; if it ever does again, restarting
  Windows Explorer from Task Manager is the quick fix (a full restart always works too).
- Fix: Sentinel's own proxy watchdog now recognizes and cleans up a stale proxy entry left behind
  by a previous run that got killed non-gracefully (Task Manager, a crash, power loss) and later
  restarted on a different port - previously this sat broken until `repair.bat` was run by hand.

## 2.16
- New: Focus To-Do has a "Food & Recovery" section in the sidebar - your own meal schedule, a
  Kathmandu winter pantry guide, and 10 easy, gut-friendly recipes, plus a one-line daily log of
  mood, gut feeling and what you ate. When yesterday's gut feeling was logged as rough, the recipe
  list automatically leads with the gentlest options. Everything here stays on your own computer;
  nothing is sent anywhere, and it's a personal reference, not medical advice.

## 1.1.0
- New: Focus To-Do section — tasks, projects, folders, a Pomodoro/stopwatch timer with full-screen focus mode,
  22 generated ambient sounds, 6 alarm sounds, an events timeline, a growing forest, achievements, a focus-time
  ranking of your own best days, a Report page, and 12 generated backgrounds plus your own pictures.
- New: YouTube — blur the video player, and a whole-page grey/blur/both effect.
- New: Pages — pick any website, or just part of one, and grey or blur it.
- Change: only YouTube is grey by default now; existing installs are migrated automatically.
- Fix: the Focus To-Do page could fail to load its data (a missing API route); fixed before release.

## 1.1.0
- New: Focus To-Do — tasks, a Pomodoro/stopwatch timer, 22 generated ambient sounds, 6 alarm sounds, an events timeline, a
  growing forest, achievements, a focus-time ranking, a Report page, and 12 generated backgrounds plus your own pictures.
- New: Focus frequencies — binaural 40Hz gamma, isochronic alpha/theta/Schumann tones, and a rotating "8D audio" effect.
- New: Pages — pick any website, or just part of one, and grey or blur it.
- New: YouTube — blur the video player, and a whole-page grey/blur/both effect.
- New: a redesigned tray/taskbar icon.
- Change: only YouTube is grey by default now; existing installs are migrated automatically.
- Fix: the install scripts no longer create a second, unsigned copy of Python - the exact pattern Smart App Control is designed
  to catch - so a normal source install no longer needs it turned off. See docs/SIGNING.md.
- Fix: the Focus To-Do page could fail to load its data (a missing API route), and a rare sound-mixer clipping edge case;
  both found and fixed before release.
- Build: shipped web assets minified (~25% smaller), bundled binaries UPX-compressed, no behaviour change either way.

## 1.0.0
- Security: sign-in, password, security and payment pages never receive injected code, even on a site you listed.
- Security: removing the certificate, switching the proxy off or turning off start-up now needs the cooling-off pause.
- New: one-click "Set everything up" (certificate, protection, start-up, Start-menu entry, Firefox).
- Tests: API, cooling-off and sign-in-path tests added.
- Per-site controls for 14 social platforms; presets; per-site grey and media blur.
- Grey pages with a colour window around the search bar; YouTube options; custom CSS per site.
- Works in every browser including private windows; browser check page and "browsers seen" indicator.
- Optional browser lock (Edge, Chrome, Brave policy) and optional private-window block.
- Dark and light themes with accent colours.
- Windows installer (no admin rights), portable build, GitHub Actions release pipeline, per-computer certificate with a clear name.
- Fix: speculative browser connections (very common in Edge and Chrome) could switch page changes off for 10 minutes.
- Fix: settings edits after the first save could be lost in the dashboard.
