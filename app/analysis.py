"""beatsync Python 原型 —— 和 Rust 原型功能对齐的分析模块。

对齐点（与 apps/beatsync-rust/src/main.rs 同算法、同参数）：
- ffmpeg 解码成 22050Hz 单声道 f32
- 10ms 帧能量 + 正半波差分（flux）
- 自相关定周期（lag 0.28–0.75s）
- onset 峰（局部极大 + 0.10×峰值阈值）加权最小二乘相位/周期细化（±1.2%，步长 0.01%）
"""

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


class Analysis:
    def __init__(self, path: str):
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
        raw_env = onset_env(self.samples)
        # 用 98 分位归一，避免个别尖峰把整体压扁（环形频谱/预览都吃这个）
        ref = float(np.percentile(raw_env, 98)) if len(raw_env) else 1.0
        self.env = np.clip(raw_env / max(1e-9, ref), 0.0, 1.0)
        self.raw_env = raw_env  # 保留未归一化包络，供 onset 提取
        self.bpm, self.phase = measure_bpm_phase(raw_env)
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
    # 每帧对应 10ms 帧区间
    hop_s = HOP_S
    out = []
    last = -99
    for i in range(1, len(env) - 1):
        if env[i] > env[i - 1] and env[i] >= env[i + 1] and env[i] > 0.08 * mx:
            f = int(round(i * hop_s * fps))
            if f - last < 3:
                if out and float(env[i]) > out[-1][1]:
                    out[-1] = [f, float(env[i]) / mx]
                    last = f
                continue
            out.append([f, float(env[i]) / mx])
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
