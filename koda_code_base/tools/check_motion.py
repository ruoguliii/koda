r"""Test the Koda MJCF kinematics against measured assembly mates, without SolidWorks.

Run with .venv\Scripts\python.exe tools\check_motion.py from the project root.
Only active joint angles are prescribed. Solve all gear and four-bar passive angles
from the compiled MuJoCo equality constraints starting at the assembled pose.
"""
import csv
import json
from pathlib import Path

import mujoco as mj
import numpy as np
from scipy.spatial.transform import Rotation

ROOT = Path(__file__).resolve().parents[1]
CAD = ROOT / 'cad'
OUT = ROOT / 'checks'
P = np.eye(3)[[2, 0, 1]]
NORM = np.linalg.norm


def load(name):
    return json.loads((CAD / f'{name}.json').read_text(encoding='utf-8-sig'))


def table(name, directory=CAD):
    with (directory / f'{name}.tsv').open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f, delimiter='\t'))


def save(name, records):
    with (OUT / f'motion_{name}.tsv').open('w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, delimiter='\t', fieldnames=list(records[0]))
        w.writeheader()
        w.writerows(records)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def vector(text):
    return np.fromstring(text, sep=',')


def mat4(R, pos):
    result = np.eye(4)
    result[:3, :3] = R
    result[:3, 3] = pos
    return result


def references(offset):
    """Read both concentric mate references, independent of XML anchors."""
    def frame(level, part):
        tr = vector(next(row['Transform'] for row in table(level) if part in row['Name']))
        return P @ tr[:9].reshape(3, 3).T, P @ tr[9:12] + offset

    h6 = frame('top', 'Koda-H6R5-')
    eye_frame = frame('head', 'Eyes')
    refs = {}
    loops = []

    def lines(row, transform, direction):
        R, t = transform
        require(row['Suppressed'] == 'False' and row['Type'] == '1', row['Name'])
        result = []
        for key in ('Params1', 'Params2'):
            v = vector(row[key])
            u = v[3:6] / NORM(v[3:6])
            if u @ direction < 0:
                u = -u
            result.append((R @ v[:3] + t, R @ u))
        return result

    def add(joint, row, transform):
        refs[joint['name']] = dict(parent=joint['parent'], role=joint['role'],
                                   sample=float(joint['sample_deg']), mate=row['Name'],
                                   lines=lines(row, transform, joint['axis']))

    neck = {r['Name']: r for r in table('h6_mates')}
    limits = -vector(neck['Jaw_Travel_0_15deg']['Extra'])[:2][::-1]
    for name, parent, mate, direction, angle in [
        ('neck_yaw', 'torso', 'Yaw_Axis', [0, 0, 1], 9),
        ('neck_roll', 'neck_yaw', 'Roll_Axis', [0, -1, 0], 5),
        ('neck_pitch', 'neck_roll', 'Pitch_Axis', [1, 0, 0], 5),
        ('jaw', 'neck_pitch', 'Jaw_Axis', [1, 0, 0], 12),
    ]:
        add(dict(name=name, parent=parent, role='input', sample_deg=angle,
                 axis=direction), neck[mate], h6)

    leg = load('leg_kin')
    motor = {v['joint']: v['axis_mate'] for v in leg['motor_parts'].values()}
    top = {r['Name']: r for r in table('top_mates')}
    for j in leg['joints']:
        add(j, top[motor[j['name']]], (P, offset))

    eye = load('eye_kin')
    group = eye['groups']
    pairs = {}
    for r in table('eyes_mates'):
        if r['Type'] == '1' and r['Suppressed'] == 'False':
            a, b = group[r['Ref1']], group[r['Ref2']]
            if a != b:
                pairs[frozenset((a, b))] = r
    for j in eye['joints']:
        n = j['name']
        parent = j['parent']
        # Opposed independent eyelids run on concentric sleeves.
        mate_parent = n.replace('Lower', 'Upper') if n.endswith('Blink_Lower') else parent
        r = pairs[frozenset((n, mate_parent))]
        add(dict(j, parent='neck_pitch' if parent == 'head' else parent), r, eye_frame)
    for loop in eye['loops']:
        a, b = loop['body1'], loop['body2']
        row = pairs[frozenset((a, b))]
        for point, _ in lines(row, eye_frame, [1, 0, 0]):
            loops.append((a, b, point))
    trials = {r['joint']: r for r in table('eye_trials', OUT)}
    motors = {r['Name']: P @ vector(r['Transform'])[6:9] for r in table('eyes')}
    for row in table('eye_signs', OUT):
        trial = trials[row['joint']]
        sample = float(row['CAD_cmd_deg'])
        trial.setdefault('measurements', {})[sample] = float(row['CAD_drive_deg'])
        trial['motor_z'] = motors[row['motor']]
        trial['motor_sign'] = float(row['motor_Z_sign'])
    require(len(refs) == 78 and len(trials) == 32 and len(loops) == 8 and
            sum(len(t['measurements']) for t in trials.values()) == 60, 'Missing CAD records')
    return refs, loops, limits, trials, eye['gears']


def constraint_matrix(m, d, columns, mask):
    """Equality rows only. Works with dense and sparse MuJoCo solvers."""
    vec = np.zeros(m.nv)
    out = np.empty(d.nefc)
    J = np.empty((np.count_nonzero(mask), len(columns)))
    for i, col in enumerate(columns):
        vec[col] = 1
        mj.mj_mulJacVec(m, d, out, vec)
        J[:, i] = out[mask]
        vec[col] = 0
    return J


def residual(m, d):
    mj.mj_forward(m, d)
    mask = d.efc_type == int(mj.mjtConstraint.mjCNSTR_EQUALITY)
    require(np.count_nonzero(mask) == 36, 'Expected 24 joint rows and four xyz closures')
    return mask, d.efc_pos[mask]


def solve(m, d, qp, vp):
    for step in range(12):
        mask, err = residual(m, d)
        if abs(err).max() < 1e-11:
            break
        J = constraint_matrix(m, d, vp, mask)
        dq = np.linalg.lstsq(J, -err, rcond=1e-10)[0]
        d.qpos[qp] += dq
    # Refresh at the final state even if the iteration cap was reached.
    mask, err = residual(m, d)
    J = constraint_matrix(m, d, np.arange(m.nv), mask)
    ranks = [int(np.linalg.matrix_rank(M, tol=1e-7)) for M in (J, J[:, vp])]
    return J, float(abs(err).max()), ranks


def pose(d, index):
    return mat4(d.xmat[index].reshape(3, 3), d.xpos[index])


def rotation_error(R):
    return float(np.rad2deg(Rotation.from_matrix(R).magnitude()))


def run(m, refs, loops, limits, trials, gears):
    hinge = int(mj.mjtJoint.mjJNT_HINGE)
    names = {m.joint(i).name for i in range(m.njnt) if m.jnt_type[i] == hinge}
    require(names == set(refs), f'Differing hinges: {sorted(names ^ set(refs))}')
    active, passive = [[n for n in refs if refs[n]['role'] == role] for role in ('input', 'passive')]
    require(len(active) == 46 and len(passive) == 32, 'Input/passive decomposition')
    require(np.count_nonzero(m.eq_type == mj.mjtEq.mjEQ_JOINT) == 24 and
            np.count_nonzero(m.eq_type == mj.mjtEq.mjEQ_CONNECT) == 4 and m.neq == 28,
            'Unexpected constraints')
    ids = {n: m.joint(n).id for n in refs}
    body = {n: int(m.jnt_bodyid[i]) for n, i in ids.items()}
    rev = {b: n for n, b in body.items()}
    q = {n: int(m.jnt_qposadr[i]) for n, i in ids.items()}
    v = {n: int(m.jnt_dofadr[i]) for n, i in ids.items()}
    qp = [q[n] for n in passive]
    vp = [v[n] for n in passive]
    require(m.jnt_limited[ids['jaw']] and
            np.allclose(m.jnt_range[ids['jaw']], limits, rtol=0, atol=1e-8), 'Jaw range')
    d = mj.MjData(m)
    mj.mj_forward(m, d)
    neutral = {n: pose(d, b) for n, b in body.items()}
    axes = []
    axes_by_joint = {n: d.xaxis[i].copy() for n, i in ids.items()}
    for n, j in refs.items():
        k = int(m.body_parentid[body[n]])
        while k and k not in rev:
            k = int(m.body_parentid[k])
        parent = rev.get(k, 'torso')
        require(parent == j['parent'], f'{n} has parent {parent}, expected {j["parent"]}')
        i = ids[n]
        a, p = d.xaxis[i], d.xanchor[i]
        dist = max(NORM(np.cross(p - x, u)) for x, u in j['lines'])
        ang = max(np.arctan2(NORM(np.cross(a, u)), a @ u) for _, u in j['lines'])
        axes.append(dict(joint=n, parent=parent, role=j['role'], mate=j['mate'],
                         axis_offset_mm=1000 * dist, axis_angle_deg=np.rad2deg(ang),
                         anchor_m=' '.join(map(str, p)), axis=' '.join(map(str, a))))
    samples = {n: j['sample'] for n, j in refs.items() if n in active}
    cases = [('neutral', {})] + [(n, {n: samples[n]}) for n in active]
    cases += [('reverse_' + n, {n: -samples[n]}) for n in active if n not in trials and n != 'jaw']
    cases += [('reverse_' + n, {n: angle}) for n, trial in trials.items()
              for angle in trial['measurements'] if angle != samples[n]]
    cases += [('jaw_limit', {'jaw': np.rad2deg(limits[1])}), ('combined', samples)]
    results = []
    drive_checks = []
    for case, inputs in cases:
        mj.mj_resetData(m, d)
        for n, value in inputs.items():
            d.qpos[q[n]] += np.deg2rad(value)
        J, err, ranks = solve(m, d, qp, vp)
        theta = {n: d.qpos[q[n]] - m.qpos0[q[n]] for n in refs}
        response = -np.linalg.lstsq(J[:, vp], J[:, [v[n] for n in active]], rcond=1e-10)[0]
        slope_error = 0.
        for g in gears:
            wanted = np.zeros(len(active))
            wanted[active.index(g['joint2'])] = g['ratio']
            slope_error = max(slope_error, np.max(np.abs(response[passive.index(g['joint1'])] - wanted)))

        # Compare rigid motions to Rodrigues rotations about measured SW axes.
        motion = {'torso': np.eye(4)}
        def predict(n):
            if n not in motion:
                anchor, axis = refs[n]['lines'][0]
                R = Rotation.from_rotvec(axis * theta[n]).as_matrix()
                motion[n] = predict(refs[n]['parent']) @ mat4(R, anchor - R @ anchor)
            return motion[n]

        measured = {}
        pos_error = rot_error = 0.
        for n, b in body.items():
            measured[n] = pose(d, b) @ np.linalg.inv(neutral[n])
            H = predict(n) @ neutral[n]
            pos_error = max(pos_error, NORM(d.xpos[b] - H[:3, 3]))
            rot_error = max(rot_error, rotation_error(d.xmat[b].reshape(3, 3) @ H[:3, :3].T))
        closure = max(NORM((measured[a] - measured[b]) @ np.r_[x, 1]) for a, b, x in loops)
        drive_error = 0.
        for n, trial in trials.items():
            suffix = {'eyelid': '_crank', 'orbit': '_pinion', 'gaze': ''}[trial['kind']]
            expected = trial['measurements'][inputs[n]] if n in inputs else 0.
            actual = np.rad2deg(theta[n + suffix])
            drive_error = max(drive_error, abs(actual - expected))
            if n in inputs and len(inputs) == 1:
                axis = axes_by_joint[n + suffix]
                motor_cos = trial['motor_z'] @ axis
                require(abs(motor_cos - trial['motor_sign']) < 1e-7, f'{n} motor axis dot={motor_cos}')
                drive_checks.append(dict(input=n, drive=n + suffix, sample_deg=inputs[n],
                                         CAD_drive_deg=expected, MJ_drive_deg=actual,
                                         CAD_motor_Z_deg=expected * trial['motor_sign'],
                                         MJ_motor_Z_deg=actual * np.sign(motor_cos),
                                         abs_error_deg=abs(actual - expected)))
        results.append(dict(case=case, inputs_deg=json.dumps(inputs, sort_keys=True),
                            eq_rank=ranks[0], passive_rank=ranks[1], equality_error_SI=err,
                            FK_position_mm=pos_error * 1000, FK_rotation_deg=rot_error,
                            four_bar_gap_mm=closure * 1000, gear_slope_error=slope_error,
                            drive_error_deg=drive_error))
    return axes, results, drive_checks


def main():
    offset = np.asarray(load('frame')['offset_m'])
    if not offset.ndim:
        offset = np.array([0., 0., float(offset)])
    m = mj.MjModel.from_xml_path(str(ROOT / 'Koda.xml'))
    axes, results, drives = run(m, *references(offset))
    OUT.mkdir(exist_ok=True)
    save('axes', axes)
    save('samples', results)
    save('drives', drives)
    tolerances = dict(axis_offset_mm=0.001, axis_angle_deg=0.001, equality_error_SI=1e-7,
                      FK_position_mm=0.001, FK_rotation_deg=0.001, four_bar_gap_mm=0.001,
                      gear_slope_error=1e-6, drive_error_deg=0.001)
    maxima = {k: float(max(row[k] for row in axes + results if k in row)) for k in tolerances}
    failures = [row.get('joint', row.get('case')) for row in axes + results
                if any(not row[k] <= tol for k, tol in tolerances.items() if k in row)
                or row.get('eq_rank', 32) != 32 or row.get('passive_rank', 32) != 32]
    report = dict(passed=not failures, failures=failures, measured_hinges=len(axes),
                  cases=len(results), eye_drives=len(set(d["input"] for d in drives)),
                  signed_eye_samples=len(drives),
                  equality_ranks=sorted(set(row['eq_rank'] for row in results)),
                  passive_ranks=sorted(set(row['passive_rank'] for row in results)),
                  independent_hinges=sorted(set(len(axes)-row['eq_rank'] for row in results)),
                  maxima=maxima, tolerances=tolerances,
                  scope='Prescribed input kinematics at sample poses. No dynamics, contact or travel certification.')
    text = json.dumps(report, indent=2)
    (OUT / 'motion.json').write_text(text + '\n', encoding='utf-8')
    print(text)
    require(not failures, f'Motion errors in {failures}')


if __name__ == '__main__':
    main()

