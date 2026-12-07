"""外观预设：版式 + 配色 + 图层开关 + 数值参数的组合。

内置几套常用配方；用户自定义预设存到 %APPDATA%/beatsync/presets.json。
"""
import json
import os

APP_DIR = os.path.join(os.path.expandvars("%APPDATA%"), "beatsync")
PRESET_PATH = os.path.join(APP_DIR, "presets.json")

# 只记录相对默认值的覆盖项，应用时与默认值合并
BUILTIN = [
    {
        "name": "包豪斯 · 经典",
        "style": "bauhaus", "palette": "classic",
        "layers": {}, "params": {},
    },
    {
        "name": "包豪斯 · 重霓虹",
        "style": "bauhaus", "palette": "neon",
        "layers": {"ghost": True, "rgb_split": True, "particles": True, "waveform": True},
        "params": {"ghost_alpha": 0.22, "rgb_px": 6, "rgb_strength": 0.9, "particle_count": 24},
    },
    {
        "name": "VHS · 磁带",
        "style": "vhs", "palette": "tape",
        "layers": {"scanlines": True, "grain": True, "glitch": True, "dust": True},
        "params": {"scanline_gap": 4, "scanline_alpha": 0.18, "grain_strength": 1.1},
    },
    {
        "name": "HUD · 酸性",
        "style": "hud", "palette": "acid",
        "layers": {"scanlines": True, "waveform": True, "particles": True},
        "params": {"wave_h": 120, "particle_count": 20},
    },
    {
        "name": "拼贴 · 磁带",
        "style": "zine", "palette": "tape",
        "layers": {"halftone_wash": True, "dust": True},
        "params": {"lyric_scale": 1.02},
    },
    {
        "name": "极简 · 经典",
        "style": "minimal", "palette": "classic",
        "layers": {"vignette": False, "hatch": False, "grain": True},
        "params": {"label_size": 20},
    },
    {
        "name": "重拍 · 全特效",
        "style": "bauhaus", "palette": "acid",
        "layers": {"ghost": True, "particles": True, "waveform": True, "dust": True,
                   "shake": True, "rgb_split": True, "glitch": True, "zoom_punch": True},
        "params": {"shake_strength": 14, "zoom_amount": 0.028, "rgb_px": 6, "rgb_strength": 0.9,
                   "particle_count": 28, "glitch_amount": 24},
    },
    {
        "name": "录像带 · 夜色霓虹",
        "style": "vhs", "palette": "neon",
        "layers": {"scanlines": True, "grain": True, "glitch": True, "rain": True, "vignette": True},
        "params": {"scanline_gap": 4, "scanline_alpha": 0.16, "glitch_amount": 20, "rain_count": 70},
    },
    {
        "name": "拼贴 · 磁带胶片",
        "style": "zine", "palette": "tape",
        "layers": {"halftone_wash": True, "dust": True, "grain": True, "letterbox": True},
        "params": {"grain_strength": 1.2, "halftone_dot": 1.15},
    },
    {
        "name": "极简 · 黑白字幕",
        "style": "minimal", "palette": "mono",
        "layers": {"vignette": False, "hatch": False, "grain": True},
        "params": {"lyric_scale": 1.12, "label_size": 24},
    },
]


def _ensure_dir():
    os.makedirs(APP_DIR, exist_ok=True)


def load_custom():
    try:
        with open(PRESET_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, list):
            return [p for p in data if isinstance(p, dict) and p.get("name")]
    except (OSError, ValueError):
        pass
    return []


def save_custom(items):
    _ensure_dir()
    with open(PRESET_PATH, "w", encoding="utf-8") as f:
        json.dump(items, f, ensure_ascii=False, indent=2)
    return PRESET_PATH


def all_presets():
    return [dict(p, _builtin=True) for p in BUILTIN] + [dict(p, _builtin=False) for p in load_custom()]


# 预设菜单缩略图用的四色（与核心里的配色一致；未知配色回落到经典）
PALETTE_HEX = {
    "classic": ("#F1E9DA", "#111111", "#E03C31"),
    "neon": ("#120A26", "#F7F3E8", "#22E0FF"),
    "acid": ("#0A0A0A", "#F7F3E8", "#C7F000"),
    "mono": ("#F4F4F0", "#0E0E0E", "#8A8A8A"),
    "tape": ("#F0E2BE", "#6B4A2F", "#D9622B"),
}
