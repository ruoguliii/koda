"""Real Qt gesture checks for the timeline, with a disposable Koda library."""
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from PySide6.QtTest import QTest
from inspect_koda import Inspector, app_instance, BASE, C, Qt
from pose_library import PoseLibrary
from blink_motion import BlinkDialog, KeyDialog


def test(path):
    app = app_instance()
    errors = []

    def fail(*info):
        errors.append(str(info[1]))
        sys.__excepthook__(*info)
        if app.activeModalWidget():
            app.activeModalWidget().reject()

    sys.excepthook = fail
    w = Inspector(library_path=path)
    w.setAttribute(Qt.WA_ShowWithoutActivating)
    w.setWindowOpacity(.01)
    w.resize(1990, 970)
    w.show()
    QTest.qWait(200)
    t = w.timeline
    rail = t.track
    t.duration.setValue(12.)
    stamps = [0, 2040, 4020, 6020, 8010, 10010]
    names = ['中位', '好奇', '弯月', '微笑', '俏皮', '生气']
    for ms, name in zip(stamps, names):
        t.insert(name, ms)
    events = [{'start_ms': 1080, 'duration_ms': 200}]
    t.set_blinks(events, 0)
    QTest.qWait(80)
    assert not errors and t.times == stamps
    assert t.save.y() == t.open_clip_button.y() > t.play.y()
    assert not t.save.geometry().intersects(t.open_clip_button.geometry())

    def check_bars(expected):
        assert t.blinks == expected and not errors, (t.blinks, errors)
        assert [caption for _, caption in rail.blink_labels] == ['眨眼'] * len(expected)
        widths = []
        for i, event in enumerate(expected):
            bar = rail.blink_rect(i)
            start = event['start_ms']
            assert bar.center().y() == rail.y and bar.width() > 0
            assert abs(bar.left() - rail.point(start)) < 1e-8
            assert abs(bar.right() - rail.point(start + event['duration_ms'])) < 1e-8
            widths.append(bar.width())
        return widths

    def snap(tag):
        if '--snapshots' in sys.argv:
            img = t.grab()
            img.scaledToWidth(t.width(), Qt.SmoothTransformation).save(
                str(BASE/'checks'/f'editor_timeline_{tag}.png'))

    def at(ms):
        return C.QPoint(round(rail.point(ms)), rail.y)

    def show_actions(index, blink=False):
        rect = (rail.blink_labels[index][0] if blink else
                next(r for i, r, _ in rail.labels if i == index))
        QTest.mouseClick(rail, Qt.LeftButton, pos=rect.center().toPoint())
        popup = t.key_actions
        assert popup.isVisible() and popup.index == index and popup.blink == blink, errors
        assert popup.edit.text() == '编辑' and popup.delete.text() == '删除'
        return popup

    def edit(index, value, key=Qt.Key_Return, *, hold=None, blink=False, conflict=False):
        popup = show_actions(index, blink)
        def fill():
            dlg = app.activeModalWidget()
            assert isinstance(dlg, BlinkDialog if blink else KeyDialog)
            dlg.start.setFocus()
            dlg.start.selectAll()
            QTest.keyClicks(dlg.start, value)
            assert dlg.start.value() == float(value), dlg.start.value()
            if conflict:
                assert not dlg.ok.isEnabled() and '已有' in dlg.status.text()
                dlg.reject()
                return
            if hold is not None:
                dlg.duration.setValue(hold+.1)
                assert abs(dlg.end.value()-float(value)-hold-.1) < 1.e-9
                dlg.end.setValue(float(value)+hold)
                assert dlg.duration.value() == hold
                if '--snapshots' in sys.argv and not blink and hold:
                    dlg.grab().scaledToWidth(dlg.width(), Qt.SmoothTransformation).save(
                        str(BASE/'checks'/'editor_timeline_edit_time.png'))
            assert dlg.ok.isEnabled(), dlg.status.text()
            QTest.keyClick(dlg.start, key)
        if '--snapshots' in sys.argv and hold and not blink:
            popup.grab().scaledToWidth(popup.width(), Qt.SmoothTransformation).save(
                str(BASE/'checks'/'editor_timeline_actions.png'))
        C.QTimer.singleShot(80, fill)
        QTest.mouseClick(popup.edit, Qt.LeftButton)
        assert not popup.isVisible() and not errors, errors

    def drag(start, end):
        cursor = t.cursor
        QTest.mousePress(rail, Qt.LeftButton, pos=at(start))
        QTest.mouseMove(rail, at(end))
        assert t.cursor == cursor and not rail.isSliderDown() and rail.ghost is not None
        QTest.mouseRelease(rail, Qt.LeftButton, pos=at(end))
        assert t.cursor == cursor and rail.ghost is None and not errors, errors
        return rail.timestamp(at(end).x())

    check_bars(events)
    snap('rail')
    # Vary the length independently of the caption. Keep the expression keys intact.
    examples = [dict(start_ms=960, duration_ms=100),
                dict(start_ms=4760, duration_ms=500),
                dict(start_ms=8490, duration_ms=1000)]
    t.set_blinks(examples, 0)
    app.processEvents()
    short, medium, long = check_bars(examples)
    assert abs(medium / short - 5) < 1e-8 and abs(long / short - 10) < 1e-8
    assert t.times == stamps and rail.sources == names
    assert [title for i, _, title in sorted(rail.labels)] == names
    snap('blink_lengths')
    t.set_blinks(events, 0)
    check_bars(events)
    # Click a label to change only its time, retaining pose and links.
    original = path.read_bytes()
    prior = [f['angles'] for f in t.frames]
    edit(1, '3.8', Qt.Key_Escape)
    assert path.read_bytes() == original
    edit(1, '4.02', conflict=True)
    assert path.read_bytes() == original
    for value in ('4', '3.9', '3.80'):
        edit(1, value)
        assert t.times == [0, round(1000*float(value)), *stamps[2:]], (value,t.times)
        assert prior == [f['angles'] for f in t.frames]
        assert rail.sources == names and t.blinks == events and t.cursor == 0
    assert not t.key_actions.isVisible()
    # Seek with an empty-rail click and drag across keys without changing them.
    original = path.read_bytes()
    QTest.mouseClick(rail, Qt.LeftButton, pos=at(2600))
    assert t.cursor == rail.timestamp(at(2600).x()) and t.current.value() == t.cursor/1000
    QTest.mousePress(rail, Qt.LeftButton, pos=at(2450))
    QTest.mouseMove(rail, at(6020))
    QTest.mouseRelease(rail, Qt.LeftButton, pos=at(6020))
    assert t.cursor == rail.timestamp(at(6020).x()) and path.read_bytes() == original
    QTest.mouseClick(rail, Qt.LeftButton, pos=at(3800))
    assert t.cursor == 3800 and w.angles == prior[1] and path.read_bytes() == original
    # Press a green point under the playhead, and cross a neighbour.
    target = drag(3800, 5500)
    assert t.times == [0,4020,target,6020,8010,10010] and t.frames[2]['expression']=='好奇'
    assert t.frames[2]['angles'] == prior[1] and t.cursor == 3800
    assert w.angles == t.pose(3800) and t.blinks == events
    edit(2, '2.04')
    assert t.times == stamps and rail.sources == names
    # The first dot is also movable, and a nonzero start survives a save/reload.
    first = drag(0, 750)
    assert t.times == [first, *stamps[1:]]
    assert t.pose(0) == prior[0] == t.pose(first)
    assert PoseLibrary(path).start_ms == first
    t.loop.click()
    assert t.pose(t.total) == t.pose(0)
    assert t.pose(first) == prior[0] and t.pose(stamps[-1]) == prior[-1]
    clip = t.lib.save_snapshot('首帧已移动')
    assert PoseLibrary(clip).start_ms == first
    # Compressing a shifted clip must keep keys in order, even through a loop.
    t.duration.setValue(5.)
    assert t.times[0] == round(first*5000/10010/10)*10 and t.times[-1] == 5000
    assert t.pose(0) == t.pose(5000)
    t.scrub(4960)
    t.play.click()
    t.last -= .06
    t.tick()
    assert t.timer.isActive() and t.cursor == 0 and not t.reverse
    t.pause()
    # Test the original case after restoring the named clip.
    import pose_editor
    pose_editor.ask = lambda *args: True
    t.load_clip(clip)
    assert t.times == [first, *stamps[1:]] and t.total == 12000 and t.blinks == events
    edit(0, '0')
    assert t.times == stamps
    edit(1, '2.04', hold=.76)
    assert t.frames[1]['hold_ms'] == 760
    assert t.pose(2040) == t.pose(2490) == t.pose(2800) == prior[1]
    assert t.pose(3410) != prior[1] and t.pose(4020) == prior[2]
    assert PoseLibrary(path).frames[1]['hold_ms'] == 760
    snap('held')
    edit(0, '1.10', hold=.5, blink=True)
    assert t.blinks == [dict(start_ms=1100, duration_ms=500)]
    assert t.pose(1350)['A_Blink_Upper'] == 30.
    archive = t.lib.save_snapshot('好奇保持并眨眼')
    library = t.lib.expressions.copy()
    QTest.mouseClick(show_actions(1).delete, Qt.LeftButton)
    assert t.times == [0,4020,6020,8010,10010] and t.lib.expressions == library
    assert len(t.blinks)==1 and len(PoseLibrary(path).frames)==5
    QTest.mouseClick(show_actions(0,True).delete, Qt.LeftButton)
    assert not t.blinks and len(t.frames)==5 and t.lib.expressions == library
    t.load_clip(archive)
    assert t.times == stamps and t.frames[1]['hold_ms']==760
    assert t.blinks[0]['duration_ms']==500 and t.pose(2800)==prior[1]
    edit(1, '2.04', hold=0.)
    w.resize(1040,690)
    QTest.qWait(100)
    snap('rail_compact')
    assert rail.height() == 69
    check_bars([dict(start_ms=1100, duration_ms=500)])
    edit(1, '3.80')
    assert t.times[1] == 3800 and t.blinks == [dict(start_ms=1100, duration_ms=500)]
    assert not errors and not w.view.d.warning.number.any(), errors
    w.close()
    app.processEvents()
    result = dict(passed=True, name_time_seconds=[4, 3.9, 3.8], cancel=True,
                  occupied_time_protected=True, seek_keeps_keys=True, drag_keeps_cursor=True,
                  drag_reorders=True, move_first=True, loop_wrap=True, archive_reload=True,
                  compact=True, blink_on_rail=True, popup=True, delete_placement_only=True,
                  hold_playback=True, blink_edit=True, linked_times=True,
                  blink_caption='眨眼', blink_width_ratio=round(long / short, 6))
    (BASE/'checks'/'editor_timeline.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf8')
    print(result)


if __name__ == '__main__':
    with TemporaryDirectory() as tmp:
        test(Path(tmp)/'poses.json')
