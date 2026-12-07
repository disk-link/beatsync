"""从封面图里提取一组「纸/墨/强调/次强调」四色，用于自定义配色。"""
from __future__ import annotations

import colorsys
import os

from PIL import Image


def _stats(rgb):
    h, s, v = colorsys.rgb_to_hsv(rgb[0] / 255.0, rgb[1] / 255.0, rgb[2] / 255.0)
    return h, s, v


def _hex(rgb) -> str:
    return "#%02X%02X%02X" % (int(rgb[0]), int(rgb[1]), int(rgb[2]))


def extract_palette(path: str, n: int = 10) -> list[str]:
    """返回 [paper, ink, accent, accent2] 四个 #RRGGBB。"""
    im = Image.open(path).convert("RGB")
    im.thumbnail((320, 320))
    # 中位切分量化，按像素占比排序
    q = im.quantize(colors=n, method=Image.MEDIANCUT)
    pal = q.getpalette() or []
    counts = sorted(q.getcolors() or [], reverse=True)
    colors = []
    for cnt, idx in counts:
        r, g, b = pal[idx * 3: idx * 3 + 3]
        if (c := (r, g, b)) not in colors:
            colors.append(c)
    if not colors:
        return ["#F1E9DA", "#111111", "#E03C31", "#F2B705"]

    scored = []
    for c in colors:
        h, s, v = _stats(c)
        scored.append({"rgb": c, "h": h, "s": s, "v": v})

    # 墨色：最暗；纸色：最亮且低饱和（否则取最亮）
    ink = min(scored, key=lambda x: x["v"])["rgb"]
    lights = [x for x in scored if x["v"] >= 0.6]
    paper = max(lights, key=lambda x: x["v"] * (1.2 - x["s"]))["rgb"] if lights else max(scored, key=lambda x: x["v"])["rgb"]

    # 强调色：饱和度高、亮度适中，且与纸墨差异大
    def dist(a, b):
        return sum((int(a[i]) - int(b[i])) ** 2 for i in range(3)) ** 0.5

    cand = [x for x in scored if dist(x["rgb"], paper) > 60 and dist(x["rgb"], ink) > 60]
    cand.sort(key=lambda x: x["s"] * (0.4 + x["v"]), reverse=True)
    accent = cand[0]["rgb"] if cand else colors[0]
    accent2 = None
    for x in cand[1:]:
        if dist(x["rgb"], accent) > 70:
            accent2 = x["rgb"]
            break
    if accent2 is None:
        accent2 = colors[1] if len(colors) > 1 else accent
    return [_hex(paper), _hex(ink), _hex(accent), _hex(accent2)]


def cover_rgba(src, out_path, max_w=900):
    """把封面转成「预乘 RGBA」原始字节，供 Rust 核心当片头背景（不引图片解码依赖）。"""
    from PIL import Image

    im = Image.open(src).convert("RGB")
    if im.width > max_w:
        im = im.resize((max_w, max(1, round(im.height * max_w / im.width))), Image.LANCZOS)
    w, h = im.size
    rgb = im.tobytes()
    out = bytearray(w * h * 4)
    for i in range(w * h):
        r, g, b = rgb[i * 3], rgb[i * 3 + 1], rgb[i * 3 + 2]
        # a=255，预乘后仍是原值
        out[i * 4] = r
        out[i * 4 + 1] = g
        out[i * 4 + 2] = b
        out[i * 4 + 3] = 255
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    with open(out_path, "wb") as f:
        f.write(out)
    return w, h
