"""两个编辑对话框：分段/分镜、歌词逐行编辑。"""
import math
import os


from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QColorDialog
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QPushButton, QSpinBox, QTableWidget, QTableWidgetItem, QVBoxLayout)

import i18n as I18N

LAYOUTS = [("", I18N.t("跟随全局")), ("bauhaus", I18N.t("包豪斯")), ("vhs", I18N.t("录像带")),
           ("hud", "HUD"), ("zine", I18N.t("拼贴")), ("minimal", I18N.t("极简")), ("swiss", I18N.t("瑞士网格")),
           ("editorial", I18N.t("杂志排版")), ("brutal", I18N.t("粗野大字"))]
PALETTES = [("", I18N.t("跟随全局")), ("classic", I18N.t("经典")), ("neon", I18N.t("霓虹")),
            ("acid", I18N.t("酸性")), ("mono", I18N.t("黑白")), ("tape", I18N.t("磁带"))]


class _ReorderTable(QTableWidget):
    """支持按行拖拽排序的表格：只发信号，由对话框重建行（单元格里是下拉框，Qt 自带的 InternalMove 搬不动控件）。"""
    movedRow = Signal(int, int)

    def __init__(self, rows, cols, parent=None):
        super().__init__(rows, cols, parent)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(True)
        self.setDragDropMode(QAbstractItemView.DragDrop)
        self.setSelectionBehavior(QAbstractItemView.SelectRows)

    def dropEvent(self, e):  # noqa: N802
        idx = self.indexAt(e.position().toPoint())
        dst = idx.row() if idx.isValid() else self.rowCount() - 1
        self.movedRow.emit(self.currentRow(), dst)
        e.acceptProposedAction()


class SectionsDialog(QDialog):
    def __init__(self, sections, period, duration, parent=None, layers_editor=None, time_provider=None):
        super().__init__(parent)
        self.setWindowTitle(I18N.t("分段 / 分镜"))
        self.resize(760, 460)
        self._period = max(0.1, float(period))
        self._duration = max(1.0, float(duration))
        self._layers_editor = layers_editor if callable(layers_editor) else None
        self._time_provider = time_provider if callable(time_provider) else None
        self._loading = True
        v = QVBoxLayout(self)
        tip = QLabel(I18N.t("从「起始秒」起切换版式/配色；留空=跟随全局。拖动行可换顺序（时间段不变，只换视觉）。"))
        tip.setWordWrap(True)
        v.addWidget(tip)

        self.table = _ReorderTable(0, 4, self)
        self.table.setHorizontalHeaderLabels([I18N.t("起始秒"), I18N.t("版式"), I18N.t("配色"), I18N.t("特效")])
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setColumnWidth(0, 100)
        self.table.setColumnWidth(1, 190)
        self.table.setColumnWidth(2, 170)
        self.table.movedRow.connect(self._on_row_moved)
        v.addWidget(self.table, 1)

        row = QHBoxLayout()
        b_add = QPushButton(I18N.t("添加行"))
        b_add.clicked.connect(lambda: self._add_row(self._next_start()))
        b_del = QPushButton(I18N.t("删除行"))
        b_del.clicked.connect(self._del_row)
        b_clear = QPushButton(I18N.t("清空"))
        b_clear.clicked.connect(lambda: self.table.setRowCount(0))
        b_split = QPushButton(I18N.t("在播放头分割"))
        b_split.setToolTip(I18N.t("按当前播放位置切一段，沿用所在段的版式/配色/特效"))
        b_split.clicked.connect(self._split_at_playhead)
        row.addWidget(b_add); row.addWidget(b_del); row.addWidget(b_clear); row.addWidget(b_split)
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
            self._add_row(float(sec.get("start", 0)), sec.get("style") or "",
                          sec.get("palette") or "", sec.get("layers"))
        self._loading = False

    def _split_at_playhead(self):
        if not self._time_provider:
            return
        try:
            t = float(self._time_provider())
        except Exception:  # noqa: BLE001
            return
        t = round(max(0.0, min(t, self._duration)), 2)
        if self.table.rowCount() == 0:
            self._add_row(t)
            return
        rows = []
        for r in range(self.table.rowCount()):
            scb = self.table.cellWidget(r, 1)
            pcb = self.table.cellWidget(r, 2)
            cl = self.table.cellWidget(r, 3)
            custom = bool(cl and cl.currentData() == "custom")
            layers = self.table.item(r, 0).data(Qt.UserRole) if custom else None
            rows.append((self._row_start(r),
                         scb.currentData() if scb else "",
                         pcb.currentData() if pcb else "",
                         dict(layers) if isinstance(layers, dict) and layers else None))
        if any(abs(s0 - t) < 0.05 for s0, _a, _b, _c in rows):
            return
        src = None
        for s0, st, pa, ly in sorted(rows):
            if s0 <= t + 1e-6:
                src = (st, pa, ly)
        st, pa, ly = src or ("", "", None)
        rows.append((t, st, pa, ly))
        rows.sort(key=lambda x: x[0])
        self.table.setRowCount(0)
        for s0, st, pa, ly in rows:
            self._add_row(s0, st or "", pa or "", dict(ly) if ly else None)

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

    def _add_row(self, start=0.0, style="", palette="", layers=None):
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

        cl = QComboBox()
        cl.addItem(I18N.t("跟随全局"), "")
        cl.addItem(I18N.t("自定义"), "custom")
        cl.setEnabled(self._layers_editor is not None)
        if layers:
            cl.setCurrentIndex(1)
            self.table.item(r, 0).setData(Qt.UserRole, dict(layers))
        cl.activated.connect(lambda _i, cb=cl: self._edit_layers(self._row_of(cb)))
        self.table.setCellWidget(r, 3, cl)

    def _rows_data(self):
        out = []
        for r in range(self.table.rowCount()):
            scb = self.table.cellWidget(r, 1)
            pcb = self.table.cellWidget(r, 2)
            cl = self.table.cellWidget(r, 3)
            custom = bool(cl and cl.currentData() == "custom")
            layers = self.table.item(r, 0).data(Qt.UserRole) if custom else None
            out.append({"start": self._row_start(r),
                        "style": scb.currentData() if scb else "",
                        "palette": pcb.currentData() if pcb else "",
                        "layers": dict(layers) if isinstance(layers, dict) and layers else None})
        return out

    def _fill_rows(self, rows):
        self.table.setRowCount(0)
        for row in rows:
            self._add_row(row["start"], row["style"] or "", row["palette"] or "", row.get("layers"))

    def _on_row_moved(self, src, dst):
        rows = self._rows_data()
        if not rows or src < 0 or src >= len(rows) or src == dst:
            return
        dst = max(0, min(dst, len(rows) - 1))
        row = rows.pop(src)
        rows.insert(dst, row)
        # 时间段不动，只把视觉按新顺序套到这些时间点上
        starts = sorted(r["start"] for r in rows)
        for row, st in zip(rows, starts):
            row["start"] = st
        self._fill_rows(rows)

    def _row_of(self, widget):
        for r in range(self.table.rowCount()):
            if self.table.cellWidget(r, 3) is widget:
                return r
        return -1

    def _edit_layers(self, row):
        if not self._layers_editor or row < 0:
            return
        cl = self.table.cellWidget(row, 3)
        if cl is None:
            return
        if cl.currentData() != "custom":
            cl.setCurrentIndex(0)
            return
        base = self.table.item(row, 0).data(Qt.UserRole)
        result = self._layers_editor(base)
        if result is None:
            if not base:
                cl.setCurrentIndex(0)
            return
        self.table.item(row, 0).setData(Qt.UserRole, dict(result))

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
            cl = self.table.cellWidget(r, 3)
            custom = cl.currentData() == "custom" if cl else False
            item = {"start": round(t, 3), "style": style or "", "palette": palette or ""}
            if custom:
                layers = self.table.item(r, 0).data(Qt.UserRole)
                if isinstance(layers, dict) and layers:
                    item["layers"] = layers
            out.append(item)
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
        b_m = QPushButton(I18N.t("行 -0.1s"))
        b_m.clicked.connect(lambda: self._nudge(-0.1))
        b_p = QPushButton(I18N.t("行 +0.1s"))
        b_p.clicked.connect(lambda: self._nudge(0.1))
        for b in (b_add, b_del, b_up, b_dn, b_now, b_m, b_p):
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

    def _nudge(self, delta):
        r = self.table.currentRow()
        if r < 0:
            return
        t = max(0.0, round(self._row_t(r) + delta, 2))
        self.table.setItem(r, 0, QTableWidgetItem(f"{t:.2f}"))
        self.table.setCurrentCell(r, 0)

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


DEFAULT_COLORS = ["#F1E9DA", "#111111", "#E03C31", "#F2B705"]


class CustomPaletteDialog(QDialog):
    """自定义配色：纸/墨/强调/次强调，可从封面提取。"""

    def __init__(self, colors, cover_path=None, parent=None, gradient=None, gradient_angle=0.0):
        super().__init__(parent)
        self.setWindowTitle(I18N.t("自定义配色"))
        self.resize(560, 400)
        self.colors = list(colors or [])[:4]
        while len(self.colors) < 4:
            self.colors.append(DEFAULT_COLORS[len(self.colors)])
        self._cover = cover_path
        self.gradient = [c for c in (gradient or []) if isinstance(c, str)][:4]
        self.gradient_angle = float(gradient_angle or 0.0)
        v = QVBoxLayout(self)
        tip = QLabel(I18N.t("四个颜色：纸色、墨色、强调色、次强调色。点色块改颜色，或从封面自动提取。"))
        tip.setWordWrap(True)
        v.addWidget(tip)

        row = QHBoxLayout()
        self._btns = []
        labels = [I18N.t("纸色"), I18N.t("墨色"), I18N.t("强调"), I18N.t("次强调")]
        for i in range(4):
            col = QVBoxLayout()
            b = QPushButton()
            b.setFixedSize(96, 64)
            b.clicked.connect(lambda _=False, idx=i: self._pick(idx))
            self._btns.append(b)
            col.addWidget(b)
            lab = QLabel(labels[i])
            lab.setAlignment(Qt.AlignCenter)
            col.addWidget(lab)
            row.addLayout(col)
        row.addStretch(1)
        v.addSpacing(8)
        v.addLayout(row)

        h = QHBoxLayout()
        self.btn_cover = QPushButton(I18N.t("从封面提取"))
        self.btn_cover.setEnabled(bool(self._cover))
        self.btn_cover.clicked.connect(self._from_cover)
        h.addWidget(self.btn_cover)
        if self._cover:
            h.addWidget(QLabel(I18N.t("封面：") + os.path.basename(self._cover)))
        h.addStretch(1)
        v.addLayout(h)

        # 多阶渐变（仅自定义配色生效）：2~4 个色阶 + 方向角
        gtip = QLabel(I18N.t("多阶渐变（可选）：打开后背景用渐变代替纯纸色，2–4 个色阶。"))
        gtip.setWordWrap(True)
        v.addSpacing(6)
        v.addWidget(gtip)
        grow = QHBoxLayout()
        self.btn_g_on = QCheckBox(I18N.t("启用渐变"))
        self.btn_g_on.setChecked(bool(self.gradient))
        grow.addWidget(self.btn_g_on)
        self._gbtns = []
        for i in range(4):
            b = QPushButton()
            b.setFixedSize(52, 34)
            b.clicked.connect(lambda _=False, idx=i: self._pick_stop(idx))
            self._gbtns.append(b)
            grow.addWidget(b)
        b_add = QPushButton("+")
        b_add.setFixedWidth(30)
        b_add.setToolTip(I18N.t("加一个色阶"))
        b_add.clicked.connect(lambda: self._nudge_stops(1))
        b_del = QPushButton("−")
        b_del.setFixedWidth(30)
        b_del.setToolTip(I18N.t("减一个色阶"))
        b_del.clicked.connect(lambda: self._nudge_stops(-1))
        grow.addWidget(b_add)
        grow.addWidget(b_del)
        grow.addSpacing(8)
        grow.addWidget(QLabel(I18N.t("角度")))
        self.spin_angle = QSpinBox()
        self.spin_angle.setRange(0, 360)
        self.spin_angle.setValue(int(self.gradient_angle))
        grow.addWidget(self.spin_angle)
        grow.addStretch(1)
        v.addLayout(grow)

        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel, parent=self)
        bb.button(QDialogButtonBox.Ok).setText(I18N.t("确定"))
        bb.button(QDialogButtonBox.Cancel).setText(I18N.t("取消"))
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)
        self._refresh()

    def _refresh(self):
        for i, b in enumerate(self._btns):
            c = self.colors[i]
            b.setStyleSheet("background:%s;border:2px solid #444;border-radius:8px;" % c)
            b.setToolTip(c)
        if not self.gradient:
            self.gradient = [self.colors[0], self.colors[2]]
        for i, b in enumerate(self._gbtns):
            if i < len(self.gradient):
                b.setVisible(True)
                b.setStyleSheet("background:%s;border:2px solid #666;border-radius:6px;" % self.gradient[i])
                b.setToolTip(self.gradient[i])
            else:
                b.setVisible(False)

    def _pick_stop(self, idx):
        cur = self.gradient[idx] if idx < len(self.gradient) else self.colors[0]
        c = QColorDialog.getColor(QColor(cur), self, I18N.t("选择渐变色"))
        if c.isValid():
            while len(self.gradient) <= idx:
                self.gradient.append(self.colors[0])
            self.gradient[idx] = c.name().upper()
            self._refresh()

    def _nudge_stops(self, d):
        if d > 0 and len(self.gradient) < 4:
            self.gradient.append(self.colors[2])
        elif d < 0 and len(self.gradient) > 2:
            self.gradient.pop()
        self._refresh()

    def result_gradient(self):
        if not self.btn_g_on.isChecked() or len(self.gradient) < 2:
            return [], 0.0
        return list(self.gradient)[:4], float(self.spin_angle.value())

    def _pick(self, idx):
        c = QColorDialog.getColor(QColor(self.colors[idx]), self, I18N.t("选择颜色"))
        if c.isValid():
            self.colors[idx] = c.name().upper()
            self._refresh()

    def _from_cover(self):
        if not self._cover:
            return
        try:
            import cover_palette as covpal
            cols = covpal.extract_palette(self._cover)
            if len(cols) >= 4:
                self.colors = cols[:4]
                self._refresh()
        except Exception:  # noqa: BLE001
            pass

    def result_colors(self):
        return list(self.colors)
