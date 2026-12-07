# beatsync

[中文](README.md) | **English**

A beat-synced music-video generator: drop in an audio file, get an editor with a live preview, and export an MV that cuts on the beat.

- **UI**: Python + PySide6
- **Render core**: Rust (tiny-skia, per-frame software rasterizer)
- **Encoding**: ffmpeg

![preview](screenshots/smoke-v153.png)

## Features

- Beat analysis (BPM / phase / onset envelope / spectrum), waveform with beat grid, live preview rendered by the same Rust core that exports the final video.
- Lyrics: built-in demo lyrics, `.lrc` / plain text import, or **auto-fetch from NetEase Cloud Music** (search, pick a version, translation lines included).
- **8 layouts** — Bauhaus, VHS, HUD, Zine, Minimal, Swiss, Editorial, Brutal — changing the layout changes the whole composition; **11 palettes** (classic, neon, acid, mono, tape, sunset, forest, ice, candy, auto, custom) only change colors. Custom palettes support cover-derived colors and 2–4 stop gradients.
- 29 toggleable layers and ~40 parameters: radial spectrum, beat rings, ray bursts, tossed shapes, grain, hatch, vignette, scanlines, halftone, letterbox, impact rings, flash, light sweep…
- 8 extra effects: toss ghost trails, beat bursts, bottom waveform, floating dust, camera shake, RGB split, glitch slices, beat zoom. Most of them can **trigger adaptively on the beat envelope**.
- Export: whole song or a time range, with a queue; parallel rendering (`--jobs`) and tunable x264 settings.
- Cover layer (independent toggle + scale/opacity/offset), per-section layout/palette/layers overrides, word-level lyric highlight, undo/redo, presets with thumbnails, drag & drop, recent projects.
- Export mp4 (H.264/HEVC, CRF/preset), gif, or PNG sequence; range + queue + cancel.
- Project files (`.bsproj`), pytest tests, single-file exe + onedir portable zip.

## Screenshots

| Bauhaus | VHS | HUD | Zine |
| --- | --- | --- | --- |
| ![](screenshots/smoke-v153.png) | ![](screenshots/v160-vhs.png) | ![](screenshots/v160-hud.png) | ![](screenshots/v160-zine.png) |

## Quick start (from source)

Requirements: Python 3.10+, Rust toolchain, ffmpeg.

```bash
git clone https://github.com/disk-link/beatsync.git
cd beatsync

# render core
cd core
cargo build --release
cd ..

# GUI
cd app
python -m pip install -r requirements.txt
python app.py
```

The GUI looks for `beatsync-core.exe` next to the app, in `_runtime_dirs()`, or at the path in `BEATSYNC_CORE`.
ffmpeg is resolved from `BEATSYNC_FFMPEG` → `vendor/ffmpeg.exe` → `PATH`; you can also use *Project → Choose ffmpeg…*.

## Usage

1. **Open audio** (flac / mp3 / wav / m4a / aac).
2. Wait for the analysis; drag the waveform or slider to seek.
3. Pick a **style**; fine-tune **layers** (click a layer to see only its parameters).
4. Lyrics: *Lyrics → Import…*, or *Fetch from NetEase…*, or keep the built-in demo lines.
5. Hit **Export video** — choose a range if you want a teaser clip.

Keyboard: `Space` play/pause, `←/→` jump one beat, `Ctrl+O` open project, `Ctrl+S` save project.

Language: switch between **中文 / English** in the top bar (the app restarts); or start with `--lang en` / `BEATSYNC_LANG=en`.

## CLI

```bash
# one frame
beatsync-core render --project project.json --frame 900 --png out.png

# a range, with parallel rendering
beatsync-core render --project project.json --start 30 --end 90 --jobs 6 --preset veryfast --crf 21

# export from the frozen GUI build
beatsync.exe --audio "song.flac" --export "out.mp4" --style neon --start 0 --end 12
```

## Performance

Measured on a 12-thread desktop, 1920×1080, 30 fps, 3684 frames:

| Version | Time | Speed | Output |
| --- | --- | --- | --- |
| v1.2.1 | 537 s | 6.9 fps | 168 MB |
| v1.3.0+ | 206 s | 17.9 fps | 112 MB (crf 21) |

Parallel rendering: frames are rendered on N threads and written to ffmpeg in order; pixels are identical to single-threaded output.

## Privacy

The repo contains no personal paths, music files or credentials. The GUI stores its last session in `%APPDATA%\beatsync\ui-state.json` locally and never uploads anything; network access is only used when you ask for NetEase lyrics.

## License

MIT — see [LICENSE](LICENSE). Bundled fonts are covered by their own licenses, see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

The bundled demo lyrics are from *808Monster — MONEY IN MY POCKET* and are only used as sample text; replace them with your own lyrics for real projects.
