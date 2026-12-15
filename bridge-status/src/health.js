export const STATE_LABEL = Object.freeze({
  0: 'In Progress',
  1: 'Awaiting User Input',
  2: 'Stopped by Error',
  3: 'On Hold',
  4: 'Stopped',
  5: 'Completed'
});

export const FAILED_STATES = Object.freeze([2, 4]);
export const OK_STATE = 5;

export function nsToMs(ns) {
  if (ns === null || ns === undefined) return null;
  return Number(BigInt(ns) / 1000000n);
}

export function classify(row, nowMs, stuckMinutes) {
  if (row.last_state === null || row.last_state === undefined) return 'IDLE';
  if (FAILED_STATES.includes(row.last_state)) return 'FAIL';
  if (row.last_state === OK_STATE) return 'PASS';
  const ageMin = (nowMs - nsToMs(row.last_ns)) / 60000;
  return ageMin > stuckMinutes ? 'STUCK' : 'RUNNING';
}

export function workflowUrl(host, space, intent) {
  return `https://${host}/?workspace=${encodeURIComponent(space)}#/designer/${encodeURIComponent(intent)}`;
}

export function decorate(rows, nowMs, stuckMinutes, host) {
  return rows.map(r => {
    const status = classify(r, nowMs, stuckMinutes);
    return {
      intent: r.intent,
      space: r.space_name || r.space,
      url: host ? workflowUrl(host, r.space, r.intent) : null,
      status,
      stateLabel: r.last_state === null ? null : STATE_LABEL[r.last_state] ?? `state ${r.last_state}`,
      failingStep: status === 'FAIL' ? r.last_transit : null,
      failingModule: status === 'FAIL' ? r.err_module : null,
      errorMessage: status === 'FAIL' ? r.err_message : null,
      errorSheetId: status === 'FAIL' && /^[0-9]+$/.test(r.err_sheet ?? '') ? r.err_sheet : null,
      lastRunMs: nsToMs(r.last_ns),
      lastOkMs: nsToMs(r.last_ok),
      lastBadMs: nsToMs(r.last_bad),
      spaceOkMs: nsToMs(r.space_ok_ns),
      history: (() => { try { return JSON.parse(r.history || '[]'); } catch { return []; } })(),
      recent: (() => { try { return JSON.parse(r.history || '[]').map(h => h.s); } catch { return []; } })(),
      runCount: r.run_count,
      steps: r.steps
    };
  });
}

export const RANK = Object.freeze({ FAIL: 0, STUCK: 1, RUNNING: 2, IDLE: 3, PASS: 4 });

export function recentTally(recent) {
  if (!Array.isArray(recent) || !recent.length) return null;
  const n = recent.length;
  const ok = recent.filter(s => s === 5).length;
  let streak = 0;
  for (const s of recent) { if (s === 5) break; streak += 1; }
  return { ok, n, streak };
}

export function isUnverified(r, nowMs, unverifiedAfterHours = 2) {
  if (r.status !== 'FAIL' || !r.lastRunMs) return false;
  const t = recentTally(r.recent);
  if (t && t.streak > 1) return false;
  if (nowMs - r.lastRunMs < unverifiedAfterHours * 3600000) return false;
  return Boolean(r.spaceOkMs && r.spaceOkMs > r.lastRunMs);
}

