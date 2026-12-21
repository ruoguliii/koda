"""Exercise blink events in the real inspector using only a temporary library."""
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from PySide6.QtTest import QTest

from inspect_koda import Inspector, app_instance, BASE, C, W, Qt
from blink_motion import BlinkDialog, CLOSED
from timeline_files import OpenClipDialog, SaveClipDialog
from pose_editor import sample_path
from pose_library import PoseLibrary


def test(path):
    app = app_instance('zh')
    errors = []

    def fail(*info):
        errors.append(str(info[1]))
        sys.__excepthook__(*info)
        modal = app.activeModalWidget()
        if modal:
            modal.reject()

    sys.excepthook = fail
    w = Inspector(library_path=path)
    w.setAttribute(Qt.WA_ShowWithoutActivating)
    w.setWindowOpacity(.01)
    w.resize(1550, 960)
    w.show()
    w.nav.group.button(1).click()
    w.camera('eyes')
    QTest.qWait(320)
    assert w.view.isValid() and w.view.frames
    t, e = w.timeline, w.examples
    assert t.save.y() > t.play.y() and t.save.x() == t.play.x()
    assert t.blink_tile.text() == '眨眼' and not e.combo.itemIcon(e.blink_index).isNull()

    def snap(widget, tag):
        if '--snapshots' in sys.argv:
            image = widget.grab()
            image.scaledToWidth(widget.width(), Qt.SmoothTransformation).save(
                str(BASE/'checks'/f'editor_{tag}.png'))

    def at(ms):
        return C.QPoint(round(t.track.point(ms)), t.track.y)

    def dialog(start, duration, check=False):
        def accept():
            modal = app.activeModalWidget()
            assert isinstance(modal, BlinkDialog), (modal, errors)
            assert modal.values()[0] == start, modal.values()
            if check:
                modal.start.setValue(t.total/1000)
                assert not modal.ok.isEnabled()
                modal.start.setValue(start/1000)
                modal.duration.setValue(.33)
                assert modal.values() == (start, 330)
            modal.buttons[duration].click()
            assert modal.values() == (start, duration) and modal.ok.isEnabled()
            if check:
                snap(modal, 'blink_dialog')
            modal.ok.click()
        C.QTimer.singleShot(60, accept)

    def drop(ms, duration):
        t.scrub(ms)
        tile = t.blink_tile
        target = tile.mapFromGlobal(t.track.mapToGlobal(at(ms)))
        QTest.mousePress(tile, Qt.LeftButton, pos=tile.rect().center())
        QTest.mouseMove(tile, target)
        assert t.badge.isVisible() and t.track.ghost_blink and t.track.ghost == ms
        dialog(ms, duration)
        QTest.mouseRelease(tile, Qt.LeftButton, pos=target)
        assert not errors and not t.badge.isVisible(), errors
        assert dict(start_ms=ms, duration_ms=duration) in t.blinks, t.blinks

    def is_closed(pose):
        return all(pose[k] == v for k,v in CLOSED.items())

    def tick():
        t.last -= .06  # Simulate an overloaded renderer, without sleep-based assertions.
        t.tick()
        assert not errors, errors

    # One-shot preview must restore all joints, selection, and cursor without writing.
    e.combo.setCurrentText('生气')
    w.change('A_Gaze_Yaw', 8.)
    w.change('jaw', 6.)
    original = w.angles.copy()
    e.combo.setCurrentIndex(e.blink_index)
    assert t.blink_preview is not None and e.combo.currentText() == '生气'
    seen = []
    for i in range(10):
        tick()
        seen.append(is_closed(w.angles))
    assert any(seen) and not t.timer.isActive()
    assert w.angles == original and not path.exists() and t.cursor == 0
    e.combo.setCurrentIndex(e.blink_index)
    tick()
    w.change('jaw', 3.)
    assert w.angles == dict(original, jaw=3.) and t.blink_preview is None

    # A single base pose is enough. A 100 ms blink must visibly close and reopen.
    t.duration.setValue(.30)
    drop(100, 100)
    assert len(t.frames) == 1 and t.play.isEnabled()
    t.play.click()
    states = {}
    for i in range(20):
        tick()
        states[t.cursor] = w.angles.copy()
        if not t.timer.isActive():
            break
    assert is_closed(states[140]) and is_closed(states[160])
    assert states[100] == states[200] == t.frames[0]['angles']
    assert t.cursor == 300 and not t.timer.isActive()
    t.remove(0)
    assert not t.frames and t.blinks and t.play.isEnabled()
    assert is_closed(t.pose(150)) and not any(t.pose(200).values())
    t.remove_blink(0)
    assert not t.blinks and not t.frames and not t.play.isEnabled()
    w.reset()
    t.duration.setValue(12.)
    for i, name in enumerate(('中位','好奇','弯月','微笑','俏皮','生气')):
        t.insert(name, i*2000)
    t.loop.click()
    base_frames = t.frames.copy()
    drop(2000, 200)
    # The green key owns the shared start. Click farther along the yellow bar.
    bar = t.track.blink_rect(0)
    inside = C.QPoint(round(bar.left() + .8 * bar.width()), t.track.y)
    dialog(2000, 500, True)
    QTest.mouseClick(t.track, Qt.LeftButton, pos=inside)
    assert not errors and t.blinks[0]['duration_ms'] == 500, errors
    drop(5300, 100)
    drop(8800, 200)
    assert t.frames == base_frames and t.times == list(range(0, 12000, 2000))
    assert len(t.blinks) == 3
    assert [caption for _, caption in t.track.blink_labels] == ['眨眼'] * 3
    t.scrub(5400)
    QTest.qWait(100)
    snap(t, 'timeline_blink')

    for b in t.blinks:
        start, length = b['start_ms'], b['duration_ms']
        for when in range(start, start+length+1, 10):
            a = t.pose(when)
            base = sample_path(t.frames, t.times, when, t.total)
            assert all(a[k] == base[k] for k in base if k not in CLOSED)
            if when == start or when == start+length:
                assert a == base
            if when == start+length//2:
                assert is_closed(a)
                t.scrub(when)
                assert w.angles == a
    assert t.frames == base_frames
    t.duration.setValue(8.95)
    assert t.duration.value() == 12. and t.total == 12000
    before = path.read_bytes()
    def save_dialog():
        dlg = app.activeModalWidget()
        assert isinstance(dlg, SaveClipDialog)
        assert not dlg.ok.isEnabled()
        dlg.name.setText('好奇地眨眼')
        snap(dlg, 'save_named')
        QTest.keyClick(dlg.name, Qt.Key_Return)
    C.QTimer.singleShot(60, save_dialog)
    t.save.click()
    assert not errors and '已保存' in t.hint.text() and path.read_bytes() == before
    assert (path.parent/'timelines'/'好奇地眨眼.json').exists()
    files = list((path.parent/'timelines').glob('*.json'))
    assert len(files) == 1
    lib = PoseLibrary(files[0])
    assert lib.loop and lib.frames == t.frames and lib.blinks == t.blinks and lib.duration_ms == 12000

    # Reposition, reject overlap, and remove only the blink using the context menu.
    # Grab the middle, retaining its distance from the leading edge while moving.
    bar = t.track.blink_rect(0)
    pt = bar.center().toPoint()
    dx = round(t.track.point(3400) - t.track.point(2000))
    target = pt + C.QPoint(dx, 0)
    expected = t.track.timestamp(bar.left() + dx)
    QTest.mousePress(t.track, Qt.LeftButton, pos=pt)
    QTest.mouseMove(t.track, target)
    assert t.track.ghost == expected, (t.track.ghost, expected)
    QTest.mouseRelease(t.track, Qt.LeftButton, pos=target)
    assert abs(expected-3400) < 25
    assert t.blinks[0] == dict(start_ms=expected, duration_ms=500)
    unchanged = t.blinks.copy()
    t.move_blink(0, 5270)
    assert t.blinks == unchanged
    def delete():
        menu = app.activePopupWidget()
        assert isinstance(menu, W.QMenu)
        action = menu.actions()[-1]
        assert '删除' in action.text()
        QTest.mouseClick(menu, Qt.LeftButton, pos=menu.actionGeometry(action).center())
    C.QTimer.singleShot(70, delete)
    t.blink_menu(0, t.track.mapToGlobal(pt))
    assert t.blinks == lib.blinks[1:] and t.frames == base_frames
    t.loop.click()
    import pose_editor
    pose_editor.ask = lambda *args: True
    def open_dialog():
        dlg = app.activeModalWidget()
        assert isinstance(dlg, OpenClipDialog)
        assert dlg.list.currentItem().text(0) == '好奇地眨眼'
        snap(dlg, 'open_clip')
        dlg.ok.click()
    C.QTimer.singleShot(60, open_dialog)
    t.open_clip_button.click()
    assert '好奇地眨眼' in t.hint.text() and not errors
    assert t.blinks == lib.blinks and t.loop.isChecked() and t.cursor == 0
    assert t.frames == base_frames
    t.scrub(2000)
    w.change('A_Gaze_Yaw', 4.)
    e.save.click()
    assert t.pose(2000)['A_Gaze_Yaw'] == 4. and is_closed(t.pose(2250))
    assert t.blinks == lib.blinks and len(t.frames) == 6
    reloaded = PoseLibrary(path)
    assert reloaded.blinks == lib.blinks and reloaded.loop and reloaded.frames == t.frames
    assert PoseLibrary(files[0]).frames == base_frames
    t.scrub(11950)
    t.play.click()
    tick()
    assert t.cursor == 0 and t.timer.isActive()
    t.pause()
    assert not errors and not w.view.d.warning.number.any(), errors
    w.close()
    app.processEvents()
    result = dict(passed=True, blink_ms=[100,200,500], preview_restore=True, single_pose=True,
                  overlay=True, loop=True, drag_drop=True, edit=True, delete=True,
                  reload=True, snapshot=True, blink_100ms_stops=sorted(states))
    print(result)
    (BASE/'checks'/'editor_blink.json').write_text(json.dumps(result, indent=2)+'\n', encoding='utf8')


if __name__ == '__main__':
    with TemporaryDirectory() as tmp:
        test(Path(tmp)/'poses.json')
