// Forward kinematics and clearance checks for the exported inspection rig.
// Matrices are column-major, right-handed, Z up. All angles at the boundary
// are in degrees. Distances use metres except in the clearance calculations.
const rad = Math.PI / 180;
const add = (a, b) => [a[0] + b[0], a[1] + b[1], a[2] + b[2]];
const sub = (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
const scale = (v, k) => [v[0] * k, v[1] * k, v[2] * k];
const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const cross = (a, b) => [
  a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]
];
const norm = v => Math.hypot(v[0], v[1], v[2]);
const unit = v => scale(v, 1 / norm(v));
const angle = (x, y, n) => Math.atan2(dot(cross(x, y), n), dot(x, y)) / rad;

function hinge([u, v, w], degrees, [x, y, z]) {
  const a = degrees * rad, s = Math.sin(a), c = Math.cos(a), t = 1 - c;
  return [
    u*u*t+c, u*v*t+w*s, u*w*t-v*s, 0,
    u*v*t-w*s, v*v*t+c, v*w*t+u*s, 0,
    u*w*t+v*s, v*w*t-u*s, w*w*t+c, 0,
    x, y, z, 1
  ];
}

const origin = m => [m[12], m[13], m[14]];
const rotate = (m, [x, y, z]) => [
  m[0]*x + m[4]*y + m[8]*z, m[1]*x + m[5]*y + m[9]*z, m[2]*x + m[6]*y + m[10]*z
];
const transform = (m, p) => add(origin(m), rotate(m, p));
const unrotate = (m, [x, y, z]) => [
  m[0]*x + m[1]*y + m[2]*z, m[4]*x + m[5]*y + m[6]*z, m[8]*x + m[9]*y + m[10]*z
];

function compose(parent, child) {
  const out = new Array(16);
  for (let i = 0; i < 16; i += 4) {
    const x = child[i], y = child[i+1], z = child[i+2];
    out[i] = parent[0]*x + parent[4]*y + parent[8]*z;
    out[i+1] = parent[1]*x + parent[5]*y + parent[9]*z;
    out[i+2] = parent[2]*x + parent[6]*y + parent[10]*z;
    out[i+3] = 0;
  }
  out[12] += parent[12];
  out[13] += parent[13];
  out[14] += parent[14];
  out[15] = 1;
  return out;
}

// eye_kin.close_blink: intersect the crank and coupler circles in their
// original assembly plane, choosing the same branch as the neutral pose.
function closeBlink([o, m, p, q, n], degrees) {
  if (!degrees) return [0, 0];
  const q1 = transform(hinge(n, degrees, o), sub(q, o));
  const mp = sub(p, m), pq = sub(q, p), mq1 = sub(q1, m);
  const r = norm(mp), l = norm(pq), d = norm(mq1);
  const e = scale(mq1, 1/d), a = (r*r - l*l + d*d) / (2*d);
  if (a*a > r*r) throw new RangeError('Lid linkage outside closure interval');
  const branch = Math.sign(dot(cross(sub(q, m), mp), n));
  const p1 = add(add(m, scale(e, a)), scale(cross(n, e), branch*Math.sqrt(r*r - a*a)));
  const crank = angle(mp, sub(p1, m), n);
  return [crank, angle(pq, sub(q1, p1), n) - crank];
}

// eye_clearance._separation: tighten the signed support-plane bound at the
// side corners of the lid bracket, retaining the same conservative guards.
function separation(h, x, width) {
  let i = 0;
  for (let k = 1; k < h.length; k++) if (h[k] < h[i]) i = k;
  let best = h[i];
  if (Math.abs(x[i]) > width && best < 2) {
    const sign = Math.sign(x[i]);
    const side = n => sign*x[n] - width;
    let j = 0;
    for (let k = 1; k < x.length; k++) if (side(k) < side(j)) j = k;
    if (side(j) >= 0) return Math.max(best, side(j));
    for (let step = 0; step < 8; step++) {
      const slope = (h[j] - h[i]) / (side(i) - side(j));
      const weight = Math.max(0, slope);
      let k = 0, min = Infinity;
      for (let n = 0; n < h.length; n++) {
        const support = h[n] + weight * side(n);
        if (support < min) { min = support; k = n; }
      }
      best = Math.max(best, min / Math.hypot(1, slope));
      if (k === i || k === j || best >= 2) break;
      if (side(k) > 0) i = k;
      else j = k;
    }
  }
  return best;
}

function lidCheck(eye, positions, allowance) {
  const verts = positions.get(eye.mesh);
  if (!verts?.length) throw new Error('Missing sclera vertices');
  const x = new Float64Array(verts.length / 3), h = new Float64Array(x.length);
  return (frames, geoms, margins) => {
    const pivot = frames[eye.lids[0][1]], shell = geoms[eye.geom];
    const center = sub(origin(shell), origin(pivot));
    function project(normal, dest) {
      const [a, b, c] = unrotate(shell, normal);
      const base = dot(center, normal);
      for (let i = 0, k = 0; i < verts.length; i += 3, k++) {
        dest[k] = 1000 * (a*verts[i] + b*verts[i+1] + c*verts[i+2] + base);
      }
    }
    project(rotate(pivot, eye.axis), x);
    for (const [key, body, normal, width] of eye.lids) {
      project(rotate(frames[body], normal), h);
      margins[key] = separation(h, x, width) - allowance;
    }
  };
}

// sclera_pair.pair_risk: compare the two shells at the intersection of their
// support spheres. The 1° coarse pass and 0.1° refinement use the CAD rim.
function pairCheck({eyes, profile, radii}) {
  const mid = (radii[0] + radii[radii.length - 1]) * 0.5;
  function frame(eye, geoms) {
    const m = geoms[eye.geom];
    const [x, y, z] = eye.inverse.map(axis => rotate(m, axis));
    const shift = add(add(scale(x, eye.shift[0]), scale(y, eye.shift[1])), scale(z, eye.shift[2]));
    return {x, y, z, center: scale(sub(origin(m), shift), 1000)};
  }
  function outside(pt, basis, sign) {
    const x = dot(pt, basis.x), y = dot(pt, basis.y), z = dot(pt, basis.z);
    if (y > 1.3) return y;
    const theta = (Math.atan2(z, sign * x) / rad + 360) % 360;
    const k = Math.floor(theta);
    const r = profile[k] + (theta - k) * (profile[k+1] - profile[k]);
    return Math.max(y, Math.hypot(x, z) - r);
  }
  return geoms => {
    const a = frame(eyes[0], geoms), b = frame(eyes[1], geoms);
    const ab = sub(b.center, a.center), d = norm(ab);
    if (!(88 < d && d < 91)) throw new RangeError('Unexpected G10 sphere spacing');
    const axis = scale(ab, 1/d), front = scale(add(a.y, b.y), -1);
    const up = unit(cross(axis, front)), right = cross(up, axis);
    const radial = t => add(scale(right, Math.cos(t)), scale(up, Math.sin(t)));
    function excess(point) {
      const ea = outside(point, a, 1);
      return ea > 1.3 ? ea : Math.max(ea, outside(sub(point, ab), b, -1));
    }
    const center = scale(ab, 0.5), r = Math.sqrt(mid*mid - d*d/4);
    const refine = [];
    for (let i = 0; i < 360; i++) {
      const delta = excess(add(center, scale(radial(i*rad), r)));
      if (delta <= 0) return true;
      if (delta <= 1.3) refine.push(i);
    }
    for (const i of refine) {
      for (let j = -5; j <= 5; j++) {
        const ray = radial((i + j/10)*rad);
        for (const ra of radii) for (const rb of radii) {
          const h = (d*d + ra*ra - rb*rb) / (2*d);
          const pt = add(scale(axis, h), scale(ray, Math.sqrt(ra*ra - h*h)));
          if (excess(pt) <= 0.22) return true;
        }
      }
    }
    return false;
  };
}

export function createRig(config, positions) {
  const {chain, loops, links, limits, gears, clearance} = config;
  const lidChecks = clearance.eyes.map(eye => lidCheck(eye, positions, clearance.allowance));
  const pairRisk = pairCheck(clearance);
  const controls = Object.keys(limits);
  const world = hinge([0,0,1], 0, [0,0,0]);

  return function solve(angles) {
    const q = Object.create(null);
    for (const name of Object.keys(angles)) {
      if (!Object.hasOwn(limits, name)) throw new RangeError('Unknown input ' + name);
    }
    for (const name of controls) {
      const v = Object.hasOwn(angles, name) ? angles[name] : 0;
      const [lo, hi] = limits[name];
      if (!Number.isFinite(v) || v < lo - 1e-9 || v > hi + 1e-9) {
        throw new RangeError('Angle outside inspection range: ' + name);
      }
      q[name] = Math.max(lo, Math.min(hi, v));
    }
    for (const [name, loop] of Object.entries(loops)) {
      [q[name + '_crank'], q[name + '_coupler']] = closeBlink(loop, q[name]);
    }
    for (const [pinion, rack, ratio] of gears) q[pinion] = ratio * q[rack];

    const frames = [], bodies = {}, joints = {};
    for (const [name, parentId, pos, axis] of chain) {
      const parent = frames[parentId] ?? world;
      const local = hinge(axis ?? [0,0,1], q[name] ?? 0, pos);
      const body = compose(parent, local);
      bodies[name] = body;
      frames.push(body);
      if (axis) joints[name] = {axis: rotate(parent, axis), anchor: origin(body), angle: q[name]};
    }

    // Evaluate equality errors at the two independently transformed link ends.
    let residual = 0;
    for (const [a, b, pa, pb] of links) {
      const delta = sub(transform(frames[a], pa), transform(frames[b], pb));
      residual = Math.max(residual, ...delta.map(Math.abs));
    }
    for (const [pinion, rack, ratio, equalityRatio = ratio] of gears) {
      residual = Math.max(residual, Math.abs(q[pinion]*rad - equalityRatio*(q[rack]*rad)));
    }
    if (!(residual <= 1e-8)) throw new RangeError('Linkage failed to close');

    const geoms = config.geoms.map(([body, local]) => compose(frames[body], local));
    const margins = {};
    for (const check of lidChecks) check(frames, geoms, margins);
    const risks = Object.keys(margins).filter(name => margins[name] <= 0);
    if (pairRisk(geoms)) risks.push('G10_pair');
    return {geoms, bodies, joints, risks, margins, residual};
  };
}
