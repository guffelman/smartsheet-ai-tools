import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, readFileSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { Bridge, loadConfig } from '../src/client.js';

function setup(responses) {
  const dir = mkdtempSync(join(tmpdir(), 'bb-'));
  const calls = [];
  const fetchImpl = async (url, init) => {
    calls.push({ url, method: init.method, space: init.headers['x-converse-space'], body: init.body && JSON.parse(init.body) });
    const r = responses.shift() ?? { status: 200, body: {} };
    return { ok: r.status < 400, status: r.status, text: async () => JSON.stringify(r.body) };
  };
  const bridge = new Bridge({
    host: 'x.bridge.smartsheet.com', key: 'k', sandboxWorkspaces: ['SANDBOX'], sandboxSheets: [],
    snapshotDir: join(dir, 'snap'), auditLog: join(dir, 'audit.log')
  }, fetchImpl);
  return { bridge, calls, dir };
}

const compiled = { startState: 'A', transits: { A: { state: 'A' } } };

test('saving outside the sandbox is refused before any request', async () => {
  const { bridge, calls } = setup([]);
  await assert.rejects(bridge.save('PROD', 'Flow', compiled), /REFUSED/);
  assert.equal(calls.length, 0);
});

test('updating a sandbox workflow snapshots the current version, then PUTs by id', async () => {
  const existing = { objectUUID: 'U-1', intent: 'Flow', workspace: 'SANDBOX', startState: 'Old', transits: {}, keys: {} };
  const { bridge, calls } = setup([{ status: 200, body: existing }, { status: 200, body: {} }]);
  const r = await bridge.save('SANDBOX', 'Flow', compiled);
  assert.equal(r.action, 'updated');
  assert.deepEqual(JSON.parse(readFileSync(r.snapshot, 'utf8')), existing);
  assert.deepEqual(calls.map(c => `${c.method} ${new URL(c.url).pathname} ${c.space}`),
    ['GET /api/conversation/Flow SANDBOX', 'PUT /api/conversation/U-1 SANDBOX']);
  assert.equal(calls[1].body.startState, 'A');
  assert.equal(calls[1].body.objectUUID, 'U-1');
});

test('a new sandbox workflow is created with POST', async () => {
  const { bridge, calls } = setup([{ status: 500, body: { errorMsg: 'not found' } }, { status: 200, body: {} }]);
  const r = await bridge.save('SANDBOX', 'Flow', compiled);
  assert.equal(r.action, 'created');
  assert.equal(calls[1].method, 'POST');
  assert.equal(calls[1].body.workspace, 'SANDBOX');
});

test('a name that resolves to another workspace is refused', async () => {
  const { bridge, calls } = setup([{ status: 200, body: { objectUUID: 'U-9', workspace: 'PROD' } }]);
  await assert.rejects(bridge.save('SANDBOX', 'Flow', compiled), /resolved to workspace PROD/);
  assert.equal(calls.length, 1);
});

test('every request is written to the audit log', async () => {
  const { bridge, dir } = setup([{ status: 200, body: { data: [] } }]);
  await bridge.workspaces();
  assert.match(readFileSync(join(dir, 'audit.log'), 'utf8'), /POST\t\/api\/query\/workspace/);
});

test('a missing host is reported before any request', async () => {
  const { bridge, calls } = setup([]);
  bridge.config.host = '';
  await assert.rejects(bridge.workspaces(), /BRIDGE_HOST is not set/);
  assert.equal(calls.length, 0);
});

test('restore refuses a snapshot whose id is not the live workflow in the sandbox', async () => {
  const live = { objectUUID: 'U-1', intent: 'Flow', workspace: 'SANDBOX' };
  const { bridge, calls, dir } = setup([{ status: 200, body: live }, { status: 200, body: live }]);
  const file = join(dir, 'snap.json');
  writeFileSync(file, JSON.stringify({ ...live, objectUUID: 'U-PROD' }));
  await assert.rejects(bridge.restore('SANDBOX', file), /REFUSED/);
  assert.deepEqual(calls.map(c => c.method), ['GET']);
  writeFileSync(file, JSON.stringify(live));
  await bridge.restore('SANDBOX', file);
  assert.deepEqual(calls.map(c => c.method), ['GET', 'GET', 'PUT']);
});

test('a host that only ends like Bridge is refused', () => {
  process.env.BRIDGE_HOST = 'example.com/x.bridge.smartsheet.com';
  try { assert.throws(() => loadConfig('missing.json'), /host not allowed/); } finally { delete process.env.BRIDGE_HOST; }
});

test('save and restore refuse a sheet outside sandboxSheets before any request', async () => {
  const { bridge, calls, dir } = setup([]);
  const transits = { A: { runModules: [{ moduleData: { sheet: { value: 222, type: 'NUMBER', isArray: false } } }] } };
  await assert.rejects(bridge.save('SANDBOX', 'Flow', { startState: 'A', transits }), /sandboxSheets/);
  const file = join(dir, 'snap.json');
  writeFileSync(file, JSON.stringify({ objectUUID: 'U-1', intent: 'Flow', workspace: 'SANDBOX', transits }));
  await assert.rejects(bridge.restore('SANDBOX', file), /sandboxSheets/);
  assert.equal(calls.length, 0);
});

test('a sheet counts as a reference only when the whole value is one', async () => {
  const { bridge, calls } = setup([{ status: 404, body: {} }, { status: 200, body: {} }]);
  const using = value => ({ startState: 'A', transits: { A: { runModules: [{ moduleData: { sheet: { value, type: 'DERIVED', isArray: false } } }] } } });
  for (const value of ['222{{x}}', '{{a}}222{{b}}', ['{{a}}']]) await assert.rejects(bridge.save('SANDBOX', 'Flow', using(value)), /sandboxSheets/);
  assert.equal(calls.length, 0);
  assert.equal((await bridge.save('SANDBOX', 'Flow', using('{{runtime.sheetID}}'))).action, 'created');
});
