"""Bilateral linkage for direct edits in Koda's 46-input inspector."""

if __package__:
    from .slider_kin import LIMITS
else:
    from slider_kin import LIMITS


# A rotation axis reflects across the sagittal plane as (-x, y, -z).
# The signs convert that reflected rotation to each peer's CAD convention.
_LEG = {"hip_yaw": -1, "hip_roll": -1, "hip_pitch": 1, "knee_pitch": 1, "ankle_pitch": 1}
_EYE = {"Gaze_Yaw": -1, "Gaze_Pitch": 1, "Blink_Upper": 1, "Blink_Lower": 1,
        **{f"{row}{i}": -1 for row in "UD" for i in range(1, 7)}}
PAIRS = {}
for left, right, axes in (("left_", "right_", _LEG), ("A_", "B_", _EYE)):
    for name, sign in axes.items():
        PAIRS[left + name] = (right + name, sign)
        PAIRS[right + name] = (left + name, sign)


def linked_angles(key: str, value: float, mode: str) -> dict[str, float]:
    """Map one slider edit in degrees. Presets and whole-pose resets bypass this."""
    if mode not in ("off", "mirror", "anti"):
        raise ValueError(f"Unknown linkage mode: {mode}")
    if key not in LIMITS or not LIMITS[key][0] <= value <= LIMITS[key][1]:
        raise ValueError(f"Invalid input angle: {key} = {value}")
    if mode == "off" or key not in PAIRS:
        return {key: value}
    peer, sign = PAIRS[key]
    target = sign * value
    if mode == "anti":
        lo, hi = LIMITS[peer]
        if lo == 0:  # Eyelids only close from zero. Use complementary closure.
            target = hi - target
        elif lo == -hi:
            target = -target
        elif target:  # Racks have unequal positive and negative travel.
            target = lo * (target / hi) if target > 0 else hi * (target / lo)
    return {key: value, peer: target or 0.0}
