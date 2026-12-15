import { createServer } from 'node:http';
import { readFile } from 'node:fs/promises';
import { join, extname, normalize } from 'node:path';
import { fileURLToPath } from 'node:url';
import { config, assertConfig } from './config.js';
import * as store from './db.js';
import { decorate, RANK, STATE_LABEL, recentTally, isUnverified } from './health.js';
import { sweep } from './collect.js';

assertConfig();

const PUBLIC = join(fileURLToPath(new URL('../', import.meta.url)), 'public');
const MIME = { '.html': 'text/html; charset=utf-8', '.css': 'text/css; charset=utf-8', '.js': 'text/javascript; charset=utf-8', '.svg': 'image/svg+xml' };

let sweeping = false;
let lastError = null;

async function runSweep(reason) {
  if (sweeping) return { skipped: true };
  sweeping = true;
  const t0 = Date.now();
  try {
    const res = await sweep();
    lastError = null;
    console.log(`[sweep:${reason}] ${((Date.now() - t0) / 1000).toFixed(1)}s workflows=${res.workflows} new_runs=${res.inserted} transitions=${res.transitions} errors=${res.errors.length}`);
    return res;
  } catch (err) {
    lastError = err.message;
    console.error(`[sweep:${reason}] failed: ${err.message}`);
    return { error: err.message };
  } finally {
    sweeping = false;
  }
}

function payload() {
  const rows = decorate(store.statusRows(), Date.now(), config.stuckMinutes, config.host);
  const now = Date.now();
  for (const r of rows) r.unverified = isUnverified(r, now, config.unverifiedAfterHours);
  rows.sort((a, b) => RANK[a.status] - RANK[b.status] || (b.lastRunMs ?? 0) - (a.lastRunMs ?? 0));

  const counts = rows.reduce((acc, r) => { acc[r.status] = (acc[r.status] || 0) + 1; return acc; }, {});
  const spaces = new Map();
  for (const r of rows) {
    const s = spaces.get(r.space) || { space: r.space, total: 0, fail: 0, stuck: 0, pass: 0, idle: 0 };
    s.total += 1;
    if (r.status === 'FAIL') s.fail += 1;
    else if (r.status === 'STUCK') s.stuck += 1;
    else if (r.status === 'PASS') s.pass += 1;
    else if (r.status === 'IDLE') s.idle += 1;
    spaces.set(r.space, s);
  }

  const feed = store.feedRows(80).map(r => ({
    intent: r.intent,
    space: r.space_name,
    state: r.state,
    stateLabel: STATE_LABEL[r.state] ?? `state ${r.state}`,
    transit: r.transit,
    atMs: Number(BigInt(r.create_ns) / 1000000n)
  }));

  const s = store.lastSweep();
  return {
    tz: config.tz,
    generatedAt: Date.now(),
    counts,
    total: rows.length,
    workflows: rows,
    spaces: [...spaces.values()].sort((a, b) => b.fail - a.fail || a.space.localeCompare(b.space)),
    feed,
    sweep: s ? {
      startedAt: s.started_at, finishedAt: s.finished_at, ok: !!s.ok,
      scanned: s.workflows_scanned, inserted: s.runs_inserted, errors: s.errors
    } : null,
    sweeping,
    lastError,
    intervalMs: config.sweepIntervalMs
  };
}

const LOOPBACK = ['127.0.0.1', 'localhost', '::1'];
const hostName = h => String(h ?? '').replace(/:\d+$/, '').replace(/^\[|\]$/g, '').toLowerCase();

async function handle(req, res) {
  const send = (code, body, type = 'application/json') => {
    res.writeHead(code, { 'content-type': type, 'cache-control': 'no-store' });
    res.end(typeof body === 'string' ? body : JSON.stringify(body));
  };

  // A page on another site can point its own name at 127.0.0.1, so a loopback server checks Host.
  if (LOOPBACK.includes(config.bindHost) && !LOOPBACK.includes(hostName(req.headers.host))) return send(403, { error: 'host not allowed' });
  let url;
  try { url = new URL(req.url, 'http://localhost'); } catch { return send(400, { error: 'bad request' }); }

  if (url.pathname === '/api/state') return send(200, payload());
  if (url.pathname === '/api/sweep' && req.method === 'POST') {
    const out = await runSweep('manual');
    return send(200, out);
  }

  const rel = url.pathname === '/' ? 'index.html' : normalize(url.pathname).replace(/^(\.\.[/\\])+/, '').replace(/^\//, '');
  try {
    const buf = await readFile(join(PUBLIC, rel));
    return send(200, buf.toString(), MIME[extname(rel)] || 'application/octet-stream');
  } catch {
    return send(404, { error: 'not found' });
  }
}

const server = createServer((req, res) => {
  handle(req, res).catch(err => {
    console.error(`[http] ${err.message}`);
    if (!res.headersSent) res.writeHead(500, { 'content-type': 'application/json' });
    res.end('{"error":"internal error"}');
  });
});

server.listen(config.port, config.bindHost, () => {
  console.log(`bridge-status on http://${config.bindHost}:${config.port}  (tz ${config.tz}, sweep every ${config.sweepIntervalMs / 1000}s)`);
  runSweep('startup');
  setInterval(() => runSweep('timer'), config.sweepIntervalMs);
});
