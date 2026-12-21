"""Expression detail and final shot. Capture the Inspector's actual saved presets and resolve their eye controls."""
from rig import HERE, json
from pose_library import PoseLibrary, DEFAULT_PATH, eye_pose
import hashlib

SNAPSHOT=HERE/'inspector_poses.json'
SOURCES={'Angry':'生气', 'Curious':'好奇', 'Playful':'俏皮'}

def capture():
    if not DEFAULT_PATH.is_file():
        raise FileNotFoundError(DEFAULT_PATH)
    library=PoseLibrary()
    poses={en:eye_pose(library.expressions[name]) for en,name in SOURCES.items()}
    record={'source':'user/poses.json','source_sha256':hashlib.sha256(DEFAULT_PATH.read_bytes()).hexdigest(),
            'saved_poses_deg':poses,
            'film_inward_yaw_cap_deg':{'Angry':5.85,'Curious':2.80}}
    # A separate 32-axis pose for the final title. It must not take part
    # in the three-preset comparison, its weights or its gaze limits.
    record['closing_pleading_deg']=eye_pose(library.expressions['恳求'])
    SNAPSHOT.write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf8')

def closing_pose():
    return json.loads(SNAPSHOT.read_text(encoding='utf8'))['closing_pleading_deg']

def load_clip():
    src=json.loads(SNAPSHOT.read_text(encoding='utf8'))
    poses=src['saved_poses_deg']
    for name,cap in src['film_inward_yaw_cap_deg'].items():
        pose=poses[name]
        pose['A_Gaze_Yaw']=max(-cap,pose['A_Gaze_Yaw'])
        pose['B_Gaze_Yaw']=min(cap,pose['B_Gaze_Yaw'])
    return poses

if __name__=='__main__':
    capture()
