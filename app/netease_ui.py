"""网易云歌词相关的后台线程与选择对话框（从 gui.py 拆出的独立模块）。"""

import i18n as I18N
from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QPushButton, QVBoxLayout)

import lyrics_netease as lnet


class NeteaseWorker(QThread):
    """后台按「歌名 + 歌手」找歌词，避免搜网时卡住界面。"""

    found = Signal(object, object, str)  # rows, meta, audio_path

    def __init__(self, title, artist, duration, audio_path, parent=None):
        super().__init__(parent)
        self.title = title
        self.artist = artist
        self.duration = duration
        self.audio_path = audio_path

    def run(self):
        rows, meta = [], None
        try:
            rows, meta = lnet.fetch_for_track(self.title, self.artist, self.duration)
        except Exception:  # noqa: BLE001 - 网络失败就当没找到
            rows, meta = [], None
        self.found.emit(rows or [], meta or {}, self.audio_path)


# 后台线程对象要留住引用，否则 Python GC 掉 QThread 会崩
_NET_THREADS: list = []


class NeteaseSearchWorker(QThread):
    """对话框里的关键词搜索（原来在 UI 线程同步跑，最多会卡 12s）。"""

    result = Signal(object, str)  # rows, error

    def __init__(self, query, limit=12, parent=None):
        super().__init__(parent)
        self.query = query
        self.limit = limit

    def run(self):
        try:
            self.result.emit(lnet.search(self.query, self.limit), "")
        except Exception as e:  # noqa: BLE001
            self.result.emit([], str(e))


class NeteaseFetchWorker(QThread):
    """按 song_id 取歌词（+翻译），避免"正在取歌词…"时界面冻住。"""

    result = Signal(object, str)  # rows, error

    def __init__(self, song_id, duration=None, parent=None):
        super().__init__(parent)
        self.song_id = song_id
        self.duration = duration

    def run(self):
        try:
            self.result.emit(lnet.fetch_rows(self.song_id, self.duration), "")
        except Exception as e:  # noqa: BLE001
            self.result.emit([], str(e))


class NeteaseDialog(QDialog):
    """输入歌名/歌手 → 列出网易云候选 → 选一条导入。"""

    def __init__(self, parent, query: str):
        super().__init__(parent)
        self.setWindowTitle(I18N.t("从网易云获取歌词"))
        self.resize(620, 460)
        self.chosen = None
        self._rows = []

        v = QVBoxLayout(self)
        row = QHBoxLayout()
        self.edit = QLineEdit(query)
        self.edit.setPlaceholderText(I18N.t("歌名 或 歌名 歌手，例如：Mood 24kGoldn"))
        self.btn_search = QPushButton(I18N.t("搜索"))
        row.addWidget(self.edit, 1)
        row.addWidget(self.btn_search)
        v.addLayout(row)

        self.list = QListWidget()
        self.list.setAlternatingRowColors(True)
        v.addWidget(self.list, 1)

        self.status = QLabel(I18N.t("回车搜索；双击结果或选中后点「导入」"))
        self.status.setObjectName("Hint")
        v.addWidget(self.status)

        btns = QHBoxLayout()
        btns.addStretch(1)
        self.btn_ok = QPushButton(I18N.t("导入"))
        self.btn_ok.setObjectName("Primary")
        self.btn_cancel = QPushButton(I18N.t("取消"))
        btns.addWidget(self.btn_ok)
        btns.addWidget(self.btn_cancel)
        v.addLayout(btns)

        self.btn_search.clicked.connect(self.do_search)
        self.edit.returnPressed.connect(self.do_search)
        self.btn_ok.clicked.connect(self.accept)
        self.btn_cancel.clicked.connect(self.reject)
        self.list.itemDoubleClicked.connect(lambda _: self.accept())

    def do_search(self):
        q = self.edit.text().strip()
        if not q:
            return
        if getattr(self, "_search", None) is not None and self._search.isRunning():
            return
        self.status.setText(I18N.t("搜索中…"))
        self.list.clear()
        self._rows = []
        self.btn_search.setEnabled(False)
        self._search = NeteaseSearchWorker(q, 12)
        _NET_THREADS.append(self._search)
        self._search.result.connect(self._on_search)
        self._search.finished.connect(
            lambda: _NET_THREADS.remove(self._search) if self._search in _NET_THREADS else None)
        self._search.start()

    def _on_search(self, rows, err):
        self.btn_search.setEnabled(True)
        if err:
            self.status.setText(I18N.t("搜索失败：%s") % err)
            return
        self._rows = rows
        for r in rows:
            dur = r.get("duration") or 0
            item = QListWidgetItem(f"{r['name']}  —  {r['artists']}   ·  {r.get('album') or '—'}   {int(dur // 60)}:{int(dur % 60):02d}")
            self.list.addItem(item)
        self.status.setText((I18N.t("找到 %d 条，双击选择") % len(rows)) if rows else I18N.t("没有结果，换个关键词试试"))
        if rows:
            self.list.setCurrentRow(0)

    def accept(self):
        idx = self.list.currentRow()
        if idx < 0 or idx >= len(self._rows):
            self.status.setText(I18N.t("先选一条结果"))
            return
        self.chosen = self._rows[idx]
        super().accept()
