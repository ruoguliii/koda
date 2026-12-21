"""Read the compiled MuJoCo state back after sweeping the Koda inspection sliders."""
import csv
import json
from pathlib import Path
from time import perf_counter

import mujoco as mj
import numpy as np

if __package__:
    from .slider_kin import INPUT, LIMITS, set_angles
else:
    from slider_kin import INPUT, LIMITS, set_angles

ROOT = Path(__file__).resolve().parents[1]


def run():
    m = mj.MjModel.from_xml_path(str(ROOT / "Koda.xml"))
    d = mj.MjData(m)
    slots = np.array([m.jnt_qposadr[m.joint(name).id] for name in INPUT])
    assert len(set(slots)) == len(INPUT) == 46
    calls = 0
    elapsed = 0.
    worst = 0.
    max_readback = 0.

    def pose(values):
        nonlocal calls, elapsed, worst, max_readback
        t = perf_counter()
        residual = set_angles(m, d, values)
        elapsed += perf_counter() - t
        calls += 1
        worst = max(worst, residual)
        command = np.array([values.get(name, 0) for name in INPUT])
        error = float(np.max(np.abs(np.rad2deg(d.qpos[slots]) - command)))
        max_readback = max(max_readback, error)
        assert error < 1.e-9 and residual < 1.e-8
        assert np.isfinite(d.geom_xpos).all() and np.isfinite(d.geom_xmat).all()
        return residual

    pose({})
    assert np.all(d.qpos == m.key("home").qpos)
    geoms = np.asarray(m.geom_bodyid)
    neutral = d.geom_xmat.copy()
    records = {}
    for name in INPUT:
        lo, hi = LIMITS[name]
        own = geoms == m.body(name).id
        assert np.any(own)
        peak, delta = 0., 0.
        previous = None
        count = 301 if "_Blink_" in name else 41
        for t in np.linspace(lo, hi, count):
            peak = max(peak, pose({name: t}))
            # Compare the actual orientation of a visual moving with that link.
            R0 = neutral[own][0].reshape(3, 3)
            R1 = d.geom_xmat[own][0].reshape(3, 3)
            axis = d.xaxis[m.joint(name).id]
            R = R1 @ R0.T
            sine = .5 * np.dot(axis, [R[2,1]-R[1,2], R[0,2]-R[2,0], R[1,0]-R[0,1]])
            measured = np.rad2deg(np.arctan2(sine, .5 * (np.trace(R) - 1)))
            assert abs(measured - t) < 1.e-8, (name, t, measured)
            if previous is not None:
                delta = max(delta, float(np.rad2deg(np.max(np.abs(d.qpos - previous)))))
            previous = d.qpos.copy()
        if "_Blink_" in name:
            assert delta < 1, (name, delta)
        # Direct jump instead of incremental sweep must give the same branch.
        pose({})
        pose({name: hi})
        assert np.max(np.abs(d.qpos - previous)) < 1.e-12
        records[name] = dict(range_deg=[lo, hi], samples=count, residual=peak,
                             maximum_hinge_step_deg=delta)
    pose({n: LIMITS[n][0] for n in INPUT})
    pose({n: LIMITS[n][1] for n in INPUT})
    rng = np.random.default_rng(46)
    for _ in range(100):
        pose({n: rng.uniform(*LIMITS[n]) for n in INPUT})
    with (ROOT / "cad/R5/QA/eye/rack_poses.tsv").open(encoding="utf-8-sig") as f:
        racks = list(csv.DictReader(f, delimiter="\t"))
    for exp in ("Neutral", "Angry", "Flirty", "Curious", "Pleading", "Crescent", "Smiling"):
        pose({row["joint"]: float(row[exp]) for row in racks})
    target = m.key("inspection").qpos
    pose(dict(zip(INPUT, np.rad2deg(target[slots]))))
    key_error = float(np.max(np.abs(d.qpos - target)))
    assert key_error < 1.e-10
    for bad in ({"jaw":-1}, {"A_U1":np.nan}, {"A_U1_pinion":.1}, {"A_Blink_Upper":-1}):
        prev = d.qpos.copy()
        try:
            set_angles(m, d, bad)
        except ValueError:
            assert np.array_equal(prev, d.qpos)
        else:
            raise ValueError(f"Not rejected: {bad}")
    pose({})
    assert not np.any(d.qpos) and not np.any(d.warning.number)
    report = dict(passed=True, mujoco=mj.__version__, measured_inputs=len(records),
                  poses=calls, max_equality_SI=worst, max_input_error_deg=max_readback,
                  max_inspection_key_error_rad=key_error, mixed_random_poses=100,
                  rack_presets=7, mean_set_angles_ms=1000*elapsed/calls,
                  scope="Visual kinematics. Does not test interference or certify travel.")
    print(json.dumps(report, indent=2))
    report["inputs"] = records
    (ROOT / "checks/slider_kin.json").write_text(json.dumps(report, indent=2)+"\n",
                                                encoding="utf8")


if __name__ == "__main__":
    run()

