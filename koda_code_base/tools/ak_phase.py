"""Audit the output patterns of 13 AK motors against their receiving plates.

Only read exported SolidWorks tessellations and poses. correction_deg is a
right-handed rotation of the output geometry around its own motor's local
+Y at (0, 0, 0) *before* the CAD part placement. It is not a qpos offset.
Distances are in mm. No CAD files or meshes are altered.
"""
import csv
import json
from collections import defaultdict
from pathlib import Path

import numpy as np

BASE = Path(__file__).resolve().parents[1]
CAD = BASE / 'cad'


def rows(key):
    with (CAD / (key + '.tsv')).open(encoding='utf-8-sig') as f:
        return list(csv.DictReader(f, delimiter='\t'))


def mesh(key):
    return np.fromfile(CAD / 'tess' / (key + '.bin'), '<f4').reshape(-1, 3, 3).astype(float) * 1000


def pose(row):
    t = np.fromstring(row['Transform'], sep=',')
    return t[:9].reshape(3, 3), 1000*t[9:12]


def local(part, motor):
    a, t = pose(part)
    b, u = pose(motor)
    return (mesh(part['Id']) @ a + t - u) @ b.T


def loops(t, y):
    # Intersect the plate just beyond its bearing plane and group connected sections.
    up = t[..., 1] > y
    p = t[up.any(1) & ~up.all(1)]
    q = p[:, [1, 2, 0]]
    crossing = (p[..., 1] > y) != (q[..., 1] > y)
    a, b = p[crossing], q[crossing]
    w = (y - a[:, 1]) / (b[:, 1] - a[:, 1])
    edges = (a[:, ::2] + (b-a)[:, ::2] * w[:, None]).reshape(-1, 2, 2)
    adj = defaultdict(set)
    for x, z in np.round(edges, 5):
        i, j = tuple(x), tuple(z)
        if i != j:
            adj[i].add(j)
            adj[j].add(i)
    while adj:
        todo = [next(iter(adj))]
        visited = set()
        while todo:
            item = todo.pop()
            if item in adj:
                visited.add(item)
                todo.extend(adj.pop(item))
        if len(visited) >= 12:
            yield np.array(sorted(visited)), p.reshape(-1, 3)[:, ::2]


def circle(points):
    A = np.c_[2*points, np.ones(len(points))]
    x, z, _ = np.linalg.lstsq(A, (points**2).sum(1), rcond=None)[0]
    center = np.array([x, z])
    distances = np.linalg.norm(points - center, axis=1)
    return center, np.median(distances), np.std(distances)


def bores(t, y):
    # A triangular facet can cut a chord below the true radius. Refine each
    # connected loop using original cylindrical vertices, rejecting chord points.
    for section, verts in loops(t, y):
        p, r, spread = circle(section)
        if not (10.9 < np.linalg.norm(p) < 14.2 and 1.1 < r < 3.1 and spread < 0.03):
            continue
        points = np.unique(verts[np.abs(np.linalg.norm(verts-p, axis=1) - r) < 0.03], axis=0)
        if len(points) < 12:
            continue
        p, r, spread = circle(points)
        for tol in (0.003, 0.0008, 0.0002, 0.00005):
            true = points[np.abs(np.linalg.norm(points-p, axis=1) - r) < tol]
            if len(true) < 10:
                break
            p, r, spread = circle(true)
        if spread < 0.00008:
            # A complex point x - iz has positive phase around local +Y.
            yield complex(p[0], -p[1]), r


def pattern(holes, radius, bore):
    return np.array([p for p, r in holes if abs(abs(p)-radius)<0.4 and abs(r-bore)<0.05])


def max_error(src, target, angle=0.):
    # Roll links use four out of six screw holes. Match every used bore once.
    delta = abs(src[:, None] * np.exp(1j*np.radians(angle)) - target)
    ids = delta.argmin(0)
    assert len(set(ids)) == len(target)
    return delta.min(0).max()


def angle_to(src, target, period):
    phases = [np.angle(np.mean((z/abs(z))**(360//period)), deg=True) * period/360 for z in (src, target)]
    delta = phases[1] - phases[0]
    return (delta+period/2) % period - period/2


def pairs():
    leg = json.loads((CAD / 'leg_kin.json').read_text(encoding='utf-8'))
    mates = {r['Name']:r for r in rows('top_mates')}
    for motor, info in leg['motor_parts'].items():
        seat = mates[info['seat_mate']]
        target = seat['Ref1'] if seat['Ref2'] == motor else seat['Ref2']
        yield info['joint'], 'top', motor, 'top', target
    for joint, layer, link, name in (
        ('neck_yaw', 'h6', 'yaw', 'H6N_YawRollSeat_R4-1'),
        ('neck_roll', 'yaw', 'neck', 'H6N_RollPitchSeat_R5-1'),
        ('neck_pitch', 'neck', 'head', 'H6N_PitchYoke_R4-1'),
    ):
        yield joint, layer, 'AK45-36 V3.0 KV80-1', link, name


def audit():
    flange70 = list(bores(mesh('p001_25'), -8.4))
    flange45 = list(bores(mesh('p000_6'), 34.5))
    threads70 = pattern(flange70, 12.5, 1.25)
    threads45 = pattern(flange45, 13.5, 1.25)
    # AK70 also has three Ø3 holes, with no dowels in this assembly.
    assert len(pattern(flange70, 12.5, 1.5)) == 3
    pins = np.array([next(bores(mesh('p000_' + str(i)), 36.4))[0] for i in (5, 10, 11)])
    assert len(threads45) == len(threads70) == 6
    instances = {(r['Layer'], r['Name']): r for r in rows('instances') if r['Layer'] != 'eyes'}
    for joint, layer, name, dst, receiver in pairs():
        motor, plate = instances[layer, name], instances[dst, receiver]
        small = motor['Id'] == 'p000'
        neck = layer != 'top'
        src = threads45 if small else threads70
        holes = list(bores(local(plate, motor), 35.5 if small else -10.1))
        screws = pattern(holes, 13.5 if small else 12.5, 1.68 if neck else 2.)
        assert len(screws) == (4 if joint.endswith('hip_roll') else 6)
        clock = angle_to(src, screws, 60)
        holes3 = pattern(holes, 12., 2.08 if neck else 3.) if small else []
        if small:
            assert len(holes3) == 3
            # The three pins disambiguate the two possible 60-degree offsets.
            coarse = angle_to(pins, holes3, 120)
            clock += 60 * round((coarse-clock) / 60)
            assert abs(clock-coarse) < 0.001
        clock = round(float(clock), 6) if abs(clock) > 0.0001 else 0.
        shanks = []
        if neck:
            prefix = 'H6N_M3x10-' if dst == 'yaw' else 'H6N_M3x20-'
            shanks = np.array([next(bores(local(item, motor), 35.5))[0]
                               for (ly,n), item in instances.items() if ly == dst and n.startswith(prefix)])
            assert len(shanks) == 6 and max_error(src, shanks, clock) < 0.0001
        assert max_error(src, screws, clock) < (0.303 if joint.endswith('hip_roll') else 0.0001)
        if small:
            assert max_error(pins, holes3, clock) < 0.0001
        yield dict(joint=joint, layer=layer, motor=name, plate=receiver, axis='local +Y',
                   correction_deg=clock, screw_holes_used=len(screws), output_screw_circle_radius_mm=round(np.mean(abs(src)),6),
                   plate_screw_circle_radius_mm=round(np.mean(abs(screws)),6),
                   screw_hole_max_before_mm=round(max_error(src,screws),6),
                   screw_hole_max_after_mm=round(max_error(src,screws,clock),6),
                   pins=len(holes3), pin_max_before_mm=round(max_error(pins,holes3),6) if small else '',
                   pin_max_after_mm=round(max_error(pins,holes3,clock),6) if small else '',
                   screws_present=len(shanks), screw_to_thread_max_mm=round(max_error(src,shanks,clock),6) if neck else '')


if __name__ == '__main__':
    items = list(audit())
    assert len(items) == 13
    with (BASE / 'checks' / 'ak_phase.tsv').open('w', encoding='utf-8', newline='') as out:
        writer = csv.DictWriter(out, fieldnames=items[0].keys(), delimiter='\t', lineterminator='\n')
        writer.writeheader()
        writer.writerows(items)

