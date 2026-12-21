// Node 22+. Check by default. Add --write to refresh only builtins and demos.
// Usage: node tools/sync-motion.mjs [--write] [path/to/koda_code_base]
import assert from 'node:assert/strict';
import {readFileSync, readdirSync, renameSync, rmSync, writeFileSync} from 'node:fs';
import {join, resolve} from 'node:path';
import {fileURLToPath} from 'node:url';
import {isDeepStrictEqual} from 'node:util';
import {createMotion} from '../motion.js';
import {testMotion} from './test-motion.mjs';

const args = process.argv.slice(2);
const paths = args.filter(arg => arg !== '--write');
if (paths.length > 1 || paths.some(arg => arg.startsWith('-'))) {
  throw new Error('Usage: node tools/sync-motion.mjs [--write] [path/to/koda_code_base]');
}
const root = paths.length ? resolve(paths[0]) : fileURLToPath(new URL('../koda_code_base/', import.meta.url));
const target = fileURLToPath(new URL('../model.json', import.meta.url));
const original = readFileSync(target, 'utf8');
const model = JSON.parse(original);
const motion = createMotion(model, () => 'en');

// This list intentionally excludes all other personal timelines and project files.
const files = [
  'user/timelines/Head turn and blink.json',
  'user/poses.json',
  'user/timelines/Bad Sample1.json',
  'user/timelines/Not Sleep.json'
];
for (const collection of ['koda_trio', 'koda_library_trio']) {
  const dir = 'performances/'+collection+'/tracks';
  const tracks = readdirSync(join(root, dir), {withFileTypes:true})
    .filter(entry => entry.isFile() && entry.name.endsWith('.json'))
    .map(entry => entry.name.slice(0,-5)).sort();
  assert(tracks.length, 'No tracks found in '+dir);
  for (const stem of tracks) files.push(dir+'/'+stem+'.json');
}
const demos = Object.fromEntries(files.map(file => {
  const text = readFileSync(join(root, file), 'utf8');
  // Validate the unmodified input, including duplicate fields, before JSON.parse.
  try { motion.parse(text); }
  catch (cause) { throw new Error('Invalid motion file: '+file, {cause}); }
  const name = file.slice(file.lastIndexOf('/')+1, -5);
  return [name, JSON.parse(text.replace(/^\uFEFF/, ''))];
}));
assert.equal(Object.keys(demos).length, files.length, 'Duplicate demo name');
const builtins = {...motion.parse(demos.poses).expressions};
const changes = {builtins, demos};
const candidate = {...model, ...changes};
testMotion(candidate);

// Keep the original spelling of every number in the rest of the model. Tokenize
// strings as units so braces or section names inside a caption are harmless.
function updateSections() {
  const seen = new Set();
  let depth = 0, field, start, cursor = 0, output = '';
  for (const {0:token, index} of original.matchAll(/"(?:[^"\\]|\\.)*"\s*:?|[{}\[\]]/g)) {
    if (token.startsWith('"')) {
      if (depth === 1 && token.endsWith(':')) field = JSON.parse(token.slice(0,-1));
    } else if (token === '{' || token === '[') {
      if (depth++ === 1) start = index;
    } else if (--depth === 1 && Object.hasOwn(changes, field)) {
      assert(!seen.has(field), 'Duplicate model section: '+field);
      seen.add(field);
      output += original.slice(cursor, start) + JSON.stringify(changes[field]);
      cursor = index+1;
    }
  }
  assert.equal(seen.size, 2, 'Expected model sections builtins and demos');
  output += original.slice(cursor);
  assert.deepEqual(JSON.parse(output), candidate);
  return output;
}

if (isDeepStrictEqual(model.builtins, builtins) && isDeepStrictEqual(model.demos, demos) &&
    isDeepStrictEqual(Object.keys(model.demos), Object.keys(demos))) {
  console.log('model.json matches the desktop expressions and timelines.');
} else if (!args.includes('--write')) {
  console.error('Motion data differs. Review the desktop files and rerun with --write to update model.json.');
  process.exitCode = 1;
} else {
  const output = updateSections();
  const staging = target+'.'+process.pid+'.tmp';
  writeFileSync(staging, output, {flag:'wx'});
  try {
    if (readFileSync(target, 'utf8') !== original) throw new Error('model.json changed during synchronization.');
    renameSync(staging, target);
  } finally {
    rmSync(staging, {force:true});
  }
  console.log('Updated builtins and demos in model.json.');
}
