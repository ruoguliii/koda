"""One-shot, non-destructive eyelid motion on top of the interpolated pose."""
from PySide6 import QtCore as C, QtWidgets as W
from PySide6.QtCore import Qt

if __package__:
    from .koda_i18n import display_name, t
    from .pose_library import MIN_BLINK_MS, MAX_BLINK_MS, MIN_DURATION_MS, MAX_DURATION_MS
    from .pose_track import TimeField
else:
    from koda_i18n import display_name, t
    from pose_library import MIN_BLINK_MS, MAX_BLINK_MS, MIN_DURATION_MS, MAX_DURATION_MS
    from pose_track import TimeField

# The existing closed-lid avoidance pose clears the enlarged sclera supports.
CLOSED = {side + '_' + axis: value for side in 'AB' for axis, value in
          [('Gaze_Yaw', 0.), ('Gaze_Pitch', -7.), ('Blink_Upper', 30.), ('Blink_Lower', 18.)]}


def blink_pose(base, elapsed, duration):
    """Close for 40%, hold for 20%, reopen for 40%. Never change the source pose."""
    if elapsed <= 0 or elapsed >= duration:
        return base
    t = min(1., min(elapsed, duration-elapsed) / (.4*duration))
    w = t*t*(3.-2.*t)
    pose = base.copy()
    for key, goal in CLOSED.items():
        pose[key] = (1.-w)*base[key] + w*goal
    return pose


def blink_stops(start, duration):
    # Respect short blinks even if the display is busy. Ensure that both edges
    # of the fully closed interval are sampled, in either playback direction.
    return [start+round(i*duration/5) for i in range(6)]


class _EventDialog(W.QDialog):
    """Edit in seconds, then validate exact integer milliseconds on one track."""
    def __init__(self, parent, name, start, duration, total, others, *, blink, editing):
        super().__init__(parent)
        self.blink = blink
        self.total = total
        self.others = others
        if blink:
            self.setWindowTitle(t('编辑眨眼', 'Edit blink') if editing else t('插入眨眼', 'Insert blink'))
        else:
            self.setWindowTitle(t('编辑关键帧', 'Edit keyframe'))
        self.setFixedWidth(398)
        self.setStyleSheet("""
            QDialog {background:white;}
            QLabel#eventTitle {font-size:17px; font-weight:700; color:#233b4d;}
            QLabel#blinkBadge {background:#ffcf38; border:1px solid #dfa91a; border-radius:3px;}
            QLabel#keyBadge {background:#04916f; border-radius:7px;}
            QPushButton#preset {background:#f3f6f8; color:#405973; border:1px solid #dbe4e9; padding:6px;}
            QPushButton#preset:checked {background:#fff2bd; color:#774709; border-color:#e8b72a; font-weight:600;}
            QPushButton#preset:hover {border-color:#d6a431;}
            QPushButton#play {min-width:58px;}
        """)
        layout = W.QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 17)
        layout.setSpacing(12)
        heading = W.QHBoxLayout()
        icon = W.QLabel()
        icon.setObjectName('blinkBadge' if blink else 'keyBadge')
        icon.setFixedSize(14, 14)
        heading.addWidget(icon)
        title = W.QLabel()
        title.setObjectName('eventTitle')
        title.ensurePolished()
        title.setTextFormat(Qt.PlainText)
        title.setText(title.fontMetrics().elidedText(name, Qt.ElideRight, 193))
        title.setToolTip(name)
        heading.addWidget(title)
        heading.addStretch()
        length = W.QLabel(t('总时长  {:.2f} 秒', 'Total  {:.2f} s').format(total/1000))
        length.setObjectName('hint')
        heading.addWidget(length)
        layout.addLayout(heading)

        # Allow out-of-bounds input during editing. In particular, when moving a
        # start near the end of the clip, show the actual end instead of clamping.
        clocks = W.QGridLayout()
        clocks.setVerticalSpacing(9)
        self.start = TimeField(t('开始时间', 'Start time'),
                               t('修改开始时间，保持持续时长', 'Move the start time and keep the same duration.'),
                               0, MAX_DURATION_MS)
        self.end = TimeField(t('结束时间', 'End time'),
                             t('修改结束时间，自动计算持续时长', 'Change the end time to recalculate the duration.'),
                             0, 2*MAX_DURATION_MS)
        duration_label = t('眨眼时长', 'Blink duration') if blink else t('保持时长', 'Hold duration')
        tip = (t('从开始闭眼到重新睁开的总时间', 'Time from starting to close the eyes until they reopen.') if blink else
               t('保持当前表情的时间，之后开始过渡', 'How long to hold this expression before the transition starts.'))
        self.duration = TimeField(duration_label, tip, -MAX_DURATION_MS, 2*MAX_DURATION_MS)
        for i, (field, ms) in enumerate(((self.start, start), (self.end, start+duration),
                                         (self.duration, duration))):
            clocks.addWidget(W.QLabel(field.accessibleName()), i, 0)
            field.setValue(ms/1000)
            field.setFixedWidth(110)
            clocks.addWidget(field, i, 1)
            clocks.addWidget(W.QLabel(t('秒', 's')), i, 2)
        clocks.setColumnStretch(0, 1)
        layout.addLayout(clocks)
        self.buttons = {}
        if blink:
            presets = W.QHBoxLayout()
            for ms in (100, 200, 500):
                btn = W.QPushButton(t('{:g} 秒', '{:g} s').format(ms/1000))
                btn.setObjectName('preset')
                btn.setAutoDefault(False)
                btn.setCheckable(True)
                btn.setCursor(Qt.PointingHandCursor)
                btn.clicked.connect(lambda checked, value=ms: self.set_length(value))
                self.buttons[ms] = btn
                presets.addWidget(btn)
            layout.addLayout(presets)
        self.status = W.QLabel()
        self.status.setTextFormat(Qt.PlainText)
        self.status.setWordWrap(True)
        self.status.setMinimumHeight(36)
        layout.addWidget(self.status)
        actions = W.QHBoxLayout()
        actions.addStretch()
        cancel = W.QPushButton(t('取消', 'Cancel'))
        cancel.setObjectName('outline')
        cancel.setAutoDefault(False)
        cancel.clicked.connect(self.reject)
        actions.addWidget(cancel)
        self.ok = W.QPushButton(t('确定', 'OK') if editing else t('插入', 'Insert'))
        self.ok.setObjectName('play')
        self.ok.setDefault(True)
        self.ok.clicked.connect(self.accept)
        actions.addWidget(self.ok)
        layout.addLayout(actions)
        for field in (self.start, self.end, self.duration):
            field.setKeyboardTracking(True)
            field.valueChanged.connect(self.changed)
        self.validate()

    def values(self):
        return round(1000*self.start.value()), round(1000*self.duration.value())

    def set_length(self, ms):
        self.duration.setValue(ms/1000)
        self.validate()

    def changed(self):
        start, duration = self.values()
        if self.sender() is self.end:
            with C.QSignalBlocker(self.duration):
                self.duration.setValue((round(self.end.value()*1000)-start)/1000)
        else:
            with C.QSignalBlocker(self.end):
                self.end.setValue((start+duration)/1000)
        self.validate()

    def validate(self):
        start, duration = self.values()
        end = start+duration
        for ms, btn in self.buttons.items():
            btn.setChecked(ms == duration)
        error = ''
        if duration < 0:
            error = t('结束时间不能早于开始时间。', 'The end time cannot be earlier than the start time.')
        elif end > self.total:
            error = t('超出总时长 {:.2f} 秒，请提前开始或缩短时长。',
                      'The timeline ends at {:.2f} s. Start earlier or shorten the duration.').format(self.total/1000)
        elif self.blink and not MIN_BLINK_MS <= duration <= MAX_BLINK_MS:
            error = t('眨眼时长应在 {:.2f} 至 {:.2f} 秒之间。',
                      'Set a blink duration between {:.2f} and {:.2f} s.').format(MIN_BLINK_MS/1000, MAX_BLINK_MS/1000)
        elif not self.blink and any(abs(start-t) < MIN_DURATION_MS for t, _ in self.others):
            error = t('该时间已有关键帧，请调整开始时间。', 'A keyframe already starts here. Choose another start time.')
        elif any(start < t+hold and end > t for t, hold in self.others):
            if self.blink:
                error = t('与另一次眨眼重叠，请调整开始时间或时长。',
                          'Blinks overlap. Change the start time or duration.')
            else:
                error = t('与其他关键帧重叠，请调整开始时间或保持时长。',
                          'Keyframes overlap. Change the start time or hold duration.')
        if self.blink:
            hint = t('闭眼后睁开，继续原表情。', 'The eyes close, then reopen and resume the expression.')
        elif not duration:
            hint = t('保持时长为 0 秒，下一段过渡可立即开始。', 'With no hold, the next transition starts immediately.')
        elif any(t == end for t, _ in self.others):
            hint = t('保持到下一帧开始，两个表情之间将直接切换。',
                     'This expression holds until the next keyframe, then switches instantly.')
        else:
            hint = t('保持当前表情至 {:.2f} 秒，随后可过渡到下一帧。',
                     'Hold until {:.2f} s, then transition to the next keyframe.').format(end/1000)
        self.ok.setEnabled(not error)
        self.status.setStyleSheet('font-size:13px;color:'+('#ae4422' if error else '#486479'))
        self.status.setText(error or hint)

    def accept(self):
        if self.ok.isEnabled():
            super().accept()


class BlinkDialog(_EventDialog):
    def __init__(self, parent, start, duration, total, others, editing=False):
        intervals = [(b['start_ms'], b['duration_ms']) for b in others]
        super().__init__(parent, t('双眼眨眼', 'Blink both eyes'), start, duration, total, intervals,
                         blink=True, editing=editing)


class KeyDialog(_EventDialog):
    def __init__(self, parent, name, start, duration, total, others):
        super().__init__(parent, display_name(name), start, duration, total, others,
                         blink=False, editing=True)
