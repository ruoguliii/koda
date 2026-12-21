"""MuJoCo passive viewer for Koda. Control sliders specify angles in degrees.

Only this inspection process changes in-memory actuator ranges. No mj_step
or torque control. Native Joint edits (radians) are also synchronized.
"""
import csv
import queue
import time
from pathlib import Path
import numpy as np
import mujoco as mj
import mujoco.viewer
from slider_kin import INPUT, LIMITS, set_angles
from skin_view import EyeSurface, ramp

ROOT=Path(__file__).resolve().parents[1]


def display_name(name):
    return name.removeprefix("drive_").replace("Blink_Upper","Lid_Up").replace("Blink_Lower","Lid_Lo")

def load_native():
    # Compact labels keep the two gaze and lid axes distinct in the narrow panel.
    spec=mj.MjSpec.from_file(str(ROOT/'Koda.xml'))
    assert [a.name for a in spec.actuators]==['drive_'+k for k in INPUT]
    for actuator in spec.actuators:
        actuator.name=display_name(actuator.name)
    return spec.compile()


class Control:
    def __init__(self,m,d):
        self.m,self.d=m,d
        self.qidx=np.array([int(m.joint(k).qposadr[0]) for k in INPUT])
        assert [display_name(m.actuator(i).name) for i in range(m.nu)]==[display_name(k) for k in INPUT]
        self.ranges=np.array([LIMITS[k] for k in INPUT])
        m.actuator_gainprm[:,0]=0  # degree sliders are not torques
        m.actuator_ctrllimited[:]=1
        m.actuator_ctrlrange[:]=self.ranges
        # Joint panel reads radians, Control panel reads degrees.
        m.jnt_range[[m.joint(k).id for k in INPUT]]=np.deg2rad(self.ranges)
        self.motion=None
        self.skin=EyeSurface(m)
        self.apply(np.rad2deg(d.qpos[self.qidx]))

    def apply(self,angles,dt=None):
        q=np.clip(angles,*self.ranges.T)
        self.residual=set_angles(self.m,self.d,dict(zip(INPUT,q)))
        self.d.ctrl[:]=q
        self.q=self.d.qpos.copy()
        self.last=q.copy()
        self.skin.apply(self.d,dt=dt)

    def update(self,key=None):
        if key=='R':q=np.zeros_like(self.last)
        elif key=='B':
            q=self.last.copy()
            for eye in 'AB':
                for n,v in zip(['Gaze_Yaw','Gaze_Pitch','Blink_Upper','Blink_Lower'],[0,-7,30,18]):
                    q[INPUT.index(eye+'_'+n)]=v
        elif key=='S':
            q=self.last.copy()
            with (ROOT/'cad/R5/QA/eye/rack_poses.tsv').open(encoding='utf-8-sig') as f:
                for r in csv.DictReader(f,delimiter='\t'):
                    q[INPUT.index(r['joint'])]=float(r['Smiling'])
        elif not np.array_equal(self.d.ctrl,self.last):
            q=self.d.ctrl.copy()
        elif not np.array_equal(self.d.qpos,self.q):
            q=np.rad2deg(self.d.qpos[self.qidx])
        elif self.motion is not None:
            frame=next(self.motion,None)
            if frame is not None:
                self.apply([frame[n] for n in INPUT],dt=1/120)
                return True
            q=self.last
        else:return False
        self.motion=None
        if key in ('S','B'):
            self.motion=ramp(dict(zip(INPUT,self.last)),dict(zip(INPUT,q)))
            return self.update()
        self.apply(q)
        return True

    def overlay(self):
        lids=[r for r in self.skin.risks if r!='G10_pair']
        warnings=['Check lid clearance: '+', '.join(lids)] if lids else []
        if 'G10_pair' in self.skin.risks:
            warnings.append('Sclera overlap risk: reduce inward gaze')
        if not self.skin.state['valid'].all():warnings.append('Check rack overlap / skin fold')
        label='Koda G10 Single    |    Control: deg    |    Joint: rad\n7  Smile     8  Closed pose     9  Home'
        return (int(mj.mjtFont.mjFONT_NORMAL),int(mj.mjtGridPos.mjGRID_BOTTOMLEFT),
                label+'\n'+('   '.join(warnings) or '24 skin attachments    |    uncalibrated'),'')


def run(m,d,*,test=False):
    controller=Control(m,d)
    keys=queue.SimpleQueue()
    def callback(code):
        if code in (55,56,57):keys.put('SBR'[code-55])
        elif code in (82,83,66):keys.put(chr(code))
    with mj.viewer.launch_passive(m,d,key_callback=callback,show_left_ui=False,show_right_ui=True) as view:
        with view.lock():
            view.cam.type=mj.mjtCamera.mjCAMERA_FREE
            mid=(d.body('A_Gaze_Yaw').xpos+d.body('B_Gaze_Yaw').xpos)*.5
            view.cam.lookat[:]=mid
            view.cam.azimuth=180
            view.cam.distance=.64
            view.cam.elevation=-3
        view.set_texts(controller.overlay())
        actions=iter(['S','B','R',None])
        view.sync()
        controller.skin.upload(view.update_mesh)
        while view.is_running():
            view.sync()
            key=None if keys.empty() else keys.get()
            if test:
                key=next(actions)
                if key is None:
                    assert not np.any(d.qpos)
                    print('MuJoCo passive viewer: smile / blink / reset OK',flush=True)
                    break
            with view.lock():
                changed=controller.update(key)
            if changed:
                controller.skin.upload(view.update_mesh)
                view.set_texts(controller.overlay())
                if test:
                    while controller.motion is not None:
                        with view.lock():
                            controller.update()
                    controller.skin.upload(view.update_mesh)
                    print(key,controller.skin.valid,controller.residual,flush=True)
                    time.sleep(.2)
            time.sleep(.012)


if __name__=='__main__':
    import sys, traceback
    try:
        m=load_native()
        run(m,mj.MjData(m),test='--test' in sys.argv)
    except Exception:
        (ROOT/'checks/native_error.log').write_text(traceback.format_exc(),encoding='utf-8')
        raise

