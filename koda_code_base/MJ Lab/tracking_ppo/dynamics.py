"""Seven geared position servos. All public motor constants use output-side SI units."""
from pathlib import Path
import xml.etree.ElementTree as ET

import mujoco as mj
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
HEAD_BODY = "neck_pitch"
EYE_BODIES = ("A_Gaze_Pitch", "B_Gaze_Pitch")
JOINTS = ("neck_yaw", "neck_roll", HEAD_BODY, "A_Gaze_Yaw", EYE_BODIES[0],
          "B_Gaze_Yaw", EYE_BODIES[1])
KP = np.array([310., 300., 370., 5., 5., 5., 5.])
KD = np.array([12., 12., 15., .078, .078, .078, .078])
TORQUE = np.array([8.] * 3 + [.20] * 4)
SPEED = np.full(7, np.deg2rad(150.))  # Reference slew in the policy loop, rad/s.
ARMATURE = np.array([181.9e-7 * 36**2] * 3 + [.00020] * 4)
DAMPING = np.array([.18] * 3 + [.002] * 4)


def _motor_mass(body, geom):
    """Add only the mass missing from the split meshes, centred on the casing."""
    mesh = geom.get("mesh", "")
    if not mesh.endswith("_case"):
        return
    if mesh.startswith("p000_"):
        extra = .349 - .139679318
        r, h = .0275, .0565
        inertia = np.array([(3*r*r+h*h)/12, r*r/2, (3*r*r+h*h)/12])
    elif mesh.startswith(("p046_", "p160_")):
        extra = .027 - .014928842
        dims2 = np.square([.019, .035, .022])
        inertia = (dims2.sum()-dims2)/12
    else:
        return
    lump = ET.SubElement(body, "body", pos=geom.get("pos"), quat=geom.get("quat"))
    ET.SubElement(lump, "inertial", mass=str(extra), pos="0 0 0",
                  diaginertia=" ".join(map(str, extra*inertia)))


def build_model() -> mj.MjModel:
    """Lock non-gaze hinges at home. MuJoCo merges their mass, COM and inertia."""
    xml = ET.fromstring("""<mujoco model="KodaTracking">
      <compiler angle="radian" inertiafromgeom="false" fusestatic="true"/>
      <option timestep="0.001" gravity="0 0 -9.81" integrator="Euler"/>
      <worldbody/><actuator/>
    </mujoco>""")
    torso = ET.parse(ROOT / "Koda.xml").find(".//body[@name='torso']")
    xml.find("worldbody").append(torso)
    for body in list(torso.iter("body")):
        for child in list(body):
            if child.tag == "geom":
                _motor_mass(body, child)
                body.remove(child)
            elif child.tag == "joint":
                name = child.get("name")
                if name not in JOINTS:
                    body.remove(child)
                    continue
                i = JOINTS.index(name)
                child.set("armature", str(ARMATURE[i]))
                child.set("damping", str(DAMPING[i]))
    for i, name in enumerate(JOINTS):
        ET.SubElement(xml.find("actuator"), "position", name="drive_"+name, joint=name,
                      kp=str(KP[i]), kv=str(KD[i]), forcelimited="true",
                      forcerange=f"{-TORQUE[i]} {TORQUE[i]}")
    m = mj.MjModel.from_xml_string(ET.tostring(xml, encoding="unicode"))
    assert (m.nq, m.nv, m.nu, m.nbody, m.neq) == (7, 7, 7, 8, 0)
    assert tuple(m.joint(i).name for i in range(m.njnt)) == JOINTS
    return m
