"""Rebuild the English 40.3 s master and web copy. Run from a koda environment."""
from graphics import *
import argparse, hashlib, subprocess, shutil

BASENAME="KODA_Head_Mechanisms"
# Let the original blink and motion finish before extending the final still.
HOLD_SECONDS=1.5
FILM_END=CUTS[-1]+HOLD_SECONDS
CHAPTERS=[
    (0,'KODA'),
    (2.6,'Exploded view'),
    (7.2,'Three-axis neck and jaw drive'),
    (11.4,'Two-axis gaze'),
    (15,'Eyelid linkage'),
    (19,'Pinion and curved rack'),
    (23.4,'Front view | Skin anchors'),
    (29.0,'Eye module cutaway'),
    (30.4,'Side view | Upper drives U2 and U6'),
    (33.1,'Side view | Lower drives D3 and D4'),
    (36.,'Reassembly')]
def meta():
    text=';FFMETADATA1\ntitle=KODA | Head mechanisms\n'
    for (t,name),end in zip(CHAPTERS,[k[0] for k in CHAPTERS[1:]]+[FILM_END]):
        text+=f'[CHAPTER]\nTIMEBASE=1/1000\nSTART={round(t*1000)}\nEND={round(end*1000)}\ntitle={name}\n'
    file=HERE/'chapters.ffmeta'
    file.write_text(text,encoding='utf8')
    return str(file)

def render(args):
    assert shutil.which('ffmpeg')
    app=init()
    ver=hashlib.sha256((BASE/'Koda.xml').read_bytes()).hexdigest()
    width=args.width
    height=width*9//16
    fps=args.fps
    name=HERE/(BASENAME+f'_{height}p{fps}.mp4')
    st=time.perf_counter()
    F=Film(width,args.ss,args.taps,verify_pairs=fps==60)
    print('GPU:',F.e.ctx.info['GL_RENDERER'])
    print('Model:',ver)
    print('Output:',name)
    n=round(CUTS[-1]*fps)
    cmd=['ffmpeg','-y','-loglevel','error','-f','rawvideo','-pix_fmt','rgba','-s',f'{width}x{height}',
         '-framerate',str(fps),'-i','pipe:0','-i',str(HERE/'soundtrack_v3.wav'),'-f','ffmetadata','-i',meta(),
         '-map','0:v:0','-map','1:a:0','-map_chapters','2','-map_metadata','2',
         '-vf',f'scale=in_range=full:out_range=tv:out_color_matrix=bt709:flags=bicubic+accurate_rnd,format=yuv420p,tpad=stop_mode=clone:stop={round(HOLD_SECONDS*fps)}',
         '-af',f'apad=pad_dur={HOLD_SECONDS}',
         '-color_range','tv','-colorspace','bt709','-color_trc','bt709','-color_primaries','bt709',
         '-c:v','libx264','-preset','fast','-crf','15','-g',str(fps*2),
         '-force_key_frames',','.join(str(k[0]) for k in CHAPTERS),
         '-c:a','aac','-b:a','224k','-movflags','+faststart',str(name)]
    proc=subprocess.Popen(cmd,stdin=subprocess.PIPE)
    try:
        for i in range(n):
            pic=F.frame(i/fps)
            proc.stdin.write(pic.constBits())
            if i in [round(k*fps) for k in (.62,6.15,8.87,12.47,16.31,21.0,24.48,25.70,28.03,29.58,31.48,32.70,33.10,35.03,38.48)]:
                path=HERE/'plates'
                path.mkdir(exist_ok=True)
                pic.save(str(path/f'KODA_{i/fps:05.2f}s.png'))
            if not (i+1)%fps:
                elapsed=time.perf_counter()-st
                print(f'{(i+1)//fps:2}/{CUTS[-1]} s  |  {elapsed:.1f}s elapsed  |  {(i+1)/elapsed:.1f} fps',flush=True)
    finally:
        proc.stdin.close()
        code=proc.wait()
    if code:raise SystemExit(code)
    F.verify_panels()
    summary={'identical_reference_frames':F.matched,'model':'Koda.xml','sha256':ver,'mujoco':mj.__version__,'cad':'H6 R5 single-piece sclera',
        'camera_samples':len(F.checks),'frames':n+round(HOLD_SECONDS*fps),'fps':fps,'appended_hold_s':HOLD_SECONDS,'width':width,'height':height,
        'rigid_loop_max_residual':max(x[2] for x in F.checks),
        'skin_anchor_max_error_mm':max(x[3] for x in F.checks),
        'chapters':CHAPTERS,'duration':FILM_END,'inspector':list(INSPECTOR),
        'title_logo':'KODA_Duck_Logo.png','closing_pose':'Pleading','closing_G10_pair_times_s':F.closing_warnings}
    print(summary)
    (HERE/'render_log.json').write_text(json.dumps(summary,indent=2,ensure_ascii=False),encoding='utf8')
    if width>1920 and not args.no_web: webcopy(name,fps)

def webcopy(master,fps):
    out=HERE/(BASENAME+f'_1080p{fps}.mp4')
    print('Writing 1080p viewing copy...')
    subprocess.run(['ffmpeg','-y','-loglevel','error','-i',str(master),'-map','0:v:0','-map','0:a:0',
                    '-map_chapters','0','-map_metadata','0','-vf','scale=1920:1080:flags=lanczos',
                    '-c:v','libx264','-preset','fast','-crf','16','-g',str(fps*2),
                    '-force_key_frames',','.join(str(k[0]) for k in CHAPTERS),
                    '-pix_fmt','yuv420p','-c:a','copy','-movflags','+faststart',str(out)],check=True)
    print('Done:',out)

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--width',type=int,default=3840)
    p.add_argument('--ss',type=int,default=2)
    p.add_argument('--fps',type=int,default=60)
    p.add_argument('--taps',type=int,default=36)
    p.add_argument('--no-web',action='store_true')
    render(p.parse_args())
