"""Check every frame of the new eye shot against the pose capture and model guards."""
from scenes import *
from pose_library import RACKS
from expressions import SNAPSHOT
from skin_view import EyeSurface
def verify():
    m,d=load()
    skin=EyeSurface(m)
    src=json.loads(SNAPSHOT.read_text(encoding='utf8'))['saved_poses_deg']
    counts={n:0 for n in src}
    visited=0
    pairs=round(SPAN*60)
    for i in range(pairs):
        assert contour(FRONT+i/60.)==contour(SIDE+i/60.)
    print(pairs,'matched front and side samples')
    for i in range(1397,2169):
        t=i/60.
        v,weights=contour(t)
        err=set_angles(m,d,v)
        if not skin.apply(d) or err>1.e-8:
            raise ValueError((t,err,skin.risks))
        for label,w in zip(src,weights):
            if w!=1: continue
            counts[label]+=1
            assert all(v[k]==src[label][k] for k in RACKS)
            assert all(v[k]==src[label][k] for k in v if not k.endswith('Gaze_Yaw'))
        visited+=1
    print(visited,'samples passed, full pose frames',counts)
    assert min(counts.values())>=28
if __name__=='__main__':verify()
