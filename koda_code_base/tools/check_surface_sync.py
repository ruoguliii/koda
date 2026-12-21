"""Compare instant Qt expression endpoints and animated blink frames with MuJoCo."""
from pathlib import Path
from tempfile import TemporaryDirectory
from inspect_koda import Inspector, app_instance, mj, np, Qt, BASE
from PySide6.QtTest import QTest
from native_koda import Control, load_native, INPUT
from pose_library import BUILTINS
from blink_motion import CLOSED
import json

def check():
    app=app_instance('zh')
    # A local edit, rename or deletion of 微笑 must not affect this CAD comparison.
    with TemporaryDirectory() as folder:
        ui=Inspector(library_path=Path(folder)/'poses.json')
        compare(app,ui)

def compare(app,ui):
    ui.setAttribute(Qt.WA_ShowWithoutActivating)
    ui.setWindowOpacity(.01)
    ui.show()
    QTest.qWait(550)
    m=load_native()
    control=Control(m,mj.MjData(m))
    view=ui.view
    result={}
    for key in ('S','B'):
        # Both viewers must start at home. Selecting a name now loads its pose.
        assert not view.d.qpos.any() and not control.q.any()
        instant=key=='S'
        if instant:
            ui.expression.setCurrentText('微笑')
            assert not ui.timer.isActive() and not ui.timeline.timer.isActive()
            for name, angle in BUILTINS['微笑'].items():
                assert ui.angles[name]==angle
                assert np.isclose(view.d.joint(name).qpos[0],np.deg2rad(angle),rtol=0,atol=1.e-12)
            initial_q=view.d.qpos.copy()
            initial_mesh={k:g[0].copy() for k,g in view.skin.geometry.items()}
        else:
            ui.animate(CLOSED)
            assert ui.timer.isActive()
            ui.timer.stop()  # advance the blink one frame per native update
        peak=0.
        for i in range(43):
            if not instant:
                ui.next_frame()
            assert control.update(key if i==0 else None)
            assert view.skin.valid and control.skin.valid
            if i%10==0:QTest.qWait(20)
            if instant:
                assert not ui.timer.isActive() and not ui.timeline.timer.isActive()
                assert np.array_equal(initial_q,view.d.qpos)
                assert all(np.array_equal(v,view.skin.geometry[k][0]) for k,v in initial_mesh.items())
                if i<42:
                    continue  # native smile still traverses its animation
            assert np.allclose(control.q,view.d.qpos,rtol=0,atol=1.e-12)
            for k in control.skin.geometry:
                diff=np.abs(control.skin.geometry[k][0]-view.skin.geometry[k][0]).max()
                peak=max(peak,float(diff)*1000.)
        assert peak<.0001
        assert not ui.timer.isActive() and control.motion is None
        result[key]={'frames':1 if instant else 43,'native_frames':43,
                     'comparison':'instant_endpoint' if instant else 'per_frame',
                     'max_vertex_difference_mm':peak}
        ui.reset()
        control.update('R')
        assert not view.d.qpos.any() and not control.q.any()
    for eye,angle in [('A',-15.),('B',15.)]:
        name=eye+'_Gaze_Yaw'
        ui.change(name,angle)
        control.d.ctrl[INPUT.index(name)]=angle
        assert control.update()
        assert np.array_equal(control.q,view.d.qpos)
        assert view.skin.risks==control.skin.risks
        if eye=='A':assert view.skin.valid
    assert 'G10_pair' in view.skin.risks and '内转' in ui.status.text()
    assert 'Sclera overlap' in control.overlay()[2]
    result['inward_warning']=True
    ui.reset()
    control.update('R')
    assert view.skin.valid and control.skin.valid
    ui.change('A_D1',18.65)
    assert not view.skin.valid and '齿条' in ui.status.text()
    ui.reset()
    ui.change('A_Blink_Upper',30)
    assert not view.skin.valid and '干涉' in ui.status.text()
    ui.reset()
    ui.close()
    app.processEvents()
    print(result)
    (BASE/'checks/surface_sync.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf8')

if __name__=='__main__':check()
