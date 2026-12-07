"""工程文件（.bsproj）：把「一首歌 + 这套设置」存成一个文件。

v1.0 的工程只描述*怎么渲*，不内嵌音频（音频可能几百 MB）：
  audio        音频绝对路径
  out          导出目标路径（可为空，用时再问）
  layers       21 个图层开关
  params       29 个图形参数
  lyrics       歌词数组（null = 用内置词表）
  lyrics_path  歌词来源文件（便于提示）
  bpm_scale    BPM 倍速校正（0.5 / 1 / 2）
  phase_nudge  相位微调（秒）
  slice_start  导出区间起点（秒）
  slice_end    导出区间终点（秒；null = 到结尾）
"""

import i18n as I18N
import json
import os
import time

FORMAT = "beatsync-project"
VERSION = 1

FIELDS = (
    "audio", "out", "layers", "params", "lyrics", "lyrics_path",
    "bpm_scale", "phase_nudge", "slice_start", "slice_end", "style", "palette", "sections", "palette_colors", "title", "artist", "album", "year", "cover_path",
    "gradient_stops", "gradient_angle",
)


def save(path: str, state: dict) -> str:
    data = {"format": FORMAT, "version": VERSION, "saved_at": time.strftime("%Y-%m-%d %H:%M:%S")}
    for k in FIELDS:
        if k in state:
            data[k] = state[k]
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)
    return os.path.abspath(path)


def load(path: str) -> dict:
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, dict) or data.get("format") != FORMAT:
        raise ValueError(I18N.t("不是 beatsync 工程文件"))
    ver = data.get("version", 0)
    if not isinstance(ver, int) or ver > VERSION:
        raise ValueError(I18N.t("工程版本过新（%s），当前程序只支持到 %s") % (ver, VERSION))
    audio = data.get("audio") or ""
    if audio and not os.path.exists(audio):
        raise ValueError(I18N.t("找不到工程里的音频：\n%s") % audio)
    out = {k: data[k] for k in FIELDS if k in data}
    out.setdefault("bpm_scale", 1.0)
    out.setdefault("phase_nudge", 0.0)
    out.setdefault("slice_start", 0.0)
    out.setdefault("slice_end", None)
    out.setdefault("style", "bauhaus")
    out.setdefault("palette", "")
    out.setdefault("sections", [])
    return out


def suffix() -> str:
    return ".bsproj"
