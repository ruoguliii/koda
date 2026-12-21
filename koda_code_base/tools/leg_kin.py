"""Reconstruct the ten leg pivots and audit the SOLIDWORKS H6-Assembly neutral pose.

Run with Python and NumPy, from any directory. Source files are the unmodified
top-level captures in cad/. Coordinates stay in SolidWorks world space, metres.
"""
import numpy as np, csv, json
from pathlib import Path
from collections import defaultdict

def read(root,s):
    with (root/'cad'/f'{s}.tsv').open(encoding='utf-8-sig') as f:
        return list(csv.DictReader(f,delimiter='\t'))

def v(t): return np.fromstring(t,sep=',')
def skew(p):
    x,y,z=p
    return np.array([[0,-z,y],[z,0,-x],[-y,x,0.]])
def rank(mat):
    return int(np.linalg.matrix_rank(mat,tol=1e-8))
def unit(p): return p/np.linalg.norm(p)

def mate_rows(record,cols):
    # Twist at the SW origin. Translation is m/s and rotation is rad/s.
    r1,r2=record['Ref1'],record['Ref2']
    k=int(record['Type'])
    p,n,m=v(record['Params1'])[:3],v(record['Params1'])[3:6],v(record['Params2'])[3:6]
    n,m=unit(n),unit(m)
    D=np.zeros((6,len(cols)*6))
    for side,sign in ((r1,1),(r2,-1)):
        if side in cols: D[:,6*cols[side]:6*cols[side]+6]=sign*np.eye(6)
    W=D[3:]
    V=D[:3]-skew(p)@W
    if k==6:
        return (np.cross(n,m)@W).reshape(1,-1)
    a=skew(n)@W
    if k==3: return a
    if k==0: return np.vstack((a,n@V))
    if k==1:
        if record['LockRotation']=='True': a=W
        return np.vstack((a,skew(n)@V))
    raise ValueError(record)

def group_mates(data):
    parts={r['Name']:r for r in read(data,'top') if r['Suppression']!='0' and r['Visible']=='1' and r['Path'].upper().endswith('.SLDPRT')}
    cols={name:i for i,name in enumerate(parts)}
    pose=[]
    join=[]
    orphan=[]
    neck=[]
    for r in read(data,'top_mates'):
        if r['Suppressed']=='True': continue
        assert r['Error']=='0',r
        if any(r[f'Ref{i}'].startswith('Koda-H6R5-') for i in [1,2]):
            neck.append(r); continue
        if any(r[f'Ref{i}'] not in cols and r[f'RefType{i}']!='4' for i in [1,2]):
            orphan.append(r); continue
        if r['Type'] in ('3','6') and not any(r[f'Ref{i}'].startswith('AK') for i in [1,2]):
            pose.append(r)
        else: join.append(r)
    return parts,cols,join,pose,orphan,neck

def get_ranks(cols,join,pose):
    A=np.vstack([mate_rows(row,cols) for row in join])
    B=np.vstack([mate_rows(row,cols) for row in pose])
    return A,B


def angular_abs(n,m):return np.arctan2(np.linalg.norm(np.cross(n,m)),abs(n@m))
def residuals(row,poses):
    geom=[]
    for side in ['1','2']:
        r=row['Ref'+side]
        R,t=poses.get(r,(np.eye(3),np.zeros(3)))
        p=v(row['Params'+side])
        geom.append((R@p[:3]+t,R@unit(p[3:6])))
    (p,n),(q,m)=geom
    k=int(row['Type'])
    mm=0.0
    if k==0: mm=abs(n@(q-p))*1000
    elif k==1: mm=np.linalg.norm(np.cross(n,q-p))*1000
    angle=angular_abs(n,m)
    if k==6:
        target=v(row['Extra'])[2]
        angle=abs(angle-np.arctan2(abs(np.sin(target)),abs(np.cos(target))))
    return mm,np.rad2deg(angle)

def finite_tests(groups,joints,join,pose):
    """Check both finite signs of every individual joint, then both chains at once."""
    tests=[]
    def evaluate(label,qs,rows):
        G={'torso':(np.eye(3),np.zeros(3))}
        for j,q in zip(joints,qs):
            R,t=G[j['parent']]
            K=skew(j['axis'])
            U=np.eye(3)+np.sin(q)*K+(1-np.cos(q))*(K@K)
            G[j['name']]=(R@U,t+R@(np.eye(3)-U)@j['pos'])
        poses={name:G[group] for name,group in groups.items()}
        err=np.array([residuals(row,poses) for row in rows])
        tests.append(dict(pose=label,checked_mates=len(rows),max_position_mm=float(err[:,0].max()),
                          max_angle_deg=float(err[:,1].max())))
    evaluate('CAD',np.zeros(len(joints)),join+pose)
    angles=np.radians([j['sample_deg'] for j in joints])
    for j,q in zip(joints,np.diag(angles)):
        evaluate(j['name']+'+', q,join)
        evaluate(j['name']+'-',-q,join)
    evaluate('alternating',angles*(-1.)**np.arange(len(joints)),join)
    for r in tests: assert r['max_position_mm']<1e-7 and r['max_angle_deg']<1e-7
    return tests


def section(t,x,z):
    """Motor-local y intersections through triangle interiors at a given (x,z), mm."""
    a=t[:,0,::2]
    u=t[:,1,::2]-a
    w=t[:,2,::2]-a
    r=np.array([x,z])-a
    def cross(b,c): return b[:,0]*c[:,1]-b[:,1]*c[:,0]
    den=cross(u,w)
    ok=np.abs(den)>1e-8
    den=np.where(ok,den,1)
    c=cross(r,w)/den
    d=cross(u,r)/den
    i=np.where(ok&(c>1e-8)&(d>1e-8)&(c+d<1-1e-8))[0]
    y=t[i,0,1]+(t[i,1,1]-t[i,0,1])*c[i]+(t[i,2,1]-t[i,0,1])*d[i]
    return np.sort(y)

def flange_checks(root,parts,motors,join):
    # AK70 is a set of sheets. Inspect the output face relative to the link
    # cross section, without asserting a solid interference volume.
    def mesh(key):
        return np.fromfile(root/'cad'/'tess'/(key+'.bin'),'<f4').reshape(-1,3,3).astype(float)*1000
    def tf(n):
        a=v(parts[n]['Transform'])
        return a[:9].reshape(3,3),a[9:12]*1000
    ids={r['Name']:r['Id'] for r in read(root,'instances') if r['Layer']=='top'}
    labels=read(root,'bodies')
    tests=[]
    for motor,f in motors.items():
        if not motor.startswith('AK70'): continue
        r=next(row for row in join if row['Name']==f['seat_mate'])
        link=r['Ref1'] if r['Ref2']==motor else r['Ref2']
        R,T=tf(link)
        U,V=tf(motor)
        plate=(mesh(ids[link])@R+T-V)@U.T
        b=next(row for row in labels if row['Id']==ids[motor] and row['Body'].endswith('[71]'))
        output=mesh(b['Id']+'_'+b['Index'])
        x,z=10.5,1.2
        ys=section(plate,x,z)
        y0=float(section(output,x,z)[0])
        assert len(ys)>=2 and abs(ys[-1]-f['flange_y_mm'])<1e-4
        tests.append(dict(motor=motor,link=link,seat_mate=f['seat_mate'],joint=f['joint'],
                      motor_local_xz_mm=[x,z],link_y_bounds_mm=np.round(ys[-2:],5).tolist(),
                      output_sheet_y_mm=round(y0,5),sheet_depth_into_link_mm=round(float(ys[-1])-y0,5) or 0.0))
    return tests

def build():
    root=Path(__file__).resolve().parent.parent
    parts,cols,join,pose,orphan,neck=group_mates(root)
    A,B=get_ranks(cols,join,pose)
    assert len(parts)==23 and rank(A)==128 and rank(np.vstack((A,B)))==138
    pairs=defaultdict(list)
    for r in join:
        pairs[tuple(sorted([r['Ref1'],r['Ref2']]))].append(r)
    links={p:{p} for p in cols}
    hinges=[]
    pair_log=[]
    for pair,rows in pairs.items():
        a,b=pair
        d=rank(np.vstack([mate_rows(r,cols) for r in rows]))
        assert d in (5,6)
        if d==6 and all(n in cols for n in pair):
            both=links[a] | links[b]
            for n in both: links[n]=both
        if d==5: hinges.append((a,b,rows))
        pair_log.append([a,b,d,' '.join(r['Name'] for r in rows)])
    assert len(hinges)==10
    torso=next(p for p in cols if p.startswith('link5-'))
    groups={p:'torso' for p in links[torso]}
    parents={}
    joints=[]
    motors={}
    stages=('hip_yaw','hip_roll','hip_pitch','knee_pitch','ankle_pitch')
    for left in (True,False):
        side='left' if left else 'right'
        parent='torso'
        for idx,stage in enumerate(stages):
            candidates=[]
            for a,b,rows in hinges:
                if (a in groups)==(b in groups): continue
                u,w=(a,b) if a in groups else (b,a)
                if groups[u]!=parent: continue
                axis_row=next(r for r in rows if r['Type']=='1')
                if (v(axis_row['Params1'])[0]>0)!=left: continue
                candidates.append((u,w,rows,axis_row))
            assert len(candidates)==1, (parent,candidates)
            u,w,rows,arc=candidates[0]
            assert len(rows)==2 and arc['LockRotation']=='False'
            plane=next(r for r in rows if r['Type']=='0')
            p,q=(v(arc['Params'+s]) for s in ('1','2'))
            n=unit(p[3:6])
            assert np.linalg.norm(np.cross(p[:3]-q[:3],n))<1e-8
            assert np.linalg.norm(np.cross(q[3:6],n))<1e-8
            # Orthogonal projection of the hinge line onto the actual mated face.
            face=v(plane['Params1'])
            assert abs(abs(np.dot(n,face[3:6]))-1)<1e-8
            origin=p[:3]+n*(n@(face[:3]-p[:3]))
            # Both sides use the same positive axis, independent of motor wiring.
            positive=np.eye(3)[(1,2,0,0,0)[idx]]
            if n@positive<0: n=-n
            assert n@positive>0.999999
            name=side+'_'+stage
            for member in links[w]: groups[member]=name
            parents[name]=parent
            motor=next(z for z in (u,w) if z.startswith('AK'))
            t=v(parts[motor]['Transform'])
            local_axis=t[3:6]
            out=parent if motor==w else name
            case=groups[motor]
            assert (case==name)==(stage=='ankle_pitch')
            assert np.linalg.norm(np.cross(origin-t[9:12],n))<1e-8
            drive=(1 if case==parent else -1)*np.sign(n@local_axis)
            motors[motor]=dict(joint=name,stator=case,output=out,
                                flange_y_mm=round(1000*(origin-t[9:12])@local_axis,7),
                                motor_y_per_q=int(drive),
                                axis_mate=arc['Name'],seat_mate=plane['Name'])
            joints.append(dict(name=name,parent=parent,pos=origin.tolist(),axis=n.tolist(),
                               role='input',sample_deg=5.0))
            parent=name
    assert len(groups)==len(cols)
    # At the CAD pose, a joint column acts only on its child and descendants.
    S=np.zeros((len(cols)*6,len(joints)))
    for c,j in enumerate(joints):
        axis=np.array(j['axis']); pivot=np.array(j['pos'])
        for p,i in cols.items():
            g=groups[p]
            while g!='torso':
                if g==j['name']:
                    S[6*i:6*i+6,c]=np.r_[np.cross(pivot,axis),axis]
                    break
                g=parents[g]
    assert rank(S)==10 and np.max(np.abs(A@S))<1e-8
    # Reduce the independent rows of each pose mate on the hinge subspace.
    angular=[]
    basis=np.empty((0,len(joints)))
    for r in pose:
        jac=mate_rows(r,cols)@S
        # Each parallel mate may contribute several rows, some implied by
        # previous mates. Retain its independent equation in source order.
        inc=rank(np.vstack((basis,jac)))-rank(basis)
        assert inc==1
        row=max((row for row in jac if rank(np.vstack((basis,row)))>rank(basis)),key=np.linalg.norm)
        basis=np.vstack((basis,row))
        row=row/row[np.argmax(abs(row))]
        assert np.max(abs(row-np.rint(row)))<1e-8
        angular.append(dict(mate=r['Name'],first=r['Ref1'],second=r['Ref2'],
            value_deg=round(np.rad2deg(v(r['Extra'])[2]),7) if r['Type']=='6' else None,
            delta_coefficients={j['name']:int(round(x)) for j,x in zip(joints,row) if abs(x)>1e-8}))
    M=np.array([[r['delta_coefficients'].get(j['name'],0) for j in joints] for r in angular])
    assert rank(M)==10
    data=dict(groups=dict(sorted(groups.items())),joints=joints,motor_parts=motors,
              pose_constraints=angular,pose_lock_joints=[j['name']for j in joints])
    proof=dict(parts=len(parts),twist_variables=6*len(parts),mount_mates=len(join),
               pose_mates=len(pose),rank_mounts_only=rank(A),rank_with_pose=rank(np.vstack([A,B])),
               nonzero_min_singular=float(np.linalg.svd(np.vstack([A,B]),compute_uv=False)[-1]),
               max_twist_residual=float(np.abs(A@S).max()),hinge_twist_rank=rank(S),
               pose_constraint_rank_on_hinges=rank(B@S),reduced_pose_rank=rank(M),
               unassigned_root_face_mates=[r['Name'] for r in orphan],
               neck_attachment=[r['Name'] for r in neck])
    write=lambda path,obj:(root/path).write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    write('checks/leg_finite.json',finite_tests(groups,joints,join,pose))
    write('cad/leg_kin.json',data)
    write('checks/leg_rank.json',proof)
    if (root/'cad/tess').is_dir():
        write('checks/leg_flanges.json',flange_checks(root,parts,motors,join))
    with (root/'checks/leg_pairs.tsv').open('w',encoding='utf-8-sig',newline='') as f:
        wr=csv.writer(f,delimiter='\t')
        wr.writerow(['first','second','constraint_rank','source_mates'])
        wr.writerows(pair_log)
    print(json.dumps(proof,ensure_ascii=False))

if __name__=='__main__':
    build()

