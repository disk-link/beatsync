"""歌词文件解析：支持 .lrc（含双语同时间戳）与无时间戳纯文本。

输出统一成 [{"t": 秒, "en": 主歌词, "zh": 中文或 ""}]，直接喂给 Rust 核心的
Project.lyrics；核心只按 t 取当前句，其余字段为空也安全。
"""
import os
import re

TS = re.compile(r"\[(\d{1,3}):(\d{1,2})(?:[.:](\d{1,3}))?(?:-\d+)?\]")
# 无方括号的行首时间：00:12.34 文本
PLAIN_TS = re.compile(r"^(\d{1,3}):(\d{1,2})(?:[.:](\d{1,3}))?(?:-\d+)?[\s	]+(.+)$")
CJK = re.compile(r"[\u3400-\u9fff\u3040-\u30ff]")


def _read_text(path: str) -> str:
    for enc in ("utf-8-sig", "utf-8", "gbk", "big5"):
        try:
            with open(path, "r", encoding=enc) as f:
                return f.read()
        except UnicodeDecodeError:
            continue
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        return f.read()


def _ts_to_sec(mm: str, ss: str, frac: str | None) -> float:
    t = int(mm) * 60 + int(ss)
    if frac:
        t += int(frac) / (10 ** len(frac))
    return t


def parse_lyrics(path: str, duration: float | None = None, fps: float = 30.0) -> list[dict]:
    """解析歌词文件；读不到/乱码返回 []，其余交给 parse_text。"""
    raw = _read_text(path)
    # 二进制/乱码文件直接判空，别把乱码当歌词铺上去
    if raw:
        sample = raw[:4000]
        bad = sum(1 for ch in sample if not (ch.isprintable() or ch in "\r\n\t"))
        if bad / max(1, len(sample)) > 0.05:
            return []
    return parse_text(raw, duration=duration, fps=fps)


def parse_text(raw: str, duration: float | None = None, fps: float = 30.0) -> list[dict]:
    """解析一段歌词文本（.lrc 或纯文本）。

    - 有 [mm:ss.xx] 时间戳：按时间戳排；同一时间戳出现两行视为「原文 + 翻译」。
    - 无时间戳：按行均分整首歌（避开片头 2s 与片尾 3s）。
    """
    if not raw:
        return []
    off = 0.0
    _mo = re.search(r"\[offset:\s*([+-]?\d+)\s*\]", raw, re.I)
    if _mo:
        off = int(_mo.group(1)) / 1000.0
    entries: list[tuple[float, str]] = []

    def text_is_placeholder(raw_line: str) -> bool:
        t = raw_line.strip()
        return t.startswith("纯音乐") or t in ("暂无歌词", "暂无", "instrumental")


    meta = re.compile(r"^\[[A-Za-z][A-Za-z0-9_#:-]*?:.*?\]$")
    # 中文 lrc 常把制作名单写成无方括号的「作词 : XXX」，别当歌词
    plain_meta = re.compile(r"^(作词|作曲|编曲|制作人|制作|混音|母带|出品|监制|录音|和声|词|曲|"
                            r"lyrics?|composer|arranger|producers?|mixing|mastering|written|composed|"
                            r"mixed|mastered|vocals?|guitar|bass|drums?|label|studio|recorded)\s*[:：]", re.I)
    for line in raw.splitlines():
        if meta.match(line.strip()) or plain_meta.match(line.strip()):
            continue  # [ti:]/[ar:]/[offset:] 与「作词 : XXX」之类，不是歌词
        if text_is_placeholder(line):
            continue
        stamps = TS.findall(line)
        text = TS.sub("", line).strip()
        if not text:
            continue
        # 带时间戳的「作词/作曲 : XXX」同样不是歌词
        if plain_meta.match(text) or text_is_placeholder(text):
            continue
        if stamps:
            for mm, ss, frac in stamps:
                t = _ts_to_sec(mm, ss, frac or None) - off
                entries.append((max(0.0, t), text))
            continue
        m = PLAIN_TS.match(line.strip())
        if m:
            t = _ts_to_sec(m.group(1), m.group(2), m.group(3) or None) - off
            entries.append((max(0.0, t), m.group(4).strip()))
        else:
            entries.append((-1.0, text))

    if not entries:
        return []

    timed = [e for e in entries if e[0] >= 0]
    untimed = [e[1] for e in entries if e[0] < 0]

    out: list[dict] = []
    if timed:
        timed.sort(key=lambda e: e[0])
        # 同时间戳合并：原文 + 翻译
        i = 0
        while i < len(timed):
            t, text = timed[i]
            group = [text]
            while i + 1 < len(timed) and abs(timed[i + 1][0] - t) < 0.05:
                i += 1
                group.append(timed[i][1])
            en, zh = group[0], ""
            if len(group) > 1:
                if CJK.search(group[0]) and not CJK.search(group[1]):
                    en, zh = group[1], group[0]
                else:
                    zh = group[1]
                if len(group) > 2:
                    rest = [g for g in group[2:]]
                    zh = " / ".join([zh] + rest) if zh else " / ".join(rest)
            out.append({"t": round(t, 3), "en": en, "zh": zh})
            i += 1
        # 没有时间戳的行：附在最后，按拍顺延
        if untimed:
            last_t = out[-1]["t"] if out else 0.0
            limit = (duration or 0.0) - 0.5 if duration else None
            n = len(untimed)
            step = 2.0
            if limit is not None:
                room = limit - last_t
                if room <= 0:
                    step = 2.0  # 已经顶到片尾：仍然按 2s 递增，只是可能超出
                elif room < 2.0 * n:
                    step = max(0.6, room / n)
            for i, text in enumerate(untimed, start=1):
                t = last_t + i * step
                out.append({"t": round(t, 3), "en": text, "zh": ""})
        return out

    # 纯文本：均分 + 对齐拍点
    lines = [t for t in untimed if t]
    if not lines:
        return []
    if not duration or duration <= 0:
        step = 2.0
        return [{"t": round(2.0 + i * step, 3), "en": s, "zh": ""} for i, s in enumerate(lines)]
    start, end = 2.0, max(3.0, duration - 3.0)
    step = (end - start) / max(1, len(lines))
    out = []
    for i, s in enumerate(lines):
        t = start + i * step
        out.append({"t": round(t, 3), "en": s, "zh": ""})
    return out


if __name__ == "__main__":
    import json
    import sys

    if len(sys.argv) < 2:
        print("usage: python lyrics_io.py <lyrics file>")
        raise SystemExit(1)
    got = parse_lyrics(sys.argv[1])
    print(json.dumps(got, ensure_ascii=False, indent=1))
