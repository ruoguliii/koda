"""Desktop integration and persistence test. No user's pose data are touched."""
import json
import sys
from tempfile import TemporaryDirectory
from pathlib import Path
from time import perf_counter
from PySide6.QtTest import QTest
from inspect_koda import Inspector, app_instance, np, C, W, Qt, BASE
from pose_library import BUILTINS, EYES, PoseLibrary
from pose_editor import sample_path
from pose_mirror import PAIRS

def test(path):
    app = app_instance('zh')
    errors = []
    def fail(*info):
        errors.append(str(info[1]))
        sys.__excepthook__(*info)
    sys.excepthook = fail
    w = Inspector(library_path=path)
    w.setAttribute(Qt.WA_ShowWithoutActivating)
    w.setWindowOpacity(.01)
    w.resize(1450, 940)
    w.show()
    w.nav.group.button(1).click()
    w.camera('eyes')
    QTest.qWait(380)
    assert w.view.isValid() and w.view.frames
    def snap(key):
        if '--snapshots' not in sys.argv:
            return
        QTest.qWait(65)
        # The 3D viewport is a separate QOpenGLWindow. Test the Qt controls here.
        for widget, tag in [(w.timeline, 'timeline'),(w.right,'sliders')]:
            image = widget.grab()
            image.scaledToWidth(widget.width(),Qt.SmoothTransformation).save(
                str(BASE/'checks'/f'editor_{tag}_{key}.png'))
    p, e, t = w.pairs, w.examples, w.timeline
    assert p.mode == 'off' and not t.frames and not t.play.isEnabled()
    snap('initial')
    # Real combobox activation must commit a still pose synchronously.
    def check_direct(name):
        assert e.combo.currentText() == name, (e.combo.currentText(), name)
        assert not w.timer.isActive() and not t.timer.isActive()
        for key, value in w.library.expressions[name].items():
            assert w.angles[key] == value
            assert abs(np.degrees(w.view.d.joint(key).qpos[0])-value) < 1.e-9
            assert w.rows[key].bar.value() == round(value*100)
    QTest.keyClick(e.combo, Qt.Key_Down)
    check_direct('生气')
    QTest.keyClick(e.combo, Qt.Key_Down)
    check_direct('俏皮')
    # Home is a window shortcut for the 3D camera when the window has focus.
    e.combo.setCurrentIndex(0)
    check_direct('中位')
    assert not any(w.angles.values()) and not t.frames
    p.mirror.click()
    for name,(peer,sign) in PAIRS.items():
        row = w.rows[name]
        goal = min(1.23, row.spin.maximum())
        row.bar.setValue(round(goal*100))
        assert w.angles[peer] == sign*goal == w.rows[peer].spin.value(), name
        row.zero.click()
        assert not any(w.angles.values())
    p.anti.click()
    assert not p.mirror.isChecked() and p.mode == 'anti'
    w.rows['B_Gaze_Pitch'].spin.setValue(5.12)
    assert w.angles['A_Gaze_Pitch'] == -5.12
    w.rows['A_Blink_Upper'].spin.setValue(23.)
    assert w.angles['B_Blink_Upper'] == 7
    w.rows['A_Blink_Upper'].zero.click()
    assert w.angles['B_Blink_Upper'] == 0
    w.rows['A_U2'].bar.setValue(-1247)
    assert np.isclose(w.angles['B_U2'],-.35)
    w.reset()
    p.anti.click()
    w.change('jaw',7.)
    assert not any(b.text() in ('应用','编辑') for b in e.findChildren(W.QPushButton))
    assert all(b.isVisible() for b in (e.save, e.new, e.delete))
    assert e.delete.text()=='删除' and e.new.geometry().right() < e.delete.geometry().left()
    assert not any('删除' in a.text() for a in e.more.menu().actions())
    e.combo.setCurrentText('俏皮')
    check_direct('俏皮')
    w.rows['A_U4'].bar.setValue(800)
    w.rows['A_Gaze_Pitch'].spin.setValue(3.)
    w.rows['B_Blink_Lower'].spin.setValue(4.)
    assert e.dirty and '未保存' in e.help.text() and not path.exists()
    QTest.keyClick(e.combo, Qt.Key_Up)
    check_direct('生气')
    QTest.keyClick(e.combo, Qt.Key_Down)
    check_direct('俏皮')
    assert not e.dirty and not path.exists()
    assert w.angles['A_Gaze_Pitch']==w.angles['B_Blink_Lower']==0.
    assert w.angles['jaw']==7
    e.combo.setCurrentText('微笑')
    p.mirror.click()
    w.change('A_U4',8.)
    w.change('A_Gaze_Pitch',4.)
    snap('edit')
    e.save.click()
    assert not e.dirty and '已保存' in e.help.text()
    assert len(w.library.expressions)==7
    assert PoseLibrary(path).expressions['微笑']=={k:w.angles[k] for k in EYES}
    stored = path.read_bytes()
    w.change('A_Gaze_Pitch',2.)
    e.combo.setCurrentText('俏皮')
    e.combo.setCurrentText('微笑')
    assert path.read_bytes()==stored and w.angles['A_Gaze_Pitch']==4.
    assert w.angles['A_U4']==8. and w.angles['B_U4']==-8.

    def name_dialog(action, text):
        def submit():
            dialog = W.QApplication.activeModalWidget()
            if not isinstance(dialog, W.QInputDialog):
                errors.append('Missing naming dialog')
                if dialog:
                    dialog.reject()
                return
            if text is None:
                dialog.reject()
            else:
                dialog.setTextValue(text)
                dialog.accept()
        C.QTimer.singleShot(40, submit)
        action()
        assert not errors, errors

    name_dialog(e.rename_action.trigger, '微笑 · 抬眼')
    assert '微笑' not in w.library.expressions
    assert e.combo.currentText()=='微笑 · 抬眼'
    w.change('jaw',2.)
    name_dialog(e.new.click, None)
    assert len(w.library.expressions)==7
    name_dialog(e.new.click, '眨眼')
    assert e.combo.currentText()=='眨眼' and not e.dirty
    assert PoseLibrary(path).expressions['眨眼']=={k:w.angles[k] for k in EYES}
    p.mirror.click()
    w.change('B_Blink_Lower',4.2)
    e.save.click()
    saved = w.angles.copy()
    assert PoseLibrary(path).expressions['眨眼']['B_Blink_Lower']==4.2
    w.change('B_Blink_Lower',8.)
    e.combo.activated.emit(e.combo.currentIndex())
    assert saved==w.angles
    w.reset()
    e.combo.setCurrentText('眨眼')
    check_direct('眨眼')
    assert set(t.tiles)==set(w.library.expressions)
    assert all(not any(old in b.text() for old in ('当前姿态','＋ 表情','回首帧'))
               for b in t.findChildren(W.QPushButton))
    assert t.total == t.track.maximum() == 5000 and t.current.maximum()==5.
    def enter(field, value):
        field.setFocus()
        field.selectAll()
        QTest.keyClicks(field, str(value))
        QTest.keyClick(field, Qt.Key_Return)
        assert field.value()==float(value), (field.value(), value)
    def at(ms, dx=0):
        return C.QPoint(round(t.track.point(ms))+dx, t.track.y)
    def drop(name, pos):
        tile = t.tiles[name]
        target = tile.mapFromGlobal(t.track.mapToGlobal(pos))
        QTest.mousePress(tile, Qt.LeftButton, pos=tile.rect().center())
        QTest.mouseMove(tile, target)
        assert t.badge.isVisible() and t.track.ghost is not None
        QTest.mouseRelease(tile, Qt.LeftButton, pos=target)
        assert not t.badge.isVisible()
        assert t.track.ghost is None
        assert not errors, errors

    enter(t.duration, '1.20')
    enter(t.current, '0.23')
    drop('眨眼',at(230))
    assert t.cursor==0 and t.times==[0] and t.frames[0]['name']=='眨眼'
    assert all(w.angles[k]==saved[k] for k in EYES) and w.angles['jaw']==0.
    assert not t.play.isEnabled()
    enter(t.current, '0.80')
    assert t.track.value()==800
    w.change('jaw',12.)
    drop('俏皮',at(800,6))
    assert t.times==[0,800] and t.play.isEnabled()
    # Replace a marker in place and insert another between two existing ones.
    drop('生气',at(800))
    assert len(t.frames)==2 and t.frames[-1]['name']=='生气'
    # Empty rail scrubs. A press on the key itself would now retime that key.
    QTest.mousePress(t.track, Qt.LeftButton, pos=at(760))
    QTest.mouseMove(t.track, at(400))
    assert t.current.lineEdit().preview=="0.40"
    QTest.mouseRelease(t.track, Qt.LeftButton, pos=at(400))
    assert not t.current.lineEdit().preview and '预览' not in e.help.text()
    assert t.cursor==t.track.value()==400 and t.current.value()==.4
    assert w.angles['jaw']==6.
    w.change('jaw',12.)
    w.change('neck_pitch',-5.)
    drop('好奇',at(400))
    assert t.times==[0,400,800] and t.frames[1]['name']=='好奇'
    assert t.frames[1]['angles']['neck_pitch']==-5.
    # Retime via label drag, then put it back. Neither action can erase the last key.
    rect = next(r for i,r,_ in t.track.labels if i==1)
    QTest.mousePress(t.track,Qt.LeftButton,pos=rect.center().toPoint())
    QTest.mouseMove(t.track,at(510))
    QTest.mouseRelease(t.track,Qt.LeftButton,pos=at(510))
    assert t.times==[0,510,800], t.times
    t.move_frame(1,800)
    assert t.times==[0,510,800]
    t.move_frame(1,400)
    assert t.times==[0,400,800] and t.cursor==400
    enter(t.duration,'0.50')
    assert t.total==500 and t.times==[0,250,500]
    enter(t.duration,'1.20')
    assert t.times==[0,250,500]
    t.move_frame(2,800)
    t.move_frame(1,400)
    t.scrub(800)
    assert w.angles==t.frames[-1]['angles'] and t.current.value()==.8
    assert t.pose(1200)==t.frames[-1]['angles']
    assert t.frames[2]['angles']['jaw']==12
    assert t.times==[0,400,800]
    t.play.setFocus()
    snap('transition')
    enter(t.duration,'.80')
    # An explicit selection while playing must win, without rewriting the clip.
    stored = path.read_bytes()
    t.play.click()
    start=perf_counter()
    while t.cursor==0 and t.timer.isActive() and perf_counter()-start<3:
        QTest.qWait(10)
    assert t.timer.isActive() and t.cursor>0
    assert t.current.lineEdit().preview==f'{t.cursor/1000:.2f}' and '预览' in e.help.text(), (
        t.cursor, t.current.lineEdit().preview, e.help.text())
    assert w.rows['jaw'].spin.lineEdit().preview==f"{w.angles['jaw']:.2f}°"
    # Home is a window shortcut for the 3D camera when the window has focus.
    e.combo.setCurrentIndex(0)
    check_direct('中位')
    QTest.keyClick(e.combo, Qt.Key_Down)
    check_direct('生气')
    stopped = w.angles.copy()
    paused_cursor = t.cursor
    QTest.qWait(120)
    assert w.angles==stopped and t.cursor==paused_cursor and stored==path.read_bytes()
    assert not t.resume
    t.track.setValue(600)
    assert np.isclose(w.angles['A_U4'],(t.frames[1]['angles']['A_U4']+BUILTINS['生气']['A_U4'])/2)
    t.track.setValue(200)
    assert w.angles['jaw']==6
    t.track.setValue(100)
    assert w.angles['jaw']==1.875
    t.scrub(0)
    p.mirror.click()
    snap('frames')
    w.resize(1040,690)
    QTest.qWait(100)
    print('compact',w.width(),w.height(),w.container.width(),w.container.height(),flush=True)
    snap('compact')
    w.resize(1440,960)
    QTest.qWait(90)
    t.play.click()
    QTest.qWait(165)
    t.play.click()
    paused=t.cursor
    assert 0 < paused < 800 and not t.timer.isActive()
    QTest.qWait(90)
    assert t.current.value()==paused/1000 and paused%10==0
    assert all(row.bar.preview is None and row.spin.lineEdit().preview is None for row in w.rows.values())
    assert t.cursor==paused and 0 < w.angles['jaw'] <= 12
    assert sample_path(t.frames,t.times,t.cursor)==w.angles
    t.play.click()
    start=perf_counter()
    seen=[]
    while t.timer.isActive() and perf_counter()-start<6:
        QTest.qWait(12)
        seen.append(t.cursor)
        assert w.err < 1e-8
    assert t.cursor==800 and not t.timer.isActive() and len(set(seen))>=4
    assert w.angles==t.frames[2]['angles'] and w.angles['B_Blink_Lower']==0.
    # Exact-end clips loop in reverse without jumping. A longer loop returns across the tail.
    t.loop.click()
    t.scrub(770)
    t.play.click()
    start=perf_counter()
    while not t.reverse and perf_counter()-start < 1:
        QTest.qWait(4)
    assert t.reverse and t.timer.isActive()
    t.pause()
    enter(t.duration, '1.10')
    assert t.pose(1100)==t.frames[0]['angles']
    assert t.pose(950)['jaw']==6.
    t.scrub(800)
    t.play.click()
    start=perf_counter()
    while t.cursor>=800 and perf_counter()-start<4:
        QTest.qWait(15)
    assert t.timer.isActive() and t.cursor < 800
    w.rows['jaw'].spin.setValue(8.25)
    assert not t.timer.isActive() and w.angles['jaw']==8.25
    w.reset()
    assert not any(w.angles.values())
    t.fold.click()
    assert t.content.isHidden()
    t.fold.click()
    assert not t.content.isHidden()
    # The same expression at two different times keeps separate non-eye angles.
    t.loop.setChecked(False)
    t.scrub(980)
    w.change('jaw',3.4)
    drop('眨眼',at(980))
    assert [f.get('expression') for f in t.frames]==['眨眼','好奇','生气','眨眼']
    assert t.times==[0,400,800,980] and t.total==1100
    before=PoseLibrary(path)
    assert before.frames[0]['angles']['jaw']!=before.frames[3]['angles']['jaw']
    e.combo.setCurrentText('俏皮')
    QTest.mouseClick(t.track, Qt.LeftButton, pos=at(0))
    assert e.combo.currentText()=='眨眼' and not e.dirty
    w.rows['A_Gaze_Yaw'].spin.setValue(7.3)
    w.rows['B_Blink_Lower'].spin.setValue(6.8)
    w.rows['A_U4'].bar.setValue(730)
    w.change('jaw',7.)
    assert e.dirty and before.frames==t.frames and before.frames==PoseLibrary(path).frames
    e.save.click()
    assert '已同步 2 个关键帧' in e.help.text() and not e.dirty
    assert t.cursor==0 and t.times==[0,400,800,980] and t.total==1100
    assert before.frames[1:3]==t.frames[1:3]
    for i in (0,3):
        actual=t.frames[i]['angles']
        assert t.pose(t.times[i])==actual
        assert actual['A_Gaze_Yaw']==7.3 and actual['B_Blink_Lower']==6.8 and actual['A_U4']==7.3
        assert all(actual[k]==(w.angles[k] if k in EYES else before.frames[i]['angles'][k])
                   for k in actual)
    for ms in (200,890):
        assert t.pose(ms)['A_Gaze_Yaw']==3.65
    snap('linked')
    name_dialog(e.rename_action.trigger,'眨眼改名')
    assert t.track.names==t.track.sources==['眨眼改名','好奇','生气','眨眼改名']
    assert '眨眼改名' in t.tiles and '眨眼' not in t.tiles
    name_dialog(e.rename_action.trigger,'眨眼')
    disk=PoseLibrary(path)
    assert disk.frames==t.frames and disk.expressions==w.library.expressions
    # A second real inspector must load the user's records without moving on startup.
    second=Inspector(library_path=path)
    second.setAttribute(Qt.WA_ShowWithoutActivating)
    second.setWindowOpacity(.01)
    second.resize(1040,690)
    second.show()
    QTest.qWait(180)
    assert second.library.frames==disk.frames and not any(second.angles.values())
    assert second.expression.findText('眨眼')>=0
    other=second.timeline
    assert other.total==1100 and other.times==[0,400,800,980]
    assert other.pose(980)['A_Gaze_Yaw']==other.pose(0)['A_Gaze_Yaw']==7.3
    QTest.mouseClick(other.track, Qt.LeftButton, pos=C.QPoint(round(other.track.point(0)),17))
    assert second.angles==disk.frames[0]['angles']
    assert second.expression.currentText()=='眨眼' and second.examples.delete.isEnabled()
    QTest.mouseClick(other.track,Qt.LeftButton,pos=C.QPoint(round(other.track.point(800)),17))
    assert second.angles==disk.frames[2]['angles']
    assert second.expression.currentText()=='生气'
    assert len(other.tiles)==8 and other.play.isEnabled()
    second.close()
    app.processEvents()
    t.remove(3)
    for i in range(10):
        t.scrub(810+10*i)
        QTest.mouseDClick(t.tiles['微笑 · 抬眼'],Qt.LeftButton)
    QTest.qWait(90)
    assert len(t.frames)==13 and t.times[3:]==list(range(810,910,10))
    assert all(not a.intersects(b) for i,a,_ in t.track.labels for j,b,_ in t.track.labels if i!=j)
    assert t.pose(845)==sample_path(t.frames,t.times,845)
    assert t.persist(zip([0,400,800],disk.frames),0)
    t.scrub(0)
    import pose_editor
    e.combo.setCurrentText('眨眼')
    pose_editor.ask=lambda *args:False
    e.delete.click()
    assert '眨眼' in t.tiles and t.frames[0]['expression']=='眨眼'
    pose_editor.ask=lambda *args:True
    e.delete.click()
    assert '眨眼' not in w.library.expressions and '眨眼' not in t.tiles
    assert '眨眼' not in PoseLibrary(path).expressions
    assert 'expression' not in t.frames[0] and t.frames[0]['angles']==disk.frames[0]['angles']
    assert t.track.sources[0] is None
    e.restore()
    assert w.library.expressions['微笑']==BUILTINS['微笑'] and len(t.frames)==3
    prior = PoseLibrary(path).frames
    e.combo.setCurrentText('中位')
    w.change('A_Gaze_Pitch', 2.)
    e.save.click()
    assert PoseLibrary(path).frames == prior
    w.reset()
    assert not any(w.angles.values()) and e.combo.currentIndex()==-1 and not e.save.isEnabled() and not e.delete.isEnabled()
    e.combo.setCurrentText('中位')
    assert w.angles['A_Gaze_Pitch']==2.
    while t.frames:
        t.remove(0)
    assert not PoseLibrary(path).frames and not t.play.isEnabled()
    assert not errors and not w.view.d.warning.number.any()
    result=dict(passed=True,pairs=len(PAIRS)//2,expressions=len(disk.expressions),
                linked_save=True, linked_rename=True, delete_detaches=True,
                frame_times_ms=[0,400,800,980], duration_ms=disk.duration_ms, drop=True, time_entry=True, retime=True, loop=True,poses_checked=len(set(seen)),
                paused_at_ms=paused,rendered=w.view.frames,roundtrip=True,long_sequence_frames=13,second_inspector=True,
                direct_preset=True, playback_interrupt=True, rack_interpolation=True, direct_save=True, discard_unsaved=True, named_creation=True)
    w.close()
    app.processEvents()
    print(result)
    (BASE/'checks'/'editor.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf8')

if __name__=='__main__':
    with TemporaryDirectory() as tmp:
        test(Path(tmp)/'poses.json')

