"""Render named Koda timeline snapshots without opening the inspector.

python tools/preview_performance.py clip.json --out previews
python tools/preview_performance.py clip.json --out previews --stills 0,1.55,2.1
"""
import argparse
from bisect import bisect_right
import math
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

import mujoco as mj
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from blink_motion import blink_pose
from pose_editor import path_times, sample_path
from pose_library import PoseLibrary
from skin_view import EyeSurface
from slider_kin import INPUT, set_angles

ROOT = Path(__file__).resolve().parents[1]


class Performance:
    def __init__(self, path):
        if not path.is_file():
            raise FileNotFoundError(path)
        self.clip = clip = PoseLibrary(path)
        if not clip.frames and not clip.blinks:
            raise ValueError(f"No timeline in {path}")
        self.times = path_times(clip.frames, clip.start_ms)
        self.starts = [event['start_ms'] for event in clip.blinks]

    def pose(self, ms):
        clip = self.clip
        if self.times:
            pose = sample_path(clip.frames, self.times, ms, clip.duration_ms if clip.loop else None)
        else:
            pose = dict.fromkeys(INPUT, 0.)
        i = bisect_right(self.starts, ms)-1
        if i < 0:
            return pose
        return blink_pose(pose, ms-self.starts[i], clip.blinks[i]['duration_ms'])


def front_camera(model, data, track, aspect):
    """Fit one fixed perspective camera to the moving CAD shells, crest and bill."""
    camera = mj.MjvCamera()
    mj.mjv_defaultFreeCamera(model, camera)
    camera.azimuth, camera.elevation = 180., 5.5
    angle = math.radians(camera.elevation)
    up = np.array([math.sin(angle), 0., math.cos(angle)])
    forward = np.array([-math.cos(angle), 0., math.sin(angle)])
    slope = .885 * math.tan(math.radians(model.vis.global_.fovy/2))
    exterior = []
    for geom, mesh in enumerate(model.geom_dataid):
        if mesh >= 0 and model.mesh(mesh).name[:4] in ('p031', 'p038', 'p040', 'p041', 'p048'):
            start = model.mesh_vertadr[mesh]
            exterior.append((geom, model.mesh_vert[start:start+model.mesh_vertnum[mesh]]))
    top = bottom = side = -math.inf
    # A point at forward depth z relative to the look-at target can span
    # +/- slope * (distance + z). Balance the upper and lower bounds once.
    for ms in track.times or [0]:
        set_angles(model, data, track.pose(ms))
        for geom, vertices in exterior:
            points = vertices @ data.geom_xmat[geom].reshape(3, 3).T + data.geom_xpos[geom]
            depth = points @ forward
            height = points @ up
            top = max(top, (height - slope*depth).max())
            bottom = max(bottom, (-height - slope*depth).max())
            side = max(side, (np.abs(points[:, 1])/(slope*aspect) - depth).max())
    camera.lookat[:] = up * ((top-bottom)/2)
    camera.distance = max(side, (top+bottom)/(2*slope))
    return camera


def render_frames(model, renderer, track, times, aspect, dynamic):
    data = mj.MjData(model)
    camera = front_camera(model, data, track, aspect)
    skin = EyeSurface(model)
    last = None
    for ms in times:
        # Use the same dynamic cloth steps as the inspector during playback.
        # Standalone stills correspond to scrubbing directly to a time.
        steps = math.ceil((ms-last)/50) if dynamic and last is not None else 1
        dt = max(1, round((ms-last)*.12/steps))/120 if dynamic and last is not None else None
        for step in range(steps):
            at = ms if step == steps-1 else last + (ms-last)*(step+1)/steps
            set_angles(model, data, track.pose(at))
            skin.apply(data, dt=dt)
        renderer._gl_context.make_current()
        skin.upload(lambda mesh: mj.mjr_uploadMesh(model, renderer._mjr_context, mesh))
        renderer.update_scene(data, camera=camera)
        yield renderer.render()
        last = ms
    # EyeSurface stores its reference vertices directly from the model.
    # Restore the CAD rest state before constructing the next clip's solver.
    set_angles(model, data, {})
    skin.reset(data)
    skin.upload(lambda mesh: mj.mjr_uploadMesh(model, renderer._mjr_context, mesh))


def contact_sheet(frames, times, width, height, destination):
    columns = min(4, len(times))
    thumb = min(288, width)
    h = round(thumb * height/width)
    sheet = Image.new('RGB', (columns*(thumb+6)+6, math.ceil(len(times)/columns)*(h+32)+6),
                      '#f6f8fb')
    pen = ImageDraw.Draw(sheet)
    try:
        font = ImageFont.truetype('consola.ttf', 15)
    except OSError:
        font = ImageFont.load_default()
    for i, frame in enumerate(frames):
        x = 6+(i % columns)*(thumb+6)
        y = 6+(i // columns)*(h+32)
        image = Image.fromarray(frame).resize((thumb, h), Image.Resampling.LANCZOS)
        sheet.paste(image, (x, y))
        pen.text((x+6, y+h+4), f"{times[i]/1000:g} s", font=font, fill='#203b51')
    sheet.save(destination)


def video(frames, width, height, fps, destination):
    ffmpeg = shutil.which('ffmpeg')
    if not ffmpeg:
        from imageio_ffmpeg import get_ffmpeg_exe
        ffmpeg = get_ffmpeg_exe()
    with TemporaryDirectory(dir=destination.parent) as scratch:
        output = Path(scratch)/'render.mp4'
        command = [ffmpeg, '-v', 'error', '-nostdin', '-f', 'rawvideo', '-pix_fmt', 'rgb24',
                   '-s', f'{width}x{height}', '-framerate', str(fps), '-i', 'pipe:0',
                   '-an', '-c:v', 'libx264', '-crf', '16', '-preset', 'medium',
                   '-pix_fmt', 'yuv420p', '-movflags', '+faststart', str(output)]
        with subprocess.Popen(command, stdin=subprocess.PIPE) as proc:
            for frame in frames:
                proc.stdin.write(frame.tobytes())
        if proc.returncode:
            raise subprocess.CalledProcessError(proc.returncode, command)
        output.replace(destination)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('snapshots', nargs='+', type=Path)
    parser.add_argument('--out', required=True, type=Path)
    parser.add_argument('--fps', type=int, default=25)
    parser.add_argument('--width', type=int, default=640)
    parser.add_argument('--height', type=int, help='Defaults to the same value as width')
    parser.add_argument('--stills', help='Instead of MP4, make a contact sheet at these comma-separated seconds')
    args = parser.parse_args()
    width = args.width
    height = width if args.height is None else args.height
    if min(width, height, args.fps) <= 0 or width % 2 or height % 2:
        parser.error('Use a positive frame rate and positive even dimensions.')
    args.out.mkdir(parents=True, exist_ok=True)
    model = mj.MjModel.from_xml_path(str(ROOT/'Koda.xml'))
    model.vis.global_.fovy = 19.
    model.vis.global_.offwidth = width
    model.vis.global_.offheight = height
    with mj.Renderer(model, width=width, height=height, max_geom=1800) as renderer:
        for path in args.snapshots:
            track = Performance(path)
            duration = track.clip.duration_ms
            if args.stills:
                times = [round(float(s)*1000) for s in args.stills.split(',')]
                if not all(0 <= ms <= duration for ms in times):
                    parser.error(f'Stills for {path.name} must be within 0 to {duration/1000:g} s')
                dest = args.out/(path.stem+'_stills.png')
                frames = render_frames(model, renderer, track, times, width/height, False)
                contact_sheet(frames, times, width, height, dest)
            else:
                dest = args.out/(path.stem+'.mp4')
                times = (i*1000/args.fps for i in range(math.ceil(duration*args.fps/1000)))
                frames = render_frames(model, renderer, track, times, width/height, True)
                video(frames, width, height, args.fps, dest)
            print(dest, flush=True)


if __name__ == '__main__':
    main()
