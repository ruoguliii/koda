"""Render the two reported gaze poses and expression sweep in MuJoCo."""
import csv, json
from pathlib import Path
import numpy as np
from PIL import Image
import mujoco as mj
from native_koda import ROOT, Control, INPUT, LIMITS

def main():
    m=mj.MjModel.from_xml_path(str(ROOT/'Koda.xml'))
    d=mj.MjData(m)
    controller=Control(m,d)
    s=controller.skin
    ini={k:v[0].copy() for k,v in s.geometry.items()}
    poses={'Neutral':{},'Yaw':{'A_Gaze_Yaw':15.},'Pitch':{'A_Gaze_Yaw':1.79,'A_Gaze_Pitch':-15.},
           'Corner':{'A_Gaze_Yaw':15.,'A_Gaze_Pitch':-15.},
           'Opposite':{'A_Gaze_Yaw':15.,'A_Gaze_Pitch':-15.,'B_Gaze_Yaw':-15.,'B_Gaze_Pitch':15.},
           'Inward':{'A_Gaze_Yaw':-15.,'A_Gaze_Pitch':15.,'B_Gaze_Yaw':15.,'B_Gaze_Pitch':-15.}}
    with (ROOT/'cad/R5/QA/eye/rack_poses.tsv').open(encoding='utf-8-sig') as f:
        rows=list(csv.DictReader(f,delimiter='\t'))
    for k in ['Angry','Flirty','Curious','Pleading','Crescent','Smiling']:
        poses[k]={r['joint']:float(r[k]) for r in rows}
    poses['Closed']={e+'_'+k:v for e in 'AB' for k,v in (('Gaze_Pitch',-7),('Blink_Upper',30),('Blink_Lower',18))}
    out=ROOT/'checks/eyes';out.mkdir(exist_ok=True)
    cam=mj.MjvCamera()
    mj.mjv_defaultFreeCamera(m,cam)
    cam.lookat[:]=(d.body('A_Gaze_Yaw').xpos+d.body('B_Gaze_Yaw').xpos)/2
    cam.lookat[2]+=.005
    cam.distance=.552
    cam.azimuth=180.
    cam.elevation=-2.
    metrics={}
    with mj.Renderer(m,width=960,height=456,max_geom=1800) as r:
        for k,angles in poses.items():
            d.ctrl[:]=[angles.get(n,0) for n in INPUT]
            controller.update()
            if k=='Inward':
                assert 'G10_pair' in s.risks and not s.valid
            else:
                assert s.valid,(k,s.risks,s.state['valid'])
            # MuJoCo requires the current rendering context for uploads.
            r._gl_context.make_current()
            s.upload(lambda i:mj.mjr_uploadMesh(m,r._mjr_context,i))
            r.update_scene(d,camera=cam)
            image=r.render()
            Image.fromarray(image).save(out/(k+'.png'))
            metrics[k]={'angle_deg':angles,'warnings':list(s.risks),'min_margin_mm':min(s.margins.values()),
                        'max_strain':float(np.max(s.state['strain'])),
                        'peak_render_weld_error_mm':float(np.max(s.state['weld_error_mm']))}
        controller.update('R')
        assert all(np.array_equal(v,s.geometry[k][0]) for k,v in ini.items())
    for n in [k for k in INPUT if k[2:3] in ('U','D') and k[:2] in ['A_','B_']]:
        d.ctrl[INPUT.index(n)]=max(LIMITS[n],key=abs)
        controller.update()
        changed={m.mesh(k).name[:4] for k in ini if not np.array_equal(ini[k],s.geometry[k][0])}
        assert changed==({'p069','p090'} if n[0]=='A' else {'p182','p136'}),(n,changed)
        controller.update('R')
    d.joint('A_U4').qpos[0]=np.deg2rad(max(LIMITS['A_U4'],key=abs))
    assert controller.update() and s.pending
    controller.update('R')
    (out/'frames.json').write_text(json.dumps(metrics,indent=2)+'\n',encoding='utf8')
    print('PASS native sliders, 24 individual racks, reset and',len(poses),'views')

if __name__=='__main__':main()
