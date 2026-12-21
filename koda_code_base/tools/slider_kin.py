"""Forward kinematics for the 46 Koda inspection sliders.

Values are degrees measured from CAD home. Only the jaw has a mechanical
limit in Koda.xml. Other intervals are for visual inspection, not commands
for hardware. Both eyelids use positive displacement towards closure.
"""
from __future__ import annotations

import csv
from functools import lru_cache
import json
import math
from pathlib import Path

import mujoco as mj
import numpy as np

if __package__:
    from .eye_kin import close_blink
else:
    from eye_kin import close_blink

_ROOT = Path(__file__).resolve().parents[1]


def _table(path):
    with (_ROOT / path).open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f, delimiter="\t"))


_ROWS = _table("checks/joints.tsv")
INPUT = [r["name"] for r in _ROWS if r["role"] == "input"]


def _ranges():
    # R5 shell clearance samples and A5D bridge test poses, not hard stops.
    result = {"neck_yaw": (-12, 12), "neck_roll": (-6, 6),
              "neck_pitch": (-8, 8), "jaw": (0, 15)}
    for side in ("left", "right"):
        for joint in ("hip_yaw", "hip_roll", "hip_pitch", "knee_pitch", "ankle_pitch"):
            span = 30 if joint == "knee_pitch" else 20
            result[f"{side}_{joint}"] = (-span, span)
    for side in ("A", "B"):
        result[f"{side}_Gaze_Yaw"] = (-15, 15)
        result[f"{side}_Gaze_Pitch"] = (-15, 15)
        result[f"{side}_Blink_Upper"] = (0, 30)
        result[f"{side}_Blink_Lower"] = (0, 18)
    for row in _table("cad/R5/QA/eye/rack_poses.tsv"):
        angles = [float(row[k]) for k in ("Neutral", "Angry", "Flirty", "Curious",
                                         "Pleading", "Crescent", "Smiling")]
        lo, hi = min(-0.35, *angles), max(0.35, *angles)
        result[row["joint"]] = (math.floor(lo * 100) / 100, math.ceil(hi * 100) / 100)
    if len(INPUT) != 46 or set(result) != set(INPUT):
        raise ValueError("The joint table does not describe the 46 Koda inputs.")
    return {n: result[n] for n in INPUT}


LIMITS = _ranges()


def _linkages():
    eye = json.loads((_ROOT / "cad/eye_kin.json").read_text(encoding="utf-8-sig"))
    joints = {j["name"]: j for j in eye["joints"]}
    loops = {}
    for row in eye["loops"]:
        lid = row["body1"]
        names = (lid, lid + "_crank", row["body2"])
        # Coplanar O, M, P, Q in the neutral eye frame. close_blink selects
        # the circle intersection on the same side of MQ as the neutral P.
        loops[lid] = tuple(np.array(joints[k]["pos"]) for k in names) + (
            np.array(row["point"]), np.array(joints[lid]["axis"]))
    gears = [(g["joint1"], g["joint2"], g["ratio"]) for g in eye["gears"]]
    if len(gears) != 24 or len(loops) != 4:
        raise ValueError("Incomplete eye linkage table.")
    return loops, gears


_LOOPS, _GEARS = _linkages()


@lru_cache(maxsize=4)
def _layout(m):
    if (m.nq, m.nv, m.njnt, m.neq) != (78, 78, 78, 28):
        raise ValueError("The sliders require the articulated Koda.xml.")
    index = {m.joint(i).name: int(m.jnt_qposadr[i]) for i in range(m.njnt)}
    if set(index) != {r["name"] for r in _ROWS}:
        raise ValueError("Joint names disagree with the inspection table.")
    return index


@lru_cache(maxsize=512)
def _blink(lid, degrees):
    # Independent of drag direction and previous state, including large jumps
    # from home where Newton iteration can choose the other assembly branch.
    return close_blink(*_LOOPS[lid], degrees)


def set_angles(m, d, angles: dict) -> float:
    """Apply a complete inspection pose. Missing inputs default to zero.

    Return the peak absolute MuJoCo equality residual (metres or radians).
    Angles are never integrated or sent to torque actuators.
    """
    index = _layout(m)
    q = np.zeros(m.nq)
    for name, raw in angles.items():
        if name not in LIMITS:
            raise ValueError(f"Unknown input: {name}")
        try:
            angle = float(raw)
        except (TypeError, ValueError, OverflowError) as ex:
            raise ValueError(f"Invalid angle: {name}") from ex
        lo, hi = LIMITS[name]
        if not math.isfinite(angle) or not lo - 1e-9 <= angle <= hi + 1e-9:
            raise ValueError(f"{name} outside [{lo}, {hi}] degrees")
        angle = max(lo, min(hi, angle))
        q[index[name]] = math.radians(angle)
        if name in _LOOPS and angle:
            crank, relative = _blink(name, angle)
            q[index[name + "_crank"]] = math.radians(crank)
            q[index[name + "_coupler"]] = math.radians(relative)
    for pinion, rack, ratio in _GEARS:
        q[index[pinion]] = ratio * q[index[rack]]
    if not np.isfinite(q).all():
        raise ValueError("Non-finite linkage solution.")
    # No mj_step: the viewer inspects a prescribed pose, including both
    # ends of the jaw limit. Keep only equality rows in the residual.
    prev = d.qpos.copy()
    d.qpos[:] = q
    d.qvel[:] = 0
    d.ctrl[:] = 0
    mj.mj_forward(m, d)
    mask = d.efc_type == int(mj.mjtConstraint.mjCNSTR_EQUALITY)
    err = float(np.max(np.abs(d.efc_pos[mask]), initial=0.))
    if np.count_nonzero(mask) != 36 or not math.isfinite(err) or err > 1e-8:
        d.qpos[:] = prev
        mj.mj_forward(m, d)
        raise ValueError(f"Invalid linkage closure (residual {err:.3g}).")
    return err

