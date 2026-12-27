# Changelog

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
