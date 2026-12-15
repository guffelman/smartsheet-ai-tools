// Converts between Bridge's stored workflow (basectx: startState + transits) and a compact document
// that people and AI can read and write. decompile() only emits a compact state when compiling it back
// reproduces the original exactly; otherwise the state keeps its original transit under `raw`.
import { readFileSync } from 'node:fs';
import { isPlainObject, isWrapper, kindOf, parseType, typeOf } from './wrap.js';

const catalog = JSON.parse(readFileSync(new URL('./catalog.json', import.meta.url), 'utf8'));

const byModuleID = {};
for (const m of Object.values(catalog.modules)) (byModuleID[m.moduleID] ??= []).push(m);

const clone = v => (v === undefined ? v : structuredClone(v));
const same = (a, b) => JSON.stringify(sortKeys(a)) === JSON.stringify(sortKeys(b));
function sortKeys(v) {
  if (Array.isArray(v)) return v.map(sortKeys);
  if (isPlainObject(v)) return Object.fromEntries(Object.keys(v).sort().map(k => [k, sortKeys(v[k])]));
  return v;
}

// ---------------------------------------------------------------- index of workflows by id and name

export function buildIndex(workflows) {
  const byId = new Map();
  const byName = new Map();
  for (const w of workflows) {
    byId.set(w.objectUUID, { name: w.intent, workspace: w.workspace });
    byName.set(`${w.workspace}/${w.intent}`, w.objectUUID);
  }
  return { byId, byName };
}

// ---------------------------------------------------------------- module references and field values

function moduleRef(m) {
  const options = byModuleID[m.moduleID] ?? [];
  if (options.length === 1 && options[0].pluginUUID === m.pluginUUID) return m.moduleID;
  const entry = catalog.modules[`${m.moduleID}|${m.pluginUUID}`];
  if (entry?.plugin && options.filter(o => o.plugin === entry.plugin).length === 1) return `${entry.plugin}.${m.moduleID}`;
  return `${m.pluginUUID}.${m.moduleID}`;
}

export function resolveModule(ref) {
  const dot = ref.lastIndexOf('.');
  const moduleID = dot < 0 ? ref : ref.slice(dot + 1);
  const owner = dot < 0 ? null : ref.slice(0, dot);
  const options = byModuleID[moduleID] ?? [];
  const hit = owner === null
    ? (options.length === 1 ? options[0] : null)
    : options.find(o => o.plugin === owner || o.pluginUUID === owner);
  if (hit) return hit;
  if (owner !== null && options.length === 0) return { moduleID, pluginUUID: owner, fields: {} };
  throw new Error(`unknown module "${ref}"${options.length > 1 ? ` (give its plugin: ${options.map(o => o.plugin ?? o.pluginUUID).join(', ')})` : ''}`);
}

const defaultType = (entry, path, value) => {
  const f = entry.fields[path];
  return f ? (f[kindOf(value)] ?? f.lit ?? f.ref) : undefined;
};

function encodeValue(entry, path, w) {
  const t = typeOf(w);
  const inner = w.value;
  let compact;
  if (w.type === 'PARAM' && isPlainObject(inner) && Object.keys(inner).length) {
    if (!Object.values(inner).every(isWrapper)) return { $t: t, $raw: clone(inner) };
    compact = Object.fromEntries(Object.entries(inner).map(([k, v]) => [k, encodeValue(entry, `${path}.${k}`, v)]));
  } else {
    compact = clone(inner);
  }
  const ambiguous = isPlainObject(compact) && ('$t' in compact || '$raw' in compact);
  return defaultType(entry, path, inner) === t && !ambiguous ? compact : { $t: t, $v: compact };
}

function decodeValue(entry, path, c) {
  if (isPlainObject(c) && '$raw' in c) return { value: clone(c.$raw), ...parseType(c.$t) };
  const explicit = isPlainObject(c) && '$t' in c;
  const v = explicit ? c.$v : c;
  const t = explicit ? c.$t : defaultType(entry, path, v);
  if (!t) throw new Error(`${entry.moduleID}.${path} is not a known field; give it an explicit $t (e.g. { $t: STRING, $v: ... })`);
  const { type, isArray } = parseType(t);
  const value = type === 'PARAM' && isPlainObject(v)
    ? Object.fromEntries(Object.entries(v).map(([k, x]) => [k, decodeValue(entry, `${path}.${k}`, x)]))
    : clone(v);
  return { value, type, isArray };
}

function encodeModule(m) {
  const entry = catalog.modules[`${m.moduleID}|${m.pluginUUID}`] ?? { moduleID: m.moduleID, pluginUUID: m.pluginUUID, fields: {} };
  const data = Object.fromEntries(Object.entries(m.moduleData ?? {}).map(([k, v]) => [k, isWrapper(v) ? encodeValue(entry, k, v) : { $t: '?', $raw: clone(v) }]));
  const out = { [moduleRef(m)]: data };
  if (m.isExecuted !== false || m.groupName !== '') out.$meta = { isExecuted: m.isExecuted, groupName: m.groupName };
  return out;
}

function decodeModule(spec) {
  const keys = Object.keys(spec).filter(k => k !== '$meta');
  if (keys.length !== 1) throw new Error(`a run step needs exactly one module, got: ${keys.join(', ') || 'none'}`);
  const entry = resolveModule(keys[0]);
  const moduleData = Object.fromEntries(Object.entries(spec[keys[0]] ?? {})
    .map(([k, v]) => [k, isPlainObject(v) && v.$t === '?' ? clone(v.$raw) : decodeValue(entry, k, v)]));
  return {
    moduleID: entry.moduleID,
    pluginUUID: entry.pluginUUID,
    moduleData,
    isExecuted: spec.$meta?.isExecuted ?? false,
    groupName: spec.$meta?.groupName ?? ''
  };
}

// ---------------------------------------------------------------- states

// Bridge gives a state an entity named after itself, except child-workflow calls and a junction's $main.
const defaultEntities = (name, t) => (t.childConversation || name.endsWith('$main') ? {} : { [name]: '?' });

function blankTransit(name) {
  return {
    question: '', retryHelpTxt: '', entities: {}, checkValue: [], state: name, required: false,
    anyFilledEntity: false, ctxToParse: [], nextState: [], runModules: [], answer: '', runTime: {},
    groupName: '', childConversation: '', childInput: {}, childRan: false, childOutput: {}
  };
}

const PASSTHROUGH = ['question', 'retryHelpTxt', 'checkValue', 'required', 'anyFilledEntity', 'ctxToParse', 'answer', 'runTime', 'groupName', 'childRan'];

function childRef(id, workspace, index) {
  const hit = index.byId.get(id);
  if (!hit) return { childId: id };
  return hit.workspace === workspace ? { child: hit.name } : { child: { workspace: hit.workspace, name: hit.name } };
}

function childId(ref, workspace, index) {
  const ws = isPlainObject(ref) ? ref.workspace : workspace;
  const name = isPlainObject(ref) ? ref.name : ref;
  const id = index.byName.get(`${ws}/${name}`);
  if (!id) throw new Error(`child workflow "${name}" not found in workspace ${ws}`);
  return id;
}

function encodeState(name, t, workspace, index, renameNext) {
  const s = {};
  if (t.runModules.length) s.run = t.runModules.map(encodeModule);
  const next = t.nextState.map(renameNext);
  if (next.length === 1) s.next = next[0];
  else if (next.length > 1) s.next = next;
  if (t.childConversation) Object.assign(s, childRef(t.childConversation, workspace, index));
  if (Object.keys(t.childInput).length) s.input = clone(t.childInput);
  if ('childIterator' in t) s.iterator = t.childIterator;
  if (Object.keys(t.childOutput).length) s.output = clone(t.childOutput);
  if (!same(t.entities, defaultEntities(name, t))) s.entities = clone(t.entities);
  if (t.state !== name) s.stateField = t.state;
  const blank = blankTransit(name);
  for (const k of PASSTHROUGH) if (!same(t[k], blank[k])) s[k] = clone(t[k]);
  return s;
}

function decodeState(name, s, workspace, index, resolveNext) {
  if (s.raw) return { ...clone(s.raw), state: s.raw.state ?? name };
  const t = blankTransit(name);
  t.runModules = (s.run ?? []).map(decodeModule);
  const next = s.next === undefined ? [] : Array.isArray(s.next) ? s.next : [s.next];
  t.nextState = next.map(resolveNext);
  if (s.child !== undefined) t.childConversation = childId(s.child, workspace, index);
  if (s.childId !== undefined) t.childConversation = s.childId;
  if (s.input) t.childInput = clone(s.input);
  if ('iterator' in s) t.childIterator = s.iterator;
  if (s.output) t.childOutput = clone(s.output);
  t.entities = s.entities ? clone(s.entities) : defaultEntities(name, t);
  if (s.stateField !== undefined) t.state = s.stateField;
  for (const k of PASSTHROUGH) if (k in s) t[k] = clone(s[k]);
  return t;
}

// ---------------------------------------------------------------- junctions

function junctionGroups(transits) {
  const groups = {};
  for (const name of Object.keys(transits)) {
    const i = name.indexOf('$');
    if (i > 0) (groups[name.slice(0, i)] ??= []).push(name.slice(i + 1));
  }
  return Object.entries(groups).filter(([base, parts]) => {
    if (base in transits || !parts.includes('start') || !parts.includes('main')) return false;
    const start = transits[`${base}$start`];
    const main = transits[`${base}$main`];
    const paths = parts.filter(p => p !== 'start' && p !== 'main');
    return start.runModules.length === 1 && same(start.nextState, [`${base}$main`])
      && main.runModules.length === 0 && same([...main.nextState].sort(), paths.map(p => `${base}$${p}`).sort())
      && paths.every(p => transits[`${base}$${p}`].runModules.length === 0 && transits[`${base}$${p}`].nextState.length <= 1);
  }).map(([base]) => base);
}

// Bridge marks every state of a junction, and its module, with the junction's name as groupName,
// and marks all but $start as required. A run stops at $start when they are missing.
const junctionDefaults = (base, part) => ({ groupName: base, required: part !== 'start' });

function dropJunctionDefaults(rest, t, base, part) {
  const out = { ...rest };
  for (const [k, v] of Object.entries(junctionDefaults(base, part))) {
    if (t[k] === v) delete out[k];
    else out[k] = t[k];
  }
  return out;
}

function foldJunction(base, transits, workspace, index, renameNext) {
  const start = transits[`${base}$start`];
  const main = transits[`${base}$main`];
  const mod = start.runModules[0];
  const junction = encodeModule(mod);
  if (mod.isExecuted === false && mod.groupName === base) delete junction.$meta;
  else junction.$meta = { isExecuted: mod.isExecuted, groupName: mod.groupName };
  const paths = {};
  const extra = {};
  for (const target of main.nextState) {
    const p = target.slice(base.length + 1);
    const t = transits[target];
    paths[p] = t.nextState.length ? renameNext(t.nextState[0]) : null;
    const rest = dropJunctionDefaults(encodeState(target, { ...t, nextState: [] }, workspace, index, renameNext), t, base, p);
    if (Object.keys(rest).length) extra[p] = rest;
  }
  const s = { junction, paths };
  const startRest = dropJunctionDefaults(
    encodeState(`${base}$start`, { ...start, runModules: [], nextState: [] }, workspace, index, renameNext), start, base, 'start');
  const mainRest = dropJunctionDefaults(
    encodeState(`${base}$main`, { ...main, nextState: [] }, workspace, index, renameNext), main, base, 'main');
  if (Object.keys(startRest).length) s.startExtra = startRest;
  if (Object.keys(mainRest).length) s.mainExtra = mainRest;
  if (Object.keys(extra).length) s.pathExtra = extra;
  return s;
}

function unfoldJunction(base, s, workspace, index, resolveNext) {
  const out = {};
  const pathNames = Object.keys(s.paths);
  const part = (name, extra) => ({ ...junctionDefaults(base, name), ...(extra ?? {}) });
  const junction = s.junction.$meta ? s.junction : { ...s.junction, $meta: { isExecuted: false, groupName: base } };
  const start = decodeState(`${base}$start`, { ...part('start', s.startExtra), run: [junction], next: undefined }, workspace, index, resolveNext);
  start.nextState = [`${base}$main`];
  if (!s.startExtra?.entities) start.entities = { [`${base}$start`]: '?' };
  out[`${base}$start`] = start;
  const main = decodeState(`${base}$main`, part('main', s.mainExtra), workspace, index, resolveNext);
  main.nextState = pathNames.map(p => `${base}$${p}`);
  out[`${base}$main`] = main;
  for (const p of pathNames) {
    const name = `${base}$${p}`;
    const t = decodeState(name, part(p, s.pathExtra?.[p]), workspace, index, resolveNext);
    t.nextState = s.paths[p] === null ? [] : [resolveNext(s.paths[p])];
    out[name] = t;
  }
  return out;
}

// ---------------------------------------------------------------- workflow

export function compile(doc, index, workspace) {
  const junctions = new Set(Object.entries(doc.states).filter(([, s]) => s.junction).map(([n]) => n));
  const resolveNext = n => (junctions.has(n) ? `${n}$start` : n);
  const transits = {};
  for (const [name, s] of Object.entries(doc.states)) {
    if (s.junction) Object.assign(transits, unfoldJunction(name, s, workspace, index, resolveNext));
    else transits[name] = decodeState(name, s, workspace, index, resolveNext);
  }
  return { startState: resolveNext(doc.start), transits };
}

export function decompile(w, index) {
  const attempt = fold => {
    const bases = fold ? junctionGroups(w.transits) : [];
    const folded = new Set(bases);
    const renameNext = n => (n.endsWith('$start') && folded.has(n.slice(0, -6)) ? n.slice(0, -6) : n);
    const states = {};
    const inJunction = new Set(bases.flatMap(b => Object.keys(w.transits).filter(n => n.startsWith(`${b}$`))));
    for (const [name, t] of Object.entries(w.transits)) {
      if (inJunction.has(name)) continue;
      const s = encodeState(name, t, w.workspace, index, renameNext);
      let ok = false;
      try { ok = same(decodeState(name, s, w.workspace, index, x => (folded.has(x) ? `${x}$start` : x)), t); } catch { ok = false; }
      states[name] = ok ? s : { raw: clone(t) };
    }
    for (const b of bases) states[b] = foldJunction(b, w.transits, w.workspace, index, renameNext);
    return { workflow: w.intent, start: renameNext(w.startState), states };
  };
  const original = { startState: w.startState, transits: w.transits };
  for (const fold of [true, false]) {
    const doc = attempt(fold);
    try { if (same(compile(doc, index, w.workspace), original)) return doc; } catch { /* fall through */ }
  }
  return {
    workflow: w.intent, start: w.startState,
    states: Object.fromEntries(Object.entries(w.transits).map(([n, t]) => [n, { raw: clone(t) }]))
  };
}
