"""Drag sources, key markers and scrub input for the Koda pose timeline."""
from bisect import bisect_left

from PySide6 import QtCore as C, QtGui as G, QtWidgets as W
from PySide6.QtCore import Qt

if __package__:
    from .koda_i18n import bind, display_name, t
    from .pose_library import DEFAULT_BLINK_MS, MIN_BLINK_MS
else:
    from koda_i18n import bind, display_name, t
    from pose_library import DEFAULT_BLINK_MS, MIN_BLINK_MS

GREEN = "#04916f"
# This key cannot collide with a user-created expression, even one named 眨眼.
BLINK_TILE = "\x00blink"
BLINK_CSS = """
QPushButton#blinkTile {font-weight:600;font-size:14px;padding:2px 12px 2px 22px;
    background:#ffe17d;border:1px solid #efc347;border-radius:7px;color:#694803;}
QPushButton#blinkTile:hover,QPushButton#blinkTile:focus {background:#ffda5b;border-color:#d79609;}
QPushButton#blinkTile:pressed {background:#ffcb35;}
"""


class ExpressionTile(W.QPushButton):
    """Carry a library key or the dedicated blink event key."""
    insert = C.Signal(str)
    dragging = C.Signal()

    def __init__(self, name, track, badge):
        super().__init__()
        self.name = name
        self.track, self.badge = track, badge
        self.active = False
        self.origin = None
        if name == BLINK_TILE:
            self.setObjectName("blinkTile")
            self.setStyleSheet(BLINK_CSS)
            name = t("眨眼", "Blink")
            self.setToolTip(t("拖到时间轴或双击插入眨眼，点击黄色条修改时长",
                              "Drag to the timeline or double-click to add a blink. Click its yellow bar to edit the duration."))
        else:
            self.setObjectName("expressionTile")
            name = display_name(name)
            self.setToolTip(name + "\n" + t("拖到时间轴，或双击放到当前时间",
                                           "Drag to the timeline or double-click to insert at the playhead."))
        self.setAccessibleName(name)
        self.setCursor(Qt.OpenHandCursor)
        self.setFixedHeight(31)
        self.setAutoDefault(False)
        self.ensurePolished()
        self.setText(self.fontMetrics().elidedText(name, Qt.ElideRight, 155).replace("&", "&&"))

    def paintEvent(self, event):
        super().paintEvent(event)
        p = G.QPainter(self)
        p.setRenderHint(G.QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        grip = "#699595" if self.underMouse() else "#8ca5b4"
        p.setBrush(G.QColor("#906613" if self.name == BLINK_TILE else grip))
        for dx in (9, 13):
            for dy in (-4, 0, 4):
                p.drawEllipse(C.QPointF(dx, self.height()/2+dy), 1.08, 1.08)
        p.end()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.origin = e.position().toPoint()
            self.setCursor(Qt.ClosedHandCursor)
        super().mousePressEvent(e)

    def begin_drag(self, e):
        if not self.active and self.origin is not None:
            if (e.position().toPoint()-self.origin).manhattanLength() >= W.QApplication.startDragDistance():
                self.active = True
                self.setDown(False)
                self.dragging.emit()
                self.badge.setPixmap(self.grab())
                self.badge.resize(self.size())

    def mouseMoveEvent(self, e):
        # Stay inside this editor. Qt continues to send moves and the release to
        # the pressed tile even outside its scroll area. No native drag loop.
        if self.origin is None or not e.buttons() & Qt.LeftButton:
            return
        self.begin_drag(e)
        if self.active:
            pos = self.mapToGlobal(e.position().toPoint())
            local = self.badge.parentWidget().mapFromGlobal(pos)
            self.badge.move(local.x()-self.width()//2, local.y()-self.height()-6)
            self.badge.show()
            self.badge.raise_()
            self.track.preview_drop(self.name, self.track.mapFromGlobal(pos))

    def cancel(self):
        self.origin = None
        self.setDown(False)
        self.setCursor(Qt.OpenHandCursor)
        if self.active:
            self.active = False
            self.badge.hide()
            self.track.clear_preview()

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.begin_drag(e)
            if self.active:
                pos = self.track.mapFromGlobal(self.mapToGlobal(e.position().toPoint()))
                self.cancel()
                if self.track.rect().contains(pos):
                    self.track.dropped.emit(self.name, self.track.drop_time(pos, self.name))
                return
            self.origin = None
            self.setCursor(Qt.OpenHandCursor)
        super().mouseReleaseEvent(e)

    def focusOutEvent(self, e):
        self.cancel()
        super().focusOutEvent(e)

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.origin = None
            self.setDown(False)
            self.insert.emit(self.name)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.cancel()
        elif e.key() in (Qt.Key_Enter, Qt.Key_Return, Qt.Key_Space):
            if not e.isAutoRepeat():
                self.insert.emit(self.name)
        else:
            super().keyPressEvent(e)


class PreviewEdit(W.QLineEdit):
    """Draw transient readouts without re-editing all 46 text fields on every video frame."""
    preview = None

    def show_number(self, text):
        if self.preview != text:
            self.preview = text
            self.update()

    def paintEvent(self, event):
        if self.preview is None:
            return super().paintEvent(event)
        p = G.QPainter(self)
        p.setPen(self.palette().text().color())
        p.drawText(self.rect(), Qt.AlignCenter, self.preview)
        p.end()


class TimeField(W.QDoubleSpinBox):
    """Commit seconds on Return/focus-out. Wheel over the field should not retime a clip."""
    def __init__(self, title, tip, low, high):
        super().__init__()
        self.setLineEdit(PreviewEdit())
        self.setAccessibleName(title)
        self.setToolTip(tip)
        self.setObjectName("seconds")
        self.setLocale(C.QLocale.c())
        self.setButtonSymbols(W.QAbstractSpinBox.NoButtons)
        self.setAlignment(Qt.AlignCenter)
        self.setKeyboardTracking(False)
        self.setDecimals(2)
        self.setRange(low / 1000, high / 1000)
        self.setSingleStep(.01)
        self.setFixedSize(78, 30)

    def wheelEvent(self, event):
        event.ignore()


class PoseTrack(W.QSlider):
    """Grab a marker to retime it. Only the unoccupied rail scrubs."""
    activated = C.Signal(int)
    markerPressed = C.Signal()
    editTime = C.Signal(int)
    preview = C.Signal(str)
    dropped = C.Signal(str, int)
    moved = C.Signal(int, int)
    menu = C.Signal(int, C.QPoint)
    blinkEdit = C.Signal(int)
    blinkActions = C.Signal(int)
    blinkMenu = C.Signal(int, C.QPoint)
    blinkMoved = C.Signal(int, int)
    y = 17
    pad = 12

    def __init__(self):
        super().__init__(Qt.Horizontal)
        bind(self, "关键帧时间轴", "Keyframe timeline", "setAccessibleName")
        self.setSingleStep(10)
        self.setPageStep(100)
        self.setMouseTracking(True)
        self.setFixedHeight(69)
        self.setMinimumWidth(120)
        self.setCursor(Qt.PointingHandCursor)
        self.times, self.names, self.labels, self.holds = [], [], [], []
        self.marker_gap = 17
        self.blinks, self.blink_labels = (), []
        self.grab_blink = self.hover_blink = -1
        self.ghost_blink = False
        self.ghost = self.grab_label = None
        self.moving = False
        self.textfont = G.QFont(self.font())
        self.textfont.setPixelSize(12)

    def set_marks(self, times, frames, total, blinks=()):
        self.blinks = blinks
        self.hover_blink = -1
        self.times = times
        self.names = [f["name"] for f in frames]
        self.sources = [f.get("expression") for f in frames]
        self.holds = [f.get("hold_ms", 0) for f in frames]
        self.setRange(0, total)
        self.layout_labels()
        self.update()

    def point(self, ms):
        return self.pad + (self.width()-2*self.pad) * ms / max(1, self.maximum())

    def timestamp(self, x):
        frac = (x-self.pad) / max(1, self.width()-2*self.pad)
        return max(0, min(self.maximum(), round(frac*self.maximum()/10)*10))

    def nearest(self, x, radius=7):
        ms = (x-self.pad)*self.maximum()/max(1, self.width()-2*self.pad)
        k = bisect_left(self.times, ms)
        return min((j for j in (k-1, k) if 0 <= j < len(self.times)
                    and abs(x-self.point(self.times[j])) <= radius),
                   key=lambda j: abs(x-self.point(self.times[j])), default=-1)

    def layout_labels(self):
        # Keep green labels clickable even when a blink covers their key.
        fm = G.QFontMetrics(self.textfont)
        width = self.width()
        count = len(self.times) + len(self.blinks)
        self.marker_gap = max(9, min(17, int(.85*(width-2*self.pad)/max(1, count))))
        padding = 5 if count*36 > width else 10
        lanes = [[], []]

        def place(x, text):
            size = min(width, 144, fm.horizontalAdvance(text)+padding)
            left = max(0, min(x-size/2, width-size))
            title = fm.elidedText(text, Qt.ElideRight, size-4)
            for row, lane in enumerate(lanes):
                index = bisect_left(lane, x, key=lambda r: r.center().x())
                lo = lane[index-1].right()+2 if index else 0
                hi = (lane[index].left()-2 if index < len(lane) else width)-size
                if lo <= hi and lo-10 <= left <= hi+10:
                    rect = C.QRectF(max(lo, min(hi, left)), 28+row*20, size, 19)
                    lane.insert(index, rect)
                    return rect, title
            rect = C.QRectF(left, 28+len(lanes)*20, size, 19)
            lanes.append([rect])
            return rect, title

        self.labels = [(i, *place(self.point(ms), display_name(self.names[i])))
                       for i, ms in enumerate(self.times)]
        self.blink_labels = [place(self.blink_rect(i).center().x(), t("眨眼", "Blink"))
                             for i in range(len(self.blinks))]
        height = 29+20*len(lanes)
        if self.height() != height:
            self.setFixedHeight(height)

    def interval_rect(self, start, duration):
        # Use exact endpoints on the common time scale, even below one pixel.
        left = self.point(start)
        return C.QRectF(left, self.y-7, self.point(start+duration)-left, 14)

    def blink_rect(self, i):
        event = self.blinks[i]
        return self.interval_rect(event["start_ms"], event["duration_ms"])

    def blink_hit(self, pos):
        if not self.blinks:
            return -1
        if pos.y() >= 28:
            return next((i for i, (rect, _) in enumerate(self.blink_labels) if rect.contains(pos)), -1)
        if abs(pos.y()-self.y) > 8:
            return -1
        # A green dot drawn on top of a bar retains its own click and drag target.
        if abs(pos.y()-self.y) <= 5 and self.nearest(pos.x(), min(5, self.marker_gap/2)) >= 0:
            return -1
        # Widen the hit area of tiny intervals only, never their painted length.
        closest, gap = -1, 5
        for i in range(len(self.blinks)):
            rect = self.blink_rect(i)
            if rect.left() <= pos.x() < rect.right():
                return i
            distance = abs(pos.x()-rect.center().x())
            if distance < gap:
                closest, gap = i, distance
        return closest

    @staticmethod
    def draw_blink_bar(p, rect, active, ghost=False):
        edge = G.QColor("#b27800" if active else "#d89b11")
        fill = G.QColor("#ffc324" if active else "#ffda53")
        if ghost:
            fill.setAlpha(175)
        p.setBrush(fill)
        if rect.width() < 2:
            # A subpixel interval still has a visible mark on long timelines.
            p.setPen(Qt.NoPen)
            x = rect.center().x()
            w = max(rect.width(), 1./p.device().devicePixelRatioF())
            p.drawRect(C.QRectF(x-w/2, rect.top(), w, rect.height()))
        else:
            p.setPen(G.QPen(edge, 1, Qt.DashLine if ghost else Qt.SolidLine))
            radius = min(2.5, (rect.width()-1)/2)
            p.drawRoundedRect(rect.adjusted(.5, .5, -.5, -.5), radius, radius)

    def paint_blinks(self, p):
        for i, event in enumerate(self.blinks):
            start = event["start_ms"]
            active = (i in (self.grab_blink, self.hover_blink)
                      or start <= self.value() < start+event["duration_ms"])
            bar = self.blink_rect(i)
            self.draw_blink_bar(p, bar, active)
            rect, text = self.blink_labels[i]
            p.setPen(Qt.NoPen)
            p.setBrush(G.QColor("#ffe994" if active else "#fff4ce"))
            p.drawRoundedRect(rect, 5, 5)
            p.setPen(G.QColor("#724e00"))
            p.drawText(rect, Qt.AlignCenter, text)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.layout_labels()

    def paintEvent(self, event):
        p = G.QPainter(self)
        p.setRenderHint(G.QPainter.Antialiasing)
        p.setFont(self.textfont)
        end = self.width()-self.pad
        cursor = self.point(self.value())
        def rail(x, color):
            p.setPen(G.QPen(G.QColor(color), 4, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(C.QPointF(self.pad, self.y), C.QPointF(x, self.y))
        def disc(x, radius, color):
            p.setPen(Qt.NoPen)
            p.setBrush(G.QColor(color))
            p.drawEllipse(C.QPointF(x, self.y), radius, radius)
        rail(end, "#d6e2e9")
        if cursor > self.pad:
            rail(cursor, "#40b69e")
        # Paint connectors first so no line crosses a caption in the front row.
        for i, r, _ in self.labels:
            if r.top() > 40:
                x = self.point(self.times[i])
                p.setPen(G.QPen(G.QColor("#c6dcd8"), 1))
                p.drawLine(C.QPointF(x, 25), C.QPointF(x, r.top()))
        for i, (r, _) in enumerate(self.blink_labels):
            if r.top() > 40:
                x = self.blink_rect(i).center().x()
                p.setPen(G.QPen(G.QColor("#ecd07d"), 1))
                p.drawLine(C.QPointF(x, 24), C.QPointF(x, r.top()))
        for i, r, title in self.labels:
            active = self.value() == self.times[i] or self.grab_label == i
            p.setPen(Qt.NoPen)
            p.setBrush(G.QColor("#d9f4ec" if active else "#f0f8f6"))
            p.drawRoundedRect(r, 5, 5)
            p.setPen(G.QColor("#006553" if active else "#207262"))
            p.drawText(r, Qt.AlignCenter, title)
        # Keep both the duration bar and any coincident key visible.
        self.paint_blinks(p)
        if self.ghost_blink and self.ghost is not None:
            duration = (self.blinks[self.grab_blink]["duration_ms"] if self.grab_blink >= 0
                        else min(DEFAULT_BLINK_MS, self.maximum()-self.ghost))
            self.draw_blink_bar(p, self.interval_rect(self.ghost, duration), True, ghost=True)
        radius = min(5, self.marker_gap/2-1)
        for ms, hold in zip(self.times, self.holds):
            x = self.point(ms)
            disc(x, radius+1.5, "white")
            disc(x, radius, GREEN)
            if hold:
                p.setPen(G.QPen(G.QColor(GREEN), 2.5, Qt.SolidLine, Qt.RoundCap))
                p.drawLine(C.QPointF(x, 25), C.QPointF(self.point(ms+hold), 25))
        occupied = self.nearest(cursor, 13) >= 0 or any(
            self.blink_rect(i).adjusted(-8, 0, 8, 0).contains(C.QPointF(cursor, self.y))
            for i in range(len(self.blinks)))
        p.setBrush(Qt.NoBrush if occupied else G.QColor("white"))
        p.setPen(G.QPen(G.QColor("#17495b"), 2.2))
        ring = min(8, self.marker_gap/2+.5)
        p.drawEllipse(C.QPointF(cursor, self.y), ring, ring)
        if self.ghost is not None and not self.ghost_blink:
            x = self.point(self.ghost)
            disc(x, 12, "#44039f80")
            disc(x, 6, "#008269")
            p.setPen(G.QPen(G.QColor("white"), 1.6))
            p.drawLine(C.QPointF(x-3, self.y), C.QPointF(x+3, self.y))
            p.drawLine(C.QPointF(x, self.y-3), C.QPointF(x, self.y+3))
        p.end()

    def hit(self, pos):
        if pos.y() < 28:
            return self.nearest(pos.x()) if abs(pos.y()-self.y) <= 9 else -1
        return next((i for i, rect, _ in self.labels if rect.contains(pos)), -1)

    def event(self, e):
        if e.type() == C.QEvent.ToolTip:
            pos = C.QPointF(e.pos())
            blink = self.blink_hit(pos)
            if blink >= 0:
                tip = t("眨眼\n点击黄色条查看时长，点击名称编辑或删除，拖动调整起点",
                        "Blink\nClick the yellow bar for duration, click its label to edit or delete, or drag to move.")
                W.QToolTip.showText(e.globalPos(), tip, self)
                return True
            i = self.hit(pos)
            if abs(pos.y()-25) <= 2:
                i = next((j for j, (ms, hold) in enumerate(zip(self.times, self.holds))
                          if hold and self.point(ms) <= pos.x() <= self.point(ms+hold)), i)
            if i >= 0:
                if self.sources[i]:
                    source = t("跟随表情「{}」", "Linked to “{}”").format(display_name(self.sources[i]))
                else:
                    source = t("独立姿态", "Independent pose")
                start, hold = self.times[i], self.holds[i]
                timing = t("开始 {:g} s  ·  保持 {:g} s  ·  结束 {:g} s",
                           "Start {:g} s  ·  Hold {:g} s  ·  End {:g} s")
                action = t("拖动圆点调整时间，单击名称编辑或删除",
                           "Drag the dot to move it. Click the label to edit or delete.")
                tip = (f"{display_name(self.names[i])}  ·  {source}\n"
                       f"{timing.format(start/1000, hold/1000, (start+hold)/1000)}\n{action}")
                W.QToolTip.showText(e.globalPos(), tip, self)
            else:
                W.QToolTip.hideText()
            return True
        return super().event(e)

    def contextMenuEvent(self, e):
        pos = C.QPointF(e.pos())
        i = self.blink_hit(pos)
        if i >= 0:
            self.blinkMenu.emit(i, e.globalPos())
        else:
            self.menu.emit(self.hit(pos), e.globalPos())

    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton:
            return
        self.origin = e.position()
        self.grab_blink = self.blink_hit(self.origin)
        i = self.hit(self.origin)
        if self.grab_blink >= 0 or i >= 0:
            self.grab_label = i if self.grab_blink < 0 else None
            self.markerPressed.emit()
            self.setCursor(Qt.ClosedHandCursor)
            self.update()
            return
        self.setSliderDown(True)
        self.setValue(self.timestamp(self.origin.x()))

    def blink_target(self, pos):
        event = self.blinks[self.grab_blink]
        # Preserve where the user grabbed a long bar or its caption.
        x = self.point(event["start_ms"]) + pos.x()-self.origin.x()
        return min(self.timestamp(x), self.maximum()-event["duration_ms"])

    def marker_drag(self, pos):
        return self.moving or abs(pos.x()-self.origin.x()) >= W.QApplication.startDragDistance()

    def mouseMoveEvent(self, e):
        pos = e.position()
        if self.grab_blink >= 0 or self.grab_label is not None:
            if self.marker_drag(pos):
                self.moving = True
                self.ghost_blink = self.grab_blink >= 0
                self.ghost = self.blink_target(pos) if self.ghost_blink else self.timestamp(pos.x())
                title = (t("眨眼", "blink") if self.ghost_blink else
                         t("「{}」", "“{}”").format(display_name(self.names[self.grab_label])))
                self.preview.emit(t("移动{}至 {:.2f} s", "Move {} to {:.2f} s").format(title, self.ghost/1000))
                self.update()
            return
        if self.isSliderDown():
            self.setValue(self.timestamp(pos.x()))
            return
        hover = self.blink_hit(pos)
        if self.hover_blink != hover:
            self.hover_blink = hover
            self.update()
        self.setCursor(Qt.OpenHandCursor if hover >= 0 or self.hit(pos) >= 0 else Qt.PointingHandCursor)

    def leaveEvent(self, e):
        self.hover_blink = -1
        self.update()
        super().leaveEvent(e)

    def mouseReleaseEvent(self, e):
        if e.button() != Qt.LeftButton:
            return
        pos = e.position()
        blink, i = self.grab_blink, self.grab_label
        if blink < 0 and i is None:
            if self.isSliderDown():
                self.setValue(self.timestamp(pos.x()))
                self.setSliderDown(False)
            return
        moving = self.marker_drag(pos)
        target = self.blink_target(pos) if blink >= 0 else self.timestamp(pos.x())
        # Clear the gesture before opening a modal editor or rebuilding the track.
        self.grab_blink, self.grab_label, self.moving = -1, None, False
        self.setCursor(Qt.OpenHandCursor)
        if self.ghost is not None:
            self.clear_preview()
        self.update()
        if not self.rect().contains(pos.toPoint()):
            return
        if moving:
            if blink >= 0:
                self.blinkMoved.emit(blink, target)
            else:
                self.moved.emit(i, target)
        elif blink >= 0:
            if self.blink_hit(pos) == blink:
                if self.origin.y() >= 28:
                    self.blinkActions.emit(blink)
                else:
                    self.blinkEdit.emit(blink)
        elif self.hit(pos) == i:
            if self.origin.y() >= 28:
                self.editTime.emit(i)
            elif self.value() == self.times[i]:
                self.activated.emit(self.times[i])
            else:
                self.setValue(self.times[i])

    def wheelEvent(self, event):
        event.ignore()

    def clear_preview(self):
        self.ghost = None
        self.ghost_blink = False
        self.preview.emit("")
        self.update()

    def drop_time(self, pos, name=None):
        if not self.times and name != BLINK_TILE:
            return 0
        # A typed time takes precedence near the knob, even between tightly spaced keys.
        if pos.y() < 28 and abs(pos.x()-self.point(self.value())) <= 16:
            return self.value()
        blink = self.blink_hit(pos)
        if blink >= 0 and (name == BLINK_TILE or pos.y() >= 28):
            return self.blinks[blink]["start_ms"]
        i = self.hit(pos)
        if i >= 0:
            return self.times[i]
        if abs(pos.x()-self.point(self.value())) <= 16:
            return self.value()
        if abs(pos.x()-self.point(self.maximum())) <= 7:
            return self.maximum()
        return self.timestamp(pos.x())

    def preview_drop(self, name, pos):
        if not self.rect().contains(pos):
            self.clear_preview()
            return
        self.ghost = ms = self.drop_time(pos, name)
        self.ghost_blink = name == BLINK_TILE
        if self.ghost_blink:
            self.ghost = ms = min(ms, max(0, self.maximum()-MIN_BLINK_MS))
            self.preview.emit(f"{ms/1000:.2f} s   ·   " + t("插入眨眼", "Insert blink"))
            self.update()
            return
        if ms in self.times:
            old = display_name(self.names[self.times.index(ms)])
            action = t("替换「{}」", "Replace “{}”").format(old)
        else:
            action = t("插入起始帧", "Insert first keyframe") if not self.times else t("插入关键帧", "Insert keyframe")
        self.preview.emit(f"{ms/1000:.2f} s   ·   {action}   ·   {display_name(name)}")
        self.update()
