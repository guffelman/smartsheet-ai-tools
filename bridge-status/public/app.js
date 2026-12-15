const LAMP = { FAIL: '■', STUCK: '▲', RUNNING: '▶', PASS: '●', IDLE: '○' };
const ORDER = ['FAIL', 'STUCK', 'RUNNING', 'PASS', 'IDLE'];

let tz = 'UTC';

const el = id => document.getElementById(id);
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));

function absolute(ms) {
  if (!ms) return 'never';
  return new Intl.DateTimeFormat('en-US', {
    timeZone: tz, month: 'short', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: true, timeZoneName: 'short'
  }).format(new Date(ms));
}

function relative(ms) {
  if (!ms) return '';
  const secs = Math.round((ms - Date.now()) / 1000);
  const units = [['day', 86400], ['hour', 3600], ['minute', 60]];
  const rtf = new Intl.RelativeTimeFormat('en-US', { numeric: 'auto' });
  for (const [unit, size] of units) {
    if (Math.abs(secs) >= size) return rtf.format(Math.round(secs / size), unit);
  }
  return rtf.format(Math.round(secs), 'second');
}

const INTERMITTENT_HOURS = 24;

function tally(recent) {
  if (!Array.isArray(recent) || !recent.length) return null;
  const n = recent.length;
  const ok = recent.filter(s => s === 5).length;
  let streak = 0;
  for (const s of recent) { if (s === 5) break; streak += 1; }
  return { ok, n, streak };
}

function recoveryNote(f) {
  if (f.status !== 'FAIL' && f.status !== 'STUCK') return '';
  if (f.unverified) {
    return `<span class="unverified">${LAMP.IDLE} not retried since &middot; this workspace has run fine since ${esc(relative(f.spaceOkMs))}, so this may already be fixed</span>`;
  }
  const t = tally(f.recent);
  const since = f.lastOkMs ? ` &middot; last success ${esc(absolute(f.lastOkMs))}` : '';
  if (t && t.n >= 4) {
    if (t.ok === 0 || t.streak >= 5) {
      return `<span class="no-ok">${LAMP.IDLE} failed the last ${t.streak} run${t.streak === 1 ? '' : 's'} in a row${since}</span>`;
    }
    if (t.streak === 1) {
      return `<span class="also-ok">${LAMP.PASS} only the most recent run failed &middot; ${t.ok} of the last ${t.n} succeeded</span>`;
    }
    return `<span class="part-ok">${LAMP.STUCK} failed the last ${t.streak} runs &middot; ${t.ok} of the last ${t.n} succeeded</span>`;
  }
  if (!f.lastOkMs) return `<span class="no-ok">${LAMP.IDLE} no successful run on record</span>`;
  return `<span class="no-ok">${LAMP.IDLE} last succeeded ${esc(relative(f.lastOkMs))}, before this failure</span>`;
}

function flowRow(f) {
  const where = f.status === 'FAIL'
    ? `stopped on <span class="step">${esc(f.failingStep || 'unknown step')}</span>${f.failingModule ? ` <span class="mod">${esc(f.failingModule)}</span>` : ''}`
    : esc(f.stateLabel || 'no runs recorded');
  const why = f.errorMessage ? `<span class="why">${esc(tidyError(f.errorMessage))}</span>` : '';
  const sheet = f.errorSheetId
    ? `<a class="sheet" href="https://app.smartsheet.com/sheets/${esc(f.errorSheetId)}" target="_blank" rel="noopener">sheet ${esc(f.errorSheetId)}</a>`
    : '';
  const name = f.url
    ? `<a class="name-link" href="${esc(f.url)}" target="_blank" rel="noopener">${esc(f.intent)}</a>`
    : esc(f.intent);
  return `<div class="flow s-${f.status}${f.unverified ? ' is-unverified' : ''}">
    <span class="lamp" aria-hidden="true">${LAMP[f.status]}</span>
    <span class="name">${name}<br><span class="space">${esc(f.space)}</span></span>
    <span class="detail"><span class="label">${f.status}</span> &middot; ${where}${why}${sheet}</span>
    <span class="when">${esc(absolute(f.lastRunMs))}<br>${esc(relative(f.lastRunMs))}</span>
  </div>`;
}

function tidyError(msg) {
  return String(msg)
    .replace(/^workflow execution failed:\s*/i, '')
    .replace(/failed to execute extension module\s*:\s*/i, '')
    .replace(/\s+/g, ' ')
    .trim();
}

function render(d) {
  tz = d.tz;

  const attention = d.workflows.filter(f => f.status === 'FAIL' || f.status === 'STUCK');
  el('failing').innerHTML = attention.length
    ? attention.map(flowRow).join('')
    : `<p class="all-clear">${LAMP.PASS} No workflow is currently failing.</p>`;

  el('counts').innerHTML = ORDER.map(s => `<li class="s-${s}">
      <span class="lamp" aria-hidden="true">${LAMP[s]}</span>
      <span class="label">${s}</span>
      <span class="n">${d.counts[s] || 0}</span>
    </li>`).join('') + `<li class="s-IDLE"><span aria-hidden="true"></span><span class="label">TOTAL</span><span class="n">${d.total}</span></li>`;

  el('feed').innerHTML = d.feed.map(r => {
    const status = r.state === 5 ? 'PASS' : (r.state === 2 || r.state === 4) ? 'FAIL' : 'RUNNING';
    return `<li class="s-${status}">
      <span class="lamp" aria-hidden="true">${LAMP[status]}</span>
      <span class="fname">${esc(r.intent)} <span class="space">${esc(r.space)}</span>${r.transit ? ` <span class="detail">${esc(r.transit)}</span>` : ''}</span>
      <span class="ftime">${esc(absolute(r.atMs))}</span>
    </li>`;
  }).join('');

  el('spaces').innerHTML = d.spaces.map(s => `<tr class="${s.fail ? 'has-fail' : ''}">
      <td>${esc(s.space)}</td><td>${s.total}</td><td>${s.fail}</td><td>${s.idle}</td>
    </tr>`).join('');

  const sw = d.sweep;
  el('meta').innerHTML = [
    ['Last sweep', sw?.finishedAt ? `${absolute(sw.finishedAt)} (${relative(sw.finishedAt)})` : 'pending'],
    ['Duration', sw?.finishedAt && sw?.startedAt ? `${((sw.finishedAt - sw.startedAt) / 1000).toFixed(1)}s` : '-'],
    ['Workflows scanned', sw?.scanned ?? '-'],
    ['New runs stored', sw?.inserted ?? '-'],
    ['Interval', `${d.intervalMs / 1000}s`],
    ['Timezone', d.tz],
    ['Collector errors', d.lastError || sw?.errors || 'none']
  ].map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join('');

  const s = el('sweep');
  s.textContent = d.sweeping ? 'sweeping...' : (d.lastError ? `error: ${d.lastError}` : `${d.total} workflows tracked`);
  s.dataset.state = d.lastError ? 'error' : 'ok';
}

async function load() {
  try {
    const res = await fetch('/api/state');
    render(await res.json());
  } catch (err) {
    const s = el('sweep');
    s.textContent = `cannot reach collector: ${err.message}`;
    s.dataset.state = 'error';
  }
}

el('refresh').addEventListener('click', async e => {
  e.target.disabled = true;
  e.target.textContent = 'Sweeping...';
  try { await fetch('/api/sweep', { method: 'POST' }); await load(); }
  finally { e.target.disabled = false; e.target.textContent = 'Sweep now'; }
});

load();
setInterval(load, 15000);
