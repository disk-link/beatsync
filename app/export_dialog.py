"""导出对话框（v1.0）：输出路径 + 导出区间 + 队列。

一个「任务」= {out, start, end}。队列按顺序导出，方便一次丢进几首/几段。
"""

import i18n as I18N
import os

from PySide6.QtWidgets import (
    QDialog, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QPushButton, QVBoxLayout,
)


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
        self.resize(560, 430)
        self.duration = max(0.1, float(duration))
        self.jobs = []

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)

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
        if end - start < 1.0:
            self.lbl_hint.setText(I18N.t("区间至少要 1 秒"))
            return None
        out = (self.ed_out.text() or "").strip()
        if not out:
            self.lbl_hint.setText(I18N.t("先选输出文件"))
            return None
        stem, ext = os.path.splitext(out)
        use = out
        n = 2
        while any(os.path.abspath(j["out"]) == os.path.abspath(use) for j in self.jobs):
            use = "%s-%d%s" % (stem, n, ext)
            n += 1
        return {"out": use, "start": start, "end": end}

    def _add_job(self):
        job = self._job_from_fields()
        if not job:
            return
        self.jobs.append(job)
        label = "%s   %s → %s" % (os.path.basename(job["out"]), fmt_t(job["start"]), fmt_t(job["end"]))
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
        start = self._browse_start()
        path, _ = QFileDialog.getSaveFileName(self, I18N.t("导出 mp4"), start, "MP4 (*.mp4)")
        if path:
            self.ed_out.setText(path)

    def _browse_start(self):
        return self.ed_out.text() or os.path.expanduser("~/Videos/beatsync.mp4")

    # ---------- 开始 ----------
    def _start(self):
        if not self.jobs:
            job = self._job_from_fields()
            if not job:
                return
            self.jobs.append(job)
        self.accept()
