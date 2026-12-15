#!/usr/bin/env node
// bridge-builder: pull Bridge workflows into readable YAML, validate and diff them, and push them to a
// sandbox workspace. Needs BRIDGE_HOST and BRIDGE_KEY for anything that talks to Bridge.
import { existsSync, mkdirSync, readFileSync, readdirSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import YAML from 'yaml';
import { Bridge, loadConfig } from './client.js';
import { buildIndex, compile, decompile } from './format.js';
import { uncheckedSheets, validate } from './validate.js';

const CORPUS = 'data/corpus';
const USAGE = `usage:
  bridge-builder workspaces
  bridge-builder index                          refresh data/corpus (every workflow, read-only) for child lookups
  bridge-builder pull <workspace> [name...]     write flows/<workspace>/<workflow>.yaml
  bridge-builder validate <file.yaml>...        check a flow (add --sandbox for sandbox sheet rules)
  bridge-builder build <file.yaml>              print the Bridge JSON a flow compiles to
  bridge-builder diff <file.yaml>               compare a flow with what is live in its workspace
  bridge-builder push <file.yaml>               save a flow to its workspace (sandbox workspaces only)
  bridge-builder restore <snapshot.json>        put a snapshot back (sandbox workspaces only)
<workspace> is a workspace name or UUID.`;

const [cmd, ...args] = process.argv.slice(2);
const flags = new Set(args.filter(a => a.startsWith('--')));
const params = args.filter(a => !a.startsWith('--'));

const config = loadConfig();
const bridge = new Bridge(config);

const readCorpus = () => (existsSync(CORPUS)
  ? readdirSync(CORPUS).filter(f => f.endsWith('.json')).flatMap(f => JSON.parse(readFileSync(join(CORPUS, f), 'utf8')).data)
  : []);
const loadDoc = file => YAML.parse(readFileSync(file, 'utf8'));
const safeName = s => s.replace(/[^A-Za-z0-9_.-]+/g, '_');

async function resolveSpace(ref) {
  const all = await bridge.workspaces();
  const hit = all.find(w => w.uuid === ref || w.name === ref);
  if (!hit) throw new Error(`no workspace "${ref}"`);
  return hit;
}

function report(file, findings) {
  for (const f of findings) console.log(`${file}: ${f.level} ${f.code}${f.state ? ` [${f.state}]` : ''}: ${f.message}`);
  return findings.filter(f => f.level === 'error').length;
}

const commands = {
  async workspaces() {
    for (const w of await bridge.workspaces()) console.log(`${w.uuid}  ${w.name}${bridge.isSandbox(w.uuid) ? '  (sandbox)' : ''}`);
  },

  async index() {
    mkdirSync(CORPUS, { recursive: true });
    const spaces = await bridge.workspaces();
    let n = 0;
    for (const w of spaces) {
      const data = await bridge.workflows(w.uuid);
      writeFileSync(join(CORPUS, `${w.uuid}.json`), JSON.stringify({ data }));
      n += data.length;
    }
    writeFileSync('data/workspaces.json', JSON.stringify(spaces, null, 2));
    console.log(`${n} workflows in ${spaces.length} workspaces -> ${CORPUS}`);
  },

  async pull([ref, ...names]) {
    const space = await resolveSpace(ref);
    const live = await bridge.workflows(space.uuid);
    const index = buildIndex([...readCorpus().filter(w => w.workspace !== space.uuid), ...live]);
    const dir = join('flows', safeName(space.name));
    mkdirSync(dir, { recursive: true });
    for (const w of live.filter(x => !names.length || names.includes(x.intent))) {
      const doc = { workspace: space.uuid, ...decompile(w, index) };
      writeFileSync(join(dir, `${safeName(w.intent)}.yaml`), YAML.stringify(doc, { lineWidth: 0 }));
      console.log(join(dir, `${safeName(w.intent)}.yaml`));
    }
  },

  async validate(files) {
    const index = buildIndex(readCorpus());
    let errors = 0;
    for (const file of files) {
      const doc = loadDoc(file);
      const opts = flags.has('--sandbox') ? { sandboxSheets: config.sandboxSheets } : {};
      errors += report(file, validate(doc, index, doc.workspace, opts));
    }
    if (errors) process.exitCode = 1;
    else console.log('ok');
  },

  async build([file]) {
    const doc = loadDoc(file);
    console.log(JSON.stringify(compile(doc, buildIndex(readCorpus()), doc.workspace), null, 2));
  },

  async diff([file]) {
    const doc = loadDoc(file);
    const index = buildIndex(readCorpus());
    const local = compile(doc, index, doc.workspace);
    let live;
    try { live = await bridge.workflow(doc.workspace, doc.workflow); } catch { live = null; }
    if (!live) return console.log(`${doc.workflow}: not in workspace yet (push would create it)`);
    const changes = [];
    if (live.startState !== local.startState) changes.push(`start: ${live.startState} -> ${local.startState}`);
    for (const n of new Set([...Object.keys(live.transits), ...Object.keys(local.transits)])) {
      const a = JSON.stringify(live.transits[n]);
      const b = JSON.stringify(local.transits[n]);
      if (a === undefined) changes.push(`+ ${n}`);
      else if (b === undefined) changes.push(`- ${n}`);
      else if (JSON.stringify(sorted(live.transits[n])) !== JSON.stringify(sorted(local.transits[n]))) changes.push(`~ ${n}`);
    }
    console.log(changes.length ? changes.join('\n') : 'no changes');
  },

  async push([file]) {
    const doc = loadDoc(file);
    if (!bridge.isSandbox(doc.workspace)) throw new Error(`REFUSED: ${doc.workspace} is not a sandbox workspace (promotion is a separate step)`);
    const index = buildIndex(readCorpus());
    if (report(file, validate(doc, index, doc.workspace, { sandboxSheets: config.sandboxSheets }))) {
      throw new Error('validation failed; nothing was pushed');
    }
    const compiled = compile(doc, index, doc.workspace);
    const r = await bridge.save(doc.workspace, doc.workflow, compiled);
    const back = await bridge.workflow(doc.workspace, doc.workflow);
    const ok = back.startState === compiled.startState
      && JSON.stringify(sorted(back.transits)) === JSON.stringify(sorted(compiled.transits));
    console.log(`${doc.workflow}: ${r.action}${r.snapshot ? ` (previous version: ${r.snapshot})` : ''}; read-back ${ok ? 'matches' : 'DIFFERS'}`);
    if (!ok) process.exitCode = 1;
  },

  async restore([file]) {
    const record = JSON.parse(readFileSync(file, 'utf8'));
    for (const { state, value } of uncheckedSheets(record.transits)) console.error(`warning [${state}]: sheet comes from ${value}; make sure it resolves to a sandbox sheet`);
    await bridge.restore(record.workspace, file);
    console.log(`restored ${record.intent} from ${file}`);
  }
};

function sorted(v) {
  if (Array.isArray(v)) return v.map(sorted);
  if (v && typeof v === 'object') return Object.fromEntries(Object.keys(v).sort().map(k => [k, sorted(v[k])]));
  return v;
}

if (!commands[cmd]) {
  console.log(USAGE);
  process.exitCode = cmd ? 1 : 0;
} else {
  commands[cmd](params).catch(e => { console.error(e.message); process.exitCode = 1; });
}
