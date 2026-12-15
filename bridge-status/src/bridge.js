import { config } from './config.js';

const PATHS = Object.freeze({
  workspace: '/api/query/workspace?pagination=1',
  basectx: '/api/query/basectx?pagination=1',
  conversation: '/api/query/conversation?pagination=1&metadata=true',
  request: '/api/query/request?pagination=1'
});

const BODY_KEYS = Object.freeze(['filters', 'fromRecord', 'maxRecords', 'orderBy', 'page']);

const RUN_DETAIL = /^\/api\/request\/[0-9A-Fa-f-]{36}\/conversation\/[0-9A-Za-z_-]{36,52}\?workflowdata=true$/;

function guard(resource, body) {
  if (!Object.prototype.hasOwnProperty.call(PATHS, resource)) {
    throw new Error(`REFUSED: resource not allowlisted: ${resource}`);
  }
  if (!/\.bridge\.smartsheet\.com$/.test(config.host)) {
    throw new Error(`REFUSED: host not allowlisted: ${config.host}`);
  }
  if (body === null || typeof body !== 'object' || Array.isArray(body)) {
    throw new Error('REFUSED: body must be a JSON object');
  }
  const bad = Object.keys(body).filter(k => !BODY_KEYS.includes(k));
  if (bad.length) throw new Error(`REFUSED: body contains non-query keys: ${bad.join(',')}`);
}

const sleep = ms => new Promise(r => setTimeout(r, ms));

async function query(resource, body, space, attempt = 0) {
  guard(resource, body);
  const url = `https://${config.host}${PATHS[resource]}`;
  const headers = {
    'x-converse-token': config.key,
    'content-type': 'application/json',
    accept: 'application/json'
  };
  if (space) headers['x-converse-space'] = space;

  let res;
  try {
    res = await fetch(url, {
      method: 'POST',
      headers,
      body: JSON.stringify(body),
      redirect: 'error',
      signal: AbortSignal.timeout(45000)
    });
  } catch (err) {
    if (attempt < 3) { await sleep(2 ** attempt * 1000); return query(resource, body, space, attempt + 1); }
    throw new Error(`${resource}: ${err.message}`);
  }

  if (res.status === 429 || res.status >= 500) {
    const budget = res.status === 429 ? 3 : 1;
    if (attempt < budget) { await sleep(2 ** attempt * 1500); return query(resource, body, space, attempt + 1); }
  }
  if (!res.ok) throw new Error(`${resource}: HTTP ${res.status}`);

  const json = await res.json();
  if (!json || !Array.isArray(json.data)) {
    throw new Error(`${resource}: unexpected response shape (no data array)`);
  }
  return json;
}

export async function listWorkspaces() {
  const out = await query('workspace', {
    filters: [{ field: 'state', condition: 'IS_EQUAL_TO', value: ['ACTIVE'] }]
  });
  return out.data.map(w => ({ uuid: w.objectUUID, name: w.name }));
}

export async function listWorkflows(space) {
  const all = [];
  let from = 0;
  for (;;) {
    const out = await query('basectx', {
      fromRecord: from,
      maxRecords: 50,
      orderBy: [{ field: 'intent', assending: true }]
    }, space);
    for (const f of out.data) {
      all.push({
        uuid: f.objectUUID,
        intent: f.intent,
        isSystem: f.isSystem ? 1 : 0,
        steps: Array.isArray(f.transits) ? f.transits.length : 0
      });
    }
    from += out.data.length;
    if (!out.data.length || from >= (out.info?.total ?? from)) break;
  }
  return all;
}

const DAY_NS = 86400000n * 1000000n;
const nowNs = () => BigInt(Date.now()) * 1000000n;

function mapRun(r) {
  return {
    uuid: r.objectUUID,
    intent: r.intent,
    space: r.workspace,
    state: r.state,
    transit: r.currentTransit || null,
    createNs: String(r.createTime),
    updateNs: r.lastUpdateTime ? String(r.lastUpdateTime) : null,
    requestUUID: r.requestUUID || null
  };
}

async function pageFrom(space, intent, sinceNs, max, cap) {
  const runs = [];
  let from = 0;
  for (;;) {
    const out = await query('conversation', {
      fromRecord: from,
      maxRecords: max,
      filters: [
        { field: 'intent', value: [intent], condition: 'IS_EQUAL_TO' },
        { field: 'createTime', value: [String(sinceNs)], condition: 'IS_GREATER_THAN' }
      ],
      orderBy: [{ field: 'createTime', ascending: false }]
    }, space);
    for (const r of out.data) runs.push(mapRun(r));
    from += out.data.length;
    if (!out.data.length || runs.length >= cap || from >= (out.info?.total ?? from)) break;
  }
  return runs;
}

export async function listRuns(space, intent, { sinceNs = null, windowDays = [7, 30, 90], max = 50, cap = 500 } = {}) {
  if (sinceNs && sinceNs !== '0') return pageFrom(space, intent, sinceNs, max, cap);

  for (const days of windowDays) {
    const since = nowNs() - DAY_NS * BigInt(days);
    let runs;
    try {
      runs = await pageFrom(space, intent, since, max, cap);
    } catch (err) {
      if (days === windowDays[windowDays.length - 1]) throw err;
      continue;
    }
    if (runs.length) return runs;
  }
  return [];
}

export async function findRun(space, intent, createNs) {
  const out = await query('conversation', {
    fromRecord: 0,
    maxRecords: 1,
    filters: [
      { field: 'intent', value: [intent], condition: 'IS_EQUAL_TO' },
      { field: 'createTime', value: [String(BigInt(createNs) - 1n)], condition: 'IS_GREATER_THAN' }
    ],
    orderBy: [{ field: 'createTime', ascending: true }]
  }, space);
  return out.data.length ? mapRun(out.data[0]) : null;
}

export async function getRunDetail(requestUUID, objectUUID) {
  const path = `/api/request/${requestUUID}/conversation/${objectUUID}?workflowdata=true`;
  if (!RUN_DETAIL.test(path)) throw new Error(`REFUSED: run detail path failed shape check: ${path}`);
  if (!/\.bridge\.smartsheet\.com$/.test(config.host)) throw new Error(`REFUSED: host not allowlisted: ${config.host}`);

  const res = await fetch(`https://${config.host}${path}`, {
    method: 'GET',
    headers: { 'x-converse-token': config.key, accept: 'application/json' },
    redirect: 'error',
    signal: AbortSignal.timeout(45000)
  });
  if (!res.ok) throw new Error(`run detail: HTTP ${res.status}`);
  const json = await res.json();
  const err = json?.runtimeData?.errorInfo;
  const first = Array.isArray(err) && err.length ? err[err.length - 1] : null;
  const transit = json?.runtimeData?.workflowTransits?.[json.currentTransit];
  const mod = Array.isArray(transit?.runModules) ? transit.runModules.find(m => m.isExecuted === false) : null;
  return {
    step: json.currentTransit ?? null,
    module: first?.module ?? mod?.moduleID ?? null,
    message: first?.errorMessage ?? null,
    sheetId: mod?.moduleData?.sheet?.value != null ? String(mod.moduleData.sheet.value) : null
  };
}

export async function listWorkspaceRuns(space, sinceNs, { max = 100, cap = 2000 } = {}) {
  const runs = [];
  let from = 0;
  let total = null;
  for (;;) {
    const out = await query('conversation', {
      fromRecord: from,
      maxRecords: max,
      filters: [{ field: 'createTime', value: [String(sinceNs)], condition: 'IS_GREATER_THAN' }],
      orderBy: [{ field: 'createTime', ascending: true }]
    }, space);
    total = out.info?.total ?? total;
    for (const r of out.data) runs.push(mapRun(r));
    from += out.data.length;
    if (!out.data.length || runs.length >= cap || from >= (total ?? from)) break;
  }
  return { runs, capped: total !== null && runs.length < total };
}

export async function countRuns(space, intent) {
  const out = await query('conversation', {
    fromRecord: 0,
    maxRecords: 1,
    filters: [{ field: 'intent', value: [intent], condition: 'IS_EQUAL_TO' }]
  }, space);
  return out.info?.total ?? 0;
}
