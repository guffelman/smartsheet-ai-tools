// Checks a compact workflow document before it is compiled or pushed.
// Findings: { level: 'error' | 'warning', code, state?, message }.
import { readFileSync } from 'node:fs';
import { compile, resolveModule } from './format.js';
import { isPlainObject, isWrapper } from './wrap.js';

const catalog = JSON.parse(readFileSync(new URL('./catalog.json', import.meta.url), 'utf8'));
const PLUGIN_NAMES = new Set(Object.values(catalog.plugins));
const SHEET_FIELDS = new Set(['sheet', 'sheetID', 'sheetId']);

const asList = n => (n === undefined ? [] : Array.isArray(n) ? n : [n]);

function* strings(v) {
  if (typeof v === 'string') yield v;
  else if (Array.isArray(v)) for (const x of v) yield* strings(x);
  else if (isPlainObject(v)) for (const x of Object.values(v)) yield* strings(x);
}

const stepsOf = s => [...(s.run ?? []), ...(s.junction ? [s.junction] : [])];
const moduleKey = spec => Object.keys(spec).find(k => k !== '$meta');

function runs(s) {
  const out = [];
  for (const spec of stepsOf(s)) {
    try {
      const m = resolveModule(moduleKey(spec));
      out.push({ plugin: m.plugin ?? null, moduleID: m.moduleID });
    } catch {
      out.push({ plugin: null, moduleID: moduleKey(spec) });
    }
  }
  return out;
}

function* sheetValues(v) {
  if (Array.isArray(v)) for (const x of v) yield* sheetValues(x);
  else if (isPlainObject(v)) {
    for (const [field, x] of Object.entries(v)) {
      if (SHEET_FIELDS.has(field)) yield isWrapper(x) ? x.value : x;
      else yield* sheetValues(x);
    }
  }
}

// Resolved only when the workflow runs, so it can be reported but not checked.
const isRef = v => typeof v === 'string' && /^\{\{[^{}]+\}\}$/.test(v.trim());

function* sheetsIn(transits) {
  for (const [state, t] of Object.entries(transits ?? {})) {
    for (const value of sheetValues((t.runModules ?? []).map(m => m.moduleData))) yield { state, value };
  }
}

export const uncheckedSheets = transits => [...sheetsIn(transits)].filter(x => isRef(x.value));

// The last check before any write: what is about to be saved, however it was produced.
export function assertSafeTransits(transits, sandboxSheets) {
  for (const { state, value } of sheetsIn(transits)) {
    if (!isRef(value) && !sandboxSheets.includes(String(value))) throw new Error(`REFUSED: "${state}" uses sheet ${JSON.stringify(value)}, which is not in sandboxSheets`);
  }
  if ([...strings(transits)].some(x => x.includes('<redacted'))) throw new Error('REFUSED: the workflow contains a redacted value');
}

export function validate(doc, index, workspace, opts = {}) {
  const findings = [];
  const add = (level, code, state, message) => findings.push({ level, code, ...(state ? { state } : {}), message });
  const names = Object.keys(doc.states);
  const known = new Set(names);
  // Expanded junction names (X$start, X$success, ...) are valid reference targets too.
  const expanded = new Map();
  for (const [n, s] of Object.entries(doc.states)) {
    if (!s.junction) continue;
    expanded.set(`${n}$start`, n);
    for (const p of ['main', ...Object.keys(s.paths ?? {})]) expanded.set(`${n}$${p}`, n);
  }

  if (!known.has(doc.start)) add('error', 'missing-start', null, `start state "${doc.start}" does not exist`);

  for (const [name, s] of Object.entries(doc.states)) {
    if (s.raw) {
      if ([...strings(s.raw)].some(x => x.includes('<redacted'))) add('error', 'redacted-value', name, `"${name}" contains a redacted value; put the real value back before pushing`);
      continue;
    }
    for (const target of asList(s.next)) {
      if (!known.has(target)) add('error', 'missing-state', target, `"${name}" goes to "${target}", which does not exist`);
    }
    for (const [p, target] of Object.entries(s.paths ?? {})) {
      if (target !== null && !known.has(target)) add('error', 'missing-state', target, `"${name}" path ${p} goes to "${target}", which does not exist`);
    }
    if (s.child !== undefined) {
      const ws = isPlainObject(s.child) ? s.child.workspace : workspace;
      const child = isPlainObject(s.child) ? s.child.name : s.child;
      if (!index.byName.has(`${ws}/${child}`)) add('error', 'missing-child', name, `child workflow "${child}" not found in workspace ${ws}`);
    }
    if (s.childId !== undefined && !index.byId.has(s.childId)) add('error', 'missing-child', name, `child workflow id ${s.childId} not found`);

    const bad = new Set();
    for (const text of strings(s)) {
      if (text.includes('<redacted')) bad.add('redacted');
      for (const m of text.matchAll(/states\.([^{}|]+)/g)) {
        const rest = m[1];
        const target = [...known, ...expanded.keys()].filter(n => rest === n || rest.startsWith(`${n}.`)).sort((a, b) => b.length - a.length)[0];
        if (!target) { bad.add(`unknown state in "${m[0]}"`); continue; }
        const [plugin, moduleID] = rest.slice(target.length + 1).split('.');
        const owner = doc.states[expanded.get(target) ?? target];
        const ran = runs(owner);
        if (!ran.length || !PLUGIN_NAMES.has(plugin)) continue;
        // Plugin names are inferred from references, so only the module name is compared.
        if (!ran.some(r => r.moduleID === moduleID)) {
          bad.add(`"${target}" does not run ${plugin}.${moduleID}`);
        }
      }
    }
    if (bad.delete('redacted')) add('error', 'redacted-value', name, `"${name}" contains a redacted value; put the real value back before pushing`);
    for (const why of bad) add('error', 'bad-reference', name, why);
  }

  // Sheets are checked on the compiled workflow, which is exactly what gets pushed.
  if (opts.sandboxSheets) {
    let transits = {};
    try { transits = compile(doc, index, workspace).transits; } catch (e) { add('error', 'compile-failed', null, e.message); }
    for (const { state, value } of sheetsIn(transits)) {
      const name = expanded.get(state) ?? state;
      if (isRef(value)) add('warning', 'sheet-unchecked', name, `sheet comes from ${value}; make sure it resolves to a sandbox sheet`);
      else if (!opts.sandboxSheets.includes(String(value))) add('error', 'sheet-not-allowed', name, `sheet ${JSON.stringify(value)} is not a sandbox sheet`);
    }
  }

  // Reachability from the start state.
  if (known.has(doc.start)) {
    const seen = new Set();
    const stack = [doc.start];
    while (stack.length) {
      const n = stack.pop();
      if (seen.has(n) || !known.has(n)) continue;
      seen.add(n);
      const s = doc.states[n];
      const raw = s.raw ? s.raw.nextState.map(t => expanded.get(t) ?? t) : [];
      stack.push(...asList(s.next), ...Object.values(s.paths ?? {}).filter(Boolean), ...raw);
    }
    for (const n of names) if (!seen.has(n)) add('warning', 'unreachable', n, `"${n}" cannot be reached from the start state`);
  } else {
    for (const n of names) add('warning', 'unreachable', n, `"${n}" cannot be reached (no valid start state)`);
  }
  return findings;
}
