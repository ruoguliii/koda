"""Rebuild both MJCFs and verify them from the local CAD snapshot. No SOLIDWORKS required."""
import os
from pathlib import Path
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1]
if __name__=='__main__':
    (ROOT/'checks').mkdir(exist_ok=True)
    def run(script,*args):
        print(f'Running {script}',flush=True)
        subprocess.run([sys.executable,'-B',str(ROOT/'tools'/(script+'.py')),*args],
                       check=True,cwd=ROOT,env=dict(os.environ,PYTHONUTF8='1'))
    for name in ('leg_kin','eye_kin','ak_phase','servo_phase','build','mate_map','verify','check_motion'):
        run(name)
    if '--render' in sys.argv:
        run('pose','--png','checks/Koda.png')
        run('pose','--key','inspection','--png','checks/inspection.png')

