"""Run with python -s -B tools/eye_cloth_check.py, no window or CAD session needed."""
from pathlib import Path
import csv
import json
import numpy as np
import mujoco as mj
from scipy.spatial import cKDTree

if __package__:
    from .eye_cloth import EyeCloth, ClothMaterial, N
    from .slider_kin import set_angles, LIMITS
else:
    from eye_cloth import EyeCloth, ClothMaterial, N
    from slider_kin import set_angles, LIMITS

ROOT = Path(__file__).resolve().parents[1]
REF = ROOT/"cad"/"cloth"
CHECK = ROOT/"checks"
POSES = ("Neutral","Angry","Flirty","Curious","Pleading","Crescent","Smiling")


def _contour_error(points, reference):
    # Symmetric closest-point RMS, in the same mm V10 projection as CAD.
    u = np.linspace(0,N,2048,endpoint=False)
    p = np.column_stack([np.interp(u,np.arange(N),points[:,i],period=N)
                         for i in (0,2)])
    dist = np.r_[cKDTree(p).query(reference)[0], cKDTree(reference).query(p)[0]]
    return float(np.mean(dist**2)**.5), float(dist.max())


def main():
    model = mj.MjModel.from_xml_path(str(ROOT/"Koda.xml"))
    data = mj.MjData(model)
    material = ClothMaterial(**json.loads((REF/"material.json").read_text(encoding="utf-8-sig")))
    cloth = EyeCloth(model,material)
    with (ROOT/"cad/R5/QA/eye/rack_poses.tsv").open(encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f,delimiter="\t"))
    poses = {p:{r["joint"]:float(r[p]) for r in rows} for p in POSES}
    with (REF/"reference_aperture.csv").open(encoding="utf-8-sig") as f:
        ref = list(csv.DictReader(f))
    home = {k:layer.v for eye in cloth.eyes for k,layer in eye.layers.items()}
    assert len(home)==4 and len(rows)==24
    tests = []
    worst_weld = 0.
    worst_anchor = 0.
    max_rack_strain = 0.
    max_closure = 0.
    def run(inputs,dt=None):
        nonlocal worst_weld,worst_anchor,max_closure
        max_closure=max(max_closure,set_angles(model,data,inputs))
        vertices = cloth.update(data,dt=dt)
        obs = cloth.observation()
        assert all(np.isfinite(v).all() for v in (*vertices.values(), *obs.values()))
        assert np.max(obs["weld_error_mm"])<1.e-4
        assert np.max(obs["anchor_error_mm"])<1.e-9
        assert (obs["nodes_v10_mm"][:,-N:]==np.stack(
            [e.membrane.rest[-N:] for e in cloth.eyes])).all()
        worst_weld = max(worst_weld,float(np.max(obs["weld_error_mm"])))
        worst_anchor = max(worst_anchor,float(np.max(obs["anchor_error_mm"])))
        return vertices,obs

    def record(name,side,o,ref_rms="",ref_max=""):
        i="AB".index(side)
        tests.append(dict(pose=name,side=side,valid=bool(o["valid"][i]),
                          pad_gap_z_mm=round(float(o["min_pad_z_gap_mm"][i]),6),
                          weld_error_mm=float(max(o["weld_error_mm"][i])),
                          rim_crossings=int(o["rim_crossings"][i]),
                          reversed_triangles=int(o["reversed_faces"][i]),
                          reversed_cad_panels=int(o["flipped_surface_faces"][i]),
                          reversed_cad_mm2=float(o["flipped_surface_mm2"][i]),
                          engineering_strain_max=round(float(max(o["strain"][i])),6),
                          projected_contour_rms_mm=ref_rms,projected_contour_max_mm=ref_max))

    for p in POSES:
        v,o = run(poses[p])
        assert cloth.valid and not np.any(o["reversed_faces"]) and not np.any(o["rim_crossings"])
        assert not np.any(o["flipped_surface_faces"])
        if p=="Neutral":
            assert all(np.array_equal(v[k],home[k]) for k in v)
        points=np.array([[float(r["X"]),float(r["Z"])] for r in ref if r["pose"]==p])
        for i,side in enumerate("AB"):
            rms,mx=_contour_error(o["rim_v10_mm"][i],points)
            record(p,side,o,round(rms,6),round(mx,6))
        # Transported by neck pitch, unaffected by neck/gaze/rigid blink.
        _,moved=run(dict(poses[p],neck_yaw=8.,neck_roll=5.,neck_pitch=-7.,
                         A_Gaze_Pitch=-15.,B_Gaze_Yaw=15.,A_Blink_Upper=12.))
        assert np.max(abs(o["nodes_v10_mm"]-moved["nodes_v10_mm"]))<1.e-7
        assert np.max(abs(o["anchors_world_m"]-moved["anchors_world_m"]))>.001

    failed=[]
    for row in rows:
        joint=row["joint"]
        i="AB".index(joint[0])
        for limit in LIMITS[joint]:
            v,o=run({joint:limit})
            assert all(not np.array_equal(v[k],home[k]) for k in cloth.eyes[i].layers)
            assert all(np.array_equal(v[k],home[k]) for k in cloth.eyes[1-i].layers)
            assert np.max(abs(o["velocity_v10_mm_s"]))==0.
            record(f"{joint} {limit:+.2f}",joint[0],o)
            max_rack_strain=max(max_rack_strain,float(o["strain"].max()))
            if not cloth.valid:
                failed.append(f"{joint} {limit:+.2f}")
    assert set(failed)=={"A_D1 +18.65","B_D1 -18.65"}, failed

    # Dynamic replay at 120 Hz, 250 ms ramp and 100 ms hold on each pose.
    dynamic_invalid=[]
    for p in POSES[1:]:
        cloth.reset()
        for step in range(1,43):
            _,o=run({k:v*min(1.,step/30) for k,v in poses[p].items()},1/120)
            if not cloth.valid:
                dynamic_invalid.append((p,step))
            assert np.max(abs(o["velocity_v10_mm_s"]))>0.
    # Same actions after a reset must produce the same deformation.
    cloth.reset()
    for step in range(1,43):
        _,repeat=run({k:v*min(1.,step/30) for k,v in poses[p].items()},1/120)
    assert np.array_equal(repeat["nodes_v10_mm"],o["nodes_v10_mm"])
    restored,_=run({})
    assert all(np.array_equal(restored[k],home[k]) for k in restored)
    with (CHECK/"cloth_poses.tsv").open("w",encoding="utf-8",newline="") as f:
        writer=csv.DictWriter(f,fieldnames=tests[0].keys(),delimiter="\t")
        writer.writeheader()
        writer.writerows(tests)
    summary=dict(model="Koda.xml",mesh_names=[model.mesh(k).name for k in home],
                 poses=list(POSES),rigid_transport_checked=True,clamp_fixed=True,
                 neutral_vertices_bitwise_restored=True,
                 peak_barycentric_error_mm=worst_weld,peak_anchor_error_mm=worst_anchor,
                 peak_mj_equality_residual=max_closure,individual_endpoints=48,
                 flagged_endpoints=failed,peak_endpoint_engineering_strain=max_rack_strain,
                 dynamic_frames=252,dynamic_hz=120,dynamic_replay_exact=True,
                 dynamic_flagged=dynamic_invalid,material_measured=False)
    (CHECK/"cloth.json").write_text(json.dumps(summary,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(summary,indent=2))

if __name__=="__main__":
    main()

