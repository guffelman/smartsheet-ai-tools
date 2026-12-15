import { config } from '../config.js';
import { createNoopNotifier } from './noop.js';
import { createGraphNotifier } from './graph.js';

const REGISTRY = {
  noop: () => createNoopNotifier(),
  graph: () => createGraphNotifier(config.graph)
};

export function createNotifier(name = config.notifier) {
  const make = REGISTRY[name];
  if (!make) throw new Error(`unknown notifier: ${name} (have: ${Object.keys(REGISTRY).join(', ')})`);
  return make();
}

const esc = s => String(s ?? '').replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`).replaceAll('&#38;', '&amp;');

export function renderFailureEmail(transitions, tz) {
  const fmt = ms => ms === null ? 'never' :
    new Intl.DateTimeFormat('en-US', { timeZone: tz, dateStyle: 'medium', timeStyle: 'short' }).format(new Date(ms));

  const rows = transitions.map(t => `
    <tr>
      <td style="padding:6px 12px;border-bottom:1px solid #ddd"><a href="${esc(t.url)}"><strong>${esc(t.intent)}</strong></a></td>
      <td style="padding:6px 12px;border-bottom:1px solid #ddd">${esc(t.space)}</td>
      <td style="padding:6px 12px;border-bottom:1px solid #ddd;font-family:monospace">${esc(t.failingStep || '')}${t.failingModule ? ` / ${esc(t.failingModule)}` : ''}</td>
      <td style="padding:6px 12px;border-bottom:1px solid #ddd">${esc(t.errorMessage || '')}</td>
      <td style="padding:6px 12px;border-bottom:1px solid #ddd">${fmt(t.lastRunMs)}</td>
      <td style="padding:6px 12px;border-bottom:1px solid #ddd">${fmt(t.lastOkMs)}</td>
    </tr>`).join('');

  const n = transitions.length;
  return {
    subject: `Bridge: ${n} workflow${n === 1 ? '' : 's'} started failing`,
    html: `<div style="font-family:system-ui,sans-serif">
      <p>${n} Bridge workflow${n === 1 ? ' has' : 's have'} moved into a failing state. Times are ${esc(tz)}.</p>
      <table style="border-collapse:collapse;font-size:14px">
        <tr style="text-align:left;background:#f3f3f3">
          <th style="padding:6px 12px">Workflow</th><th style="padding:6px 12px">Workspace</th>
          <th style="padding:6px 12px">Failing step</th><th style="padding:6px 12px">Error</th><th style="padding:6px 12px">Failed at</th>
          <th style="padding:6px 12px">Last success</th>
        </tr>${rows}
      </table></div>`
  };
}
