import { test } from 'node:test';
import assert from 'node:assert/strict';
import { buildIndex } from '../src/format.js';
import { validate } from '../src/validate.js';

const index = buildIndex([{ objectUUID: 'C-1', intent: 'Child_Post', workspace: 'WS' }]);
const codes = r => r.map(x => `${x.level}:${x.code}:${x.state ?? ''}`).sort();

const good = () => ({
  workflow: 'Demo',
  start: 'GetRow',
  states: {
    GetRow: { run: [{ get_row: { sheet: 111, rowID: '{{runtime.event.id}}' } }], next: 'HasPart' },
    HasPart: {
      junction: { logictree_isempty: { entity: '{{states.GetRow.smartsheet.get_row.row.cells.Part.value}}' } },
      paths: { success: 'Post', failure: null }
    },
    Post: { child: 'Child_Post', input: { Row: '{{states.GetRow.smartsheet.get_row.row}}' } }
  }
});

test('a well-formed workflow has no findings', () => {
  assert.deepEqual(validate(good(), index, 'WS'), []);
});

test('missing start, dangling next and junction path targets are errors', () => {
  const d = good();
  d.start = 'Nope';
  d.states.GetRow.next = 'Gone';
  d.states.HasPart.paths.failure = 'AlsoGone';
  assert.deepEqual(codes(validate(d, index, 'WS')), [
    'error:missing-state:AlsoGone', 'error:missing-state:Gone', 'error:missing-start:',
    'warning:unreachable:GetRow', 'warning:unreachable:HasPart', 'warning:unreachable:Post'
  ].sort());
});

test('a reference to a state that does not run that module is an error', () => {
  const d = good();
  d.states.Post.input.Row = '{{states.GetRow.smartsheet.add_row.row}}';
  d.states.HasPart.junction.logictree_isempty.entity = '{{states.Missing.smartsheet.get_row.row}}';
  assert.deepEqual(codes(validate(d, index, 'WS')), ['error:bad-reference:HasPart', 'error:bad-reference:Post']);
});

test('an unknown child workflow is an error', () => {
  const d = good();
  d.states.Post.child = 'Child_Missing';
  assert.deepEqual(codes(validate(d, index, 'WS')), ['error:missing-child:Post']);
});

test('in sandbox mode, sheets outside the allowlist and redacted values are errors', () => {
  const d = good();
  d.states.Post.input.Token = '<redacted>';
  const r = validate(d, index, 'WS', { sandboxSheets: ['222'] });
  assert.deepEqual(codes(r), ['error:redacted-value:Post', 'error:sheet-not-allowed:GetRow']);
  assert.deepEqual(validate(good(), index, 'WS', { sandboxSheets: ['111'] }), []);
});
