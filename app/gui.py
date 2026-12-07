"""beatsync v2.8.3：PySide6 界面 + Rust 渲染核心。

界面：打开音频 → Python 分析（BPM/相位/包络）→ 波形 + 拍网格 + 实时预览（QPainter）
导出：写 project.json → 调用 beatsync-core.exe（tiny-skia 光栅 + ffmpeg）→ mp4
"""

import copy
import json
import os
from collections import OrderedDict
import sys
import subprocess

import i18n as I18N

I18N.init()

import tempfile

from PySide6.QtCore import QProcess, QThread, QTimer, QUrl, Qt, Signal
from PySide6.QtGui import (QColor, QDesktopServices, QFont, QIcon, QImage, QPainter, QPen, QPixmap, QShortcut, QKeySequence)
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtWidgets import (QApplication, QCheckBox, QDialog, QDoubleSpinBox, QFileDialog, QHBoxLayout, QLabel, QMainWindow, QMenu, QMessageBox, QFrame, QProgressBar, QPushButton, QScrollArea, QSizePolicy, QSlider, QListWidget, QListWidgetItem, QComboBox, QFormLayout, QInputDialog, QVBoxLayout, QWidget)

from analysis import Analysis
import lyrics_io as lio
from netease_ui import (NeteaseDialog, NeteaseFetchWorker, NeteaseWorker, _NET_THREADS)
import project_builder as pb
import project_io as pio
import presets as prs
import lyrics_netease as lnet
import cover_palette as covpal
from editors import LyricsDialog, SectionsDialog, CustomPaletteDialog
from export_dialog import ExportDialog

APP_VERSION = "2.8.4"

PAPER = (0xF1, 0xE9, 0xDA)
INK = (0x11, 0x11, 0x11)
RED = (0xE0, 0x3C, 0x31)
YEL = (0xF2, 0xB7, 0x05)
BLU = (0x1E, 0x4F, 0xA3)
SCHEMES = [(PAPER, INK, RED), (RED, PAPER, INK), (INK, PAPER, YEL),
           (YEL, INK, RED), (BLU, PAPER, RED)]

def _runtime_dirs():
    """候选目录：打包后的 exe 同目录、PyInstaller 解包目录、源码目录。"""
    out = []
    if getattr(sys, "frozen", False):
        out.append(os.path.dirname(os.path.abspath(sys.executable)))
    base = getattr(sys, "_MEIPASS", None)
    if base:
        out.append(base)
    out.append(os.path.dirname(os.path.abspath(__file__)))
    uniq = []
    for d in out:
        if d and d not in uniq:
            uniq.append(d)
    return uniq


def _asset(name: str):
    """在 exe 目录 / _MEIPASS / 源码目录里找 assets 下的资源。"""
    for d in _runtime_dirs():
        p = os.path.join(d, "assets", name)
        if os.path.exists(p):
            return p
    return ""


def _install_app_icon(app):
    p = _asset("beatsync.ico")
    if p:
        app.setWindowIcon(QIcon(p))
    qss = _asset("beatsync.png")  # 备用：某些环境 ico 读取失败
    return p or qss


def _find_core():
    env = os.environ.get("BEATSYNC_CORE")
    if env and os.path.exists(env):
        return os.path.abspath(env)
    for d in _runtime_dirs():
        for name in ("beatsync-core.exe", "beatsync-core"):
            cand = os.path.join(d, name)
            if os.path.exists(cand):
                return cand
        cand = os.path.abspath(os.path.join(d, "..", "beatsync-core", "target", "release", "beatsync-core.exe"))
        if os.path.exists(cand):
            return cand
    return os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "beatsync-core",
                                        "target", "release", "beatsync-core.exe"))


CORE = _find_core()

# 中间文件一律放系统临时目录：程序目录或输出目录只读时也能工作（非管理员场景）
TEMP_DIR = tempfile.gettempdir()
PREVIEW_JSON = os.path.join(TEMP_DIR, "beatsync-preview-%d.json" % os.getpid())
EXPORT_JSON = os.path.join(TEMP_DIR, "beatsync-project-%d.json" % os.getpid())


def _user_dirs():
    """当前用户可写的“常用导出目录”：Qt 的已知文件夹 → 英文/中文名字 → 家目录。"""
    out = []
    try:
        from PySide6.QtCore import QStandardPaths
        for loc in (QStandardPaths.MoviesLocation, QStandardPaths.DesktopLocation, QStandardPaths.HomeLocation):
            d = QStandardPaths.writableLocation(loc)
            if d and os.path.isdir(d) and d not in out:
                out.append(d)
    except Exception:
        pass
    home = os.path.expanduser("~")
    for sub in ("Videos", I18N.t("视频"), "Desktop", I18N.t("桌面")):
        d = os.path.join(home, sub)
        if os.path.isdir(d) and d not in out:
            out.append(d)
    if home not in out:
        out.append(home)
    return out


def _find_ffmpeg():
    """ffmpeg 查找：环境变量 → 运行目录/vendor → PATH。"""
    import shutil
    env = os.environ.get("BEATSYNC_FFMPEG")
    if env and os.path.exists(env):
        return os.path.abspath(env)
    for d in _runtime_dirs():
        cand = os.path.join(d, "vendor", "ffmpeg.exe")
        if os.path.exists(cand):
            return cand
        cand = os.path.join(d, "ffmpeg.exe")
        if os.path.exists(cand):
            return cand
    return shutil.which("ffmpeg") or "ffmpeg"


def _ffmpeg_ok(bin_path):
    import shutil
    if bin_path and bin_path != "ffmpeg" and os.path.exists(bin_path):
        return True
    return shutil.which(bin_path or "ffmpeg") is not None


def _default_export_path():
    """默认导出到当前用户的视频目录；避免默认落在需要管理员权限的位置。"""
    for d in _user_dirs():
        return os.path.join(d, "beatsync.mp4")
    return os.path.join(os.path.expanduser("~"), "beatsync.mp4")


def _fallback_outputs(out_path):
    """输出被拒时的备用位置（当前用户可写目录 + 临时目录）。"""
    name = os.path.basename(out_path)
    alts = [os.path.join(d, name) for d in _user_dirs()]
    alts.append(os.path.join(TEMP_DIR, name))
    return [x for x in alts if os.path.abspath(x) != os.path.abspath(out_path)]
# 预览渲染缩放：0.5 = 半分辨率（快 4 倍，显示够用）；想要更锐改 1.0；导出不受影响。
PREVIEW_SCALE = 0.5
# 预览帧缓存：0.5 倍图约 2MB/帧，80 帧 ≈ 160MB
PREVIEW_CACHE = 80
FFMPEG = _find_ffmpeg()  # 可用「工程 → 选择 ffmpeg…」替换
DEFAULT_AUDIO = os.environ.get("BEATSYNC_AUDIO", "")

STYLE = """
QWidget { background: #14141a; color: #e9e4d8; font-family: "Microsoft YaHei UI", "Segoe UI"; font-size: 13px; }
QLabel#Title { font-size: 26px; font-weight: 700; letter-spacing: 1px; color: #f1e9da; }
QLabel#Badge { background: #e03c31; color: #f1e9da; border-radius: 4px; padding: 2px 8px; font-size: 11px; font-weight: 700; }
QLabel#Path { color: #8f8a7f; font-size: 13px; }
QLabel#Caption { color: #7d7a70; font-size: 11px; font-weight: 600; letter-spacing: 1px; }
QLabel#Time { color: #f2b705; font-family: "Cascadia Mono", "Consolas"; font-size: 13px; }
QLabel#Chip { background: #1e1e26; border: 1px solid #2a2a34; border-radius: 12px; padding: 4px 12px; color: #c9c3b4; font-size: 12px; }
QLabel#ChipOn { background: #23232d; border: 1px solid #3a3a46; border-radius: 12px; padding: 4px 12px; color: #f1e9da; font-size: 12px; }
QLabel#Status { color: #8f8a7f; font-size: 12px; }
QFrame#Card { background: #1a1a21; border: 1px solid #262630; border-radius: 10px; }
QPushButton { background: #252530; color: #e9e4d8; border: 1px solid #32323e; border-radius: 8px; padding: 8px 16px; font-size: 13px; }
QPushButton:hover { background: #2f2f3c; border-color: #45455a; }
QPushButton:pressed { background: #1c1c25; }
QPushButton#Primary { background: #e03c31; border: none; color: #f1e9da; font-weight: 700; }
QPushButton#Primary:hover { background: #ef5147; }
QPushButton#Play { background: #f2b705; color: #14141a; border: none; border-radius: 10px; font-family: "Segoe UI Symbol"; font-size: 20px; font-weight: 700; }
QPushButton#Play:hover { background: #ffc72c; }
QScrollBar:horizontal { height: 0px; }
QSlider::groove:horizontal { height: 6px; background: #262630; border-radius: 3px; }
QSlider::handle:horizontal { background: #f2b705; width: 14px; height: 14px; margin: -5px 0; border-radius: 7px; }
QSlider::sub-page:horizontal { background: #e03c31; border-radius: 3px; }
QProgressBar { background: #262630; border: none; border-radius: 4px; text-align: center; color: #14141a; font-size: 10px; }
QProgressBar::chunk { background: #f2b705; border-radius: 4px; }
QDialog { background: #14141a; }
QCheckBox { color: #e9e4d8; spacing: 9px; font-size: 13px; }
QCheckBox::indicator { width: 16px; height: 16px; border: 1px solid #3a3a46; border-radius: 4px; background: #1e1e26; }
QCheckBox::indicator:hover { border-color: #5a5a70; }
QCheckBox::indicator:checked { background: #f2b705; border: 1px solid #f2b705; }
QToolTip { background: #23232d; color: #e9e4d8; border: 1px solid #3a3a46; }
QScrollArea { background: transparent; }
QScrollArea > QWidget > QWidget { background: transparent; }
QLabel#SectionTitle { color: #f2b705; font-size: 12px; font-weight: 700; letter-spacing: 1px; }
QLabel#GroupTitle { color: #9a97a8; font-size: 11px; font-weight: 700; margin-top: 8px; }
QLabel#ParamName { color: #cfc9d8; font-size: 12px; }
QDoubleSpinBox { background: #14141a; color: #e9e4d8; border: 1px solid #2c2c36; border-radius: 6px; padding: 3px 6px; }
QDoubleSpinBox:focus { border-color: #f2b705; }
QDoubleSpinBox::up-button, QDoubleSpinBox::down-button { width: 14px; background: #1e1e26; border: none; }
QMessageBox { background: #1a1a21; }
"""



def qc(c):
    return QColor(*c)


class AnalyzeThread(QThread):
    done = Signal(object)
    fail = Signal(str)
    log = Signal(str)

    def __init__(self, path):
        super().__init__()
        self.path = path

    def run(self):
        try:
            self.done.emit(Analysis(self.path))
        except Exception as e:  # noqa: BLE001
            import traceback
            self.log.emit(traceback.format_exc())
            self.fail.emit(f"{type(e).__name__}: {e}")


class ExportThread(QThread):
    progress = Signal(int, int)
    log = Signal(str)
    done = Signal(str)
    fail = Signal(str)

    def __init__(self, audio, analysis, out_path, layers=None, params=None, lyrics=None,
                 start_sec=None, end_sec=None, style=None, palette=None, sections=None,
                 title=None, artist=None, album=None, year=None, palette_colors=None,
                 gradient=None, gradient_angle=0.0,
                 fmt="mp4", codec="h264", crf=21, preset="veryfast", cover=None):
        super().__init__()
        self.audio = audio
        self.analysis = analysis
        self.out_path = out_path
        self.layers = layers or {}
        self.params = params or {}
        self.lyrics = lyrics
        self.start_sec = start_sec
        self.end_sec = end_sec
        self.style = style
        self.palette = palette
        self.sections = sections or []
        self.title = title
        self.artist = artist
        self.album = album
        self.year = year
        self.custom_colors = palette_colors
        # 渐变是调色板之外单独存的（主窗口 self.custom_gradient / gradient_angle），
        # ExportThread.run() 会读它们，构造时必须带上，否则导出直接 AttributeError
        self.custom_gradient = list(gradient or [])
        self.gradient_angle = float(gradient_angle or 0.0)
        self.cover = cover
        self.fmt = fmt
        self.codec = codec
        self.crf = crf
        self.preset = preset
        self.ffmpeg = FFMPEG
        self._proc = None
        self._cancel = False

    def cancel(self):
        self._cancel = True
        p = self._proc
        if p is not None and p.poll() is None:
            try:
                p.terminate()
            except OSError:
                pass

    def run(self):
        import shutil
        import subprocess

        def tail_of(lines):
            good = [x for x in lines if x.strip()][-6:]
            return " | ".join(good) or I18N.t("（core 没有输出）")

        try:
            # ---- 导出前自检：把"环境问题"提前说清楚，而不是只报 core 退出码 ----
            if not os.path.exists(CORE):
                self.fail.emit(I18N.t2(f"找不到渲染核心：{CORE}", f"Render core not found: {CORE}") + chr(10) + I18N.t("先跑一次 cargo build --release"))
                return
            if self.fmt != "frames" and not _ffmpeg_ok(self.ffmpeg):
                self.fail.emit(I18N.t("找不到 ffmpeg：请点「工程 → 选择 ffmpeg…」指定 ffmpeg.exe，或把它加入 PATH"))
                return
            out_dir = os.path.dirname(os.path.abspath(self.out_path)) or "."
            if not os.path.isdir(out_dir):
                try:
                    os.makedirs(out_dir, exist_ok=True)
                except OSError as e:
                    self.fail.emit(I18N.t2(f"输出目录不存在且无法创建：{out_dir}", f"Cannot create output directory: {out_dir}") + chr(10) + str(e))
                    return
            def dir_writable(d):
                try:
                    probe = os.path.join(d, ".beatsync-write-test")
                    with open(probe, "wb") as f:
                        f.write(b"0")
                    os.remove(probe)
                    return True
                except OSError:
                    return False

            # 输出目录不可写（常见：非管理员去写管理员建的文件/目录）→ 回退到用户可写目录
            writable = dir_writable(out_dir)
            if writable:
                try:
                    free_mb = shutil.disk_usage(out_dir).free / 1024 / 1024
                except OSError:
                    free_mb = 999999.0
                if free_mb < 200:
                    writable = False
                    self.log.emit(I18N.t("目标磁盘剩余不足 200MB，改用备用目录"))
            else:
                self.log.emit(I18N.t("输出目录不可写（权限不足），自动改用备用目录"))

            stem, ext = os.path.splitext(self.out_path)
            candidates = [self.out_path]
            if self.fmt == "frames":
                try:
                    os.makedirs(self.out_path, exist_ok=True)
                except OSError as e:
                    self.fail.emit(I18N.t("建不了帧目录：") + str(e))
                    return
            elif os.path.exists(self.out_path):
                try:
                    with open(self.out_path, "ab"):
                        pass
                except OSError:
                    candidates = [f"{stem}-2{ext}", f"{stem}-3{ext}"]
                    self.log.emit(I18N.t("目标文件被占用或只读，改用：") + os.path.basename(candidates[0]))
            if not writable or self.fmt == "frames":
                candidates = [self.out_path] if self.fmt == "frames" else []
            for alt in ([] if self.fmt == "frames" else _fallback_outputs(self.out_path)):
                if alt not in candidates:
                    candidates.append(alt)

            a = self.analysis
            proj = pb.build(self.audio, a, self.out_path, layers=self.layers,
                             params=self.params, lyrics=self.lyrics,
                             bpm=a.bpm * getattr(self, "bpm_scale", 1.0),
                             phase=a.phase + getattr(self, "phase_nudge", 0.0),
                             style=self.style, palette=self.palette, sections=self.sections,
                             title=self.title or None, artist=self.artist or None,
                             album=self.album or None, year=self.year or None,
                             palette_colors=(getattr(self, "custom_colors", None) if self.palette == "custom" else None),
                             gradient=(getattr(self, "custom_gradient", []) if self.palette == "custom" else None),
                             gradient_angle=getattr(self, "gradient_angle", 0.0),
                             cover=getattr(self, "cover", None))
            json_path = EXPORT_JSON
            fps = float(proj.get("fps") or 30.0)
            f0 = int(round(self.start_sec * fps)) if self.start_sec else 0
            f1 = int(round(self.end_sec * fps)) if self.end_sec else int(proj["frames"])
            f0 = max(0, min(int(proj["frames"]) - 1, f0))
            f1 = max(f0 + 1, min(int(proj["frames"]), f1))
            total = f1 - f0
            last_err = ""
            for idx, target in enumerate(candidates[:3]):
                # 日志一律写系统临时目录：目标目录可能不可写（非管理员/只读位置）
                log_path = os.path.join(TEMP_DIR, os.path.basename(target) + ".log")
                lines = []
                try:
                    proj["out"] = target
                    pb.write(proj, json_path)
                except RuntimeError as e:
                    self.fail.emit(str(e))
                    return
                self.log.emit("project.json → " + json_path)
                self.log.emit("core → " + CORE)
                with open(log_path, "w", encoding="utf-8") as lf:
                    lf.write(f"audio: {self.audio}\nout: {target}\nproject: {json_path}\n\n")
                    cmd = [CORE, "render", "--project", json_path, "--format", self.fmt]
                    if f0 > 0:
                        cmd += ["--start", str(f0)]
                    if f1 < int(proj["frames"]):
                        cmd += ["--end", str(f1)]
                    if self.fmt == "mp4":
                        cmd += ["--codec", self.codec, "--crf", str(self.crf), "--preset", self.preset]
                    p = subprocess.Popen(
                        cmd,
                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                        bufsize=1,
                    )
                    self._proc = p
                    for line in p.stdout:
                        if self._cancel:
                            p.terminate()
                            break
                        line = line.rstrip("\n")
                        lf.write(line + "\n")
                        if line.startswith("FRAME "):
                            parts = line.split()
                            if len(parts) >= 3:
                                self.progress.emit(int(parts[1]), total)
                        else:
                            lines.append(line.strip())
                            self.log.emit(line.strip())
                    code = p.wait()
                    self._proc = None
                    lf.write(f"\nexit code: {code}\n")
                    if self._cancel:
                        try:
                            if os.path.exists(target) and os.path.getsize(target) == 0:
                                os.remove(target)
                        except OSError:
                            pass
                        self.log.emit(I18N.t("已取消导出"))
                        self.fail.emit(I18N.t("已取消导出"))
                        return
                if code == 0:
                    self.done.emit(target)
                    return
                last_err = (I18N.t2(f"core 退出码 {code}", f"core exited with {code}") + chr(10) + I18N.t("最后几行：") + tail_of(lines)
                            + chr(10) + I18N.t("完整日志：") + log_path)
                retryable = ("Permission denied" in last_err or "Error opening output" in last_err
                             or "being used by another process" in last_err)
                if retryable and idx + 1 < len(candidates):
                    self.log.emit(I18N.t("写入被拒绝，换名重试：") + os.path.basename(candidates[idx + 1]))
                    continue
                break
            self.fail.emit(last_err or I18N.t("导出失败"))
        except Exception as e:  # noqa: BLE001
            import traceback
            self.log.emit(traceback.format_exc())
            self.fail.emit(f"{type(e).__name__}: {e}")


class WaveWidget(QWidget):
    seeked = Signal(float)

    def __init__(self):
        super().__init__()
        self.a = None
        self.t = 0.0
        self.setMinimumHeight(110)
        self._bg = None          # 静态层（拍网格 + 波形）缓存成 pixmap
        self._bg_key = None
        self._beat_xs = []       # 预计算的小节/拍像素位置
        self._env_max = 1.0

    def set_data(self, a, t):
        if a is not self.a:
            self._rebuild_beat_xs(a)
            self._bg = None
        self.a = a
        self.t = t
        self.update()

    def _rebuild_beat_xs(self, a):
        self._beat_xs = []
        env = getattr(a, "env", None) if a is not None else None
        if env is None or len(env) == 0:
            return
        w = self.width()
        env = a.env
        self._env_max = max(1e-9, max(env))
        k = a.beat_at(0.0) - 1
        beat_px = w / max(1e-6, a.duration / (60.0 / a.bpm))
        while True:
            t = a.beat_time(k)
            if t > a.duration:
                break
            if t >= 0:
                self._beat_xs.append((t / a.duration * w, k, beat_px))
            k += 1

    def _build_bg(self, w, h):
        pm = QPixmap(w, h)
        pm.fill(QColor(0x14, 0x14, 0x1a))
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing, False)
        a = self.a
        for x, k, beat_px in self._beat_xs:
            if k % 4 == 0:
                p.setPen(QPen(QColor(0xe0, 0x3c, 0x31, 210), 2))
            elif beat_px > 9.0:
                p.setPen(QPen(QColor(0xe0, 0x3c, 0x31, 70), 1))
            else:
                continue
            p.drawLine(int(x), 0, int(x), h)
        env = a.env
        n = len(env)
        p.setPen(QPen(QColor(0xe9, 0xe4, 0xd8, 205), 1))
        for x in range(w):
            i0 = int(n * x / w)
            i1 = max(i0 + 1, int(n * (x + 1) / w))
            v = max(env[i0:i1]) / self._env_max
            hh = v * h * 0.45
            p.drawLine(x, int(h / 2 - hh), x, int(h / 2 + hh))
        p.end()
        return pm

    def resizeEvent(self, e):
        self._bg = None
        self._rebuild_beat_xs(self.a)
        super().resizeEvent(e)

    def paintEvent(self, _):
        p = QPainter(self)
        w, h = self.width(), self.height()
        env0 = getattr(self.a, "env", None) if self.a is not None else None
        if env0 is None or len(env0) == 0:
            p.fillRect(0, 0, w, h, QColor(0x14, 0x14, 0x1a))
            p.setPen(QColor(0x6f, 0x6a, 0x60))
            p.drawText(10, h // 2, I18N.t("打开音频后显示波形"))
            return
        key = (w, h, id(self.a))
        if self._bg is None or self._bg_key != key:
            self._bg = self._build_bg(w, h)
            self._bg_key = key
        p.drawPixmap(0, 0, self._bg)
        a = self.a
        x = self.t / a.duration * w
        p.setPen(QPen(QColor(0xf2, 0xb7, 0x05), 2))
        p.drawLine(int(x), 0, int(x), h)

    def mousePressEvent(self, e):
        if self.a and self.a.duration > 0:
            self.seeked.emit(max(0.0, min(self.a.duration, e.position().x() / self.width() * self.a.duration)))


class FrameWorker(QThread):
    ready = Signal(int, object)

    def __init__(self, project, frame):
        super().__init__()
        self.project = project
        self.frame = frame

    def run(self):
        import subprocess, tempfile
        fd, tmp = tempfile.mkstemp(suffix=".png")
        os.close(fd)
        try:
            subprocess.run(
                [CORE, "render", "--project", self.project,
                 "--frame", str(self.frame), "--png", tmp, "--scale", "2"],
                capture_output=True, timeout=20,
            )
            img = QImage(tmp)
            if not img.isNull():
                self.ready.emit(self.frame, img.copy())
        except Exception:
            pass
        finally:
            try:
                os.remove(tmp)
            except OSError:
                pass


class PreviewWidget(QWidget):
    """预览由 Rust 核心渲染：常驻 serve 进程 + 原始像素直传，省掉"每帧起进程 + PNG 编解码"。"""

    failed = Signal(str)  # 核心缺失/启动失败时，把原因交给主窗状态栏

    def __init__(self):
        super().__init__()
        self.last_error = ""
        self._fail_streak = 0
        self._wd = QTimer(self)
        self._wd.setSingleShot(True)
        self._wd.timeout.connect(self._on_proc_timeout)
        self.project = None
        self.cache = OrderedDict()  # LRU，上限见 PREVIEW_CACHE
        self.last_img = None
        self.pending = None
        self._proc = None
        self._buf = b""
        self._busy = None
        self.quality = PREVIEW_SCALE
        self.setMinimumHeight(200)

    # ---------- 常驻进程 ----------
    def _start_proc(self):
        self._stop_proc()
        if not self.project:
            return False
        if not os.path.exists(CORE):
            self.last_error = I18N.t("找不到渲染核心：%s") % CORE
            self.failed.emit(self.last_error)
            self.update()
            return False
        try:
            p = QProcess(self)
            p.setProgram(CORE)
            p.setArguments(["serve", "--project", self.project,
                            "--render-scale", str(self.quality)])
            p.setProcessChannelMode(QProcess.SeparateChannels)
            p.readyReadStandardOutput.connect(self._on_read)
            p.errorOccurred.connect(self._on_proc_error)
            p.finished.connect(self._on_proc_finished)
            p.start()
            if not p.waitForStarted(4000):
                self.last_error = I18N.t("预览核心启动失败（%s）") % CORE
                self.failed.emit(self.last_error)
                self.update()
                return False
            self._proc = p
            self._buf = b""
            # 看门狗只在「已发请求、等回应」时计时；暂停时不发帧，不能算无响应
            self._wd.stop()
            return True
        except Exception:
            return False

    def _stop_proc(self):
        try:
            self._wd.stop()
        except Exception:
            pass
        proc, self._proc = self._proc, None
        if proc is not None:
            try:
                proc.write(b"quit\n")
                proc.waitForFinished(200)
            except Exception:
                pass
            try:
                proc.kill()
            except Exception:
                pass
            proc.deleteLater()
        self._busy = None
        self._buf = b""

    def _on_proc_timeout(self):
        self.last_error = I18N.t("预览核心 8 秒无响应（%s）") % CORE
        self.failed.emit(self.last_error)
        self.pending = None
        self._stop_proc()
        self.update()

    def _on_proc_error(self, _err):
        self._stop_proc()
        if self.pending is not None:
            self._pump()

    def _on_proc_finished(self, *_):
        # 进程正常退出或被外部杀掉：清掉句柄，若有排队帧就重启；
        # 连续多次起来就死说明核心不可用（被拦/版本不对），别无限重试
        busy = self._busy
        self._stop_proc()
        if self.pending is None and busy is not None:
            self.pending = busy  # 这一帧还没回来，进程就没了：重试/记失败
        self._fail_streak = getattr(self, "_fail_streak", 0) + 1
        if self._fail_streak >= 3:
            self._fail_streak = 0
            self.pending = None
            self.last_error = I18N.t("预览核心连续 3 次启动后立即退出（%s）") % CORE
            self.failed.emit(self.last_error)
            self.update()
            return
        if self.pending is not None:
            self._pump()

        # ---------- 对外 ----------
    def set_quality(self, full, at_t=None):
        q = 1.0 if full else PREVIEW_SCALE
        if abs(q - self.quality) < 1e-6:
            return
        self.quality = q
        snap = self.pending if self.pending is not None else self._busy
        self._stop_proc()
        self.cache.clear()
        self.last_img = None
        self.pending = None
        if self.project:
            if at_t is not None:
                self.request(at_t)
            else:
                self.request((snap or 0) / 30.0)

    def set_project(self, project, start_t=0.0):
        self._stop_proc()
        self.project = project
        self.cache.clear()
        self.last_img = None
        self.pending = None
        self.request(start_t or 0.0)

    def request(self, t):
        if not self.project:
            return
        f = int(round(t * 30))
        if f in self.cache:
            self.last_img = self.cache[f]
            self.cache.move_to_end(f)
            self.pending = None
            self.update()
            return
        self.pending = f
        if self._busy is None:
            self._pump()

    def is_busy(self):
        return self._busy is not None

    # ---------- 内部 ----------
    def _pump(self):
        if self.pending is None:
            return
        f, self.pending = self.pending, None
        if self._proc is None and not self._start_proc():
            self._busy = None
            return
        self._busy = f
        self._proc.write(("%d\n" % f).encode())
        self._wd.start(8000)

    def _on_read(self):
        if self._proc is None:
            return
        self._buf += bytes(self._proc.readAllStandardOutput())
        while True:
            nl = self._buf.find(b"\n")
            if nl < 0:
                return
            head = self._buf[:nl].decode("ascii", "ignore").split()
            try:
                w, h = int(head[0]), int(head[1])
            except (IndexError, ValueError):
                self._buf = self._buf[nl + 1:]
                continue
            need = w * h * 4
            if len(self._buf) < nl + 1 + need:
                return
            data = self._buf[nl + 1: nl + 1 + need]
            self._buf = self._buf[nl + 1 + need:]
            img = QImage(data, w, h, w * 4, QImage.Format_RGBA8888).copy()
            self._fail_streak = 0
            self.last_error = ""
            self._wd.stop()
            f, self._busy = self._busy, None
            if f is not None:
                self.cache[f] = QPixmap.fromImage(img)
                while len(self.cache) > PREVIEW_CACHE:
                    self.cache.popitem(last=False)
                self.last_img = self.cache[f]
                self.update()
            if self.pending is not None:
                self._pump()

    def paintEvent(self, _):
        p = QPainter(self)
        p.fillRect(0, 0, self.width(), self.height(), QColor(24, 24, 24))
        if self.last_img is None:
            p.setPen(QColor(150, 150, 150))
            if self.last_error:
                BS = chr(92)
                msg = (I18N.t("预览不可用") + BS + "n" + self.last_error + BS + "n" + BS + "n" +
                       I18N.t("可把 beatsync-core.exe 放到程序目录，或设环境变量 BEATSYNC_CORE"))
                p.drawText(self.rect(), Qt.AlignCenter, msg)
            else:
                p.drawText(self.rect(), Qt.AlignCenter, I18N.t("渲染中…") if self.project else I18N.t("打开音频后显示预览"))
            return
        img = self.last_img
        w, h = self.width(), self.height()
        k = min(w / img.width(), h / img.height())
        dw, dh = int(img.width() * k), int(img.height() * k)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        p.drawPixmap((w - dw) // 2, (h - dh) // 2, dw, dh, img)




LAYER_ITEMS = [
    ("labels", I18N.t("四角小字")),
    ("corners", I18N.t("四角标 L")),
    ("crosses", I18N.t("四角十字")),
    ("spectrum", I18N.t("环形频谱")),
    ("bg", I18N.t("背景变体")),
    ("cover", I18N.t("封面")),
    ("shapes", I18N.t("常驻几何")),
    ("toss", I18N.t("抛掷几何")),
    ("rays", I18N.t("小节放射线")),
    ("grain", I18N.t("颗粒噪点")),
    ("lyrics", I18N.t("歌词")),
    ("zh", I18N.t("中文翻译条")),
    ("intro", I18N.t("片头开场")),
    ("endfade", I18N.t("片尾压黑")),
    ("hatch", I18N.t("斜纹底纹")),
    ("vignette", I18N.t("暗角")),
    ("scanlines", I18N.t("扫描线")),
    ("halftone_wash", I18N.t("网点叠加")),
    ("impact", I18N.t("拍点冲击环")),
    ("beatflash", I18N.t("拍点闪白")),
    ("sweep", I18N.t("扫光")),
    ("letterbox", I18N.t("上下遮幅")),
    ("ghost", I18N.t("抛掷拖影")),
    ("particles", I18N.t("拍点爆点")),
    ("waveform", I18N.t("底部波形")),
    ("dust", I18N.t("漂浮尘埃")),
    ("shake", I18N.t("镜头抖动")),
    ("rgb_split", I18N.t("色差")),
    ("glitch", I18N.t("故障切片")),
    ("zoom_punch", I18N.t("拍点缩放")),
    ("bokeh", I18N.t("光斑")),
    ("tracking", I18N.t("磁带条纹")),
    ("rain", I18N.t("雨丝")),
]

LAYERS_DEFAULT = {k: True for k, _ in LAYER_ITEMS}
LAYERS_DEFAULT["scanlines"] = False
LAYERS_DEFAULT["halftone_wash"] = False
LAYERS_DEFAULT["letterbox"] = False
for _k in ("ghost", "particles", "waveform", "dust", "shake", "rgb_split", "glitch", "zoom_punch",
           "bokeh", "tracking", "rain"):
    LAYERS_DEFAULT[_k] = False

# 版式（结构不同）与配色（色板不同）分两栏，避免「只换色也当风格」
STYLE_ITEMS = [
    ("bauhaus", I18N.t("包豪斯")),
    ("vhs", I18N.t("录像带")),
    ("hud", "HUD"),
    ("zine", I18N.t("拼贴")),
    ("minimal", I18N.t("极简")),
    ("swiss", I18N.t("瑞士网格")),
    ("editorial", I18N.t("杂志排版")),
    ("brutal", I18N.t("粗野大字")),
]
PALETTE_ITEMS = [
    ("", I18N.t("随风格")),
    ("classic", I18N.t("经典")),
    ("neon", I18N.t("霓虹")),
    ("acid", I18N.t("酸性")),
    ("mono", I18N.t("黑白")),
    ("tape", I18N.t("磁带")),
    ("sunset", I18N.t("日落")),
    ("forest", I18N.t("森林")),
    ("ice", I18N.t("冰蓝")),
    ("candy", I18N.t("糖果")),
    ("custom", I18N.t("自定义…")),
]
# 可调数值参数：(分组, [(key, 名称, 最小, 最大, 步长, 小数位)])
PARAM_ITEMS = [
    (I18N.t("四角 L"), [
        ("corner_len", I18N.t("长度"), 40, 240, 4, 0),
        ("corner_thick", I18N.t("粗细"), 2, 30, 1, 0),
        ("corner_pulse", I18N.t("脉冲"), 0, 2, 0.05, 2),
    ]),
    (I18N.t("四角小字"), [
        ("label_size", I18N.t("字号"), 12, 56, 1, 0),
        ("label_inset", I18N.t("内缩"), 40, 260, 4, 0),
    ]),
    (I18N.t("环形频谱"), [
        ("spec_radius", I18N.t("半径"), 120, 420, 4, 0),
        ("spec_len", I18N.t("条长"), 20, 320, 4, 0),
        ("spec_width", I18N.t("条宽×"), 0.4, 3.0, 0.1, 2),
        ("spec_alpha", I18N.t("透明度×"), 0, 2, 0.05, 2),
    ]),
    (I18N.t("歌词 / 中文条"), [
        ("lyric_scale", I18N.t("歌词缩放"), 0.6, 1.8, 0.05, 2),
        ("lyric_hold", I18N.t("单句最多显示(s)"), 0.5, 20, 0.5, 1),
        ("lyric_karaoke", I18N.t("逐字高亮"), 0, 1, 1, 0),
        ("layout_guard", I18N.t("布局防遮挡"), 0, 1, 1, 0),
        ("lyric_by_word", I18N.t("逐词高亮"), 0, 1, 1, 0),
    ]),
    (I18N.t("常驻几何 / 抛掷"), [
        ("shape_scale", I18N.t("几何缩放×"), 0.2, 1.6, 0.05, 2),
        ("toss_size", I18N.t("抛掷大小×"), 0.4, 3.0, 0.1, 2),
        ("toss_adaptive", I18N.t("跟随鼓点密度"), 0, 1, 1, 0),
    ]),
    (I18N.t("放射线 / 颗粒"), [
        ("ray_count", I18N.t("射线数量"), 8, 180, 4, 0),
        ("ray_alpha", I18N.t("射线透明度×"), 0, 2, 0.05, 2),
        ("grain_strength", I18N.t("颗粒强度"), 0, 3, 0.1, 2),
    ]),
    (I18N.t("斜纹底纹"), [
        ("hatch_gap", I18N.t("间距"), 8, 120, 2, 0),
        ("hatch_alpha", I18N.t("透明度"), 0, 0.3, 0.005, 3),
    ]),
    (I18N.t("暗角"), [
        ("vignette_strength", I18N.t("强度"), 0, 0.10, 0.005, 3),
        ("vignette_depth", I18N.t("深度"), 60, 600, 20, 0),
    ]),
    (I18N.t("扫描线"), [
        ("scan_gap", I18N.t("间距"), 2, 12, 1, 0),
        ("scan_alpha", I18N.t("透明度"), 0, 0.30, 0.005, 3),
    ]),
    (I18N.t("拖影 / 爆点"), [
        ("ghost_alpha", I18N.t("拖影透明度"), 0.02, 0.60, 0.01, 2),
        ("ghost_adaptive", I18N.t("跟随鼓点触发"), 0, 1, 1, 0),
        ("particle_count", I18N.t("爆点数量"), 2, 60, 1, 0),
        ("particle_size", I18N.t("爆点大小"), 4, 30, 1, 0),
        ("particles_adaptive", I18N.t("跟随鼓点触发"), 0, 1, 1, 0),
    ]),
    (I18N.t("波形 / 尘埃"), [
        ("wave_h", I18N.t("波形高度"), 20, 260, 4, 0),
        ("dust_count", I18N.t("尘埃数量"), 4, 120, 2, 0),
    ]),
    (I18N.t("故障 / 抖动 / 缩放 / 色差"), [
        ("glitch_bands", I18N.t("故障条数"), 2, 20, 1, 0),
        ("glitch_amount", I18N.t("故障位移"), 4, 80, 2, 0),
        ("glitch_rate", I18N.t("故障概率"), 0.10, 1.00, 0.05, 2),
        ("glitch_adaptive", I18N.t("跟随鼓点触发"), 0, 1, 1, 0),
        ("shake_strength", I18N.t("抖动幅度"), 0, 40, 1, 0),
        ("shake_adaptive", I18N.t("跟随鼓点触发"), 0, 1, 1, 0),
        ("zoom_amount", I18N.t("缩放冲击"), 0, 0.08, 0.002, 3),
        ("zoom_adaptive", I18N.t("跟随鼓点触发"), 0, 1, 1, 0),
        ("rgb_px", I18N.t("色差像素"), 0, 20, 1, 0),
        ("rgb_strength", I18N.t("色差强度"), 0, 1.0, 0.05, 2),
        ("rgb_adaptive", I18N.t("跟随鼓点触发"), 0, 1, 1, 0),
    ]),
    (I18N.t("网点叠加"), [
        ("wash_gap", I18N.t("间距"), 10, 80, 2, 0),
        ("wash_alpha", I18N.t("透明度"), 0, 0.5, 0.01, 2),
    ]),
    (I18N.t("拍点冲击环"), [
        ("impact_radius", I18N.t("最大半径"), 200, 1600, 40, 0),
        ("impact_strength", I18N.t("强度"), 0, 1.0, 0.05, 2),
    ]),
    (I18N.t("拍点闪白"), [
        ("beatflash_strength", I18N.t("强度"), 0, 0.5, 0.01, 2),
    ]),
    (I18N.t("扫光"), [
        ("sweep_width", I18N.t("带宽×"), 0.05, 0.6, 0.02, 2),
        ("sweep_alpha", I18N.t("透明度"), 0, 0.3, 0.005, 3),
    ]),
    (I18N.t("上下遮幅"), [
        ("letterbox_h", I18N.t("高度×"), 0, 0.15, 0.005, 3),
    ]),
    (I18N.t("封面"), [
        ("cover_scale", I18N.t("大小×"), 0.2, 1.6, 0.02, 2),
        ("cover_alpha", I18N.t("透明度"), 0.05, 1.0, 0.05, 2),
        ("cover_x", I18N.t("水平偏移"), -0.5, 0.5, 0.01, 2),
        ("cover_y", I18N.t("垂直偏移"), -0.5, 0.5, 0.01, 2),
    ]),
    (I18N.t("光斑"), [
        ("bokeh_count", I18N.t("数量"), 1, 48, 1, 0),
        ("bokeh_alpha", I18N.t("强度"), 0, 3, 0.1, 2),
    ]),
    (I18N.t("磁带条纹"), [
        ("tracking_alpha", I18N.t("强度"), 0, 3, 0.1, 2),
    ]),
    (I18N.t("雨丝"), [
        ("rain_count", I18N.t("数量"), 4, 160, 4, 0),
        ("rain_speed", I18N.t("速度×"), 0.1, 4, 0.1, 2),
    ]),
]

# 每个图层各自的可调参数（左侧点哪个图层，右侧就只显示它自己的）
_PARAM_BY_KEY = {}
for _g, _items in PARAM_ITEMS:
    for _k, _n, _lo, _hi, _st, _dc in _items:
        _PARAM_BY_KEY[_k] = (_n, _lo, _hi, _st, _dc)


def _pp(*keys):
    return [(k,) + _PARAM_BY_KEY[k] for k in keys]


LAYER_PARAMS = {
    "labels": _pp("label_size", "label_inset"),
    "corners": _pp("corner_len", "corner_thick", "corner_pulse"),
    "crosses": [],
    "spectrum": _pp("spec_radius", "spec_len", "spec_width", "spec_alpha"),
    "bg": [],
    "cover": _pp("cover_scale", "cover_alpha", "cover_x", "cover_y"),
    "shapes": _pp("shape_scale"),
    "toss": _pp("toss_size", "toss_adaptive"),
    "rays": _pp("ray_count", "ray_alpha"),
    "grain": _pp("grain_strength"),
    "lyrics": _pp("lyric_scale", "lyric_hold", "lyric_karaoke", "lyric_by_word", "layout_guard"),
    "zh": _pp("lyric_scale", "lyric_hold", "lyric_karaoke", "lyric_by_word", "layout_guard"),
    "intro": [],
    "endfade": [],
    "hatch": _pp("hatch_gap", "hatch_alpha"),
    "vignette": _pp("vignette_strength", "vignette_depth"),
    "scanlines": _pp("scan_gap", "scan_alpha"),
    "halftone_wash": _pp("wash_gap", "wash_alpha"),
    "impact": _pp("impact_radius", "impact_strength"),
    "beatflash": _pp("beatflash_strength"),
    "sweep": _pp("sweep_width", "sweep_alpha"),
    "letterbox": _pp("letterbox_h"),
    "ghost": _pp("ghost_alpha", "ghost_adaptive"),
    "particles": _pp("particle_count", "particle_size", "particles_adaptive"),
    "waveform": _pp("wave_h"),
    "dust": _pp("dust_count"),
    "shake": _pp("shake_strength", "shake_adaptive"),
    "rgb_split": _pp("rgb_px", "rgb_strength", "rgb_adaptive"),
    "glitch": _pp("glitch_bands", "glitch_amount", "glitch_rate", "glitch_adaptive"),
    "zoom_punch": _pp("zoom_amount", "zoom_adaptive"),
    "bokeh": _pp("bokeh_count", "bokeh_alpha"),
    "tracking": _pp("tracking_alpha"),
    "rain": _pp("rain_count", "rain_speed"),
}

_STATE_DIR = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "beatsync")
try:
    os.makedirs(_STATE_DIR, exist_ok=True)
except OSError:
    _STATE_DIR = tempfile.gettempdir()
UI_STATE = os.path.join(_STATE_DIR, "ui-state.json")
COVERS_DIR = os.path.join(_STATE_DIR, "covers")


def cover_ref(cover_path):
    """封面 → Rust 可读的预乘 RGBA 缓存（按 路径+修改时间 缓存）。"""
    if not cover_path or not os.path.exists(cover_path):
        return None
    try:
        import hashlib

        key = hashlib.sha1(
            (os.path.abspath(cover_path) + "|v2|" + str(os.path.getmtime(cover_path))).encode("utf-8")
        ).hexdigest()[:16]
        out = os.path.join(COVERS_DIR, key + ".rgba")
        meta = out + ".json"
        if os.path.exists(out) and os.path.exists(meta):
            with open(meta, "r", encoding="utf-8") as f:
                d = json.load(f)
            return {"path": out, "w": int(d["w"]), "h": int(d["h"])}
        w, h = covpal.cover_rgba(cover_path, out)
        with open(meta, "w", encoding="utf-8") as f:
            json.dump({"w": w, "h": h}, f)
        return {"path": out, "w": w, "h": h}
    except Exception:  # noqa: BLE001
        return None
DEFAULT_CUSTOM_COLORS = ["#F1E9DA", "#111111", "#E03C31", "#F2B705"]


class LayersDialog(QDialog):
    """画面图层：左侧列表开关+选中，右侧只显示所选图层的参数。"""

    changed = Signal(str, bool)
    param_changed = Signal(str, float)
    bulk_changed = Signal(dict)

    def __init__(self, layers: dict, params: dict, parent=None, confirm=False):
        super().__init__(parent)
        self.setWindowTitle(I18N.t("画面图层与参数"))
        self.setModal(False)
        self.resize(760, 620)
        self.params = params
        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 14, 16, 14)
        outer.setSpacing(10)

        tip = QLabel(I18N.t("勾选框控制该图层是否出现；点一下左边的图层，右边只显示它自己的参数。改动会立刻刷新预览，导出同样生效。"))
        tip.setObjectName("Caption")
        tip.setWordWrap(True)
        outer.addWidget(tip)

        body = QHBoxLayout()
        body.setSpacing(18)

        # 左：图层列表（勾选 = 显示，选中 = 看参数）
        left = QVBoxLayout()
        left.setSpacing(8)
        cap_l = QLabel(I18N.t("图层"))
        cap_l.setObjectName("SectionTitle")
        left.addWidget(cap_l)
        self.list = QListWidget()
        self.list.setObjectName("LayerList")
        self.list.setFixedWidth(220)
        for key, name in LAYER_ITEMS:
            it = QListWidgetItem(name)
            it.setData(Qt.UserRole, key)
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked if layers.get(key, True) else Qt.Unchecked)
            self.list.addItem(it)
        self.list.itemChanged.connect(self._on_item_changed)
        self.list.currentItemChanged.connect(lambda *_: self._rebuild_params())
        left.addWidget(self.list, 1)
        body.addLayout(left, 0)

        # 右：所选图层的参数
        right = QVBoxLayout()
        right.setSpacing(8)
        self.cap_r = QLabel(I18N.t("参数"))
        self.cap_r.setObjectName("SectionTitle")
        right.addWidget(self.cap_r)
        rscroll = QScrollArea()
        rscroll.setWidgetResizable(True)
        rscroll.setFrameShape(QFrame.NoFrame)
        self.rw = QWidget()
        self.rv = QVBoxLayout(self.rw)
        self.rv.setContentsMargins(0, 0, 6, 0)
        self.rv.setSpacing(6)
        rscroll.setWidget(self.rw)
        right.addWidget(rscroll, 1)
        body.addLayout(right, 1)
        outer.addLayout(body)

        row2 = QHBoxLayout()
        b_all = QPushButton(I18N.t("全开"))
        b_all.clicked.connect(lambda: self._set_all(True))
        b_none = QPushButton(I18N.t("全关"))
        b_none.clicked.connect(lambda: self._set_all(False))
        row2.addWidget(b_all)
        row2.addWidget(b_none)
        row2.addStretch(1)
        if confirm:
            b_ok = QPushButton(I18N.t("确定"))
            b_ok.setObjectName("Primary")
            b_ok.clicked.connect(self.accept)
            row2.addWidget(b_ok)
        b_close = QPushButton(I18N.t("关闭"))
        b_close.clicked.connect(self.close)
        row2.addWidget(b_close)
        outer.addLayout(row2)

        self.list.setCurrentRow(0)

    # ---------- 左侧勾选 ----------
    def _on_item_changed(self, item):
        key = item.data(Qt.UserRole)
        self.changed.emit(key, item.checkState() == Qt.Checked)
        if item is self.list.currentItem():
            self._rebuild_params()

    def _set_all(self, v):
        self.list.blockSignals(True)
        for i in range(self.list.count()):
            self.list.item(i).setCheckState(Qt.Checked if v else Qt.Unchecked)
        self.list.blockSignals(False)
        self.bulk_changed.emit({key: v for key, _ in LAYER_ITEMS})
        self._rebuild_params()

    # ---------- 右侧参数 ----------
    def _clear_params(self):
        while self.rv.count():
            it = self.rv.takeAt(0)
            w = it.widget()
            if w is not None:
                w.deleteLater()
            else:
                lay = it.layout()
                if lay is not None:
                    while lay.count():
                        sub = lay.takeAt(0)
                        sw = sub.widget()
                        if sw is not None:
                            sw.deleteLater()

    def _rebuild_params(self):
        self._clear_params()
        item = self.list.currentItem()
        if item is None:
            return
        key = item.data(Qt.UserRole)
        name = item.text()
        enabled = item.checkState() == Qt.Checked
        self.cap_r.setText(I18N.t("参数 · ") + name)
        self.rv.addWidget(self._hint(
            I18N.t("图层已关闭，打开后才能看到效果。") if not enabled else I18N.t("勾掉左边即从渲染里移除。")))
        specs = LAYER_PARAMS.get(key, [])
        if not specs:
            self.rv.addWidget(self._hint(
                I18N.t("这个图层没有可调参数，只有开关。")))
            self.rv.addStretch(1)
            return

        form = QFormLayout()
        form.setContentsMargins(0, 6, 0, 0)
        form.setHorizontalSpacing(14)
        form.setVerticalSpacing(8)
        form.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
        for pk, pname, lo, hi, step, dec in specs:
            if lo == 0 and hi == 1 and step == 1 and dec == 0:
                # 0/1 参数（跟随鼓点触发等）用勾选框，比 0.00 输入框直观
                box = QCheckBox()
                box.setChecked(float(self.params.get(pk, lo)) >= 0.5)
                box.toggled.connect(
                    lambda checked, k=pk: self.param_changed.emit(k, 1.0 if checked else 0.0))
                form.addRow(pname, box)
                continue
            box = QDoubleSpinBox()
            box.setRange(float(lo), float(hi))
            box.setSingleStep(float(step))
            box.setDecimals(int(dec))
            box.setFixedWidth(110)
            box.setValue(float(self.params.get(pk, lo)))
            box.valueChanged.connect(lambda v, k=pk: self.param_changed.emit(k, float(v)))
            form.addRow(pname, box)
        self.rv.addLayout(form)
        self.rv.addStretch(1)

    @staticmethod
    def _hint(text):
        lab = QLabel(text)
        lab.setObjectName("Caption")
        lab.setWordWrap(True)
        return lab


class BeatDialog(QDialog):
    """换歌时 BPM 可能是半速/倍速档，相位也可能被反拍带偏：这里手动校正。"""

    def __init__(self, bpm, scale, nudge, parent=None):
        super().__init__(parent)
        self.setWindowTitle(I18N.t("节拍校正"))
        self.resize(440, 250)
        self.bpm = float(bpm)
        self.scale = float(scale or 1.0)
        self.nudge = float(nudge or 0.0)

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)

        row = QHBoxLayout()
        row.addWidget(QLabel(I18N.t("BPM 倍速")))
        self.cb = QComboBox()
        for label, val in ((I18N.t("×0.5（拍距变两倍）"), 0.5), (I18N.t("×1（原速）"), 1.0), (I18N.t("×2（拍距减半）"), 2.0)):
            self.cb.addItem(label, val)
        idx = {0.5: 0, 1.0: 1, 2.0: 2}.get(round(self.scale, 3), 1)
        self.cb.setCurrentIndex(idx)
        self.cb.currentIndexChanged.connect(self._sync)
        row.addWidget(self.cb, 1)
        root.addLayout(row)

        self.lbl = QLabel("")
        self.lbl.setObjectName("Status")
        root.addWidget(self.lbl)

        row2 = QHBoxLayout()
        row2.addWidget(QLabel(I18N.t("相位微调")))
        self.sp = QDoubleSpinBox()
        self.sp.setRange(-0.5, 0.5)
        self.sp.setSingleStep(0.005)
        self.sp.setDecimals(3)
        self.sp.setValue(self.nudge)
        self.sp.setSuffix(" s")
        self.sp.valueChanged.connect(self._sync)
        row2.addWidget(self.sp, 1)
        root.addLayout(row2)

        hint = QLabel(I18N.t("倍速影响拍网格与歌词落点；相位是整体平移。改完点应用，预览会立刻刷新。"))
        hint.setWordWrap(True)
        hint.setObjectName("Status")
        root.addWidget(hint)
        root.addStretch(1)

        row3 = QHBoxLayout()
        row3.addStretch(1)
        b_cancel = QPushButton(I18N.t("取消"))
        b_cancel.clicked.connect(self.reject)
        b_ok = QPushButton(I18N.t("应用"))
        b_ok.setObjectName("Primary")
        b_ok.clicked.connect(self._apply)
        row3.addWidget(b_cancel)
        row3.addWidget(b_ok)
        root.addLayout(row3)
        self._sync()

    def _sync(self):
        self.lbl.setText(I18N.t("实际 BPM ≈ %.2f · 相位 %+.3fs") % (self.bpm * self.cb.currentData(), self.sp.value()))

    def _apply(self):
        self.scale = float(self.cb.currentData())
        self.nudge = float(self.sp.value())
        self.accept()


class ElidedLabel(QLabel):
    """按宽度中间省略的单行标签（QLabel 本身只会硬裁）。"""
    def __init__(self, text="", parent=None):
        super().__init__(parent)
        self._full = text
        self.setToolTip(text)
        self._apply()

    def setText(self, text):  # noqa: N802
        self._full = text or ""
        self.setToolTip(self._full)
        self._apply()

    def resizeEvent(self, e):  # noqa: N802
        super().resizeEvent(e)
        self._apply()

    def _apply(self):
        fm = self.fontMetrics()
        w = max(20, self.width() - 4)
        QLabel.setText(self, fm.elidedText(self._full, Qt.ElideMiddle, w))


class UpdateWorker(QThread):
    """查 GitHub 最新 release，避免阻塞 UI。"""
    done = Signal(dict)
    fail = Signal(str)

    def run(self):
        import urllib.request
        try:
            req = urllib.request.Request(
                "https://api.github.com/repos/disk-link/beatsync/releases/latest",
                headers={"User-Agent": "beatsync-update-check", "Accept": "application/vnd.github+json"})
            with urllib.request.urlopen(req, timeout=10) as r:
                info = json.loads(r.read().decode("utf-8"))
            self.done.emit(info or {})
        except Exception as e:  # noqa: BLE001
            self.fail.emit(str(e))


def _ver_tuple(text):
    out = []
    for part in str(text or "").lstrip("vV").split("."):
        num = ""
        for ch in part:
            if ch.isdigit():
                num += ch
            else:
                break
        out.append(int(num) if num else 0)
    while len(out) < 3:
        out.append(0)
    return tuple(out[:3])


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(I18N.t("beatsync · v%s（PySide6 + Rust 渲染核心）") % APP_VERSION)
        self.resize(1180, 860)
        self.audio_path = DEFAULT_AUDIO
        self.analysis = None
        self.analyze_thread = None
        self.export_thread = None
        self.playing = False
        self.layers = dict(LAYERS_DEFAULT)
        self.style = "bauhaus"
        self.palette = ""
        self.sections = []
        self.title = ""
        self.artist = ""
        self.album = ""
        self.year = ""
        self.cover_path = None
        self.custom_colors = list(DEFAULT_CUSTOM_COLORS)
        self.custom_gradient = []
        self.gradient_angle = 0.0
        self.auto_netease = True
        self._net_worker = None
        self._net_pending = False
        self._fetch_worker = None
        self._auto_flags = (False, False)  # 当前歌的 (内置歌词, 已有 sidecar)
        self.lyrics = None
        self.lyrics_path = None
        self._lyrics_audio = None
        self.params = dict(pb.PARAMS_DEFAULT)
        self.project_path = None
        self.bpm_scale = 1.0
        self.phase_nudge = 0.0
        self._pending_state = None
        self._export_queue = []
        self._exporting = False
        self._cancel_requested = False
        self._export_job = None
        self._last_out = ""
        self._param_timer = QTimer(self)
        self._param_timer.setSingleShot(True)
        self._param_timer.setInterval(160)
        self._param_timer.timeout.connect(self._write_preview)
        self._proj = None
        self.recent_projects = []
        self.setAcceptDrops(True)
        self._undo = []
        self._redo = []
        self._restoring = False
        self._undo_timer = QTimer(self)
        self._undo_timer.setInterval(1500)
        self._undo_timer.timeout.connect(self._auto_snapshot)
        self._undo_timer.start()
        self._load_ui_state()

        self.setStyleSheet(STYLE)
        for key, fn in (("Ctrl+O", self.open_project), ("Ctrl+S", self.save_project),
                        ("Ctrl+Shift+S", self.save_project_as),
                        ("Ctrl+Z", self.undo), ("Ctrl+Shift+Z", self.redo), ("Ctrl+Y", self.redo)):
            QShortcut(QKeySequence(key), self, activated=fn)
        root = QWidget()
        self.setCentralWidget(root)
        v = QVBoxLayout(root)
        v.setContentsMargins(20, 16, 20, 14)
        v.setSpacing(12)

        # ---- 顶栏：标题 / 文件名 / 操作 ----
        head = QHBoxLayout()
        head.setSpacing(10)
        title = QLabel("beatsync")
        title.setObjectName("Title")
        head.addWidget(title)
        badge = QLabel("v%s" % APP_VERSION)
        badge.setObjectName("Badge")
        head.addWidget(badge)
        head.addSpacing(10)
        self.lbl_path = ElidedLabel(os.path.basename(self.audio_path))
        self.lbl_path.setObjectName("Path")
        self.lbl_path.setMinimumWidth(0)
        self.lbl_path.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.lbl_path.setStyleSheet("font-size:14px;")
        head.addWidget(self.lbl_path, 1)
        self.btn_open = QPushButton(I18N.t("打开音频"))
        self.btn_open.clicked.connect(self.open_audio)
        head.addWidget(self.btn_open)
        self.btn_project = QPushButton(I18N.t("工程"))
        self.btn_project.setToolTip(I18N.t("打开 / 保存 .bsproj 工程（Ctrl+O / Ctrl+S）"))
        pmenu = QMenu(self.btn_project)
        pmenu.addAction(I18N.t("打开工程…\tCtrl+O"), self.open_project)
        pmenu.addAction(I18N.t("保存工程\tCtrl+S"), self.save_project)
        pmenu.addAction(I18N.t("工程另存为…\tCtrl+Shift+S"), self.save_project_as)
        pmenu.addSeparator()
        self.recent_menu = pmenu.addMenu(I18N.t("最近工程"))
        pmenu.addSeparator()
        pmenu.addAction(I18N.t("选择 ffmpeg…"), self.choose_ffmpeg)
        pmenu.addSeparator()
        self.btn_project.setMenu(pmenu)
        self._rebuild_recent_menu()
        head.addWidget(self.btn_project)
        self.btn_lyrics = QPushButton(I18N.t("歌词"))
        self.btn_lyrics.setToolTip(I18N.t("导入 .lrc / 纯文本歌词，自动按时间戳铺到画面上"))
        lmenu = QMenu(self.btn_lyrics)
        act_import = lmenu.addAction(I18N.t("导入歌词文件…"))
        act_import.triggered.connect(self.open_lyrics_file)
        act_builtin = lmenu.addAction(I18N.t("使用内置歌词"))
        act_builtin.triggered.connect(self.use_builtin_lyrics)
        act_edit = lmenu.addAction(I18N.t("编辑歌词…"))
        act_edit.triggered.connect(self.open_lyrics_editor)
        lmenu.addSeparator()
        act_net = lmenu.addAction(I18N.t("从网易云获取歌词…"))
        act_net.triggered.connect(self.open_netease_dialog)
        self.act_auto_net = lmenu.addAction(I18N.t("自动从网易云匹配歌词"))
        self.act_auto_net.setCheckable(True)
        self.act_auto_net.setChecked(self.auto_netease)
        self.act_auto_net.toggled.connect(self._set_auto_netease)
        self.btn_lyrics.setMenu(lmenu)
        head.addWidget(self.btn_lyrics)
        self.btn_layers = QPushButton(I18N.t("图层"))
        self.btn_layers.clicked.connect(self.open_layers)
        head.addWidget(self.btn_layers)
        self.cmb_style = QComboBox()
        for _key, _label in STYLE_ITEMS:
            self.cmb_style.addItem(_label, _key)
        self.cmb_style.setToolTip(I18N.t("版式风格"))
        self.cmb_style.setMaximumWidth(130)
        _keys = [k for k, _ in STYLE_ITEMS]
        self.cmb_style.setCurrentIndex(_keys.index(self.style) if self.style in _keys else 0)
        self.cmb_style.currentIndexChanged.connect(self._on_style_changed)
        head.addWidget(self.cmb_style)
        self.cmb_palette = QComboBox()
        for _key, _label in PALETTE_ITEMS:
            self.cmb_palette.addItem(_label, _key)
        self.cmb_palette.setToolTip(I18N.t("配色方案"))
        self.cmb_palette.setMaximumWidth(120)
        _pkeys = [k for k, _ in PALETTE_ITEMS]
        self.cmb_palette.setCurrentIndex(_pkeys.index(self.palette) if self.palette in _pkeys else 0)
        self.cmb_palette.currentIndexChanged.connect(self._on_palette_changed)
        head.addWidget(self.cmb_palette)
        self.cmb_lang = QComboBox()
        self.cmb_lang.addItem("中文", "zh")
        self.cmb_lang.addItem("English", "en")
        self.cmb_lang.setCurrentIndex(1 if I18N.is_en() else 0)
        self.cmb_lang.setToolTip(I18N.t("界面语言：切换后会重启应用"))
        self.cmb_lang.currentIndexChanged.connect(self._on_lang_changed)
        head.addWidget(self.cmb_lang)
        self.btn_presets = QPushButton(I18N.t("预设"))
        self.btn_presets.setMenu(self._build_preset_menu())
        head.addWidget(self.btn_presets)
        self.btn_sections = QPushButton(I18N.t("分段"))
        self.btn_sections.setToolTip(I18N.t("按段落切换版式/配色"))
        self.btn_sections.clicked.connect(self.open_sections)
        head.addWidget(self.btn_sections)
        self.btn_online = QPushButton(I18N.t("在线"))
        self.btn_online.setToolTip(I18N.t("从网络获取歌曲信息、封面与配色"))
        omenu = QMenu(self.btn_online)
        omenu.addAction(I18N.t("网易云：歌曲信息 + 封面…"), self.fetch_song_meta)
        omenu.addAction(I18N.t("从封面提取配色…"), self.palette_from_cover)
        omenu.addSeparator()
        omenu.addAction(I18N.t("网易云：获取歌词…"), self.open_netease_dialog)
        omenu.addSeparator()
        omenu.addAction(I18N.t("检查更新…"), self.check_update)
        self.btn_online.setMenu(omenu)
        head.addWidget(self.btn_online)
        self.btn_export = QPushButton(I18N.t("导出视频"))
        self.btn_export.setObjectName("Primary")
        self.btn_export.clicked.connect(self.export_video)
        head.addWidget(self.btn_export)
        v.addLayout(head)

        # ---- 元信息 chips ----
        meta = QHBoxLayout()
        meta.setSpacing(8)
        self.chip_bpm = self._chip("BPM —")
        self.chip_phase = self._chip(I18N.t("相位 —"))
        self.chip_dur = self._chip(I18N.t("时长 —"))
        self.chip_frames = self._chip(I18N.t("帧数 —"))
        for c in (self.chip_bpm, self.chip_phase, self.chip_dur, self.chip_frames):
            meta.addWidget(c)
        self.btn_beat = QPushButton(I18N.t("节拍…"))
        self.btn_beat.setToolTip(I18N.t("BPM 倍速校正 / 相位微调（换歌时 BPM 可能是半速或倍速档）"))
        self.btn_beat.clicked.connect(self.open_beat_dialog)
        meta.addWidget(self.btn_beat)
        meta.addStretch(1)
        v.addLayout(meta)

        # ---- 波形卡 ----
        wave_card = QFrame()
        wave_card.setObjectName("Card")
        wl = QVBoxLayout(wave_card)
        wl.setContentsMargins(12, 10, 12, 10)
        wl.setSpacing(6)
        wcap = QLabel(I18N.t("波形 · 拍网格"))
        wcap.setObjectName("Caption")
        wl.addWidget(wcap)
        self.wave = WaveWidget()
        self.wave.setFixedHeight(96)
        self.wave.seeked.connect(self.seek)
        wl.addWidget(self.wave)
        v.addWidget(wave_card)

        # ---- 预览卡 ----
        prev_card = QFrame()
        prev_card.setObjectName("Card")
        pl = QVBoxLayout(prev_card)
        pl.setContentsMargins(12, 10, 12, 12)
        pl.setSpacing(6)
        prow = QHBoxLayout()
        pcap = QLabel(I18N.t("预览 · Rust 核心直出"))
        pcap.setObjectName("Caption")
        prow.addWidget(pcap)
        prow.addStretch(1)
        self.btn_preview_full = QPushButton("1:1")
        self.btn_preview_full.setCheckable(True)
        self.btn_preview_full.setToolTip(I18N.t("预览按导出分辨率渲染：更慢，但与成片逐像素一致"))
        self.btn_preview_full.setFixedHeight(24)
        self.btn_preview_full.toggled.connect(self._on_preview_full)
        prow.addWidget(self.btn_preview_full)
        self.lbl_beat = QLabel("")
        self.lbl_beat.setObjectName("Caption")
        prow.addWidget(self.lbl_beat)
        pl.addLayout(prow)
        self.preview = PreviewWidget()
        self.preview.failed.connect(lambda msg: self.lbl_status.setText(I18N.t("预览不可用：") + msg))
        self.preview.setMinimumHeight(320)
        pl.addWidget(self.preview, 1)
        v.addWidget(prev_card, 1)

        # ---- 走带 ----
        trans = QHBoxLayout()
        trans.setSpacing(10)
        self.btn_play = QPushButton("\u25B6")
        # 用 Segoe UI Symbol 渲染 ▶/⏸：Segoe UI Emoji 会给暂停键加蓝色圆角底
        _sym = QFont("Segoe UI Symbol")
        _sym.setPixelSize(22)
        self.btn_play.setFont(_sym)
        self.btn_play.setObjectName("Play")
        self.btn_play.setFixedSize(54, 44)
        self.btn_play.clicked.connect(self.toggle_play)
        trans.addWidget(self.btn_play)
        self.btn_prev = QPushButton(I18N.t("‹ 拍"))
        self.btn_prev.setFixedHeight(44)
        self.btn_prev.clicked.connect(lambda: self.jump(-1))
        trans.addWidget(self.btn_prev)
        self.btn_next = QPushButton(I18N.t("拍 ›"))
        self.btn_next.setFixedHeight(44)
        self.btn_next.clicked.connect(lambda: self.jump(1))
        trans.addWidget(self.btn_next)
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(0, 1000)
        self.slider.sliderMoved.connect(self.slider_seek)
        trans.addWidget(self.slider, 1)
        self.lbl_time = QLabel("0.000 s")
        self.lbl_time.setObjectName("Time")
        self.lbl_time.setMinimumWidth(140)
        self.lbl_time.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        trans.addWidget(self.lbl_time)
        v.addLayout(trans)

        # ---- 进度 / 状态 ----
        self.progress = QProgressBar()
        self.progress.setVisible(False)
        self.progress.setFixedHeight(8)
        v.addWidget(self.progress)
        self.lbl_status = QLabel("")
        self.lbl_status.setObjectName("Status")
        self.lbl_status.setFixedHeight(16)
        v.addWidget(self.lbl_status)

        self.player = QMediaPlayer()
        self.audio_out = QAudioOutput()
        self.player.setAudioOutput(self.audio_out)
        self.player.positionChanged.connect(self.on_player_pos)
        self.player.durationChanged.connect(lambda d: None)

        self.timer = QTimer(self)
        self.timer.setInterval(33)
        self.timer.timeout.connect(self.tick)
        self.timer.start()

        self.load_audio(self.audio_path)

    def _chip(self, text):
        lab = QLabel(text)
        lab.setObjectName("Chip")
        return lab


    # ---------- 图层开关 ----------
    @staticmethod
    def _coerce_style(raw):
        keys = [k for k, _ in STYLE_ITEMS]
        return raw if raw in keys else "bauhaus"

    @staticmethod
    def _coerce_palette(raw):
        keys = [k for k, _ in PALETTE_ITEMS]
        return raw if raw in keys else ""

    def _load_ui_state(self):
        try:
            with open(UI_STATE, "r", encoding="utf-8") as f:
                st = json.load(f)
            for k in LAYERS_DEFAULT:
                if k in st.get("layers", {}):
                    self.layers[k] = bool(st["layers"][k])
            self.bpm_scale = float(st.get("bpm_scale") or 1.0)
            self.phase_nudge = float(st.get("phase_nudge") or 0.0)
            raw_style = st.get("style")
            self.palette = self._coerce_palette(st.get("palette"))
            self.title = st.get("title") or ""
            self.artist = st.get("artist") or ""
            self.album = st.get("album") or ""
            self.year = st.get("year") or ""
            cols = st.get("custom_colors")
            self.custom_colors = list(cols) if isinstance(cols, list) and len(cols) >= 4 else list(DEFAULT_CUSTOM_COLORS)
            gs = st.get("custom_gradient")
            self.custom_gradient = [c for c in gs if isinstance(c, str)][:4] if isinstance(gs, list) else []
            self.gradient_angle = float(st.get("gradient_angle") or 0.0)
            self.cover_path = st.get("cover_path") or None
            if not self.palette and raw_style in [k for k, _ in PALETTE_ITEMS]:
                self.palette = raw_style
            self.style = self._coerce_style(raw_style)
            self.auto_netease = bool(st.get("auto_netease", True))
            fp = st.get("ffmpeg")
            if isinstance(fp, str) and os.path.exists(fp):
                globals()["FFMPEG"] = fp
            lp = st.get("lyrics_path")
            if isinstance(lp, str) and lp:
                self.lyrics_path = lp
            rp = st.get("recent_projects")
            if isinstance(rp, list):
                self.recent_projects = [p for p in rp if isinstance(p, str)][:8]
            for k in pb.PARAMS_DEFAULT:
                if k in st.get("params", {}):
                    try:
                        self.params[k] = float(st["params"][k])
                    except (TypeError, ValueError):
                        pass
        except Exception:  # noqa: BLE001
            pass

    def _on_lang_changed(self, _idx):
        lang = self.cmb_lang.currentData()
        if (lang == "en") == I18N.is_en():
            return
        self._save_ui_state()
        cmd, env = build_lang_restart(lang)
        try:
            subprocess.Popen(cmd, close_fds=True, env=env)
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, I18N.t("切换语言失败"), str(e))
            self.cmb_lang.blockSignals(True)
            self.cmb_lang.setCurrentIndex(self.cmb_lang.findData("en" if I18N.is_en() else "zh"))
            self.cmb_lang.blockSignals(False)
            return
        QApplication.instance().quit()

    def _on_preview_full(self, on):
        try:
            self.preview.set_quality(on, at_t=float(getattr(self, "_last_t", 0.0) or 0.0))
        except Exception:  # noqa: BLE001
            pass

    def _save_ui_state(self):
        try:
            with open(UI_STATE, "w", encoding="utf-8") as f:
                json.dump({"layers": self.layers, "params": self.params,
                           "lyrics_path": self.lyrics_path,
                           "bpm_scale": self.bpm_scale, "phase_nudge": self.phase_nudge,
                           "style": self.style, "palette": self.palette,
                           "sections": self.sections,
                           "title": self.title, "artist": self.artist,
                           "album": self.album, "year": self.year,
                           "custom_colors": self.custom_colors,
                           "custom_gradient": self.custom_gradient, "gradient_angle": self.gradient_angle,
                           "cover_path": self.cover_path,
                           "auto_netease": self.auto_netease,
                           "lang": "en" if I18N.is_en() else "zh",
                           "recent_projects": self.recent_projects,
                           "ffmpeg": FFMPEG},
                          f, ensure_ascii=False, indent=1)
        except Exception:  # noqa: BLE001
            pass

    # ---------- 撤销 / 重做 ----------
    SNAP_KEYS = ("style", "palette", "custom_colors", "custom_gradient", "gradient_angle",
                 "layers", "params", "sections",
                 "lyrics", "title", "artist", "album", "year", "cover_path")

    def _snapshot(self):
        snap = {}
        for k in self.SNAP_KEYS:
            v = getattr(self, k, None)
            snap[k] = copy.deepcopy(v.MODEL if hasattr(v, "MODEL") else v)
        return snap

    def _auto_snapshot(self):
        if self._restoring or not getattr(self, "analysis", None):
            return
        snap = self._snapshot()
        if not self._undo or snap != self._undo[-1]:
            self._undo.append(snap)
            if len(self._undo) > 60:
                self._undo.pop(0)
            self._redo.clear()

    def _restore_snapshot(self, snap):
        self._restoring = True
        try:
            for k in self.SNAP_KEYS:
                setattr(self, k, copy.deepcopy(snap[k]))
            self.layers = dict(self.layers)
            self.params = dict(self.params)
            self.sections = copy.deepcopy(self.sections or [])
            self.lyrics = copy.deepcopy(self.lyrics)
            for cmb, key in ((self.cmb_style, self.style), (self.cmb_palette, self.palette)):
                idx = cmb.findData(key)
                if idx >= 0:
                    cmb.blockSignals(True)
                    cmb.setCurrentIndex(idx)
                    cmb.blockSignals(False)
            self._save_ui_state()
        finally:
            self._restoring = False
        self._rebuild_project()

    def undo(self):
        if not self._undo:
            self.lbl_status.setText(I18N.t("没有可撤销的操作"))
            return
        cur = self._snapshot()
        if cur != self._undo[-1]:
            self._undo.append(cur)
        target = self._undo.pop()
        self._redo.append(target)
        if not self._undo:
            self.lbl_status.setText(I18N.t("已经是最早的状态"))
            return
        self._restore_snapshot(self._undo[-1])
        self.lbl_status.setText(I18N.t("已撤销（Ctrl+Shift+Z 重做）"))

    def redo(self):
        if not self._redo:
            self.lbl_status.setText(I18N.t("没有可重做的操作"))
            return
        target = self._redo.pop()
        self._undo.append(target)
        self._restore_snapshot(target)
        self.lbl_status.setText(I18N.t("已重做"))

    def _on_param_changed(self, key, value):
        if abs(float(self.params.get(key, value)) - value) < 1e-9:
            return
        self.params[key] = value
        self._save_ui_state()
        self.lbl_status.setText(I18N.t("参数已更新：") + key + " = %g" % value)
        self._param_timer.start()

    def _write_preview(self):
        if self._proj is None:
            return
        self._proj["layers"] = {**LAYERS_DEFAULT, **self.layers}
        self._proj["params"] = {**pb.PARAMS_DEFAULT, **self.params}
        try:
            path = pb.write(self._proj, PREVIEW_JSON)
        except RuntimeError as e:
            self.lbl_status.setText(str(e)[:140])
            return
        self.preview.set_project(path, self._last_t)
        if self.analysis and self.playing:
            self.preview.request(self.player.position() / 1000.0)
        elif self.analysis:
            self.preview.request(self._last_t)

    # ---------- 歌词 ----------
    def _parse_lyrics(self, path):
        dur = self.analysis.duration if self.analysis else None
        try:
            return lio.parse_lyrics(path, duration=dur)
        except Exception as e:  # noqa: BLE001
            self.lbl_status.setText(I18N.t("歌词解析失败: %s") % e)
            return None

    def open_lyrics_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self, I18N.t("选择歌词文件"), os.path.dirname(self.lyrics_path or self.audio_path),
            I18N.t("歌词 (*.lrc *.txt);;所有文件 (*)"))
        if path:
            self.load_lyrics_path(path)

    def load_lyrics_path(self, path):
        got = self._parse_lyrics(path)
        if got is None:
            return False
        if not got:
            self.lbl_status.setText(I18N.t("这个文件里没解析出歌词"))
            return False
        self.lyrics = got
        self.lyrics_path = path
        self._lyrics_audio = self.audio_path
        self._save_ui_state()
        self._rebuild_project()
        self.lbl_status.setText(I18N.t("已载入 %d 句歌词 · %s") % (len(got), os.path.basename(path)))
        return True

    def use_builtin_lyrics(self):
        self.lyrics = None
        self.lyrics_path = None
        self._lyrics_audio = None
        self._save_ui_state()
        self._rebuild_project()
        self.lbl_status.setText(I18N.t("已切回内置歌词"))

    # ---------- 网易云歌词 ----------
    def _set_auto_netease(self, on):
        self.auto_netease = bool(on)
        self._save_ui_state()
        self.lbl_status.setText(I18N.t("自动从网易云匹配歌词：") + (I18N.t("开") if on else I18N.t("关")))

    def _apply_lyrics_rows(self, rows, source):
        rows = [r for r in rows if r.get("en")]
        if not rows:
            self.lbl_status.setText(I18N.t("这条歌词是空的，忽略"))
            return False
        self.lyrics = rows
        self.lyrics_path = None
        self._lyrics_audio = self.audio_path
        self._save_ui_state()
        self._rebuild_project()
        self.lbl_status.setText(I18N.t("歌词来自%s：%d 句") % (source, len(rows)))
        return True

    def open_netease_dialog(self):
        title, artist = pb.split_title(self.audio_path or "")
        query = f"{title} {artist}".strip() or title
        dlg = NeteaseDialog(self, query)
        if not dlg.exec() or not dlg.chosen:
            return
        row = dlg.chosen
        dur = self.analysis.duration if self.analysis else None
        self.lbl_status.setText(I18N.t("正在取歌词…"))
        req_audio = self.audio_path
        self._fetch_worker = NeteaseFetchWorker(row["id"], dur)
        _NET_THREADS.append(self._fetch_worker)

        def on_rows(rows, err):
            _NET_THREADS.remove(self._fetch_worker) if self._fetch_worker in _NET_THREADS else None
            if self.audio_path != req_audio:
                return  # 用户已经换歌，别把这首的歌词贴到新歌上
            if err:
                self.lbl_status.setText(I18N.t("取歌词失败：%s") % err)
                return
            if not rows:
                self.lbl_status.setText(I18N.t("这首歌在网易云没有歌词（可能是纯音乐/无版权）"))
                return
            self._apply_lyrics_rows(rows, I18N.t("网易云（%s — %s）") % (row["name"], row["artists"]))

        self._fetch_worker.result.connect(on_rows)
        self._fetch_worker.start()

    def _auto_netease_if_needed(self, is_builtin, side_loaded):
        self._auto_flags = (bool(is_builtin), bool(side_loaded))
        if not (self.auto_netease and self.analysis and self.audio_path):
            return
        if is_builtin or side_loaded or self.lyrics:
            return
        if self._net_worker is not None and self._net_worker.isRunning():
            # 上一首还在搜：等它回来再给当前这首补搜一次（见 _on_netease_found）
            self._net_pending = True
            return
        title, artist = pb.split_title(self.audio_path)
        if not title:
            return
        self.lbl_status.setText(I18N.t("正在网易云找歌词…"))
        self._net_worker = NeteaseWorker(title, artist, self.analysis.duration,
                                         self.audio_path, None)
        _NET_THREADS.append(self._net_worker)
        self._net_worker.found.connect(self._on_netease_found)
        self._net_worker.finished.connect(
            lambda: _NET_THREADS.remove(self._net_worker)
            if self._net_worker in _NET_THREADS else None)
        self._net_worker.start()

    def _on_netease_found(self, rows, meta, audio_path):
        self._net_pending = False
        if audio_path != self.audio_path:
            # 结果属于上一首：如果当前这首也没歌词，补搜一次
            if self.auto_netease and self.analysis and not self.lyrics:
                self._auto_netease_if_needed(*self._auto_flags)
            return
        if rows and not self.lyrics:
            src = I18N.t("网易云（%s — %s）") % (meta.get("name", "?"), meta.get("artists", "?"))
            self._apply_lyrics_rows(rows, src)
        elif not rows and not self.lyrics:
            flags = self._auto_flags
            self.lbl_status.setText(
                I18N.t("这首歌没有可用歌词（纯音乐/网易云未收录）") if not flags[0]
                else I18N.t("网易云没找到匹配歌词，继续用内置歌词"))

    def _rebuild_project(self):
        if not self.analysis:
            return
        try:
            a = self.analysis
            self._proj = pb.build(self.audio_path, a, os.path.abspath("preview-out.mp4"),
                                  layers=self.layers, params=self.params, lyrics=self.lyrics,
                                  bpm=a.bpm * getattr(self, "bpm_scale", 1.0),
                                  phase=a.phase + getattr(self, "phase_nudge", 0.0),
                                  style=self.style, palette=self.palette, sections=self.sections,
                             title=self.title or None, artist=self.artist or None,
                             album=self.album or None, year=self.year or None,
                             palette_colors=(self.custom_colors if self.palette == "custom" else None),
                             gradient=(self.custom_gradient if self.palette == "custom" else None),
                             gradient_angle=self.gradient_angle,
                             cover=cover_ref(self.cover_path))
            self._write_preview()
        except Exception as e:  # noqa: BLE001
            self.lbl_status.setText(I18N.t("工程生成失败: %s") % e)

    def _on_style_changed(self, idx):
        key = self.cmb_style.itemData(idx)
        if not key or key == self.style:
            return
        self.style = key
        self._save_ui_state()
        self._rebuild_project()
        self.lbl_status.setText(I18N.t("风格已切换：") + self.cmb_style.currentText())

    def _on_palette_changed(self, idx):
        key = self.cmb_palette.itemData(idx)
        if key is None or key == self.palette:
            return
        if key == "custom" and not self._open_custom_palette():
            # 取消：回到原来的选择
            self.cmb_palette.blockSignals(True)
            keys = [k for k, _ in PALETTE_ITEMS]
            self.cmb_palette.setCurrentIndex(keys.index(self.palette) if self.palette in keys else 0)
            self.cmb_palette.blockSignals(False)
            return
        self.palette = key
        self._save_ui_state()
        self._rebuild_project()
        self.lbl_status.setText(I18N.t("配色已切换：") + self.cmb_palette.currentText())

    # ---------- 自定义配色 / 歌曲信息 ----------
    def _open_custom_palette(self, colors=None):
        dlg = CustomPaletteDialog(colors or self.custom_colors, self.cover_path, self,
                                  gradient=self.custom_gradient,
                                  gradient_angle=self.gradient_angle)
        if dlg.exec() != QDialog.Accepted:
            return False
        self.custom_colors = dlg.result_colors()
        self.custom_gradient, self.gradient_angle = dlg.result_gradient()
        self._save_ui_state()
        return True

    def palette_from_cover(self):
        if not self.cover_path or not os.path.exists(self.cover_path):
            if not self.audio_path:
                self.lbl_status.setText(I18N.t("先打开音频"))
                return
            title, artist = pb.split_title(self.audio_path)
            self.lbl_status.setText(I18N.t("正在网易云找封面：") + title)
            try:
                info = lnet.fetch_track_info(title, artist)
            except Exception as exc:  # noqa: BLE001
                self.lbl_status.setText(I18N.t("网易云请求失败：") + str(exc))
                return
            if not info:
                self.lbl_status.setText(I18N.t("网易云没找到这首歌"))
                return
            self.album = info.get("album") or self.album
            self.year = info.get("year") or self.year
            if info.get("cover"):
                try:
                    self.cover_path = lnet.download_cover(info["cover"], COVERS_DIR, info.get("id"))
                except Exception:  # noqa: BLE001
                    self.cover_path = None
        if not self.cover_path or not os.path.exists(self.cover_path):
            self.lbl_status.setText(I18N.t("封面下载失败"))
            return
        try:
            self.custom_colors = covpal.extract_palette(self.cover_path)
        except Exception as exc:  # noqa: BLE001
            self.lbl_status.setText(I18N.t("封面提取失败：") + str(exc))
            return
        self.palette = "custom"
        keys = [k for k, _ in PALETTE_ITEMS]
        self.cmb_palette.blockSignals(True)
        self.cmb_palette.setCurrentIndex(keys.index("custom"))
        self.cmb_palette.blockSignals(False)
        self._save_ui_state()
        self._rebuild_project()
        self.lbl_status.setText(I18N.t("已从封面提取配色：") + " ".join(self.custom_colors))

    def fetch_song_meta(self):
        if not self.audio_path:
            self.lbl_status.setText(I18N.t("先打开音频"))
            return
        title, artist = pb.split_title(self.audio_path)
        self.lbl_status.setText(I18N.t("正在网易云搜索：") + title)
        try:
            info = lnet.fetch_track_info(title, artist)
        except Exception as exc:  # noqa: BLE001
            self.lbl_status.setText(I18N.t("网易云请求失败：") + str(exc))
            return
        if not info:
            self.lbl_status.setText(I18N.t("网易云没找到这首歌的信息"))
            return
        self.title = info.get("name") or title
        self.artist = info.get("artists") or artist
        self.album = info.get("album") or ""
        self.year = info.get("year") or ""
        cover = info.get("cover") or ""
        if cover:
            try:
                self.cover_path = lnet.download_cover(cover, COVERS_DIR, info.get("id"))
            except Exception:  # noqa: BLE001
                self.cover_path = None
        self._save_ui_state()
        self._rebuild_project()
        msg = I18N.t("已填充：") + f"{self.title} — {self.artist}"
        if self.album:
            msg += f" · {self.album}"
        if self.year:
            msg += f" ({self.year})"
        if self.cover_path:
            msg += " · 封面已下载"
        self.lbl_status.setText(msg)

    # ---------- 外观预设 ----------
    def _preset_icon(self, palette):
        bg, ink, accent = prs.PALETTE_HEX.get(palette or "classic", prs.PALETTE_HEX["classic"])
        pm = QPixmap(26, 26)
        pm.fill(QColor(bg))
        pn = QPainter(pm)
        pn.fillRect(0, 0, 26, 9, QColor(accent))
        pn.fillRect(16, 9, 10, 17, QColor(ink))
        pn.end()
        return QIcon(pm)

    def _preset_bpm_key(self, preset):
        bpm = self.analysis.bpm if getattr(self, "analysis", None) else 0.0
        energy = len(preset.get("layers") or {}) * 2 + len(preset.get("params") or {})
        if bpm >= 115:
            return -energy
        if 0 < bpm <= 95:
            return energy
        return 0

    def _build_preset_menu(self):
        bpm = self.analysis.bpm if getattr(self, "analysis", None) else 0.0
        items = [dict(p, _builtin=True) for p in prs.BUILTIN] + [dict(p, _builtin=False) for p in prs.load_custom()]
        if bpm > 0:
            items.sort(key=self._preset_bpm_key)
        menu = QMenu(self.btn_presets if hasattr(self, "btn_presets") else None)
        for _i, _p in enumerate(items):
            star = "★ " if 0 < bpm and _i < 2 else ""
            act = menu.addAction(self._preset_icon(_p.get("palette")), star + _p["name"])
            act.triggered.connect(lambda _=False, preset=_p: self.apply_preset(preset))
            if not _p.get("_builtin", True):
                pass
        menu.addSeparator()
        menu.addAction(I18N.t("保存当前为预设…")).triggered.connect(self.save_preset)
        menu.addAction(I18N.t("导入预设…")).triggered.connect(self.import_presets)
        menu.addAction(I18N.t("导出预设…")).triggered.connect(self.export_presets)
        return menu

    def _refresh_preset_menu(self):
        if hasattr(self, "btn_presets"):
            self.btn_presets.setMenu(self._build_preset_menu())

    def apply_preset(self, preset):
        self.layers = {**LAYERS_DEFAULT, **(preset.get("layers") or {})}
        self.params = {**pb.PARAMS_DEFAULT, **(preset.get("params") or {})}
        self.style = self._coerce_style(preset.get("style"))
        self.palette = self._coerce_palette(preset.get("palette"))
        if hasattr(self, "cmb_style"):
            _keys = [k for k, _ in STYLE_ITEMS]
            self.cmb_style.setCurrentIndex(_keys.index(self.style) if self.style in _keys else 0)
            _pkeys = [k for k, _ in PALETTE_ITEMS]
            self.cmb_palette.setCurrentIndex(_pkeys.index(self.palette) if self.palette in _pkeys else 0)
        self._save_ui_state()
        self._rebuild_project()
        self.lbl_status.setText(I18N.t("已应用预设：") + preset.get("name", ""))

    def save_preset(self):
        name, ok = QInputDialog.getText(self, I18N.t("保存预设"), I18N.t("预设名称："))
        if not ok or not name.strip():
            return
        preset = {
            "name": name.strip(),
            "style": self.style,
            "palette": self.palette,
            "layers": dict(self.layers),
            "params": dict(self.params),
        }
        items = [p for p in prs.load_custom() if p.get("name") != preset["name"]]
        items.append(preset)
        prs.save_custom(items)
        self._refresh_preset_menu()
        self.lbl_status.setText(I18N.t("预设已保存：") + preset["name"])

    def import_presets(self):
        path, _ = QFileDialog.getOpenFileName(self, I18N.t("导入预设"), "", "JSON (*.json)")
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                data = [data]
            items = [p for p in prs.load_custom() if p.get("name")]
            names = {p.get("name") for p in items}
            for p in data:
                if isinstance(p, dict) and p.get("name") and p["name"] not in names:
                    items.append(p)
            prs.save_custom(items)
            self._refresh_preset_menu()
            self.lbl_status.setText(I18N.t("已导入 %d 个预设") % max(0, len(items) - len(names)))
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, I18N.t("导入预设失败"), str(e))

    def export_presets(self):
        items = prs.load_custom()
        if not items:
            QMessageBox.information(self, I18N.t("导出预设"), I18N.t("还没有保存过自定义预设。"))
            return
        path, _ = QFileDialog.getSaveFileName(self, I18N.t("导出预设"), "beatsync-presets.json", "JSON (*.json)")
        if not path:
            return
        with open(path, "w", encoding="utf-8") as f:
            json.dump(items, f, ensure_ascii=False, indent=2)
        self.lbl_status.setText(I18N.t("预设已导出：") + os.path.basename(path))

    # ---------- 分段 / 分镜 ----------
    def _edit_section_layers(self, base):
        """给单个分段编辑图层开关；返回完整 dict，取消返回 None。"""
        merged = dict(self.layers)
        if base:
            for k, v in base.items():
                if k in merged:
                    merged[k] = bool(v)
        dlg = LayersDialog(merged, self.params, self, confirm=True)
        dlg.setModal(True)
        dlg.changed.connect(lambda k, v: merged.__setitem__(k, v))
        dlg.bulk_changed.connect(lambda d: merged.update(d))
        if dlg.exec() == QDialog.Accepted:
            return dict(merged)
        return None

    def open_sections(self):
        if not self.analysis:
            self.lbl_status.setText(I18N.t("先打开音频再分段"))
            return
        period = 60.0 / max(1e-6, self.analysis.bpm * max(1e-6, self.bpm_scale))
        dlg = SectionsDialog(self.sections, period, self.analysis.duration, self,
                              layers_editor=self._edit_section_layers,
                              time_provider=lambda: self._last_t)
        if dlg.exec():
            self.sections = dlg.result_sections()
            self._save_ui_state()
            self._rebuild_project()
            self.lbl_status.setText(I18N.t("分段已更新：%d 段") % len(self.sections))

    # ---------- 歌词编辑 ----------
    def open_lyrics_editor(self):
        rows = self.lyrics
        if rows is None:
            builtin = "MONEY IN MY POCKET" in os.path.basename(self.audio_path or "").upper()
            if builtin:
                rows = [{"t": t, "en": en, "zh": zh} for t, en, zh in pb.LRC]
            else:
                rows = []
        dlg = LyricsDialog(rows, current_t=lambda: self._last_t, parent=self)
        if dlg.exec():
            self.lyrics = dlg.result_rows()
            self.lyrics_path = None
            self._lyrics_audio = self.audio_path
            self._save_ui_state()
            self._rebuild_project()
            self.lbl_status.setText(I18N.t("歌词已更新：%d 行") % len(self.lyrics))

    def open_layers(self):
        old = getattr(self, "_layers_dlg", None)
        if old is not None and old.isVisible():
            old.raise_()
            old.activateWindow()
            return
        dlg = LayersDialog(self.layers, self.params, self)
        dlg.changed.connect(self._on_layer_changed)
        dlg.param_changed.connect(self._on_param_changed)
        dlg.bulk_changed.connect(self._on_layers_bulk)
        dlg.show()
        self._layers_dlg = dlg

    def _on_layers_bulk(self, values):
        changed = {k: v for k, v in values.items() if self.layers.get(k) != v}
        if not changed:
            return
        self.layers.update(changed)
        self._save_ui_state()
        self._write_preview()
        self.lbl_status.setText(I18N.t("图层已批量更新：") + (I18N.t("全开") if all(values.values()) else I18N.t("全关"))
                                if len(values) > 1 else I18N.t("图层已更新"))

    def _on_layer_changed(self, key, value):
        if self.layers.get(key) == value:
            return
        self.layers[key] = value
        self._save_ui_state()
        self._write_preview()
        self.lbl_status.setText(I18N.t("图层已更新：") + (I18N.t("开") if value else I18N.t("关")) + " · " + dict(LAYER_ITEMS)[key])

    # ---------- 工程文件（v1.0） ----------
    def _project_state(self):
        return {
            "audio": os.path.abspath(self.audio_path) if self.audio_path else "",
            "out": self._last_out,
            "layers": dict(self.layers),
            "params": dict(self.params),
            "lyrics": self.lyrics,
            "lyrics_path": self.lyrics_path,
            "bpm_scale": self.bpm_scale,
            "phase_nudge": self.phase_nudge,
            "style": self.style,
            "palette": self.palette,
            "sections": self.sections,
            "title": self.title, "artist": self.artist,
            "album": self.album, "year": self.year,
            "custom_colors": self.custom_colors, "palette_colors": list(self.custom_colors),
            "gradient_stops": list(self.custom_gradient), "gradient_angle": self.gradient_angle,
            "cover_path": self.cover_path,
            "slice_start": 0.0,
            "slice_end": None,
        }

    def _apply_project_state(self, st):
        self.layers = {**LAYERS_DEFAULT, **(st.get("layers") or {})}
        self.params = {**pb.PARAMS_DEFAULT, **(st.get("params") or {})}
        self.bpm_scale = float(st.get("bpm_scale") or 1.0)
        self.phase_nudge = float(st.get("phase_nudge") or 0.0)
        self.style = self._coerce_style(st.get("style"))
        self.palette = self._coerce_palette(st.get("palette"))
        self.sections = st.get("sections") or []
        self.title = st.get("title") or ""
        self.artist = st.get("artist") or ""
        self.album = st.get("album") or ""
        self.year = st.get("year") or ""
        cols = st.get("palette_colors") or st.get("custom_colors")
        self.custom_colors = list(cols) if isinstance(cols, list) and len(cols) >= 4 else list(DEFAULT_CUSTOM_COLORS)
        gs = st.get("gradient_stops")
        self.custom_gradient = [c for c in gs if isinstance(c, str)][:4] if isinstance(gs, list) else []
        self.gradient_angle = float(st.get("gradient_angle") or 0.0)
        self.cover_path = st.get("cover_path") or None
        if hasattr(self, "cmb_style"):
            _keys = [k for k, _ in STYLE_ITEMS]
            self.cmb_style.setCurrentIndex(_keys.index(self.style) if self.style in _keys else 0)
            _pkeys = [k for k, _ in PALETTE_ITEMS]
            self.cmb_palette.setCurrentIndex(_pkeys.index(self.palette) if self.palette in _pkeys else 0)
        self.lyrics = st.get("lyrics")
        self.lyrics_path = st.get("lyrics_path")
        self._lyrics_audio = self.audio_path if self.lyrics is not None else None
        self._last_out = st.get("out") or ""
        self._save_ui_state()
        self._update_title()
        self._rebuild_project()

    def _apply_pending_project(self):
        st = self._pending_state
        if not st:
            return
        self._pending_state = None
        self._apply_project_state(st)
        self.lbl_status.setText(I18N.t("工程已载入 · %s") % os.path.basename(self.project_path or ""))

    def open_project(self):
        start = (os.path.dirname(self.project_path) if self.project_path
                 else os.path.dirname(self.audio_path) if self.audio_path else "")
        path, _ = QFileDialog.getOpenFileName(self, I18N.t("打开工程"), start,
                                              I18N.t("beatsync 工程 (*.bsproj);;所有文件 (*)"))
        if path:
            self._open_project_path(path)

    def _open_project_path(self, path):
        try:
            st = pio.load(path)
        except Exception as e:  # noqa: BLE001
            QMessageBox.critical(self, I18N.t("打不开工程"), str(e))
            return
        self.project_path = os.path.abspath(path)
        self._remember_project(self.project_path)
        audio = st.get("audio") or self.audio_path
        if audio and os.path.abspath(audio) != os.path.abspath(self.audio_path or ""):
            self._pending_state = st
            self.load_audio(audio)
            self.lbl_status.setText(I18N.t("工程已打开，正在分析音频…"))
            return
        self._apply_project_state(st)
        self.lbl_status.setText(I18N.t("工程已载入 · ") + os.path.basename(self.project_path))

    def save_project(self):
        if not self.analysis:
            QMessageBox.warning(self, I18N.t("还没分析完"), I18N.t("等分析完成再保存工程"))
            return
        if not self.project_path:
            return self.save_project_as()
        self._save_project_to(self.project_path)

    def save_project_as(self):
        if not self.analysis:
            QMessageBox.warning(self, I18N.t("还没分析完"), I18N.t("等分析完成再保存工程"))
            return
        base = os.path.splitext(os.path.basename(self.audio_path or "beat"))[0]
        start = self.project_path or os.path.join(os.path.dirname(self.audio_path or ""), base + pio.suffix())
        path, _ = QFileDialog.getSaveFileName(self, I18N.t("保存工程"), start, I18N.t("beatsync 工程 (*.bsproj)"))
        if path:
            self._save_project_to(path)

    def _save_project_to(self, path):
        try:
            pio.save(path, self._project_state())
        except Exception as e:  # noqa: BLE001
            QMessageBox.critical(self, I18N.t("保存失败"), str(e))
            return
        self.project_path = os.path.abspath(path)
        self._remember_project(self.project_path)
        self._update_title()
        self.lbl_status.setText(I18N.t("工程已保存 · ") + self.project_path)

    def _remember_project(self, path):
        path = os.path.abspath(path)
        items = [p for p in self.recent_projects if os.path.abspath(p) != path]
        items.insert(0, path)
        self.recent_projects = items[:8]
        self._save_ui_state()
        self._rebuild_recent_menu()

    def _rebuild_recent_menu(self):
        menu = getattr(self, "recent_menu", None)
        if menu is None:
            return
        menu.clear()
        recent = [p for p in self.recent_projects if isinstance(p, str)]
        if not recent:
            act = menu.addAction(I18N.t("（暂无）"))
            act.setEnabled(False)
            return
        for path in recent:
            act = menu.addAction(os.path.basename(path))
            act.setToolTip(path)
            act.triggered.connect(lambda _=False, p=path: self._open_recent(p))

    def _open_recent(self, path):
        if not os.path.exists(path):
            self.lbl_status.setText(I18N.t("文件不在了：") + path)
            self.recent_projects = [p for p in self.recent_projects if p != path]
            self._save_ui_state()
            self._rebuild_recent_menu()
            return
        self._open_project_path(path)

    def check_update(self):
        self.lbl_status.setText(I18N.t("正在检查更新…"))
        self._upd = UpdateWorker()

        def on_done(info):
            latest = str(info.get("tag_name") or "").lstrip("v")
            if latest and _ver_tuple(latest) > _ver_tuple(APP_VERSION):
                box = QMessageBox(self)
                box.setWindowTitle(I18N.t("发现新版本"))
                box.setText(I18N.t("最新版本：") + "v" + latest)
                box.setInformativeText(info.get("name") or info.get("html_url") or "")
                btn = box.addButton(I18N.t("打开发布页"), QMessageBox.ActionRole)
                box.addButton(QMessageBox.Ok)
                box.exec()
                if box.clickedButton() is btn and info.get("html_url"):
                    QDesktopServices.openUrl(QUrl(info["html_url"]))
                self.lbl_status.setText(I18N.t("有新版本：") + "v" + latest)
            else:
                QMessageBox.information(self, I18N.t("检查更新"),
                                        I18N.t("已是最新版本 v") + APP_VERSION)
                self.lbl_status.setText(I18N.t("已是最新版本"))

        def on_fail(err):
            self.lbl_status.setText(I18N.t("检查更新失败：") + err)

        self._upd.done.connect(on_done)
        self._upd.fail.connect(on_fail)
        self._upd.start()

    def dragEnterEvent(self, e):  # noqa: N802
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):  # noqa: N802
        for url in e.mimeData().urls():
            path = url.toLocalFile()
            if not path or not os.path.isfile(path):
                continue
            ext = os.path.splitext(path)[1].lower()
            if ext == ".bsproj":
                self._open_project_path(path)
            elif ext in (".lrc", ".txt"):
                self.load_lyrics_path(path)
            elif ext in (".flac", ".mp3", ".wav", ".m4a", ".aac", ".ogg", ".opus"):
                self.load_audio(path)
            else:
                self.lbl_status.setText(I18N.t("不支持的文件：") + os.path.basename(path))
            return

    def _update_title(self):
        name = os.path.basename(self.project_path) if self.project_path else I18N.t("未命名工程")
        self.setWindowTitle("beatsync · %s" % name)

    def choose_ffmpeg(self):
        global FFMPEG
        cur = os.path.dirname(FFMPEG) if os.path.exists(FFMPEG) else ""
        path, _ = QFileDialog.getOpenFileName(self, I18N.t("选择 ffmpeg.exe"), cur,
                                              I18N.t("ffmpeg (ffmpeg.exe);;所有文件 (*)"))
        if not path:
            return
        FFMPEG = os.path.abspath(path)
        self._save_ui_state()
        self.lbl_status.setText(I18N.t("ffmpeg 已设为 ") + FFMPEG)

    # ---------- 节拍校正 ----------
    def open_beat_dialog(self):
        if not self.analysis:
            QMessageBox.warning(self, I18N.t("还没分析完"), I18N.t("等分析完成再调 BPM"))
            return
        dlg = BeatDialog(self.analysis.bpm, self.bpm_scale, self.phase_nudge, self)
        if dlg.exec():
            self.bpm_scale = dlg.scale
            self.phase_nudge = dlg.nudge
            self._save_ui_state()
            self._rebuild_project()
            self.lbl_status.setText(I18N.t("节拍已更新：BPM %.2f × %s，相位 %+.3fs")
                                    % (self.analysis.bpm * self.bpm_scale, self.bpm_scale, self.phase_nudge))

    # ---------- 音频/分析 ----------
    def open_audio(self):
        path, _ = QFileDialog.getOpenFileName(self, I18N.t("选择音频"), os.path.dirname(self.audio_path),
                                              I18N.t("音频 (*.flac *.mp3 *.wav *.m4a *.aac);;所有文件 (*)"))
        if path:
            self.load_audio(path)

    def load_audio(self, path):
        self.audio_path = path
        self._elide_path(path)
        self.lbl_status.setText(I18N.t("分析中…"))
        self.preview.set_project(None) if False else None
        self.player.setSource(QUrl.fromLocalFile(path))
        self.analyze_thread = AnalyzeThread(path)
        self.analyze_thread.done.connect(self.on_analysis)
        self.analyze_thread.fail.connect(lambda e: self.lbl_status.setText(I18N.t("分析失败: ") + e))
        self.analyze_thread.log.connect(lambda s: print("ANALYZE", s[-400:], flush=True))
        self.analyze_thread.start()

    def _elide_path(self, path):
        text = os.path.basename(path)
        fm = self.lbl_path.fontMetrics()
        avail = max(120, self.lbl_path.width() - 8)
        self.lbl_path.setText(fm.elidedText(text, Qt.ElideMiddle, avail))

    def on_analysis(self, a):
        self.analysis = a
        self._apply_pending_project()
        self.chip_bpm.setText(f"BPM {a.bpm:.2f}")
        self.chip_phase.setText(I18N.t2(f"相位 {a.phase:.3f}s", f"phase {a.phase:.3f}s"))
        self.chip_dur.setText(I18N.t2(f"时长 {a.duration:.1f}s", f"duration {a.duration:.1f}s"))
        self.wave.set_data(a, 0.0)
        # 换了一首歌：上一首导入/抓取的歌词不能沿用
        if self._lyrics_audio not in (None, self.audio_path):
            self.lyrics = None
            self.lyrics_path = None
        side_loaded = False
        side = os.path.splitext(self.audio_path)[0] + ".lrc" if self.audio_path else ""
        # 内置这首有完整 26 句歌词；旁边同名 .lrc 若只有一半（旧文件/手打残稿），
        # 不要让它顶掉内置版，否则会出现"整段没字"
        is_builtin = "MONEY IN MY POCKET" in os.path.basename(self.audio_path or "").upper()
        min_side = 20 if is_builtin else 0
        if self.lyrics:
            # 工程里已带歌词（如网易云导入），优先保留，别被同名 .lrc 顶掉
            self._lyrics_audio = self.audio_path
        elif self.lyrics_path and os.path.exists(self.lyrics_path):
            got = self._parse_lyrics(self.lyrics_path)
            if got and len(got) >= min_side:
                self.lyrics = got
                self._lyrics_audio = self.audio_path
        elif side and os.path.exists(side):
            # 音频旁边有同名 .lrc 就自动带上，省得每次手点导入
            got = self._parse_lyrics(side)
            if got and len(got) >= min_side:
                self.lyrics = got
                self._lyrics_audio = self.audio_path
                side_loaded = True
                self.lbl_status.setText(I18N.t2(f"已自动载入同名字幕 {os.path.basename(side)}（{len(got)} 句）",
                                             f"Auto-loaded sidecar subtitles {os.path.basename(side)} ({len(got)} lines)"))
        self._rebuild_project()
        self.slider.setRange(0, 1000)
        self.chip_frames.setText(I18N.t2(f"帧数 {int(a.duration * 30) + 1}", f"frames {int(a.duration * 30) + 1}"))
        if not any(k in self.lbl_status.text() for k in ("歌词", "Lyrics", "lyric")):
            self.lbl_status.setText(I18N.t("分析完成 · 空格播放 · ←/→ 跳拍 · 拖波形或进度条定位"))
        self._auto_netease_if_needed(is_builtin, side_loaded)
        # 分析完成时记一个基线，Ctrl+Z 至少能回到刚打开这首歌的干净状态
        self._undo = [self._snapshot()]
        self._redo = []

    def toggle_play(self):
        if not self.analysis:
            return
        if self.playing:
            self.player.pause()
            self.playing = False
            self.btn_play.setText("\u25B6")
        else:
            self.player.play()
            self.playing = True
            self.btn_play.setText("\u23F8")

    def closeEvent(self, e):  # noqa: N802
        try:
            self.preview._stop_proc()
        except Exception:
            pass
        for th in (getattr(self, "_net_worker", None), getattr(self, "_fetch_worker", None)):
            try:
                if th is not None and th.isRunning():
                    th.wait(1200)
            except Exception:  # noqa: BLE001
                pass
        super().closeEvent(e)

    def seek(self, t):
        t = max(0.0, min(self.analysis.duration if self.analysis else 0.0, t))
        self._last_t = t
        self.player.setPosition(int(t * 1000))
        self.wave.set_data(self.analysis, t)
        self.preview.request(t)
        self.lbl_time.setText(f"{t:.3f} s")
        if self.analysis and self.analysis.duration > 0:
            self.slider.blockSignals(True)
            self.slider.setValue(int(t / self.analysis.duration * 1000))
            self.slider.blockSignals(False)

    def slider_seek(self, v):
        if self.analysis:
            self.seek(v / 1000.0 * self.analysis.duration)

    def jump(self, d):
        if not self.analysis:
            return
        k = self.analysis.beat_at(self.current_time()) + d
        self.seek(self.analysis.beat_time(k))

    def current_time(self):
        return self.player.position() / 1000.0 if self.playing else self._last_t

    def tick(self):
        if self.playing and self.analysis:
            t = self.player.position() / 1000.0
            self._last_t = t
            self.wave.set_data(self.analysis, t)
            self.preview.request(t)
            self.lbl_time.setText(I18N.t2(f"{t:6.2f}s · 第 {self.analysis.beat_at(t) + 1} 拍",
                                      f"{t:6.2f}s · beat {self.analysis.beat_at(t) + 1}"))
            self.lbl_beat.setText(f"BAR {int(self.analysis.beat_at(t) // 4) + 1} · BEAT {int(self.analysis.beat_at(t) % 4) + 1}")
            if self.analysis.duration > 0:
                self.slider.blockSignals(True)
                self.slider.setValue(int(t / self.analysis.duration * 1000))
                self.slider.blockSignals(False)

    _last_t = 0.0

    def on_player_pos(self, ms):
        self._last_t = ms / 1000.0

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Space:
            self.toggle_play()
        elif e.key() == Qt.Key_Left:
            self.jump(-1)
        elif e.key() == Qt.Key_Right:
            self.jump(1)
        else:
            super().keyPressEvent(e)

    # ---------- 导出 ----------
    def export_video(self):
        if not self.analysis:
            QMessageBox.warning(self, I18N.t("还没分析完"), I18N.t("等分析完成再导出"))
            return
        # 正在导出：这个按钮此时才是「取消」。用状态位判断，别用线程 isRunning（有竞态）
        if self._exporting:
            self._cancel_requested = True
            if self.export_thread and self.export_thread.isRunning():
                self.export_thread.cancel()
            self.btn_export.setText(I18N.t("正在取消…"))
            self.btn_export.setEnabled(False)
            self.lbl_status.setText(I18N.t("正在取消导出…"))
            return
        # 清理上一次可能残留的按钮状态
        self.btn_export.setText(I18N.t("导出视频"))
        self.btn_export.setEnabled(True)
        dlg = ExportDialog(self.analysis.duration, _default_export_path(), self.current_time(), self)
        if not dlg.exec() or not dlg.jobs:
            return
        self._export_queue = list(dlg.jobs)
        self._exporting = True
        self._cancel_requested = False
        self.btn_export.setText(I18N.t("取消导出"))
        self.btn_export.setEnabled(True)
        self.progress.setVisible(True)
        self.progress.setRange(0, 100)
        self._start_next_export()

    def _start_next_export(self):
        if not self._export_queue:
            self.progress.setVisible(False)
            self.btn_export.setEnabled(True)
            self.lbl_status.setText(I18N.t("导出队列全部完成"))
            return
        job = self._export_queue.pop(0)
        self._export_job = job
        self._last_out = job.get("out", "")
        left = len(self._export_queue)
        self.lbl_status.setText((I18N.t("导出中…（队列还剩 %d 个）") % left) if left else I18N.t("导出中…"))
        th = ExportThread(self.audio_path, self.analysis, job["out"], layers=dict(self.layers),
                          params=dict(self.params), lyrics=self.lyrics,
                          start_sec=job.get("start"), end_sec=job.get("end"),
                          style=self.style, palette=self.palette, sections=self.sections,
                          title=self.title or None, artist=self.artist or None,
                          album=self.album or None, year=self.year or None,
                          palette_colors=(self.custom_colors if self.palette == "custom" else None),
                          gradient=(self.custom_gradient if self.palette == "custom" else None),
                          gradient_angle=self.gradient_angle,
                          fmt=job.get("format", "mp4"), codec=job.get("codec", "h264"),
                          crf=job.get("crf", 21), preset=job.get("preset", "veryfast"),
                          cover=cover_ref(self.cover_path))
        # 让核心拿到同一套 BPM 校正
        th.bpm_scale = self.bpm_scale
        th.phase_nudge = self.phase_nudge
        self.export_thread = th
        th.progress.connect(self.on_export_progress)
        th.log.connect(lambda s: self.lbl_status.setText(s[:120]))
        th.done.connect(self.on_export_done)
        th.fail.connect(self.on_export_fail)
        try:
            th.start()
        except Exception as e:  # noqa: BLE001
            self._reset_export_ui()
            QMessageBox.critical(self, I18N.t("导出失败"), f"{type(e).__name__}: {e}")

    def on_export_progress(self, f, total):
        self.progress.setValue(int(f / max(1, total) * 100))

    def _reset_export_ui(self):
        self._exporting = False
        self._cancel_requested = False
        self._export_queue = []
        self.progress.setVisible(False)
        self.btn_export.setText(I18N.t("导出视频"))
        self.btn_export.setEnabled(True)

    def on_export_done(self, path):
        self.progress.setValue(100)
        if self._export_queue:
            self._start_next_export()
            return
        self._reset_export_ui()
        self.lbl_status.setText(I18N.t("导出完成: ") + path)
        # 不再弹模态框（会挡住/像卡死），只打开所在目录
        try:
            target = path if os.path.isdir(path) else os.path.dirname(os.path.abspath(path))
            QDesktopServices.openUrl(QUrl.fromLocalFile(target))
        except Exception:  # noqa: BLE001
            pass

    def on_export_fail(self, err):
        if I18N.t("已取消导出") in err:
            self._reset_export_ui()
            self.lbl_status.setText(I18N.t("已取消导出"))
            return
        left = len(self._export_queue)
        self._exporting = False
        self.btn_export.setText(I18N.t("导出视频"))
        self.btn_export.setEnabled(True)
        self.progress.setVisible(False)
        self.lbl_status.setText(I18N.t("导出失败: ") + err)
        if left:
            keep = QMessageBox.question(
                self, I18N.t("导出失败"),
                err + I18N.t2(f"\n\n队列里还剩 {left} 个任务，要继续导出吗？",
                              f"\n\n{left} task(s) left in the queue. Continue exporting?"),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes,
            )
            if keep == QMessageBox.StandardButton.Yes:
                self._exporting = True
                self.btn_export.setText(I18N.t("取消导出"))
                self.progress.setVisible(True)
                self._start_next_export()
                return
        self._export_queue = []
        QMessageBox.critical(self, I18N.t("导出失败"), err)



def _selfcheck_report():
    import platform
    lines = []
    lines.append(I18N.t("beatsync 自检 %s") % APP_VERSION)
    lines.append("python: %s (%s)" % (sys.version.split()[0], platform.platform()))
    lines.append("frozen: %s" % getattr(sys, "frozen", False))
    lines.append("exe: %s" % (sys.executable or ""))
    lines.append("_MEIPASS: %s" % getattr(sys, "_MEIPASS", "-"))
    lines.append("core: %s  exists=%s" % (CORE, os.path.exists(CORE)))
    lines.append("ffmpeg: %s  exists=%s" % (FFMPEG, os.path.exists(FFMPEG) if FFMPEG else False))
    lines.append("ui-state: %s" % UI_STATE)
    for d in _runtime_dirs():
        lines.append("runtime dir: %s" % d)
    if os.path.exists(CORE):
        try:
            import subprocess
            r = subprocess.run([CORE, "--version"], capture_output=True, text=True, timeout=10)
            lines.append("core --version: rc=%s out=%s err=%s" % (r.returncode, (r.stdout or "").strip()[:120], (r.stderr or "").strip()[:120]))
        except Exception as e:  # noqa: BLE001
            lines.append("core --version: EXC %r" % (e,))
    text = ("\n").join(lines)
    out = os.path.join(os.path.dirname(os.path.abspath(sys.executable or __file__)), "beatsync-selfcheck.txt")
    try:
        with open(out, "w", encoding="utf-8") as f:
            f.write(text + "\n")
    except OSError:
        out = os.path.join(tempfile.gettempdir(), "beatsync-selfcheck.txt")
        with open(out, "w", encoding="utf-8") as f:
            f.write(text + "\n")
    return text, out



_RESTART_ENV_DROP_PREFIXES = ("_MEI", "_PYI_", "PYTHON")


def build_lang_restart(lang: str):
    """切换语言后重启自身：过滤旧 --lang，清掉 PyInstaller onefile 继承的环境变量。

    直接 Popen(sys.executable) 会让子进程继承 _MEIPASS2/_PYI_* 等变量，父进程退出时
    临时解包目录被删，子进程就会报 "Failed to import encodings module"。
    """
    argv = [a for a in sys.argv[1:] if a != "--shot"]
    out = []
    skip = False
    for a in argv:
        if skip:
            skip = False
            continue
        if a == "--lang":
            skip = True
            continue
        if a.startswith("--lang="):
            continue
        out.append(a)
    if getattr(sys, "frozen", False):
        cmd = [sys.executable] + out
    else:
        cmd = [sys.executable, os.path.abspath(sys.argv[0])] + out
    if lang == "en":
        cmd += ["--lang", "en"]
    env = {k: v for k, v in os.environ.items()
           if not k.upper().startswith(_RESTART_ENV_DROP_PREFIXES)}
    env["BEATSYNC_LANG"] = lang
    return cmd, env



def _selftest_export():
    """打包自检：用 2 秒区间 + 自定义渐变导一次 mp4，验证 ExportThread/核心/ffmpeg 路径。"""
    audio = os.environ.get("BEATSYNC_AUDIO", "")
    if not audio or not os.path.exists(audio):
        print("SELFTEST no BEATSYNC_AUDIO")
        return 2
    a = Analysis(audio)
    out = os.path.join(tempfile.gettempdir(), "beatsync-selftest.mp4")
    try:
        os.remove(out)
    except OSError:
        pass
    th = ExportThread(
        audio, a, out, layers=dict(LAYERS_DEFAULT), params=dict(pb.PARAMS_DEFAULT),
        style="bauhaus", palette="custom", palette_colors=list(DEFAULT_CUSTOM_COLORS),
        gradient=["#0B0B14", "#3A1D6E", "#FF2E88"], gradient_angle=35.0,
        fmt="mp4", codec="h264", crf=23, preset="veryfast", start_sec=5.0, end_sec=6.0,
    )
    th.start()
    ok = th.wait(240000)
    good = bool(ok and os.path.exists(out))
    print("SELFTEST", "OK" if good else "FAIL", out, os.path.getsize(out) if good else 0)
    return 0 if good else 1


def main():
    if "--selfcheck" in sys.argv:
        app = QApplication(sys.argv)
        _install_app_icon(app)
        text, out = _selfcheck_report()
        print(text)
        print("written:", out)
        QMessageBox.information(None, I18N.t("beatsync 自检"), text + I18N.t("\n\n已写入：\n") + out)
        return 0
    raw_args = list(sys.argv[1:])
    style = None
    if "--style" in raw_args:
        k = raw_args.index("--style")
        if k + 1 < len(raw_args):
            style = raw_args[k + 1]
    palette = ""
    if "--palette" in raw_args:
        k = raw_args.index("--palette")
        if k + 1 < len(raw_args):
            palette = raw_args[k + 1]
    # --style 会和 Qt 自己的 -style 冲突：建 QApplication 前先剔掉
    qt_args = [sys.argv[0]]
    skip = False
    for a in raw_args:
        if skip:
            skip = False
            continue
        if a in ("--style", "--palette", "--lang"):
            skip = True
            continue
        qt_args.append(a)
    app = QApplication(qt_args)
    _install_app_icon(app)
    if "--selftest-export" in raw_args:
        return _selftest_export()
    args = raw_args
    shot = None
    at = None
    audio = None
    i = 0
    while i < len(args):
        if args[i] == "--shot" and i + 1 < len(args):
            shot = args[i + 1]
            i += 2
        elif args[i] == "--at" and i + 1 < len(args):
            at = float(args[i + 1])
            i += 2
        elif args[i] == "--audio" and i + 1 < len(args):
            audio = args[i + 1]
            i += 2
        else:
            i += 1
    start_sec = None
    end_sec = None
    if "--start" in args:
        k = args.index("--start")
        if k + 1 < len(args):
            start_sec = float(args[k + 1])
    if "--end" in args:
        k = args.index("--end")
        if k + 1 < len(args):
            end_sec = float(args[k + 1])
    export = None
    if "--export" in args:
        k = args.index("--export")
        if k + 1 < len(args):
            export = args[k + 1]
    if export:
        # 无界面导出：给自动化/权限验证用，打印 EXPORT_OK/EXPORT_FAIL
        import time as _t
        target_audio = audio or DEFAULT_AUDIO
        if not target_audio or not os.path.exists(target_audio):
            print(I18N.t("EXPORT_FAIL 缺少音频：请用 --audio 指定文件"), flush=True)
            app.quit()
            return 2
        a = Analysis(target_audio)
        th = ExportThread(target_audio, a, os.path.abspath(export),
                          layers=None, params=None, lyrics=None,
                          start_sec=start_sec, end_sec=end_sec, style=style, palette=palette)
        res = {"ok": None, "err": None}
        th.done.connect(lambda path: res.update(ok=path))
        th.fail.connect(lambda msg: res.update(err=msg))
        th.log.connect(lambda line: print("LOG", line, flush=True))
        t0 = _t.time()
        th.run()  # 直接同步跑
        if res["ok"]:
            print("EXPORT_OK", res["ok"], "%.1fs" % (_t.time() - t0), flush=True)
        else:
            print("EXPORT_FAIL", res["err"], flush=True)
        app.quit()
        return

    w = MainWindow()
    w.show()
    if audio:
        # show 之后再载入：分析回调会碰预览/撤销基线，太早会崩
        QTimer.singleShot(200, lambda: w.load_audio(audio))

    if shot:
        def do_shot():
            img = w.grab()
            img.save(shot)
            print("SHOT", shot, img.width(), img.height())
            app.quit()

        def seek_first():
            if at is not None and w.analysis:
                w.seek(at)
            # 等 Rust 核心渲完这一帧（预览线程），再截图退出
            QTimer.singleShot(1800, do_shot)

        _waits = {"n": 0}

        def wait_analysis():
            if w.analysis:
                QTimer.singleShot(300, seek_first)
                return
            _waits["n"] += 1
            if _waits["n"] > 15:  # 无音频/分析失败时也别卡死，直接截空界面
                do_shot()
                return
            QTimer.singleShot(200, wait_analysis)

        QTimer.singleShot(300, wait_analysis)

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
