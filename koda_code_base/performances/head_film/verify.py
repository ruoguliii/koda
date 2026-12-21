"""Decode both deliverables, verify time bases, chapters, audio and English titles."""
from pathlib import Path
import subprocess, json, re

HERE=Path(__file__).resolve().parent
checks=json.loads((HERE/'render_log.json').read_text())
assert checks['identical_reference_frames']==336
assert checks['frames']==2418 and checks['fps']==60
assert not re.search(r'[\u3400-\u9fff]',(HERE/'graphics.py').read_text(encoding='utf8'))
for h in (2160,1080):
    path=HERE/f'KODA_Head_Mechanisms_{h}p60.mp4'
    cmd=['ffprobe','-v','error','-count_frames','-show_chapters','-show_streams','-show_format','-of','json',str(path)]
    result=subprocess.run(cmd,check=True,capture_output=True)
    if result.stderr:raise RuntimeError(result.stderr.decode())
    desc=json.loads(result.stdout)
    v,a=desc['streams'][:2]
    assert v['codec_name']=='h264' and a['codec_name']=='aac'
    assert v['height']==h and v['width']==16*h//9
    assert v['r_frame_rate']=='60/1' and int(v['nb_read_frames'])==2418
    assert abs(float(v['duration'])-40.3)<.001 and abs(float(a['duration'])-40.3)<.025
    assert int(a['channels'])==2 and int(a['sample_rate'])==48000
    assert len(desc['chapters'])==len(checks['chapters'])
    for actual,(start,title) in zip(desc['chapters'],checks['chapters']):
        assert actual['tags']['title']==title and abs(float(actual['start_time'])-start)<.001
    print(path.name, 'OK', v['width'],v['height'],v['nb_read_frames'],'frames',a['duration'],'s audio',len(desc['chapters']),'chapters',path.stat().st_size,'bytes')
