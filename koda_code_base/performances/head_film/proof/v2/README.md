# KODA H6 R5 · Head mechanisms

33.2 seconds · 60 frames per second · English on-screen annotations · original stereo score

- [Eye expressions and lower drives, 7 s](KODA_Eye_Drives_7s.mp4)
- [4K master](KODA_Head_Mechanisms_2160p60.mp4)
- [1080p viewing copy](KODA_Head_Mechanisms_1080p60.mp4)
- [Full-resolution plates](plates/) for inspection

Both full-length MP4s have nine chapter markers. In a player without chapter navigation, seek to the times below.

| Start (s) | What to look for |
| ---: | --- |
| 0.0 | The whole robot establishes scale. The camera moves up to the head. |
| 2.6 | The face and rear shells separate, revealing both eye modules, their shrouds, the bridge and head frame. Pause at 6.15 s to read the part labels. |
| 7.2 | Follow yaw, roll and pitch at left. The jaw cutaway at right shows the servo driving the rocker and lower beak, in the local frame of the head. |
| 11.4 | The one-piece sclera slides forward for inspection. The pan and tilt mechanism carries the camera. The circular inset keeps the eye assembled. |
| 15.0 | Two crank-and-link mechanisms move the eyelid forks. The slowed blink reaches 30° on the upper lid and 18° on the lower lid. Gaze pitch reaches −7° to clear the support. |
| 19.0 | The A-side U4 drive turns its 28-tooth pinion through 120° for 16° of rack travel. The ratio of angular displacements is 7.5 to 1. The white spoke marks pinion rotation. |
| 23.4 | A transparent side view exposes the eye drives. Follow the six upper and six lower attachment points on the left and the corresponding facial expression on the right. |
| 26.7 | The camera isolates lower drives D3 and D4. Their two pinions move the teal and blue racks as Curious turns into Playful. The white spokes track physical rotation. Joint signs differ because the two CAD axes point in opposite directions. |
| 30.4 | The head reassembles and blinks, then the eyes, jaw and neck move together. |

## Inspector poses

The eye shot uses the saved Angry, Curious and Playful expressions captured from `user/poses.json`. See [inspector_poses.json](inspector_poses.json) for that snapshot. The 24 rack targets, vertical gaze and eyelid angles match the saved poses. The stored Angry and Curious poses trigger the project's warning for possible contact between the two sclera rims. For this shot alone, the inward gaze of each eye is limited to 5.85° for Angry and 2.80° for Curious. Playful is unchanged. The Inspector library is untouched.

The shot reaches Angry at 24.36 s, Curious at 26.50 s and Playful at 28.72 s. The transition back to neutral ends at 30.38 s. From Curious to Playful, the D3 pinion turns about 129° and D4 about 120°. D3 and D4 have their own ratios of 244/28 and 230/28 respectively. The preceding 7.5 to 1 illustration applies to U4 only.

The seven-second excerpt uses the same 420 sample times without the neighboring shot dissolves. It has short audio fades. To check the interpolated poses, run `python -s -B check_expressions.py`.

## Model and interpretation

The geometry comes from the project's SolidWorks H6 assembly export in `../../Koda.xml` and its linked CAD meshes. The model includes the R5 face and rear shells and the one-piece sclera parts p158 and p184. The XML snapshot is dated 2026-12-20 11:04:48 local time. The two SolidWorks eye parts and top assembly have later save times around 11:44. Those saves have no matching re-export in this project, so exact equivalence is unverified.

The leg controls stay at their home angles. The exploded view uses display translations and color highlights to separate the assemblies. The jaw view cuts away the near side. These shots illustrate construction and motion. The offsets do not specify a disassembly sequence. The servo readouts follow prescribed kinematics and the project linkage solver. The eye skin uses the configurable project material and a quasi-static surface calculation. No measured material calibration, load test or full interference study is implied.

The model identifier, decoded frame count target, maximum closure residual and anchor error are in [render_log.json](render_log.json). The closure residual combines MuJoCo equality constraints in metres or radians as applicable. The skin check concerns the attachment coordinates in the model.

## Rebuild on this workstation

In PowerShell, run the following from the existing project. The render command regenerates the MP4 files and PNG plates.

```powershell
conda activate koda
Set-Location -LiteralPath '.\performances\head_film'
python -s -B render.py
python -s -B eye_clip.py
python -s -B verify.py
```

The render uses the project tools, assets, MuJoCo, PySide6, a local ModernGL installation in `_vendor`, OpenGL 4.3 or later, FFmpeg and FFprobe. The existing soundtrack can be regenerated with `python -s -B soundtrack_v2.py`. Camera work and motion are in `scenes.py`. Labels and overlays are in `graphics.py`. The model loader and GPU renderer are in `rig.py` and `gpu.py`.
