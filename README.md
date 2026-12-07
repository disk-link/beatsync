# beatsync

[English](README_EN.md) | **中文**

![release](https://img.shields.io/github/v/release/disk-link/beatsync?label=release) ![license](https://img.shields.io/github/license/disk-link/beatsync)

把一首歌变成卡点 MV 的桌面工具：读取音频的 BPM / 拍位 / 起音 / 频谱，用 Rust 渲染核心逐帧画出动态画面，再交给 ffmpeg 编码成 1080p 视频。歌词、版式、配色、每个图层的参数都能在界面里调。

> Beat-synced music video generator for Windows: PySide6 GUI + a tiny-skia Rust render core, ten color palettes, per-layer controls, LRC / NetEase lyrics, and parallel 1080p export.

![主界面](screenshots/smoke-v153.png)

| 图层设置（点哪个看哪个） | 版式与配色 |
| --- | --- |
| ![图层](screenshots/layers-spectrum.png) | ![风格](screenshots/style-montage.png) |

### v2.7.0 功能包
- 预览 1:1、歌词逐词高亮与行级 ±0.1s、撤销/重做、分段拖动排序、预设缩略图与按 BPM 推荐、拖拽打开/最近工程/导出后开目录、片头封面、mp4/gif/PNG 序列与编码选项、检查更新、分析磁盘缓存。

## 功能

- **节奏分析**：BPM、拍位相位、逐帧频谱、起音表（底鼓/军鼓/镲的包络峰），支持手动校正 BPM 与相位。
- **画面版式**：包豪斯（默认）、录像带、HUD、拼贴、极简；共 5 种结构不同的版式。
- **配色**：经典、霓虹、酸性、黑白、磁带、日落、森林、冰蓝、糖果，以及可从封面提取的自定义配色。
- **背景变体**：10 种（网格、大圆、同心环、网点、色带、环+斜线、错位色块、斜向色带、细环、大点阵），每个配色轮换顺序不同。
- **图层化控制**：30+ 个图层单独开关（频谱环、背景、常驻几何、抛掷、放射线、颗粒、歌词、中文条、片头、片尾、特效……），选中某个图层时右侧只显示它自己的参数。
- **特效**：拖影、拍点爆点、故障切片、镜头抖动、色差、拍点缩放、光斑、磁带条纹、雨丝等，可逐项开关；多数支持「跟随鼓点触发」。
- **预设 / 分段**：7 套内置预设一键套用，可保存/导入/导出；分段可按时间覆盖版式、配色与图层开关。
- **歌词**：内置 LRC 解析（含 offset、双语同时间戳合并）、网易云搜索/自动匹配并带翻译副行、批量补全音乐库歌词；歌词编辑器可改时间/文本/顺序，「逐字高亮」按进度染色。
- **歌曲信息**：「从网易云填充歌曲信息」自动填歌名/歌手/专辑/年份并下载封面，右下角显示「专辑 · 年份」。
- **导出**：Rust 核心多线程渲染 + ffmpeg 管道；支持区间导出与队列，1080p 30fps。
- **工程文件**：`.bsproj` 保存音频、版式、配色、分段、图层、参数、歌词，可重复编辑。
- **界面语言**：中文 / English。

## 环境要求

- Windows 10/11（主要开发平台）
- Python 3.10+
- Rust toolchain（自己构建渲染核心时需要；只跑源码也可以直接用预编译的 `beatsync-core.exe`）
- ffmpeg：`PATH` 里能找到，或在程序里「工程 → 选择 ffmpeg…」指定

## 从源码运行

```powershell
git clone https://github.com/disk-link/beatsync.git
cd beatsync

# 1) 构建渲染核心（第一次需要，约 1 分钟）
cd core
cargo build --release
cd ..

# 2) Python 界面
python -m venv .venv
.venv\Scripts\pip install -r app\requirements.txt
.venv\Scripts\python app\app.py
```

渲染核心缺失时界面会提示；也可以把 `beatsync-core.exe` 放在程序目录，或用环境变量 `BEATSYNC_CORE` 指定。

## 打包单文件 exe

```powershell
cd app
python -m PyInstaller beatsync.spec --noconfirm
# 产物：app\dist\beatsync.exe
```

`beatsync.spec` 会把 `core\target\release\beatsync-core.exe` 和 `app\fonts` 一起打包。

## 使用流程

1. 打开音频（flac / mp3 / wav / m4a / aac），等分析完成。
2. 顶栏选「版式」和「配色」，拖动进度条或在波形上定位，看下方预览。
3. 「图层」里勾选要显示的元素；点选某一层调它自己的参数。
4. 「歌词」菜单导入 LRC，或从网易云搜索/自动匹配；中文歌词会用副行显示。
5. 「导出视频」：可选区间、码率；导出完成后在指定目录得到 mp4。

## 命令行

```powershell
# 无界面导出（自动化/测权限用）
beatsync.exe --export out.mp4 --audio song.flac

# 指定版式与配色
beatsync.exe --export out.mp4 --audio song.flac --style vhs --palette neon

# 单帧截图（调试画风）
beatsync.exe --shot frame.png --at 30 --audio song.flac

# 自检：打印核心/ffmpeg/字体路径，写入 beatsync-selfcheck.txt
beatsync.exe --selfcheck

# 批量补歌词（默认只报告，--write 才落盘，覆盖前备份 .lrc.bak）
python app\lrc_backfill.py "D:\Music" --write
```

## 目录结构

```
app/        PySide6 界面、分析、歌词、导出、批量补词、打包配置
  fonts/    三款打包字体（Anton / IBM Plex Mono / HarmonyOS Sans SC）
core/       Rust 渲染核心（tiny-skia 逐帧光栅 + ffmpeg 管道）
docs/       性能、对比、MusicTag 逆向笔记
screenshots/
```

## 性能

| 项目 | 数值（8 核 12 线程 / 16GB） |
| --- | --- |
| 单帧 1080p（默认图层） | ≈ 48ms |
| 单帧 1080p（特效全开） | ≈ 67ms |
| 整片 3684 帧 | 约 2–3 分钟（并行渲染，取决于码率） |
| 预览（0.5 倍） | 单帧 20–25ms，常驻进程 + LRU 缓存 |
| 内存 | 界面常驻约 170MB |

更多数据见 [docs/PERF.md](docs/PERF.md)。

## 已知限制

- 主要面向 Windows；macOS/Linux 未测试。
- BPM/相位检测在 funk / phonk 等切分强的曲目上可能翻倍或减半，可在「节拍…」里手动校正。
- 画面节奏模型固定 4/4。
- 批量补歌词与歌曲信息依赖网易云公开接口，曲库/网络会变化。

## 更新记录与版本规则

- 改动记录见 [CHANGELOG.md](CHANGELOG.md)（开发中的内容在 `Unreleased`）。
- 版本与发布规则见 [VERSIONING.md](VERSIONING.md)。

## 许可

代码 MIT（见 [LICENSE](LICENSE)）。随仓库分发的字体与演示媒体说明见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。
