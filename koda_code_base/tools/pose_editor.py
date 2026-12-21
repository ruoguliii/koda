"""Expression recording, joint pairing and timeline widgets for the inspector."""
from bisect import bisect_left, bisect_right
from functools import partial
from time import perf_counter

from PySide6 import QtCore as C, QtGui as G, QtWidgets as W
from PySide6.QtCore import Qt

from pose_library import (EYES, PoseLibrary, eye_pose, DEFAULT_DURATION_MS,
                          DEFAULT_LOOP_COUNT, MAX_LOOP_COUNT,
                          MIN_DURATION_MS, MAX_DURATION_MS, MIN_BLINK_MS, DEFAULT_BLINK_MS)
from pose_track import ExpressionTile, PoseTrack, TimeField, BLINK_TILE
from blink_motion import BlinkDialog, KeyDialog, blink_pose, blink_stops
from koda_i18n import bind, display_name, t
from pose_mirror import PAIRS
from timeline_files import choose_clip, save_named


def line(parent=None, spacing=6, margins=(0, 0, 0, 0), vertical=False):
    layout = (W.QVBoxLayout if vertical else W.QHBoxLayout)(parent)
    layout.setContentsMargins(*margins)
    layout.setSpacing(spacing)
    return layout


def button(title, fn, tip='', role='plain'):
    b = W.QPushButton()
    b.setObjectName(role)
    if isinstance(title, tuple):
        bind(b, *title)
    else:
        b.setText(title)
    if tip:
        bind(b, *tip, method='setToolTip')
    b.setAutoDefault(False)
    b.setCursor(Qt.PointingHandCursor)
    if fn:
        b.clicked.connect(lambda: fn())
    return b


def label(title, role='hint'):
    w = W.QLabel()
    if isinstance(title, tuple):
        bind(w, *title)
    else:
        w.setText(title)
    w.setObjectName(role)
    return w


def ask(parent, message):
    return W.QMessageBox.question(parent, t('Koda · 确认', 'Koda · Confirm'), message,
                                   W.QMessageBox.Yes | W.QMessageBox.No,
                                   W.QMessageBox.No) == W.QMessageBox.Yes


def warn(parent, exc):
    W.QMessageBox.warning(parent, t('Koda · 未保存', 'Koda · Not saved'), str(exc))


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
        self.mirror = bind(Check(), '镜像', 'Mirror')
        self.anti = bind(Check(), '反相联动', 'Anti-mirror')
        bind(self.mirror, '左右对称运动，按各自装配轴向自动换算正负号。再点一次取消。',
             'Move paired joints symmetrically using their assembly axes. Click again to unlink.',
             method='setToolTip')
        bind(self.anti, '与镜像动作相反。齿条按零点两侧的可用行程换算，眼睑按开合比例互补。',
             'Reverse mirrored motion. Rack travel scales to the available range. Eyelid closure is complementary.',
             method='setToolTip')
        for toggle, mode in ((self.mirror, 'mirror'), (self.anti, 'anti')):
            toggle.setCursor(Qt.PointingHandCursor)
            toggle.toggled.connect(partial(self.toggle, mode))
            bar.addWidget(toggle)
        self.detail = label('', 'pairReadout')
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

    def retranslate(self):
        self.refresh()

    def refresh(self):
        key = self.ui.selected
        text = t('双眼与双腿  ·  21 对', 'Eyes & legs  ·  21 pairs')
        if self.mode != 'off':
            text = (t('按装配方向对称', 'Symmetric motion') if self.mode == 'mirror'
                    else t('反向运动 · 眼睑互补', 'Opposite motion'))
            if key in PAIRS:
                peer = PAIRS[key][0]
                side = t('右', 'R · ') if peer.startswith(('B_', 'right_')) else t('左', 'L · ')
                name = self.ui.titles[peer].split('    ')[0].replace(' · ', t('', ' '))
                text = f'{side}{name}   {self.ui.angles[peer]:+.2f}°'
            elif key:
                text = t('此关节独立控制', 'Independent joint')
        self.detail.setText(text)


def expression_title(name, names):
    """A custom 'Smile' may share the translated title of the built-in preset."""
    caption = display_name(name)
    if name == caption and any(key != name and display_name(key) == caption for key in names):
        return t(f'{caption}（自定义）', f'{caption} (custom)')
    return caption


def blink_title(names):
    caption = t('眨眼', 'Blink')
    if any(display_name(name) == caption for name in names):
        return t('眨眼（动作）', 'Blink (action)')
    return caption


class Expressions(W.QFrame):
    """Sliders edit the live pose. Only Save or a named new copy writes it."""
    def __init__(self, ui):
        super().__init__()
        self.setObjectName('expressionPanel')
        self.ui = ui
        self.lib = ui.library
        self.writable = isinstance(self.lib, PoseLibrary)
        layout = line(self, 6, (9, 9, 9, 9), True)
        bar = line(spacing=4)
        layout.addLayout(bar)
        bar.addWidget(label(('眼周表情', 'Expression'), 'section'))
        self.combo = W.QComboBox()
        bind(self.combo, '眼周表情', 'Eye expression', method='setAccessibleName')
        bind(self.combo, '选择表情', 'Select', method='setPlaceholderText')
        self.combo.setSizeAdjustPolicy(W.QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.combo.setMinimumContentsLength(3)
        self.combo.setSizePolicy(W.QSizePolicy.Ignored, W.QSizePolicy.Fixed)
        self.combo.currentIndexChanged.connect(self.choose)
        # Qt also emits activated on reselecting the current item.
        self.combo.activated.connect(self.reselect)
        bar.addWidget(self.combo, 1)
        self.save = button(('保存', 'Save'), self.commit,
                           ('保存当前双眼，并同步所有引用这个表情的关键帧',
                            'Save both eyes and update all linked keyframes.'), 'saveExpression')
        self.new = button(('新建', 'New'), self.create,
                          ('为当前双眼姿态取一个新名称并保存', 'Save both eyes under a new name.'), 'outline')
        self.delete = button(('删除', 'Delete'), self.remove,
                             ('删除所选表情，保留已有关键帧的动作',
                              'Delete this expression and keep its poses on the timeline.'), 'danger')
        self.more = button('···', None, ('重命名或恢复内置表情', 'Rename or restore presets.'), 'more')
        menu = W.QMenu(self)
        self.rename_action = bind(menu.addAction('', self.rename), '重命名', 'Rename')
        bind(menu.addAction('', self.restore), '恢复 7 个内置表情', 'Restore 7 presets')
        self.more.setMenu(menu)
        for widget in (self.save, self.new, self.delete, self.more):
            bar.addWidget(widget)
            widget.setEnabled(self.writable)
        self.help = label('')
        layout.addWidget(self.help)
        self.reload(self.home_name())

    def current_name(self):
        # Translated captions are for display only. Library keys may be user-defined.
        return self.combo.currentData() or ''

    def retranslate(self):
        current = self.current_name()
        self.reload(current, refresh_track=False)

    def home_name(self):
        # All-zero home is not necessarily the user's saved expression called 中位.
        neutral = self.lib.expressions.get('中位')
        return '中位' if neutral and not any(neutral.values()) else None

    def select_home(self):
        with C.QSignalBlocker(self.combo):
            self.combo.setCurrentIndex(self.combo.findData(self.home_name() or ''))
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
        name = self.current_name()
        source = self.lib.expressions.get(name)
        self.dirty = source is not None and any(
            abs(self.ui.angles[k] - source.get(k, 0.)) > 1.e-9 for k in EYES)
        self.save.setEnabled(self.writable and source is not None)
        self.rename_action.setEnabled(source is not None)
        self.delete.setEnabled(self.writable and source is not None)
        self.combo.setToolTip((self.combo.currentText() + '\n' if name else '') +
                              t('选中立即载入，再选一次可撤销未保存的调整。',
                                'Select to load immediately. Select again to discard unsaved changes.'))
        if not self.writable:
            message = t('表情库只读，原文件已保留', 'Read-only library · Original file preserved')
        elif self.ui.timeline.blink_preview is not None:
            message = t('正在预览眨眼 · 睁眼后恢复原表情', 'Blink preview · Eyes return to the previous pose')
        elif self.ui.timeline.previewing():
            message = t('正在预览关键帧，表情库保持不变', 'Previewing keyframes · Library unchanged')
        elif source is None:
            message = t('选择已有表情，或点「新建」记录当前双眼', 'Select an expression or click New to save this pose.')
        elif self.dirty:
            message = t('未保存 · 切换表情会放弃当前调整', 'Unsaved · Switching expressions discards edits.')
        else:
            links = sum(f.get('expression') == name for f in self.lib.frames)
            if saved:
                message = (t(f'已保存 · 已同步 {links} 个关键帧', f'Saved · Linked keyframes updated · {links}')
                           if links else t('已保存 · 双眼 32 轴', 'Saved · 32 eye joints'))
            else:
                message = (t(f'已关联 {links} 个关键帧 · 保存后同步更新',
                             f'Linked keyframes · {links} · Save to update them') if links else
                           t('直接拖动滑块，点「保存」更新所选表情', 'Adjust the sliders, then click Save to update.'))
        self.help.setText(message)

    def reload(self, focus=None, *, apply=False, saved=False, refresh_track=True):
        with C.QSignalBlocker(self.combo):
            self.combo.clear()
            for name in self.lib.expressions:
                self.combo.addItem(expression_title(name, self.lib.expressions), name)
            self.blink_index = self.combo.count()
            square = G.QPixmap(14, 14)
            square.fill(G.QColor('#ffcc29'))
            title = blink_title(self.lib.expressions)
            self.combo.addItem(G.QIcon(square), title)
            self.combo.setItemData(self.blink_index, G.QColor('#fff2bf'), Qt.BackgroundRole)
            self.combo.setItemData(self.blink_index,
                                   t('预览一次眨眼。拖动时间轴上方的黄色眨眼标签可编排时长。',
                                     'Preview one blink. Drag the yellow Blink tile onto the timeline to set its duration.'),
                                   Qt.ToolTipRole)
            # The narrow sidebar still needs a legible list for long user names.
            metrics = self.combo.fontMetrics()
            longest = max(metrics.horizontalAdvance(self.combo.itemText(i)) for i in range(self.combo.count()))
            self.combo.view().setMinimumWidth(longest + 52)
            self.combo.setCurrentIndex(self.combo.findData(focus or ''))
        if refresh_track:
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
        name = self.current_name()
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
        dialog.setWindowTitle(t('重命名表情', 'Rename expression') if previous else t('新建表情', 'New expression'))
        dialog.setLabelText(t('表情名称', 'Expression name') if previous else
                            t('给当前双眼姿态命名', 'Name the current eye pose'))
        # An unchanged translated caption must never rename the stored expression.
        initial = display_name(previous)
        dialog.setTextValue(initial)
        dialog.setOkButtonText(t('确定', 'OK') if previous else t('创建', 'Create'))
        dialog.setCancelButtonText(t('取消', 'Cancel'))
        dialog.setMinimumWidth(320)
        field = dialog.findChild(W.QLineEdit)
        field.setPlaceholderText(t('输入 1–24 个字符', 'Enter 1–24 characters'))
        field.selectAll()
        if dialog.exec() == W.QDialog.Accepted:
            value = dialog.textValue().strip()
            return previous if previous and value == initial else value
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
        old = self.current_name()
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
        name = self.current_name()
        if not self.writable or name not in self.lib.expressions:
            return
        self.stop_preview()
        count = sum(f.get('expression') == name for f in self.lib.frames)
        prompt = t(f'删除表情「{name}」？', f'Delete the expression “{self.combo.currentText()}”?')
        if count:
            prompt += t(f'\n关联的 {count} 个关键帧将保留上次保存的动作，并解除关联。',
                        f'\nLinked keyframes ({count}) will keep their last saved pose and become independent.')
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
        if ask(self, t('恢复 7 个内置表情？同名表情会被覆盖，关联的关键帧将同步更新。',
                       'Restore the 7 presets? This overwrites matching presets and updates linked keyframes.')):
            try:
                self.lib.restore_builtins()
            except (ValueError, OSError) as exc:
                warn(self, exc)
                return
            self.reload(self.current_name() or '中位', apply=True)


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
        self.edit = button(('编辑', 'Edit'), None,
                           ('修改开始时间、持续时间或结束时间', 'Edit the start, duration or end time.'), 'editMarker')
        self.delete = button(('删除', 'Delete'), None,
                             ('仅删除时间轴上的这一次', 'Remove only this occurrence.'), 'removeMarker')
        for action in (self.edit, self.delete):
            action.setFixedSize(68, 26)
            bar.addWidget(action)
        self.setFixedSize(148, 34)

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


class LoopCount(W.QSpinBox):
    def __init__(self):
        super().__init__()
        self.setObjectName('loopCount')
        self.setRange(1, MAX_LOOP_COUNT)
        self.setFixedSize(38, 25)
        self.setButtonSymbols(W.QAbstractSpinBox.NoButtons)
        self.setAlignment(Qt.AlignCenter)
        self.setKeyboardTracking(False)
        bind(self, '循环次数', 'Loop count', method='setAccessibleName')
        bind(self, f'总共播放 1 到 {MAX_LOOP_COUNT} 次，包含首遍。往返播放时一来一回算一次。',
             f'Play 1 to {MAX_LOOP_COUNT} cycles including the first. A round trip counts as one cycle.',
             method='setToolTip')

    def wheelEvent(self, event):
        event.ignore()


class Timeline(W.QFrame):
    def __init__(self, ui):
        super().__init__()
        self.ui = ui
        self.lib = ui.library
        self.setObjectName('timeline')
        self.cursor = 0
        self.resume = False
        self.reverse = False
        self.completed_cycles = 0
        self.tiles = {}
        self.blink_preview = None
        self.timer = C.QTimer(self)
        self.timer.setTimerType(Qt.PreciseTimer)
        self.timer.timeout.connect(self.tick)

        layout = line(self, 3, (16, 7, 16, 3), True)
        top = line()
        layout.addLayout(top)
        self.fold = button(('▾  关键帧', '▾  Keyframes'), self.collapse,
                           ('收起或展开时间轴', 'Collapse or expand the timeline.'), 'fold')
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
        self.play = button(('▶  播放', '▶  Play'), self.toggle,
                           ('从起点播放，或从暂停、预览位置继续', 'Play from the start or resume from the playhead.'), 'play')
        self.play.setFixedSize(88, 33)
        controls = W.QGridLayout()
        controls.setContentsMargins(0, 0, 0, 0)
        controls.setHorizontalSpacing(7)
        controls.setVerticalSpacing(4)
        controls.addWidget(self.play, 0, 0)
        self.save = button(('保存', 'Save'), self.save_clip,
                           ('命名并保存当前时间轴', 'Name and save this timeline.'), 'saveClip')
        bind(self.save, '保存时间轴', 'Save timeline', method='setAccessibleName')
        self.save.setFixedSize(88, 31)
        controls.addWidget(self.save, 1, 0)
        self.open_clip_button = button(('打开', 'Open'), self.open_clip,
                                       ('打开已保存的关键帧动画', 'Open a saved animation.'), 'openClip')
        bind(self.open_clip_button, '打开时间轴', 'Open timeline', method='setAccessibleName')
        self.open_clip_button.setFixedSize(74, 33)
        controls.addWidget(self.open_clip_button, 0, 1)
        self.close_clip_button = button(('关闭', 'Close'), self.close_clip,
                                        ('清空当前时间轴，保留存档和表情库',
                                         'Clear this timeline and keep saved clips and expressions.'), 'closeClip')
        bind(self.close_clip_button, '关闭时间轴', 'Close timeline', method='setAccessibleName')
        self.close_clip_button.setFixedSize(74, 31)
        controls.addWidget(self.close_clip_button, 1, 1)
        player.addLayout(controls)
        player.setAlignment(controls, Qt.AlignTop)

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
        player.addWidget(self.track, 1, Qt.AlignTop)
        self.key_actions = MarkerActions(self.track)
        self.key_actions.edit.clicked.connect(lambda: self.handle_action())
        self.key_actions.delete.clicked.connect(lambda: self.handle_action(delete=True))

        self.current = TimeField('', '', 0, MAX_DURATION_MS)
        self.duration = TimeField('', '', MIN_DURATION_MS, MAX_DURATION_MS)
        bind(self.current, '当前时间', 'Current time', method='setAccessibleName')
        bind(self.current, '输入秒数，定位播放头', 'Enter seconds to move the playhead.', method='setToolTip')
        bind(self.duration, '总时长', 'Total duration', method='setAccessibleName')
        bind(self.duration, '延长时保留落点，缩短至末帧之前时按比例压缩关键帧',
             'Extending preserves key times. Shortening past the last keyframe scales their timing.',
             method='setToolTip')
        self.loop = bind(Check(), '循环', 'Loop')
        self.loop.setFixedHeight(25)
        bind(self.loop, '勾选后可设置循环次数。末尾没有过渡时间时往返播放。',
             'Enable Times to set the number of cycles. With no return gap, play back and forth.',
             method='setToolTip')
        self.loop_count = LoopCount()
        self.loop_count.installEventFilter(self)
        self.times_label = label(('次数', 'Times'), 'timesLabel')
        self.times_label.setBuddy(self.loop_count)
        clocks = line(spacing=6)
        player.addLayout(clocks)
        for field, title in ((self.current, ('当前 (s)', 'Time (s)')), (self.duration, ('总时长 (s)', 'Total (s)'))):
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
            if field is self.current:
                box.addWidget(self.loop, 0, Qt.AlignHCenter)
            else:
                repeats = line(spacing=3)
                repeats.addWidget(self.times_label)
                repeats.addWidget(self.loop_count)
                box.addLayout(repeats)
            box.addStretch()
            field.installEventFilter(self)
        self.loop.toggled.connect(self.loop_changed)
        self.loop_count.valueChanged.connect(self.loop_changed)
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

    def retranslate(self):
        # Keep the running clock, current pose and playhead untouched.
        self.refresh_palette(force=True)
        self.refresh_markers()
        self.update_count()
        self.show_hint()

    def update_count(self):
        keys, blinks = len(self.frames), len(self.blinks)
        caption = t(f'{keys} 帧', f'{keys} frame' if keys == 1 else f'{keys} frames')
        if blinks:
            caption += '   ·   ' + t(f'{blinks} 次眨眼', f'{blinks} blink' if blinks == 1 else f'{blinks} blinks')
        self.count.setText(caption)

    def show_hint(self, message=''):
        if not message:
            if self.blinks:
                message = t('拖动标记改时间   ·   点名称编辑或删除', 'Drag to retime  ·  Click a name to edit or delete')
            elif not self.frames:
                message = t('拖动表情到时间轴，第一帧从 0 秒开始', 'Drag an expression to the timeline  ·  First frame at 0 s')
            elif len(self.frames) == 1:
                message = t('点名称编辑或删除   ·   点击轨道定位，再拖入表情',
                            'Click the track, then drag in another expression')
            else:
                message = t('点击轨道定位   ·   拖绿点改时间   ·   点名称编辑或删除',
                            'Click to seek  ·  Drag dots to retime  ·  Click names to edit')
        self.hint.setTextFormat(Qt.PlainText)
        self.hint.setText(message)
        self.hint.setToolTip(message)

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

    def refresh_palette(self, *, force=False):
        names = self.lib.expressions
        if not force and tuple(self.tiles) == tuple(names) and self.card_row.count():
            return
        while self.card_row.count():
            widget = self.card_row.takeAt(0).widget()
            widget.hide()
            widget.deleteLater()
        self.tiles.clear()
        for name in names:
            tile = ExpressionTile(name, self.track, self.badge)
            caption = expression_title(name, names)
            if caption != display_name(name):
                tile.setText(tile.fontMetrics().elidedText(caption, Qt.ElideRight, 155).replace('&', '&&'))
                tile.setAccessibleName(caption)
                tile.setToolTip(tile.toolTip().replace(name, caption, 1))
            tile.dragging.connect(self.pause)
            tile.insert.connect(lambda title: self.insert(title, self.cursor))
            self.card_row.addWidget(tile)
            self.tiles[name] = tile
        self.blink_tile = ExpressionTile(BLINK_TILE, self.track, self.badge)
        caption = blink_title(names)
        self.blink_tile.setText(caption)
        self.blink_tile.setAccessibleName(caption)
        self.blink_tile.dragging.connect(self.pause)
        self.blink_tile.insert.connect(lambda _: self.insert(BLINK_TILE, self.cursor))
        self.card_row.addWidget(self.blink_tile)
        if not names:
            self.card_row.addWidget(label(('在左右眼面板新建表情，或恢复内置表情。',
                                          'Create an expression in either eye panel or restore the presets.')))

    def collapse(self):
        hiding = not self.content.isHidden()
        self.content.setHidden(hiding)
        arrow = '▸' if hiding else '▾'
        bind(self.fold, arrow + '  关键帧', arrow + '  Keyframes')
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
                combo.setCurrentIndex(combo.findData(source) if source else -1)
        self.ui.examples.sync()

    def rebuild(self, ms):
        self.key_actions.hide()
        self.completed_cycles = 0
        self.times = path_times(self.frames, getattr(self.lib, 'start_ms', 0))
        self.blink_times = [event['start_ms'] for event in self.blinks]
        ends = {t+f.get('hold_ms', 0) for t, f in zip(self.times, self.frames)}
        self.stops = sorted({0, *self.times, *ends}.union(
            stamp for event in self.blinks
            for stamp in blink_stops(event['start_ms'], event['duration_ms'])))
        self.sync_loop()
        self.refresh_markers()
        with C.QSignalBlocker(self.duration):
            self.duration.setValue(self.total/1000)
        with C.QSignalBlocker(self.current):
            self.current.setMaximum(self.total/1000)
        self.update_count()
        self.play.setEnabled(len(self.frames) >= 2 or bool(self.blinks)
                             or any(f.get('hold_ms', 0) for f in self.frames))
        self.close_clip_button.setEnabled(bool(self.frames or self.blinks))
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
                self.show_hint(t(f'「{frame["name"]}」保持时间超出可用区间，请缩短或换个时间',
                                 f'Shorten the hold on “{display_name(frame["name"])}” or move the keyframe.'))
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
                self.show_hint(t(f'最后一次眨眼到 {end/1000:.2f} 秒结束，请先移动或缩短眨眼',
                                 f'The last blink ends at {end/1000:.2f} s. Move or shorten it first.'))
                return
        new = self.times.copy()
        position = min(self.cursor, total)
        if new and total < new[-1]:
            # Make room for every pose even after rounding tightly spaced intervals.
            if total < (len(new)-1)*MIN_DURATION_MS:
                self.rebuild(self.cursor)
                minimum = (len(new)-1)*MIN_DURATION_MS/1000
                self.show_hint(t(f'保留所有关键帧至少需要 {minimum:.2f} 秒',
                                 f'Keeping all keyframes requires at least {minimum:.2f} s.'))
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
            self.show_hint(t('此处已有关键帧，请选择其他时间', 'A keyframe is already here. Choose another time.'))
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
            record = menu.addAction(t('在播放头记录整机姿态', 'Capture full pose at playhead'))
            if menu.exec(pos) == record:
                self.ui.finish_motion()
                self.put(f'姿态 {len(self.frames)+1:02}', self.ui.angles.copy(), self.cursor)
            return
        frame = self.frames[i]
        name, ms = frame['name'], self.times[i]
        menu.addAction(f'{ms/1000:.2f} s   ·   '+display_name(name).replace('&', '&&')).setEnabled(False)
        rename = menu.addAction(t('重命名', 'Rename'))
        move = menu.addAction(t('修改时间…', 'Edit timing…'))
        source = frame.get('expression')
        update = menu.addAction(t('更新颈部、嘴和双腿', 'Update neck, jaw and legs') if source else
                                t('用当前整机姿态更新', 'Update from current pose'))
        menu.addSeparator()
        delete = menu.addAction(t('删除此帧', 'Delete keyframe'))
        action = menu.exec(pos)
        if action == rename:
            title, ok = W.QInputDialog.getText(self, t('重命名关键帧', 'Rename keyframe'),
                                                t('帧名称', 'Keyframe name'), text=display_name(name))
            if ok and title.strip() not in (name, display_name(name)):
                items = list(zip(self.times, self.frames))
                items[i] = ms, dict(frame, name=title.strip())
                self.persist(items, self.cursor)
        elif action == move:
            self.edit_time(i)
        elif action == update:
            if source:
                question = t(f'更新「{name}」的颈部、嘴和双腿？双眼仍跟随「{source}」。',
                             f'Update the neck, jaw and legs for “{display_name(name)}”? '
                             f'The eyes will stay linked to “{expression_title(source, self.lib.expressions)}”.')
            else:
                question = t(f'用当前 46 轴姿态更新「{name}」？',
                             f'Update “{display_name(name)}” from the current pose of all 46 joints?')
            if ask(self, question):
                self.put(name, self.ui.angles.copy(), ms, expression=source)
        elif action == delete:
            self.remove(i)

    def save_clip(self):
        if not self.frames and not self.blinks:
            self.show_hint(t('请先添加表情或眨眼，再保存时间轴', 'Add an expression or blink before saving.'))
            return
        self.pause()
        path = save_named(self, self.lib)
        if path:
            self.show_hint(t('已保存  ·  ', 'Saved  ·  ') + path.name)
            bind(self.save, f'上次保存到 {path}\n再次保存可以另取名称。',
                 f'Last saved to {path}\nSave again to choose a new name.', method='setToolTip')

    def open_clip(self):
        self.pause()
        path = choose_clip(self, self.lib)
        if path:
            self.load_clip(path)

    def close_clip(self):
        self.pause()
        if not ask(self, t('关闭当前时间轴并清空所有关键帧和眨眼？未另存的修改会丢失。已保存的动画和表情库会保留。',
                           'Close this timeline and clear all keyframes and blinks? Unsaved changes will be lost. '
                           'Saved clips and expressions will be kept.')):
            return
        try:
            self.lib.save_frames([], blinks=[], loop=False, loop_count=DEFAULT_LOOP_COUNT)
        except (ValueError, OSError) as exc:
            warn(self, exc)
            return
        self.interrupt()
        self.rebuild(0)
        bind(self.save, '命名并保存当前时间轴', 'Name and save this timeline.', method='setToolTip')

    def load_clip(self, path):
        self.pause()
        if (self.frames or self.blinks) and not ask(
                self, t('打开后将替换当前时间轴。同名表情沿用当前表情库的内容。继续吗？',
                        'Replace this timeline? Matching expressions will use your current library.')):
            return
        try:
            self.lib.load_snapshot(path)
        except (ValueError, OSError) as exc:
            warn(self, exc)
            return
        self.rebuild(0)
        self.scrub(0)
        self.show_hint(t('已打开  ·  ', 'Opened  ·  ') + C.QFileInfo(str(path)).fileName())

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
            self.show_hint(t('请先把总时长延长到至少 0.10 秒', 'Increase the duration to at least 0.10 s.'))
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
            self.show_hint(t('两次眨眼不能重叠，请换一个位置', 'Blinks cannot overlap. Choose another time.'))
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
                f"{event['start_ms']/1000:.2f} s  ·  {t('眨眼', 'Blink')} {event['duration_ms']/1000:.2f} s")
            actions[target.addAction(t('修改眨眼时间…', 'Edit blink timing…'))] = i, 'edit'
            actions[target.addAction(t('删除这次眨眼', 'Delete blink'))] = i, 'delete'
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

    def sync_loop(self):
        with C.QSignalBlocker(self.loop), C.QSignalBlocker(self.loop_count):
            self.loop.setChecked(getattr(self.lib, 'loop', False))
            self.loop_count.setValue(getattr(self.lib, 'loop_count', DEFAULT_LOOP_COUNT))
        self.loop_count.setEnabled(self.loop.isChecked())
        self.times_label.setEnabled(self.loop.isChecked())

    def loop_changed(self):
        toggled = self.loop.isChecked() != self.lib.loop
        try:
            self.lib.save_frames(self.frames, duration_ms=self.total, loop=self.loop.isChecked(),
                                 loop_count=self.loop_count.value())
        except (ValueError, OSError) as exc:
            self.sync_loop()
            warn(self, exc)
            return
        self.sync_loop()
        if not toggled:
            return
        self.completed_cycles = 0
        self.reverse = False
        if self.times and not self.times[0] <= self.cursor <= self.times[-1]:
            self.scrub(self.cursor)

    def scrub(self, ms):
        self.pause()
        self.completed_cycles = 0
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
                previous = self.resume, self.reverse, self.completed_cycles
                self.ui.apply(origin)
                self.resume, self.reverse, self.completed_cycles = previous
                return
            self.commit_preview()
            bind(self.play, '▶  播放', '▶  Play')
            self.resume = True

    def interrupt(self):
        self.pause()
        self.completed_cycles = 0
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
        # A delayed window activation must not refocus a time editor and pause
        # the first frame. Commit pending numeric edits before starting playback.
        self.play.setFocus(Qt.OtherFocusReason)
        self.ui.timer.stop()
        if not self.resume or (self.cursor >= self.total and not self.reverse):
            self.scrub(0)
            if not self.resume:
                return
        bind(self.play, 'Ⅱ  暂停', 'Ⅱ  Pause')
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
        if ms != (0 if self.reverse else self.total):
            return
        if (self.loop.isChecked() and not self.reverse and self.times
                and self.times[0] == 0 and self.times[-1] == self.total
                and self.frames[-1]['angles'] != self.frames[0]['angles']):
            # No return gap. Count this cycle only after reaching zero again.
            self.reverse = True
            return
        self.reverse = False
        self.completed_cycles += 1
        if self.loop.isChecked() and self.completed_cycles < self.loop_count.value():
            self.seekbar(0)
        else:
            self.interrupt()
            self.ui.apply({})
            self.select_source()


EDITOR_CSS = """
QFrame#pairBar {border-bottom:1px solid #e3ecf0;background:white;}
QLabel#pairReadout {color:#087b70;font-size:13px;}
QFrame#timeline {background:#ffffff;border-top:1px solid #d9e4eb;}
QFrame#expressionPanel {border:1px solid #dce7ec;background:#f7fafc;border-radius:9px;}
QFrame#expressionPanel QComboBox {padding:5px 6px;}
QFrame#expressionPanel QLabel#section {font-size:14px;}
QLineEdit {border:1px solid #d3dfe7;background:white;color:#17364d;border-radius:5px;padding:4px 7px;min-height:20px;}
QLineEdit:focus {border:1px solid #078578;}
QPushButton#plain {padding:5px 7px;}
QPushButton#danger {padding:5px;color:#ab402c;}
QPushButton#danger:hover {background:#fdeaeb;}
QPushButton#more {font-weight:700;padding:4px;}
QPushButton#more::menu-indicator {width:0;}
QPushButton#outline {padding:5px 6px;border:1px solid #d6e1e7;background:white;}
QPushButton#outline::menu-indicator {subcontrol-position:right center;right:5px;}
QPushButton#outline[hasMenu="true"] {padding-right:18px;}
QPushButton#outline:hover {background:#eff6f9;border-color:#c5d5dd;}
QPushButton#saveExpression {padding:6px 8px;background:#d9eeeb;color:#056d62;font-weight:600;}
QPushButton#saveExpression:hover {background:#c5e7e1;}
QPushButton#saveExpression:disabled {background:#edf2f6;color:#8596a5;}
QPushButton#openClip,QPushButton#closeClip {padding:4px 8px;color:#235067;font-weight:600;background:#f5f8fa;border:1px solid #d5e1e8;}
QPushButton#openClip:hover,QPushButton#closeClip:hover {background:#e5f0f5;border-color:#b6cbd6;}
QPushButton#closeClip:disabled {background:#f0f4f7;color:#92a4b3;}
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
QLabel#timesLabel {font-size:13px;color:#193548;}
QSpinBox#loopCount {font:14px "Consolas";padding:0 2px;border-radius:5px;border:1px solid #d5e1e8;background:#f8fafc;color:#1d3448;selection-background-color:#087e72;}
QSpinBox#loopCount:focus {border:1px solid #078378;background:white;}
QSpinBox#loopCount:disabled {color:#92a4b3;background:#f0f4f7;border-color:#e7edf1;}
QLabel#timesLabel:disabled {color:#92a4b3;}
QScrollBar:horizontal {height:7px;background:#f3f7fa;}
QScrollBar::handle:horizontal {background:#bccdd9;border-radius:3px;min-width:32px;}
QScrollBar::add-line:horizontal,QScrollBar::sub-line:horizontal {width:0;}
QMenu {background:white;color:#274258;border:1px solid #d6e2e8;padding:5px;}
QMenu::item {padding:6px 20px;border-radius:4px;}
QMenu::item:selected {background:#e2f6f2;color:#00746a;}
"""

