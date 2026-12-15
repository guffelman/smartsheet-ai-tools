// Bridge HTTP client. Reads go anywhere on the tenant. Writes go only to workspaces listed in
// sandboxWorkspaces, and every write snapshots the current workflow first so it can be restored.
// Saving to any other workspace is refused.
import { appendFileSync, mkdirSync, readFileSync, writeFileSync, existsSync } from 'node:fs';
import { join } from 'node:path';
import { assertSafeTransits } from './validate.js';

export function loadConfig(path = 'bridge-builder.config.json') {
  const file = existsSync(path) ? JSON.parse(readFileSync(path, 'utf8')) : {};
  const config = {
    host: process.env.BRIDGE_HOST || file.host || '',
    key: process.env.BRIDGE_KEY || '',
    sandboxWorkspaces: file.sandboxWorkspaces ?? [],
    sandboxSheets: (file.sandboxSheets ?? []).map(String),
    snapshotDir: file.snapshotDir ?? 'snapshots',
    auditLog: file.auditLog ?? '.bridge-audit.log'
  };
  if (config.host && !/^[a-z0-9-]+(\.[a-z0-9-]+)*\.bridge\.smartsheet\.com$/i.test(config.host)) throw new Error(`host not allowed: ${config.host}`);
  return config;
}

export class Bridge {
  constructor(config, fetchImpl = globalThis.fetch) {
    this.config = config;
    this.fetch = fetchImpl;
  }

  isSandbox(space) {
    return this.config.sandboxWorkspaces.includes(space);
  }

  audit(method, path, space) {
    appendFileSync(this.config.auditLog, `${new Date().toISOString()}\t${method}\t${path}\t${space ?? '-'}\n`);
  }

  async request(method, path, { space, body } = {}) {
    if (!this.config.host) throw new Error('BRIDGE_HOST is not set (for example your-tenant.bridge.smartsheet.com)');
    if (!this.config.key) throw new Error('BRIDGE_KEY is not set');
    const headers = { 'x-converse-token': this.config.key, accept: 'application/json' };
    if (space) headers['x-converse-space'] = space;
    if (body !== undefined) headers['content-type'] = 'application/json';
    this.audit(method, path, space);
    const res = await this.fetch(`https://${this.config.host}${path}`, {
      method, headers, body: body === undefined ? undefined : JSON.stringify(body),
      redirect: 'error', signal: AbortSignal.timeout(60000)
    });
    const text = await res.text();
    const json = text ? JSON.parse(text) : null;
    if (!res.ok) throw new Error(`${method} ${path}: HTTP ${res.status} ${json?.errorMsg ?? text.slice(0, 200)}`);
    return json;
  }

  // ------------------------------------------------------------ reads

  async workspaces() {
    const out = await this.request('POST', '/api/query/workspace?pagination=1', {
      body: { filters: [{ field: 'state', condition: 'IS_EQUAL_TO', value: ['ACTIVE'] }], maxRecords: 500 }
    });
    return out.data.map(w => ({ uuid: w.objectUUID, name: w.name }));
  }

  async workflows(space) {
    const all = [];
    for (let from = 0; ; from += 200) {
      const out = await this.request('POST', '/api/query/basectx?pagination=1', { space, body: { fromRecord: from, maxRecords: 200 } });
      all.push(...out.data.filter(w => w.workspace === space));
      if (out.data.length < 200) return all;
    }
  }

  async workflow(space, name) {
    return this.request('GET', `/api/conversation/${encodeURIComponent(name)}`, { space });
  }

  // ------------------------------------------------------------ writes (sandbox only)

  assertSandbox(space, what) {
    if (!this.isSandbox(space)) throw new Error(`REFUSED: ${what} in workspace ${space}, which is not in sandboxWorkspaces`);
  }

  snapshot(space, name, record) {
    const dir = join(this.config.snapshotDir, space, name.replace(/[^A-Za-z0-9_.-]/g, '_'));
    mkdirSync(dir, { recursive: true });
    const file = join(dir, `${new Date().toISOString().replace(/[:.]/g, '-')}.json`);
    writeFileSync(file, JSON.stringify(record, null, 2));
    return file;
  }

  // Creates or replaces a workflow. `compiled` is { startState, transits } from format.compile().
  async save(space, name, compiled) {
    this.assertSandbox(space, `saving "${name}"`);
    assertSafeTransits(compiled.transits, this.config.sandboxSheets);
    let existing = null;
    try { existing = await this.workflow(space, name); } catch (e) { if (!/HTTP (404|500)/.test(e.message)) throw e; }
    if (existing?.workspace && existing.workspace !== space) throw new Error(`REFUSED: "${name}" resolved to workspace ${existing.workspace}, not ${space}`);
    if (existing) {
      const snap = this.snapshot(space, name, existing);
      const record = { ...existing, startState: compiled.startState, transits: compiled.transits };
      await this.request('PUT', `/api/conversation/${encodeURIComponent(existing.objectUUID)}`, { space, body: record });
      return { action: 'updated', snapshot: snap };
    }
    const record = { intent: name, startState: compiled.startState, transits: compiled.transits, workspace: space };
    await this.request('POST', '/api/conversation/', { space, body: record });
    return { action: 'created', snapshot: null };
  }

  async restore(space, snapshotFile) {
    this.assertSandbox(space, `restoring ${snapshotFile}`);
    const record = JSON.parse(readFileSync(snapshotFile, 'utf8'));
    if (record.workspace !== space) throw new Error(`REFUSED: snapshot belongs to workspace ${record.workspace}`);
    assertSafeTransits(record.transits, this.config.sandboxSheets);
    const live = await this.workflow(space, record.intent);
    if (live?.workspace !== space || live.objectUUID !== record.objectUUID) {
      throw new Error(`REFUSED: snapshot of "${record.intent}" does not match the live workflow in workspace ${space}`);
    }
    this.snapshot(space, record.intent, live);
    await this.request('PUT', `/api/conversation/${encodeURIComponent(record.objectUUID)}`, { space, body: record });
  }
}
