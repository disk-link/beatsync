# beatsync

[中文](README.md) | **English**

A beat-synced music-video generator: drop in an audio file, get an editor with a live preview, and export an MV that cuts on the beat.

- **UI**: Python + PySide6
- **Render core**: Rust (tiny-skia, per-frame software rasterizer)
- **Encoding**: ffmpeg

![preview](screenshots/v180-en.png)

## Features

- Beat analysis (BPM / phase / onset envelope / spectrum), waveform with beat grid, live preview rendered by the same Rust core that exports the final video.
- **5 layouts** — Bauhaus, VHS, HUD, Zine, Minimal — each with its own background, title, lyric treatment and corner furniture.
- **10 color palettes** — Classic, Neon, Acid, Mono, Tape, Sunset, Forest, Ice, Candy, plus a custom palette that can be extracted from the album cover.
- **10 background variants** per palette (grid, big circle, rings, halftone, color bands, offset blocks, dot field…).
- 30+ toggleable layers and ~40 parameters: radial spectrum, beat rings, ray bursts, tossed shapes, grain, hatch, vignette, scanlines, halftone, letterbox, impact rings, flash, light sweep, bokeh, tape stripes, rain…
- 11 extra effects (ghost trails, beat bursts, waveform, dust, shake, RGB split, glitch, beat zoom, bokeh, tape stripes, rain); most can **trigger on the beat envelope**.
- Presets (7 built-in + custom), sections that override layout / palette / layers per time range.
- Lyrics: `.lrc` / plain-text import, **NetEase search & auto-match** with translation lines, lyric editor, per-character karaoke highlight.
- Song info & cover: fill title/artist/album/year from NetEase, download the cover, derive a palette from it.
- Export: whole song or a range, with a queue; parallel rendering (`--jobs`) and tunable x264 settings.
- Project files (`.bsproj`), BPM/phase manual correction, single-file Windows build, Chinese/English UI.

## Screenshots

| Bauhaus | VHS | HUD | Zine |
| --- | --- | --- | --- |
| ![](screenshots/v180-en.png) | ![](screenshots/v160-vhs.png) | ![](screenshots/v160-hud.png) | ![](screenshots/v160-zine.png) |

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
3. Pick a **layout** and a **palette**; fine-tune **layers** (click a layer to see only its parameters).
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
beatsync.exe --audio "song.flac" --export "out.mp4" --style vhs --palette neon --start 0 --end 12
```

## Performance

Measured on a 12-thread desktop, 1920×1080, 30 fps:

| Metric | Value |
| --- | --- |
| Single frame (default layers) | ≈ 48 ms |
| Single frame (all effects) | ≈ 67 ms |
| Full 3684-frame export | ≈ 2–3 min (parallel, depends on bitrate) |
| Preview (0.5×) | 20–25 ms/frame, warm process + LRU cache |

See [docs/PERF.md](docs/PERF.md) for details.

## Privacy

The repo contains no personal paths, music files or credentials. The GUI stores its last session in `%APPDATA%\beatsync\ui-state.json` locally and never uploads anything; network access is only used when you ask for NetEase lyrics or song info.

## Contributing / versions

- Changelog: [CHANGELOG.md](CHANGELOG.md) (work in progress lives under `Unreleased`).
- Versioning and release rules: [VERSIONING.md](VERSIONING.md).

## License

MIT — see [LICENSE](LICENSE). Bundled fonts are covered by their own licenses, see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

The bundled demo lyrics are from *808Monster — MONEY IN MY POCKET* and are only used as sample text; replace them with your own lyrics for real projects.
