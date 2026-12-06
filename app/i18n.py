"""Lightweight i18n for the beatsync GUI (Chinese source strings -> English).

Language precedence: --lang CLI arg > BEATSYNC_LANG env > ui-state.json "lang" > "zh".
The GUI keeps Chinese as the source language in code; every user-visible string is
wrapped with t()/t2() so switching language only needs a process restart.
"""

import json
import os
import sys

LANG = "zh"

EN = {
    "随风格": "Auto",
    "经典": "Classic",
    "版式风格": "Layout style",
    "配色方案": "Color palette",
    "配色已切换：": "Palette: ",
    "风格已切换：": "Style: ",
    # ---- top bar / main window ----
    "beatsync · v%s（PySide6 + Rust 渲染核心）": "beatsync · v%s (PySide6 + Rust render core)",
    "打开音频": "Open audio",
    "工程": "Project",
    "打开 / 保存 .bsproj 工程（Ctrl+O / Ctrl+S）": "Open / save .bsproj project (Ctrl+O / Ctrl+S)",
    "打开工程…\tCtrl+O": "Open project…\tCtrl+O",
    "保存工程\tCtrl+S": "Save project\tCtrl+S",
    "工程另存为…\tCtrl+Shift+S": "Save project as…\tCtrl+Shift+S",
    "选择 ffmpeg…": "Choose ffmpeg…",
    "歌词": "Lyrics",
    "导入 .lrc / 纯文本歌词，自动按时间戳铺到画面上": "Import .lrc / plain-text lyrics, timed onto the frame",
    "导入歌词文件…": "Import lyrics file…",
    "使用内置歌词": "Use built-in lyrics",
    "从网易云获取歌词…": "Fetch lyrics from NetEase…",
    "自动从网易云匹配歌词": "Auto-match lyrics on NetEase",
    "图层": "Layers",
    "风格：": "Style: ",
    "导出视频": "Export video",
    "相位 —": "Phase —",
    "时长 —": "Duration —",
    "帧数 —": "Frames —",
    "节拍…": "Beat…",
    "BPM 倍速校正 / 相位微调（换歌时 BPM 可能是半速或倍速档）": "BPM rate correction / phase nudge (detected BPM may be half/double)",
    "波形 · 拍网格": "Waveform · beat grid",
    "预览 · Rust 核心直出": "Preview · rendered by Rust core",
    "预览不可用：": "Preview unavailable: ",
    "‹ 拍": "‹ beat",
    "拍 ›": "beat ›",

    # ---- chips / transport ----
    "相位 %s": "phase %s",
    "时长 %s": "duration %s",
    "帧数 %s": "frames %s",
    "%s · 第 %d 拍": "%s · beat %d",

    # ---- status messages ----
    "打开音频后显示波形": "Open an audio file to see the waveform",
    "打开音频后显示预览": "Open an audio file to see the preview",
    "渲染中…": "Rendering…",
    "预览由 Rust 核心渲染：常驻 serve 进程 + 原始像素直传，省掉": "Preview is rendered by the Rust core: a persistent serve process streams raw pixels",
    "找不到渲染核心：%s": "Render core not found: %s",
    "预览核心启动失败（%s）": "Preview core failed to start (%s)",
    "预览核心 8 秒无响应（%）": "Preview core did not respond for 8 s (%s)",
    "预览核心 8 秒无响应（%s）": "Preview core did not respond for 8 s (%s)",
    "预览核心连续 3 次启动后立即退出（%s）": "Preview core exited right after start 3 times in a row (%s)",
    "预览不可用": "Preview unavailable",
    "分析中…": "Analyzing…",
    "分析失败: ": "Analysis failed: ",
    "分析完成 · 空格播放 · ←/→ 跳拍 · 拖波形或进度条定位": "Ready · space to play · ←/→ jumps a beat · drag the waveform or slider",
    "相位 {a.phase:.3f}s": "phase {a.phase:.3f}s",
    "时长 {a.duration:.1f}s": "duration {a.duration:.1f}s",
    "帧数 {int(a.duration * 30) + 1}": "frames {int(a.duration * 30) + 1}",
    "{t:6.2f}s · 第 {self.analysis.beat_at(t) + 1} 拍": "{t:6.2f}s · beat {self.analysis.beat_at(t) + 1}",
    "等分析完成再导出": "Wait for the analysis to finish",
    "还没分析完": "Analysis not ready",
    "等分析完成再保存工程": "Wait for the analysis to finish before saving",
    "等分析完成再调 BPM": "Wait for the analysis to finish",
    "未命名工程": "untitled",
    "打开工程": "Open project",
    "打不开工程": "Cannot open project",
    "工程已打开，正在分析音频…": "Project opened, analyzing audio…",
    "工程已载入 · %s": "Project loaded · %s",
    "工程已载入 · ": "Project loaded · ",
    "工程生成失败: %s": "Failed to build project: %s",
    "保存工程": "Save project",
    "保存失败": "Save failed",
    "工程已保存 · ": "Project saved · ",
    "节拍已更新：BPM %.2f × %s，相位 %+.3fs": "Beat updated: BPM %.2f × %s, phase %+.3fs",
    "选择音频": "Choose audio",
    "音频 (*.flac *.mp3 *.wav *.m4a *.aac);;所有文件 (*)": "Audio (*.flac *.mp3 *.wav *.m4a *.aac);;All files (*)",
    "选择 ffmpeg.exe": "Choose ffmpeg.exe",
    "ffmpeg (ffmpeg.exe);;所有文件 (*)": "ffmpeg (ffmpeg.exe);;All files (*)",
    "ffmpeg 已设为 ": "ffmpeg set to ",
    "找不到 ffmpeg：请点「工程 → 选择 ffmpeg…」指定 ffmpeg.exe，或把它加入 PATH":
        "ffmpeg not found: use Project → Choose ffmpeg…, put it on PATH, or set BEATSYNC_FFMPEG",
    "环境问题": "Environment",
    "找不到渲染核心：{CORE}": "Render core not found: {CORE}",
    "先跑一次 cargo build --release": "run cargo build --release first",
    "输出目录不存在且无法创建：{out_dir}": "Output directory cannot be created: {out_dir}",
    "目标磁盘剩余不足 200MB，改用备用目录": "Less than 200 MB free on the target disk; using a fallback directory",
    "输出目录不可写（权限不足），自动改用备用目录": "Output directory is not writable (permissions); switched to a fallback directory",
    "目标文件被占用或只读，改用：": "Target file is busy or read-only, switching to: ",
    "core 退出码 {code}": "core exited with {code}",
    "core 退出码 ": "core exited with ",
    "最后几行：": "last lines:",
    "完整日志：": "full log:",
    "写入被拒绝，换名重试：": "Write denied, retrying with another name: ",
    "（core 没有输出）": "(core produced no output)",
    "EXPORT_FAIL 缺少音频：请用 --audio 指定文件": "EXPORT_FAIL missing audio: use --audio <file>",

    # ---- export flow ----
    "导出失败": "Export failed",
    "取消导出": "Cancel export",
    "正在取消导出…": "Cancelling export…",
    "已取消导出": "Export cancelled",
    "导出队列全部完成": "Export queue finished",
    "导出中…（队列还剩 %d 个）": "Exporting… (%d left in queue)",
    "导出中…": "Exporting…",
    "导出完成: ": "Export complete: ",
    "导出完成": "Export done",
    "导出失败: ": "Export failed: ",
    "\n\n队列里还剩 %d 个任务，要继续导出吗？": "\n\n%d task(s) left in the queue. Continue exporting?",

    # ---- lyrics ----
    "歌词解析失败: %s": "Failed to parse lyrics: %s",
    "选择歌词文件": "Choose lyrics file",
    "歌词 (*.lrc *.txt);;所有文件 (*)": "Lyrics (*.lrc *.txt);;All files (*)",
    "这个文件里没解析出歌词": "No timed lyrics found in this file",
    "已载入 %d 句歌词 · %s": "Loaded %d lyric lines · %s",
    "已切回内置歌词": "Switched back to built-in lyrics",
    "自动从网易云匹配歌词：": "Auto-match on NetEase: ",
    "这条歌词是空的，忽略": "Empty lyric entry, ignored",
    "歌词来自%s：%d 句": "Lyrics from %s: %d lines",
    "网易云（%s — %s）": "NetEase (%s — %s)",
    "正在取歌词…": "Fetching lyrics…",
    "取歌词失败：%s": "Failed to fetch lyrics: %s",
    "这首歌在网易云没有歌词（可能是纯音乐/无版权）": "No lyrics for this song on NetEase (instrumental / not licensed)",
    "正在网易云找歌词…": "Looking for lyrics on NetEase…",
    "这首歌没有可用歌词（纯音乐/网易云未收录）": "No usable lyrics for this song (instrumental / not on NetEase)",
    "网易云没找到匹配歌词，继续用内置歌词": "No NetEase match; keeping built-in lyrics",
    "整段没字": "no text",
    "已自动载入同名字幕 %s（%d 句）": "Auto-loaded sidecar subtitles %s (%d lines)",
    "已自动载入同名字幕 {os.path.basename(side)}（{len(got)} 句）": "Auto-loaded sidecar subtitles {os.path.basename(side)} ({len(got)} lines)",

    # ---- layers / style status ----
    "风格已切换：": "Style switched: ",
    "图层已批量更新：": "Layers bulk-updated: ",
    "图层已更新": "Layers updated",
    "图层已更新：": "Layers updated: ",
    "参数已更新：": "Parameters updated: ",
    "开": "on",
    "关": "off",

    # ---- layer names ----
    "四角小字": "Corner labels",
    "四角标 L": "Corner brackets",
    "四角十字": "Corner crosses",
    "环形频谱": "Radial spectrum",
    "背景变体": "Background variants",
    "常驻几何": "Persistent shapes",
    "抛掷几何": "Tossed shapes",
    "小节放射线": "Bar rays",
    "颗粒噪点": "Grain",
    "中文翻译条": "Chinese subtitle bar",
    "片头开场": "Intro",
    "片尾压黑": "End fade",
    "斜纹底纹": "Hatch texture",
    "暗角": "Vignette",
    "扫描线": "Scanlines",
    "网点叠加": "Halftone wash",
    "拍点冲击环": "Beat impact ring",
    "拍点闪白": "Beat flash",
    "扫光": "Light sweep",
    "上下遮幅": "Letterbox",
    "抛掷拖影": "Toss ghost trails",
    "拍点爆点": "Beat bursts",
    "底部波形": "Bottom waveform",
    "漂浮尘埃": "Floating dust",
    "镜头抖动": "Camera shake",
    "色差": "RGB split",
    "故障切片": "Glitch slices",
    "拍点缩放": "Beat zoom",

    # ---- style names ----
    "包豪斯": "Bauhaus",
    "霓虹": "Neon",
    "酸性": "Acid",
    "黑白": "Mono",
    "磁带": "Tape",
    "录像带": "VHS",
    "HUD": "HUD",
    "拼贴": "Zine",
    "极简": "Minimal",

    # ---- layers dialog ----
    "画面图层与参数": "Layers & parameters",
    "勾选框控制该图层是否出现；点一下左边的图层，右边只显示它自己的参数。改动会立刻刷新预览，导出同样生效。":
        "Check a box to show/hide a layer; select a layer to see only its parameters. Changes refresh the preview immediately and apply to export.",
    "参数": "Parameters",
    "参数 · ": "Parameters · ",
    "关闭": "Close",
    "全开": "All on",
    "全关": "All off",
    "图层已关闭，打开后才能看到效果。": "Layer is off. Turn it on to see it.",
    "勾掉左边即从渲染里移除。": "Unchecking it removes the layer from rendering.",
    "这个图层没有可调参数，只有开关。": "This layer has no parameters, only an on/off switch.",
    "参数 · %s": "Parameters · %s",

    # ---- parameter labels ----
    "长度": "Length",
    "粗细": "Thickness",
    "脉冲": "Pulse",
    "字号": "Font size",
    "内缩": "Inset",
    "半径": "Radius",
    "条长": "Bar length",
    "条宽×": "Bar width ×",
    "透明度×": "Opacity ×",
    "歌词缩放": "Lyric scale",
    "几何缩放×": "Shape scale ×",
    "抛掷大小×": "Toss size ×",
    "跟随鼓点密度": "Follow beat density",
    "跟随鼓点触发": "Trigger on beats",
    "射线数量": "Ray count",
    "射线透明度": "Ray opacity",
    "颗粒强度": "Grain strength",
    "斜纹间距": "Hatch gap",
    "斜纹透明度": "Hatch opacity",
    "暗角强度": "Vignette strength",
    "暗角范围": "Vignette depth",
    "扫描间距": "Scanline gap",
    "扫描透明度": "Scanline opacity",
    "网点间距": "Halftone gap",
    "网点透明度": "Halftone opacity",
    "最大半径": "Max radius",
    "强度": "Strength",
    "带宽×": "Band width ×",
    "遮幅比例": "Letterbox ratio",
    "周期（小节）": "Period (bars)",
    "文字缩放": "Text scale",
    "中文条缩放": "Subtitle scale",
    "抛掷周期（拍）": "Toss period (beats)",
    "拖影透明度": "Ghost alpha",
    "爆点数量": "Burst count",
    "爆点大小": "Burst size",
    "波形高度": "Wave height",
    "尘埃数量": "Dust count",
    "故障条数": "Glitch bands",
    "故障位移": "Glitch shift",
    "故障概率": "Glitch rate",
    "抖动幅度": "Shake strength",
    "缩放冲击": "Zoom punch",
    "色差像素": "RGB split px",
    "色差强度": "RGB split strength",
    "频谱半径": "Spectrum radius",
    "频谱条长": "Spectrum length",
    "频谱透明度": "Spectrum opacity",
    "主色浓度": "Accent strength",

    # ---- beat dialog ----
    "换歌时 BPM 可能是半速/倍速档，相位也可能被反拍带偏：这里手动校正。":
        "Detected BPM can be half/double and phase can lock to the off-beat; correct it here.",
    "节拍校正": "Beat correction",
    "BPM 倍速": "BPM rate",
    "×0.5（拍距变两倍）": "×0.5 (double beat spacing)",
    "×1（原速）": "×1 (original)",
    "×2（拍距减半）": "×2 (half beat spacing)",
    "相位微调": "Phase nudge",
    "倍速影响拍网格与歌词落点；相位是整体平移。改完点应用，预览会立刻刷新。":
        "BPM rate changes the beat grid and lyric spacing; phase shifts everything. Apply to refresh the preview.",
    "取消": "Cancel",
    "应用": "Apply",
    "实际 BPM ≈ %.2f · 相位 %+.3fs": "Effective BPM ≈ %.2f · phase %+.3fs",
    "整首": "Whole song",
    "当前 → 末尾": "Current → end",
    "当前起 12s 试看": "12 s from current",
    "队列": "Queue",
    "加入队列": "Add to queue",
    "移除选中": "Remove selected",
    "开始导出": "Start export",
    "输出文件": "Output file",
    "浏览…": "Browse…",
    "导出区间（m:ss.xx，留空 = 整首）": "Time range (m:ss.xx, empty = whole)",
    "从": "From",
    "到": "To",
    "时间格式不对，用 m:ss.xx": "Invalid time; use m:ss.xx",
    "区间至少要 1 秒": "Range must be at least 1 s",
    "先选输出文件": "Choose an output file first",
    "已加入队列（%d）": "Added to queue (%d)",
    "队列（%d）": "Queue (%d)",
    "导出 mp4": "Export mp4",
    "导出视频": "Export video",
    "选择输出文件": "Choose output file",

    # ---- netease dialog ----
    "从网易云获取歌词": "Fetch lyrics from NetEase",
    "歌名 或 歌名 歌手，例如：Mood 24kGoldn": "Song title or title + artist, e.g. Mood 24kGoldn",
    "搜索": "Search",
    "回车搜索；双击结果或选中后点「导入」": "Press Enter to search; double-click a result or select one and click Import",
    "导入": "Import",
    "搜索中…": "Searching…",
    "搜索失败：%s": "Search failed: %s",
    "找到 %d 条，双击选择": "Found %d results; double-click to pick",
    "没有结果，换个关键词试试": "No results; try another keyword",
    "先选一条结果": "Select a result first",

    # ---- misc ----
    "视频": "Videos",
    "桌面": "Desktop",
    "默认导出到当前用户的视频目录；避免默认落在需要管理员权限的位置。":
        "Defaults to the current user's Videos folder to avoid admin-only locations.",
    "工程版本过新（%s），当前程序只支持到 %s": "Project is from a newer version (%s); this app supports up to %s",
}


def _state_path():
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    return os.path.join(base, "beatsync", "ui-state.json")


def init(argv=None):
    global LANG
    argv = list(sys.argv if argv is None else argv)
    lang = os.environ.get("BEATSYNC_LANG", "").strip().lower()
    if "--lang" in argv:
        k = argv.index("--lang")
        if k + 1 < len(argv):
            lang = argv[k + 1].strip().lower()
    if not lang:
        try:
            with open(_state_path(), encoding="utf-8") as f:
                lang = str(json.load(f).get("lang") or "zh").lower()
        except (OSError, ValueError):
            lang = "zh"
    LANG = "en" if lang.startswith("en") else "zh"
    return LANG


def is_en():
    return LANG == "en"


def t(s):
    return EN.get(s, s) if LANG == "en" else s


def t2(zh, en):
    return en if LANG == "en" else zh
