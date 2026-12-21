"""Build Koda's R5 eye linkages, in the CAD eye assembly frame [m].
Regenerate from the project's neutral CAD / mate / motion audit tables.
Runtime MJCF use does not depend on these source tables.
"""
import argparse
import csv
import json
from pathlib import Path

import numpy as np

BASE = Path(__file__).resolve().parents[1]
PROJECT = BASE / "cad" / "R5"
CAD = BASE / "cad"
CHECKS = BASE / "checks"


def tsv(p):
    with p.open("r", encoding="utf-8-sig", newline="") as src:
        return list(csv.DictReader(src, delimiter="\t"))


def vec(s):
    return np.fromstring(s, sep=",")


def unit(n):
    return n / np.linalg.norm(n)


def rot(x, axis, degrees):
    a = np.deg2rad(degrees)
    return x * np.cos(a) + np.cross(axis, x) * np.sin(a) + axis * np.dot(x, axis) * (1 - np.cos(a))


def angle(x, y, n):
    return np.rad2deg(np.arctan2(np.dot(np.cross(x, y), n), np.dot(x, y)))


def close_blink(O, M, P, Q, n, q):
    """Drive fork by q degrees. Return crank and *relative* coupler angle, degrees."""
    Q1 = O + rot(Q - O, n, q)
    r, l, d = [np.linalg.norm(v) for v in (P-M, Q-P, Q1-M)]
    e = (Q1-M)/d
    a = (r*r - l*l + d*d) / (2*d)
    if a*a > r*r:
        raise ValueError("Position is outside the four-bar closure interval")
    branch = np.sign(np.dot(np.cross(Q-M, P-M), n))
    P1 = M + a*e + branch*np.sqrt(r*r - a*a)*np.cross(n, e)
    crank = angle(P-M, P1-M, n)
    link = angle(Q-P, Q1-P1, n)
    return crank, link-crank



def T(s):
    return vec(s)[:12].reshape(4,3)


def write_table(name, heading, rows):
    CHECKS.mkdir(exist_ok=True)
    with (CHECKS/name).open("w", encoding="utf-8",newline="") as f:
        w = csv.writer(f,delimiter="\t")
        w.writerow(heading.split())
        w.writerows(rows)


def split_motors(inputs, groups):
    """Locate motor outputs from the eye carrier triangles and jaw screw patterns."""
    inst = {r["Name"]:r for r in tsv(CAD/"instances.tsv") if r["Layer"] in ("eyes","head","jaw")}
    bodies = tsv(CAD/"bodies.tsv")
    mapping = []
    for r in inputs + [dict(motor_case="M8_KS_DX_XM335-1", drive_member="H6J_Rocker-1")]:
        case, drive = r["motor_case"], r["drive_member"]
        ident = inst[case]["Id"]
        o = T(inst[case]["Transform"])
        solid = [b for b in bodies if b["Id"]==ident and b["Type"]=="0"]
        def idx(label):
            i, = [b["Index"] for b in solid if label in b["Body"]]
            return i
        horn, screw, idler = [idx(tag) for tag in ("HORN_DUMMY","FHS_M2X6","IDLER_DUMMY")]
        # Transform the current drive member triangles into the motor frame [mm].
        t = T(inst[drive]["Transform"])
        pts = np.fromfile(CAD/"tess"/(inst[drive]["Id"]+".bin"),np.float32).reshape(-1,3)
        local = (pts@t[:3]+(t[3]-o[3])) @ o[:3].T * 1000
        cylinder = local[np.linalg.norm(local[:,:2],axis=1)<=8.1]
        front = np.count_nonzero(np.isclose(cylinder[:,2],7.5,atol=.001))
        rear = np.count_nonzero(np.isclose(cylinder[:,2],-18.5,atol=.001))
        assert front and (bool(rear) == (case not in groups or r["joint"].endswith("_Pitch"))), case
        proof = "drive_vertices_z_7.5_-18.5_mm"
        if case not in groups:
            # Eight M2x6 jaw fasteners land on the two four-hole R6 circles.
            screws = [T(inst["H6J_M2x6-"+str(i)]["Transform"]) for i in range(1,9)]
            local = (np.array([t[3] for t in screws])-o[3]) @ o[:3].T * 1000
            assert np.allclose(np.linalg.norm(local[:,:2],axis=1),6,atol=.001)
            assert np.count_nonzero(np.isclose(local[:,2],11.85,atol=.001))==4
            assert np.count_nonzero(np.isclose(local[:,2],-22.85,atol=.001))==4
        output = ",".join([horn,screw] + ([idler] if rear else []))
        mapping.append([case,ident,groups.get(case,"head"),groups.get(drive,"jaw"),output,drive,proof,front,rear])
    write_table("eye_motor_split.tsv","instance mesh case_group output_group output_indices drive_member evidence front_count rear_count",mapping)



class MeasuredAxes:
    """Read every live cylindrical mate in its native eye frame.

    SW can report the two cylinders a few nanometres apart after solving. Use
    their midline. Place its origin at the QA station, and retain the QA sign.
    The crank, fork, pin P and pin Q of a given lid share a common direction.
    """

    def __init__(self, groups):
        self.concentric, self.gears, self.axes = {}, set(), []
        self.current = {r["Name"]:T(r["Transform"]) for r in tsv(CAD/"eyes.tsv")}
        assert self.current.keys() == groups.keys()
        H, = [T(r["Transform"]) for r in tsv(CAD/"head.tsv") if r["Name"].startswith("Koda-A5D-Eyes")]
        self.motor_z = {k: t[2]@H[:3].T for k,t in self.current.items()}
        active = [r for r in tsv(CAD/"eyes_mates.tsv") if r["Suppressed"]=="False"]
        self.active = active
        assert len(active)==746
        self.audit = []
        for r in active:
            assert r["Error"]=="0" and r["Warning"]=="False", r
            a, b = groups[r["Ref1"]], groups[r["Ref2"]]
            pair = frozenset((a,b))
            if r["Type"] in ("16","6") or r["LockRotation"]=="True":
                assert a == b, r
            if a == b:
                mode = "rigid"
            elif r["Type"]=="1":
                assert pair not in self.concentric
                self.concentric[pair] = r
                mode = "hinge"
            elif r["Type"]=="10":
                self.gears.add(pair)
                mode = "gear"
            else:
                assert r["Type"] in ("0","5")
                mode = "seat_or_distance"
            self.audit.append([r["Name"],r["Type"],r["LockRotation"],r["Ref1"],a,r["Ref2"],b,mode])
        assert len(self.concentric)==68 and len(self.gears)==24

    def fit(self, a, b, ref, n, common=False):
        r = self.concentric.pop(frozenset((a,b)))
        data = [vec(r["Params"+str(i)]) for i in (1,2)]
        ns = [unit(v[3:6])*np.sign(np.dot(v[3:6],n)) for v in data]
        normal = n if common else unit(ns[0]+ns[1])
        assert np.dot(normal,n) > .999999999
        mid = (data[0][:3]+data[1][:3])/2
        p = mid + normal*np.dot(ref-mid,normal)
        shift_mm = np.linalg.norm(p-ref)*1000
        assert shift_mm < .0001, (a,b,shift_mm)
        err = max(np.linalg.norm(np.cross(v[:3]-p,normal))*1000 for v in data)
        turn = max(np.rad2deg(np.arcsin(np.linalg.norm(np.cross(u,normal)))) for u in ns)
        assert err < .00001 and turn < .00001, (a,b,err,turn)
        self.axes.append([a,b,r["Name"],r["Ref1"],r["Ref2"],*p,*normal,shift_mm,err,turn])
        return p, normal

    def done(self):
        assert not self.concentric and not self.gears
        write_table("eye_axes.tsv", "group_a group_b mate ref_a ref_b x_m y_m z_m nx ny nz QA_shift_mm max_SW_radial_mm max_SW_tilt_deg", self.axes)
        write_table("eye_mates.tsv", "mate type lock_rotation instance_a group_a instance_b group_b representation", self.audit)
        print("max residual to live CAD mate lines [mm, deg]",np.max([row[-2:] for row in self.axes],axis=0))

def exercise(assembly, live, racks):
    """Independently transform all 136 moving cylindrical/planar mate pairs.

    Each state uses the same axis/point and relative angles as the exported
    chain. The 24 moving gear mates are checked separately against Head36.
    """
    group = assembly["groups"]
    pairs = []
    for r in live.active:
        a,b = [group[r["Ref"+str(i)]] for i in (1,2)]
        if a==b or r["Type"]=="10":
            continue
        target = vec(r["Extra"])[-1] if r["Type"]=="5" else 0.
        data = [vec(r["Params"+str(i)]) for i in (1,2)]
        pairs.append((a,b,r["Type"],target,data))
    assert len(pairs)==136
    samples = {}
    for q in (0.,1.,-1.):
        # Below neutral the signed gaze and rack samples reverse. The lids
        # use the validated positive test stroke only.
        samples[f"signed_{q:g}"] = {j["name"]:j["sample_deg"]*(max(0.,q) if "_Blink_" in j["name"] else q)
                                   for j in assembly["joints"]}
    for key in ("Angry","Flirty","Curious","Pleading","Crescent","Smiling"):
        pos = {j:float(r[key]) for j,r in racks.items()}
        for r in assembly["gears"]:
            pos[r["joint1"]] = pos[r["joint2"]]*r["ratio"]
        samples["rack_"+key] = pos
    results = []
    for state,angles in samples.items():
        frames={"head":(np.eye(3),np.zeros(3))}
        for j in assembly["joints"]:
            Rp,tp = frames[j["parent"]]
            axis,org = np.array(j["axis"]),np.array(j["pos"])
            R = np.stack([rot(e,axis,angles.get(j["name"],0.)) for e in np.eye(3)],axis=1)
            frames[j["name"]] = (Rp@R,tp+Rp@(org-R@org))
        errs = []
        for a,b,ty,target,data in pairs:
            line = []
            for k,d in zip((a,b),data):
                R,t = frames[k]
                line.append((R@d[:3]+t,R@unit(d[3:6])))
            (p,n),(q,m) = line
            radial = np.linalg.norm(np.cross(p-q,n))*1000 if ty=="1" else 0.
            axial = abs(abs(np.dot(p-q,n))-target)*1000 if ty!="1" else 0.
            tilt = np.rad2deg(np.arcsin(np.linalg.norm(np.cross(n,m))))
            errs.append([radial,axial,tilt])
        peak = np.max(errs,axis=0)
        assert max(peak)<1e-5,(state,peak)
        results.append([state,len(pairs),*peak])
    write_table("eye_pose_checks.tsv","state pairs max_radial_mm max_plane_mm max_tilt_deg",results)
    print("max moving SW mate residual [mm, mm, deg]",np.max([r[-3:] for r in results],axis=0))


def main(project=PROJECT):
    qa = project / "QA" / "eye"
    motion = project / "Motion"
    members = tsv(qa / "members.tsv")
    bearings = tsv(motion / "graph" / "MEye_groups.tsv")
    racks = {r["joint"]: r for r in tsv(qa / "rack_poses.tsv")}
    blinks = {r["joint"]: r for r in tsv(qa / "blink_loops.tsv")}
    refs = {list(r.values())[0]: list(r.values()) for r in tsv(motion / "Head36.tsv")}
    groups, joints, gears, loops = {}, [], [], []
    checks = []
    for r in members:
        name, tag = r["joint"], r["member_group"]
        if tag == "base_candidate":
            group = "head"
        elif tag in ("crank", "coupler", "pinion"):
            group = name + "_" + tag
        elif tag in ("yaw", "pitch", "fork", "rack"):
            group = name
        else:
            raise ValueError(r)
        groups[r["instance"]] = group
    assert len(groups) == len(members) == 557
    assert len(bearings) == 38
    for r in bearings:
        assert groups[r["component"]] == groups[r["parent"]], r

    def add(name, parent, point, axis, role, sample):
        joints.append(dict(name=name, parent=parent, pos=point.tolist(), axis=axis.tolist(),
                           role=role, sample_deg=float(sample)))

    inputs = tsv(qa / "joints.tsv")
    split_motors(inputs, groups)
    live = MeasuredAxes(groups)
    signed = []
    for r in inputs:
        name, kind = r["joint"], r["kind"]
        n, O = unit(vec(r["q_axis_eye"])), vec(r["q_origin_eye_m"])
        parent = groups[r["parent_instance"]]
        assert groups[r["child_instance"]] == name
        assert groups[r["motor_case"]] == parent
        axis_parent = name.replace("_Lower","_Upper") if name.endswith("_Lower") else parent
        O, n = live.fit(axis_parent, name, O, n)
        motor_sign = np.dot(live.motor_z[r["motor_case"]],n)
        assert abs(motor_sign - float(r["motor_Z_vs_drive"])) < 1e-8
        ref = refs[name]
        q = float(ref[5].split("|")[0])
        assert abs(q-float(ref[6].split("|")[0])) < 1e-5
        add(name, parent, O, n, "input", q)
        follower = float(ref[7].split("|")[0])
        closure = 0.
        if kind == "gaze":
            assert parent == (name[0] + "_Gaze_Yaw" if name.endswith("Pitch") else "head")
            predicted = q
        elif kind == "eyelid":
            spec = blinks[name]
            M, P, Q = map(lambda key: vec(spec[key]), ("motor_M_eye_m", "crank_pin_P_eye_m", "fork_pin_Q_eye_m"))
            c = name + "_crank"
            l = name + "_coupler"
            M, _ = live.fit("head", c, M, n, common=True)
            P, _ = live.fit(c, l, P, n, common=True)
            Q, _ = live.fit(name, l, Q, n, common=True)
            M, P, Q = (v-n*np.dot(v-O, n) for v in (M,P,Q))
            assert groups[spec["pin_P"]] == groups[spec["crank"]] == c
            assert groups[spec["pin_Q"]] == groups[spec["fork"]] == name
            assert groups[spec["coupler"]] == l
            predicted, link = close_blink(O, M, P, Q, n, q)
            add(c, "head", M, n, "passive", predicted)
            add(l, c, P, n, "passive", link)
            loops.append(dict(body1=name, body2=l, point=Q.tolist()))
            for t in np.linspace(0., q, 31):
                ca, cb = close_blink(O, M, P, Q, n, t)
                left = O+rot(Q-O,n,t)
                right = M+rot(P-M,n,ca)+rot(Q-P,n,ca+cb)
                closure = max(closure,np.linalg.norm(left-right)*1000)
            assert closure < 1e-8
        elif kind == "orbit":
            pinion = name + "_pinion"
            assert groups[r["drive_member"]] == pinion
            gear = racks[name]
            ratio = int(gear["equivalent_teeth"]) / int(gear["gear_teeth"])
            assert abs(ratio - float(r["drive_angle_per_q"])) < 1e-10
            predicted = ratio*q
            pinion_pos, _ = live.fit("head", pinion, vec(r["drive_origin_eye_m"]), n, common=True)
            live.gears.remove(frozenset((pinion,name)))
            add(pinion, "head", pinion_pos, n, "passive", predicted)
            gears.append(dict(joint1=pinion, joint2=name, ratio=ratio))
        else:
            raise ValueError(kind)
        for cmd, measured, motor in zip(*[[float(v) for v in col.split("|")] for col in ref[5:8]], strict=True):
            predicted_motor = (cmd if kind=="gaze" else cmd*ratio if kind=="orbit"
                               else close_blink(O, M, P, Q, n, cmd)[0])
            err = abs(predicted_motor-motor)
            assert abs(measured-cmd)<1e-6 and err < 2e-4 and predicted_motor*motor>0, (name,cmd,measured,err)
            signed.append([name,r["motor_case"],cmd,measured,motor,predicted_motor,
                           err,round(motor_sign),predicted_motor*round(motor_sign)])
        checks.append([name,kind,q,predicted,follower,abs(predicted-follower),closure])
    assert len(joints) == 64 and len(gears) == 24 and len(loops) == 4
    assert set(groups.values()) == {"head", *(j["name"] for j in joints)}
    live.done()
    write_table("eye_signs.tsv","joint motor CAD_cmd_deg CAD_motion_deg CAD_drive_deg drive_deg delta_deg motor_Z_sign motor_Z_deg",signed)
    assembly = dict(groups=groups,joints=joints,gears=gears,loops=loops)
    exercise(assembly, live, racks)
    CAD.mkdir(exist_ok=True)
    CHECKS.mkdir(exist_ok=True)
    (CAD/"eye_kin.json").write_text(json.dumps(assembly, indent=2, ensure_ascii=False)+"\n",encoding="utf-8")
    with (CHECKS/"eye_trials.tsv").open("w", encoding="utf-8",newline="") as f:
        w = csv.writer(f,delimiter="\t")
        w.writerow(["joint","kind","test_deg","predicted_drive_deg","CAD_drive_deg","abs_error_deg","closure_mm"])
        w.writerows(checks)
    print(len(groups),"parts",len(joints),"eye hinges,",len(gears),"gears,",len(loops),"loops")
    print("peak CAD sample difference [deg]",max(row[-2] for row in checks))
    print("peak closure [mm]",max(row[-1] for row in checks))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, default=PROJECT, help="CAD H6/R5 directory")
    main(parser.parse_args().project)

