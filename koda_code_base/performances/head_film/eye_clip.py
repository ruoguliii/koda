"""Standalone version of chapter 06, without the two neighboring dissolves."""
from graphics import *
import subprocess

def render():
    app=init()
    film=Film(1920,2,28,verify_pairs=True)
    start,end=CUTS[5:7]
    path=HERE/'KODA_Eye_Drives_12.6s.mp4'
    cmd=['ffmpeg','-y','-loglevel','error','-f','rawvideo','-pix_fmt','rgba','-s','1920x1080',
         '-framerate','60','-i','pipe:0','-ss',str(start),'-t','12.6','-i',str(HERE/'soundtrack_v3.wav'),
         '-vf','scale=in_range=full:out_range=tv:out_color_matrix=bt709:flags=bicubic+accurate_rnd,format=yuv420p',
         '-color_range','tv','-colorspace','bt709','-color_trc','bt709','-color_primaries','bt709',
         '-af','afade=t=in:d=0.065,afade=t=out:st=12.48:d=0.12',
         '-metadata','title=KODA | Eye expression mapping | Front and side','-c:v','libx264','-preset','fast',
         '-crf','15','-g','60','-c:a','aac','-b:a','224k','-movflags','+faststart',str(path)]
    with subprocess.Popen(cmd,stdin=subprocess.PIPE) as p:
        for i in range(round(start*60),round(end*60)):
            frame=film.compose(5,i/60)
            p.stdin.write(frame.constBits())
    if p.returncode: raise SystemExit(p.returncode)
    print(len(film.checks),'frames',path)
    film.verify_panels()
    verification_sheet(path)

def verification_sheet(path):
    stats=json.loads(subprocess.check_output(['ffprobe','-v','error','-count_frames','-show_streams','-of','json',str(path)]))
    video,audio=stats['streams']
    assert int(video['nb_read_frames'])==756 and abs(float(audio['duration'])-12.6)<.01
    assert video['width']==1920 and video['height']==1080 and video['r_frame_rate']=='60/1'
    selection=("[0:v]split=2[a][b];[a]select='eq(n,66)+eq(n,138)+eq(n,275)',scale=832:468:flags=lanczos,tile=1x3:padding=4:color=0x536478[l];[b]select='eq(n,486)+eq(n,558)+eq(n,695)',scale=832:468:flags=lanczos,tile=1x3:padding=4:color=0x536478[r];[l][r]hstack")
    subprocess.run(['ffmpeg','-y','-v','error','-i',str(path),'-filter_complex',selection,
                    '-frames:v','1','-q:v','2',str(HERE/'KODA_Eye_sequence.jpg')],check=True)
if __name__=='__main__':render()
