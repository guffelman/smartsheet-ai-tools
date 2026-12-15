import { test } from 'node:test';
import assert from 'node:assert/strict';
import { classify, recentTally } from '../src/health.js';
import { assertConfig, config } from '../src/config.js';

test('run states map to board status', () => {
  const now = 10 * 3600000;
  const row = (last_state, hour) => ({ last_state, last_ns: String(BigInt(hour * 3600000) * 1000000n) });
  assert.equal(classify(row(null, 0), now, 120), 'IDLE');
  assert.equal(classify(row(2, 9), now, 120), 'FAIL');
  assert.equal(classify(row(5, 9), now, 120), 'PASS');
  assert.equal(classify(row(0, 9), now, 120), 'RUNNING');
  assert.equal(classify(row(0, 1), now, 120), 'STUCK');
});

test('the streak counts failures since the last success', () => {
  assert.deepEqual(recentTally([2, 2, 5, 2]), { ok: 1, n: 4, streak: 2 });
});

test('config needs a host on the Bridge domain', () => {
  Object.assign(config, { key: 'k', host: '' });
  assert.throws(assertConfig, /BRIDGE_HOST is not set/);
  for (const host of ['example.com', 'example.com/x.bridge.smartsheet.com', 'example.com#.bridge.smartsheet.com']) {
    config.host = host;
    assert.throws(assertConfig, /not allowlisted/);
  }
});
