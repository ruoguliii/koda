"""Build Koda's CAD-state and articulated MJCFs from the captured local geometry."""
import csv, json, re
from collections import defaultdict
from pathlib import Path
import xml.etree.ElementTree as et
import numpy as np
from scipy.spatial.transform import Rotation

import trimesh

BASE=Path(__file__).resolve().parents[1]
CAD=BASE/'cad'
ASSET=BASE/'assets'
CHECK=BASE/'checks'
def load(name):
    return json.loads((CAD/(name+'.json')).read_text(encoding='utf-8-sig'))
def rows(name):
    with (CAD/(name+'.tsv')).open(encoding='utf-8-sig') as f:
        return list(csv.DictReader(f,delimiter='\t'))
def dump(path,obj):
    path.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
def table(path,rows):
    with path.open('w',encoding='utf-8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]),delimiter='\t',lineterminator='\n')
        w.writeheader(); w.writerows(rows)
def v(s): return np.fromstring(s,sep=',')
def unit(a): return a/np.linalg.norm(a)
def fmt(x): return ' '.join(format(float(z),'.14g') for z in np.ravel(x))
def pose(t):
    a=v(t['Transform'])
    R=a[:9].reshape(3,3).T
    assert abs(a[12]-1)<1.e-8 and abs(np.linalg.det(R)-1)<1.e-7
    return R,a[9:12]
def quat(R):
    return np.roll(Rotation.from_matrix(R).as_quat(),1)
def put(el,tag,**kw):
    return et.SubElement(el,tag,{k:(x if isinstance(x,str) else fmt(x)) for k,x in kw.items()})
def raw(k):
    return np.fromfile(CAD/'tess'/f'{k}.bin',dtype='<f4').astype(float).reshape(-1,3,3)
def stl(path,tris):
    # All tessellation coordinates are in metres. Centre each unique mesh
    # before single-precision STL serialization and store mm in the STL.
    t=tris*1000
    n=np.cross(t[:,1]-t[:,0],t[:,2]-t[:,0])
    sizes=np.linalg.norm(n,axis=1)
    keep=sizes>1e-10
    arr=np.zeros(keep.sum(),dtype=[('n','<f4',3),('xyz','<f4',(3,3)),('attr','<u2')])
    arr['xyz']=t[keep];arr['n']=n[keep]/sizes[keep,None]
    with path.open('wb') as f:
        f.write(b'Koda | SolidWorks CAD, local coordinates, mm'.ljust(80,b'\0'))
        f.write(len(arr).to_bytes(4,'little'));arr.tofile(f)
    return len(arr)
def cad_inertia(t):
    m=v(t['MassProps'])
    # SolidWorks stores products of inertia; sign is inverted in I.
    i,j,k=-m[9:12]
    I=np.array([[m[6],i,j],[i,m[7],k],[j,k,m[8]]])
    if m[5]<=0 or np.linalg.eigvalsh(I)[0]<=0: raise ValueError(t['Id'])
    return m[5],m[:3],I
def hull_inertia(pts):
    # Open sheet bodies have no trustworthy CAD solid volume.
    poly=trimesh.convex.convex_hull(pts)
    return poly.volume*1000, poly.center_mass, poly.moment_inertia*1000
def load_assets():
    parts={r['Id']:r for r in rows('meshes')}
    byid=defaultdict(list)
    for b in rows('bodies'):byid[b['Id']].append(b)
    splits={'p000':{'out':{5,6,10,11,14}},'p001':{'out':{25}},
            'p046':{'out':{0,8,18,26,32,48,51},'idler':{1,24,36,44,54}},
            'p160':{'out':{3,11,21,37,40,46,54},'idler':{4,25,33,43,51}}}
    assets={}; kmap=defaultdict(list); stats=[]
    for pid,r in parts.items():
        label=re.sub('[^a-zA-Z0-9_]+','_',Path(r['Path']).stem).strip('_')[:42]
        subdivisions=defaultdict(list)
        if pid in splits:
            for b in byid[pid]:
                i=int(b['Index'])
                if int(b['Tris'])==0:continue
                k=next((k for k,ids in splits[pid].items() if i in ids),'case')
                subdivisions[k].append(raw(f'{pid}_{i}'))
        else: subdivisions['whole']=[raw(pid)]
        for k,arrays in subdivisions.items():
            key=pid+'_'+label+('' if k=='whole' else '_'+k)
            t=np.concatenate(arrays)
            p=t.reshape(-1,3);mid=(p.min(0)+p.max(0))/2
            mass,com,inertia=(cad_inertia(r) if k=='whole' else hull_inertia(p))
            assert mass>0 and np.all(np.isfinite(com))
            count=stl(ASSET/(key+'.stl'),t-mid)
            assets[key]=dict(K=k,mid=mid,mass=mass,com=com,I=inertia,
                           color=v(r['Color'])[:3],corners=p,part=pid)
            stats.append(dict(asset=key,part=Path(r['Path']).name,piece=k,triangles=count,
                              mass_kg=mass,inertia_source='SW' if k=='whole' else 'convex_1000kg_m3',
                              center_m=fmt(mid)))
            kmap[pid].append(key)
    table(CHECK/'assets.tsv',stats)
    return assets,kmap

# A cyclic permutation (determinant +1), x forward, y left, z up.
C=np.eye(3)[[2,0,1]]
L=load('leg_kin'); E=load('eye_kin')
inst=rows('instances')
layers={key:{r['Name']:r for r in rows(key)} for key in ['top','h6','head','eyes','yaw','neck','jaw']}
H,pH=pose(layers['top']['Koda-H6R5-1'])
F,pF=pose(next(t for t in layers['head'].values() if 'Eyes-' in t['Name']))
O=np.zeros(3)
foot_heights={}
for r in inst:
    if r['Id'] in ('p003','p010'):
        R,p=pose(r)
        foot_heights[r['Name']]=(raw(r['Id']).reshape(-1,3)@R[1]).min()+p[1]
O[2]=-min(foot_heights.values())
dump(CAD/'frame.json',dict(rotation=C.tolist(),offset_m=O.tolist(),foot_min_sw_y_m=foot_heights,
      solidworks='Koda.SLDASM',configuration='H6-Assembly',mjcf='X forward, Y left, Z up'))
def xf(x):return C@x+O
def eye_pt(x):return xf(F@x+pF)
def eye_body(b):return 'neck_pitch' if b=='head' else b
def joint_table():
    # Find the point where the hinge axis intersects its seating plane.
    m={r['Name']:r for r in rows('h6_mates')}
    J=[]
    for j in L['joints']:
        J.append(dict(j,pos=xf(j['pos']),axis=C@j['axis']))
    for src,dst,parent,sgn,angle in [('Yaw','neck_yaw','torso',-1,9),
                                      ('Roll','neck_roll','neck_yaw',-1,5),
                                      ('Pitch','neck_pitch','neck_roll',-1,5),
                                      ('Jaw','jaw','neck_pitch',-1,12)]:
        a=v(m[src+'_Axis']['Params1']);q=v(m[src+'_Seat']['Params1'])
        n=unit(a[3:6]);base=a[:3]+n*((q[:3]-a[:3])@q[3:6])/(n@q[3:6])
        J.append(dict(name=dst,parent=parent,axis=unit(C@H@n)*sgn,pos=xf(H@base+pH),role='input',sample_deg=angle))
    for j in E['joints']:
        J.append(dict(j,parent=eye_body(j['parent']),pos=eye_pt(j['pos']),axis=unit(C@F@j['axis'])))
    assert len(J)==78 and sum(j['role']=='input' for j in J)==46
    return {j['name']:j for j in J}
J=joint_table()


def split_table():
    with (CHECK/'eye_motor_split.tsv').open(encoding='utf-8-sig') as f:
        return {r['instance']:r for r in csv.DictReader(f,delimiter='\t')}
SERVOS=split_table()
def carrier(r,k,cad):
    n=r['Name'];s=r['Layer']; base='cad_mount_spin' if cad else 'torso'
    if s=='top':
        if n in L['motor_parts']:
            motor=L['motor_parts'][n]
            return motor['output' if k=='out' else 'stator']
        return L['groups'][n]
    if r['Id'] in ['p046','p160']:
        servo=SERVOS[n]
        assert servo['mesh']==r['Id']
        dual=len(servo['output_indices'].split(','))>2
        out=k=='out' or (k=='idler' and dual)
        group=eye_body(servo['output_group' if out else 'case_group'])
        if k=='case' and s=='eyes':assert group==eye_body(E['groups'][n])
        return group
    if s=='eyes': return eye_body(E['groups'][n])
    if k=='out':return {'h6':'neck_yaw','yaw':'neck_roll','neck':'neck_pitch'}[s]
    return {'h6':base,'yaw':'neck_yaw','neck':'neck_roll','head':'neck_pitch','jaw':'jaw'}[s]

def part_color(r,a):
    rgb=v(layers[r['Layer']][r['Name']]['Color'])[:3]
    if len(rgb)!=3 or np.any(rgb<0):rgb=a['color']
    if len(rgb)!=3 or np.any(rgb<0):rgb=np.array([.8,.82,.84])
    if r['Id'] in ['p003','p010']:rgb=[1.,.8745098,.5843137]
    elif r['Layer']=='top' and np.all(rgb==1):rgb=[.82,.79,.85]
    elif r['Id'] in ['p000','p001'] and a['K']=='out':rgb=[.55,.56,.59]
    return np.clip(np.r_[rgb,1.],0.,1.)

def combine(values):
    total=sum(m for m,c,I in values)
    center=sum(m*c for m,c,I in values)/total
    tensors=[]
    for m,c,I in values:
        u=c-center
        tensors.append(I+m*((u@u)*np.eye(3)-np.outer(u,u)))
    d,R=np.linalg.eigh(sum(tensors))
    if np.linalg.det(R)<0:R[:,0]*=-1
    assert d.min()>0 and d.max()<d.sum()/2
    return dict(mass=total,pos=center,diaginertia=d,quat=quat(R))

def cam(world,name,eye,center,fovy):
    back=unit(np.array(eye)-center);right=unit(np.cross([0,0,1],back))
    put(world,'camera',name=name,pos=eye,xyaxes=np.r_[right,np.cross(back,right)],fovy=fovy)

def phase_table():
    with (CHECK/'servo_phase.tsv').open(encoding='utf-8-sig') as f:
        servo={(r['instance'],r['piece']):float(r['apply_deg']) for r in csv.DictReader(f,delimiter='\t')}
    with (CHECK/'ak_phase.tsv').open(encoding='utf-8-sig') as f:
        ak={r['joint']:float(r['correction_deg']) for r in csv.DictReader(f,delimiter='\t')}
    assert len(servo)==66 and len(ak)==13
    return servo,ak

def phase(r,k,corrections):
    # A CAD motor is a single part. Register the bolt circle of its
    # rotating submesh to the driven link without changing joint zero.
    n=r['Name'];s=r['Layer']
    servo,ak=corrections
    if k in ('out','idler') and r['Id'] in ('p046','p160'):
        return 'z',servo[n,k]
    if k=='out':
        j=L['motor_parts'][n]['joint'] if s=='top' else carrier(r,k,False)
        return 'y',ak[j]
    return 'z',0.

def build(assets,kmap,cad=False):
    corrections=phase_table()
    name='Koda_CAD' if cad else 'Koda'
    root=et.Element('mujoco',model=name)
    root.append(et.Comment(' Koda.SLDASM / H6-Assembly | SI, Z up, +X forward | geometric model, uncalibrated inertia; no contact '))
    put(root,'compiler',angle='radian',inertiafromgeom='false',meshdir='assets',fusestatic='false')
    put(root,'option',gravity=[0,0,0],timestep=.001,solver='Newton',tolerance=1e-11)
    target=np.array([.062,0,.361])
    put(root,'statistic',center=target,extent=.94)
    vis=put(root,'visual')
    put(vis,'global',offwidth=1600,offheight=1400,azimuth=214,elevation=-14,fovy=33)
    put(vis,'quality',offsamples=4)
    put(vis,'headlight',ambient=[.52,.52,.54],diffuse=[.43,.43,.43],specular=[.14]*3)
    put(vis,'map',znear=.002,zfar=12)
    de=put(root,'default')
    put(de,'geom',type='mesh',contype=0,conaffinity=0,group=1,density=0)
    art=put(root,'asset')
    put(art,'texture',type='skybox',builtin='gradient',width=512,height=3072,
        rgb1=[.66,.73,.81],rgb2=[.96,.97,.985])
    for key in assets:
        put(art,'mesh',name=key,file=key+'.stl',scale=[.001]*3,inertia='shell')
    world=put(root,'worldbody')
    cam(world,'overview',[1.52,.99,.785],target,26.7)
    cam(world,'front',[1.65,0,.385],target,29.5)
    cam(world,'side',[.055,1.68,.365],target,29.5)
    cam(world,'face',[.935,.245,.607],np.array([.1,0,.49]),34)
    put(world,'light',pos=[.7,-.35,1.35],dir=[-.5,.3,-.8],diffuse=[.33,.33,.32],
        specular=[.05,.05,.05],castshadow='false')
    positions={'torso':xf(np.array([0.,0.,-.0354]))}
    bodies={'torso':put(world,'body',name='torso',pos=positions['torso'])}
    if cad:
        positions['cad_mount_spin']=xf(np.array([0.,.019,-.0354]))
        spin=put(bodies['torso'],'body',name='cad_mount_spin',pos=positions['cad_mount_spin']-positions['torso'])
        bodies['cad_mount_spin']=spin
        put(spin,'joint',name='cad_mount_spin',type='hinge',axis=[0,0,1])
    todo=list(J.values())
    while todo:
        n=len(todo)
        for j in todo[:]:
            joint=j['name'];parent=j['parent']
            if cad and joint=='neck_yaw':parent='cad_mount_spin'
            if parent not in bodies:continue
            positions[joint]=j['pos']
            b=bodies[joint]=put(bodies[parent],'body',name=joint,pos=j['pos']-positions[parent])
            if not cad:
                limit=dict(limited='true',range=[0,np.deg2rad(15)]) if joint=='jaw' else {}
                put(b,'joint',name=joint,type='hinge',axis=j['axis'],**limit)
            todo.remove(j)
        assert len(todo)<n
    masses=defaultdict(list)
    records=[]
    for index,r in enumerate(inst):
        R,p=pose(r);pm=xf(p)
        for key in kmap[r['Id']]:
            a=assets[key]; k=a['K']
            group=carrier(r,k,cad)
            dim,alpha=phase(r,k,corrections)
            Rm=C@R
            if not cad and alpha:
                Rm=Rm@Rotation.from_euler(dim,alpha,degrees=True).as_matrix()
            org=positions[group]
            mass=a['mass']
            masses[group].append((mass,pm+Rm@a['com']-org,Rm@a['I']@Rm.T))
            g=f'g{index+1:04d}_{k}'
            put(bodies[group],'geom',name=g,mesh=key,pos=pm+Rm@a['mid']-org,quat=quat(Rm),rgba=part_color(r,a))
            records.append(dict(instance=index+1,layer=r['Layer'],component=r['Name'],source=r['Path'],part=r['Id'],
                                geom=g,mesh=key,piece=k,local_axis=dim if alpha else "",phase_deg=alpha,body=carrier(r,k,False),CAD_body=carrier(r,k,True)))
    for group,body in bodies.items():
        assert masses[group],group
        body.insert(0,et.Element('inertial',{k:fmt(v) for k,v in combine(masses[group]).items()}))
    if not cad:
        table(CHECK/'instances.tsv',records)
        eq=put(root,'equality')
        for g in E['gears']:
            put(eq,'joint',name='mesh_'+g['joint2'],joint1=g['joint1'],joint2=g['joint2'],polycoef=[0,g['ratio'],0,0,0])
        for loop in E['loops']:
            a=loop['body1'];b=loop['body2']
            put(eq,'connect',name='closure_'+a,body1=a,body2=b,anchor=eye_pt(loop['point'])-positions[a])
        act=put(root,'actuator')
        dest={g['joint2']:g['joint1'] for g in E['gears']}
        dest.update({l['body1']:l['body1']+'_crank' for l in E['loops']})
        actmap={}
        for k,j in J.items():
            if j['role']=='input':
                motor=dest.get(k,k)
                put(act,'motor',name='drive_'+k,joint=motor)
                actmap[k]=motor
        assert len(set(actmap.values()))==46
        order=[e.get('name') for e in world.iter('joint')]
        table(CHECK/'joints.tsv',[dict(qpos=i,name=k,parent=J[k]['parent'],role=J[k]['role'],
          axis_world=fmt(J[k]['axis']),anchor_world_m=fmt(J[k]['pos']),motor_joint=actmap.get(k,''),
          limit_rad='0 0.261799387799149' if k=='jaw' else '',sample_deg=J[k]['sample_deg'])
          for i,k in enumerate(order)])
    keys=put(root,'keyframe')
    put(keys,'key',name='home',qpos=np.zeros(1 if cad else len(J)))
    if not cad:put(keys,'key',name='inspection',qpos=np.deg2rad([J[k]['sample_deg'] for k in order]))
    et.indent(root,space='  ')
    et.ElementTree(root).write(BASE/(name+'.xml'),encoding='utf-8',xml_declaration=True)
    print(name,len(records),'geoms',len(bodies),'bodies',len(assets),'meshes')
if __name__=='__main__':
    ASSET.mkdir(exist_ok=True)
    assets,kmap=load_assets()
    build(assets,kmap)
    build(assets,kmap,True)

