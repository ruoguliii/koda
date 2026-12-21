"""Two-layer Koda periocular membrane in the CAD V10 frames.

Use EyeCloth(model).update(data) AFTER solving the linkage and mj_forward.
All input meshes are copied at construction, never written. Public vertices
and landmarks are in metres. Internal mechanics use mm, N, kg and seconds.
The 24 material attachments are established once at CAD zero, not re-picked.
"""
from dataclasses import dataclass
from functools import lru_cache
import numpy as np
from scipy.sparse import coo_matrix, diags
from scipy.sparse.linalg import splu
import mujoco as mj

R = 106.70                 # seat radius of terminal shoes, not globe radius
CENTRE = np.array([0., 12.5])
THROAT = np.array([50.6, 34.3])
CLAMP = np.array([71.5, 50.5])
N, H = 56, 6               # azimuths, rows from rolled lip through clamp
P = np.r_[24:0:-4, 32:56:4]  # U1..U6, D1..D6, nasal to temporal
EPS = 1.e-10
_PAIR_A, _PAIR_B = np.triu_indices(N,k=2)

@dataclass(frozen=True)
class ClothMaterial:
    """Effective tangent parameters. Defaults are estimates, not coupon data."""
    stretch: float = .28     # N/mm, effective membrane spring
    shear: float = .085      # N/mm, both bias families
    bend: float = .045       # N/mm, discrete second difference
    hem: float = 5.0         # rolled edge reinforcement factor
    cuff_bias: float = 8.0   # N/mm, rolled return transverse stiffness
    cuff_bend: float = 4.0   # N/mm, rolled return curvature stiffness
    cuff_tangent: float = 2.0  # N/mm, circumferential reinforcement
    density: float = 1.55    # kg/m^2, membrane + knit
    damping: float = 55.0    # s^-1, velocity loss in dynamic mode
    iterations: int = 14

    def __post_init__(self):
        if min(self.stretch, self.shear, self.bend, self.hem, self.cuff_bias, self.cuff_bend,
               self.cuff_tangent, self.density) <= 0:
            raise ValueError("Membrane stiffness, reinforcement and density must be positive")
        if self.damping < 0 or self.iterations < 1:
            raise ValueError("Invalid membrane damping or iteration count")


def _length(a):
    return np.sqrt(np.einsum("...j,...j->...", a, a))


def _crossings(loop):
    """Transverse self intersections of the simulated XZ lip polygon."""
    p = loop[:,[0,2]]
    d = np.roll(p,-1,axis=0)-p
    a,b = _PAIR_A,_PAIR_B
    u,v,g = d[a],d[b],p[b]-p[a]
    def cross(q,r):
        return q[:,0]*r[:,1]-q[:,1]*r[:,0]
    area = cross(u,v)
    s = cross(g,v)*np.sign(area)
    t = cross(g,u)*np.sign(area)
    return np.count_nonzero((s>EPS)&(s<abs(area)-EPS)&(t>EPS)&(t<abs(area)-EPS))


def _project(q, radii=R):
    """Radial constraint against the concentric support, keeping X/Z projection."""
    q[:, 1] = -np.sqrt(np.maximum(radii**2-q[:, 0]**2-q[:, 2]**2, 0))
    return q


def _grid(pads):
    # The angular coordinate is measured in the undeformed ellipsoidal opening.
    # Interpolate *rest material coordinates only* between measured attachments.
    r = (pads[:, (0, 2)]-CENTRE)/THROAT
    angles = np.arctan2(r[:, 1], r[:, 0]) % (2*np.pi)
    order = P.argsort()
    cols = np.arange(N)
    ray = np.interp(cols, np.r_[0, P[order], N], np.r_[0.,angles[order],2*np.pi])
    c = np.column_stack([np.cos(ray), np.sin(ray)])*THROAT
    mid = np.interp(cols, P, _length(r), period=N)
    ext = 1/_length(c/CLAMP)
    radial = np.vstack([np.ones(N), np.linspace(mid, ext, H-1)])
    q = np.zeros((H*N, 3))
    q[:, (0, 2)] = (CENTRE+radial[..., None]*c).reshape(-1, 2)
    _project(q)
    q[N+P] = pads
    # The terminal shoes follow near-constant X meridians. Align the
    # reinforced return with them, leaving some flare at the corners.
    end = np.arccos(np.clip(pads[:,0]/THROAT[0], -1, 1))
    end[6:] = 2*np.pi-end[6:]
    hem = .15*ray+.85*np.interp(cols, np.r_[0,P[order],N],
                                np.r_[0., end[order], 2*np.pi])
    q[:N,0] = THROAT[0]*np.cos(hem)
    q[:N,2] = CENTRE[1]+THROAT[1]*np.sin(hem)
    _project(q[:N])
    return q, ray, mid, hem



def _spline(uv):
    i = np.floor(uv).astype(int)
    j = (i[:,None]+np.arange(-1,3))%N
    s = uv-i
    a = np.column_stack([-.5*s*(1-s)**2,1+s*s*(1.5*s-2.5),s*(.5+s*(2-1.5*s)),-.5*s*s*(1-s)])
    b = np.column_stack([-.5+2*s-1.5*s*s,s*(4.5*s-5),.5+s*(4-4.5*s),-s+1.5*s*s])
    return j,a,b
def _embedding(v,b):
    # Invert the curved rest chart. Recovering each vertex's material
    # coordinates once avoids drift as shoes slide and the head turns.
    ray,mid,hem=b.ray,b.mid,b.hem
    r=(v[:,(0,2)]-CENTRE)/THROAT
    theta=np.arctan2(r[:,1],r[:,0])%(2*np.pi)
    u=np.interp(theta,np.r_[ray,2*np.pi],np.arange(N+1))
    j,a,_=_spline(u)
    p=(mid[j]*a).sum(1)
    rho=_length(r)
    e=rho/_length(r*THROAT/CLAMP)
    t=np.where(rho<p,(rho-1)/(p-1),(H-2)*(rho-p)/(e-p))+1
    u0=np.interp(theta,np.r_[hem,2*np.pi],np.arange(N+1))
    u+=np.clip(1.-t,0.,1.)*(u0-u)
    idx=np.flatnonzero(rho<p+.01)
    xy=v[idx][:,[0,2]]
    u1=u[idx];t1=t[idx]
    grid=b.rest[:,[0,2]]
    for _ in range(6):
        j,a,da=_spline(u1)
        D=grid[j+N]-grid[j]
        G=grid[j]+t1[:,None,None]*D
        x=np.einsum('ij,ijk->ik',a,G)
        du=np.einsum('ij,ijk->ik',da,G)
        dt=np.einsum('ij,ijk->ik',a,D)
        jac=np.stack([du,dt],2)
        step=np.linalg.solve(jac,(xy-x)[...,None])[...,0]
        u1+=np.clip(step[:,0],-.5,.5);t1+=np.clip(step[:,1],-.5,.5)
    u[idx]=u1;t[idx]=t1
    t=np.clip(t,0,H-1)
    j,a,_=_spline(u)
    level=np.minimum(t.astype(int),H-2)
    s=(t-level)[:,None]
    rr=np.repeat(np.arange(len(v)),8)
    cc=(level[:,None]*N+np.column_stack([j,j+N])).ravel()
    w=np.column_stack([a*(1-s),a*s]).ravel()
    return coo_matrix((w,(rr,cc)),shape=(len(v),N*H)).tocsr()

class _SkinTransfer:
    """A persistent barycentric weld from shoe to the original CAD triangles."""
    def __init__(self, q, f, homes):
        # Only the inner skin, away from the rolled wall and outside flange.
        v = q[f]
        f = f[np.max(abs(_length(v)-R),axis=1)<.16]
        a,b,c = q[f][:,:,[0,2]].transpose(1,0,2)
        M = np.stack([b-a,c-a],1)
        d = homes[:,None,[0,2]]-a[None]
        st = np.einsum('nki,kij->nkj',d,np.linalg.pinv(M))
        bary = np.concatenate([1-st.sum(2,keepdims=True),st],2)
        chosen = bary.min(2).argmax(1)
        coeff = bary[np.arange(12),chosen]
        if coeff.min() < -1.e-5:
            raise ValueError("Attachment is off the CAD skin. Re-check the shoe definitions.")
        faces = f[chosen]
        self.A = coo_matrix((coeff.ravel(),(np.arange(12).repeat(3),faces.ravel())),
                            shape=(12,len(q))).tocsr()
        self.rest = self.A @ q
        # Smooth minimum-norm correction K A' (A K A')^-1 over a local
        # footprint. Taper towards the rolled lip so the edge can move freely.
        tr = (_length((q[:,[0,2]]-CENTRE)/THROAT)-1)*THROAT[1]
        taper = np.clip((tr-.8)/5,0.,1.)
        influence = np.empty((len(q),12))
        for j,g in enumerate(faces):
            # Compact Wendland C2 kernel with a 9 mm support. Applying
            # the taper to both arguments gives a symmetric kernel metric.
            u = _length(q[:,None,[0,2]]-q[g][:,[0,2]][None])/9.
            kernel = np.maximum(1.-u,0.)**4*(4*u+1)
            influence[:,j] = taper * (kernel @ (coeff[j]*taper[g]))
        self.B = coo_matrix(influence @ np.linalg.inv(self.A @ influence)).tocsr()
        self.ids = np.unique(self.A.indices)
        self.local = self.A[:,self.ids].toarray()
        self.dual = self.local.T @ np.linalg.inv(self.local @ self.local.T)

    def correct(self,x,target):
        x += self.B @ (target - self.A @ x)


class _Layer:
    def __init__(self,m,g,c,T,sheet,d):
        self.k,self.v = _verts(m,g)
        transform = _rot(d,[g])[0].T @ T
        self.rot = transform.T*.001
        q = self.v.astype(float)*1000 @ transform + (1000*d.geom_xpos[g]-c) @ T
        mobile = _length((q[:,[0,2]]-CENTRE)/CLAMP)<1.
        self.idx = np.flatnonzero(mobile)
        self.q = q = q[mobile]
        self.radii = _length(q)
        self.weights = _embedding(q,sheet)
        a = m.mesh_faceadr[self.k]
        faces = m.mesh_face[a:a+m.mesh_facenum[self.k]]
        lookup = np.full(len(self.v),-1)
        lookup[self.idx] = np.arange(len(self.idx))
        f = lookup[faces]
        f = f[(f>=0).all(1)]
        self.weld = None
        if m.mesh(self.k).name.endswith("_Skin"):
            self.weld = _SkinTransfer(q,f,sheet.rest[sheet.pin])
        # Signed projected areas only make sense on the spherical panels.
        # Walls of the return run almost along Y and do not have this chart.
        a,b,c = q[f].transpose(1,0,2)
        normal = np.cross(b-a,c-a)
        use = (np.abs(normal[:,1])>1.e-4)&(abs((normal*a).sum(1))>.7*_length(normal)*R)
        self.f = f[use]
        self.det0 = -normal[use,1]
        self.reset()

    def reset(self):
        self.weld_error = np.zeros(12)
        self.flips = 0
        self.flipped_mm2 = 0.

    def _barrier(self,q,window=4):
        # Compact local area projection in the nullspace of the twelve welds.
        # Protect the original, occasionally very slender CAD triangles.
        x = q[:,[0,2]]
        i,j,k = self.f.T
        weld = self.weld
        recent = []
        best = np.inf
        best_x = x
        best_det = self.det0
        for step in range(65):
            a,c = x.T
            det = (a[j]-a[i])*(c[k]-c[i])-(a[k]-a[i])*(c[j]-c[i])
            bad = np.flatnonzero(det/self.det0<.025)
            score = np.sum(np.maximum(0.,.025-det[bad]/self.det0[bad])*abs(self.det0[bad]))
            if score < best:
                best,best_x,best_det = score,x.copy(),det
            if not len(bad) or step==64 or len(bad)>280:
                break
            # Keep recently active cells to avoid alternating inversions.
            recent = (recent+[bad])[-window:]
            bad = np.unique(np.concatenate(recent))
            active = self.f[bad]
            pool,sub = np.unique(active,return_inverse=True)
            a,b,c = x[active].transpose(1,0,2)
            grad = np.stack([b-c,c-a,a-b],1)[:,:,[1,0]]
            grad[:,:,1] *= -1
            J = np.zeros((len(active),len(pool),2))
            J[np.arange(len(active))[:,None],sub.reshape(-1,3)] = grad
            J = J.reshape(len(active),-1)
            C = J@J.T
            C.flat[::len(active)+1] += .0002
            correction = (np.linalg.solve(C,.1*self.det0[bad]-det[bad])@J).reshape(-1,2)
            if weld:
                prev = x[weld.ids]
            x[pool] += np.clip(correction,-3,3)
            if weld:
                x[weld.ids] -= weld.dual@(weld.local@(x[weld.ids]-prev))
        if window==4 and np.any(best_det*self.det0<0):
            # An isolated sliver at the CAD return can converge better with
            # fewer adjacent triangles in the local projection.
            self._barrier(q,window=2)
            if self.flipped_mm2 <= abs(self.det0[best_det*self.det0<0]).sum()*.5:
                return
        q[:,[0,2]] = best_x
        det = best_det
        self.flips = np.count_nonzero(det*self.det0<0)
        self.flipped_mm2 = abs(self.det0[det*self.det0<0]).sum()*.5

    def deform(self,disp,vertices,target):
        x = _project(self.q+self.weights @ disp,self.radii)
        if self.weld:
            self.weld.correct(x,target)
        self._barrier(x)
        _project(x,self.radii)
        if self.weld:
            self.weld.correct(x,target)
        vertices[self.idx] = self.v[self.idx]+(x-self.q) @ self.rot
        if self.weld:
            actual = self.weld.rest+(self.weld.A @ (vertices[self.idx]-self.v[self.idx])) @ np.linalg.inv(self.rot)
            self.weld_error = _length(actual-target)

def _difference(stencils, coefficients):
    n, k = stencils.shape
    return coo_matrix((np.tile(coefficients, n),
                       (np.repeat(np.arange(n), k), stencils.ravel())),
                      shape=(n,H*N)).tocsr()


class _Membrane:
    """Local/global implicit projective dynamics, with Dirichlet elimination."""
    def __init__(self, pads, material):
        self.mat = mat = material
        self.rest, self.ray, self.mid, self.hem = _grid(pads)
        self.pin = N+P
        self.free = np.setdiff1d(np.arange(N*(H-1)), self.pin)
        ids = np.arange(N*H).reshape(H,N)
        a, b = ids[:-1], ids[1:]
        c, e = np.roll(a,-1,1), np.roll(b,-1,1)
        self.tri = np.vstack([np.stack([a,b,e],-1).reshape(-1,3),
                                 np.stack([a,e,c],-1).reshape(-1,3)])
        self.area = self._areas(self.rest)
        mass = np.bincount(self.tri.ravel(), np.repeat(self.area/3, 3))
        self.mass = mat.density*1.e-6*mass
        # Tension in both yarn directions, two diagonals resisting in-plane shear.
        self.i = np.concatenate([a,a,a,c]).ravel()
        self.j = np.concatenate([c,b,e,b]).ravel()
        self.length = self._lengths(self.rest)
        D = _difference(np.column_stack([self.i,self.j]), [1.,-1.])
        k = np.repeat([mat.stretch, mat.stretch, mat.shear, mat.shear], a.size)
        k[:N] *= mat.hem
        self.k = k
        # Discrete curvature change on the moulded, initially spherical membrane.
        L = _difference(np.vstack([
            np.stack([np.roll(a,1,1),a,c],-1).reshape(-1,3),
            np.stack([ids[:-2],ids[1:-1],ids[2:]],-1).reshape(-1,3)]),
            [1., -2., 1.])
        bend = np.full(L.shape[0], mat.bend)
        bend[:N] *= mat.hem
        self.L, self.bend = L, bend
        self.A = (D.T @ diags(k) @ D + L.T @ diags(bend) @ L).tocsc()
        # Directional displacement differences model the moulded return
        # and laminate next to the shoes, in the head-fixed material frame.
        hoop = ids[:2]
        cross = _difference(hoop.T,[1.,-1.])
        turn = _difference(np.stack([np.roll(hoop,-1,1),hoop,np.roll(hoop,1,1)],
                                    -1).reshape(-1,3),[1.,-2.,1.])
        tangent = _difference(np.stack([np.roll(hoop,-1,1),hoop],-1).reshape(-1,2),[1.,-1.])
        bias = np.full(N,float(mat.cuff_bias))
        bias[P] *= 2.
        self.cuff = (cross.T @ diags(bias) @ cross + turn.T @ turn*mat.cuff_bend
                     + tangent.T @ tangent*mat.cuff_tangent).tocsc()
        self.A = (self.A+self.cuff).tocsc()
        self.scatter = (D.T @ diags(k))[self.free].tocsr()
        self.cross = self.A[self.free][:,self.pin].toarray()
        self.edge0 = self.rest[self.i]-self.rest[self.j]
        self.warm = self._factor(0).solve(-self.cross)
        self.upper = np.arange(1,N//2)
        self.lower = N-self.upper
        self.mobile = np.zeros((N*H,1))
        self.mobile[self.free] = 1.
        self.det0 = self._det(self.rest[:,[0,2]])
        self.reset()

    def _det(self, q):
        i,j,k = self.tri.T
        a,c = q.T
        return (a[j]-a[i])*(c[k]-c[i])-(a[k]-a[i])*(c[j]-c[i])

    def _rim_contact(self,p):
        # Sticking opposed lip segments at near closure: approach a common
        # projected abscissa as the local gap falls below the rolled width.
        a,b = self.upper,self.lower
        gap = p[a,1]-p[b,1]
        share = .5*np.clip((2.4-gap)/1.2,0.,1.)*(p[a,0]-p[b,0])
        p[a,0] -= share
        p[b,0] += share
        overlap = .5*np.maximum(0.,.38-gap)
        p[a,1] += overlap
        p[b,1] -= overlap

    def _contact(self,x):
        # Active-set area barrier. Project violated triangles using a
        # regularized minimum-norm correction, keeping clamp and shoes fixed.
        # This limits element inversion; it is not general self-collision.
        p = x[:,[0,2]]
        self._rim_contact(p)
        for _ in range(18):
            det = self._det(p)
            bad = np.flatnonzero(det < .12*self.det0)
            if not len(bad):
                break
            tri = self.tri[bad]
            a,b,c = p[tri].transpose(1,0,2)
            grad = np.stack([b-c,c-a,a-b],1)[:,:,[1,0]]
            grad[:,:,1] *= -1
            grad *= self.mobile[tri]
            J = np.zeros((len(tri),len(x),2))
            J[np.arange(len(tri))[:,None],tri] = grad
            J = J.reshape(len(tri),-1)
            A = J@J.T
            A.flat[::len(tri)+1] += .80
            step = np.linalg.solve(A, .13*self.det0[bad]-det[bad])
            p += (step@J).reshape(-1,2)
            self._rim_contact(p)
        x[:,[0,2]] = p
        _project(x)

    def reset(self):
        self.x = self.rest.copy()
        self.v = np.zeros_like(self.x)
        self.residual = 0.

    def _areas(self, x):
        a,b,c = x[self.tri].transpose(1,0,2)
        return _length(np.cross(b-a,c-a))*.5

    def _lengths(self, q):
        return _length(q[self.i]-q[self.j])

    @lru_cache(6)
    def _factor(self, dt):
        A = self.A[self.free][:,self.free]
        if dt:
            # N = kg * (mm/s²) / 1000
            A = A + diags(.001*self.mass[self.free]/dt**2)
        return splu(A.tocsc())

    def solve(self, target, dt):
        r, f = self.rest, self.free
        disp = target-r[self.pin]
        rhs = -self.cross @ disp
        if dt:
            pred = self.x[f] + (dt*np.exp(-self.mat.damping*dt))*self.v[f]
            rhs += (.001*self.mass[f,None]/dt**2)*(pred-r[f])
            x = self.x.copy()
            x[f] = pred
        else:
            # Static poses always start at the same linearized equilibrium,
            # including after reset or a different order of slider actions.
            x = r.copy()
            x[f] += self.warm @ disp
        x[self.pin] = target
        factor = self._factor(dt)
        for _ in range(self.mat.iterations):
            edge = x[self.i]-x[self.j]
            edge *= (self.length/np.maximum(_length(edge), EPS))[:,None]
            z = r[f]+factor.solve(rhs+self.scatter @ (edge-self.edge0))
            old = x[f]
            x[f] = z
            # Opposing free lip nodes have unilateral contact in the V10
            # projection. Do not displace the pad or the fixed flange.
            overlap = .5*np.maximum(0.,.30-x[self.upper,2]+x[self.lower,2])
            x[self.upper,2] += overlap
            x[self.lower,2] -= overlap
            _project(x)
            x[self.pin] = target
        self.residual = float(_length(x[f]-old).max())
        self._contact(x)
        x[self.pin] = target
        if dt:
            self.v = (x-self.x)/dt
        else:
            self.v.fill(0.)
        self.x = x

    def metrics(self):
        q = self.x
        stretch = self._lengths(q)-self.length
        bend = self.L @ (q-self.rest)
        energy = .0005*(self.k @ (stretch**2) + self.bend @ _length(bend)**2)
        disp = q-self.rest
        energy += .0005*np.sum(disp * (self.cuff @ disp))
        a,b,c = q[self.tri].transpose(1,0,2)
        folded = np.count_nonzero(np.einsum('ij,ij->i',np.cross(b-a,c-a),a) < 0)
        pads = q[self.pin]
        return dict(energy_j=energy, strain=stretch/self.length, area_ratio=self._areas(q)/self.area,
                    reversed_faces=folded, min_pad_z_gap_mm=(pads[:6,2]-pads[6:,2]).min(),
                    solver_delta_mm=self.residual)


def _rot(d, ids):
    return d.geom_xmat[ids].reshape(-1,3,3)


def _verts(m, g):
    k = int(m.geom_dataid[g])
    a = m.mesh_vertadr[k]
    return k, m.mesh_vert[a:a+m.mesh_vertnum[k]].copy()


class _Eye:
    def __init__(self,m,d,prefix,material):
        pose = d.body("neck_pitch")
        self.head = pose.id
        self.base = pose.xmat.reshape(3,3).copy()
        self.origin = 1000*pose.xpos
        self.centre = C = 1000*d.body(prefix+"_Gaze_Yaw").xpos
        X = d.xaxis[m.joint(prefix+"_Blink_Upper").id]
        Z = d.xaxis[m.joint(prefix+"_Gaze_Yaw").id]
        self.frame = T = np.column_stack([X if prefix=="A" else -X, np.cross(Z,X),Z])
        names = [prefix+"_"+r+str(j) for r in "UD" for j in range(1,7)]
        pads, fabrics = {}, []
        for g,k in enumerate(m.geom_dataid):
            if k < 0 or m.geom_type[g] != mj.mjtGeom.mjGEOM_MESH:
                continue
            name = m.mesh(k).name
            parent = m.body(m.geom_bodyid[g]).name
            if name.endswith("Pad") and parent in names:
                pads[parent] = g
            if name.endswith(("_A4D3_Skin","_Knit")) and parent=="neck_pitch":
                if np.linalg.norm(d.geom_xpos[g]*1000-C)<125:
                    v = _verts(m,g)[1]
                    q = (v*1000 @ _rot(d,[g])[0].T + 1000*d.geom_xpos[g]-C) @ T
                    if abs(np.median(_length(q))-107)<3:
                        fabrics.append(g)
        if len(fabrics)!=2 or len(pads)!=12:
            raise ValueError(f"{prefix}: expected two CAD layers and 12 bonded pads, got {fabrics}, {pads}")
        self.pads = np.array([pads[n] for n in names])
        # Select the actual exterior spherical face. Its centre is stored
        # permanently in the moving pad's compiled rigid mesh frame.
        anchors = []
        for g in self.pads:
            _,v = _verts(m,g)
            p = (v.astype(float)*1000 @ _rot(d,[g])[0].T + 1000*d.geom_xpos[g]-C) @ T
            face = p[np.abs(_length(p)-R)<.01]
            if len(face)<4:
                raise ValueError(f"{m.mesh(m.geom_dataid[g]).name}: missing R106.70 bond face")
            u = .5*(face.max(0)+face.min(0))
            anchors.append(u*(R/np.linalg.norm(u)))
        self.home = np.array(anchors)
        self.local = np.einsum("ij,ijk->ik",self.home @ T.T+C-1000*d.geom_xpos[self.pads],
                               _rot(d,self.pads))
        self.membrane = _Membrane(self.home, material)
        self.layers = {}
        for g in fabrics:
            layer = _Layer(m,g,C,T,self.membrane,d)
            self.layers[layer.k] = layer
            if layer.weld:
                self.skin = layer
                self.bond = np.einsum("ij,ijk->ik",
                    layer.weld.rest @ T.T+C-1000*d.geom_xpos[self.pads], _rot(d,self.pads))
        self.reset()

    def reset(self):
        self.membrane.reset()
        self.vertices = {k:v.v.copy() for k,v in self.layers.items()}
        for layer in self.layers.values():
            layer.reset()
        self.valid = True
        self.rim_crossings = 0
        self.targets = self.home.copy()
        self.dynamic = False

    def update(self,d,dt):
        current = d.xmat[self.head].reshape(3,3) @ self.base.T
        self.A = current @ self.frame
        self.B = current @ (self.centre-self.origin)+1000*d.xpos[self.head]
        pad_world = (np.einsum("ijk,ik->ij",_rot(d,self.pads),self.local)
                     +1000*d.geom_xpos[self.pads])
        target = (pad_world-self.B) @ self.A
        if not dt:
            if not self.dynamic and np.max(np.abs(target-self.targets))<1.e-8:
                return self.vertices
            if np.max(np.abs(target-self.home))<1.e-8:
                self.reset()
                return self.vertices
        if abs(_length(target)-R).max()>.025:
            raise ValueError("Shoe left the V10 support. Check linkage and mj_forward.")
        self.membrane.solve(target,dt)
        self.targets = target
        self.dynamic = bool(dt)
        disp = self.membrane.x-self.membrane.rest
        # Preserve the CAD rolled lip and the varying knit thickness on the
        # curved substrate, including coincident vertices on material seams.
        bonded = (np.einsum("ijk,ik->ij", _rot(d,self.pads),self.bond)
                  +1000*d.geom_xpos[self.pads]-self.B) @ self.A
        for k,layer in self.layers.items():
            layer.deform(disp,self.vertices[k],bonded)
        self.rim_crossings = _crossings(self.membrane.x[:N])
        self.valid = bool(not self.rim_crossings and (target[:6,2]-target[6:,2]).min()>=3.8
                          and np.all(self.membrane._det(self.membrane.x[:,[0,2]])>0)
                          and all(not layer.flips for layer in self.layers.values()))
        return self.vertices

    def observe(self):
        sheet = self.membrane
        q = sheet.x
        return dict(**sheet.metrics(), valid=self.valid,
                    weld_error_mm=self.skin.weld_error.copy(), rim_crossings=self.rim_crossings,
                    flipped_surface_faces=sum(l.flips for l in self.layers.values()),
                    flipped_surface_mm2=sum(l.flipped_mm2 for l in self.layers.values()),
                    anchors_world_m=(q[sheet.pin] @ self.A.T+self.B)*.001,
                    anchor_error_mm=_length(q[sheet.pin]-self.targets),
                    rim_world_m=(q[:N] @ self.A.T+self.B)*.001,
                    rim_v10_mm=q[:N].copy(), nodes_v10_mm=q.copy(),
                    velocity_v10_mm_s=sheet.v.copy())


class EyeCloth:
    """A per-simulation instance. Calls are independent of GUI or GL.

    Construct before the first write to mesh_vert. update() returns internal
    float32 buffers keyed by mesh id. Copy buffers before retaining past frames.
    With dt omitted, solve a deterministic static inspection pose. With dt in
    seconds, take one implicit step for a time-ordered action sequence.
    """
    def __init__(self, model, material=ClothMaterial()):
        home = mj.MjData(model)
        mj.mj_forward(model,home)
        self.eyes = [_Eye(model,home,s,material) for s in "AB"]
        self.mesh_ids = [i for eye in self.eyes for i in eye.layers]
        if len(set(self.mesh_ids))!=4:
            raise ValueError("The eyes must have independent mesh assets.")
        self.update(home)

    def reset(self):
        for eye in self.eyes:
            eye.reset()

    def update(self, data, dt=None):
        if dt is not None and not 0 < dt <= .05:
            raise ValueError("Use 0 < dt <= 0.05 s, or omit dt for static poses")
        return {k:v for eye in self.eyes for k,v in eye.update(data,dt).items()}

    @property
    def valid(self):
        return all(eye.valid for eye in self.eyes)

    def observation(self, data=None):
        """Stacked observables, first dimension A/B, then U1..6,D1..6 or rim.

        If data is given solve a static pose; omit it after a dynamic update
        to sample without advancing time. Rim starts at the temporal corner,
        traverses the upper edge then the lower edge in the mirrored V10 frame.
        """
        if data is not None:
            self.update(data)
        obs = [eye.observe() for eye in self.eyes]
        return {k:np.stack([row[k] for row in obs]) for k in obs[0]}
