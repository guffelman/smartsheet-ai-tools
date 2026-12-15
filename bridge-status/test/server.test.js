import { test } from 'node:test';
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { connect } from 'node:net';
import { mkdtempSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

const PORT = 18791;
const at = p => fileURLToPath(new URL(p, import.meta.url));
const raw = (path, host) => new Promise((resolve, reject) => {
  let out = '';
  const s = connect(PORT, '127.0.0.1', () => s.write(`GET ${path} HTTP/1.1\r\nHost: ${host}\r\nConnection: close\r\n\r\n`));
  s.on('data', d => { out += d; }).on('end', () => resolve(Number(out.split(' ')[1]))).on('error', reject);
});

for (const bind of ['', '0.0.0.0']) test(`bad requests and unknown hosts are refused (bind ${bind || 'default'})`, async t => {
  const env = { ...process.env, PORT, BRIDGE_KEY: 'k', BRIDGE_HOST: 'x.bridge.smartsheet.com', DB_PATH: join(mkdtempSync(join(tmpdir(), 'bs-')), 'b.db') };
  delete env.ALLOWED_HOSTS;
  env.BIND_HOST = bind;
  const child = spawn(process.execPath, ['--import', at('fake-bridge.mjs'), at('../src/server.js')], { env });
  t.after(() => child.kill());
  const line = await new Promise((resolve, reject) => {
    child.stdout.once('data', d => resolve(String(d)));
    child.once('exit', code => reject(new Error(`server exited ${code}`)));
  });
  assert.equal(await raw('//', 'localhost'), 400);
  assert.equal(await raw('/api/state', 'bad host'), 403);
  assert.equal(await raw('/api/state', 'evil.example'), 403);
  assert.equal(await raw('/api/state', `localhost:${PORT}`), 200);
  assert.ok(line.includes(bind || '127.0.0.1'));
  const gone = new Promise(resolve => child.once('close', resolve));
  child.kill();
  await gone;
});
