"""批量补齐本地歌词：扫描音乐目录，用网易云补 missing / 空 / 纯音乐占位 的 .lrc。

用法：
  python lrc_backfill.py --folder "D:\\文件\\Music\\音乐"                 # 只报告（dry-run）
  python lrc_backfill.py --folder "D:\\文件\\Music\\音乐" --write         # 写 missing/空 的 .lrc
  python lrc_backfill.py --folder ... --write --overwrite                # 连"纯音乐"占位也覆盖（先备份 .lrc.bak）
  python lrc_backfill.py --folder ... --limit 20 --json report.json      # 限流 + 落报告

设计说明：
- 软件里 v1.2+ 已能"打开音频自动匹配网易云"，但一次一首；此脚本做历史库批量补。
- 占位文件（网易云/QQ 常见的"[00:00]纯音乐，请欣赏"）不算有效歌词，`--overwrite` 时才覆盖。
- 覆盖前把原文件备份为 <同名>.lrc.bak，不做删除。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import time
from dataclasses import dataclass, asdict, field

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import lyrics_io
import lyrics_netease

AUDIO_EXT = (".flac", ".mp3", ".wav", ".m4a", ".ogg", ".aac", ".ape", ".wv", ".wma")
PLACEHOLDER = re.compile(r"(纯音乐|没有填词|请欣赏|暂无歌词|instrumental)", re.I)


@dataclass
class Item:
    audio: str
    lrc: str
    state: str                      # missing / empty / placeholder / ok
    title: str = ""
    artist: str = ""
    rows: list[dict] = field(default_factory=list)
    error: str = ""
    written: bool = False


def split_name(stem: str) -> tuple[str, str]:
    """从文件名猜 (标题, 歌手)：优先 '歌手 - 标题'，没有分隔符就整个当标题。"""
    s = re.sub(r"\s+", " ", stem).strip()
    s = re.sub(r"^\d{6,}\s*[-_—]\s*", "", s)          # 去掉 bilibili/网易云 数字 id 前缀
    s = re.sub(r"^[\[(][^\])]*[\])]\s*", "", s)       # 去掉开头【xx】/[xx]
    if " - " in s:
        artist, title = s.split(" - ", 1)
        return title.strip(), artist.strip()
    return s, ""



def _read_text(path: str) -> str:
    """读 .lrc：优先 UTF-8（含 BOM），其次 GBK/UTF-16（老歌词常见）。"""
    with open(path, "rb") as f:
        raw = f.read()
    for enc in ("utf-8-sig", "utf-16", "gbk", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="ignore")

def has_timestamps(text: str) -> bool:
    return bool(re.search(r"\[\d{1,3}:\d{1,2}(?:[.:]\d{1,3})?(?:-\d+)?\]", text or ""))


def classify(audio: str) -> Item:
    lrc = os.path.splitext(audio)[0] + ".lrc"
    title, artist = split_name(os.path.splitext(os.path.basename(audio))[0])
    it = Item(audio=audio, lrc=lrc, state="ok", title=title, artist=artist)
    if not os.path.exists(lrc):
        it.state = "missing"
        return it
    try:
        raw = _read_text(lrc)
    except Exception as exc:
        it.state = "empty"
        it.error = str(exc)
        return it
    if not raw.strip() or not has_timestamps(raw):
        it.state = "empty"
    elif PLACEHOLDER.search(raw) and raw.count("[") <= 2:
        it.state = "placeholder"
    return it


def scan(folder: str) -> list[Item]:
    items: list[Item] = []
    for dirpath, _dirnames, filenames in os.walk(folder):
        for name in sorted(filenames):
            if name.lower().endswith(AUDIO_EXT):
                items.append(classify(os.path.join(dirpath, name)))
    return items


def real_rows(rows: list[dict]) -> list[dict]:
    return [r for r in rows if (r.get("en") or "").strip() and not PLACEHOLDER.search(r.get("en", ""))]


def render(rows: list[dict]) -> str:
    out = ["# 歌词来源：网易云音乐（beatsync lrc_backfill）"]
    for r in rows:
        t = float(r.get("t", 0.0))
        mm = int(t // 60)
        ss = t - mm * 60
        stamp = f"[{mm:02d}:{ss:05.2f}]"
        out.append(stamp + (r.get("en") or ""))
        if r.get("zh"):
            out.append(stamp + r["zh"])
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--folder", required=True)
    ap.add_argument("--write", action="store_true", help="真的写 .lrc（默认只报告）")
    ap.add_argument("--overwrite", action="store_true", help="连'纯音乐'占位也覆盖（备份 .lrc.bak）")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--delay", type=float, default=0.45)
    ap.add_argument("--json", default="")
    args = ap.parse_args(argv)

    items = scan(args.folder)
    counts: dict[str, int] = {}
    for it in items:
        counts[it.state] = counts.get(it.state, 0) + 1
    todo = [it for it in items if it.state != "ok"]
    if args.limit:
        todo = todo[: args.limit]
    print(f"扫描 {len(items)} 首 | " + " ".join(f"{k}={v}" for k, v in sorted(counts.items())))
    print(f"待检查 {len(todo)} 首（missing / empty / placeholder）")

    hit = written = 0
    for i, it in enumerate(todo, 1):
        if it.state == "placeholder" and not args.overwrite:
            print(f"[{i}/{len(todo)}] skip-placeholder      {os.path.basename(it.audio)}")
            continue
        try:
            got = lyrics_netease.fetch_for_track(it.title, it.artist, duration=None, limit=8)
            rows = real_rows(got[0] if isinstance(got, tuple) else got)
        except Exception as exc:
            rows, it.error = [], f"{type(exc).__name__}: {exc}"
        it.rows = rows
        status = f"{len(rows)} 行" if rows else (it.error or "no-match")
        print(f"[{i}/{len(todo)}] {status:20s} {os.path.basename(it.audio)}")
        if rows:
            hit += 1
            if args.write:
                if it.state == "placeholder" and os.path.exists(it.lrc):
                    shutil.copyfile(it.lrc, it.lrc + ".bak")
                os.makedirs(os.path.dirname(it.lrc) or ".", exist_ok=True)
                with open(it.lrc, "w", encoding="utf-8", newline="\n") as f:
                    f.write(render(rows))
                it.written = True
                written += 1
        time.sleep(args.delay)

    msg = f"命中 {hit}/{len(todo)}，写入 {written} 个 .lrc"
    print("\n" + msg + ("（dry-run，未写盘）" if not args.write else ""))
    if args.json:
        payload = {
            "folder": args.folder, "dry_run": not args.write, "counts": counts,
            "todo": len(todo), "hit": hit, "written": written,
            "items": [asdict(it) for it in todo],
        }
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        print("JSON:", args.json)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
