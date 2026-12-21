"""Expression recording, joint pairing and timeline widgets for the inspector."""
from bisect import bisect_left, bisect_right
from functools import partial
from time import perf_counter

from PySide6 import QtCore as C, QtGui as G, QtWidgets as W
from PySide6.QtCore import Qt

from pose_library import (EYES, PoseLibrary, eye_pose, DEFAULT_DURATION_MS,
                          MIN_DURATION_MS, MAX_DURATION_MS, MIN_BLINK_MS, DEFAULT_BLINK_MS)
from pose_track import ExpressionTile, PoseTrack, TimeField, BLINK_TILE
from blink_motion import BlinkDialog, KeyDialog, blink_pose, blink_stops
from pose_mirror import PAIRS
from timeline_files import choose_clip, save_named


def line(parent=None, spacing=6, margins=(0, 0, 0, 0), vertical=False):
    layout = (W.QVBoxLayout if vertical else W.QHBoxLayout)(parent)
    layout.setContentsMargins(*margins)
    layout.setSpacing(spacing)
    return layout


def button(title, fn, tip='', role='plain'):
    b = W.QPushButton(title)
    b.setObjectName(role)
    b.setToolTip(tip)
    b.setAutoDefault(False)
    b.setCursor(Qt.PointingHandCursor)
    if fn:
        b.clicked.connect(lambda: fn())
    return b


def label(title, role='hint'):
    w = W.QLabel(title)
    w.setObjectName(role)
    return w


def ask(parent, message):
    return W.QMessageBox.question(parent, 'Koda · 确认', message,
                                   W.QMessageBox.Yes | W.QMessageBox.No,
                                   W.QMessageBox.No) == W.QMessageBox.Yes


def warn(parent, exc):
    W.QMessageBox.warning(parent, 'Koda · 未保存', str(exc))


class Check(W.QCheckBox):
    """Add an explicit check mark to the inspector's solid checked indicator."""
    def paintEvent(self, event):
        super().paintEvent(event)
        if not self.isChecked():
            return
        opt = W.QStyleOptionButton()
        self.initStyleOption(opt)
        rect = self.style().subElementRect(W.QStyle.SE_CheckBoxIndicator, opt, self)
        pen = G.QPen(G.QColor('white'), 1.9, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        painter = G.QPainter(self)
        painter.setRenderHint(G.QPainter.Antialiasing)
        painter.setPen(pen)
        painter.translate(C.QRectF(rect).center())
        painter.drawPolyline(G.QPolygonF([C.QPointF(-4,0), C.QPointF(-1,3), C.QPointF(4,-3)]))
        painter.end()


class PairBar(W.QFrame):
    def __init__(self, ui):
        super().__init__()
        self.setObjectName('pairBar')
        self.ui = ui
        self.mode = 'off'
        bar = line(self, 14, (10, 7, 9, 8))
        self.mirror = Check('镜像')
        self.anti = Check('反相联动')
        self.mirror.setToolTip('左右对称运动，按各自装配轴向自动换算正负号。再点一次取消。')
        self.anti.setToolTip('与镜像动作相反。齿条按零点两侧的可用行程换算，眼睑按开合比例互补。')
        for toggle, mode in ((self.mirror, 'mirror'), (self.anti, 'anti')):
            toggle.setCursor(Qt.PointingHandCursor)
            toggle.toggled.connect(partial(self.toggle, mode))
            bar.addWidget(toggle)
        self.detail = label('双眼与双腿  ·  21 对', 'pairReadout')
        self.detail.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.detail.setSizePolicy(W.QSizePolicy.Ignored, W.QSizePolicy.Preferred)
        bar.addWidget(self.detail, 1)

    def toggle(self, mode, on):
        if on:
            other = self.mirror if mode == 'anti' else self.anti
            with C.QSignalBlocker(other):
                other.setChecked(False)
        self.mode = mode if on else 'off'
        self.refresh()

    def refresh(self):
        key = self.ui.selected
        text = '双眼与双腿  ·  21 对'
        if self.mode != 'off':
            text = '按装配方向对称' if self.mode == 'mirror' else '反向运动 · 眼睑互补'
            if key in PAIRS:
                peer = PAIRS[key][0]
                side = '右' if peer.startswith(('B_', 'right_')) else '左'
                name = self.ui.titles[peer].split('    ')[0].replace(' · ', '')
                text = f'{side}{name}   {self.ui.angles[peer]:+.2f}°'
            elif key:
                text = '此关节独立控制'
        self.detail.setText(text)


class Expressions(W.QFrame):
    """Sliders edit the live pose. Only Save or a named new copy writes it."""
    def __init__(self, ui):
        super().__init__()
        self.setObjectName('expressionPanel')
        self.ui = ui
        self.lib = ui.library
        self.writable = isinstance(self.lib, PoseLibrary)
        layout = line(self, 6, (9, 9, 9, 9), True)
        bar = line()
        layout.addLayout(bar)
        bar.addWidget(label('眼周表情', 'section'))
        self.combo = W.QComboBox()
        self.combo.setAccessibleName('眼周表情')
        self.combo.setPlaceholderText('选择表情')
        self.combo.setSizeAdjustPolicy(W.QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.combo.setMinimumContentsLength(3)
        self.combo.setSizePolicy(W.QSizePolicy.Ignored, W.QSizePolicy.Fixed)
        self.combo.currentIndexChanged.connect(self.choose)
        # Qt also emits activated on reselecting the current item.
        self.combo.activated.connect(self.reselect)
        bar.addWidget(self.combo, 1)
        self.save = button('保存', self.commit, '保存当前双眼，并同步所有引用这个表情的关键帧', 'saveExpression')
        self.new = button('新建', self.create, '为当前双眼姿态取一个新名称并保存', 'outline')
        self.delete = button('删除', self.remove, '删除所选表情，保留已有关键帧的动作', 'danger')
        self.more = button('···', None, '重命名或恢复内置表情', 'more')
        menu = W.QMenu(self)
        self.rename_action = menu.addAction('重命名', self.rename)
        menu.addAction('恢复 7 个内置表情', self.restore)
        self.more.setMenu(menu)
        for widget in (self.save, self.new, self.delete, self.more):
            bar.addWidget(widget)
            widget.setEnabled(self.writable)
        self.help = label('')
        layout.addWidget(self.help)
        self.reload(self.home_name())

    def home_name(self):
        # All-zero home is not necessarily the user's saved expression called 中位.
        neutral = self.lib.expressions.get('中位')
        return '中位' if neutral and not any(neutral.values()) else None

    def select_home(self):
        with C.QSignalBlocker(self.combo):
            self.combo.setCurrentIndex(self.combo.findText(self.home_name() or ''))
        self.sync()

    def choose(self, index):
        if index == self.blink_index:
            # A blink is a momentary action. Keep the prior expression selected.
            with C.QSignalBlocker(self.combo):
                self.combo.setCurrentIndex(self.previous_index)
            self.ui.timeline.preview_blink()
        else:
            self.ui.apply_preset()

    def reselect(self, index):
        if index == self.blink_index or self.ui.timeline.blink_preview is not None:
            return
        if self.dirty or self.ui.timeline.timer.isActive() or self.ui.timer.isActive():
            self.ui.apply_preset()

    def sync(self, saved=False):
        self.previous_index = self.combo.currentIndex()
        name = self.combo.currentText()
        source = self.lib.expressions.get(name)
        self.dirty = source is not None and any(
            abs(self.ui.angles[k] - source.get(k, 0.)) > 1.e-9 for k in EYES)
        self.save.setEnabled(self.writable and source is not None)
        self.rename_action.setEnabled(source is not None)
        self.delete.setEnabled(self.writable and source is not None)
        self.combo.setToolTip(name + '\n选中立即载入，再选一次可撤销未保存的调整。')
        if not self.writable:
            message = '表情库只读，原文件已保留'
        elif self.ui.timeline.blink_preview is not None:
            message = '正在预览眨眼 · 睁眼后恢复原表情'
        elif self.ui.timeline.previewing():
            message = '正在预览关键帧，表情库保持不变'
        elif source is None:
            message = '选择已有表情，或点「新建」记录当前双眼'
        elif self.dirty:
            message = '未保存 · 切换表情会放弃当前调整'
        else:
            links = sum(f.get('expression') == name for f in self.lib.frames)
            if saved:
                message = f'已保存 · 已同步 {links} 个关键帧' if links else '已保存 · 双眼 32 轴'
            else:
                message = (f'已关联 {links} 个关键帧 · 保存后同步更新' if links
                           else '直接拖动滑块，点「保存」更新所选表情')
        self.help.setText(message)

    def reload(self, focus=None, *, apply=False, saved=False):
        with C.QSignalBlocker(self.combo):
            self.combo.clear()
            self.combo.addItems(list(self.lib.expressions))
            self.blink_index = self.combo.count()
            square = G.QPixmap(14, 14)
            square.fill(G.QColor('#ffcc29'))
            title = '眨眼（动作）' if '眨眼' in self.lib.expressions else '眨眼'
            self.combo.addItem(G.QIcon(square), title)
            self.combo.setItemData(self.blink_index, G.QColor('#fff2bf'), Qt.BackgroundRole)
            self.combo.setItemData(self.blink_index, '预览一次眨眼。拖动时间轴上方的黄色眨眼标签可编排时长。', Qt.ToolTipRole)
            self.combo.setCurrentIndex(self.combo.findText(focus or ''))
        self.ui.timeline.refresh_palette()
        self.ui.timeline.refresh_markers()
        if apply and self.combo.currentIndex() >= 0:
            self.ui.apply_preset()
        self.sync(saved)

    def stop_preview(self):
        # Finish a momentary preview before capturing the current pose.
        self.ui.timeline.pause()
        self.ui.timer.stop()

    def commit(self):
        name = self.combo.currentText()
        if not self.writable or name not in self.lib.expressions:
            return
        self.stop_preview()
        try:
            self.lib.save_expression(name, self.ui.angles, previous=name)
        except (ValueError, OSError) as exc:
            warn(self, exc)
            return
        self.ui.timeline.refresh_markers()
        self.sync(saved=True)

    def prompt_name(self, previous=''):
        dialog = W.QInputDialog(self)
        dialog.setWindowTitle('重命名表情' if previous else '新建表情')
        dialog.setLabelText('表情名称' if previous else '给当前双眼姿态命名')
        dialog.setTextValue(previous)
        dialog.setOkButtonText('确定' if previous else '创建')
        dialog.setCancelButtonText('取消')
        dialog.setMinimumWidth(320)
        field = dialog.findChild(W.QLineEdit)
        field.setPlaceholderText('输入 1–24 个字符')
        field.selectAll()
        if dialog.exec() == W.QDialog.Accepted:
            return dialog.textValue().strip()
        return None

    def create(self):
        self.stop_preview()
        name = self.prompt_name()
        if name is None:
            return
        try:
            name = self.lib.save_expression(name, self.ui.angles)
        except (ValueError, OSError) as exc:
            warn(self, exc)
            return
        self.reload(name, saved=True)

    def rename(self):
        self.stop_preview()
        old = self.combo.currentText()
        name = self.prompt_name(old)
        if name is None or name == old:
            return
        try:
            # Rename only the stored pose. Uncommitted slider changes remain live.
            name = self.lib.save_expression(name, eye_pose(self.lib.expressions[old]), previous=old)
        except (ValueError, OSError) as exc:
            warn(self, exc)
            return
        self.reload(name)

    def remove(self):
        name = self.combo.currentText()
        if not self.writable or name not in self.lib.expressions:
            return
        self.stop_preview()
        count = sum(f.get('expression') == name for f in self.lib.frames)
        prompt = f'删除表情「{name}」？'
        if count:
            prompt += f'\n关联的 {count} 个关键帧将保留上次保存的动作，并解除关联。'
        if not ask(self, prompt):
            return
        try:
            self.lib.delete_expression(name)
        except (ValueError, OSError) as exc:
            warn(self, exc)
            return
        self.reload(next(iter(self.lib.expressions), None), apply=True)

    def restore(self):
        self.stop_preview()
        if ask(self, '恢复 7 个内置表情？同名表情会被覆盖，关联的关键帧将同步更新。'):
            try:
                self.lib.restore_builtins()
            except (ValueError, OSError) as exc:
                warn(self, exc)
                return
            self.reload(self.combo.currentText() or '中位', apply=True)


def path_times(frames, start_ms=0):
    times = [start_ms] if frames else []
    for frame in frames[1:]:
        times.append(times[-1] + round(1000 * frame['duration']))
    return times


def sample_path(frames, times, position, loop_end=None):
    """Monotone cubic interpolation, zero velocity at both ends of every span."""
    if loop_end is not None:
        # If the first green dot has moved, the return span crosses the loop seam.
        if position < times[0]:
            position += loop_end
        loop_end += times[0]
    index = max(0, bisect_right(times, position)-1)
    a = frames[index]['angles']
    hold_end = times[index] + frames[index].get('hold_ms', 0)
    if position <= times[index] or position < hold_end:
        return dict(a)
    if index+1 < len(times):
        b, end = frames[index+1]['angles'], times[index+1]
    elif loop_end and loop_end > times[-1]:
        b, end = frames[0]['angles'], loop_end
    else:
        return dict(a)
    if position >= end:
        return dict(b)
    u = (position-hold_end)/(end-hold_end)
    w = u*u*(3-2*u)
    return {n: x + w*(b[n]-x) for n, x in a.items()}


class MarkerActions(W.QFrame):
    """A small non-modal action strip attached to the clicked timeline caption."""
    def __init__(self, track):
        super().__init__(track, Qt.Popup | Qt.FramelessWindowHint)
        self.setObjectName('markerActions')
        self.setStyleSheet("""
            QFrame#markerActions {background:white;border:1px solid #cfdee5;border-radius:7px;}
            QPushButton {padding:3px 10px;border:0;border-radius:4px;font-size:13px;}
            QPushButton#editMarker {background:#dff3ef;color:#006e61;}
            QPushButton#editMarker:hover {background:#c1ebe4;}
            QPushButton#removeMarker {background:#fff1ee;color:#ae432e;}
            QPushButton#removeMarker:hover {background:#ffded7;}
        """)
        bar = line(self, 4, (4, 4, 4, 4))
        self.edit = button('编辑', None, '修改开始时间、持续时间或结束时间', 'editMarker')
        self.delete = button('删除', None, '仅删除时间轴上的这一次', 'removeMarker')
        for action in (self.edit, self.delete):
            action.setFixedSize(54, 26)
            bar.addWidget(action)
        self.setFixedSize(120, 34)

    def display(self, index, blink):
        track = self.parentWidget()
        self.index, self.blink = index, blink
        if blink:
            rect = track.blink_labels[index][0]
            if rect.isEmpty():
                rect = track.blink_rect(index)
        else:
            rect = next((r for i, r, _ in track.labels if i == index), None)
            if rect is None:
                return
        pos = track.mapToGlobal(C.QPoint(round(rect.center().x()), round(rect.bottom())+3))
        area = track.screen().availableGeometry()
        x = max(area.left(), min(pos.x()-self.width()//2, area.right()-self.width()+1))
        y = pos.y()
        if y+self.height() > area.bottom()+1:
            y = track.mapToGlobal(C.QPoint(0, round(rect.top())-self.height()-3)).y()
        self.move(x, y)
        self.show()
        self.edit.setFocus(Qt.PopupFocusReason)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.hide()
        else:
            super().keyPressEvent(event)


class Timeline(W.QFrame):
    def __init__(self, ui):
        super().__init__()
        self.ui = ui
        self.lib = ui.library
        self.setObjectName('timeline')
        self.cursor = 0
        self.resume = False
        self.reverse = False
        self.tiles = {}
        self.blink_preview = None
        self.timer = C.QTimer(self)
        self.timer.setTimerType(Qt.PreciseTimer)
        self.timer.timeout.connect(self.tick)

        layout = line(self, 3, (16, 7, 16, 3), True)
        top = line()
        layout.addLayout(top)
        self.fold = button('▾  关键帧', self.collapse, '收起或展开时间轴', 'fold')
        top.addWidget(self.fold)
        self.count = label('', 'pairReadout')
        top.addWidget(self.count)
        self.hint = label('')
        self.hint.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.hint.setSizePolicy(W.QSizePolicy.Ignored, W.QSizePolicy.Preferred)
        top.addWidget(self.hint, 1)

        self.content = W.QWidget()
        layout.addWidget(self.content)
        body = line(self.content, 4, vertical=True)
        self.strip = W.QScrollArea()
        self.strip.setFrameShape(W.QFrame.NoFrame)
        self.strip.setFixedHeight(41)
        self.strip.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.strip.setWidgetResizable(True)
        self.sheet = W.QWidget()
        self.sheet.setObjectName('palette')
        self.card_row = line(self.sheet, 7, (2, 1, 2, 1))
        self.card_row.setSizeConstraint(W.QLayout.SetMinAndMaxSize)
        self.card_row.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.strip.setWidget(self.sheet)
        body.addWidget(self.strip)

        player = line(spacing=11)
        body.addLayout(player)
        self.play = button('▶  播放', self.toggle, '从起点播放，或从暂停、预览位置继续', 'play')
        self.play.setFixedSize(82, 33)
        controls = W.QGridLayout()
        controls.setContentsMargins(0, 0, 0, 0)
        controls.setHorizontalSpacing(7)
        controls.setVerticalSpacing(4)
        controls.addWidget(self.play, 0, 0)
        self.save = button('保存', self.save_clip, '命名并保存当前时间轴', 'saveClip')
        self.save.setAccessibleName('保存时间轴')
        self.save.setFixedSize(82, 31)
        controls.addWidget(self.save, 1, 0)
        self.open_clip_button = button('打开', self.open_clip, '打开已保存的关键帧动画', 'openClip')
        self.open_clip_button.setAccessibleName('打开时间轴')
        self.open_clip_button.setFixedSize(74, 31)
        controls.addWidget(self.open_clip_button, 1, 1)
        player.addLayout(controls)
        player.setAlignment(controls, Qt.AlignTop)
        self.loop = Check('循环')
        self.loop.setChecked(getattr(self.lib, 'loop', False))
        self.loop.setFixedHeight(33)
        self.loop.setToolTip('用末尾余下的时间平滑回到首帧。末帧占满时间轴时往返播放。')
        self.loop.toggled.connect(self.loop_changed)
        controls.addWidget(self.loop, 0, 1, Qt.AlignCenter)

        self.badge = W.QLabel(self.content)
        self.badge.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.badge.hide()
        self.track = PoseTrack()
        self.track.sliderPressed.connect(self.pause)
        self.track.markerPressed.connect(self.pause)
        self.track.editTime.connect(self.show_actions)
        self.track.blinkActions.connect(lambda i: self.show_actions(i, blink=True))
        self.track.sliderReleased.connect(self.commit_preview)
        self.track.sliderReleased.connect(self.select_source)
        self.track.valueChanged.connect(self.scrub)
        self.track.activated.connect(self.scrub)
        self.track.preview.connect(self.show_hint)
        self.track.dropped.connect(self.insert)
        self.track.moved.connect(self.move_frame)
        self.track.menu.connect(self.context)
        self.track.blinkEdit.connect(self.edit_blink)
        self.track.blinkMenu.connect(self.blink_menu)
        self.track.blinkMoved.connect(self.move_blink)
        player.addWidget(self.track, 1)
        self.key_actions = MarkerActions(self.track)
        self.key_actions.edit.clicked.connect(lambda: self.handle_action())
        self.key_actions.delete.clicked.connect(lambda: self.handle_action(delete=True))

        self.current = TimeField('当前时间', '输入秒数，定位播放头', 0, MAX_DURATION_MS)
        self.duration = TimeField('总时长', '延长时保留落点，缩短至末帧之前时按比例压缩关键帧',
                                  MIN_DURATION_MS, MAX_DURATION_MS)
        clocks = line(spacing=6)
        player.addLayout(clocks)
        for field, title in ((self.current, '当前 (s)'), (self.duration, '总时长 (s)')):
            if field is self.duration:
                sep = label('/')
                sep.setFixedHeight(30)
                clocks.addWidget(sep, 0, Qt.AlignTop)
            box = line(spacing=2, vertical=True)
            clocks.addLayout(box)
            box.addWidget(field)
            caption = label(title, 'clockLabel')
            caption.setAlignment(Qt.AlignCenter)
            box.addWidget(caption)
            box.addStretch()
            field.installEventFilter(self)
        self.current.valueChanged.connect(lambda value: self.scrub(round(value*1000)))
        self.duration.valueChanged.connect(lambda value: self.resize_clip(round(value*1000)))
        self.rebuild(0)
        self.refresh_palette()

    @property
    def frames(self):
        return self.lib.frames

    @property
    def total(self):
        return getattr(self.lib, 'duration_ms', DEFAULT_DURATION_MS)

    @property
    def blinks(self):
        return getattr(self.lib, 'blinks', [])

    def show_hint(self, message=''):
        if not message:
            if self.blinks:
                message = '拖动标记改时间   ·   点名称编辑或删除'
            elif not self.frames:
                message = '拖动表情到时间轴，第一帧从 0 秒开始'
            elif len(self.frames) == 1:
                message = '点名称编辑或删除   ·   点击轨道定位，再拖入表情'
            else:
                message = '点击轨道定位   ·   拖绿点改时间   ·   点名称编辑或删除'
        self.hint.setTextFormat(Qt.PlainText)
        self.hint.setText(message)

    def show_actions(self, index, blink=False):
        self.pause()
        self.key_actions.display(index, blink)

    def handle_action(self, delete=False):
        popup = self.key_actions
        index, blink = popup.index, popup.blink
        popup.hide()
        if blink:
            if delete:
                self.remove_blink(index)
            else:
                self.edit_blink(index)
        elif delete:
            self.remove(index)
        else:
            self.edit_time(index)

    def edit_time(self, index):
        self.ui.finish_motion()
        others = [(t, f.get('hold_ms', 0)) for i, (t, f) in enumerate(zip(self.times, self.frames))
                  if i != index]
        frame = self.frames[index]
        dialog = KeyDialog(self, frame['name'], self.times[index], frame.get('hold_ms', 0),
                           self.total, others)
        if dialog.exec() == W.QDialog.Accepted:
            start, hold = dialog.values()
            self.move_frame(index, start, hold)
        dialog.deleteLater()

    def eventFilter(self, obj, e):
        if e.type() == C.QEvent.FocusIn:
            self.pause()
        return super().eventFilter(obj, e)

    def refresh_palette(self):
        names = self.lib.expressions
        if tuple(self.tiles) == tuple(names) and self.card_row.count():
            return
        while self.card_row.count():
            widget = self.card_row.takeAt(0).widget()
            widget.hide()
            widget.deleteLater()
        self.tiles.clear()
        for name in names:
            tile = ExpressionTile(name, self.track, self.badge)
            tile.dragging.connect(self.pause)
            tile.insert.connect(lambda title: self.insert(title, self.cursor))
            self.card_row.addWidget(tile)
            self.tiles[name] = tile
        self.blink_tile = ExpressionTile(BLINK_TILE, self.track, self.badge)
        if '眨眼' in names:
            self.blink_tile.setText('眨眼（动作）')
            self.blink_tile.setAccessibleName('眨眼（动作）')
        self.blink_tile.dragging.connect(self.pause)
        self.blink_tile.insert.connect(lambda _: self.insert(BLINK_TILE, self.cursor))
        self.card_row.addWidget(self.blink_tile)
        if not names:
            self.card_row.addWidget(label('在左右眼面板新建表情，或恢复内置表情。'))

    def collapse(self):
        hiding = not self.content.isHidden()
        self.content.setHidden(hiding)
        self.fold.setText(('▸' if hiding else '▾')+'  关键帧')
        self.hint.setHidden(hiding)

    def refresh_markers(self):
        # Renames and deletes change the displayed caption or its source, not the cursor.
        with C.QSignalBlocker(self.track):
            self.track.set_marks(self.times, self.frames, self.total, self.blinks)

    def select_source(self):
        """Recall a key's source in the editor without applying a second pose."""
        sample = self.cursor
        if self.times and not self.loop.isChecked():
            sample = min(self.times[-1], max(self.times[0], sample))
        i = bisect_right(self.times, sample)-1
        if i >= 0 and sample <= self.times[i] + self.frames[i].get('hold_ms', 0):
            source = self.frames[i].get('expression')
            combo = self.ui.expression
            with C.QSignalBlocker(combo):
                combo.setCurrentIndex(combo.findText(source) if source else -1)
        self.ui.examples.sync()

    def rebuild(self, ms):
        self.key_actions.hide()
        self.times = path_times(self.frames, getattr(self.lib, 'start_ms', 0))
        self.blink_times = [event['start_ms'] for event in self.blinks]
        ends = {t+f.get('hold_ms', 0) for t, f in zip(self.times, self.frames)}
        self.stops = sorted({0, *self.times, *ends}.union(
            stamp for event in self.blinks
            for stamp in blink_stops(event['start_ms'], event['duration_ms'])))
        with C.QSignalBlocker(self.loop):
            self.loop.setChecked(getattr(self.lib, 'loop', False))
        self.refresh_markers()
        with C.QSignalBlocker(self.duration):
            self.duration.setValue(self.total/1000)
        with C.QSignalBlocker(self.current):
            self.current.setMaximum(self.total/1000)
        extra = f'   ·   {len(self.blinks)} 次眨眼' if self.blinks else ''
        self.count.setText(f'{len(self.frames)} 帧{extra}')
        self.play.setEnabled(len(self.frames) >= 2 or bool(self.blinks)
                             or any(f.get('hold_ms', 0) for f in self.frames))
        self.show_hint()
        self.seekbar(ms)

    def seekbar(self, ms):
        self.cursor = ms
        with C.QSignalBlocker(self.track):
            self.track.setValue(ms)
        if self.previewing():
            self.current.lineEdit().show_number(f'{ms/1000:.2f}')
        else:
            with C.QSignalBlocker(self.current):
                self.current.setValue(ms/1000)

    def previewing(self):
        return self.timer.isActive() or self.track.isSliderDown()

    def commit_preview(self):
        # Restore editable values before the next user action, including manual joint changes.
        self.current.lineEdit().show_number(None)
        with C.QSignalBlocker(self.current):
            self.current.setValue(self.cursor/1000)
        for key, row in self.ui.rows.items():
            if row.bar.preview is not None:
                row.sync(self.ui.angles[key])
        self.ui.examples.sync()

    def persist(self, items, ms, total=None, *, blinks=None):
        """Convert absolute times to the library's intervals once, at the write boundary."""
        self.interrupt()
        items = sorted(items, key=lambda item: item[0])
        frames = []
        for i, (time, frame) in enumerate(items):
            limit = items[i+1][0] if i+1 < len(items) else (self.total if total is None else total)
            if time+frame.get('hold_ms', 0) > limit:
                self.rebuild(self.cursor)
                self.show_hint(f'「{frame["name"]}」保持时间超出可用区间，请缩短或换个时间')
                return False
            delay = (time-items[i-1][0])/1000 if i else frame['duration']
            frames.append(dict(frame, duration=delay))
        try:
            self.lib.save_frames(frames, duration_ms=self.total if total is None else total,
                                 blinks=blinks, loop=self.loop.isChecked(),
                                 start_ms=items[0][0] if items else 0)
        except (OSError, ValueError) as exc:
            self.rebuild(self.cursor)
            warn(self, exc)
            return False
        self.rebuild(ms)
        return True

    def insert(self, name, ms):
        if name == BLINK_TILE:
            self.edit_blink(None, ms)
            return
        if name not in self.lib.expressions:
            return
        self.ui.finish_motion()
        pose = self.ui.angles.copy()
        pose.update(eye_pose(self.lib.expressions[name]))
        self.put(name, pose, ms, expression=name)

    def put(self, name, pose, ms, *, expression=None):
        ms = ms if self.times else 0
        # A legacy file may contain millisecond times between displayed ticks.
        ms = next((t for t in self.times if round(t/10) == round(ms/10)), ms)
        items = [(t, f) for t, f in zip(self.times, self.frames) if t != ms]
        frame = dict(name=name, angles=pose, duration=1.)
        if ms in self.times:
            current = self.frames[self.times.index(ms)]
            if 'hold_ms' in current:
                frame['hold_ms'] = current['hold_ms']
        if expression is not None:
            frame['expression'] = expression
        items.append((ms, frame))
        if self.persist(items, ms) and self.ui.apply(self.pose(ms)):
            self.select_source()
            return True
        return False

    def resize_clip(self, total):
        if total == self.total:
            return
        if self.blinks:
            last = self.blinks[-1]
            end = last['start_ms'] + last['duration_ms']
            if end > total:
                self.rebuild(self.cursor)
                self.show_hint(f'最后一次眨眼到 {end/1000:.2f} 秒结束，请先移动或缩短眨眼')
                return
        new = self.times.copy()
        position = min(self.cursor, total)
        if new and total < new[-1]:
            # Make room for every pose even after rounding tightly spaced intervals.
            if total < (len(new)-1)*MIN_DURATION_MS:
                self.rebuild(self.cursor)
                self.show_hint(f'保留所有关键帧至少需要 {(len(new)-1)*MIN_DURATION_MS/1000:.2f} 秒')
                return
            scale = total/new[-1]
            position = round(self.cursor*scale/10)*10 if self.cursor < new[-1] else total
            for i in range(len(new)):
                earliest = new[i-1]+MIN_DURATION_MS if i else 0
                latest = total-(len(new)-1-i)*MIN_DURATION_MS
                target = round(self.times[i]*scale/10)*10
                new[i] = min(latest, max(earliest, target))
            if self.cursor in self.times:
                position = new[self.times.index(self.cursor)]
        if self.persist(zip(new, self.frames), position, total) and (self.frames or self.blinks):
            self.ui.apply(self.pose(position))
            self.select_source()

    def move_frame(self, i, ms, hold=None):
        if not 0 <= i < len(self.times) or not 0 <= ms <= self.total:
            return
        frame = self.frames[i]
        if hold is not None and hold != frame.get('hold_ms', 0):
            frame = dict(frame, hold_ms=hold)
        elif ms == self.times[i]:
            return
        items = list(zip(self.times, self.frames))
        if any(abs(t-ms) < MIN_DURATION_MS for j, t in enumerate(self.times) if j != i):
            self.show_hint('此处已有关键帧，请选择其他时间')
            return
        items[i] = ms, frame
        # Retiming never seeks or overwrites another key. Re-sample at the same playhead.
        if self.persist(items, self.cursor):
            self.scrub(self.cursor)

    def remove(self, i):
        items = list(zip(self.times, self.frames))
        del items[i]
        if self.persist(items, self.cursor):
            self.scrub(self.cursor)

    def context(self, i, pos):
        self.pause()
        menu = W.QMenu(self)
        if i < 0:
            record = menu.addAction('在播放头记录整机姿态')
            if menu.exec(pos) == record:
                self.ui.finish_motion()
                self.put(f'姿态 {len(self.frames)+1:02}', self.ui.angles.copy(), self.cursor)
            return
        frame = self.frames[i]
        name, ms = frame['name'], self.times[i]
        menu.addAction(f'{ms/1000:.2f} s   ·   '+name.replace('&', '&&')).setEnabled(False)
        rename = menu.addAction('重命名')
        move = menu.addAction('修改时间…')
        source = frame.get('expression')
        update = menu.addAction('更新颈部、嘴和双腿' if source else '用当前整机姿态更新')
        menu.addSeparator()
        delete = menu.addAction('删除此帧')
        action = menu.exec(pos)
        if action == rename:
            title, ok = W.QInputDialog.getText(self, '重命名关键帧', '帧名称', text=name)
            if ok and title.strip() != name:
                items = list(zip(self.times, self.frames))
                items[i] = ms, dict(frame, name=title.strip())
                self.persist(items, self.cursor)
        elif action == move:
            self.edit_time(i)
        elif action == update:
            question = (f'更新「{name}」的颈部、嘴和双腿？双眼仍跟随「{source}」。'
                        if source else f'用当前 46 轴姿态更新「{name}」？')
            if ask(self, question):
                self.put(name, self.ui.angles.copy(), ms, expression=source)
        elif action == delete:
            self.remove(i)

    def save_clip(self):
        if not self.frames and not self.blinks:
            self.show_hint('请先添加表情或眨眼，再保存时间轴')
            return
        self.pause()
        path = save_named(self, self.lib)
        if path:
            self.show_hint(f'已保存  ·  {path.name}')
            self.save.setToolTip(f'上次保存到 {path}\n再次保存可以另取名称。')

    def open_clip(self):
        self.pause()
        path = choose_clip(self, self.lib)
        if path:
            self.load_clip(path)

    def load_clip(self, path):
        self.pause()
        if (self.frames or self.blinks) and not ask(self, '打开后将替换当前时间轴。同名表情沿用当前表情库的内容。继续吗？'):
            return
        try:
            self.lib.load_snapshot(path)
        except (ValueError, OSError) as exc:
            warn(self, exc)
            return
        self.rebuild(0)
        self.scrub(0)
        self.show_hint(f'已打开  ·  {C.QFileInfo(str(path)).fileName()}')

    def set_blinks(self, events, ms):
        items = list(zip(self.times, self.frames))
        if not items and not self.blinks and events:
            items = [(0, dict(name='起始姿态', angles=self.ui.angles.copy(), duration=1.))]
        if self.persist(items, ms, blinks=events):
            self.ui.apply(self.pose(ms))
            self.select_source()

    def edit_blink(self, index, ms=None):
        self.ui.finish_motion()
        if self.total < MIN_BLINK_MS:
            self.show_hint('请先把总时长延长到至少 0.10 秒')
            return
        others = self.blinks.copy()
        if index is None:
            index = next((i for i, b in enumerate(others) if b['start_ms'] == ms), None)
        if index is not None:
            event = others.pop(index)
            start, duration = event['start_ms'], event['duration_ms']
        else:
            start = min(ms, self.total-MIN_BLINK_MS)
            duration = min(DEFAULT_BLINK_MS, self.total-start)
        dialog = BlinkDialog(self, start, duration, self.total, others, editing=index is not None)
        if dialog.exec() == W.QDialog.Accepted:
            start, duration = dialog.values()
            others.append(dict(start_ms=start, duration_ms=duration))
            self.set_blinks(others, start if index is None else self.cursor)
        dialog.deleteLater()

    def move_blink(self, index, ms):
        updated = self.blinks.copy()
        event = updated.pop(index)
        if ms == event['start_ms']:
            return
        end = ms + event['duration_ms']
        if any(ms < b['start_ms']+b['duration_ms'] and end > b['start_ms'] for b in updated):
            self.show_hint('两次眨眼不能重叠，请换一个位置')
            return
        updated.append(dict(event, start_ms=ms))
        self.set_blinks(updated, self.cursor)

    def remove_blink(self, index):
        remaining = self.blinks.copy()
        remaining.pop(index)
        self.set_blinks(remaining, self.cursor)

    def blink_menu(self, index, pos):
        self.pause()
        menu = W.QMenu(self)
        # Multiple starts can occupy the same pixel on a long clip.
        x = self.track.point(self.blink_times[index])
        nearby = [i for i, ms in enumerate(self.blink_times) if abs(self.track.point(ms)-x) < 8]
        actions = {}
        for i in nearby:
            event = self.blinks[i]
            target = menu if len(nearby) == 1 else menu.addMenu(
                f"{event['start_ms']/1000:.2f} s  ·  眨眼 {event['duration_ms']/1000:.2f} s")
            actions[target.addAction('修改眨眼时间…')] = i, 'edit'
            actions[target.addAction('删除这次眨眼')] = i, 'delete'
        action = menu.exec(pos)
        if action in actions:
            chosen, op = actions[action]
            if op == 'edit':
                self.edit_blink(chosen)
            else:
                self.remove_blink(chosen)
        menu.deleteLater()

    def preview_blink(self):
        self.ui.finish_motion()
        self.blink_preview = self.ui.angles.copy()
        self.preview_ms = 0
        self.last = perf_counter()
        self.timer.start(16)
        self.ui.examples.sync()

    def pose(self, ms):
        if self.frames:
            base = sample_path(self.frames, self.times, ms, self.total if self.loop.isChecked() else None)
        else:
            # Removing the final expression leaves independent blink events playable.
            base = dict.fromkeys(self.ui.angles, 0.)
        index = bisect_right(self.blink_times, ms) - 1
        if index < 0:
            return base
        event = self.blinks[index]
        return blink_pose(base, ms-event['start_ms'], event['duration_ms'])

    def loop_changed(self):
        try:
            self.lib.save_frames(self.frames, duration_ms=self.total, loop=self.loop.isChecked())
        except (ValueError, OSError) as exc:
            with C.QSignalBlocker(self.loop):
                self.loop.setChecked(self.lib.loop)
            warn(self, exc)
            return
        self.reverse = False
        if self.times and not self.times[0] <= self.cursor <= self.times[-1]:
            self.scrub(self.cursor)

    def scrub(self, ms):
        self.pause()
        if (self.frames or self.blinks) and not self.ui.apply(self.pose(ms)):
            self.seekbar(self.cursor)
            return
        self.seekbar(ms)
        if not self.track.isSliderDown():
            self.select_source()
        self.resume = ms < self.total
        self.reverse = False

    def pause(self):
        if self.timer.isActive():
            self.timer.stop()
            if self.blink_preview is not None:
                origin, self.blink_preview = self.blink_preview, None
                previous = self.resume, self.reverse
                self.ui.apply(origin)
                self.resume, self.reverse = previous
                return
            self.commit_preview()
            self.play.setText('▶  播放')
            self.resume = True

    def interrupt(self):
        self.pause()
        self.reverse = False
        self.resume = False

    def toggle(self):
        if self.blink_preview is not None:
            self.pause()
        if self.timer.isActive():
            self.pause()
            self.select_source()
            return
        if not self.play.isEnabled():
            return
        self.ui.timer.stop()
        if not self.resume or (self.cursor >= self.total and not self.reverse):
            self.scrub(0)
            if not self.resume:
                return
        self.play.setText('Ⅱ  暂停')
        self.last = perf_counter()
        self.timer.start(16)

    def tick(self):
        if not self.timer.isActive():
            return
        now = perf_counter()
        # Advance on the same centisecond grid as the time fields. Carry fractional
        # elapsed time forward instead of accumulating rounding errors.
        elapsed = min(50, round(100*(now-self.last))*10)
        if elapsed <= 0:
            return
        if self.blink_preview is not None:
            stop = next(t for t in blink_stops(0, DEFAULT_BLINK_MS) if t > self.preview_ms)
            step = min(elapsed, stop-self.preview_ms)
            self.preview_ms += step
            self.last = max(now-.05, self.last + step/1000)
            if self.preview_ms >= DEFAULT_BLINK_MS:
                self.pause()
                return
            pose = blink_pose(self.blink_preview, self.preview_ms, DEFAULT_BLINK_MS)
            if not self.ui.apply(pose, dt=step/1000):
                self.pause()
            return
        # Visit the blink's closed interval even on a slow frame or a reverse pass.
        if self.reverse:
            boundary = bisect_left(self.stops, self.cursor)-1
            ms = max(self.stops[max(0, boundary)], self.cursor-elapsed)
        else:
            boundary = bisect_right(self.stops, self.cursor)
            stop = self.stops[boundary] if boundary < len(self.stops) else self.total
            ms = min(stop, self.cursor+elapsed)
        step = abs(ms-self.cursor)
        self.last = max(now-.05, self.last+step/1000)
        dt = max(1, round(step*.12))/120.
        if not self.ui.apply(self.pose(ms), dt=dt):
            self.pause()
            return
        self.seekbar(ms)
        if self.reverse and ms == 0:
            self.reverse = False
        elif ms == self.total:
            if not self.loop.isChecked():
                self.pause()
                self.ui.apply({})
                self.select_source()
            elif (self.times and self.times[0] == 0 and self.times[-1] == self.total
                  and self.frames[-1]['angles'] != self.frames[0]['angles']):
                # No time left for a return transition. Reverse to avoid a pose discontinuity.
                self.reverse = True
            else:
                self.seekbar(0)


EDITOR_CSS = """
QFrame#pairBar {border-bottom:1px solid #e3ecf0;background:white;}
QLabel#pairReadout {color:#087b70;font-size:13px;}
QFrame#timeline {background:#ffffff;border-top:1px solid #d9e4eb;}
QFrame#expressionPanel {border:1px solid #dce7ec;background:#f7fafc;border-radius:9px;}
QLineEdit {border:1px solid #d3dfe7;background:white;color:#17364d;border-radius:5px;padding:4px 7px;min-height:20px;}
QLineEdit:focus {border:1px solid #078578;}
QPushButton#plain,QPushButton#danger {padding:5px 7px;}
QPushButton#danger {color:#ab402c;}
QPushButton#danger:hover {background:#fdeaeb;}
QPushButton#more {font-weight:700;padding:4px 6px;}
QPushButton#more::menu-indicator {width:0;}
QPushButton#outline {padding:5px 10px;border:1px solid #d6e1e7;background:white;}
QPushButton#outline::menu-indicator {subcontrol-position:right center;right:5px;}
QPushButton#outline[hasMenu="true"] {padding-right:18px;}
QPushButton#outline:hover {background:#eff6f9;border-color:#c5d5dd;}
QPushButton#saveExpression {padding:6px 12px;background:#d9eeeb;color:#056d62;font-weight:600;}
QPushButton#saveExpression:hover {background:#c5e7e1;}
QPushButton#saveExpression:disabled {background:#edf2f6;color:#8596a5;}
QPushButton#openClip {padding:4px 8px;color:#235067;font-weight:600;background:#f5f8fa;border:1px solid #d5e1e8;}
QPushButton#openClip:hover {background:#e5f0f5;border-color:#b6cbd6;}
QPushButton#saveClip {padding:4px 9px;color:#006d62;font-weight:600;background:#e2f4f0;border:1px solid #b9e1d8;}
QPushButton#saveClip:hover {background:#ccece6;border-color:#83c3b8;}
QPushButton#play {padding:7px 10px;color:white;font-weight:600;background:#057c71;}
QPushButton#play:hover {background:#046b63;}
QPushButton#plain:disabled,QPushButton#danger:disabled,QPushButton#outline:disabled,
QPushButton#play:disabled {background:#f0f4f7;color:#92a4b3;}
QCheckBox:disabled,QDoubleSpinBox:disabled {color:#9aaabb;}
QPushButton#fold {font-weight:700;font-size:16px;color:#193548;padding:4px;}
QWidget#palette {background:white;}
QPushButton#expressionTile {font-weight:500;font-size:14px;padding:2px 12px 2px 22px;color:#27485b;background:#f2f6f9;border:1px solid #dce6ec;border-radius:7px;}
QPushButton#expressionTile:hover,QPushButton#expressionTile:focus {background:#e1f4f0;color:#006d61;border-color:#86c7bc;}
QPushButton#expressionTile:pressed {background:#d2efea;}
QDoubleSpinBox#seconds {font:15px "Consolas";padding:0 2px;min-height:0;}
QLabel#clockLabel {font-size:12px;color:#5e7385;}
QScrollBar:horizontal {height:7px;background:#f3f7fa;}
QScrollBar::handle:horizontal {background:#bccdd9;border-radius:3px;min-width:32px;}
QScrollBar::add-line:horizontal,QScrollBar::sub-line:horizontal {width:0;}
QMenu {background:white;color:#274258;border:1px solid #d6e2e8;padding:5px;}
QMenu::item {padding:6px 20px;border-radius:4px;}
QMenu::item:selected {background:#e2f6f2;color:#00746a;}
"""

