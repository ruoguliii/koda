"""Read the two finished XMLs back through MuJoCo and check compiled geometry."""
from pathlib import Path
import csv, json
import numpy as np
from scipy.spatial import cKDTree
from scipy.spatial.transform import Rotation
import mujoco as mj
from PIL import Image
from check_motion import constraint_matrix, table, save

ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/'cad'
OUT=ROOT/'checks'
def read(s):return json.loads((DATA/(s+'.json')).read_text(encoding='utf8'))
def report(name,obj):
    (OUT/(name+'.json')).write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
def rot(v):return Rotation.from_quat(np.roll(v,-1)).as_matrix()
def delta_min(a,b):return cKDTree(b).query(a)[0].max()
def mesh_points(m,i):
    off=m.mesh_vertadr[i]
    return m.mesh_vert[off:off+m.mesh_vertnum[i]].astype('f8')
def check_mesh(m,assets):
    # Independently compare compiled meshes against the captured SW triangles.
    # Use mesh ref pose to undo the principal-axis rotation introduced by the compiler.
    case_ids={'p000':{'out':(5,6,10,11,14)},'p001':{'out':(25,)},
        'p046':{'out':(0,8,18,26,32,48,51),'idler':(1,24,36,44,54)},
        'p160':{'out':(3,11,21,37,40,46,54),'idler':(4,25,33,43,51)}}
    def source(r):
        pid=r['asset'][:4]
        def raw(k):return np.fromfile(DATA/'tess'/f'{k}.bin',dtype='<f4').reshape(-1,3).astype(float)
        if r['piece']=='whole':return raw(pid)
        pieces=case_ids[pid]
        if r['piece']=='case':
            ids={int(b['Index']) for b in table('bodies') if b['Id']==pid and int(b['Tris'])}-set(sum(pieces.values(),()))
        else:ids=pieces[r['piece']]
        return np.concatenate([raw(pid+'_'+str(i)) for i in ids])
    deviation={}
    for key,r in assets.items():
        i=m.mesh(key).id
        mid=np.fromstring(r['center_m'],sep=' ')
        compiled=mesh_points(m,i)@rot(m.mesh_quat[i]).T+m.mesh_pos[i]+mid
        sw=source(r)
        value=max(delta_min(sw,compiled),delta_min(compiled,sw))*1000
        deviation[key]=value
    return deviation
def geom_check(m,d,manifest,assets,source,frame,cad):
    result=[];mi=[];ma=[]
    byname={(r['Layer'],r['Name']):r for r in source}
    for row in manifest:
        r=byname[row['layer'],row['component']]
        tr=np.fromstring(r['Transform'],sep=',')
        key=row['mesh'];mid=np.fromstring(assets[key]['center_m'],sep=' ')
        i=m.geom(row['geom']).id
        j=m.geom_dataid[i]
        assert m.mesh(j).name==key and r['Path']==row['source'] and key[:4]==r['Id']
        assert m.body(m.geom_bodyid[i]).name==row['CAD_body' if cad else 'body']
        # SW coordinates -> explicit cyclic transform and one common vertical offset.
        A=tr[:9].reshape(3,3).T[[2,0,1]]
        alpha=0. if cad else float(row['phase_deg'])
        if alpha:
            A=A@Rotation.from_euler(row['local_axis'],alpha,degrees=True).as_matrix()
        b=tr[[11,9,10]]+np.array(frame['offset_m'])
        sw=mesh_points(m,j)@rot(m.mesh_quat[j]).T+m.mesh_pos[j]+mid
        xyz=mesh_points(m,j)@d.geom_xmat[i].reshape(3,3).T+d.geom_xpos[i]
        mi.append(xyz.min(0));ma.append(xyz.max(0))
        err=np.linalg.norm(xyz-(sw@A.T+b),axis=1).max()
        result.append(float(err*1000))
    return {'max_placement_error_mm':max(result),'min_m':np.min(mi,axis=0).tolist(),'max_m':np.max(ma,axis=0).tolist()}
def mounting(m,d):
    root=m.body('cad_mount_spin').id
    assert m.nv==m.njnt==1 and m.nu==m.neq==0 and m.joint(0).name=='cad_mount_spin'
    assert np.allclose(d.xaxis[0],[0,0,1]) and np.allclose(d.xanchor[0,:2],[-.0354,0])
    old=d.geom_xpos.copy()
    offset=d.xanchor[0].copy()
    d.qpos[0]=.1
    mj.mj_forward(m,d)
    A=Rotation.from_euler('z',.1).as_matrix()
    for i,b in enumerate(m.geom_bodyid):
        while b and b!=root:b=m.body_parentid[b]
        expected=offset+A@(old[i]-offset) if b else old[i]
        assert np.linalg.norm(expected-d.geom_xpos[i])<1e-10
    mj.mj_resetData(m,d)
    mj.mj_forward(m,d)
def drive_checks(m,d,manifest,source):
    output={r['body']:r for r in manifest if r['piece']=='out' and r['layer']!='top'}
    leg=read('leg_kin')['motor_parts']
    motors={r['joint']:n for n,r in leg.items()}
    rows=[]
    assert len(output)==36 and m.nu==46
    for aid in range(m.nu):
        q=m.actuator(aid).name.removeprefix('drive_')
        j=m.joint(m.actuator_trnid[aid,0])
        n=j.name
        r=output[n] if n in output else next(a for a in manifest if a['component']==motors[n] and a['piece']=='out')
        case=next(a for a in manifest if a['instance']==r['instance'] and a['piece']=='case')
        part=source[int(r['instance'])-1]
        idx=2 if r['part'] in ('p046','p160') else 1
        z=np.fromstring(part['Transform'],sep=',')[:9].reshape(3,3)[idx][[2,0,1]]
        moving=m.body(m.jnt_bodyid[j.id]).name
        base=m.body(m.body_parentid[m.jnt_bodyid[j.id]]).name
        assert {case['body'],r['body']}=={moving,base},(moving,base,case['body'],r['body'])
        k=(1 if moving==r['body'] else -1)*np.dot(d.xaxis[j.id],z)
        assert abs(abs(k)-1)<2e-7,(n,k)
        if n in motors:assert int(round(k))==leg[motors[n]]['motor_y_per_q']
        rows.append(dict(ctrl=aid,actuator=m.actuator(aid).name,coordinate=q,driven_hinge=n,
                 motor=part['Path'],housing=case['body'],output=r['body'],motor_local_axis='XYZ'[idx],
                 motor_angle_per_driven_hinge=round(k),geometry_phase_deg=r['phase_deg']))
    save('motors',rows)
def test():
    assets={r['asset']:r for r in table('assets',OUT)}
    manifest=table('instances',OUT)
    src=table('instances');frame=read('frame')
    assert len(src)==len(set(r['Path'] for r in src))==720
    assert len(assets)==198 and len(set(r['Id'] for r in src))==192
    assert set(r['source'] for r in manifest)==set(r['Path'] for r in src)
    assert set(r['mesh'] for r in manifest)==set(assets)
    summary={'mujoco':mj.__version__,'source_instances':len(src),'unique_parts':192,'visual_assets':len(assets),
             'corrected_submeshes':sum(bool(float(r['phase_deg'])) for r in manifest)}
    for f,cad in [('Koda_CAD',True),('Koda',False)]:
        m=mj.MjModel.from_xml_path(str(ROOT/(f+'.xml')))
        d=mj.MjData(m);mj.mj_forward(m,d)
        assert m.nmesh==198 and m.ngeom==len(manifest)==799
        if cad:
            mounting(m,d)
            err=check_mesh(m,assets)
            summary['mesh_bidir_max_mm']=max(err.values())
            report('mesh_error_mm',err)
            assert max(err.values())<.001,sorted(err.items(),key=lambda x:x[1])[-5:]
        else:drive_checks(m,d,manifest,src)
        info=summary[f]=geom_check(m,d,manifest,assets,src,frame,cad)
        assert info['max_placement_error_mm']<1e-4
        info.update(nv=m.nv,nu=m.nu,neq=m.neq,ngeom=m.ngeom,keyframes={})
        for i in range(m.nkey):
            mj.mj_resetDataKeyframe(m,d,i);mj.mj_forward(m,d)
            eqmask=d.efc_type==int(mj.mjtConstraint.mjCNSTR_EQUALITY)
            rank=int(np.linalg.matrix_rank(constraint_matrix(m,d,np.arange(m.nv),eqmask),tol=1e-8)) if not cad else 0
            assert m.nv-rank==(1 if cad else 46)
            if not cad:
                assert m.nv==78 and m.neq==28
                driven=set(m.actuator_trnid[:,0])
                other=[m.jnt_dofadr[j] for j in range(m.njnt) if j not in driven]
                assert np.linalg.matrix_rank(constraint_matrix(m,d,other,eqmask),tol=1e-9)==32
            residual=float(max(abs(d.efc_pos[eqmask]),default=0.))
            for _ in range(1000):mj.mj_step(m,d)
            drift=float(np.max(np.abs(d.qpos-m.key_qpos[i])))
            assert drift<1e-7 and residual<1e-8 and not np.any(d.warning.number)
            info['keyframes'][m.key(i).name]=dict(independent=m.nv-rank,rank=rank,
                                        equality_error_SI=residual,drift_rad_after_1000_steps=drift)
        print(f,info)
    summary['passed']=True
    report('validation',summary)
if __name__=='__main__':
    test()

