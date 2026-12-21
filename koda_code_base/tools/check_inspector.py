"""Exercise the actual Qt widgets and MuJoCo renderer in the active desktop session."""
import sys
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from PySide6.QtTest import QTest
from PySide6.QtCore import QPoint, Qt
from inspect_koda import Inspector, app_instance, AngleBar, INPUT, LIMITS, BASE, mj, np, W, EXPRESSIONS

def check_tools(win):
    # Check both row layouts and their transition without opening a second window.
    size=win.size()
    tools=win.tools
    widgets=[*win.cams.values(),win.modes,win.hi,win.draw]
    assert not any(b.text()=='聚焦关节' for b in win.findChildren(W.QPushButton))
    assert not any('左键旋转' in l.text() for l in win.findChildren(W.QLabel))
    for width,height in ((2150,1260),(1040,690),(1450,940)):
        win.resize(width,height)
        QTest.qWait(65)
        assert tools.geometry().bottom()<win.container.y()
        assert win.container.geometry().bottom()+1==win.timeline.y()
        for i,widget in enumerate(widgets):
            assert widget.isVisible() and tools.rect().contains(widget.geometry())
            assert all(not prev.geometry().intersects(widget.geometry()) for prev in widgets[:i])
        if width==2150:
            assert win.cams['eyeB'].geometry().right()<win.modes.x()
            assert win.modes.geometry().contains(win.modes.x()+1,win.cams['eyeB'].geometry().center().y())
        for i in (1,2,0):
            QTest.mouseClick(win.modes.group.button(i),Qt.LeftButton)
            assert win.view.mode==i
        for enabled in (True,False):
            QTest.mouseClick(win.hi,Qt.LeftButton)
            QTest.mouseClick(win.draw,Qt.LeftButton)
            assert win.view.highlight==win.view.axis==enabled
    win.resize(size)
    QTest.qWait(65)

def test(path):
    app=app_instance('en')
    errors=[]
    def error(*info):
        errors.append(str(info[1]))
        sys.__excepthook__(*info)
    sys.excepthook=error
    win=Inspector(library_path=path)
    win.setAttribute(Qt.WA_ShowWithoutActivating)
    win.setWindowOpacity(.01)
    win.show()
    QTest.qWait(850)
    v=win.view
    assert v.isValid() and v.frames and len(win.findChildren(AngleBar))==46
    check_tools(win)
    snaps='--snapshots' in sys.argv
    def snapshot(key):
        if snaps:
            QTest.qWait(35)
            p=v.grabFramebuffer()
            p.scaledToWidth(600,Qt.SmoothTransformation).save(str(BASE/'checks'/('ui_'+key+'.png')))
    snapshot('all')
    seen=[]
    worst=0.
    for page in range(3):
        QTest.mouseClick(win.nav.group.button(page),Qt.LeftButton)
        QTest.qWait(20)
        for name,row in win.rows.items():
            if not row.isVisible():continue
            win.stack.currentWidget().ensureWidgetVisible(row)
            bar=row.bar
            x=bar.width()-10 if bar.maximum()>=abs(bar.minimum()) else 10
            y=bar.height()//2
            start=QPoint(round(bar.location(0)),y)
            end=QPoint(x,y)
            QTest.mousePress(bar,Qt.LeftButton,pos=start)
            QTest.mouseMove(bar,(start+end)/2)
            QTest.mouseMove(bar,end)
            QTest.mouseRelease(bar,Qt.LeftButton,pos=end)
            assert name==win.selected
            target=LIMITS[name][int(bar.maximum()>=abs(bar.minimum()))]
            readback=(np.degrees(v.d.joint(name).qpos[0]),row.spin.value(),win.angles[name])
            assert max(abs(value-target) for value in readback)<1e-8,(name,target,readback)
            assert all(abs(v.d.joint(k).qpos[0])<1e-10 for k in INPUT if k!=name)
            worst=max(worst,win.err)
            QTest.mouseClick(row.zero,Qt.LeftButton)
            assert np.max(np.abs(v.d.qpos))<1e-12
            seen.append(name)
    assert len(seen)==len(set(seen))==46
    assert win.lang_buttons['en'].isChecked()
    assert not any(b.text() in ('闭眼避让','联动示例') for b in win.findChildren(W.QAbstractButton))
    for i in range(len(EXPRESSIONS)):
        win.expression.setCurrentIndex(i)
        win.apply_preset()
        worst=max(worst,win.err)
    win.home.click()
    win.nav.group.button(0).click()
    win.rows['jaw'].spin.setValue(12.34)
    assert win.rows['jaw'].bar.value()==1234
    win.groups[0].click()
    assert not v.d.qpos.any()
    win.draw.click()
    win.hi.click()
    for n in ('A_U4','B_D3','neck_roll','B_Blink_Upper','jaw','left_ankle_pitch'):
        win.mode(0)
        win.nav.group.button(1 if n.startswith('A_') else 2 if n.startswith('B_') else 0).click()
        row=win.rows[n]
        win.stack.currentWidget().ensureWidgetVisible(row)
        QTest.mouseDClick(row.findChild(W.QLabel,'jointName'),Qt.LeftButton)
        QTest.qWait(26)
        assert win.selected==n and v.camtype=='focus' and v.scene.ngeom>0
        snapshot(n)
    for k in win.cams:win.cams[k].click()
    win.camera('all')
    win.mode(0)
    win.reset()
    win.hi.click()
    win.draw.click()
    before=v.frames
    for i in range(15):
        win.rows['jaw'].bar.setValue(100*(i+1))
        QTest.qWait(18)
    snapshot('jaw_open')
    assert v.frames>before and np.isclose(v.d.joint('jaw').qpos[0],np.pi/12.)
    assert not errors and not v.d.warning.number.any()
    win.home.click()
    assert not v.d.qpos.any()
    report=dict(passed=True,python=sys.executable,mujoco=mj.__version__,gl=v.isValid(),rendered_frames=v.frames,
                frames_while_scrubbing=v.frames-before,slider_count=len(seen),max_equality_residual=worst,inputs=seen)
    print('PASS',len(seen),v.frames,v.frames-before,worst,flush=True)
    (BASE/'checks'/'inspector.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf8')
    win.close()
    app.processEvents()

if __name__=='__main__':
    with TemporaryDirectory() as tmp:
        test(Path(tmp)/'poses.json')

