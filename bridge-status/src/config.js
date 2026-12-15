const num = (v, d) => (v === undefined || v === '' ? d : Number(v));

export const HOST_OK = /^[a-z0-9-]+(\.[a-z0-9-]+)*\.bridge\.smartsheet\.com$/i;

export const config = {
  allowedHosts: (process.env.ALLOWED_HOSTS || 'localhost,127.0.0.1,::1').split(',').map(s => s.trim().toLowerCase()).filter(Boolean),
  bindHost: process.env.BIND_HOST || '127.0.0.1',
  host: process.env.BRIDGE_HOST || '',
  key: process.env.BRIDGE_KEY || '',
  dbPath: process.env.DB_PATH || './data/bridge.db',
  port: num(process.env.PORT, 8787),
  tz: process.env.DISPLAY_TZ || 'UTC',
  sweepIntervalMs: num(process.env.SWEEP_INTERVAL_MS, 300000),
  concurrency: num(process.env.CONCURRENCY, 8),
  seedWindowDays: (process.env.SEED_WINDOW_DAYS || "7").split(",").map(Number),
  stuckMinutes: num(process.env.STUCK_MINUTES, 120),
  unverifiedAfterHours: num(process.env.UNVERIFIED_AFTER_HOURS, 2),
  slowQueryMs: num(process.env.SLOW_QUERY_MS, 5000),
  spaceCap: num(process.env.SPACE_RUN_CAP, 2000),
  errorDetailLimit: num(process.env.ERROR_DETAIL_LIMIT, 150),
  notifier: process.env.NOTIFIER || 'noop',
  alertTo: (process.env.ALERT_TO || '').split(',').map(s => s.trim()).filter(Boolean),
  graph: {
    tenantId: process.env.GRAPH_TENANT_ID || '',
    clientId: process.env.GRAPH_CLIENT_ID || '',
    clientSecret: process.env.GRAPH_CLIENT_SECRET || '',
    sender: process.env.GRAPH_SENDER || ''
  }
};

export function assertConfig() {
  if (!config.key) throw new Error('BRIDGE_KEY is not set');
  if (!config.host) throw new Error('BRIDGE_HOST is not set (for example your-tenant.bridge.smartsheet.com)');
  if (!HOST_OK.test(config.host)) throw new Error(`BRIDGE_HOST not allowlisted: ${config.host}`);
}
