"""KODA — Mechanics in miniature. Original 38.8-second cue and synchronized foley.

Run with the koda Python interpreter to render soundtrack.wav beside this file.
Every voice and both room impulse responses are synthesized here. No sample files.
"""
from pathlib import Path

import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, sosfilt, fftconvolve

SR = 48_000
DURATION = 38.8
N = round(SR * DURATION)
TAU = 2 * np.pi
rng = np.random.default_rng(526180)
pitches = np.arange(128)
hz = 440 * np.exp2((pitches - 69) / 12)

# Separate stereo stems before mixdown.
def stem():
    return np.zeros((N, 2))


chords, bass, keys, mallets, beat, foley, air = [stem() for _ in range(7)]


def time(length):
    return np.arange(round(length * SR)) / SR


def smooth(t):
    u = np.clip(t, 0, 1)
    return u * u * (3 - 2 * u)


def contour(t, attack, release):
    return smooth(t / attack) * smooth((t[-1] - t) / release)


def pan_lr(pan):
    return np.cos((np.array([1, -1]) * pan + 1) * np.pi / 4)


def put(dst, at, x, gain, pan=0):
    i = round(at * SR)
    lo, hi = max(0, -i), min(len(x), N - i)
    if hi <= lo:
        return
    dst[lo + i:hi + i] += (gain * x[lo:hi, None]) * pan_lr(pan)


def filt(x, band, mode="bandpass", n=2):
    return sosfilt(butter(n, band, btype=mode, fs=SR, output="sos"), x, axis=0)


def noise(t, lo, hi):
    x = filt(rng.standard_normal(len(t)), [lo, hi])
    return x / np.std(x)


def phase(f):
    return TAU / SR * np.cumsum(f)


def soft_keys(start, length, chord, gain):
    """Felt keys sustained by a very soft, detuned stereo shimmer."""
    for k, note in enumerate(chord):
        t = time(length + .50)
        f = hz[note]
        a = TAU * f * t
        offset = rng.uniform(.002, .022) + .005 * k
        pan = -.4 + .8 * k / (len(chord) - 1)
        envelope = contour(t, .028 + .012 * k, .57)
        bell = (.66 + .34*np.exp(-3*t)) * np.sin(a + .32*np.sin(a*1.998)*np.exp(-2*t))
        bell += .08 * np.sin(3.006*a) * np.exp(-5*t)
        put(keys, start + offset, envelope * bell, gain * .102, pan)
        # Slow onset and asymmetric decay keep the harmony in the background.
        amp = contour(t, .29, .62) * (.88 + .10 * np.sin(TAU*.7*t + k))
        for side in (-1, 1):
            phi = a*(1 + side*(.0016 + .00024*k)) + rng.uniform(-2, 2) + .18*np.sin(18*t+k)
            wave = np.sin(phi) + .19*np.sin(2*phi) + .069*np.sin(3*phi)
            put(chords, start + offset + .034, wave*amp, gain*.036, side*.69)


def round_bass(at, note, length, amp):
    t = time(length)
    phase1 = TAU * hz[note] * t + .39 * (1 - np.exp(-100*t))
    wave = np.sin(phase1) + .31*np.sin(2*phase1) + .14*np.sin(3*phase1)*np.exp(-3*t)
    env = contour(t, .016, min(.17, length*.42)) * (.42 + .58*np.exp(-2.6*t))
    put(bass, at, wave*env, amp*.39)


def wood(at, note, velocity, pan, high=False):
    """Two related tones: a rounded wood block and a bright tine struck with felt."""
    f = hz[note] * rng.uniform(.99935, 1.00065)
    decay = (.39 if high else .18) * (440/f)**.33
    t = time(decay*7)
    a = TAU * f * t + .013 * np.sin(30*t)
    x = np.sin(a + .21 * np.exp(-14*t) * np.sin(3*a)) * np.exp(-t/decay)
    if high:
        x += .22*np.sin(a*2.006)*np.exp(-1.43*t/decay)
        x += .065*np.sin(a*2.98)*np.exp(-4.5*t/decay)
        x += .11*np.sin(a*4.01)*np.exp(-6*t/decay)
    else:
        x += .22*np.sin(a*3.96)*np.exp(-3.4*t/decay)
        x += .085*np.sin(a*7.7)*np.exp(-6.5*t/decay)
    x += .063 * noise(t, 500, 3600) * np.exp(-143*t)
    x *= contour(t, .0027, .025)
    amp = velocity * (.24 if high else .172) * (400/f)**.33
    put(mallets, at, x, amp, pan)


def pulse(at, level):
    t = time(.30)
    phi = phase(49 + 94*np.exp(-82*t) + 27*np.exp(-20*t))
    x = np.sin(phi) + .18*np.sin(2*phi)*np.exp(-13*t)
    x += .065*noise(t, 450, 3100)*np.exp(-186*t)
    put(beat, at, x * contour(t, .0018, .08)*np.exp(-13*t), .38*level)


def rim(at, level):
    t = time(.15)
    puff = noise(t, 1100, 5400)
    shell = np.sin(TAU*382*t) + .53*np.sin(TAU*916*t)
    x = shell*np.exp(-51*t) + .8*puff*np.exp(-36*t)
    put(beat, at, x*contour(t, .0014, .026), .067*level, -.12)


def sand(at, level, pan):
    t = time(.105)
    env = np.exp(-52*t) * contour(t, .005, .02)
    put(beat, at, noise(t, 5100, 10600)*env, .034*level, pan)


# Pickup, two extended bars and the final push land exactly on picture cuts.
# (in, out, beats, bass, voicing, underlay notes, density)
score = [
    (.10, 2.60, 5, 38, [57, 59, 64, 66], [57, 66, 64, 59], .64),
    (2.60, 4.645, 4, 43, [55, 59, 62, 66], [59, 66, 69, 62], .95),
    (4.645, 7.20, 5, 42, [57, 62, 64, 71], [57, 62, 66, 64], .88),
    (7.20, 9.30, 4, 40, [55, 59, 62, 66], [55, 62, 66, 59], .91),
    (9.30, 11.40, 4, 45, [55, 59, 62, 66], [59, 62, 66, 67], .81),
    (11.40, 13.46, 4, 47, [54, 57, 62, 64], [57, 66, 64, 62], .86),
    (13.46, 15., 3, 49, [57, 59, 64, 69], [57, 64, 69, 71], .78),
    (15., 17., 4, 38, [54, 59, 64, 69], [57, 64, 69, 66], .88),
    (17., 19., 4, 43, [55, 59, 62, 66], [59, 62, 69, 66], .84),
    (19., 20.955, 4, 42, [57, 61, 64, 69], [57, 64, 69, 61], .94),
    (20.955, 23.4, 5, 47, [54, 57, 62, 64], [54, 62, 64, 66], .94),
    (23.40, 24.8, 3, 40, [55, 59, 62, 66], [55, 59, 62, 66], .78),
    (24.8, 26.20, 3, 45, [55, 59, 62, 64], [55, 62, 64, 69], .78),
    (36.00, 37.40, 3, 45, [55, 57, 61, 64], [57, 61, 64, 69], .9),
    (37.40, 38.80, 3, 38, [54, 57, 62, 64, 71], [57, 62, 66, 69], 1.),
]

# Phrased answer lines, leaving room for the mechanical accents.
melody = [
    [(0,69,.91),(.77,76,.68),(1.54,78,.88),(3.02,74,.84),(3.56,71,.46)],
    [(0,69,.7),(2.5,71,.56),(3.06,74,.73)],
    [(.53,76,.76),(1,78,.53),(2.55,71,.55),(3.55,69,.58)],
    [(0,67,.69),(1.55,71,.57),(2.05,76,.74)],
    [(.52,74,.63),(1.03,71,.47),(3.,69,.59)],
    [(0,66,.68),(1.02,69,.52),(1.55,74,.74),(2.55,76,.48)],
    [(.03,76,.68),(.79,73,.52),(1.5,71,.43)],
    [(0,69,.88),(.79,76,.71),(1.54,78,.84),(3.02,74,.69)],
    [(.55,71,.57),(1.05,69,.66),(2.52,67,.54)],
    [(0,66,.74),(1.55,69,.52),(2.54,76,.69)],
    [(.52,78,.7),(1.03,76,.55),(2.02,74,.72),(3.56,71,.55)],
    [(0,67,.68),(.78,71,.61),(1.56,76,.72)],
    [(.04,74,.66),(1.55,71,.53)],
    [(0,69,.69),(.79,76,.49),(1.56,73,.71)],
    [(0,74,.94),(.16,78,.59),(.50,81,.37)],
]

for i, (start, end, beats, root, chord, arp, density) in enumerate(score):
    step = (end - start)/beats
    soft_keys(start, end-start, chord, density)
    round_bass(start + .008, root, step*(beats-.37 if i in (0, 14) else 1.41), density)
    for pos, note, level in melody[i]:
        wood(start + pos*step + .009, note, level, .14*np.sin(start+pos-(9.8 if i >= 13 else 0)), high=True)
    if i == 14:
        pulse(start,.7)
        continue
    if not i:
        wood(start + 2.51*step, 64, .40, .28)
        wood(start + 4.52*step, 57, .49, -.36)
        continue

    if beats >= 4:
        round_bass(start + 1.55*step, root + (7 if root<45 else -5), step*.42, .43)
        round_bass(start + 2.05*step, root, step*1.36, density*.83)
    else:
        round_bass(start + 1.55*step, root, step*1.05, .53)

    # Off-beat woody arpeggios and occasional sixteenths in the gearing shot.
    for j, frac in enumerate((.54, 1.27, 2.55, 3.04, 4.25, 4.57)):
        if frac >= beats or j==3 and i%3==1:
            continue
        if 8 < i < 11 and j<3:
            wood(start + (frac-.24)*step, arp[(j+3)%4], .25, -.49)
        wood(start + frac*step + rng.uniform(-.009,.009), arp[j%4],
             (.58 if j in [0, 2] else .39)*density, .31*(-1)**j)

    for j in range(beats):
        if i not in (11,12,13) and j in (0,2):
            pulse(start + j*step, density * (1 if j==0 else .73))
        if i not in (11,12) and j in (1,3):
            rim(start + j*step + .012, density*.83)
        if i in (11,12):
            continue
        sand(start + (j+.54)*step + rng.uniform(-.006,.007),
             density * rng.uniform(.67,1.), .38 * (-1)**j)
        if j%2 and i in (3,4,9,10,13):
            sand(start + (j+.79)*step, .34, -.33)



def air_sweep(at, dur, amp, direction):
    """Broad filtered friction moves between two positions just ahead of each cut."""
    t = time(dur)
    u = t / dur
    env = np.sin(np.pi*u)**2.8
    for side in (-1, 1):
        low = noise(t, 200, 750)
        mid = noise(t, 800, 2350)
        high = noise(t, 2800, 6600)
        src = .73*low + .64*mid*np.sin(np.pi*(.13+.80*u)) + .42*high*u
        put(air, at-dur*(.57-direction*side*.082), env*src, amp*.042, .75*side)


def latch(at, amp, pan=0, size=1):
    """A damped metal pawl seated against a softer material."""
    for idx, lag in enumerate((0,.028*size)):
        t = time(.19)
        k = (1 + .18*idx) / size
        wave = .53*noise(t,850*k,4800*k)*np.exp(-235*t)
        for freq, level, fall in ((239,.47,71),(1132,.29,94),(1827,.20,93),(3011,.1,78)):
            wave += np.sin(TAU*freq*k*t)*level*np.exp(-fall*t)
        put(foley, at+lag, wave*contour(t,.00052,.015), amp*(.27 if idx==0 else .10), pan)


def servo(at, duration, strength, f0, pan):
    """Soft motor run, accelerating then braking. Each trace has independent bearings."""
    t = time(duration)
    u = t / duration
    speed = np.sin(np.pi*u)**.71
    env = speed * contour(t, duration*.09, duration*.13)
    th = phase(f0 * (.47+.69*speed-.07*u+.008*np.sin(TAU*11*t)))
    # Low-profile commutation, a light tilted noise bed, and a narrow moving overtone.
    rotor = .53*np.sin(th)+.26*np.sin(th*2.01)+.092*np.sin(th*4.04)
    rotor += .16*np.sin(6*th + np.sin(th*.31)) + .08*np.sin(th*8.5)
    rotor += .37*noise(t, 420, 2260) * (1+.27*np.sin(th*.42))
    rotor += .155*noise(t, 2200, 5150)
    put(foley, at, rotor*env, strength*.049, pan)


for k, (at, length, amp) in enumerate((
    (.32,.80,.48),(2.60,1.06,1.),(3.46,.56,.53),(4.11,.66,.47),
    (5.49,.83,.5),(7.2,.79,.73),(11.4,.73,.88),(15.,.60,.72),
    (19.,.83,.93),(23.4,1.24,.89),(36.0,.79,.9),(37.32,1.24,1.20),
)):
    air_sweep(at, length, amp, (-1)**k)

# hero, separation, neck, jaw, eyes, four-bar, gearing, skin, return
for at, duration, strength, freq, pan in (
    (.48,.23,.32,190,.09),(1.35,.19,.34,257,-.12),
    (2.66,.65,.52,126,-.32),(3.27,.66,.47,171,.4),
    (4.13,.59,.44,155,-.28),(4.82,.60,.48,128,.28),
    (7.43,.72,.70,124,-.16),(8.35,.54,.64,139,.13),
    (9.07,.47,.54,135,.15),(9.75,.40,.57,166,.1),
    (10.38,.38,.51,149,.07),(11.78,.40,.57,226,.16),
    (12.49,.37,.50,210,-.26),(13.46,.38,.51,197,-.11),
    (14.04,.31,.49,183,.1),(15.52,.27,.56,194,.14),
    (16.09,.28,.51,211,.15),(17.31,.26,.49,229,-.15),
    (17.82,.30,.51,208,-.13),(19.25,.66,.68,173,-.17),
    (20.72,.65,.65,178,.22),(21.84,.46,.59,158,.16),
    (22.47,.47,.61,179,-.1),(23.52,.46,.21,147,.28),
    (25.10,.43,.23,156,-.28),(36.00,.56,.49,133,.23),
    (36.62,.67,.72,158,-.15),(37.83,.21,.27,184,.10),
):
    servo(at, duration, strength, freq, pan)

for at, amp, pan, size in (
    (.78,.37,.16,.74),(1.48,.32,-.11,.83),
    (2.57,.93,-.17,1.25),(2.75,.53,.41,.93),
    (3.44,.59,-.59,1.),(3.89,.38,.4,.85),
    (4.38,.43,.60,.81),(5.05,.54,-.53,1.10),(5.48,.81,.12,1.18),
    (7.21,.58,-.22,1.31),(8.18,.45,.1,1.),(9.47,.42,.19,.88),
    (10.81,.47,.12,1.),(12.19,.35,.27,.69),(12.91,.33,-.26,.7),
    (13.87,.29,-.16,.73),(15.76,.60,.18,.88),(16.39,.40,.11,.77),
    (17.57,.50,-.21,.88),(18.13,.45,-.12,.76),
    (20.01,.47,-.26,.90),(21.47,.51,.29,.9),(23.03,.43,-.18,.86),
    (25.81,.06,.1,.86),(36.02,.58,.50,.88),(36.63,.62,.34,1.12),
    (36.93,.51,-.59,1.15),(37.12,.52,.35,.86),(37.34,.76,-.23,.94),
    (37.40,1.1,.09,1.42),(38.05,.33,.12,.79),
):
    latch(at,amp,pan,size)

# A short series of fine gear articulations, not a continuous ratchet.
for start, pan in ((19.34,-.23),(20.80,.29),(22.53,-.13)):
    for i, off in enumerate([0, .082, .145, .205, .265, .334, .416]):
        latch(start+off,.094+.11*np.sin(np.pi*i/6),pan,.74+rng.uniform(-.08,.06))


# Extra expression passage. Keep its own random stream, so all noise voices,
# room responses and instrumental articulations in the other shots are unchanged.
original_rng = rng
rng = np.random.default_rng(527991)
step = 1.4 / 3
extra_bars = [
    (26.20, 47, [54, 57, 62, 64], [54, 62, 66], [(0,74,.59),(.77,78,.56)]),
    (27.60, 42, [57, 61, 64, 69], [57, 61, 64], [(.06,76,.58),(1.29,73,.49),(2,69,.45)]),
    # One sustained bar under the camera orbit, then repeat the four-bar
    # expression motif with a changed top line in the second half.
    (29.00, 43, [55, 59, 62, 66], [55, 59, 62], [(0,71,.50),(1.53,69,.31)]),
    (30.40, 40, [55, 59, 62, 66], [55, 59, 62], [(0,67,.58),(.78,71,.52),(1.56,76,.67)]),
    (31.80, 45, [55, 59, 62, 64], [55, 62, 64], [(.04,74,.58),(1.55,71,.46)]),
    (33.20, 47, [54, 57, 62, 64], [54, 62, 66], [(0,74,.55),(.77,78,.45)]),
    (34.60, 42, [57, 61, 64, 69], [57, 61, 64], [(.06,76,.52),(1.29,73,.52),(2,71,.48)]),
]
for start, root, chord, arp, tune in extra_bars:
    if start == 29.:
        soft_keys(start, 1.4, chord, .73)
        round_bass(start+.008, root, 1.32, .68)
        for pos, note, level in tune:
            wood(start+pos*step+.009, note, level, -.18, high=True)
        continue
    soft_keys(start, 1.4, chord, .81)
    round_bass(start + .008, root, step*1.41, .80)
    round_bass(start + 1.55*step, root, step*1.05, .51)
    for j, frac in enumerate((.54, 1.27, 2.55)):
        wood(start + frac*step + rng.uniform(-.007,.007), arp[j],
             .46 if j!=1 else .34, .32*(-1)**j)
    for pos, note, level in tune:
        wood(start + pos*step + .009, note, level, .14*np.sin(start+pos), high=True)

# Ease the camera from the face to the cutaway before the second pass.
air_sweep(29.77, 1.20, .88, 1)
air_sweep(29.88, .80, .31, 1)

# Lower pinion under magnification: motion-eased tooth contacts. These are
# illustration sounds, not a measurement of tooth count or actuator rpm.
def gear_run(at, length, teeth, gain, direction=1):
    t = time(length)
    v = np.sin(np.pi * t / length)**1.35
    progress = np.cumsum(v) / np.sum(v)
    shaft = phase(140 + 65*v + 3*np.sin(TAU*4*t))
    impact = TAU*teeth*progress
    case = .54*np.sin(shaft) + .17*np.sin(2*shaft+.47*np.cos(impact))
    texture = .38*noise(t,830,3180) * (.54+.37*np.cos(impact))
    texture += .09*noise(t,3550,5560)
    put(foley,at,(case+texture)*v, .036*gain, .21*direction)
    for j in range(teeth):
        u = np.searchsorted(progress, (j+.5)/teeth)
        p = progress[u]
        # Damped resonances, soft ticks moving right as the rack rotates.
        pulse_t = time(.06)
        f = 1. + rng.uniform(-.033,.033)
        tic = .53 * noise(pulse_t, 1750, 5680) * np.exp(-457*pulse_t)
        for tone, damp, level in [(645,150,.60),(1973,132,.43),(3802,215,.21)]:
            tic += level*np.sin(TAU*f*tone*pulse_t)*np.exp(-damp*pulse_t)
        power = (.032+.027*v[u]) * rng.uniform(.72,1.08)
        put(foley,at+t[u],tic*contour(pulse_t,.00031,.01),power*gain,(.12+.27*p)*direction)

# Reuse one timing table for both cameras. In the frontal view we hear
# only soft motion through the skin. The cutaway reveals tooth and pinion detail.
expressions = (
    # move in/out, motor frequency, intensity, pan, illustrative teeth, texture
    (.00, .82, 159, .36, -.19,  8, .39),  # Angry
    (1.40, 2.25, 182, .36, .26, 10, .46), # Curious
    (3.13, 4.36, 211, .32, -.08, 16, .94), # Playful, D3 + D4
    (4.97, 5.60, 131, .28, .02,  6, .32), # Neutral
)
for base in (23.40, 30.40):
    side = base == 30.40
    for k, (on, off, pitch, level, pan, count, detail) in enumerate(expressions):
        at, dur = base+on, off-on
        servo(at,dur,level*(1.02 if side else .82),pitch,pan)
        latch(base+off, (.21 if not side else .31) * (.55 if k==3 else 1.),
              -pan,.75+.08*k)
        if side:
            gear_run(at,dur,count,detail, -1 if k in (1,3) else 1)
            if k == 2:
                # Stagger the bearing texture for the two visible lower drives.
                gear_run(at+.025,dur-.05,13,.43,-1)
                latch(at,.29,.25,.79)
                servo(at+.035,dur-.07,.22,165,-.32)
rng = original_rng

def room(src, duration, bright, close=False):
    """Short stereo reflections, decorrelated tail, faster loss of high frequencies."""
    t = time(duration)
    wet = stem()
    for k in range(2):
        ir = np.zeros(len(t))
        early = (.011,.019,.024,.033,.046,.058) if close else (.023,.038,.054,.083,.117,.138)
        for e in early:
            ir[int(SR*(e+rng.uniform(-.002,.002)))] += rng.uniform(-1,1) * .60
        diffuse = noise(t,155,bright)*np.exp(-6.9*t/duration)
        diffuse += noise(t,2200,8200)*np.exp(-13*t/duration)*.60
        diffuse *= contour(t,early[-1]*.61,.06)
        ir += diffuse / np.linalg.norm(diffuse)
        ir = filt(ir, [98,bright])
        ir /= np.linalg.norm(ir)
        wet[:,k] = fftconvolve(.68*src[:,k]+.32*src[:,1-k], ir)[:N]
    return wet


def mix():
    early = room(foley + beat*.7 + mallets*.36, .40, 6600, True)
    delay = stem()
    for repeats, level in enumerate((.14,.046,.018), 1):
        shift = round(SR*.373*repeats)
        delay[shift:] += level*mallets[:-shift,::(-1)**repeats]
    music = chords + keys + .94*mallets + filt(delay, [270,3900])
    late = room(music+.28*foley+.28*air, 1.67, 4950)
    # Ride the underscore between camera cuts and leave space for small mechanism details.
    t = time(DURATION)
    sections = [0, .65, 2.24, 2.73, 5.26, 6.90, 7.34, 10.94, 11.46,
                14.58, 15.2, 18.72, 19.20, 22.94, 23.55, 24.7, 26., 26.65,
                27.15, 28.65, 29.01, 29.8, 30.4, 31.7, 33.0, 33.65, 34.15, 35.65, 35.8, 37.3, 38.8]
    levels = [.85, 1, .74, 1.1, 1, .81, .96, .82, .87, .79, 1, .89, 1.12, 1.13,
              .79, .84, .77, .87, .82, .84, .82, .73, .81, .84, .77, .84, .74, .77, .77, .97, .92]
    ride = np.interp(t, sections, levels)[:,None]
    stereo = ride*(music + .22*late + bass + beat) + .51*air + foley + .13*early
    stereo = filt(stereo, 31, 'highpass', 2)
    stereo = filt(stereo, 14800, 'lowpass', 2)
    stereo *= contour(time(DURATION), .025, .76)[:, None]
    # Smooth peaks while preserving the low-level transients.
    stereo *= .9311147308021348  # matched master trim to V2: identical pre-cut levels
    stereo = .82*np.tanh(stereo/.82)
    assert np.all(np.isfinite(stereo))
    print('38.8 s, peak %.2f dBFS, RMS %.2f dBFS, LR correlation %.2f' %
          (20*np.log10(np.max(np.abs(stereo))),10*np.log10(np.mean(stereo**2)),
           np.corrcoef(stereo.T)[0,1]))
    return stereo


if __name__ == '__main__':
    waveform = mix()
    # Preserve original pre-cut dither by keeping 33.2s as the random block length.
    dither = np.empty_like(waveform)
    chunk = round(33.2*SR)
    for pos in range(0, N, chunk):
        block = dither[pos:pos+chunk]
        block[:] = rng.random(block.shape) - rng.random(block.shape)
    wavfile.write(Path(__file__).with_suffix('.wav'), SR,
                  np.rint(waveform*32767 + dither).astype('<i2'))
