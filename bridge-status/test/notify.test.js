import { test } from 'node:test';
import assert from 'node:assert/strict';
import { renderFailureEmail } from '../src/notify/index.js';

test('workflow text is escaped in the failure email', () => {
  const x = '<img src="x">';
  const { html } = renderFailureEmail([{ url: 'https://h/?a=1&b=2', intent: x, space: x, failingStep: x, failingModule: x, errorMessage: x, lastRunMs: 0, lastOkMs: null }], 'UTC');
  assert.ok(!html.includes('<img'));
  assert.ok(html.includes('https://h/?a=1&amp;b=2'));
});
