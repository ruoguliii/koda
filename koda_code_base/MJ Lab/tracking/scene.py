"""Full KODA CAD assembly for kinematic playback. Lengths in metres, angles in radians."""
from pathlib import Path
import random
import sys

import mujoco as mj
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.slider_kin import _blink  # Same four-bar solution as the pose editor.

from policy import JOINTS, FLOOR as RADIUS


class Blink:
    """Sample the editor's Head turn and blink durations and ease 40/20/40."""
    def __init__(self, seed=None):
        self.rng = random.Random(seed)
        self._schedule()

    def _schedule(self):
        self.elapsed = -self.rng.uniform(1.3, 3.5)
        self.duration = self.rng.choice((.23, .19, .31, .33, .19, .26, .27))

    def step(self, dt):
        self.elapsed += dt
        if self.elapsed >= self.duration:
            self._schedule()
        if self.elapsed <= 0:
            return 0.
        t = min(1., min(self.elapsed, self.duration-self.elapsed) / (.4*self.duration))
        return t*t*(3-2*t)


def _ground_feet(m, d):
    # The CAD right hip is 0.5 mm higher. Seat each rigid leg by its sole mesh.
    mj.mj_forward(m, d)
    for side, foot in (("left", "p003_foot"), ("right", "p010_Mirrorfoot")):
        mesh = m.mesh(foot).id
        g, = np.flatnonzero(m.geom_dataid == mesh)
        start = m.mesh_vertadr[mesh]
        vertices = m.mesh_vert[start:start+m.mesh_vertnum[mesh]]
        z = vertices @ d.geom_xmat[g, 6:] + d.geom_xpos[g, 2]
        m.body(side+"_hip_yaw").pos[2] -= z.min()
    mj.mj_setConst(m, d)


class Scene:
    ground_z = 0.

    def __init__(self):
        spec = mj.MjSpec.from_file(str(ROOT / "Koda.xml"))
        spec.worldbody.add_geom(name="ground", type=mj.mjtGeom.mjGEOM_PLANE,
                                size=[0, 0, .12], rgba=[.94, .955, .97, 1])
        spec.add_material(name="blue", rgba=[.13, .50, .985, 1], specular=.5, shininess=.13)
        ball = spec.worldbody.add_body(name="target", mocap=True, pos=[.7, 0, .4])
        ball.add_geom(name="ball", type=mj.mjtGeom.mjGEOM_SPHERE, size=[RADIUS], material="blue")
        light = spec.lights[0]
        light.type = mj.mjtLightType.mjLIGHT_DIRECTIONAL
        light.dir[:] = [-.53, .12, -.84]
        light.diffuse[:] = .19
        light.castshadow = True
        vis = spec.visual
        vis.headlight.ambient[:] = [.64, .64, .65]
        vis.headlight.diffuse[:] = .37
        vis.rgba.haze[:] = [.94, .96, .98, 1]
        vis.map.haze, vis.map.fogstart, vis.map.fogend = .6, 8., 16.
        vis.map.zfar = 25
        vis.map.shadowclip, vis.quality.shadowsize = 1.9, 2048
        vis.quality.numslices, vis.quality.numstacks = 64, 32
        self.model = m = spec.compile()
        self.data = d = mj.MjData(m)
        self.ball_id = m.geom("ball").id
        self.indices = [m.joint(j).qposadr[0] for j in JOINTS]
        _ground_feet(m, d)
        mj.mj_forward(m, d)

    def set_pose(self, angles, target, blink=0.):
        """Prescribe only seven tracking joints plus the two pairs of eyelids."""
        m, d = self.model, self.data
        d.mocap_pos[0] = target
        d.qpos[:] = m.qpos0
        d.qvel[:] = 0.
        d.ctrl[:] = 0.
        d.qpos[self.indices] = angles
        if blink:
            # Retract gaze during closure exactly as in tools/blink_motion.py.
            gaze = self.indices[3:]
            d.qpos[gaze] += blink * (np.deg2rad([0, -7, 0, -7]) - d.qpos[gaze])
            for side in "AB":
                for lid, stroke in (("Upper", 30.), ("Lower", 18.)):
                    joint = f"{side}_Blink_{lid}"
                    degrees = stroke * blink
                    crank, coupler = _blink(joint, degrees)
                    d.joint(joint).qpos[0] = np.deg2rad(degrees)
                    d.joint(joint+"_crank").qpos[0] = np.deg2rad(crank)
                    d.joint(joint+"_coupler").qpos[0] = np.deg2rad(coupler)
        mj.mj_forward(m, d)
