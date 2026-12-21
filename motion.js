// KODA motion data is local to the page. The editing format uses absolute
// millisecond timestamps. Desktop frame intervals appear only at the file boundary.
const MAX_MS = 3_600_000;
const DEFAULT_LOOP_COUNT = 2;
const MAX_LOOP_COUNT = 999;
const own = Object.hasOwn;
const record = obj => obj !== null && typeof obj === 'object' && !Array.isArray(obj);
const order = (a,b) => a.start_ms - b.start_ms;
const smooth = t => t*t*(3-2*t);
const closed = { Gaze_Yaw: 0, Gaze_Pitch: -7, Blink_Upper: 30, Blink_Lower: 18 };

// Python rounds ties to even, including imported sub-centisecond intervals.
function round(n) {
  const f = Math.floor(n);
  return n-f === 0.5 ? f + f%2 : Math.round(n);
}

// JSON.parse silently discards duplicate fields. Once syntax has been checked,
// only strings followed by ':' can be keys. Check decoded names in each object.
function readJSON(text) {
  const source = text.replace(/^\uFEFF/, '');
  const data = JSON.parse(source);
  const names = [];
  for (const [token] of source.matchAll(/[{}]|"(?:[^"\\]|\\.)*"\s*:?/g)) {
    if (token === '{') names.push(new Set());
    else if (token === '}') names.pop();
    else if (token.endsWith(':')) {
      const key = JSON.parse(token.slice(0,-1));
      if (names.at(-1).has(key)) throw new Error();
      names.at(-1).add(key);
    }
  }
  return data;
}

export function createMotion({rig, limits=rig?.limits, pairs, builtins, cadDefaults=builtins}, language = () => 'zh') {
  const inputs = Object.keys(limits);
  const eyes = inputs.filter(k => /^[AB]_/.test(k));
  const racks = eyes.filter(k => /^[AB]_[UD]\d$/.test(k));
  const zero = () => Object.fromEntries(inputs.map(k => [k, 0]));
  const fail = (zh,en) => { throw new Error(language() === 'en' ? en : zh); };
  const invalid = () => fail('无法识别表情库或时间轴格式。', 'Invalid library or timeline format.');

  function fields(obj, required, optional = []) {
    if (!record(obj) || !required.every(k => own(obj,k)) ||
        Object.keys(obj).some(k => !required.includes(k) && !optional.includes(k))) invalid();
  }

  function title(raw) {
    const name = typeof raw === 'string' ? raw.trim() : '';
    if (!name || [...name].length > 24 || /[\p{C}\p{Z}]/u.test(name.replaceAll(' ',''))) {
      fail('名称须为 1 至 24 个可打印字符。', 'Use 1 to 24 printable characters for the name.');
    }
    return name;
  }

  function degree(key,x) {
    if (!own(limits,key) || !Number.isFinite(x) || x < limits[key][0] || x > limits[key][1]) {
      fail('角度无效或超出范围 · '+key, 'Missing or out-of-range angle · '+key);
    }
    return x;
  }

  function readPose(obj,keys) {
    if (!record(obj) || Object.keys(obj).length !== keys.length) {
      fail('姿态需包含 '+keys.length+' 个角度。', 'Expected '+keys.length+' joint angles.');
    }
    return Object.fromEntries(keys.map(k => [k, degree(k,obj[k])]));
  }

  function readExpressions(obj) {
    if (!record(obj)) invalid();
    const library = Object.create(null);
    for (const [name,pose] of Object.entries(obj)) {
      if (title(name) !== name) invalid();
      // Original CAD defaults contain 24 rack values and imply eight zeroes.
      if (record(pose) && Object.keys(pose).length === racks.length && own(cadDefaults,name)
          && racks.every(k => pose[k] === cadDefaults[name][k])) {
        library[name] = {...cadDefaults[name]};
      } else library[name] = readPose(pose,eyes);
    }
    return library;
  }

  // Normalize into fresh data. A failure leaves the previous clip untouched.
  function validate(clip) {
    fields(clip, ['duration_ms','loop','loop_count','expressions','frames','blinks']);
    const {duration_ms,loop,loop_count} = clip;
    if (!Number.isInteger(duration_ms) || duration_ms < 10 || duration_ms > MAX_MS)
      fail('总时长须在 0.01 至 3600 秒之间。', 'Total duration must be 0.01–3600 seconds.');
    if (typeof loop !== 'boolean' || !Array.isArray(clip.frames) || !Array.isArray(clip.blinks)) invalid();
    if (!Number.isInteger(loop_count) || loop_count < 1 || loop_count > MAX_LOOP_COUNT)
      fail('循环次数须为 1 到 999 之间的整数。', 'Enter a whole number of cycles from 1 to 999.');
    const expressions = readExpressions(clip.expressions);
    const frames = clip.frames.map(f => {
      fields(f, ['start_ms','name','angles'], ['hold_ms','expression']);
      const {start_ms, hold_ms=0} = f;
      if (!Number.isInteger(start_ms) || start_ms < 0 || !Number.isInteger(hold_ms) || hold_ms < 0
          || start_ms+hold_ms > duration_ms)
        fail('关键帧的开始和结束时间应在时间轴内。', 'A keyframe must start and end inside the timeline.');
      const frame = {start_ms, hold_ms, name:title(f.name), angles:readPose(f.angles,inputs)};
      if (own(f,'expression')) {
        const source = f.expression;
        if (typeof source !== 'string' || !own(expressions,source))
          fail('关键帧引用了缺失的表情。', 'A keyframe refers to a missing expression.');
        frame.expression = source;
        Object.assign(frame.angles, expressions[source]);
      }
      return frame;
    }).sort(order);
    for (let i=1; i<frames.length; i++) {
      const gap = frames[i].start_ms-frames[i-1].start_ms;
      if (gap < 10) fail('关键帧之间至少间隔 0.01 秒。', 'Keep keyframes at least 0.01 s apart.');
      if (frames[i-1].hold_ms > gap)
        fail('保持区间与下一帧重叠。', 'A hold overlaps the next keyframe.');
    }
    const blinks = clip.blinks.map(b => {
      fields(b, ['start_ms','duration_ms']);
      if (!Number.isInteger(b.duration_ms) || b.duration_ms < 100 || b.duration_ms > 2000)
        fail('眨眼时长须在 0.1 至 2 秒之间。', 'Blinks must last 0.1–2 seconds.');
      if (!Number.isInteger(b.start_ms) || b.start_ms < 0 || b.start_ms+b.duration_ms > duration_ms)
        fail('眨眼超出时间轴，请调整开始时间或时长。', 'Move or shorten the blink to fit the timeline.');
      return {...b};
    }).sort(order);
    for (let i=1; i<blinks.length; i++) {
      if (blinks[i-1].start_ms+blinks[i-1].duration_ms > blinks[i].start_ms)
        fail('两次眨眼不能重叠。', 'Blinks cannot overlap.');
    }
    return {duration_ms,loop,loop_count,expressions,frames,blinks};
  }

  function empty(expressions=builtins) {
    return validate({duration_ms:5000, loop:false, loop_count:DEFAULT_LOOP_COUNT, expressions, frames:[], blinks:[]});
  }

  function parse(source,activeClip) {
    let data = source;
    if (typeof data === 'string') {
      try { data = readJSON(source); }
      catch { fail('JSON 格式错误或存在重复字段。', 'Malformed JSON or duplicate keys.'); }
    }
    const v = data?.version;
    if (!Number.isInteger(v) || v < 1 || v > 7)
      fail('仅支持 KODA v1–7 文件。', 'Expected a KODA v1–7 file.');
    const keys = ['version','expressions','frames'];
    if (v>=2) keys.push('duration_ms');
    if (v>=4) keys.push('blinks','loop');
    if (v>=5) keys.push('start_ms');
    if (v>=7) keys.push('loop_count');
    fields(data,keys);
    const {frames,expressions,loop=false,loop_count=DEFAULT_LOOP_COUNT,blinks=[],start_ms=0} = data;
    if (!Array.isArray(frames) || !record(expressions) || !Array.isArray(blinks) ||
        (!frames.length && (start_ms !== 0 || (v<6 && blinks.length)))) invalid();
    let offset = start_ms;
    const decoded = frames.map((f,i) => {
      const optional = v<3 ? [] : ['expression'];
      if (v>=6) optional.push('hold_ms');
      fields(f, ['name','angles','duration'], optional);
      if (!Number.isFinite(f.duration) || f.duration < .01 || f.duration > 3600) invalid();
      if (i) offset += round(f.duration * 1000);
      const {duration,...item} = f;
      item.start_ms = offset;
      if (v<3 && own(expressions,title(item.name))) item.expression = title(item.name);
      return item;
    });
    const duration_ms = v===1 ? Math.max(10,offset || 5000) : data.duration_ms;
    const clip = validate({duration_ms, loop, loop_count, expressions, frames:decoded, blinks});
    if (!activeClip) return clip;
    // Desktop "open timeline" retains the current library. A missing link
    // detaches, preserving the file's resolved pose and all fourteen body axes.
    if (!clip.frames.length && !clip.blinks.length)
      fail('该文件没有关键帧或眨眼。', 'This file has no keyframes or blinks.');
    for (const f of clip.frames)
      if (own(f,'expression') && !own(activeClip.expressions,f.expression)) delete f.expression;
    return validate({...clip, expressions:activeClip.expressions});
  }

  function stringify(source) {
    const clip = validate(source);
    const frames = clip.frames.map(({start_ms,...f},i) => ({
      ...f, duration:i ? (start_ms - clip.frames[i-1].start_ms)/1000 : 1
    }));
    return JSON.stringify({version:7,...clip,start_ms:clip.frames[0]?.start_ms ?? 0,frames},null,2)+'\n';
  }

  function linked(key,value,mode='off') {
    const changes = {[key]:degree(key,value)};
    if (mode === 'off' || !own(pairs,key)) return changes;
    const [peer,sign] = pairs[key], [lo,hi] = limits[peer];
    let target = sign*value;
    if (mode === 'anti') {
      if (lo === 0) target = hi-target;
      else if (lo === -hi) target = -target;
      else if (target) target = target>0 ? lo*(target/hi) : hi*(target/lo);
    } else if (mode !== 'mirror') invalid();
    changes[peer] = target || 0;
    return changes;
  }

  function saveExpression(clip,rawName,angles,previous=null) {
    const name = title(rawName);
    if (previous !== null && !own(clip.expressions,previous)) invalid();
    if (name !== previous && own(clip.expressions,name))
      fail('表情名称已存在，请换一个名称。', 'That expression name is already in use.');
    const saved = Object.fromEntries(eyes.map(k => [k,angles[k]]));
    const entries = Object.entries(clip.expressions)
      .map(([k,v]) => k === previous ? [name,saved] : [k,v]);
    if (previous === null) entries.push([name,saved]);
    const expressions = Object.fromEntries(entries);
    const frames = clip.frames.map(f => f.expression === previous ?
      {...f, expression:name, name:f.name === previous ? name : f.name} : f);
    return validate({...clip,expressions,frames});
  }

  function deleteExpression(clip,name) {
    if (!own(clip.expressions,name)) invalid();
    const expressions = {...clip.expressions};
    delete expressions[name];
    const frames = clip.frames.map(({expression,...f}) =>
      expression === name || expression === undefined ? f : {...f,expression});
    return validate({...clip,expressions,frames});
  }

  function restore(clip,source='desktop') {
    const defaults = source==='cad' ? cadDefaults : builtins;
    const custom = Object.entries(clip.expressions).filter(([k]) => !own(defaults,k));
    return validate({...clip,expressions:{...defaults,...Object.fromEntries(custom)}});
  }

  function put(clip,ms,name,angles,expression=null) {
    const frames = clip.frames.slice();
    const i = frames.findIndex(f => round(f.start_ms/10) === round(ms/10));
    const frame = {start_ms:frames.length ? frames[i]?.start_ms ?? ms : 0,
                   hold_ms:frames[i]?.hold_ms ?? 0,name,angles};
    if (expression !== null) frame.expression = expression;
    if (i < 0) frames.push(frame);
    else frames[i] = frame;
    return validate({...clip,frames});
  }

  function resize(clip,total) {
    const frames = clip.frames.map(f => ({...f}));
    const last = frames.at(-1)?.start_ms ?? 0;
    if (total < last) {
      if (total < (frames.length-1)*10) fail('总时长不足以保留所有关键帧。', 'Too short to keep all keyframes.');
      const scale = total/last;
      frames.forEach((f,i) => {
        const earliest = i ? frames[i-1].start_ms+10 : 0;
        const latest = total-(frames.length-1-i)*10;
        f.start_ms = Math.min(latest,Math.max(earliest,round(f.start_ms*scale/10)*10));
      });
    }
    return validate({...clip,frames,duration_ms:total});
  }

  function blink(base,elapsed,duration=200) {
    if (elapsed <= 0 || elapsed >= duration) return {...base};
    const w = smooth(Math.min(1,Math.min(elapsed,duration-elapsed)/(.4*duration)));
    const pose = {...base};
    for (const side of ['A_','B_']) {
      for (const [axis,goal] of Object.entries(closed))
        pose[side+axis] = (1-w)*base[side+axis]+w*goal;
    }
    return pose;
  }

  function atOrBefore(items,ms) {
    let low = 0, high = items.length;
    while (low < high) {
      const mid = (low+high) >>> 1;
      if (items[mid].start_ms <= ms) low = mid+1;
      else high = mid;
    }
    return low-1;
  }

  function interpolate({frames,loop,duration_ms},ms) {
    if (!frames.length) return zero();
    const first = frames[0];
    if (loop && ms < first.start_ms) ms += duration_ms;
    const i = Math.max(0,atOrBefore(frames,ms));
    const a = frames[i], b = frames[i+1] ?? first;
    const start = a.start_ms+a.hold_ms;
    if (ms <= a.start_ms || ms < start || (!loop && i+1 === frames.length)) return {...a.angles};
    const end = b.start_ms + (i+1 === frames.length ? duration_ms : 0);
    if (ms >= end) return {...b.angles};
    const w = smooth((ms-start)/(end-start));
    const pose = {};
    for (const key of inputs) {
      const x = a.angles[key], y = b.angles[key];
      pose[key] = Math.min(Math.max(x,y), Math.max(Math.min(x,y),x+w*(y-x)));
    }
    return pose;
  }

  function sample(clip,ms) {
    const base = interpolate(clip,ms);
    const event = clip.blinks[atOrBefore(clip.blinks,ms)];
    return event ? blink(base,ms-event.start_ms,event.duration_ms) : base;
  }

  // Never jump across a hold boundary or a short blink's closed phase, even
  // when drawing is slow. As on desktop, wall time may exceed clip duration.
  function advance(clip,ms,elapsed,reverse=false,cycles=0) {
    const {frames,blinks,duration_ms:total,loop} = clip;
    const delta = Math.min(50,Math.max(0,Math.round(elapsed)));
    let next = reverse ? Math.max(0,ms-delta) : Math.min(total,ms+delta);
    const stop = t => {
      if (reverse ? t<ms && t>next : t>ms && t<next) next = t;
    };
    const i = atOrBefore(frames,ms);
    for (let j=Math.max(0,i-1); j<=Math.min(i+1,frames.length-1); j++) {
      stop(frames[j].start_ms);
      stop(frames[j].start_ms+frames[j].hold_ms);
    }
    const k = atOrBefore(blinks,ms);
    for (let j=Math.max(0,k-1); j<=Math.min(k+1,blinks.length-1); j++) {
      const b = blinks[j];
      for (let n=0; n<=5; n++) stop(b.start_ms+round(n*b.duration_ms/5));
    }
    let done = false;
    if (next === (reverse ? 0 : total)) {
      // When different end poses leave no return gap, one cycle is a round trip.
      if (loop && !reverse && frames[0]?.start_ms === 0 && frames.at(-1).start_ms === total &&
          inputs.some(key => frames[0].angles[key] !== frames.at(-1).angles[key])) {
        reverse = true;
      } else {
        reverse = false;
        cycles++;
        done = !loop || cycles >= clip.loop_count;
        if (!done) next = 0;
      }
    }
    return {ms:next,reverse,done,cycles};
  }

  return {empty,zero,validate,parse,stringify,linked,saveExpression,deleteExpression,restore,
          put,resize,blink,sample,advance};
}
