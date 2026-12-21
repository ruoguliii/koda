"""Standalone version of chapter 06, without the two neighboring dissolves."""
from graphics import *
import subprocess

def render():
    app=init()
    film=Film(1920,2,28)
    start,end=CUTS[5:7]
    path=HERE/'KODA_Eye_Drives_7s.mp4'
    cmd=['ffmpeg','-y','-loglevel','error','-f','rawvideo','-pix_fmt','rgba','-s','1920x1080',
         '-framerate','60','-i','pipe:0','-ss',str(start),'-t','7.0','-i',str(HERE/'soundtrack_v2.wav'),
         '-vf','scale=in_range=full:out_range=tv:out_color_matrix=bt709:flags=bicubic+accurate_rnd,format=yuv420p',
         '-color_range','tv','-colorspace','bt709','-color_trc','bt709','-color_primaries','bt709',
         '-af','afade=t=in:d=0.065,afade=t=out:st=6.88:d=0.12',
         '-metadata','title=KODA | Eye expressions and lower drives','-c:v','libx264','-preset','fast',
         '-crf','15','-g','60','-c:a','aac','-b:a','224k','-movflags','+faststart',str(path)]
    with subprocess.Popen(cmd,stdin=subprocess.PIPE) as p:
        for i in range(round(start*60),round(end*60)):
            frame=film.compose(5,i/60)
            p.stdin.write(frame.constBits())
    if p.returncode: raise SystemExit(p.returncode)
    print(len(film.checks),'frames',path)
    stats=json.loads(subprocess.check_output(['ffprobe','-v','error','-count_frames','-show_streams','-of','json',str(path)]))
    video,audio=stats['streams']
    assert int(video['nb_read_frames'])==420 and abs(float(audio['duration'])-7)<.01
if __name__=='__main__':render()
