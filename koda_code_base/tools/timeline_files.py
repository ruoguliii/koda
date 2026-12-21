"""Name and choose Koda timeline snapshots without changing the active clip on cancel."""
from datetime import datetime
import json
from pathlib import Path

from PySide6 import QtWidgets as W
from PySide6.QtCore import Qt

if __package__:
    from .koda_i18n import display_name, t
else:
    from koda_i18n import display_name, t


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
        self.cancel = W.QPushButton(t('取消', 'Cancel'))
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
        super().__init__(parent, t('保存时间轴', 'Save timeline'), t('保存', 'Save'))
        self.lib = lib
        self.setFixedWidth(470)
        heading = W.QHBoxLayout()
        title = W.QLabel(t('动画名称', 'Clip name'))
        title.setObjectName('section')
        heading.addWidget(title)
        heading.addStretch()
        seconds = lib.duration_ms/1000
        frames, blinks = len(lib.frames), len(lib.blinks)
        keys = 'keyframe' if frames == 1 else 'keyframes'
        events = 'blink' if blinks == 1 else 'blinks'
        details = W.QLabel(t(f'{seconds:.2f} 秒   ·   {frames} 帧   ·   {blinks} 次眨眼',
                             f'{seconds:.2f} s   ·   {frames} {keys}   ·   {blinks} {events}'))
        details.setObjectName('pairReadout')
        heading.addWidget(details)
        self.body.addLayout(heading)
        self.name = W.QLineEdit()
        self.name.setAccessibleName(title.text())
        self.name.setPlaceholderText(t('输入名称，例如「好奇地眨眼」', 'Enter a name, e.g. Curious blink'))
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
        self.status.setText(t('保存到 user/timelines 文件夹。同名时会自动编号，保留原文件。',
                              'Clips are saved in user/timelines. Duplicate names get a number to keep the original file.'))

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
            return t('{:.2f} 秒', '{:.2f} s').format(data['duration_ms']/1000), str(len(data['frames']))
        except (OSError, ValueError, KeyError, TypeError, RecursionError, OverflowError):
            pass
    return '—', '—'


class OpenClipDialog(_ClipDialog):
    def __init__(self, parent, lib):
        super().__init__(parent, t('打开时间轴', 'Open timeline'), t('打开', 'Open'))
        self.folder = lib.path.parent / 'timelines'
        self.setMinimumSize(540, 290)
        self.resize(655, 370)
        self.list = W.QTreeWidget()
        self.list.setAccessibleName(t('已保存的时间轴', 'Saved timelines'))
        self.list.setRootIsDecorated(False)
        self.list.setUniformRowHeights(True)
        self.list.setHeaderLabels(t(['动画名称', '时长', '帧数', '修改时间'],
                                    ['Clip name', 'Duration', 'Keyframes', 'Modified']))
        header = self.list.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, W.QHeaderView.Stretch)
        for column, width in ((1, 105), (2, t(65, 95)), (3, 160)):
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
            title = display_name(path.stem) if path.stem.startswith(('01_', '02_', '03_', 'V2_')) else path.stem
            item = W.QTreeWidgetItem([title, *_summary(path, stat.st_size), modified])
            item.setData(0, Qt.UserRole, str(path))
            item.setToolTip(0, str(path))
            self.list.addTopLevelItem(item)
        if rows:
            self.list.setCurrentItem(self.list.topLevelItem(0))
        else:
            self.list.hide()
            self.setFixedSize(460, 145)
            empty = W.QLabel(t('尚未找到已保存的时间轴。可点击「浏览文件」选择动画。',
                               'No saved timelines yet. Click Browse to choose a file.'))
            empty.setWordWrap(True)
            self.body.addWidget(empty)
        self.ok.setEnabled(bool(rows))
        self.list.itemDoubleClicked.connect(self.accept)
        self.browse = W.QPushButton(t('浏览文件…', 'Browse…'))
        self.browse.setObjectName('outline')
        self.browse.setCursor(Qt.PointingHandCursor)
        self.browse.setAutoDefault(False)
        self.browse.clicked.connect(self.pick_file)
        self.actions.insertWidget(0, self.browse)
        self.body.addLayout(self.actions)
        self.list.setFocus()

    def pick_file(self):
        start = self.folder if self.folder.is_dir() else self.folder.parent
        # Keep the inspector language even when Windows uses another locale.
        picker = W.QFileDialog(self, self.windowTitle())
        picker.setOption(W.QFileDialog.DontUseNativeDialog)
        picker.setFileMode(W.QFileDialog.ExistingFile)
        picker.setDirectory(str(start))
        picker.setNameFilter(t('Koda 时间轴 (*.json)', 'Koda timeline (*.json)'))
        picker.setLabelText(W.QFileDialog.LookIn, t('查找范围', 'Look in'))
        picker.setLabelText(W.QFileDialog.FileType, t('文件类型', 'File type'))
        if picker.exec() == W.QDialog.Accepted and picker.selectedFiles():
            self.path = Path(picker.selectedFiles()[0])
            super().accept()
        picker.deleteLater()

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
