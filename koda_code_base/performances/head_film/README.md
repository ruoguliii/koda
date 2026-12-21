# KODA · Head mechanisms

40.3 seconds · 60 frames per second · English on-screen annotations · original stereo score

- [Opening and closing title cards](KODA_Titles.jpg)
- [Final blink and Pleading expression, 3.5 s](KODA_Pleading_ending.mp4)
- [Eye expressions, front and side, 12.6 s](KODA_Eye_Drives_12.6s.mp4)
- [Matching frames from the two views](KODA_Eye_sequence.jpg)
- [4K master](KODA_Head_Mechanisms_2160p60.mp4)
- [1080p viewing copy](KODA_Head_Mechanisms_1080p60.mp4)
- [Full-resolution plates](plates/) for inspection

Both full-length MP4s have eleven chapter markers. In a player without chapter navigation, seek to the times below.

| Start (s) | What to look for |
| ---: | --- |
| 0.0 | The whole robot establishes scale. The camera moves up to the head. |
| 2.6 | The face and rear shells separate, revealing both eye modules, their shrouds, the bridge and head frame. Pause at 6.15 s to read the part labels. |
| 7.2 | Follow yaw, roll and pitch at left. The jaw cutaway at right shows the servo driving the rocker and lower beak, in the local frame of the head. |
| 11.4 | The one-piece sclera slides forward for inspection. The pan and tilt mechanism carries the camera. The circular inset keeps the eye assembled. |
| 15.0 | Two crank-and-link mechanisms move the eyelid forks. The slowed blink reaches 30° on the upper lid and 18° on the lower lid. Gaze pitch reaches −7° to clear the support. |
| 19.0 | The A-side U4 drive turns its 28-tooth pinion through 120° for 16° of rack travel. The ratio of angular displacements is 7.5 to 1. The white spoke marks pinion rotation. |
| 23.4 | The front close-up shows the twelve A-side skin anchors through a translucent surface. The reference on the right shows the assembled face. |
| 29.0 | The eye returns to neutral. The camera orbits the module for 1.4 seconds to reveal its drives. |
| 30.4 | The side view repeats the same expression sequence. The upper U2 and U6 pinions turn as Angry changes to Curious. |
| 33.1 | During the Curious hold, the camera moves to the D3 and D4 pinions. Watch them drive the lower racks as the eyes change to Playful. |
| 36.0 | The head reassembles and blinks, then settles into the saved Pleading pose. |

## Matching the two views

Each view lasts 5.60 seconds. Times in the second view are exactly 7.00 seconds later. The right panel always shows the same front camera. The A-side mechanism corresponds to the eye on the viewer's right. The colored dots are the projected metal-to-skin attachments. The small white dots show the remaining attachments in the front close-up. Match each dot to the same color and ID on the side view. The white spokes track pinion rotation. The angle readouts use each joint's local CAD axis.

| Full film, front (s) | Full film, side (s) | Expression | Highlighted drives |
| ---: | ---: | --- | --- |
| 23.40–24.80 | 30.40–31.80 | Neutral to Angry, then hold | U2 coral and U6 violet |
| 24.80–25.65 | 31.80–32.65 | Angry to Curious | U2 and U6 |
| 25.65–26.53 | 32.65–33.53 | Curious held still | Move from upper to lower drives |
| 26.53–28.37 | 33.53–35.37 | Curious to Playful, then hold | D3 teal and D4 blue |
| 28.37–29.00 | 35.37–36.00 | Playful to Neutral | D3 and D4 |

### Anchor travel in the rendered model

The table pairs the same two instants across the views. The last column gives the vertical movement of the attachment in model coordinates, positive upward. The lower drives use opposite shaft signs to raise adjacent points together. Values are calculated from the kinematic model.

| Transition | Channel | Pinion angle | Rack angle | Change in anchor height |
| --- | --- | ---: | ---: | ---: |
| Angry to Curious | U2 | −46.4° to +3.1° | −5.22° to +0.35° | +8.64 mm |
| Angry to Curious | U6 | −19.2° to +31.0° | −2.89° to +4.66° | −9.57 mm |
| Curious to Playful | D3 | −1.8° to −130.7° | −0.21° to −15.00° | +27.30 mm |
| Curious to Playful | D4 | +4.6° to +125.0° | +0.56° to +15.22° | +26.19 mm |

## Inspector poses

The eye shot uses the saved Angry, Curious and Playful expressions captured from `user/poses.json`. See [inspector_poses.json](inspector_poses.json) for that snapshot. The 24 rack targets, vertical gaze and eyelid angles match the saved poses. The stored Angry and Curious poses trigger the project's warning for possible contact between the two sclera rims. For this shot alone, the inward gaze of each eye is limited to 5.85° for Angry and 2.80° for Curious. Playful is unchanged. The Inspector library is untouched.

From Angry to Curious, the U2 and U6 pinions turn by about 50° each. From Curious to Playful, D3 turns about 129° and D4 about 120°. Their angular travel ratios are 244/28 and 230/28 respectively. The preceding 7.5 to 1 illustration applies to U4 only.

The 12.6-second excerpt uses the same 756 sample times without the neighboring shot dissolves. It has short audio fades. The pose check compares 336 front and side sample pairs and tests skin and linkage status during the shot and adjoining dissolves. The 4K and excerpt renderers compare the right-panel pixels of every pair before video compression.

## Closing shot

After the blink, the original neck, jaw and camera movements continue. From 37.90 to 38.29 seconds all 32 eye controls ease into the Inspector's Pleading preset. The expression holds for about two seconds. At 38.80 seconds the original motion and soundtrack end. The image stays still for 1.50 more seconds, ending at 40.30 seconds. See [the final expression](KODA_Pleading.jpg). The pose is stored separately in `closing_pleading_deg` in the Inspector snapshot.

This shot reproduces the screen reference, including the inward gaze of 15° per eye and a pitch of +4.94°. The model reports the same possible sclera rim overlap as the Inspector (`G10_pair`). The last 44 simulated frames before the added still carry that warning in [render_log.json](render_log.json). This is a visual illustration only. The Inspector and the underlying simulation still flag the pose. All other shots retain their original checks.

## Model and interpretation

The geometry comes from the project's SolidWorks H6 assembly export in `../../Koda.xml` and its linked CAD meshes. The model includes the R5 face and rear shells and the one-piece sclera parts p158 and p184. The XML snapshot is dated 2026-12-20 11:04:48 local time. The two SolidWorks eye parts and top assembly have later save times around 11:44. Those saves have no matching re-export in this project, so exact equivalence is unverified.

The leg controls stay at their home angles. The exploded view uses display translations and color highlights to separate the assemblies. The jaw view cuts away the near side. These shots illustrate construction and motion. The offsets do not specify a disassembly sequence. The servo readouts follow prescribed kinematics and the project linkage solver. The eye skin uses the configurable project material and a quasi-static surface calculation. No measured material calibration, load test or full interference study is implied.

The model identifier, decoded frame count target, maximum closure residual and anchor error are in [render_log.json](render_log.json). The closure residual combines MuJoCo equality constraints in metres or radians as applicable. The skin check concerns the attachment coordinates in the model.

## Rebuild on this workstation

In PowerShell, run the following from the existing project. The render command regenerates the MP4 files and PNG plates.

```powershell
conda activate koda
Set-Location -LiteralPath '.\performances\head_film'
python -s -B check_expressions.py
python -s -B render.py
python -s -B eye_clip.py
python -s -B verify.py
```

The render uses the project tools, assets, MuJoCo, PySide6, a local ModernGL installation in `_vendor`, OpenGL 4.3 or later, FFmpeg and FFprobe. The existing soundtrack can be regenerated with `python -s -B soundtrack_v3.py`. The opening and closing cards share the original square artwork in `KODA_Duck_Logo.png`. Camera work and motion are in `scenes.py`. Labels and overlays are in `graphics.py`. The model loader and GPU renderer are in `rig.py` and `gpu.py`.
