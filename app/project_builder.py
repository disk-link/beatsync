"""把一次分析结果写成 Rust 渲染核心吃的 project.json（MVP）。"""

import json
import os
import re
import sys

FPS = 30.0

# 三款字体（从参考工程 assets/fonts 拷到本目录 fonts/）
def _runtime_dir() -> str:
    """源码运行时=本文件目录；PyInstaller 打包后=解包目录。"""
    base = getattr(sys, "_MEIPASS", None)
    if base:
        return base
    return os.path.dirname(os.path.abspath(__file__))


def _font(name: str) -> str:
    d = os.environ.get("BEATSYNC_FONTS") or os.path.join(_runtime_dir(), "fonts")
    return os.path.join(d, name).replace("\\", "/")


FONTS = {
    "lyrics": _font("Google-Anton-Regular.ttf"),
    "bold": _font("HarmonyOS_Sans_SC_Bold.ttf"),
    "mono": _font("Google-IBMPlexMono-Medium.ttf"),
}

EN_L1 = "Money in my pocket and fitty cents"
EN_L2 = "b7 keep b7 keep"
EN_L3 = "money in my bank ho"
EN_L5 = "pocket pocket keep draw ho"
EN_L6 = "keep then yo draw them yo draw yo draw them them them yo draw"

ZH_L1 = "我口袋里有钱和零散的美分"
ZH_L2 = "美女继续做下去吧"
ZH_L3 = "我的钱在我的银行里"
ZH_L5 = "把它给取出来"
ZH_L6 = "你可以把它给取出来，取出来，给取出来"

# 2023 版官方词表的 26 个入点（照参考工程 LYRICS 表；45–74s 留白）
LRC = [
    (1.128, EN_L1, ZH_L1),
    (1.947, EN_L2, ZH_L2),
    (2.524, EN_L3, ZH_L3),
    (3.854, EN_L1, ZH_L1),
    (5.658, EN_L5, ZH_L5),
    (7.691, EN_L6, ZH_L6),
    (29.744, EN_L6, ZH_L6),
    (37.710, EN_L6, ZH_L6),
    (74.880, EN_L1, ZH_L1),
    (76.537, EN_L2, ZH_L2),
    (77.577, EN_L3, ZH_L3),
    (78.907, EN_L1, ZH_L1),
    (80.520, EN_L5, ZH_L5),
    (82.669, EN_L6, ZH_L6),
    (90.160, EN_L1, ZH_L1),
    (91.505, EN_L2, ZH_L2),
    (92.545, EN_L3, ZH_L3),
    (93.875, EN_L1, ZH_L1),
    (95.490, EN_L5, ZH_L5),
    (97.330, EN_L1, ZH_L1),
    (98.675, EN_L2, ZH_L2),
    (99.715, EN_L3, ZH_L3),
    (101.045, EN_L1, ZH_L1),
    (102.660, EN_L5, ZH_L5),
    (105.275, EN_L6, ZH_L6),
    (112.770, EN_L6, ZH_L6),
]


def frame_env(a) -> list[int]:
    """把 10ms 起音包络重采样成逐帧 0..255。"""
    n = int(a.duration * FPS) + 1
    out = []
    for i in range(n):
        t = i / FPS
        j = int(t / 0.010)
        v = float(a.level[j]) if 0 <= j < len(a.level) else 0.0
        out.append(max(0, min(255, int(round(min(1.0, v) * 255)))))
    return out


LAYERS_DEFAULT = {
    "labels": True, "corners": True, "crosses": True, "spectrum": True,
    "bg": True, "shapes": True, "toss": True, "rays": True, "grain": True,
    "lyrics": True, "zh": True, "intro": True, "endfade": True,
    "hatch": True, "vignette": True, "scanlines": False, "halftone_wash": False,
    "cover": True,
    "impact": True, "beatflash": True, "sweep": True, "letterbox": False,
    "bokeh": False, "tracking": False, "rain": False,
}


# 图层数值参数的默认值（GUI 会覆盖其中一部分）
PARAMS_DEFAULT = {
    # 四角 L
    "corner_len": 96.0, "corner_thick": 8.0, "corner_pulse": 0.55,
    # 四角小字
    "label_size": 28.0, "label_inset": 104.0,
    # 环形频谱
    "spec_radius": 236.0, "spec_len": 160.0, "spec_width": 1.0, "spec_alpha": 1.0,
    # 歌词 / 中文条
    "lyric_scale": 1.0, "lyric_hold": 6.0,
    "lyric_karaoke": 0.0, "layout_guard": 1.0,
    # 封面层（大小/透明度/偏移）
    "cover_scale": 1.0, "cover_alpha": 0.55, "cover_x": 0.0, "cover_y": 0.0,
    "lyric_by_word": 1.0,
    # 常驻几何 / 抛掷
    "shape_scale": 0.62, "toss_size": 1.0, "toss_adaptive": 1.0,
    # 放射线 / 颗粒
    "ray_count": 56.0, "ray_alpha": 1.0, "grain_strength": 1.0,
    # 新特效
    "hatch_gap": 26.0, "hatch_alpha": 0.045,
    "vignette_strength": 0.020, "vignette_depth": 260.0,
    "scan_gap": 3.0, "scan_alpha": 0.055,
    "wash_gap": 34.0, "wash_alpha": 0.16,
    "impact_radius": 620.0, "impact_strength": 0.18,
    "beatflash_strength": 0.05,
    "sweep_width": 0.22, "sweep_alpha": 0.055,
    "letterbox_h": 0.055,
    # v1.6.1 附加特效
    "ghost_alpha": 0.18, "particle_count": 18.0, "particle_size": 10.0,
    "wave_h": 110.0, "dust_count": 36.0,
    "glitch_bands": 5.0, "glitch_amount": 14.0, "glitch_rate": 0.32,
    "shake_strength": 10.0, "zoom_amount": 0.012,
    "bokeh_count": 12.0, "bokeh_alpha": 1.0,
    "tracking_alpha": 1.0,
    "rain_count": 40.0, "rain_speed": 1.0,
    "rgb_px": 5.0, "rgb_strength": 0.85,
    "ghost_adaptive": 1.0, "particles_adaptive": 1.0,
    "glitch_adaptive": 1.0, "shake_adaptive": 1.0,
    "zoom_adaptive": 1.0, "rgb_adaptive": 1.0,
}


def split_title(path: str):
    """从文件名拆出 (title, artist)；去掉下载器加的纯数字前缀。"""
    stem = os.path.splitext(os.path.basename(path))[0]
    stem = re.sub(r"^\d{10,}\s*-\s*", "", stem)
    stem = re.sub(r"^\d{10,}\s+", "", stem)
    if " - " in stem:
        artist, title = stem.split(" - ", 1)
    else:
        artist, title = "", stem
    return title.strip(), artist.strip()

def build(audio_path: str, a, out_mp4: str, font: str | None = None, layers: dict | None = None,
          params: dict | None = None, lyrics: list | None = None,
          bpm: float | None = None, phase: float | None = None,
          style: str | None = None, palette: str | None = None,
          sections: list | None = None,
          title: str | None = None, artist: str | None = None,
          album: str | None = None, year: str | None = None,
          palette_colors: list | None = None,
          cover: dict | None = None,
          gradient: list | None = None, gradient_angle: float = 0.0) -> dict:
    import analysis as _an
    frames = int(a.duration * FPS)
    spec, bands = _an.frame_spec(a, int(FPS), frames + 1)
    onsets = _an.frame_onsets(a, int(FPS), frames + 1)
    builtin = (not lyrics) and "MONEY IN MY POCKET" in os.path.basename(audio_path).upper()
    lyric_rows = ([{"t": t, "en": en, "zh": zh} for t, en, zh in LRC]
                  if builtin else (lyrics or []))
    def_title, def_artist = split_title(audio_path)
    title = (title or def_title).strip()
    artist = (artist or def_artist).strip()
    proj = {
        "title": title,
        "artist": artist,
        "album": (album or "").strip(),
        "year": (year or "").strip(),
        "palette_colors": list(palette_colors) if palette_colors else [],
        "gradient_stops": list(gradient) if gradient else [],
        "gradient_angle": float(gradient_angle or 0.0),
        "width": 1920,
        "height": 1080,
        "fps": FPS,
        "frames": frames,
        "audio": os.path.abspath(audio_path),
        "bpm": round(a.bpm if bpm is None else bpm, 6),
        "phase": round(a.phase if phase is None else phase, 6),
        "out": os.path.abspath(out_mp4),
        "font": font or FONTS["lyrics"],
        "fonts": FONTS,
        # 内置词表只属于 MONEY IN MY POCKET；别的歌不该被硬套上
        "lyrics": lyric_rows,
        "lyrics_builtin": builtin,
        # 版式风格：bauhaus / vhs / hud / zine / minimal；配色另存
        "style": style or "bauhaus",
        "cover": cover,
        "palette": palette or "",
        "sections": sections or [],
        # 分段分镜：[{start, style?, palette?}, ...]，空=整片统一
        "env": frame_env(a),
        "onsets": onsets,
        "spec": spec,
        "bands": bands,
        "layers": {**LAYERS_DEFAULT, **(layers or {})},
        "params": {**PARAMS_DEFAULT, **(params or {})},
    }
    return proj


def write(proj: dict, path: str) -> str:
    """写工程 JSON；NaN/Infinity 在 serde_json 里解析不了，这里提前报清楚。"""
    try:
        text = json.dumps(proj, ensure_ascii=False, allow_nan=False)
    except ValueError as e:
        raise RuntimeError(f"工程数据里有非法数值（NaN/Infinity），渲染核心会拒绝：{e}") from e
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return path
