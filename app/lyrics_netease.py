"""从网易云音乐抓歌词：搜索 → 取 LRC（含翻译）→ 转成核心要的 [{t, en, zh}]。

只走网页版公开接口（无需登录）：
  GET https://music.163.com/api/search/get/web   # 搜歌
  GET https://music.163.com/api/song/lyric       # 取歌词 + 翻译
返回的是普通 JSON；没收录/无版权的歌 lrc 字段为空，这里会直接返回 []，
调用方继续退回内置歌词或本地 .lrc。
"""
import datetime
import json
import re
import urllib.parse
import urllib.request

import lyrics_io as lio

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0 Safari/537.36")
HEADERS = {
    "User-Agent": UA,
    "Referer": "https://music.163.com/",
    "Accept": "application/json, text/plain, */*",
}
API_SEARCH = "https://music.163.com/api/search/get/web"
API_LYRIC = "https://music.163.com/api/song/lyric"
API_DETAIL = "https://music.163.com/api/song/detail"
TIMEOUT = 12.0

_BRACKET = re.compile(r"\s*[\(\[（【].*?[\)\]）】]")
_FEAT = re.compile(r"\s+(feat\.?|ft\.?|featuring)\s+.*$", re.I)


def _get(url: str, params: dict) -> dict:
    qs = urllib.parse.urlencode(params)
    req = urllib.request.Request(url + "?" + qs, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        raw = resp.read().decode("utf-8", "replace")
    return json.loads(raw)


def search(query: str, limit: int = 8) -> list[dict]:
    """搜歌，返回 [{id, name, artists, album, duration}]；网络/接口错误抛异常。"""
    d = _get(API_SEARCH, {
        "csrf_token": "", "s": query, "type": 1, "offset": 0,
        "total": "true", "limit": max(1, min(30, limit)),
    })
    songs = ((d.get("result") or {}).get("songs")) or []
    out = []
    for s in songs:
        names = [a.get("name", "") for a in (s.get("artists") or []) if a.get("name")]
        out.append({
            "id": s.get("id"),
            "name": s.get("name", "") or "",
            "artists": " / ".join(names),
            "album": (s.get("album") or {}).get("name", "") or "",
            "duration": round((s.get("duration") or 0) / 1000.0, 2),
        })
    return out


def fetch_lrc(song_id) -> str:
    """取一首歌的 LRC 文本（原文 + 翻译按同时间戳拼在一起）。"""
    d = _get(API_LYRIC, {"id": song_id, "lv": 1, "kv": 1, "tv": -1})
    lrc = ((d.get("lrc") or {}).get("lyric")) or ""
    tl = ((d.get("tlyric") or {}).get("lyric")) or ""
    if tl.strip() and tl != lrc:
        return lrc + "\n" + tl
    return lrc


def fetch_rows(song_id, duration: float | None = None) -> list[dict]:
    """取一首歌并解析成 [{t, en, zh}]；空歌词返回 []。"""
    raw = fetch_lrc(song_id)
    if not raw.strip():
        return []
    rows = lio.parse_text(raw, duration=duration)
    if duration and duration > 10:
        rows = [r for r in rows if r["t"] <= duration - 0.2]
    return rows


def clean_title(title: str) -> str:
    t = _BRACKET.sub("", title or "")
    t = _FEAT.sub("", t)
    return re.sub(r"\s+", " ", t).strip()


def _norm(s: str) -> str:
    s = (s or "").lower()
    s = re.sub(r"[^0-9a-z\u3400-\u9fff]+", "", s)
    return s


def _tokens(s: str) -> set[str]:
    return {w for w in re.split(r"[^0-9a-z㐀-鿿]+", (s or "").lower()) if w}


def title_score(title: str, name: str) -> float:
    """0..1，1 = 完全一致；用于挡掉「歌手对、歌名不对」的错配。"""
    nt, nr = _norm(title), _norm(name)
    if not nt or not nr:
        return 0.0
    if nt == nr:
        return 1.0
    if nt in nr or nr in nt:
        return 0.85
    a, b = _tokens(title), _tokens(name)
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def artist_score(artist: str, names: str) -> float:
    na = _norm(artist)
    if not na:
        return 0.0
    if na in _norm(names):
        return 1.0
    parts = [_norm(x) for x in re.split(r"[;/,&]|\sfeat\.?|\sft\.?", artist)]
    parts = [p for p in parts if p]
    if not parts:
        return 0.0
    hit = sum(1 for p in parts if p in _norm(names))
    return min(1.0, hit / len(parts))


def _strip_header(rows: list[dict], title: str, artist: str) -> list[dict]:
    """网易云 LRC 开头常把「歌名 / 歌手」当歌词行，去掉，别让它上屏。"""
    bad = {_norm(title), _norm(artist)}
    bad.discard("")
    out = []
    for r in rows:
        n = _norm(r.get("en", ""))
        if n and n in bad and r["t"] < 20.0:
            continue
        out.append(r)
    return out


def fetch_for_track(title: str, artist: str, duration: float | None = None,
                    limit: int = 8) -> tuple[list[dict], dict | None]:
    """按「歌名 + 歌手」找一条最像的歌词；歌名对不上就不硬凑。"""
    title = clean_title(title)
    artist = (artist or "").strip()
    queries = [f"{title} {artist}".strip(), title]
    seen: set = set()
    for q in dict.fromkeys(queries):
        if not q:
            continue
        try:
            results = search(q, limit)
        except Exception:  # noqa: BLE001 - 网络问题留给调用方提示
            continue
        cands = []
        for r in results:
            ts = title_score(title, r["name"])
            if ts < 0.5:
                continue
            asc = artist_score(artist, r["artists"])
            dd = abs((r.get("duration") or 0.0) - duration) if (duration and r.get("duration")) else 99.0
            if duration and r.get("duration") and dd > 40:
                continue
            cands.append((ts + 0.3 * asc - 0.002 * dd, r))
        cands.sort(key=lambda x: x[0], reverse=True)
        best = None  # (quality, rows, row)
        want_cjk = bool(re.search(r"[㐀-鿿]", title))
        for _, row in cands[:6]:
            if row["id"] in seen:
                continue
            seen.add(row["id"])
            rows = fetch_rows(row["id"], duration)
            if len(rows) < 4:
                continue
            # 歌词语种要和歌名对得上：英文歌优先英文歌词，中文歌优先中文歌词
            body = "".join(r["en"] for r in rows)
            cjk = len(re.findall(r"[㐀-鿿]", body))
            latin = len(re.findall(r"[A-Za-z]", body))
            script_ok = 1.0 if (cjk > latin) == want_cjk else 0.0
            # 打分：先看歌名/歌手是否真的对得上，再看语种与完整度；
            # 否则行数多的翻唱会压过原版
            ts2 = title_score(title, row["name"])
            asc2 = artist_score(artist, row["artists"])
            quality = ts2 * 60 + asc2 * 20 + script_ok * 40 + min(len(rows), 30)
            if best is None or quality > best[0]:
                best = (quality, rows, row)
        if best:
            return _strip_header(best[1], title, artist), best[2]
    return [], None


def song_detail(song_id) -> dict | None:
    """歌曲详情：名称/歌手/专辑/年份/封面。"""
    d = _get(API_DETAIL, {"ids": "[%s]" % song_id})
    songs = d.get("songs") or []
    if not songs:
        return None
    s = songs[0]
    names = [a.get("name", "") for a in (s.get("artists") or []) if a.get("name")]
    album = s.get("album") or {}
    ms = album.get("publishTime") or 0
    year = ""
    if ms:
        try:
            year = str(datetime.datetime.fromtimestamp(ms / 1000.0).year)
        except (OSError, ValueError, OverflowError):
            year = ""
    return {
        "id": s.get("id"),
        "name": s.get("name", "") or "",
        "artists": " / ".join(names),
        "album": album.get("name", "") or "",
        "year": year,
        "cover": album.get("picUrl", "") or "",
    }


def fetch_track_info(title: str, artist: str = "", limit: int = 8) -> dict | None:
    """按文件名里的歌名/歌手搜索，挑最像的一首，返回详情（含封面 URL）。"""
    query = " ".join(x for x in (clean_title(title), artist) if x).strip()
    if not query:
        return None
    try:
        cands = search(query, limit)
    except Exception:  # noqa: BLE001
        return None
    best, best_score = None, -1.0
    for c in cands:
        sc = 0.65 * title_score(title, c.get("name", ""))
        if artist:
            sc += 0.35 * artist_score(artist, c.get("artists", ""))
        if sc > best_score:
            best, best_score = c, sc
    if not best:
        return None
    info = song_detail(best["id"])
    if not info:
        info = dict(best, year="", cover="")
    info.setdefault("year", "")
    info.setdefault("cover", "")
    return info


def download_cover(url: str, dest_dir: str, song_id=None) -> str | None:
    """下载封面到 dest_dir，返回本地路径。"""
    if not url:
        return None
    import os
    os.makedirs(dest_dir, exist_ok=True)
    ext = ".jpg"
    low = url.lower()
    if "webp" in low:
        ext = ".webp"
    elif "png" in low:
        ext = ".png"
    dest = os.path.join(dest_dir, "cover-%s%s" % (song_id or "song", ext))
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        data = resp.read()
    with open(dest, "wb") as f:
        f.write(data)
    return dest
