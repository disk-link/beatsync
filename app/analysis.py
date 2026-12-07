"""beatsync Python 原型 —— 和 Rust 原型功能对齐的分析模块。

对齐点（与 apps/beatsync-rust/src/main.rs 同算法、同参数）：
- ffmpeg 解码成 22050Hz 单声道 f32
- 10ms 帧能量 + 正半波差分（flux）
- 自相关定周期（lag 0.28–0.75s）
- onset 峰（局部极大 + 0.10×峰值阈值）加权最小二乘相位/周期细化（±1.2%，步长 0.01%）
"""

import os
import subprocess

import numpy as np

SR = 22050
HOP_S = 0.010


def decode_mono(path: str) -> np.ndarray:
    cmd = [
        "ffmpeg", "-v", "error", "-i", path,
        "-ac", "1", "-ar", str(SR), "-f", "f32le", "-",
    ]
    raw = subprocess.run(cmd, stdout=subprocess.PIPE, check=True).stdout
    return np.frombuffer(raw, dtype=np.float32).copy()


def onset_env(x: np.ndarray) -> np.ndarray:
    hop = int(SR * HOP_S)
    n = len(x) // hop
    e = np.empty(n, dtype=np.float64)
    for i in range(n):
        seg = x[i * hop:(i + 1) * hop]
        e[i] = float(np.sqrt(np.mean(seg * seg)))
    e = np.log1p(e * 1000.0)
    flux = np.maximum(0.0, e[1:] - e[:-1])
    out = np.zeros(n, dtype=np.float64)
    k = 50
    for i in range(len(flux)):
        lo = max(0, i - k)
        hi = min(len(flux), i + k + 1)
        out[i + 1] = flux[i] - float(np.mean(flux[lo:hi]))
    out = np.maximum(out, 0.0)
    return out


def autocorr_period(env: np.ndarray) -> float:
    lo, hi = int(0.28 / HOP_S), int(0.75 / HOP_S)
    best, best_lag = -1e9, lo
    for lag in range(lo, hi + 1):
        a = env[: len(env) - lag]
        b = env[lag:]
        s = float(np.dot(a, b) / max(1e-9, np.sqrt(np.dot(a, a) * np.dot(b, b))))
        if s > best:
            best, best_lag = s, lag
    return best_lag * HOP_S


def measure_bpm_phase(env: np.ndarray):
    mx = max(1e-6, float(env.max()))
    peaks = []
    for i in range(1, len(env) - 1):
        if env[i] > env[i - 1] and env[i] >= env[i + 1] and env[i] > 0.10 * mx:
            peaks.append((i * HOP_S, float(env[i])))
    if len(peaks) < 8:
        return 0.0, 0.0
    ts = np.array([p[0] for p in peaks])
    ws = np.array([p[1] for p in peaks])

    period0 = autocorr_period(env)
    best = (float("inf"), period0, 0.0)
    for di in range(-120, 121):
        period = period0 * (1.0 + di * 0.0001)
        ang = 2.0 * np.pi * ts / period
        sc = float(np.sum(ws * np.cos(ang)))
        ss = float(np.sum(ws * np.sin(ang)))
        phase = (np.arctan2(ss, sc) / (2.0 * np.pi) * period) % period
        q = (ts - phase) / period
        d = (q - np.round(q)) * period
        rms = float(np.sqrt(np.sum(ws * d * d) / max(1e-9, np.sum(ws))))
        if rms < best[0]:
            best = (rms, period, phase)

    # 上面按峰值最小二乘给的相位，容易被反拍（offbeat）的帽子音带偏。
    # 再扫一遍相位：正拍能量要明显高于"正拍 + 半拍"的能量。
    period = best[1]
    dt = HOP_S
    n = len(env)
    if n > 4 and period > 0:
        beats = np.arange(0.0, n * dt, period)
        best_phase, best_score = best[2], -1e9
        for i in range(240):
            ph = period * i / 240.0
            idx = np.round((ph + beats) / dt).astype(int)
            idx = idx[(idx >= 0) & (idx < n)]
            if len(idx) < 4:
                continue
            on = float(env[idx].mean())
            idx2 = np.round((ph + beats + period * 0.5) / dt).astype(int)
            idx2 = idx2[(idx2 >= 0) & (idx2 < n)]
            off = float(env[idx2].mean()) if len(idx2) else 0.0
            score = on - off
            if score > best_score:
                best_score, best_phase = score, ph
        # 只有在明显更对时才替换，避免把本来对的相位改坏
        if best_score > 0.02:
            best = (best[0], period, best_phase)
    return 60.0 / best[1], best[2]




# ---------- v2：频谱通量 + 自适应阈值 + DP 节拍跟踪 ----------
BANDS = 48
_BAND_EDGES = None


def _band_edges(sr, n_fft):
    global _BAND_EDGES
    if _BAND_EDGES is not None:
        return _BAND_EDGES
    lo, hi = 35.0, min(12000.0, sr / 2 - 200)
    edges = [lo * (hi / lo) ** (b / BANDS) for b in range(BANDS + 1)]
    bins = np.array([int(e / (sr / n_fft)) for e in edges])
    b = np.clip(bins, 0, n_fft // 2)
    _BAND_EDGES = b
    return b


def spectral_onset_env(x: np.ndarray, sr: int = SR, hop_s: float = HOP_S, n_fft: int = 1024):
    """对数频段频谱通量（SuperFlux 简化版）：分频段取正差分、频率方向取最大，
    再做自适应中值门限与归一化。返回 10ms 帧的 (env, low_env)。"""
    hop = int(sr * hop_s)
    if len(x) < n_fft:
        return np.zeros(0), np.zeros(0)
    n = 1 + (len(x) - n_fft) // hop
    pad = np.pad(x.astype(np.float32), (0, max(0, (n - 1) * hop + n_fft - len(x))))
    idx = np.arange(n_fft)[None, :] + hop * np.arange(n)[:, None]
    frames = pad[idx] * np.hanning(n_fft).astype(np.float32)[None, :]
    mag = np.abs(np.fft.rfft(frames, axis=1)).astype(np.float32)
    logmag = np.log1p(mag * 8.0)
    edges = _band_edges(sr, n_fft)
    b = np.zeros((n, BANDS), dtype=np.float32)
    for k in range(BANDS):
        lo, hi = int(edges[k]), max(int(edges[k]) + 1, int(edges[k + 1]))
        b[:, k] = logmag[:, lo:hi].mean(axis=1)
    # 频率方向 max 滤波（抑制颤音/谐波抖动）
    bmax = b.copy()
    bmax[:, 1:] = np.maximum(b[:, 1:], b[:, :-1])
    bmax[:, :-1] = np.maximum(bmax[:, :-1], b[:, 1:])
    diff = np.maximum(0.0, b[1:] - bmax[:-1])
    weights = np.concatenate([np.linspace(1.5, 1.15, 10), np.linspace(1.15, 1.0, 16),
                              np.linspace(1.0, 0.85, BANDS - 26)]).astype(np.float32)
    flux = (diff * weights[None, :]).sum(axis=1)
    # 自适应中值门限：减去 ±0.4s 滑动中值
    win = 41
    padf = np.pad(flux, (win // 2, win // 2), mode="edge")
    from numpy.lib.stride_tricks import sliding_window_view
    med = np.median(sliding_window_view(padf, win), axis=1)
    env = np.maximum(0.0, flux - 1.2 * med)
    ref = float(np.percentile(env, 98)) if len(env) else 1.0
    env = np.clip(env / max(1e-9, ref), 0.0, 1.0)
    low = (diff[:, :8] * weights[None, :8]).sum(axis=1)
    low_med = np.median(sliding_window_view(np.pad(low, (win // 2, win // 2), mode="edge"), win), axis=1)
    low = np.maximum(0.0, low - low_med)
    low_ref = float(np.percentile(low, 98)) if len(low) else 1.0
    low = np.clip(low / max(1e-9, low_ref), 0.0, 1.0)
    return env, low


def _pick_peaks(env: np.ndarray, low: np.ndarray | None = None, min_gap_s: float = 0.09,
                rel: float = 0.2, abs_min: float = 0.15):
    """局部极大 + 自适应阈值；有低频包络时要求「低频有冲击 或 全频很强」，
    更偏向鼓点而不是人声/旋律。返回 [(frame10ms, strength)]。"""
    if len(env) == 0:
        return []
    gap = max(1, int(min_gap_s / HOP_S))
    thr = max(abs_min, rel * float(np.percentile(env, 90)))
    cand = []
    for i in range(1, len(env) - 1):
        if env[i] > env[i - 1] and env[i] >= env[i + 1] and env[i] >= thr:
            if low is None or low[i] > 0.10 or env[i] > 0.55:
                cand.append((i, float(env[i])))
    out = []
    for i, v in cand:
        if out and i - out[-1][0] < gap:
            if v > out[-1][1]:
                out[-1] = (i, v)
        else:
            out.append((i, v))
    return out


def track_beats(env: np.ndarray, period_s: float):
    """动态规划节拍跟踪（Ellis 2007 简化）：在起音候选上找最大得分序列，
    再加入「对数间隔惩罚」，最后线性回归修正周期/相位。"""
    peaks = _pick_peaks(env, None, 0.05, 0.12, 0.05)
    if len(peaks) < 8 or period_s <= 0:
        return None
    ts = np.array([p[0] * HOP_S for p in peaks])
    vs = np.array([p[1] for p in peaks])
    P = period_s
    score = vs.copy()
    prev = np.full(len(ts), -1, dtype=int)
    for i in range(len(ts)):
        lo_t, hi_t = ts[i] - 2.0 * P, ts[i] - 0.5 * P
        j = np.searchsorted(ts, lo_t)
        best, bj = -1e9, -1
        while j < i and ts[j] <= hi_t:
            d = abs(np.log(max(1e-6, (ts[i] - ts[j]) / P)))
            s = score[j] - 4.0 * d
            if s > best:
                best, bj = s, j
            j += 1
        if bj >= 0:
            score[i] = vs[i] + best
            prev[i] = bj
    end = int(np.argmax(score))
    chain = []
    while end >= 0:
        chain.append(end)
        end = prev[end]
    chain.reverse()
    if len(chain) < 6:
        return None
    bt = ts[chain]
    good = [bt[0]]
    for t in bt[1:]:
        d = t - good[-1]
        if 0.7 * P <= d <= 1.45 * P:
            good.append(t)
    bt = np.array(good)
    if len(bt) < 8:
        return None
    idx = np.arange(len(bt), dtype=np.float64)
    A = np.stack([idx, np.ones_like(idx)], axis=1)
    coef, *_ = np.linalg.lstsq(A, bt, rcond=None)
    period = float(coef[0])
    phase = float(coef[1] % period)
    if period <= 0:
        return None
    resid = bt - (phase + idx * period)
    return {"period": period, "phase": phase, "beats": bt.tolist(),
            "resid_ms": float(np.sqrt(np.mean(resid ** 2)) * 1000.0)}


def track_beats(env: np.ndarray, period_s: float):
    """动态规划节拍跟踪（Ellis 2007 简化）：在起音候选上找最大得分序列，
    再加入「对数间隔惩罚」，最后线性回归修正周期/相位。"""
    peaks = _pick_peaks(env, None, 0.05, 0.12, 0.05)
    if len(peaks) < 8 or period_s <= 0:
        return None
    ts = np.array([p[0] * HOP_S for p in peaks])
    vs = np.array([p[1] for p in peaks])
    P = period_s
    score = vs.copy()
    prev = np.full(len(ts), -1, dtype=int)
    for i in range(len(ts)):
        lo_t, hi_t = ts[i] - 2.0 * P, ts[i] - 0.5 * P
        j = np.searchsorted(ts, lo_t)
        best, bj = -1e9, -1
        while j < i and ts[j] <= hi_t:
            d = abs(np.log(max(1e-6, (ts[i] - ts[j]) / P)))
            s = score[j] - 4.0 * d
            if s > best:
                best, bj = s, j
            j += 1
        if bj >= 0:
            score[i] = vs[i] + best
            prev[i] = bj
    end = int(np.argmax(score))
    chain = []
    while end >= 0:
        chain.append(end)
        end = prev[end]
    chain.reverse()
    if len(chain) < 6:
        return None
    bt = ts[chain]
    idx = np.arange(len(bt), dtype=np.float64)
    A = np.stack([idx, np.ones_like(idx)], axis=1)
    coef, *_ = np.linalg.lstsq(A, bt, rcond=None)
    period = float(coef[0])
    phase = float(coef[1] % period)
    if period <= 0:
        return None
    # 拍点残差（毫秒），越小越稳
    resid = bt - (phase + idx * period)
    return {"period": period, "phase": phase, "beats": bt.tolist(),
            "resid_ms": float(np.sqrt(np.mean(resid ** 2)) * 1000.0)}


CACHE_VERSION = "a3"
CACHE_DIR = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "beatsync", "cache", "analysis")


def _cache_path(path):
    import hashlib

    try:
        st = os.stat(path)
        key = "%s|%d|%d|%s" % (os.path.abspath(path), st.st_size, st.st_mtime_ns, CACHE_VERSION)
    except OSError:
        return None
    h = hashlib.sha1(key.encode("utf-8")).hexdigest()[:20]
    return os.path.join(CACHE_DIR, h + ".npz")


class Analysis:
    def __init__(self, path: str):
        cached = self._load_cache(path)
        if cached:
            return
        self._compute(path)
        self._save_cache(path)

    # ---------- 磁盘缓存：重开同一首歌不再重算 STFT/BPM ----------
    def _load_cache(self, path):
        cp = _cache_path(path)
        if not cp or not os.path.exists(cp):
            return False
        try:
            z = np.load(cp)
            self.samples = z["samples"]
            self.duration = float(z["duration"])
            self.level = z["level"]
            self.env = z["env"]
            self.raw_env = z["env"]
            self.low_env = z["low_env"]
            self.bpm = float(z["bpm"])
            self.phase = float(z["phase"])
            beats = z["beats"]
            self.beats = beats if beats.size else None
            self.beat_resid_ms = float(z["resid"]) if float(z["resid"]) >= 0 else None
            self.period = 60.0 / self.bpm if self.bpm > 0 else 0.5
            return True
        except Exception:  # noqa: BLE001
            return False

    def _save_cache(self, path):
        cp = _cache_path(path)
        if not cp:
            return
        try:
            os.makedirs(CACHE_DIR, exist_ok=True)
            np.savez_compressed(
                cp,
                samples=self.samples.astype(np.float32),
                duration=self.duration,
                level=self.level.astype(np.float32),
                env=self.env.astype(np.float32),
                low_env=self.low_env.astype(np.float32),
                bpm=self.bpm,
                phase=self.phase,
                beats=(np.asarray(self.beats, dtype=np.float64) if self.beats is not None else np.zeros(0)),
                resid=(-1.0 if self.beat_resid_ms is None else float(self.beat_resid_ms)),
            )
        except Exception:  # noqa: BLE001
            pass

    def _compute(self, path):
        "旧的分析流程（缓存未命中时执行）"

        self.samples = decode_mono(path)
        self.duration = len(self.samples) / SR
        hop = int(SR * HOP_S)
        n = len(self.samples) // hop
        rms = np.empty(n, dtype=np.float64)
        for i in range(n):
            seg = self.samples[i * hop:(i + 1) * hop]
            rms[i] = float(np.sqrt(np.mean(seg * seg)))
        ref_l = float(np.percentile(rms, 98)) if len(rms) else 1.0
        lvl = np.clip((rms / max(1e-9, ref_l)) ** 0.55, 0.0, 1.0)
        # 环形频谱用的平滑电平（快攻慢放）
        smooth = np.empty_like(lvl)
        prev = 0.0
        for i, v in enumerate(lvl):
            prev = v if v > prev else prev * 0.86 + v * 0.14
            smooth[i] = prev
        self.level = smooth
        # v2：对数频段频谱通量（SuperFlux 简化）+ 自适应阈值
        raw_env, low_env = spectral_onset_env(self.samples)
        self.env = raw_env  # 已是 0..1
        self.raw_env = raw_env
        self.low_env = low_env
        bpm0, phase0 = measure_bpm_phase(raw_env)
        self.bpm, self.phase = bpm0, phase0
        self.beats = None
        self.beat_resid_ms = None
        if bpm0 > 0:
            tr = track_beats(raw_env, 60.0 / bpm0)
            if tr is not None:
                # DP 序列若跳八度（周期差近 2 倍）就丢弃，保守回退
                ratio = tr["period"] / (60.0 / bpm0)
                if 0.66 < ratio < 1.5 and tr["resid_ms"] < 35.0:
                    self.bpm = 60.0 / tr["period"]
                    self.phase = tr["phase"]
                    self.beats = tr["beats"]
                    self.beat_resid_ms = tr["resid_ms"]
        self.period = 60.0 / self.bpm if self.bpm > 0 else 0.5
        # samples 保留：频谱（STFT）与 onset 都要用

    def env_at(self, t: float) -> float:
        i = int(t / HOP_S)
        if 0 <= i < len(self.env):
            return float(self.env[i])
        return 0.0

    def beat_at(self, t: float) -> int:
        if self.bpm <= 0:
            return 0
        return int(np.floor((t - self.phase) / self.period + 1e-9))

    def beat_time(self, k: int) -> float:
        return self.phase + k * self.period


def frame_onsets(a: "Analysis", fps: int = 30, frames: int | None = None):
    """把 10ms 包络上的起音峰映射到视频帧，返回 [(frame, strength0..1)]。"""
    env = a.raw_env
    if len(env) == 0:
        return []
    mx = float(env.max())
    if mx <= 0:
        return []
    n_frames = frames or int(a.duration * fps) + 1
    peaks = _pick_peaks(env, getattr(a, 'low_env', None), 0.09, 0.2, 0.15)
    out = []
    last = -99
    for i, v in peaks:
        f = int(round(i * HOP_S * fps))
        if f - last < 2:
            if out and v > out[-1][1]:
                out[-1] = [f, float(v)]
                last = f
            continue
        out.append([f, float(v)])
        last = f
    out = [o for o in out if 0 <= o[0] < n_frames]
    return out


def frame_spec(a: "Analysis", fps: int = 30, frames: int | None = None, bands: int = 48):
    """逐帧 48 对数频段幅度（0..255），对应参考工程的 audio-spec。"""
    x = a.samples
    sr = SR
    n = 1024
    n_frames = frames or int(a.duration * fps) + 1
    lo_hz, hi_hz = 40.0, min(16000.0, sr / 2 - 100)
    edges = [lo_hz * (hi_hz / lo_hz) ** (b / bands) for b in range(bands + 1)]
    win = np.hanning(n)
    out = np.zeros((n_frames, bands), dtype=np.float64)
    for f in range(n_frames):
        center = int(f / fps * sr)
        lo = center - n // 2
        seg = np.zeros(n, dtype=np.float64)
        s0 = max(0, lo)
        s1 = min(len(x), lo + n)
        if s1 > s0:
            seg[s0 - lo:s1 - lo] = x[s0:s1]
        sp = np.abs(np.fft.rfft(seg * win))
        for b in range(bands):
            lo_b = int(edges[b] / (sr / n))
            hi_b = max(lo_b + 1, int(edges[b + 1] / (sr / n)))
            hi_b = min(hi_b, len(sp))
            if lo_b >= len(sp):
                val = 0.0
            else:
                val = float(np.mean(sp[lo_b:hi_b]))
            low_boost = max(0.8, 1.0 - (b / bands) * 0.3)
            out[f, b] = val * low_boost
    db = 20.0 * np.log10(out + 1e-9)
    flat = db.reshape(-1)
    ref = float(np.percentile(flat, 99))
    floor = ref - 58.0
    raw = np.clip((db - floor) / 58.0, 0.0, 1.0)
    # butterchurn 速率：attack 0.2 / release 0.5
    sm = np.zeros_like(raw)
    prev = raw[0].copy()
    for f in range(n_frames):
        r = np.where(raw[f] > prev, 0.2, 0.5)
        prev = prev * r + raw[f] * (1 - r)
        sm[f] = prev
    return np.clip(sm * 255.0, 0, 255).astype(np.uint8).reshape(-1).tolist(), bands
