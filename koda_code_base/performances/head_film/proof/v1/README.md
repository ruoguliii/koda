# KODA H6 R5 · Head mechanisms

29 seconds · 60 frames per second · English on-screen annotations · original stereo score

- [4K master](KODA_Head_Mechanisms_2160p60.mp4)
- [1080p viewing copy](KODA_Head_Mechanisms_1080p60.mp4)
- [Full-resolution plates](plates/) for inspection

Both MP4s have eight chapter markers. In a player without chapter navigation, seek to the times below.

| Start (s) | What to look for |
| ---: | --- |
| 0.0 | The whole robot establishes scale. The camera moves up to the head. |
| 2.6 | The face and rear shells separate, revealing both eye modules, their shrouds, the bridge and head frame. Pause at 6.15 s to read the part labels. |
| 7.2 | Follow yaw, roll and pitch at left. The jaw cutaway at right shows the servo driving the rocker and lower beak, in the local frame of the head. |
| 11.4 | The one-piece sclera slides forward for inspection. The pan and tilt mechanism carries the camera. The circular inset keeps the eye assembled. |
| 15.0 | Two crank-and-link mechanisms move the eyelid forks. The slowed blink reaches 30° on the upper lid and 18° on the lower lid. Gaze pitch reaches −7° to clear the support. |
| 19.0 | The A-side U4 drive turns its 28-tooth pinion through 120° for 16° of rack travel. The ratio of angular displacements is 7.5 to 1. The white spoke marks pinion rotation. |
| 23.4 | Six upper and six lower strip ends pull the skin around one eye. The dots mark the model attachment coordinates. The right view shows the skin under the same inputs. |
| 26.2 | The head reassembles and blinks, then the eyes, jaw and neck move together. |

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
python -s -B verify.py
```

The render uses the project tools, assets, MuJoCo, PySide6, a local ModernGL installation in `_vendor`, OpenGL 4.3 or later, FFmpeg and FFprobe. The existing soundtrack can be regenerated with `python -s -B soundtrack.py`. Camera work and motion are in `scenes.py`. Labels and overlays are in `graphics.py`. The model loader and GPU renderer are in `rig.py` and `gpu.py`.
