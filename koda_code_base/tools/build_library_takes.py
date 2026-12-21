"""Rebuild Koda's three V2 takes in a staging directory. Reads the operator's saved expressions.
Run from koda_code_base in the koda environment. No writes to the live inspector library.
"""
import argparse
from pathlib import Path
from tempfile import TemporaryDirectory
from hashlib import sha256
import json

from pose_library import INPUT, RACKS, PoseLibrary, eye_pose
from blink_motion import CLOSED

ROOT = Path(__file__).resolve().parents[1]


class Take:
    def __init__(self, title, level, blinks):
        self.title, self.level = title, level
        self.blinks = [dict(start_ms=ms, duration_ms=d) for ms, d in blinks]
        self.cues = []

    def key(self, at, source, beat, look=(0, 0), *, focus=0., lids=0., jaw=0.,
            yaw=0., pitch=0., hold=0, strength=1.):
        self.cues.append(dict(at=at, source=source, beat=beat, look=look, focus=focus,
                              lids=lids, jaw=jaw, yaw=yaw, pitch=pitch, hold=hold, strength=strength))

    def build(self, library, out):
        frames = []
        names = library.expressions
        base = names['中位']
        prev = 0
        for cue in self.cues:
            at, source = cue['at'], cue['source']
            if (not frames and at != 0) or (frames and at <= prev + frames[-1]['hold_ms']):
                raise ValueError(cue)
            x = dict.fromkeys(INPUT, 0.)
            x.update(eye_pose(names[source]))
            # Identical 24 racks at every full-strength key. Never sculpt a single rack.
            gain = cue['strength']
            if gain != 1:
                assert source == '微笑'
                for key in RACKS:
                    x[key] = base[key] + (x[key] - base[key])*gain
            closure = cue['lids']
            if isinstance(closure, (float,int)):
                closure = (closure,closure)
            for side, sign, w in zip('AB', (-1,1), closure, strict=True):
                assert 0 <= w <= 1
                # Common target + modest vergence. Respect the existing lid clearance path.
                for name, angle in [('Gaze_Yaw', cue['look'][0] + sign*cue['focus']),
                                    ('Gaze_Pitch', cue['look'][1]),
                                    ('Blink_Upper', 0.), ('Blink_Lower', 0.)]:
                    axis = f'{side}_{name}'
                    x[axis] = round(angle*(1-w) + w*CLOSED[axis], 4)
            x.update(jaw=cue['jaw'], neck_yaw=cue['yaw'], neck_pitch=cue['pitch'], neck_roll=cue.get('roll', 0.))
            # The inspector's "expression" reference resets gaze and lids too.
            # Freeze these independently directed poses and keep their provenance in cues.json.
            caption = source if not frames or source != self.cues[len(frames)-1]['source'] else cue['beat']
            frames.append(dict(name=caption, duration=(at-prev)/1000 if frames else 1.,
                               hold_ms=cue['hold'], angles=x))
            prev = at
        active = {a for a in INPUT if any(f['angles'][a] != 0 for f in frames)}
        if self.blinks:
            active.update(k for k, v in CLOSED.items() if v)
        expected = {a for a in INPUT if a.startswith(('A_', 'B_'))}
        if self.level >= 2:
            expected.add('jaw')
        if self.level >= 3:
            expected.update(['neck_yaw', 'neck_pitch'])
            if any(q.get('roll', 0.) for q in self.cues):
                expected.add('neck_roll')
        assert active == expected and not any(frames[0]['angles'].values())
        assert frames[0]['angles'] == frames[-1]['angles']
        with TemporaryDirectory() as tmp:
            clip = PoseLibrary(Path(tmp)/'clip.json')
            clip.expressions = {n: names[n] for n in dict.fromkeys(q['source'] for q in self.cues)}
            clip.save_frames(frames, duration_ms=prev, blinks=self.blinks, loop=True, start_ms=0)
            path = out/'tracks'/(self.title+'.json')
            path.write_bytes(clip.path.read_bytes())
            assert PoseLibrary(path).frames == frames
        print(self.title, len(active), 'axes', prev, 'ms', len(frames), 'keys', len(self.blinks), 'blinks')
        return dict(title=self.title, level=self.level, duration_ms=prev,
                    active_mask=[a in active for a in INPUT], cues=self.cues, blinks=self.blinks)


def discovery():
    # The eyes follow something small. The expression stays put while the target moves.
    s = Take('V2_01_发现小秘密', 1, [(310,220), (2660,180), (2970,160), (6610,270)])
    k = s.key
    k(0, '中位', '等一等', hold=530)
    k(710, '中位', '看右边', (9,3), focus=.6, hold=60)
    k(1270, '好奇', '发现', (10,7.2), focus=1.1, hold=250)
    k(1960, '好奇', '跟上', (2,4.6), focus=1.4)
    k(2380, '好奇', '往左', (-8.5,2.2), focus=1.2, hold=210)
    k(2890, '好奇', '跑哪了', (-6,-1.5), focus=.8)
    k(3410, '中位', '找找', (-3,-2), lids=.14, hold=180)
    k(3790, '中位', '对视', (0,1), focus=1.2, hold=90)
    k(4510, '俏皮', '心领神会', (0,5.5), focus=.4, hold=180)
    k(4910, '俏皮', '悄悄看', (5,5), hold=180)
    k(5240, '俏皮', '单眼眨', (5,5), lids=(1,0), hold=120)
    k(5590, '俏皮', '睁眼', (3,5.5), hold=120)
    k(6150, '弯月', '会心一笑', (0,6), focus=.5, hold=360)
    k(7140, '中位', '回神', (0,1.4), focus=.6)
    k(7600, '中位', '静候')
    return s


def coax():
    # A short huff, a sideways peek, a questioning two-syllable beat, then a laugh.
    s = Take('V2_02_这就哄好了', 2, [(710,210), (2360,200), (3470,180), (5370,240), (8430,270)])
    k = s.key
    k(0, '中位', '等着', hold=240)
    k(480, '中位', '听见', (2,-2), focus=1.5, hold=60)
    k(1090, '生气', '皱眉', (0,-4), focus=2.6, jaw=.4, hold=270)
    k(1610, '生气', '哼', (0,-3.4), focus=2.4, jaw=8.8, hold=50)
    k(1910, '生气', '抿嘴', (-1,-3), focus=2, jaw=0, hold=130)
    k(2250, '生气', '移开视线', (-9,-2.2), focus=.6, hold=390)
    k(2860, '生气', '偷看', (3,0), focus=1.4, hold=280)
    k(3790, '好奇', '动摇', (2,5), focus=1, jaw=2.1, hold=130)
    k(4180, '好奇', '真', (1,5), focus=1, jaw=10.5)
    k(4410, '好奇', '停顿', (1,5), focus=1, jaw=2.7)
    k(4730, '好奇', '的呀', (0,6), focus=1, jaw=8.4, hold=120)
    k(5180, '好奇', '等回答', (0,4.6), focus=1, jaw=.5, hold=180)
    k(5930, '俏皮', '忍笑', (-2,5), jaw=2, hold=50)
    k(6240, '俏皮', '笑眯眼', (0,4), lids=1, jaw=6.8)
    k(6520, '微笑', '笑出声', (0,0), lids=1, jaw=13.6, strength=.78, hold=180)
    k(7000, '微笑', '换气', (0,0), lids=1, jaw=4.5, strength=.78)
    k(7330, '微笑', '再笑', (0,0), lids=1, jaw=10.2, strength=.78, hold=60)
    k(7770, '弯月', '消气', (0,6.4), lids=1, jaw=2.6)
    k(8020, '弯月', '睁开', (0,6.4), focus=.5, jaw=2.2, hold=130)
    k(8750, '中位', '安静', (0,1), jaw=.1)
    k(9200, '中位', '收尾')
    return s


def treat(roll=True):
    # Look first, turn second. The bill opens before reaching for the treat and
    # closes on contact. After two diminishing chews, ask for another bite.
    s = Take('V2_03_再来一口', 3, [(450,230), (2460,190), (3710,310),
                              (5280,330), (7120,190), (9240,260), (10820,270)])
    k = s.key
    k(0, '中位', '待命', hold=380)
    k(830, '中位', '有动静', (10,-3), focus=.7, hold=60)
    k(1470, '好奇', '转向', (4,-1), focus=1.2, yaw=8, pitch=3, jaw=1.5, hold=150)
    k(1970, '好奇', '盯紧', (2,-3.4), focus=1.9, yaw=9.3, pitch=5, jaw=2.4, hold=260)
    k(2710, '好奇', '跟着抬眼', (0,6.6), focus=1.2, yaw=8, pitch=1.5, jaw=3)
    k(3270, '好奇', '张嘴', (-1,2), focus=1, yaw=5.4, pitch=-5.2, jaw=14.6, hold=120)
    k(3620, '好奇', '接住', (-1,0), focus=1.2, yaw=4.6, pitch=-3, jaw=13.9)
    k(3900, '好奇', '咬一口', (-1,-1), focus=1.2, yaw=3.8, pitch=3.9, jaw=.3, hold=80)
    k(4410, '俏皮', '嚼嚼', (-1,5), yaw=2.2, pitch=-.5, jaw=6.5)
    k(4670, '俏皮', '合嘴', (-1,5), yaw=2.1, pitch=1.3, jaw=.2)
    k(4990, '俏皮', '再嚼', (-1,4.5), yaw=1.6, pitch=-.4, jaw=4.7)
    k(5290, '俏皮', '咽下', (-1,4.5), yaw=1, pitch=1.4, jaw=0)
    k(5890, '弯月', '满足', (0,6.4), yaw=.6, pitch=-4.6, jaw=1.3, hold=320)
    k(6630, '弯月', '回味', (0,5.8), focus=.4, pitch=-1, jaw=.1, hold=210)
    k(7070, '弯月', '还有吗', (-8,4), yaw=-.5, pitch=-.5, jaw=.2)
    k(7660, '好奇', '转向左边', (-3,2), focus=1.2, yaw=-9.6, pitch=1.4, jaw=3.4, hold=180)
    k(8050, '好奇', '抬眼看你', (8,5), focus=1, yaw=-9.3, pitch=1, jaw=1, hold=110)
    k(8840, '恳求', '再来一口', (1,2), focus=1.5, yaw=-1.4, pitch=4.5, jaw=1.2, hold=300)
    k(9600, '恳求', '可以吗', (0,2.5), focus=1.5, yaw=.4, pitch=-2.8, jaw=8.1)
    k(9970, '恳求', '轻点头', (0,2), focus=1.5, yaw=0, pitch=3.5, jaw=.4, hold=140)
    k(10700, '弯月', '答应了', (0,5.8), focus=.5, pitch=-2.2, jaw=4.4, hold=140)
    k(11600, '中位', '待命')
    if roll:
        # Small listening tilt as the target appears. Keep the actual bite level.
        angles = (0, 0, -1.7, -2.5, -1.5, -.4, -.2, 0, .5, .6, .4, .3,
                  -.8, -.5, -.3, 1.6, 1.8, 3, 2.3, 1.5, .5, 0)
        for cue, angle in zip(s.cues, angles, strict=True):
            cue['roll'] = angle
    return s


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--library', type=Path, default=ROOT/'user/poses.json')
    p.add_argument('--out', type=Path, default=ROOT/'performances/koda_library_trio')
    p.add_argument('--no-roll', action='store_true', help='Use only yaw and pitch for take 03')
    args = p.parse_args()
    if not args.library.is_file():
        raise FileNotFoundError(args.library)
    src = PoseLibrary(args.library)
    (args.out/'tracks').mkdir(parents=True, exist_ok=True)
    result = dict(input_names=INPUT, rack_names=RACKS, units='degrees, milliseconds',
                  library=src.expressions, model_sha256=sha256((ROOT/'Koda.xml').read_bytes()).hexdigest(),
                  clips=[t.build(src, args.out) for t in (discovery(), coax(), treat(not args.no_roll))])
    (args.out/'cues.json').write_text(json.dumps(result, ensure_ascii=False, indent=2)+'\n', encoding='utf8')
