"""Original Koda performance studies. Recreate frozen GUI snapshots without touching user/poses.json."""
from pathlib import Path
from tempfile import TemporaryDirectory
import argparse

from pose_library import INPUT, PoseLibrary

ROOT = Path(__file__).resolve().parents[1]
# Angles in degrees for A upper 1..6 and lower 1..6, from nose to temple.
# Rounded after fitting smooth contours to the physical rim (fit_performance_rims.py).
SHAPES = {
    '静': [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0],
    '亮': [-1.11, -0.93, -1.65, -1.73, 1.12, 1.7, 2.66, 2.35, 0.76, -0.78, -2.58, -3.35],
    '圆': [-1.36, -0.4, -0.62, -0.67, 0.45, 1.81, 0.63, 0.55, 0.05, -0.06, -0.59, -0.77],
    '挑': [-4.57, -7.46, 4.65, 0.65, -1.53, -1.31, -0.67, 2.01, -0.88, 0.72, -2.85, -4.78],
    '疑': [0.36, -5.73, 13.82, 15.69, 10.47, 3.27, 4, 8.54, -12.29, 12.61, -7.95, -1.98],
    '瞪': [-6.76, -11.26, 13.3, 9.25, 2.43, -2.89, -2.97, 2.95, -10.48, 12.42, -11.14, -7.5],
    '哼': [-6.9, -11.51, 14.01, 10.32, 3.16, -2.89, -3.12, 3.08, -11.24, 13.1, -11.6, -7.51],
    '忍': [-2.82, -7.76, 12.09, 13.01, 9.74, 3.41, -0.12, 5.41, -12.07, 12.85, -7.09, -0.65],
    '弧': [-7.58, -7.07, 0.67, 0.49, 7.61, 10.31, -3.94, 2.22, -10.88, 11.68, -2.86, 4.13],
    '甜': [-9.32, -12.04, 12.72, 14.12, 16.6, 12.32, -5.54, 0.93, -9.89, 10.5, -1.3, 6.18],
    '暖': [-3.78, -2.78, 0.01, -0.07, 2.99, 5.41, -0.93, 4.37, -11.4, 11.88, -5.13, 1.12],
    '软': [7.12, 0.32, 9.51, 15.92, 14.96, 9.02, 10.66, 11.37, -8.44, 6.91, -2.88, 3.25],
    '困': [-3.87, -8.64, 12.3, 11.63, 6.75, 0.21, -0.72, 2.3, -3.88, 4.86, -5.8, -4.77],
    '倦': [-2.89, -6.22, 7.5, 6.86, 4.45, 0.3, -0.94, 0.58, -1.61, 2.37, -3.25, -3.68],
}


def pose(look, face, lids, jaw, neck):
    """Look right and up. Neck is screen-right yaw and downward pitch.
    A (screen right) and B (screen left) may have different contours and closure.
    """
    q = dict.fromkeys(INPUT, 0.)
    q['neck_yaw'], q['neck_pitch'] = neck
    q['jaw'] = jaw
    if len(face) == 1:
        face *= 2
    if not isinstance(lids, tuple):
        lids = (lids, lids)
    for side, sculpt, w in zip('AB', face, lids, strict=True):
        assert 0 <= w <= 1
        # Follow the built-in blink's clearance path, also for one-sided winks.
        q[f'{side}_Gaze_Yaw'] = look[0]*(1-w)
        q[f'{side}_Gaze_Pitch'] = look[1]*(1-w) - 7*w
        q[f'{side}_Blink_Upper'] = 30*w
        q[f'{side}_Blink_Lower'] = 18*w
        for j, value in enumerate(SHAPES[sculpt]):
            bank = 'U' if j < 6 else 'D'
            q[f'{side}_{bank}{j%6+1}'] = value if side == 'A' else -value
    return {k: round(float(v), 2) for k, v in q.items()}


class Scene:
    def __init__(self, level, title, blinks):
        self.level = level
        self.title = title
        self.events = [dict(start_ms=t, duration_ms=d) for t, d in blinks]
        self.frames = []
        self.time = 0

    def key(self, t, name, look=(0,0), face='静', lids=0, jaw=0, neck=(0,0), hold=0):
        assert t > self.time if self.frames else t == 0
        angles = pose(look, face, lids, jaw, neck)
        self.frames.append(dict(name=name, angles=angles, hold_ms=hold,
                                duration=(t-self.time)/1000 if self.frames else 1.0))
        self.time = t

    def save(self, out):
        assert self.frames[0]['angles'] == self.frames[-1]['angles']
        active = {k for f in self.frames for k, x in f['angles'].items() if x}
        expected = {k for k in INPUT if k.startswith(('A_', 'B_'))}
        if self.level >= 2:
            expected.add('jaw')
        if self.level >= 3:
            expected.update(['neck_yaw', 'neck_pitch'])
        assert active == expected, active ^ expected
        with TemporaryDirectory() as tmp:
            lib = PoseLibrary(Path(tmp)/'clip.json')
            # Save full poses, independent of edits in the user's expression library.
            lib.expressions = {}
            lib.save_frames(self.frames, duration_ms=self.time, blinks=self.events, loop=True, start_ms=0)
            dest = out/(self.title+'.json')
            dest.write_bytes(lib.path.read_bytes())
            loaded = PoseLibrary(dest)
            assert loaded.frames == self.frames and loaded.blinks == self.events and loaded.loop
            print(self.title, self.time/1000, 's', len(loaded.frames), 'keys', len(loaded.blinks), 'blinks')


def call():
    # Eyes only. An offscreen chirp, a second cue on the other side, recognition.
    s = Scene(1, '01_咦，叫我吗', [(290,220), (2190,180), (2530,160), (4510,210), (5650,360), (7340,260)])
    k = s.key
    k(0, '静候', hold=150)
    k(600, '走神', (-3,-3), '倦', .13, hold=150)
    k(930, '闻声', (12,6), '亮', hold=120)
    k(1370, '盯住', (9,3), '亮挑', hold=70)
    k(1780, '是你吗', (7,0), '挑疑', (0,.08), hold=160)
    k(2130, '细看', (4,-1), '挑疑', (0,.14))
    k(2420, '迟疑', (3,0), '倦亮')
    k(2870, '又响了', (8,6), '亮', hold=220)
    k(3320, '看左边', (-11,2), '圆', hold=150)
    k(3790, '真的', (-4,1), '疑挑', (.12,0), hold=100)
    k(4130, '是我呀', (0,7), '亮', hold=130)
    k(4790, '会意', (0,0), '圆')
    k(5210, '忍不住', (1,1), '暖忍', hold=80)
    k(5660, '笑弯眼', (0,0), '甜', hold=360)
    k(6420, '抬眼', (2,4), '弧暖', hold=130)
    k(6990, '看你', (0,2), '暖', hold=170)
    k(7680, '余韵', (0,0), '亮圆')
    k(8400, '静候')
    return s


def tease():
    # Eye and beak call-and-response. Two jaw pulses echo the left wink.
    s = Scene(2, '02_哼，逗你的', [(460,190), (1890,230), (3710,250), (5850,310), (6970,230), (8560,260)])
    k = s.key
    k(0, '正经', hold=150)
    k(380, '察觉', (-7,1), '圆挑', jaw=.5)
    k(940, '挑眉', (-5,0), '疑挑', (.06,0), .4, hold=200)
    k(1490, '不许笑', (0,0), '瞪', jaw=2.5, hold=130)
    k(1830, '哼', (1,-1), '哼', jaw=9.8)
    k(2270, '不理你', (-10,0), '瞪', .06, .3, hold=290)
    k(2780, '偷看', (9,0), '瞪疑', (.05,0), .4, hold=200)
    k(3310, '被发现', (7,0), '疑亮', jaw=3.3, hold=190)
    k(3940, '憋笑', (3,0), '忍暖', jaw=.3)
    k(4380, '凑近', (0,1), '挑亮', jaw=3.4, hold=160)
    k(4820, '预备', (-1,2), '倦暖', (.12,0), 5.6)
    k(5000, '单眼眨', (-2,3), '甜亮', (1,0), 10.5, hold=200)
    k(5480, '得意', (-1,3), '暖亮', jaw=3.5, hold=180)
    k(5970, '笑出声', (0,0), '甜', jaw=13.8)
    k(6260, '吸气', (0,4), '弧', jaw=3.1)
    k(6540, '又笑', (1,0), '甜', jaw=11.9)
    k(6880, '收声', (0,3), '弧', jaw=2.9)
    k(7330, '和好', (-2,1), '软挑', jaw=.2, hold=230)
    k(8060, '抿笑', (-1,3), '暖', jaw=3.8, hold=220)
    k(8810, '收心', (0,0), '圆')
    k(9400, '正经')
    return s


def sleepy():
    # Independent yaw and pitch. Two droops with false recoveries. Lid closure
    # leads the yawn. The nod reaches bottom before the startled overshoot.
    s = Scene(3, '03_我才没睡', [(670,400), (1950,540), (3990,840), (6150,1100),
                               (8280,180), (8630,200), (10530,330)])
    k = s.key
    k(0, '值班', hold=180)
    k(570, '瞟一眼', (8,0), '圆', 0, .3, (.6,0))
    k(1260, '走神', (1,-3), '倦', (.22,.28), 1.3, (5.5,2.5))
    k(1860, '发沉', (1,-3), '困倦', (.62,.53), 2.5, (5.7,4))
    k(2260, '打盹', (0,-3), '困', .71, 2, (4,6.4))
    k(2650, '撑住', (-3,3), '亮挑', .03, .3, (1,-1.6), 170)
    k(3420, '眼皮沉', (-2,-2), '倦困', (.50,.61), 1.5, (-2,2.4))
    k(3820, '吸气', (-1,-2), '倦', .36, 6, (-4,.7))
    k(4480, '哈欠', (0,0), '忍', .58, 14.8, (-6.5,-7.8), 170)
    k(5020, '呼气', (0,-1), '困', .60, 11.6, (-6.2,-5.4))
    k(5640, '合嘴', (1,-3), '倦', .38, 1, (-4.3,1.4), 60)
    k(6220, '点瞌睡', (0,-2), '困', (.72,.76), 1.3, (-4.5,4.6))
    k(6810, '睡着了', (0,-3), '倦', .79, 2.5, (-5.7,7.7), 130)
    k(7270, '惊醒', (2,8), '亮', 0, 4.2, (-1,-1.1))
    k(7510, '弹起', (1,2), '圆', 0, 11.7, (1.7,-6.5), 90)
    k(7980, '定住', (0,0), '亮', 0, 5.4, (.4,-2.2), 140)
    k(8320, '谁看见了', (10,1), '亮挑', 0, 1.2, (1,-1.3))
    k(8610, '往右看', (3,1), '亮挑', 0, .6, (8,-1), 30)
    k(8930, '扫视', (-10,0), '挑亮', 0, .3, (5,.2))
    k(9350, '往左看', (-3,0), '挑亮', 0, .5, (-7.5,1), 110)
    k(9850, '心虚', (3,1), '软', .04, .1, (-4,3.6), 110)
    k(10390, '装乖', (1,4), '暖', 0, 4, (-1.5,-1.6), 120)
    k(11030, '坐好', (0,1), '圆', 0, .2, (0,1))
    k(11600, '值班')
    return s


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--out', type=Path, default=ROOT/'performances/koda_trio/tracks')
    out = p.parse_args().out
    out.mkdir(exist_ok=True, parents=True)
    for scene in (call(), tease(), sleepy()):
        scene.save(out)
