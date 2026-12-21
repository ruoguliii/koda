"""Minimum latitude of protrusions around the Koda ocular supports."""
import csv
import numpy as np
from sclera_clearance import OUT, pose, inst, fetch, matrix, mesh, band


def main():
    rows = []
    for side, ident in [("A", "p158"), ("B", "p184")]:
        sR, sp = pose(next(x for x in inst if x["Id"] == ident))
        pivot, _ = fetch(side, "Gaze_Yaw")
        sign = 1 if side == "A" else -1
        center = sR @ (pivot - sp)
        for label, sgn, ids, angle in [
            ("Upper", 1, ("p062", "p172") if side == "A" else ("p179", "p189"), 30),
            ("Lower", -1, ("p061", "p170") if side == "A" else ("p178", "p187"), 18),
        ]:
            axis = sR @ fetch(side, "Blink_" + label)[1]
            R1 = matrix(axis, np.array([angle]))[0]
            for id in ids:
                k = next(t for t in inst if t["Id"] == id)
                R, p = pose(k)
                Q = (mesh(id) @ R + p - pivot) @ sR.T @ R1.T + center
                for ann, (lo, hi) in [("sclera", (99.1, 99.6))]:
                    for margin in (0.0, 0.3):
                        X = band(Q, lo - margin, hi + margin, eps=0.35)
                        if not len(X):
                            continue
                        beta = np.degrees(np.arctan2(sgn * X[:, 2], -X[:, 1]))
                        at = X[np.argmin(beta)]
                        groups = [None, -26, 0, 26]
                        mins = []
                        for x in groups:
                            i = (
                                np.abs(X[:, 0] * sign - x) < 4
                                if x is not None
                                else np.ones(len(X), bool)
                            )
                            mins.append(np.min(beta[i]) if i.any() else np.nan)
                        print(
                            side,
                            label,
                            id,
                            ann,
                            margin,
                            "beta",
                            np.round(mins, 3),
                            "X",
                            np.round(at, 2),
                            flush=True,
                        )
                        rows.append([side, label, id, ann, margin, *mins, *at])
    with (OUT / "sclera_clearance_beta.tsv").open("w", newline="") as f:
        w = csv.writer(f, delimiter="\t")
        w.writerow(
            [
                "eye",
                "lid",
                "part",
                "band",
                "margin_mm",
                "min_beta_deg",
                "beta_at_nasal26",
                "beta_at_center",
                "beta_at_outer26",
                "x",
                "y",
                "z",
            ]
        )
        w.writerows(rows)


if __name__ == "__main__":
    main()
