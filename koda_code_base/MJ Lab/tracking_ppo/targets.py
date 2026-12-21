"""Reproducible target paths. No future trajectory samples enter the state."""
import torch
from task import DT, DEG, ORIGIN, workspace

T = 500
MIX = (.20, .25, .20, .15, .15, .05)  # stationary, jump, line, sine, smooth, reversal


def paths(n, device, gen=None):
    def rand(*shape):
        return torch.rand(*shape,device=device,generator=gen)
    t = torch.arange(T, device=device)[:,None]*DT
    kinds = torch.bucketize(rand(n),torch.tensor(MIX,device=device).cumsum(0))
    knots = rand(11,n,3)
    floor = rand(11,n)<.10
    knots[...,0] = torch.where(floor,.82+.18*knots[...,0],knots[...,0])
    knots[...,2] = torch.where(floor,0.,knots[...,2])
    # Constant-distance interpolation in Cartesian space, then project to the cone.
    xyz = workspace(knots)
    duration = 1.15+1.25*rand(n)
    phase = t/duration+rand(n)*.5
    seg = phase.long()
    idx = torch.arange(n, device=device)
    a, b = xyz[seg,idx], xyz[seg+1,idx]
    factor = phase.frac()
    factor = torch.where(kinds==4, factor.square()*(3-2*factor),factor)
    start, end = xyz[:1], xyz[1:2]
    periodic = (kinds==3)|(kinds==5)
    a,b = torch.where(periodic[None,:,None],start,a), torch.where(periodic[None,:,None],end,b)
    factor = torch.where(kinds==3, .5-.5*torch.cos(torch.pi*phase),factor)
    factor = torch.where(kinds==5, 1-(1-phase.remainder(2)).abs(),factor)
    goal = torch.lerp(a,b,factor[...,None])
    goal = torch.where((kinds==1)[None,:,None],a,goal)
    goal = torch.where((kinds==0)[None,:,None],start,goal)
    origin = goal.new_tensor(ORIGIN)
    x,y,z = (goal-origin).unbind(-1)
    r = torch.hypot(x,y)
    rr = r.clamp(.82,1.85)
    z = z.clamp(-.267949192*rr,.212556561*rr)
    goal = origin+torch.stack((x*rr/r,y*rr/r,z),2)
    # Uniform time scaling would change the number of turns. Shrink only paths
    # above 0.8 m/s about an interior point, preserving continuity at knots.
    peak = torch.linalg.vector_norm(goal.diff(dim=0), dim=-1).amax(0)/DT
    scale = torch.where(kinds<=1,1.,(.8/peak.clamp_min(.001)).clamp_max(1.))
    goal = torch.lerp(origin+goal.new_tensor([1.3,0.,0.]),goal,scale[None,:,None])
    # Exogenous eyelid commands with the animation library's timing.
    lengths = t.new_tensor([.23,.19,.31,.33,.19,.26,.27])[(rand(7,n)*7).long()]
    ends = (lengths + 1.3 + 2.2*rand(7,n)).cumsum(0)
    ix = torch.searchsorted(ends.T.contiguous(),t.T.expand(n,T).contiguous()).T.clamp_max(6)
    frac = (ends[ix,idx]-t)/lengths[ix,idx]
    c = (torch.minimum(frac,1-frac)/.4).clamp(0,1)
    return goal, c.square()*(3-2*c), kinds

