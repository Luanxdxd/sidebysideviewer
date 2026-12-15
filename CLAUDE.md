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
  curtain handle, overlays. Two versions from `make_canvases()`: `GpuCanvas` (QOpenGLWidget)
  and the fallback `CpuCanvas` (numpy; only the visible region, coarser while dragging light).
- `app/rti_gpu.py` — OpenGL 2 relighting: coefficients in RGBA textures (shared by all canvases,
  uploaded in strips while numpy draws), shader does value = raw * weights + constant. `probe()`
  picks GPU or CPU; the CPU is used offscreen, without a driver, when a capture doesn't fit, or
  with `RTI_COMPARE_CPU=1`. Don't use PyQt5's `gl.glTex(Sub)Image2D`: it crashes (seen on
  Windows, PyQt5 5.15.11); use `QOpenGLTexture.setData`. `win.grab()` misses overlays on a
  GpuCanvas: take test pictures with `QScreen.grabWindow`.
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

## Look of the app
The owner prefers the original look (as on `main`) over the dark "modern UI". Don't merge `modern-ui`;
it is only kept. Branch `modern-ui-gpu` is the modern UI with the GPU relighting.

## Status of the GPU relighting (branch `gpu-relighting`)
Differs at most 1/255 from numpy for all formats (synthetic data). Measured on Intel UHD Graphics,
two 6000×4000 HSH-9 captures: 32–60 fps while moving the light; copying to the card takes about 6 s.
`--selftest` runs offscreen and so only covers the CPU fallback. Not tested yet: macOS, screens with
display scaling (Retina), the PyInstaller build with a GPU, real RTIBuilder files.
