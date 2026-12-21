"""Name and choose Koda timeline snapshots without changing the active clip on cancel."""
from datetime import datetime
import json
from pathlib import Path

from PySide6 import QtWidgets as W
from PySide6.QtCore import Qt


class _ClipDialog(W.QDialog):
    def __init__(self, parent, title, action):
        super().__init__(parent)
        self.path = None
        self.setWindowTitle(title)
        self.setStyleSheet("""
            QDialog {background:white;}
            QTreeWidget {background:white;border:1px solid #dce6ec;border-radius:6px;
                         outline:none;selection-background-color:#e0f4ef;selection-color:#05665e;}
            QTreeWidget::item {height:34px;padding:0 7px;}
            QTreeWidget::item:hover:!selected {background:#f2f7fa;}
            QHeaderView::section {border:0;background:#f2f6f9;color:#52687a;
                                  padding:6px 8px;font-size:13px;}
        """)
        self.body = W.QVBoxLayout(self)
        self.body.setContentsMargins(20, 18, 20, 17)
        self.body.setSpacing(12)
        self.actions = W.QHBoxLayout()
        self.actions.setSpacing(8)
        self.actions.addStretch()
        self.cancel = W.QPushButton('取消')
        self.cancel.setObjectName('outline')
        self.cancel.setAutoDefault(False)
        self.cancel.clicked.connect(self.reject)
        self.ok = W.QPushButton(action)
        self.ok.setObjectName('play')
        self.ok.setDefault(True)
        self.ok.clicked.connect(self.accept)
        for button in (self.cancel, self.ok):
            button.setMinimumSize(76, 34)
            button.setCursor(Qt.PointingHandCursor)
            self.actions.addWidget(button)


class SaveClipDialog(_ClipDialog):
    def __init__(self, parent, lib):
        super().__init__(parent, '保存时间轴', '保存')
        self.lib = lib
        self.setFixedWidth(430)
        heading = W.QHBoxLayout()
        title = W.QLabel('动画名称')
        title.setObjectName('section')
        heading.addWidget(title)
        heading.addStretch()
        details = W.QLabel(f'{lib.duration_ms/1000:.2f} 秒   ·   {len(lib.frames)} 帧   ·   {len(lib.blinks)} 次眨眼')
        details.setObjectName('pairReadout')
        heading.addWidget(details)
        self.body.addLayout(heading)
        self.name = W.QLineEdit()
        self.name.setAccessibleName('动画名称')
        self.name.setPlaceholderText('输入名称，例如「好奇地眨眼」')
        self.name.setMinimumHeight(36)
        self.body.addWidget(self.name)
        self.status = W.QLabel()
        self.status.setObjectName('hint')
        self.status.setTextFormat(Qt.PlainText)
        self.status.setWordWrap(True)
        self.body.addWidget(self.status)
        self.body.addLayout(self.actions)
        self.name.textChanged.connect(self.update_hint)
        self.update_hint()
        self.name.setFocus()

    def update_hint(self):
        self.ok.setEnabled(bool(self.name.text().strip()))
        self.status.setStyleSheet('')
        self.status.setText('保存到 user/timelines 文件夹。同名时会自动编号，保留原文件。')

    def accept(self):
        try:
            self.path = self.lib.save_snapshot(self.name.text().strip())
        except (OSError, ValueError) as exc:
            self.status.setStyleSheet('color:#ae4422;')
            self.status.setText(str(exc))
            self.name.setFocus()
            self.name.selectAll()
            return
        super().accept()


def _summary(path, size):
    # Metadata only. Opening an archive still requires full library validation.
    if size <= 2_000_000:
        try:
            data = json.loads(path.read_bytes())
            return f"{data['duration_ms']/1000:.2f} 秒", str(len(data['frames']))
        except (OSError, ValueError, KeyError, TypeError, RecursionError, OverflowError):
            pass
    return '—', '—'


class OpenClipDialog(_ClipDialog):
    def __init__(self, parent, lib):
        super().__init__(parent, '打开时间轴', '打开')
        self.folder = lib.path.parent / 'timelines'
        self.setMinimumSize(540, 290)
        self.resize(655, 370)
        self.list = W.QTreeWidget()
        self.list.setAccessibleName('已保存的时间轴')
        self.list.setRootIsDecorated(False)
        self.list.setUniformRowHeights(True)
        self.list.setHeaderLabels(['动画名称', '时长', '帧数', '修改时间'])
        header = self.list.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, W.QHeaderView.Stretch)
        for column, width in ((1,105), (2,65), (3,155)):
            self.list.setColumnWidth(column, width)
        self.body.addWidget(self.list)
        rows = []
        for path in self.folder.glob('*.json'):
            try:
                if path.is_file():
                    rows.append((path, path.stat()))
            except OSError:
                # One disappearing file must not hide the remaining versions.
                continue
        for path, stat in sorted(rows, key=lambda pair: pair[1].st_mtime_ns, reverse=True):
            modified = datetime.fromtimestamp(stat.st_mtime).strftime('%Y-%m-%d %H:%M')
            item = W.QTreeWidgetItem([path.stem, *_summary(path, stat.st_size), modified])
            item.setData(0, Qt.UserRole, str(path))
            item.setToolTip(0, str(path))
            self.list.addTopLevelItem(item)
        if rows:
            self.list.setCurrentItem(self.list.topLevelItem(0))
        else:
            self.list.hide()
            self.setFixedSize(460, 145)
            self.body.addWidget(W.QLabel('尚未找到已保存的时间轴。可点击「浏览文件」选择动画。'))
        self.ok.setEnabled(bool(rows))
        self.list.itemDoubleClicked.connect(self.accept)
        self.browse = W.QPushButton('浏览文件…')
        self.browse.setObjectName('outline')
        self.browse.setCursor(Qt.PointingHandCursor)
        self.browse.setAutoDefault(False)
        self.browse.clicked.connect(self.pick_file)
        self.actions.insertWidget(0, self.browse)
        self.body.addLayout(self.actions)
        self.list.setFocus()

    def pick_file(self):
        start = self.folder if self.folder.is_dir() else self.folder.parent
        path, _ = W.QFileDialog.getOpenFileName(self, '打开时间轴', str(start), 'Koda 时间轴 (*.json)')
        if path:
            self.path = Path(path)
            super().accept()

    def accept(self):
        item = self.list.currentItem()
        if item:
            self.path = Path(item.data(0, Qt.UserRole))
            super().accept()


def _choose(dialog):
    try:
        return dialog.path if dialog.exec() == W.QDialog.Accepted else None
    finally:
        dialog.deleteLater()


def save_named(parent, lib):
    return _choose(SaveClipDialog(parent, lib))


def choose_clip(parent, lib):
    return _choose(OpenClipDialog(parent, lib))
