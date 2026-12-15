// Builds src/catalog.json from a folder of basectx query results (one JSON file per workspace).
// The catalog records, per module, its plugin and the usual type of every moduleData field path.
// It holds names and types only, never values, so it is safe to commit.
// usage: node scripts/build-catalog.js <corpus-dir> <out.json>
import { readFileSync, readdirSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { isWrapper, kindOf, typeOf } from '../src/wrap.js';

const [dir, out] = process.argv.slice(2);
const workflows = readdirSync(dir)
  .filter(f => f.endsWith('.json'))
  .flatMap(f => JSON.parse(readFileSync(join(dir, f), 'utf8')).data ?? []);


const fieldTypes = {};
const pluginNames = {};
const moduleKeys = new Set();

function walk(key, path, v) {
  if (!isWrapper(v)) return;
  const t = typeOf(v);
  const kind = kindOf(v.value);
  const slot = (((fieldTypes[key] ??= {})[path] ??= {})[kind] ??= {});
  slot[t] = (slot[t] ?? 0) + 1;
  if (v.type === 'PARAM' && v.value && typeof v.value === 'object' && !Array.isArray(v.value)) {
    for (const [k, child] of Object.entries(v.value)) walk(key, `${path}.${k}`, child);
  }
}

for (const w of workflows) {
  const text = JSON.stringify(w.transits);
  for (const [state, t] of Object.entries(w.transits ?? {})) {
    for (const m of t.runModules ?? []) {
      const key = `${m.moduleID}|${m.pluginUUID}`;
      moduleKeys.add(key);
      for (const [k, v] of Object.entries(m.moduleData ?? {})) walk(key, k, v);
      const ref = new RegExp(`states\\.${state.replace(/[$.*+?^()[\]{}|\\]/g, '\\$&')}\\.([A-Za-z0-9_]+)\\.${m.moduleID}\\b`);
      const hit = text.match(ref);
      if (hit) ((pluginNames[m.pluginUUID] ??= {})[hit[1]] = (pluginNames[m.pluginUUID][hit[1]] ?? 0) + 1);
    }
  }
}

const top = counts => Object.entries(counts).sort((a, b) => b[1] - a[1])[0][0];
const plugins = Object.fromEntries(Object.entries(pluginNames).map(([uuid, c]) => [uuid, top(c)]));
const modules = {};
for (const key of [...moduleKeys].sort()) {
  const [moduleID, pluginUUID] = key.split('|');
  modules[key] = {
    moduleID,
    pluginUUID,
    plugin: plugins[pluginUUID] ?? null,
    fields: Object.fromEntries(Object.entries(fieldTypes[key] ?? {}).sort()
      .map(([p, kinds]) => [p, Object.fromEntries(Object.entries(kinds).sort().map(([k, c]) => [k, top(c)]))]))
  };
}
writeFileSync(out, JSON.stringify({ plugins, modules }, null, 2) + '\n');
console.log(`${out}: ${Object.keys(modules).length} modules, ${Object.keys(plugins).length} plugins named`);
