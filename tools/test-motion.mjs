// Node 22+. Run "node tools/test-motion.mjs" offline from a checkout.
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {pathToFileURL} from 'node:url';
import {createMotion} from '../motion.js';

export function testMotion(model) {
  const m = createMotion(model, () => 'en');
  const blank = m.empty(), zero = m.zero(), keys = Object.keys(zero);
  assert.equal(keys.length, 46);
  assert.equal(blank.loop_count, 2);
  assert.equal(blank.loop, false);
  const roundTrip = clip => {
    const text = m.stringify(clip);
    assert.equal(JSON.parse(text).version, 7);
    assert.deepEqual(m.parse(text), clip);
  };

  // Limit the number of ticks so a regression cannot turn a test into an infinite loop.
  function play(clip) {
    const {frames, blinks, duration_ms:total, loop, loop_count} = clip;
    const count = loop ? loop_count : 1;
    const bounce = loop && frames[0]?.start_ms === 0 && frames.at(-1).start_ms === total &&
      keys.some(key => frames[0].angles[key] !== frames.at(-1).angles[key]);
    const visits = new Set();
    const limit = (Math.ceil(total/50) + frames.length*2 + blinks.length*6 + 1) * count * (bounce ? 2 : 1);
    let state = {ms:0, reverse:false, cycles:0}, ticks = 0, turns = 0;
    function sample(ms) {
      const pose = m.sample(clip, ms);
      for (const key of keys) {
        const [lo, hi] = model.rig.limits[key];
        assert(Number.isFinite(pose[key]) && pose[key] >= lo && pose[key] <= hi, key+' at '+ms+' ms');
      }
      visits.add(ms);
    }
    sample(0);
    while (!state.done) {
      assert(++ticks <= limit, 'Playback failed to finish');
      const next = m.advance(clip, state.ms, 100, state.reverse, state.cycles);
      if (!state.reverse && next.reverse) turns++;
      assert(next.ms >= 0 && next.ms <= total);
      sample(next.ms);
      state = next;
    }
    assert.equal(turns, bounce ? count : 0);
    assert.equal(state.cycles, count);
    assert.equal(state.ms, bounce ? 0 : total);
    for (const frame of frames) {
      assert(visits.has(frame.start_ms));
      assert(visits.has(frame.start_ms + frame.hold_ms));
    }
    for (const blink of blinks) {
      const closed = blink.start_ms + Math.round(blink.duration_ms * 0.4);
      assert(visits.has(closed));
      assert.equal(m.sample(clip, blink.start_ms + blink.duration_ms/2).A_Blink_Upper, 30);
    }
  }

  const names = Object.keys(model.demos);
  assert.deepEqual(names.slice(0, 4), ['Head turn and blink', 'poses', 'Bad Sample1', 'Not Sleep']);
  assert.deepEqual(m.parse(model.demos.poses).expressions, blank.expressions);
  roundTrip(blank);
  for (const [name, data] of Object.entries(model.demos)) {
    try {
      roundTrip(m.parse(data));
      const clip = m.parse(data, blank);
      roundTrip(clip);
      play(clip);
    } catch (cause) {
      throw new Error('Demo failed: '+name, {cause});
    }
  }

  for (let version=1; version<=7; version++) {
    const data = {version, expressions:{}, frames:[{name:'A', angles:zero, duration:1}]};
    if (version >= 2) data.duration_ms = 100;
    if (version >= 4) Object.assign(data, {blinks:[], loop:true});
    if (version >= 5) data.start_ms = 0;
    if (version >= 6) data.frames[0].hold_ms = 10;
    if (version >= 7) data.loop_count = 3;
    const clip = m.parse(data);
    assert.equal(clip.loop_count, version < 7 ? 2 : 3);
    roundTrip(clip);
  }
  const data = JSON.parse(m.stringify(blank));
  for (const loop_count of [0, -1, 1.5, 1000, true, '2', null]) {
    assert.throws(() => m.parse({...data, loop_count}));
  }
  assert.throws(() => m.parse({...data, version:6}));
  assert.throws(() => m.parse({...data, version:8}));
  delete data.loop_count;
  assert.throws(() => m.parse(data));

  // Exercise a generated out-and-back clip, a clip without a return gap and a blink-only track.
  const start = m.put({...blank, duration_ms:100}, 0, 'Start', zero);
  const middle = m.put(start, 50, 'Open', {...zero, jaw:12});
  const generated = m.put(middle, 100, 'End', zero);
  const reverse = m.resize(middle, 50);
  const blink = m.validate({...blank, duration_ms:100, blinks:[{start_ms:0, duration_ms:100}]});
  assert.equal(m.sample(generated, 25).jaw, 6);
  for (const clip of [generated, reverse, blink]) {
    play(clip);
    for (const loop_count of [1, 2, 999]) play({...clip, loop:true, loop_count});
  }
  console.log('Motion OK — '+names.length+' demos, v1–7, playback, blinks and v7 round trips.');
}

if (process.argv[1] && pathToFileURL(process.argv[1]).href === import.meta.url) {
  testMotion(JSON.parse(readFileSync(new URL('../model.json', import.meta.url), 'utf8')));
}
