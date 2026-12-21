from scenes import *
e=Engine(320,1,5)
samples=[]
for a in e.parts:
    if a.group=='base':continue
    m=e.m;k=a.k
    x=m.mesh_vert[m.mesh_vertadr[k]:m.mesh_vertadr[k]+m.mesh_vertnum[k]:max(1,m.mesh_vertnum[k]//600)]
    samples.append((a.i,x))
for t in np.r_[np.arange(2.50,5.53,.1),np.arange(26.2,27.99,.1)]:
    r,d=full(e,t,t>20)
    pos=e.d.geom_xpos*1e3+e.moves
    R=e.d.geom_xmat.reshape(-1,3,3)
    xy=d.cam.project(np.vstack([1000*x@R[i].T+pos[i] for i,x in samples]))
    print('%.2f'%(t),np.round(np.r_[np.min(xy,axis=0),np.array([1920,1080])-np.max(xy,axis=0)]).astype(int))
