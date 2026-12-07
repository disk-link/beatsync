# beatsync

[English](README_EN.md) | **中文**

![release](https://img.shields.io/github/v/release/disk-link/beatsync?label=release) ![license](https://img.shields.io/github/license/disk-link/beatsync)


把一首歌变成卡点 MV 的桌面工具：读取音频的 BPM / 拍位 / 起音 / 频谱，用 Rust 渲染核心逐帧画出动态画面，再交给 ffmpeg 编码成 1080p 视频。8 种版式 × 11 套配色（可自定义 + 多阶渐变）、歌词、封面图层、每个图层的参数都能在界面里调。

> Beat-synced music video generator for Windows: PySide6 GUI + a tiny-skia Rust render core, 8 layouts × 11 palettes (custom colors + gradients), per-layer controls, LRC / NetEase lyrics, and parallel 1080p export.

![主界面](screenshots/smoke-v153.png)

| 图层设置（点哪个看哪个） | 八种版式 |
| --- | --- |
| ![图层](screenshots/layers-spectrum.png) | ![风格](screenshots/v283-styles-overview.png) |

### v1.6.0 结构性风格
- 新增 4 套换版式的风格：录像带（扫描线/时间码/REC）、HUD（同心圈/刻度/括号）、拼贴（网点/色块/纸片歌词）、极简（留白/细线/左下排版）。
- 「风格」下拉直接切换；旧的 5 套（包豪斯/霓虹/酸性/黑白/磁带）行为不变。

### v1.6.1 特效层
- 新增 8 个可开关特效：抛掷拖影、拍点爆点、底部波形、漂浮尘埃、镜头抖动、色差、故障切片、拍点缩放。
- 在「图层」里勾选并调参；默认关闭，全部关闭时画面与 v1.6.0 一致。

### v1.6.2 修复
- 导出队列失败可继续、导出可取消；命令行支持 `--style` / `--start` / `--end`。
- `--export` 缺音频会明确报错；`glitch_rate` 不再被悄悄截断；预览半分辨率下特效强度与成片一致。

### v1.7.0 特效跟随鼓点
- 拖影/爆点/故障/抖动/缩放/色差都有「跟随鼓点触发」开关（默认开），关闭则退回原来的固定触发方式。
- 触发用的是最近一次鼓点的衰减包络（半拍内），所以特效会紧贴鼓点起、随后衰减。

### v1.9.0 性能
- 像素特效逐行并行 + 颗粒噪声并行混合，1080p 单帧渲染（特效全开）约 127ms → 67ms，默认图层约 48ms；输出与旧版逐字节一致。

### v1.9.1 勾选式开关
- 特效参数里的 0/1 项（跟随鼓点触发等）现在是勾选框；其余数值参数仍是数字框。

### v2.0.0 鼓点检测
- 频谱通量起音检测 + 低频门控 + DP 节拍跟踪；节拍命中率与正/反拍能量显著改善，Mood 的 BPM 修正为 91.77。

### v2.1.0 版式 / 配色分开
- 「风格」= 版式（包豪斯/录像带/HUD/拼贴/极简），「配色」= 色板（随风格/经典/霓虹/酸性/黑白/磁带），可自由组合。
- 旧工程里 style=neon/acid/mono/tape 会自动映射为「包豪斯 + 对应配色」，画面不变。
- CLI：`--style bauhaus|vhs|hud|zine|minimal`、`--palette classic|neon|acid|mono|tape`。

### v2.2.0 预设 / 分段 / 歌词编辑 / 逐字高亮
- 顶栏「预设」：7 套内置外观一键套用，可保存/导入/导出自己的预设。
- 顶栏「分段」：按时间段覆盖版式与配色，也能每 N 小节自动轮换。
- 歌词菜单「编辑歌词…」：直接改时间/文本/顺序，改完即时生效。
- 歌词参数「逐字高亮」：已唱部分用强调色覆盖（部分版式跳过以保证对比度）。

## v2.8 新增

- **8 种版式**：包豪斯、录像带、HUD、拼贴、极简、瑞士网格、编辑部、粗野大字；换版式会换整套构图（标题、歌词排版、四角、背景）。
- **11 套配色 + 自定义**：经典、霓虹、酸性、黑白、磁带、日落、森林、冰川、糖果、随风格、自定义——自定义支持从封面自动提色和 2–4 阶渐变背景。
- **封面图层**：「图层 → 封面」独立开关，大小 / 透明度 / 水平 / 垂直偏移都能调；「在线」菜单可自动抓取网易云封面并提色。
- **歌词逐词高亮 + 行级 ±0.1s 微调**；**分段**里每段可以单独覆盖版式、配色和图层。
- **导出**：mp4（H.264 / HEVC，可选 CRF / preset）、gif、PNG 序列；支持区间、队列、取消。
- **其他**：预设 10 套（带缩略图 + 按 BPM 推荐）、撤销/重做、分段拖动排序、拖拽打开 / 最近工程、分析缓存、pytest 测试、`beatsync-portable-v2.8.x-win64.zip`（onedir，免解压）。

## 功能

- **节奏分析**：BPM、拍位相位、逐帧频谱、起音表（底鼓/军鼓/镲的包络峰），支持手动校正 BPM 与相位。
- **8 种版式 × 11 套配色**：版式决定构图，配色只管色板；自定义支持从封面提色与多阶渐变背景。
- **图层化控制**：32 个图层单独开关（封面、频谱环、背景变体、常驻几何、抛掷、放射线、颗粒、歌词、中文条、片头、片尾压黑、斜纹、暗角、扫描线……），选中某个图层时右侧只显示它自己的参数。
- **歌词**：内置 LRC 解析（`[mm:ss.xx]`、`[mm:ss.xx-1]` 变体、`[offset:]`、双语同时间戳合并）、可从网易云搜索/自动匹配并带翻译副行；支持逐词高亮、行级 ±0.1s、歌词编辑器和批量补全音乐库歌词。
- **卡点**：抛掷物按起音逐个投出（鼓点越密投得越快）；四角标随重音脉冲；小节线切背景。
- **导出**：Rust 核心多线程渲染 + ffmpeg 管道，1080p 30fps 约 18 fps；支持 mp4 / gif / PNG 序列、区间、队列与取消。
- **工程文件**：`.bsproj` 保存音频、版式、配色、分段、封面、图层、参数、歌词；可重复编辑。
- **工程化**：`pytest` 测试、分析/封面/预览缓存、单文件 exe + onedir 便携包。

## 环境要求

- Windows 10/11（主要开发平台）
- Python 3.10+
- Rust toolchain（自己构建渲染核心时需要；只跑源码也可以直接用预编译的 `beatsync-core.exe`）
- ffmpeg：`PATH` 里能找到，或在程序里「工程 → 选择 ffmpeg…」指定

## 从源码运行

```powershell
git clone https://github.com/<your-name>/beatsync.git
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
2. 顶栏选「风格」，拖动进度条或在波形上定位，看右下预览。
3. 「图层」里勾选要显示的元素；点选某一层调它自己的参数。
4. 「歌词」菜单导入 LRC，或从网易云搜索/自动匹配；中文歌词会用副行显示。
5. 「导出视频」：可选区间、码率；导出完成后直接在指定目录得到 mp4。

## 命令行

```powershell
# 无界面导出（自动化/测权限用）
beatsync.exe --export out.mp4 --audio song.flac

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
| 单帧 1080p 渲染 | ≈ 50ms（`--jobs` 并行后） |
| 整片 3684 帧 | ≈ 206s（17.9 fps），输出 112MB @ crf21 |
| 预览（0.5 倍） | 单帧 20–25ms，常驻进程 + LRU 缓存 |
| 内存 | 界面常驻约 170MB |

更多数据见 [docs/PERF.md](docs/PERF.md)。

## 已知限制

- 主要面向 Windows；macOS/Linux 未测试。
- BPM/相位检测在 funk / phonk 等切分强的曲目上可能翻倍或减半，可在「节拍…」里手动校正。
- 画面节奏模型固定 4/4。
- 批量补歌词依赖网易云公开接口，曲库/网络会变化。

## 许可

代码 MIT（见 [LICENSE](LICENSE)）。字体许可见 LICENSE 末尾说明。


## 许可

代码 MIT；随仓库分发的字体许可与演示媒体说明见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。
