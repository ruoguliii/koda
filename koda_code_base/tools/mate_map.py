"""Account for each SW mate, including suppressed and unresolved references."""
import csv
from collections import Counter
import json
from pathlib import Path
from check_motion import table
from verify import read,report
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'checks'
def trace():
    leg=read('leg_kin')
    physical={r['mate'] for r in leg['pose_constraints']}
    eyes={r['mate']:r for r in table('eye_mates',OUT)}
    unresolved={r['Mate'] for r in table('external') if r['NullReference']=='True'}
    rank=json.loads((OUT/'leg_rank.json').read_text(encoding='utf8'))
    assert unresolved==set(rank['unassigned_root_face_mates'])
    members={(r['layer'],r['component']):r['body'] for r in table('instances',OUT) if r['piece'] in ('case','whole')}
    members['head','Koda-A5D-Eyes-R5-1']='neck_pitch'
    def group(s,n):
        if s=='top' and n.startswith('Koda-H6R5-1'):return 'torso'
        if s=='h6' and '/' in n:return members[{'Yaw':'yaw','Neck':'neck','Head':'head','Jaw':'jaw'}[n.split('Unit')[0].split('-')[-1]],n.split('/')[-1]]
        if s=='eyes' and n in read_eye:return 'neck_pitch' if read_eye[n]=='head' else read_eye[n]
        if n=='Koda_ReadOnly_Extract':return 'world'
        return members.get((s,n),'')
    read_eye=read('eye_kin')['groups']
    data=[]
    for s in ['top','h6','yaw','neck','head','jaw','eyes']:
        for r in table(s+'_mates'):
            n=r['Name']; t=r['Type']
            a=group(s,r['Ref1']);b=group(s,r['Ref2'])
            kind='rigid'
            if r['Suppressed']=='True':kind='suppressed'
            elif s=='top':
                if n in unresolved:kind='null_reference';a=b=''
                elif n in physical:kind='leg_pose_released'
                elif n in rank['neck_attachment']:kind='mount_spin_removed'
                elif 'world' in [a,b]:kind='torso_datum'
                elif a!=b:kind='hinge' if t=='1' else 'seat_or_distance'
            elif s=='h6':
                kind={'1':'hinge','0':'seat_or_distance','16':'rigid','6':'jaw_limit'}[t]
            elif s=='eyes':
                kind=eyes[n]['representation']
            if kind not in ('null_reference','suppressed'):
                assert a and b,(s,n,r['Ref1'],r['Ref2'])
                if kind=='rigid':assert a==b,(s,n,a,b)
            data.append(dict(layer=s,mate=n,type=t,active_SW=r['Suppressed']=='False',handling=kind,
                ref_A=r['Ref1'],ref_B=r['Ref2'],carrier_A=a,carrier_B=b,lock_rotation=r['LockRotation']))
    assert len(data)==1017 and len(unresolved)==18
    with (OUT/'mate_map.tsv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(data[0]),delimiter='\t')
        w.writeheader();w.writerows(data)
    stats=dict(total=len(data),by_handling=dict(Counter(r['handling'] for r in data)))
    report('mate_counts',stats);print(stats)
if __name__=='__main__':trace()

