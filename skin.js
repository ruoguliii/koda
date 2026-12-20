// Static and implicit dynamic eye surface solver. The chart uses
// millimetres; vertices remain in the mesh's local coordinates (metres).
// A static edit always starts at rest, playback retains positions and speed.
const vec = n => new Float64Array(n)
const EPS = 1e-10

function unpack(value, bytes) {
  if (Array.isArray(value)) return value.map(v => unpack(v, bytes))
  if (!value || typeof value !== "object") return value
  if ("i" in value && "n" in value) return new Uint16Array(bytes, value.i, value.n)
  if ("f" in value && "n" in value) return new Float64Array(bytes, value.f, value.n)
  return Object.fromEntries(Object.entries(value).map(([k, v]) => [k, unpack(v, bytes)]))
}

export async function createSkin(config, positions) {
  if (![1, 2].includes(config.format)) throw new Error("Unknown KODA eye data format")
  const response = await fetch(new URL("./skin.bin.gz", import.meta.url))
  if (!response.ok) throw new Error("Cannot load skin.bin.gz")
  let bytes = await response.arrayBuffer()
  // Also handle a static host that has already decoded Content-Encoding.
  if (bytes.byteLength !== config.bytes) {
    const stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream("gzip"))
    bytes = await new Response(stream).arrayBuffer()
  }
  if (bytes.byteLength !== config.bytes) throw new Error("Invalid KODA eye data")
  const eyes = unpack(config.eyes, bytes)
  for (const b of eyes) {
    b.angles = vec(b.names.length)
    b.valid = true
    b.strain = 0
    b.columns = config.columns
    b.radius = config.radius
    b.iterations = config.iterations
    b.x = b.rest.slice()
    b.vel = vec(b.rest.length)
    b.damping = config.damping
    b.factors = new Map()
    b.rhs = vec(3 * b.free.length)
    b.solve = vec(b.rhs.length)
    b.edge = vec(b.edge0.length)
    for (const l of b.layers) {
      l.vertices = positions.get(l.id)
      if (l.vertices?.length !== l.count * 3) throw new Error("Eye mesh mismatch")
      l.home = l.vertices.slice()
      l.x = vec(l.q.length)
    }
  }
  return function update(angles, dt = 0) {
    if (dt && (!Number.isFinite(dt) || dt <= 0 || dt > 0.05 || config.format !== 2)) {
      throw new Error("Invalid dynamic skin step or model version")
    }
    const dirty = []
    for (const b of eyes) {
      let changed = false, atRest = true
      for (let t = 0; t < b.names.length; t++) {
        const a = angles[b.names[t]] ?? 0
        if (b.angles[t] !== a) changed = true
        if (a !== 0) atRest = false
        b.angles[t] = a
      }
      if (!changed && !dt && !b.dynamic) continue
      b.dynamic = !!dt
      if (atRest && !dt) {
        for (const l of b.layers) l.vertices.set(l.home)
        b.x.set(b.rest)
        b.vel.fill(0)
        b.valid = true
        b.strain = 0
      } else {
        solveEye(b, dt)
      }
      for (const l of b.layers) dirty.push(l.id)
    }
    return {dirty, valid: eyes.every(b => b.valid), strain: Math.max(...eyes.map(b => b.strain))}
  }
}

function movingPoints(path, angles) {
  const xyz = vec(angles.length * 3)
  for (let k = 0; k < angles.length; k++) {
    const a = angles[k] * Math.PI / 180, c = Math.cos(a) - 1, s = Math.sin(a)
    for (let j = 3*k; j < 3*k+3; j++) {
      xyz[j] = path.zero[j] + c * path.cos[j] + s * path.sin[j]
    }
  }
  return xyz
}

// Dense and compressed sparse row operators applied to xyz triples.
function dense(a, x) {
  const cols = x.length / 3, y = vec(3 * a.length / cols)
  for (let k = 0, j = 0; k < y.length; k += 3) {
    let u = 0, v = 0, w = 0
    for (let p = 0; p < x.length; p += 3) {
      const s = a[j++]
      u += s*x[p]
      v += s*x[p+1]
      w += s*x[p+2]
    }
    y[k] = u
    y[k+1] = v
    y[k+2] = w
  }
  return y
}

function sparse({row, col, v}, x, y, scale) {
  for (let r = 0; r < row.length - 1; r++) {
    for (let k = row[r]; k < row[r+1]; k++) {
      const j = col[k] * 3, w = v[k] * scale
      y[3*r] += w*x[j]
      y[3*r+1] += w*x[j+1]
      y[3*r+2] += w*x[j+2]
    }
  }
}

function project(x, radius, radii) {
  for (let k = 0; k < x.length; k += 3) {
    const r = radii ? radii[k / 3] : radius
    x[k+1] = -Math.sqrt(Math.max(0, r*r - x[k]*x[k] - x[k+2]*x[k+2]))
  }
}

function pinNodes(b, target) {
  for (let k = 0; k < b.pin.length; k++) {
    const dest = 3*b.pin[k]
    for (let t = 0; t < 3; t++) b.x[dest+t] = target[3*k+t]
  }
}

// Solve Pr A Pc = LU for all three coordinates. CSR columns are sorted.
function triangular(factor, y, lower) {
  const {row, col, v} = factor, count = row.length - 1
  for (let t = 0; t < count; t++) {
    const r = lower ? t : count-1-t
    const k = 3*r, start = row[r], end = row[r+1]
    let a = y[k], b = y[k+1], c = y[k+2]
    for (let j = lower ? start : start+1; j < (lower ? end-1 : end); j++) {
      const p = 3*col[j], w = v[j]
      a -= w*y[p]
      b -= w*y[p+1]
      c -= w*y[p+2]
    }
    const diag = lower ? v[end-1] : v[start]
    y[k] = a/diag
    y[k+1] = b/diag
    y[k+2] = c/diag
  }
}

function localGlobal(b, lu) {
  const {x, edge, edge0, length, free, scatter, rhs, solve, rest} = b
  for (let t = 0; t < length.length; t++) {
    const i = 3*b.i[t], j = 3*b.j[t]
    const a = x[i]-x[j], c = x[i+1]-x[j+1], d = x[i+2]-x[j+2]
    const r = length[t] / Math.max(Math.sqrt(a*a + c*c + d*d), EPS)
    edge[3*t] = r*a - edge0[3*t]
    edge[3*t+1] = r*c - edge0[3*t+1]
    edge[3*t+2] = r*d - edge0[3*t+2]
  }
  for (let k = 0; k < free.length; k++) {
    let u = 0, v = 0, w = 0
    for (let j = scatter.row[k]; j < scatter.row[k+1]; j++) {
      const a = scatter.v[j], c = 3*scatter.col[j]
      u += a * edge[c]
      v += a * edge[c+1]
      w += a * edge[c+2]
    }
    const p = lu.pr[k] * 3
    solve[p] = rhs[3*k] + u
    solve[p+1] = rhs[3*k+1] + v
    solve[p+2] = rhs[3*k+2] + w
  }
  triangular(lu.L, solve, true)
  triangular(lu.U, solve, false)
  for (let k = 0; k < free.length; k++) {
    const p = 3*free[k], q = 3*lu.pc[k]
    for (let t = 0; t < 3; t++) x[p+t] = rest[p+t] + solve[q+t]
  }
}

function rimContact(b, full) {
  const {columns: n, x} = b
  for (let i = 1; i < n/2; i++) {
    const u = i*3, l = (n-i)*3, gap = x[u+2]-x[l+2]
    if (full) {
      const share = 0.5 * Math.min(1, Math.max(0, (2.4-gap)/1.2)) * (x[u]-x[l])
      x[u] -= share
      x[l] += share
    }
    const delta = 0.5 * Math.max(0, (full ? 0.38 : 0.3)-gap)
    x[u+2] += delta
    x[l+2] -= delta
  }
}

// Backward Euler adds only a diagonal mass term. Reuse the ordering of the
// static factorization to limit fill and cache at most six step sizes per eye.
function dynamicFactors(b, dt) {
  if (b.factors.has(dt)) return b.factors.get(dt)
  const {stiffness: A, mass, pc} = b, n = mass.length
  const m = vec(n*n)
  for (let i = 0; i < n; i++) {
    const row = pc[i] * n
    for (let k = A.row[i]; k < A.row[i+1]; k++) m[row+pc[A.col[k]]] = A.v[k]
    m[row+pc[i]] += 0.001*mass[i]/(dt*dt)
  }
  factorSPD(m, n)
  function matrix(lower) {
    const row = [0], col = [], v = []
    for (let i = 0; i < n; i++) {
      for (let j = lower ? 0 : i; j < (lower ? i+1 : n); j++) {
        const a = m[lower ? i*n+j : j*n+i]
        if (a !== 0) {
          col.push(j)
          v.push(a)
        }
      }
      row.push(v.length)
    }
    return {row: new Uint16Array(row), col: new Uint16Array(col), v: new Float64Array(v)}
  }
  const lu = {pr: pc, pc, L: matrix(true), U: matrix(false)}
  if (b.factors.size >= 6) b.factors.delete(b.factors.keys().next().value)
  b.factors.set(dt, lu)
  return lu
}

function solveEye(b, dt) {
  const {x, rest, free, pin} = b
  const target = movingPoints(b.pads, b.angles)
  const bonded = movingPoints(b.bonds, b.angles)
  const d = target.map((v, j) => v - rest[3*pin[Math.floor(j/3)] + j%3])
  const lu = dt ? dynamicFactors(b, dt) : b
  const previous = dt ? x.slice() : null
  const warm = dt ? null : dense(b.warm, d)
  const cross = dense(b.cross, d)
  const lag = dt ? dt * Math.exp(-b.damping*dt) : 0
  if (!dt) x.set(rest)
  for (let k = 0; k < free.length; k++) {
    for (let t = 0; t < 3; t++) {
      const j = k*3+t, p = 3*free[k]+t
      b.rhs[j] = -cross[j]
      if (dt) {
        x[p] += lag * b.vel[p]
        b.rhs[j] += (0.001*b.mass[k]/(dt*dt))*(x[p]-rest[p])
      } else {
        x[p] += warm[j]
      }
    }
  }
  pinNodes(b, target)
  for (let t = 0; t < b.iterations; t++) {
    localGlobal(b, lu)
    rimContact(b, false)
    project(x, b.radius)
    pinNodes(b, target)
  }
  rimContact(b, true)
  for (let step = 0; step < 18; step++) {
    const bad = []
    for (let k = 0; k < b.det0.length; k++) {
      if (det(x, b.tri, k) < 0.12*b.det0[k]) bad.push(k)
    }
    if (!bad.length) break
    correctArea(b, bad, 0.13, 0.8)
    rimContact(b, true)
  }
  project(x, b.radius)
  pinNodes(b, target)
  for (let j = 0; j < x.length; j++) b.vel[j] = dt ? (x[j]-previous[j])/dt : 0
  b.valid = !rimCrossing(b)
  for (let i = 0; i < 6; i++) {
    if (target[3*i+2] - target[3*(i+6)+2] < 3.8) b.valid = false
  }
  for (let i = 0; i < b.det0.length; i++) {
    if (!(det(x, b.tri, i) > 0)) b.valid = false
  }
  b.strain = -Infinity
  for (let t = 0; t < b.length.length; t++) {
    const i = 3*b.i[t], j = 3*b.j[t]
    const len = Math.hypot(x[i]-x[j], x[i+1]-x[j+1], x[i+2]-x[j+2])
    b.strain = Math.max(b.strain, len/b.length[t]-1)
  }
  const disp = x.map((v, i) => v - rest[i])
  for (const l of b.layers) {
    if (!deform(l, disp, bonded)) b.valid = false
  }
}

function det(x, tri, k) {
  const a = 3*tri[3*k], b = 3*tri[3*k+1], c = 3*tri[3*k+2]
  return (x[b]-x[a])*(x[c+2]-x[a+2]) - (x[c]-x[a])*(x[b+2]-x[a+2])
}

function rimCrossing({columns: n, x}) {
  for (let i = 0; i < n-2; i++) {
    const a = 3*i, b = 3*(i+1)
    const ux = x[b]-x[a], uz = x[b+2]-x[a+2]
    for (let j = i+2; j < n; j++) {
      const c = 3*j, d = 3*((j+1)%n)
      const vx = x[d]-x[c], vz = x[d+2]-x[c+2]
      const gx = x[c]-x[a], gz = x[c+2]-x[a+2]
      const area = ux*vz - uz*vx
      const s = (gx*vz - gz*vx)*Math.sign(area), t = (gx*uz - gz*ux)*Math.sign(area)
      if (s > EPS && t > EPS && s < Math.abs(area)-EPS && t < Math.abs(area)-EPS) return true
    }
  }
  return false
}

// Cholesky solve for the symmetric positive definite active set system.
// Most active triangles share no vertex, so update only nonzero pairs.
function factorSPD(m, n) {
  const neighbors = new Uint16Array(n)
  for (let k = 0; k < n; k++) {
    const d = Math.sqrt(m[k*n+k])
    m[k*n+k] = d
    let count = 0
    for (let i = k+1; i < n; i++) {
      if (m[i*n+k] === 0) continue
      const v = m[i*n+k] / d
      m[i*n+k] = v
      neighbors[count++] = i
      for (let t = 0; t < count; t++) {
        const j = neighbors[t]
        m[i*n+j] -= v*m[j*n+k]
      }
    }
  }
}

function solveSPD(m, b) {
  const n = b.length
  factorSPD(m, n)
  for (let i = 0; i < n; i++) {
    for (let t = 0; t < i; t++) b[i] -= m[i*n+t]*b[t]
    b[i] /= m[i*n+i]
  }
  for (let i = n-1; i >= 0; i--) {
    for (let t = i+1; t < n; t++) b[i] -= m[t*n+i]*b[t]
    b[i] /= m[i*n+i]
  }
}

// Apply J^T (J J^T + lambda I)^-1 delta for a sparse triangle area Jacobian.
// On the CAD surface remove any motion of the 12 fixed barycentric bonds.
function correctArea({tri, det0, x, mobile, weld}, bad, goal, lambda) {
  const count = bad.length, step = vec(count), matrix = vec(count*count)
  const incidence = new Map()
  for (let k = 0; k < count; k++) {
    const id = bad[k]
    step[k] = goal*det0[id] - det(x, tri, id)
    matrix[k*count+k] = lambda
    for (let t = 0; t < 3; t++) {
      const p = tri[3*id+t]
      if (mobile && !mobile[p]) continue
      const a = 3*tri[3*id+(t+1)%3], b = 3*tri[3*id+(t+2)%3]
      const dx = x[a+2]-x[b+2], dz = x[b]-x[a]
      if (!incidence.has(p)) incidence.set(p, [])
      const row = incidence.get(p)
      row.push(k, dx, dz)
      for (let q = 0; q < row.length; q += 3) {
        matrix[k*count + row[q]] += dx*row[q+1] + dz*row[q+2]
      }
    }
  }
  solveSPD(matrix, step)
  const prev = weld ? vec(3*weld.ids.length) : null
  if (weld) {
    for (let t = 0; t < prev.length; t++) prev[t] = x[3*weld.ids[Math.floor(t/3)] + t%3]
  }
  for (const [p, row] of incidence) {
    let dx = 0, dz = 0
    for (let k = 0; k < row.length; k += 3) {
      dx += step[row[k]]*row[k+1]
      dz += step[row[k]]*row[k+2]
    }
    x[3*p] += mobile ? dx : Math.max(-3, Math.min(3, dx))
    x[3*p+2] += mobile ? dz : Math.max(-3, Math.min(3, dz))
  }
  if (weld) {
    for (let t = 0; t < prev.length; t++) prev[t] = x[3*weld.ids[Math.floor(t/3)] + t%3] - prev[t]
    const shift = dense(weld.dual, dense(weld.local, prev))
    for (let t = 0; t < shift.length; t++) x[3*weld.ids[Math.floor(t/3)] + t%3] -= shift[t]
  }
}

function barrier(layer, window = 4) {
  const {x, tri, det0} = layer
  const recent = []
  let start, best, score = Infinity, flipped = 0
  for (let step = 0; step <= 64; step++) {
    const bad = []
    let error = 0, area = 0
    for (let f = 0; f < det0.length; f++) {
      const ratio = det(x, tri, f) / det0[f]
      if (ratio < 0.025) {
        bad.push(f)
        error += (0.025-ratio)*Math.abs(det0[f])
        if (ratio < 0) area += Math.abs(det0[f])
      }
    }
    if (!bad.length) return 0
    if (error < score) {
      score = error
      flipped = area
      if (!start) start = x.slice()
      if (!best) best = vec(x.length)
      best.set(x)
    }
    if (step === 64 || bad.length > 280) break
    recent.push(bad)
    if (recent.length > window) recent.shift()
    const active = Array.from(new Set(recent.flat())).sort((a,b) => a-b)
    correctArea(layer, active, 0.1, 0.0002)
  }
  if (window === 4 && flipped > 0) {
    x.set(start)
    const retry = barrier(layer, 2)
    if (retry <= flipped) return retry
  }
  x.set(best)
  return flipped
}

function weldToPads(l, bonded) {
  const delta = bonded.slice()
  sparse(l.weld.A, l.x, delta, -1)
  sparse(l.weld.B, delta, l.x, 1)
}

function deform(l, disp, bonded) {
  const {idx, x, q, rot, col, weight, radii, vertices, home} = l
  for (let i = 0; i < idx.length; i++) {
    let a = 0, b = 0, c = 0
    for (let k = 8*i; k < 8*i+8; k++) {
      const j = col[k]*3, w = weight[k]
      a += w*disp[j]
      b += w*disp[j+1]
      c += w*disp[j+2]
    }
    x[3*i] = q[3*i]+a
    x[3*i+1] = q[3*i+1]+b
    x[3*i+2] = q[3*i+2]+c
  }
  project(x, 0, radii)
  if (l.weld) weldToPads(l, bonded)
  const flipped = barrier(l)
  project(x, 0, radii)
  if (l.weld) weldToPads(l, bonded)
  for (let i = 0; i < idx.length; i++) {
    const k = i*3
    const a = x[k]-q[k], b = x[k+1]-q[k+1], c = x[k+2]-q[k+2]
    for (let t = 0; t < 3; t++) {
      const j = 3*idx[i]+t
      vertices[j] = home[j] + a*rot[t] + b*rot[t+3] + c*rot[t+6]
    }
  }
  return flipped === 0
}
