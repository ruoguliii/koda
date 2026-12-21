"""Audit the XM335 output flange clocking in the assembled SW pose.

Run after eye_kin.py. All measurements here use the current CAD tessellation.
A correction turns ONLY the specified rotor submesh about the local Z line
through (0,0,0), not the case, external fasteners, driven part or joint.
For a centred STL, world position is t_case + R_case @ Rz @ stl_center.
"""
from pathlib import Path
from functools import lru_cache
import csv
import re

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

BASE = Path(__file__).resolve().parents[1]
CAD, CHECK = BASE/"cad", BASE/"checks"
# Geometric noise cutoff in mm, not a dimensional tolerance for manufacture.
NOISE = 0.001


def rows(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f,delimiter="\t"))


def frame(row):
    a = np.fromstring(row["Transform"],sep=",")
    R = a[:9].reshape(3,3).T
    assert abs(a[12]-1)<1e-8 and np.linalg.det(R)>.999999
    return R,1000*a[9:12]


@lru_cache(None)
def mesh(key):
    return np.fromfile(CAD/"tess"/f"{key}.bin",dtype="<f4").reshape(-1,3).astype(float)*1000


def in_case(row, case):
    R,t = frame(row)
    A,b = frame(case)
    return (mesh(row["Id"])@R.T+(t-b))@A


def circle_xy(pts):
    # Least-squares fit x*x+y*y = 2*a*x + 2*b*y + c.
    A = np.column_stack((2*pts,np.ones(len(pts))))
    x,y,c = np.linalg.lstsq(A,(pts**2).sum(1),rcond=None)[0]
    center = np.array([x,y])
    radius = np.sqrt(max(0,c+x*x+y*y))
    error = np.abs(np.linalg.norm(pts-center,axis=1)-radius).max()
    return center,radius,error


def holes(pts,z):
    """Extract R6 bolt-circle holes from closed boundary loops of the mating plane."""
    tri = pts.reshape(-1,3,3)
    on = np.abs(tri[:,:,2]-z) < NOISE
    # One edge in the plane, one vertex off the plane. Excludes triangulation
    # edges inside the planar face itself.
    hit = on.sum(1)==2
    if not hit.any():
        return np.empty((0,2)),None
    edge_pts = tri[hit][on[hit]][:,:2]
    unique,ix = np.unique(np.round(edge_pts,6),axis=0,return_inverse=True)
    ix = ix.ravel()
    graph = coo_matrix((np.ones(len(ix)//2),(ix[::2],ix[1::2])),shape=(len(unique),)*2)
    count,labels = connected_components(graph,directed=False)
    result,rs = [],[]
    for j in range(count):
        boundary = unique[labels==j]
        if len(boundary)<6:
            continue
        xy,r,e = circle_xy(boundary)
        if abs(np.linalg.norm(xy)-6)<.01 and .95<r<1.2 and e<.001:
            result.append(xy)
            rs.append(r)
    return np.array(result).reshape(-1,2),float(np.mean(rs)*2) if rs else None


def screw_centers(case, z, candidates):
    """Inspect external fastener shafts crossing this plane, independently of arm holes."""
    R,t = frame(case)
    names,coords = [],[]
    for row,center in candidates:
        pos = (center-t)@R
        if np.linalg.norm(pos[:2])>15 or abs(pos[2]-z)>15:
            continue
        pts = in_case(row, case)
        if not pts[:,2].min()<z-NOISE<z+NOISE<pts[:,2].max():
            continue
        # Cross the fastener mesh at the motor face and fit shaft center.
        tri = pts.reshape(-1,3,3)
        a = tri.reshape(-1,3)
        b = np.roll(tri,1,axis=1).reshape(-1,3)
        cut = (a[:,2]-z)*(b[:,2]-z)<0
        a,b = a[cut],b[cut]
        if len(a)<12:
            continue
        section = a+(b-a)*((z-a[:,2])/(b[:,2]-a[:,2]))[:,None]
        xy,r,err = circle_xy(section[:,:2])
        if abs(np.linalg.norm(xy)-6)<.5 and .7<r<1.1 and err<.02:
            names.append(row["Name"])
            coords.append(xy)
    return names,np.array(coords).reshape(-1,2)


def phase(source,target):
    """Right-handed Z angle, closest branch modulo the 4-hole pattern."""
    if not len(target):
        return None
    def mean_phase(xy):
        return np.angle(np.mean(np.exp(4j*np.arctan2(xy[:,1],xy[:,0]))))/4
    return (np.degrees(mean_phase(target)-mean_phase(source))+45)%90-45


def worst(source,target,angle=0.):
    if not len(target) or not len(source):
        return None
    c,s = np.cos(np.radians(angle)),np.sin(np.radians(angle))
    rot = np.array([[c,-s],[s,c]])
    delta = target[:,None,:]-(source@rot.T)[None,:,:]
    return np.linalg.norm(delta,axis=2).min(1).max()


def audit():
    inst = [r for r in rows(CAD/"instances.tsv") if r["Layer"] in ("head","eyes","jaw")]
    lookup = {r["Name"]:r for r in inst}
    bodies = rows(CAD/"bodies.tsv")
    screws = [(r,1000*np.fromstring(r["Box"],sep=",").reshape(2,3).mean(0)) for r in inst
              if re.search(r"M[123](?:x|p)",r["Name"],re.I)]
    split = rows(CHECK/"eye_motor_split.tsv")
    assert {r["instance"] for r in split}=={r["Name"] for r in inst if r["Id"] in ("p046","p160")}
    results = []
    for row in sorted(split,key=lambda r:(r["mesh"],int(r["instance"].split("-")[-1]))):
        case = lookup[row["instance"]]
        key = case["Id"]
        drive = lookup[row["drive_member"]]
        driven_pts = in_case(drive,case)
        for piece,z,label in [("out",7.5,"HORN_DUMMY"),("idler",-18.5,"IDLER_DUMMY")]:
            index, = [b["Index"] for b in bodies if b["Id"]==key and b["Type"]=="0" and label in b["Body"]]
            disk,disk_dia = holes(mesh(key+"_"+index), z)
            assert len(disk)==4 and abs(disk_dia-2)<NOISE
            source_center,pcd_half,_ = circle_xy(disk)
            assert np.linalg.norm(source_center)<NOISE and abs(pcd_half-6)<NOISE
            arm,arm_dia = holes(driven_pts,z)
            names,fast = screw_centers(case,z,screws)
            assert (index in row["output_indices"].split(","))==bool(len(arm)), row["instance"]
            assert not len(fast) or len(arm),row["instance"]
            arm_angle = phase(disk,arm)
            screw_angle = phase(disk,fast)
            before = worst(disk,arm)
            conflict = worst(arm,fast)
            if conflict is not None and conflict>NOISE:
                action,angle = "review_arm_vs_fasteners",0.
            elif not len(arm):
                action,angle = "idle_rear",0.
            elif before < NOISE:
                action,angle = "keep",0.
            else:
                action,angle = "clock_rotor",arm_angle
            results.append(dict(instance=row["instance"],piece=piece,apply_deg=angle,action=action,
                                mesh=key,solid_index=index,axis_local="0 0 1",origin_local_mm="0 0 0",
                                plane_z_mm=z,measured_bolt_circle_mm=2*pcd_half,
                                disk_hole_dia_mm=disk_dia,arm=row["drive_member"] if len(arm) else "",
                                arm_holes=len(arm),arm_hole_dia_mm=arm_dia,arm_phase_deg=arm_angle,
                                arm_offset_before_mm=before,arm_offset_after_mm=worst(disk,arm,angle),
                                external_screws=len(fast),screw_names="|".join(names),screw_phase_deg=screw_angle,
                                screw_offset_before_mm=worst(disk,fast),screw_offset_after_mm=worst(disk,fast,angle),
                                arm_to_screw_offset_mm=conflict))
    return results


if __name__=="__main__":
    out = audit()
    assert len(out)==66 and sum(r["external_screws"] for r in out)==56
    assert sum(r["action"]=="clock_rotor" for r in out)==10
    assert all((r["arm_offset_after_mm"] or 0)<NOISE for r in out)
    assert all((r["screw_offset_after_mm"] or 0)<NOISE for r in out)
    with (CHECK/"servo_phase.tsv").open("w",encoding="utf-8",newline="") as f:
        w = csv.DictWriter(f,fieldnames=list(out[0]),delimiter="\t",lineterminator="\n")
        w.writeheader()
        for r in out:
            w.writerow({k:f"{v:.10f}" if isinstance(v,(float,np.floating)) else v for k,v in r.items()})
    print("Checked",len(out),"flanges,",sum(r["external_screws"] for r in out),"external screws.")
    for k in ("arm_offset_before_mm","arm_offset_after_mm","screw_offset_after_mm","arm_to_screw_offset_mm"):
        print(k,max(r[k] or 0 for r in out))

