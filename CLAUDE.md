# Project notes for Claude

## What this is
RTI Compare: a PyQt5 desktop app to compare two RTI captures (.ptm or .rti/HSH) of the
same object, side by side or with a curtain (A left, B right). Used to see e.g. whether
glass has degraded between captures a month apart.

- Started as a fork of Butterfly Viewer (olive-groves/butterfly_viewer, GPL-3.0). The
  original photo viewer has been removed at the owner's request: keep only RTI Compare.
- The comparison features are ported from the owner's web tool Luanxdxd/rti-compare
  (OpenLIME, works on online exports). Behaviour should stay consistent with that tool:
  Ctrl/Cmd + drag = light, centre = overhead, edge = raking; light (x, y) in -1..1 with y up;
  raking presets Top/Right/Bottom/Left at an elevation; Align B (dx, dy in A pixels, scale %,
  rotation °) remembered per file pair; PNG screenshot of A and B with labels, light and date.

## Code
- `app/rti_compare.py` — entry point and main window (toolbar, modes, loading in a QThread,
  alignment dock, screenshot, QSettings).
- `app/rti_canvas.py` — canvas widget: pan/zoom camera in reference (A) pixels, light control,
  curtain handle, overlays. Renders only the visible region at screen resolution, cached.
- `app/rti_formats.py` — PTM (LRGB/RGB/LUM, uncompressed) and HSH .rti (4/9/16 terms, 8-bit)
  readers and relighting with numpy. Rows are flipped on load (files are bottom-up);
  View menu can switch this off.
- `start-windows.bat`, `start-mac.command`, `start-linux.sh` — create `.venv` on first run,
  install `requirements.txt`, start the app.
- `voorbeelden/` — two synthetic test PTMs (B has an extra "scratch").

Format support was verified only against synthetic files written to the same layout,
not against real RTIBuilder output yet. If real files look wrong, check: PTM RGB
coefficient layout (assumed per colour plane), HSH scale/bias, and row orientation.

## Working with the owner
- The owner is not a developer and writes in Dutch: answer in Dutch, explain steps
  plainly (where to click, what to double-click), no unexplained jargon.
- The owner starts the app with the start scripts; keep those working on Windows and macOS.
- User-facing UI text in the app is English (like the web tool); README is Dutch.
- Run headless checks with `QT_QPA_PLATFORM=offscreen`.

## Ready-to-run downloads
`.github/workflows/build.yml` bundles the app with PyInstaller (onedir, windowed) on
windows-latest and macos-latest (Apple silicon only), runs `--selftest` on the example
files, and when a release is published on GitHub attaches RTI-Compare-Windows.zip and RTI-Compare-Mac.zip to it.
This cloud environment may not push tags: the owner publishes releases in the GitHub UI.
Unsigned: first launch needs "More info → Run anyway" (Windows) or
right-click → Open (Mac). The start scripts stay for developers.
