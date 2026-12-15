import { listWorkspaces, listWorkflows, listRuns, listWorkspaceRuns, getRunDetail, findRun } from './bridge.js';
import * as store from './db.js';
import { config } from './config.js';
import { decorate } from './health.js';
import { createNotifier, renderFailureEmail } from './notify/index.js';

async function pool(items, width, worker) {
  const results = [];
  let cursor = 0;
  const runners = Array.from({ length: Math.min(width, items.length) }, async () => {
    for (;;) {
      const i = cursor++;
      if (i >= items.length) return;
      try {
        results.push(await worker(items[i]));
      } catch (err) {
        results.push({ error: `${items[i]?.intent ?? items[i]?.name ?? 'item'}: ${err.message}` });
      }
    }
  });
  await Promise.all(runners);
  return results;
}

export async function sweep({ onProgress = () => {} } = {}) {
  const now = Date.now();
  const sweepId = store.beginSweep(now);
  const errors = [];
  let inserted = 0;

  try {
    const spaces = await listWorkspaces();
    for (const s of spaces) store.saveWorkspace(s, now);
    onProgress({ phase: 'workspaces', count: spaces.length });

    const flowResults = await pool(spaces, config.concurrency, async space => {
      const flows = await listWorkflows(space.uuid);
      for (const f of flows) store.saveWorkflow(f, space.uuid, now);
      return { space: space.uuid, flows: flows.length };
    });
    for (const r of flowResults) if (r.error) errors.push(r.error);

    const discovered = store.listWorkflowRows();
    onProgress({ phase: 'workflows', count: discovered.length });

    const before = statusIndex();

    const unseeded = interleaveBySpace(store.unseededWorkflows());
    if (unseeded.length) {
      onProgress({ phase: 'seed', count: unseeded.length });
      let done = 0;
      const seeded = await pool(unseeded, config.concurrency, async row => {
        const t0 = Date.now();
        const runs = await listRuns(row.space, row.intent, {
          windowDays: config.seedWindowDays, max: 50, cap: 500
        });
        if (runs.length) inserted += store.saveRuns(runs, Date.now());
        store.setCursor(row.space, row.intent, runs.length
          ? runs.reduce((a, b) => (BigInt(a.createNs) > BigInt(b.createNs) ? a : b)).createNs
          : '0');
        const ms = Date.now() - t0;
        if (ms > config.slowQueryMs) console.warn(`[slow:seed] ${ms}ms ${row.space_name} / ${row.intent}`);
        done += 1;
        if (done % 25 === 0) onProgress({ phase: 'seed', done, total: unseeded.length });
        return { ok: true };
      });
      for (const r of seeded) if (r.error) errors.push(r.error);
    }

    const spaces2 = store.spaceCursors();
    onProgress({ phase: 'incremental', count: spaces2.length });
    const incr = await pool(spaces2, config.concurrency, async sp => {
      if (!sp.cursor_ns) return { ok: true };
      const t0 = Date.now();
      const { runs, capped } = await listWorkspaceRuns(sp.uuid, sp.cursor_ns, { max: 100, cap: config.spaceCap });
      if (capped) console.warn(`[backlog] ${sp.name}: more runs than the ${config.spaceCap} cap, catching up next sweep`);
      if (runs.length) {
        inserted += store.saveRuns(runs, Date.now());
        const newest = runs.reduce((a, b) => (BigInt(a.createNs) > BigInt(b.createNs) ? a : b)).createNs;
        store.setSpaceCursor(sp.uuid, newest);
        const perFlow = new Map();
        for (const r of runs) {
          const cur = perFlow.get(r.intent);
          if (!cur || BigInt(r.createNs) > BigInt(cur)) perFlow.set(r.intent, r.createNs);
        }
        for (const [intent, ns] of perFlow) store.setCursor(sp.uuid, intent, ns);
      }
      const ms = Date.now() - t0;
      if (ms > config.slowQueryMs) console.warn(`[slow:incr] ${ms}ms ${sp.name} (${runs.length} runs)`);
      return { ok: true };
    });
    for (const r of incr) if (r.error) errors.push(r.error);

    const needDetail = store.failingRunsNeedingDetail(config.errorDetailLimit);
    if (needDetail.length) {
      onProgress({ phase: 'errors', count: needDetail.length });
      const det = await pool(needDetail, config.concurrency, async r => {
        try {
          let req = r.request_uuid;
          if (!req) {
            const found = await findRun(r.space, r.intent, r.create_ns);
            if (found?.uuid === r.uuid && found.requestUUID) {
              req = found.requestUUID;
              store.setRequestUuid(r.uuid, req);
            }
          }
          if (!req) { store.markErrorChecked(r.uuid, Date.now()); return { ok: true }; }
          const e = await getRunDetail(req, r.uuid);
          store.saveRunError(r.uuid, e, Date.now());
        } catch (err) {
          store.markErrorChecked(r.uuid, Date.now());
          throw err;
        }
        return { ok: true };
      });
      for (const d of det) if (d.error) errors.push(d.error);
    }

    const after = statusIndex();
    const transitions = [];
    for (const [key, row] of after) {
      const prev = before.get(key);
      if (row.status !== 'FAIL') continue;
      if (prev && prev.status === 'FAIL') continue;
      const alert = store.getAlert(key);
      if (alert && alert.status === 'FAIL' && alert.since_ns === String(row.lastRunMs)) continue;
      transitions.push(row);
    }

    if (transitions.length) await dispatch(transitions);
    for (const [key, row] of after) store.setAlert(key, row.status, String(row.lastRunMs), Date.now());

    store.finishSweep(sweepId, Date.now(), errors.length === 0, discovered.length, inserted, errors.slice(0, 20).join('\n') || null);
    return { workflows: discovered.length, inserted, transitions: transitions.length, errors };
  } catch (err) {
    store.finishSweep(sweepId, Date.now(), false, 0, inserted, err.message);
    throw err;
  }
}

function interleaveBySpace(rows) {
  const buckets = new Map();
  for (const r of rows) {
    if (!buckets.has(r.space)) buckets.set(r.space, []);
    buckets.get(r.space).push(r);
  }
  const queues = [...buckets.values()];
  const out = [];
  for (let i = 0; out.length < rows.length; i++) {
    for (const q of queues) if (i < q.length) out.push(q[i]);
  }
  return out;
}

function statusIndex() {
  const rows = decorate(store.statusRows(), Date.now(), config.stuckMinutes, config.host);
  return new Map(rows.map(r => [`${r.space}::${r.intent}`, r]));
}

async function dispatch(transitions) {
  try {
    const notifier = createNotifier();
    const mail = renderFailureEmail(transitions, config.tz);
    const res = await notifier.send({ ...mail, to: config.alertTo });
    console.log(`[notify:${notifier.name}] ${transitions.length} transition(s), delivered=${res.delivered}${res.reason ? ` (${res.reason})` : ''}`);
  } catch (err) {
    console.error(`[notify] failed: ${err.message}`);
  }
}
