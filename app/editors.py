"""两个编辑对话框：分段/分镜、歌词逐行编辑。"""
import math

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QHBoxLayout,
                               QLabel, QPushButton, QSpinBox, QTableWidget, QTableWidgetItem,
                               QVBoxLayout)

import i18n as I18N

LAYOUTS = [("", I18N.t("跟随全局")), ("bauhaus", I18N.t("包豪斯")), ("vhs", I18N.t("录像带")),
           ("hud", "HUD"), ("zine", I18N.t("拼贴")), ("minimal", I18N.t("极简"))]
PALETTES = [("", I18N.t("跟随全局")), ("classic", I18N.t("经典")), ("neon", I18N.t("霓虹")),
            ("acid", I18N.t("酸性")), ("mono", I18N.t("黑白")), ("tape", I18N.t("磁带"))]


class SectionsDialog(QDialog):
    def __init__(self, sections, period, duration, parent=None):
        super().__init__(parent)
        self.setWindowTitle(I18N.t("分段 / 分镜"))
        self.resize(760, 460)
        self._period = max(0.1, float(period))
        self._duration = max(1.0, float(duration))
        v = QVBoxLayout(self)
        tip = QLabel(I18N.t("从「起始秒」起切换版式/配色；留空=跟随全局。适合按段落切换视觉。"))
        tip.setWordWrap(True)
        v.addWidget(tip)

        self.table = QTableWidget(0, 3, self)
        self.table.setHorizontalHeaderLabels([I18N.t("起始秒"), I18N.t("版式"), I18N.t("配色")])
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setColumnWidth(0, 110)
        self.table.setColumnWidth(1, 220)
        v.addWidget(self.table, 1)

        row = QHBoxLayout()
        b_add = QPushButton(I18N.t("添加行"))
        b_add.clicked.connect(lambda: self._add_row(self._next_start()))
        b_del = QPushButton(I18N.t("删除行"))
        b_del.clicked.connect(self._del_row)
        b_clear = QPushButton(I18N.t("清空"))
        b_clear.clicked.connect(lambda: self.table.setRowCount(0))
        row.addWidget(b_add); row.addWidget(b_del); row.addWidget(b_clear)
        row.addStretch(1)
        row.addWidget(QLabel(I18N.t("每")))
        self.spin_bars = QSpinBox(); self.spin_bars.setRange(1, 64); self.spin_bars.setValue(8)
        row.addWidget(self.spin_bars)
        row.addWidget(QLabel(I18N.t("小节生成")))
        b_gen = QPushButton(I18N.t("自动生成"))
        b_gen.clicked.connect(self._auto_generate)
        row.addWidget(b_gen)
        v.addLayout(row)

        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel, parent=self)
        bb.button(QDialogButtonBox.Ok).setText(I18N.t("确定"))
        bb.button(QDialogButtonBox.Cancel).setText(I18N.t("取消"))
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)

        for sec in sections or []:
            self._add_row(float(sec.get("start", 0)), sec.get("style") or "", sec.get("palette") or "")

    def _next_start(self):
        if self.table.rowCount() == 0:
            return 0.0
        last = self._row_start(self.table.rowCount() - 1)
        return round(last + self._period * 16.0, 2)

    def _row_start(self, r):
        it = self.table.item(r, 0)
        try:
            return float(it.text()) if it else 0.0
        except ValueError:
            return 0.0

    def _add_row(self, start=0.0, style="", palette=""):
        r = self.table.rowCount()
        self.table.insertRow(r)
        self.table.setItem(r, 0, QTableWidgetItem(f"{start:g}"))
        cb = QComboBox()
        for k, lab in LAYOUTS:
            cb.addItem(lab, k)
        cb.setCurrentIndex(max(0, [k for k, _ in LAYOUTS].index(style) if style in [k for k, _ in LAYOUTS] else 0))
        self.table.setCellWidget(r, 1, cb)
        cp = QComboBox()
        for k, lab in PALETTES:
            cp.addItem(lab, k)
        cp.setCurrentIndex(max(0, [k for k, _ in PALETTES].index(palette) if palette in [k for k, _ in PALETTES] else 0))
        self.table.setCellWidget(r, 2, cp)

    def _del_row(self):
        r = self.table.currentRow()
        if r >= 0:
            self.table.removeRow(r)

    def _auto_generate(self):
        step = self.spin_bars.value() * self._period * 4.0
        if step <= 0.05:
            return
        self.table.setRowCount(0)
        styles = ["bauhaus", "vhs", "hud", "zine", "minimal"]
        n = int(math.ceil(self._duration / step))
        for i in range(n):
            self._add_row(round(i * step, 2), styles[i % len(styles)], "")

    def result_sections(self):
        out = []
        for r in range(self.table.rowCount()):
            t = self._row_start(r)
            if t < 0:
                continue
            scb = self.table.cellWidget(r, 1)
            pcb = self.table.cellWidget(r, 2)
            style = scb.currentData() if scb else ""
            palette = pcb.currentData() if pcb else ""
            out.append({"start": round(t, 3), "style": style or "", "palette": palette or ""})
        out.sort(key=lambda x: x["start"])
        return out


class LyricsDialog(QDialog):
    def __init__(self, rows, current_t=None, parent=None):
        super().__init__(parent)
        self.setWindowTitle(I18N.t("编辑歌词"))
        self.resize(820, 560)
        self._current_t = current_t
        v = QVBoxLayout(self)
        tip = QLabel(I18N.t("时间单位秒；英文/中文都可留空（英文空则整行不显示）。改完会覆盖当前歌词。"))
        tip.setWordWrap(True)
        v.addWidget(tip)
        self.table = QTableWidget(0, 3, self)
        self.table.setHorizontalHeaderLabels([I18N.t("时间(s)"), "English", I18N.t("中文")])
        from PySide6.QtWidgets import QHeaderView
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.Fixed)
        self.table.setColumnWidth(0, 80)
        hh.setSectionResizeMode(1, QHeaderView.Stretch)
        hh.setSectionResizeMode(2, QHeaderView.Stretch)
        self.table.setColumnWidth(0, 100)
        self.table.horizontalHeader().setStretchLastSection(True)
        v.addWidget(self.table, 1)

        row = QHBoxLayout()
        b_add = QPushButton(I18N.t("添加"))
        b_add.clicked.connect(lambda: self._add_row(self._next_t()))
        b_del = QPushButton(I18N.t("删除"))
        b_del.clicked.connect(self._del_row)
        b_up = QPushButton(I18N.t("上移")); b_up.clicked.connect(lambda: self._move(-1))
        b_dn = QPushButton(I18N.t("下移")); b_dn.clicked.connect(lambda: self._move(1))
        b_now = QPushButton(I18N.t("按播放头"))
        b_now.clicked.connect(self._use_current)
        for b in (b_add, b_del, b_up, b_dn, b_now):
            row.addWidget(b)
        row.addStretch(1)
        text = I18N.t("共 %d 行") % (len(rows) if rows else 0)
        row.addWidget(QLabel(text))
        v.addLayout(row)

        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel, parent=self)
        bb.button(QDialogButtonBox.Ok).setText(I18N.t("确定"))
        bb.button(QDialogButtonBox.Cancel).setText(I18N.t("取消"))
        bb.accepted.connect(self.accept); bb.rejected.connect(self.reject)
        v.addWidget(bb)

        for r in rows or []:
            self._add_row(float(r.get("t", 0)), r.get("en", ""), r.get("zh", "") or "")

    def _next_t(self):
        if self.table.rowCount() == 0:
            return 0.0
        return round(self._row_t(self.table.rowCount() - 1) + 2.0, 2)

    def _row_t(self, r):
        it = self.table.item(r, 0)
        try:
            return float(it.text()) if it else 0.0
        except ValueError:
            return 0.0

    def _add_row(self, t=0.0, en="", zh=""):
        r = self.table.rowCount()
        self.table.insertRow(r)
        self.table.setItem(r, 0, QTableWidgetItem(f"{t:.2f}"))
        self.table.setItem(r, 1, QTableWidgetItem(en))
        self.table.setItem(r, 2, QTableWidgetItem(zh))

    def _del_row(self):
        r = self.table.currentRow()
        if r >= 0:
            self.table.removeRow(r)

    def _move(self, delta):
        r = self.table.currentRow()
        tgt = r + delta
        if r < 0 or tgt < 0 or tgt >= self.table.rowCount():
            return
        for c in range(3):
            a = self.table.takeItem(r, c); b = self.table.takeItem(tgt, c)
            self.table.setItem(r, c, b); self.table.setItem(tgt, c, a)
        self.table.setCurrentCell(tgt, 0)

    def _use_current(self):
        if not callable(self._current_t):
            return
        r = self.table.currentRow()
        if r < 0:
            self._add_row(float(self._current_t()))
        else:
            self.table.setItem(r, 0, QTableWidgetItem(f"{float(self._current_t()):.2f}"))

    def result_rows(self):
        out = []
        for r in range(self.table.rowCount()):
            t = self._row_t(r)
            en = (self.table.item(r, 1).text() if self.table.item(r, 1) else "").strip()
            zh = (self.table.item(r, 2).text() if self.table.item(r, 2) else "").strip()
            if not en and not zh:
                continue
            out.append({"t": round(max(0.0, t), 3), "en": en or zh, "zh": zh})
        out.sort(key=lambda x: x["t"])
        return out
