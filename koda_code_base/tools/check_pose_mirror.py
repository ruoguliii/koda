"""Check mirror signs in the actual MuJoCo assembly and verify both drag directions."""
import csv
from pathlib import Path

import mujoco as mj
import numpy as np

if __package__:
    from .pose_mirror import PAIRS, linked_angles
    from .slider_kin import INPUT, LIMITS, set_angles
else:
    from pose_mirror import PAIRS, linked_angles
    from slider_kin import INPUT, LIMITS, set_angles

ROOT = Path(__file__).resolve().parents[1]


def run():
    m = mj.MjModel.from_xml_path(str(ROOT / "Koda.xml"))
    d = mj.MjData(m)
    set_angles(m, d, {})
    axes = {key: d.xaxis[m.joint(key).id].copy() for key in INPUT}
    central = {"neck_yaw", "neck_roll", "neck_pitch", "jaw"}
    assert len(PAIRS) == 42 and set(PAIRS) == set(INPUT) - central
    for key in INPUT:
        value = LIMITS[key][1]
        assert linked_angles(key, value, "off") == {key: value}
        if key in central:
            for mode in ("mirror", "anti"):
                assert linked_angles(key, value, mode) == {key: value}

    count, worst = 0, 0.0
    for key, (peer, sign) in PAIRS.items():
        assert PAIRS[peer] == (key, sign)
        assert (axes[key] * [-1, 1, -1]) @ axes[peer] * sign > 0.99999, key
        lo, hi = LIMITS[key]
        assert sorted([sign * lo, sign * hi]) == list(LIMITS[peer])
        for mode in ("mirror", "anti"):
            for value in {lo, 0., hi, lo * .31, hi * .73}:
                pose = linked_angles(key, value, mode)
                assert set(pose) == {key, peer} and pose[key] == value
                other = pose[peer]
                assert LIMITS[peer][0] <= other <= LIMITS[peer][1]
                assert abs(linked_angles(peer, other, mode)[key] - value) < 1.e-10
                if mode == "mirror":
                    assert other == sign * value
                elif lo == 0:
                    assert abs(value + other - hi) < 1.e-10
                else:
                    assert abs(sign * other - (hi * value / lo if value < 0 else lo * value / hi)) < 1.e-10
                worst = max(worst, set_angles(m, d, pose))
                count += 1
    assert worst < 1.e-8
    with (ROOT / "cad/R5/QA/eye/rack_poses.tsv").open(encoding="utf-8-sig") as f:
        presets = {row["joint"]: row for row in csv.DictReader(f, delimiter="\t")}
    for key, row in presets.items():
        other = ("B" if key[0] == "A" else "A") + key[1:]
        for name in ("Neutral", "Angry", "Flirty", "Curious", "Pleading", "Crescent", "Smiling"):
            assert linked_angles(key, float(row[name]), "mirror")[other] == float(presets[other][name])
    print(f"PASS 21 pairs, 7 presets, {count} poses, peak residual {worst:.3g}")


if __name__ == "__main__":
    run()
