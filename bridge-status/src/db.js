import { DatabaseSync } from 'node:sqlite';
import { mkdirSync } from 'node:fs';
import { dirname } from 'node:path';
import { config } from './config.js';

mkdirSync(dirname(config.dbPath), { recursive: true });
export const db = new DatabaseSync(config.dbPath);

db.exec(`
PRAGMA journal_mode = WAL;
PRAGMA synchronous = NORMAL;

CREATE TABLE IF NOT EXISTS workspaces (
  uuid TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  last_seen INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS workflows (
  uuid TEXT PRIMARY KEY,
  space TEXT NOT NULL,
  intent TEXT NOT NULL,
  is_system INTEGER NOT NULL DEFAULT 0,
  steps INTEGER NOT NULL DEFAULT 0,
  first_seen INTEGER NOT NULL,
  last_seen INTEGER NOT NULL,
  cursor_ns TEXT
);
CREATE INDEX IF NOT EXISTS idx_workflows_space ON workflows(space);

CREATE TABLE IF NOT EXISTS runs (
  uuid TEXT PRIMARY KEY,
  space TEXT NOT NULL,
  intent TEXT NOT NULL,
  state INTEGER NOT NULL,
  transit TEXT,
  create_ns TEXT NOT NULL,
  update_ns TEXT,
  seen_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_runs_flow ON runs(space, intent, create_ns DESC);
CREATE INDEX IF NOT EXISTS idx_runs_time ON runs(create_ns DESC);
CREATE INDEX IF NOT EXISTS idx_runs_state ON runs(state, create_ns DESC);
CREATE INDEX IF NOT EXISTS idx_runs_space_state ON runs(space, state, create_ns DESC);

CREATE TABLE IF NOT EXISTS sweeps (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  started_at INTEGER NOT NULL,
  finished_at INTEGER,
  ok INTEGER,
  workflows_scanned INTEGER DEFAULT 0,
  runs_inserted INTEGER DEFAULT 0,
  errors TEXT
);

CREATE TABLE IF NOT EXISTS alert_state (
  flow_key TEXT PRIMARY KEY,
  status TEXT NOT NULL,
  since_ns TEXT,
  notified_at INTEGER
);
`);

for (const ddl of [
  'ALTER TABLE workspaces ADD COLUMN cursor_ns TEXT',
  'ALTER TABLE runs ADD COLUMN request_uuid TEXT',
  'ALTER TABLE runs ADD COLUMN err_step TEXT',
  'ALTER TABLE runs ADD COLUMN err_module TEXT',
  'ALTER TABLE runs ADD COLUMN err_message TEXT',
  'ALTER TABLE runs ADD COLUMN err_sheet TEXT',
  'ALTER TABLE runs ADD COLUMN err_checked INTEGER'
]) { try { db.exec(ddl); } catch { } }

const stmt = {
  upsertWorkspace: db.prepare(`INSERT INTO workspaces (uuid,name,last_seen) VALUES (?,?,?)
    ON CONFLICT(uuid) DO UPDATE SET name=excluded.name, last_seen=excluded.last_seen`),
  upsertWorkflow: db.prepare(`INSERT INTO workflows (uuid,space,intent,is_system,steps,first_seen,last_seen)
    VALUES (?,?,?,?,?,?,?)
    ON CONFLICT(uuid) DO UPDATE SET intent=excluded.intent, steps=excluded.steps, last_seen=excluded.last_seen`),
  insertRun: db.prepare(`INSERT OR IGNORE INTO runs (uuid,space,intent,state,transit,create_ns,update_ns,seen_at,request_uuid)
    VALUES (?,?,?,?,?,?,?,?,?)`),
  saveErr: db.prepare(`UPDATE runs SET err_step=?, err_module=?, err_message=?, err_sheet=?, err_checked=? WHERE uuid=?`),
  markChecked: db.prepare(`UPDATE runs SET err_checked=? WHERE uuid=?`),
  setCursor: db.prepare(`UPDATE workflows SET cursor_ns=? WHERE space=? AND intent=?`),
  startSweep: db.prepare(`INSERT INTO sweeps (started_at) VALUES (?)`),
  endSweep: db.prepare(`UPDATE sweeps SET finished_at=?, ok=?, workflows_scanned=?, runs_inserted=?, errors=? WHERE id=?`),
  setSpaceCursor: db.prepare(`UPDATE workspaces SET cursor_ns=? WHERE uuid=?`),
  getAlert: db.prepare(`SELECT * FROM alert_state WHERE flow_key=?`),
  setAlert: db.prepare(`INSERT INTO alert_state (flow_key,status,since_ns,notified_at) VALUES (?,?,?,?)
    ON CONFLICT(flow_key) DO UPDATE SET status=excluded.status, since_ns=excluded.since_ns, notified_at=excluded.notified_at`)
};

export const saveWorkspace = (w, now) => stmt.upsertWorkspace.run(w.uuid, w.name, now);
export const saveWorkflow = (f, space, now) =>
  stmt.upsertWorkflow.run(f.uuid, space, f.intent, f.isSystem, f.steps, now, now);
export const setCursor = (space, intent, ns) => stmt.setCursor.run(ns, space, intent);
export const setSpaceCursor = (space, ns) => stmt.setSpaceCursor.run(ns, space);

export function spaceCursors() {
  return db.prepare(`SELECT s.uuid, s.name, COALESCE(s.cursor_ns, (SELECT MAX(create_ns) FROM runs r WHERE r.space = s.uuid)) AS cursor_ns
    FROM workspaces s ORDER BY s.name`).all();
}

export function unseededWorkflows() {
  return db.prepare(`SELECT w.space, w.intent, s.name AS space_name FROM workflows w
    LEFT JOIN workspaces s ON s.uuid = w.space
    WHERE w.cursor_ns IS NULL ORDER BY s.name, w.intent`).all();
}
export const beginSweep = now => Number(stmt.startSweep.run(now).lastInsertRowid);
export const finishSweep = (id, now, ok, scanned, inserted, errors) =>
  stmt.endSweep.run(now, ok ? 1 : 0, scanned, inserted, errors, id);
export const getAlert = key => stmt.getAlert.get(key);
export const setAlert = (key, status, sinceNs, at) => stmt.setAlert.run(key, status, sinceNs, at);

export function saveRuns(runs, now) {
  let inserted = 0;
  const tx = db.prepare('BEGIN');
  tx.run();
  try {
    for (const r of runs) {
      const res = stmt.insertRun.run(r.uuid, r.space, r.intent, r.state, r.transit, r.createNs, r.updateNs, now, r.requestUUID ?? null);
      inserted += res.changes;
    }
    db.prepare('COMMIT').run();
  } catch (e) {
    db.prepare('ROLLBACK').run();
    throw e;
  }
  return inserted;
}

export const saveRunError = (uuid, e, now) => stmt.saveErr.run(e.step, e.module, e.message, e.sheetId, now, uuid);
export const markErrorChecked = (uuid, now) => stmt.markChecked.run(now, uuid);
export const setRequestUuid = (uuid, req) => db.prepare('UPDATE runs SET request_uuid=? WHERE uuid=?').run(req, uuid);

export function failingRunsNeedingDetail(limit = 120) {
  return db.prepare(`
    WITH latest AS (
      SELECT r.*, ROW_NUMBER() OVER (PARTITION BY r.space, r.intent ORDER BY r.create_ns DESC) rn FROM runs r
    )
    SELECT uuid, space, intent, request_uuid, create_ns FROM latest
    WHERE rn = 1 AND state IN (2,4) AND err_checked IS NULL
    ORDER BY create_ns DESC LIMIT ?`).all(limit);
}

export function listWorkflowRows() {
  return db.prepare(`SELECT w.uuid, w.space, w.intent, w.cursor_ns, s.name AS space_name
    FROM workflows w LEFT JOIN workspaces s ON s.uuid = w.space
    ORDER BY s.name, w.intent`).all();
}

export function statusRows() {
  return db.prepare(`
    WITH latest AS (
      SELECT space, intent, state, transit, create_ns, err_module, err_message, err_sheet,
             ROW_NUMBER() OVER (PARTITION BY space, intent ORDER BY create_ns DESC) rn
      FROM runs
    ),
    agg AS (
      SELECT space, intent,
             MAX(CASE WHEN state=5 THEN create_ns END) AS last_ok,
             MAX(CASE WHEN state IN (2,4) THEN create_ns END) AS last_bad,
             COUNT(*) AS run_count
      FROM runs GROUP BY space, intent
    )
    SELECT w.intent, w.space, s.name AS space_name, w.steps,
           l.state AS last_state, l.transit AS last_transit, l.create_ns AS last_ns,
           l.err_module, l.err_message, l.err_sheet,
           (SELECT json_group_array(json_object('s', state, 'ns', create_ns, 't', transit)) FROM
              (SELECT state, create_ns, transit FROM runs r2 WHERE r2.space=w.space AND r2.intent=w.intent
               ORDER BY r2.create_ns DESC LIMIT 20)) AS history,
           (SELECT MAX(create_ns) FROM runs r3 WHERE r3.space=w.space AND r3.state=5) AS space_ok_ns,
           a.last_ok, a.last_bad, COALESCE(a.run_count,0) AS run_count
    FROM workflows w
    LEFT JOIN workspaces s ON s.uuid = w.space
    LEFT JOIN latest l ON l.space = w.space AND l.intent = w.intent AND l.rn = 1
    LEFT JOIN agg a ON a.space = w.space AND a.intent = w.intent
    ORDER BY s.name, w.intent
  `).all();
}

export function feedRows(limit = 100) {
  return db.prepare(`SELECT r.intent, r.state, r.transit, r.create_ns, s.name AS space_name
    FROM runs r LEFT JOIN workspaces s ON s.uuid = r.space
    ORDER BY r.create_ns DESC LIMIT ?`).all(limit);
}

export function lastSweep() {
  return db.prepare(`SELECT * FROM sweeps ORDER BY id DESC LIMIT 1`).get();
}
