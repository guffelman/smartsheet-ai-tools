import { assertConfig } from './config.js';
import { sweep } from './collect.js';

assertConfig();
const started = Date.now();
const res = await sweep({ onProgress: p => console.log('[sweep]', JSON.stringify(p)) });
console.log(`[sweep] done in ${((Date.now() - started) / 1000).toFixed(1)}s`, JSON.stringify(res));
if (res.errors.length) console.error(`[sweep] ${res.errors.length} error(s):\n` + res.errors.slice(0, 10).join('\n'));
