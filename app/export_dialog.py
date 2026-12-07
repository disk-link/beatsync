"""导出对话框：输出路径 + 导出区间 + 格式/编码 + 队列。

一个「任务」= {out, start, end, format, codec, crf, preset}。
- format: mp4 / gif / frames（PNG 序列目录）
- 只有 mp4 用到 codec / crf / preset；gif 固定 15fps 调色板，frames 输出逐帧 PNG。
"""

import i18n as I18N
import os

from PySide6.QtWidgets import (
    QComboBox, QDialog, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget,
    QListWidgetItem, QPushButton, QSpinBox, QVBoxLayout,
)

FORMATS = [("mp4", "MP4 视频"), ("gif", "GIF 动图"), ("frames", "PNG 序列（目录）")]
CODECS = [("h264", "H.264"), ("hevc", "HEVC (H.265)")]
PRESETS = [("veryfast", "快速"), ("medium", "中等"), ("slow", "慢速（更小）")]


def fmt_t(sec):
    sec = max(0.0, float(sec))
    m = int(sec // 60)
    s = sec - m * 60
    return "%d:%05.2f" % (m, s)


def parse_t(text, default=None):
    text = (text or "").strip()
    if not text:
        return default
    try:
        if ":" in text:
            m, s = text.split(":", 1)
            return int(m) * 60 + float(s)
        return float(text)
    except ValueError:
        return None


class ExportDialog(QDialog):
    def __init__(self, duration, default_out, cur_t, parent=None):
        super().__init__(parent)
        self.setWindowTitle(I18N.t("导出视频"))
        self.resize(600, 500)
        self.duration = max(0.1, float(duration))
        self.jobs = []

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)

        # 格式 / 编码
        row_fmt = QHBoxLayout()
        row_fmt.addWidget(QLabel(I18N.t("格式")))
        self.cb_fmt = QComboBox()
        for key, label in FORMATS:
            self.cb_fmt.addItem(I18N.t(label), key)
        row_fmt.addWidget(self.cb_fmt, 1)
        self.lbl_codec = QLabel(I18N.t("编码"))
        row_fmt.addWidget(self.lbl_codec)
        self.cb_codec = QComboBox()
        for key, label in CODECS:
            self.cb_codec.addItem(label, key)
        row_fmt.addWidget(self.cb_codec, 1)
        root.addLayout(row_fmt)

        row_enc = QHBoxLayout()
        self.lbl_crf = QLabel(I18N.t("质量 CRF"))
        row_enc.addWidget(self.lbl_crf)
        self.sp_crf = QSpinBox()
        self.sp_crf.setRange(14, 32)
        self.sp_crf.setValue(21)
        self.sp_crf.setToolTip(I18N.t("越小越清晰、文件越大"))
        row_enc.addWidget(self.sp_crf)
        self.lbl_preset = QLabel(I18N.t("编码预设"))
        row_enc.addWidget(self.lbl_preset)
        self.cb_preset = QComboBox()
        for key, label in PRESETS:
            self.cb_preset.addItem(I18N.t(label), key)
        row_enc.addWidget(self.cb_preset, 1)
        root.addLayout(row_enc)

        # 输出
        root.addWidget(QLabel(I18N.t("输出文件")))
        row = QHBoxLayout()
        self.ed_out = QLineEdit(default_out)
        row.addWidget(self.ed_out, 1)
        btn = QPushButton(I18N.t("浏览…"))
        btn.clicked.connect(self._browse)
        row.addWidget(btn)
        root.addLayout(row)

        # 区间
        root.addWidget(QLabel(I18N.t("导出区间（m:ss.xx，留空 = 整首）")))
        row2 = QHBoxLayout()
        self.ed_start = QLineEdit(fmt_t(0))
        self.ed_start.setPlaceholderText("0:00.00")
        self.ed_end = QLineEdit(fmt_t(duration))
        self.ed_end.setPlaceholderText(I18N.t("整首"))
        row2.addWidget(QLabel(I18N.t("从")))
        row2.addWidget(self.ed_start, 1)
        row2.addWidget(QLabel(I18N.t("到")))
        row2.addWidget(self.ed_end, 1)
        root.addLayout(row2)

        row3 = QHBoxLayout()
        for text, fn in ((I18N.t("整首"), self._set_whole), (I18N.t("当前 → 末尾"), self._set_from_now),
                         (I18N.t("当前起 12s 试看"), self._set_12s)):
            b = QPushButton(text)
            b.clicked.connect(lambda _=False, f=fn: f())
            row3.addWidget(b)
        row3.addStretch(1)
        root.addLayout(row3)

        # 队列
        root.addWidget(QLabel(I18N.t("队列")))
        self.lst = QListWidget()
        self.lst.setMinimumHeight(110)
        root.addWidget(self.lst, 1)
        row4 = QHBoxLayout()
        b_add = QPushButton(I18N.t("加入队列"))
        b_add.clicked.connect(self._add_job)
        b_del = QPushButton(I18N.t("移除选中"))
        b_del.clicked.connect(self._del_job)
        row4.addWidget(b_add)
        row4.addWidget(b_del)
        row4.addStretch(1)
        self.lbl_hint = QLabel("")
        self.lbl_hint.setObjectName("Status")
        row4.addWidget(self.lbl_hint)
        root.addLayout(row4)

        # 底部
        row5 = QHBoxLayout()
        row5.addStretch(1)
        b_cancel = QPushButton(I18N.t("取消"))
        b_cancel.clicked.connect(self.reject)
        b_ok = QPushButton(I18N.t("开始导出"))
        b_ok.setObjectName("Primary")
        b_ok.clicked.connect(self._start)
        row5.addWidget(b_cancel)
        row5.addWidget(b_ok)
        root.addLayout(row5)

        self.cur_t = float(cur_t)
        self._out_default = default_out
        self.cb_fmt.currentIndexChanged.connect(self._on_fmt_changed)
        self._on_fmt_changed()

    # ---------- 格式联动 ----------
    def _fmt(self):
        return self.cb_fmt.currentData() or "mp4"

    def _on_fmt_changed(self, *_):
        fmt = self._fmt()
        is_mp4 = fmt == "mp4"
        for w in (self.lbl_codec, self.cb_codec, self.lbl_crf, self.sp_crf, self.lbl_preset, self.cb_preset):
            w.setVisible(is_mp4)
        out = (self.ed_out.text() or "").strip()
        stem, _ext = os.path.splitext(out)
        if fmt == "gif":
            self.ed_out.setText(stem + ".gif")
        elif fmt == "frames":
            self.ed_out.setText(stem if stem else os.path.join(os.path.expanduser("~"), "Videos", "beatsync-frames"))
        elif out.lower().endswith((".gif",)) or (not os.path.splitext(out)[1]):
            self.ed_out.setText(stem + ".mp4")

    # ---------- 快捷区间 ----------
    def _set_whole(self):
        self.ed_start.setText(fmt_t(0))
        self.ed_end.setText(fmt_t(self.duration))

    def _set_from_now(self):
        self.ed_start.setText(fmt_t(self.cur_t))
        self.ed_end.setText(fmt_t(self.duration))

    def _set_12s(self):
        self.ed_start.setText(fmt_t(self.cur_t))
        self.ed_end.setText(fmt_t(min(self.duration, self.cur_t + 12)))

    # ---------- 队列 ----------
    def _job_from_fields(self):
        start = parse_t(self.ed_start.text(), 0.0)
        end = parse_t(self.ed_end.text(), self.duration)
        if start is None or end is None:
            self.lbl_hint.setText(I18N.t("时间格式不对，用 m:ss.xx"))
            return None
        start = max(0.0, min(self.duration, start))
        end = max(0.0, min(self.duration, end))
        if end - start < 0.2:
            self.lbl_hint.setText(I18N.t("区间至少要 0.2 秒"))
            return None
        out = (self.ed_out.text() or "").strip()
        if not out:
            self.lbl_hint.setText(I18N.t("先选输出位置"))
            return None
        fmt = self._fmt()
        stem, ext = os.path.splitext(out)
        if fmt == "mp4" and ext.lower() != ".mp4":
            out = stem + ".mp4"
        elif fmt == "gif" and ext.lower() != ".gif":
            out = stem + ".gif"
        elif fmt == "frames":
            out = out if not ext.lower() in (".mp4", ".gif", ".png") else stem
        use = out
        n = 2
        while any(os.path.abspath(j["out"]) == os.path.abspath(use) for j in self.jobs):
            if fmt == "frames":
                use = "%s-%d" % (use, n)
            else:
                use = "%s-%d%s" % (stem, n, ext)
            n += 1
        job = {"out": use, "start": start, "end": end, "format": fmt}
        if fmt == "mp4":
            job.update({"codec": self.cb_codec.currentData() or "h264",
                        "crf": int(self.sp_crf.value()),
                        "preset": self.cb_preset.currentData() or "veryfast"})
        return job

    def _add_job(self):
        job = self._job_from_fields()
        if not job:
            return
        self.jobs.append(job)
        label = "[%s] %s   %s → %s" % (job["format"], os.path.basename(job["out"]),
                                       fmt_t(job["start"]), fmt_t(job["end"]))
        self.lst.addItem(QListWidgetItem(label))
        self.lbl_hint.setText(I18N.t("已加入队列（%d）") % len(self.jobs))
        # 下一段默认接在上一段后面，方便连续导出
        self.ed_out.setText(self._next_out(job["out"]))
        self.ed_start.setText(fmt_t(job["end"]))

    def _del_job(self):
        k = self.lst.currentRow()
        if 0 <= k < len(self.jobs):
            self.jobs.pop(k)
            self.lst.takeItem(k)
            self.lbl_hint.setText(I18N.t("队列（%d）") % len(self.jobs))

    def _next_out(self, path):
        stem, ext = os.path.splitext(path)
        n = 2
        cand = path
        while any(os.path.abspath(j["out"]) == os.path.abspath(cand) for j in self.jobs):
            cand = "%s-%d%s" % (stem, n, ext)
            n += 1
        return cand

    def _browse(self):
        fmt = self._fmt()
        start = self.ed_out.text() or self._out_default
        if fmt == "frames":
            d = QFileDialog.getExistingDirectory(self, I18N.t("选择 PNG 序列输出目录"),
                                                 os.path.dirname(start) or os.path.expanduser("~"))
            if d:
                self.ed_out.setText(os.path.join(d, "beatsync-frames"))
            return
        label = "MP4 (*.mp4)" if fmt == "mp4" else "GIF (*.gif)"
        path, _ = QFileDialog.getSaveFileName(self, I18N.t("导出 ") + fmt.upper(), start, label)
        if path:
            self.ed_out.setText(path)

    # ---------- 开始 ----------
    def _start(self):
        if not self.jobs:
            job = self._job_from_fields()
            if not job:
                return
            self.jobs.append(job)
        self.accept()
