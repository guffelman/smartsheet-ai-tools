import { test } from 'node:test';
import assert from 'node:assert/strict';
import { existsSync, readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';
import { compile, decompile, buildIndex } from '../src/format.js';

const CORPUS = 'data/corpus';
const corpus = existsSync(CORPUS)
  ? readdirSync(CORPUS).filter(f => f.endsWith('.json')).flatMap(f => JSON.parse(readFileSync(join(CORPUS, f), 'utf8')).data)
  : [];

test('every workflow in the local corpus round-trips exactly', { skip: !corpus.length && 'no data/corpus' }, () => {
  const index = buildIndex(corpus);
  const failures = [];
  for (const w of corpus) {
    const doc = decompile(w, index);
    const back = compile(doc, index, w.workspace);
    try {
      assert.deepEqual(back, { startState: w.startState, transits: w.transits });
    } catch {
      failures.push(`${w.workspace}/${w.intent}`);
    }
  }
  assert.deepEqual(failures.slice(0, 10), [], `${failures.length} of ${corpus.length} failed`);
});

test('the compact form covers nearly every state without raw fallbacks', { skip: !corpus.length && 'no data/corpus' }, () => {
  const index = buildIndex(corpus);
  let states = 0;
  let raw = 0;
  for (const w of corpus) {
    for (const s of Object.values(decompile(w, index).states)) {
      states += 1;
      if (s.raw) raw += 1;
    }
  }
  assert.ok(raw / states < 0.02, `${raw} of ${states} states fell back to raw`);
});

test('a junction compiles to Bridge start, main and path states', () => {
  const doc = {
    workflow: 'Demo',
    start: 'GetRow',
    states: {
      GetRow: {
        run: [{ get_row: { sheet: '{{runtime.sheetID}}', rowID: '{{runtime.event.id}}' } }],
        next: 'HasPart'
      },
      HasPart: {
        junction: { logictree_isempty: { entity: '{{states.GetRow.smartsheet.get_row.row.cells.Part.value}}' } },
        paths: { success: 'Missing', failure: 'Done' }
      },
      Missing: {},
      Done: {}
    }
  };
  const out = compile(doc, buildIndex([]), 'WS');
  assert.deepEqual(Object.keys(out.transits).sort(),
    ['Done', 'GetRow', 'HasPart$failure', 'HasPart$main', 'HasPart$start', 'HasPart$success', 'Missing'].sort());
  assert.deepEqual(out.transits.GetRow.nextState, ['HasPart$start']);
  assert.deepEqual(out.transits['HasPart$start'].nextState, ['HasPart$main']);
  assert.deepEqual(out.transits['HasPart$main'].nextState, ['HasPart$success', 'HasPart$failure']);
  assert.deepEqual(out.transits['HasPart$success'].nextState, ['Missing']);
  for (const part of ['start', 'main', 'success', 'failure']) {
    const state = out.transits['HasPart$' + part];
    assert.equal(state.groupName, 'HasPart', part + ' groupName');
    assert.equal(state.required, part !== 'start', part + ' required');
  }
  const mod = out.transits['HasPart$start'].runModules[0];
  assert.equal(mod.groupName, 'HasPart');
  assert.equal(mod.moduleID, 'logictree_isempty');
  assert.deepEqual(mod.moduleData.entity, {
    value: '{{states.GetRow.smartsheet.get_row.row.cells.Part.value}}', type: 'DERIVED', isArray: false
  });
  assert.deepEqual(out.transits.GetRow.runModules[0].moduleData.sheet, { value: '{{runtime.sheetID}}', type: 'DERIVED', isArray: false });
});

test('a child workflow is referenced by name and compiles to its id in that workspace', () => {
  const index = buildIndex([{ objectUUID: 'C-1', intent: 'Child_Post', workspace: 'WS' }]);
  const out = compile({ workflow: 'P', start: 'Go', states: { Go: { child: 'Child_Post', input: { RowID: '{{x}}' } } } }, index, 'WS');
  assert.equal(out.transits.Go.childConversation, 'C-1');
  assert.deepEqual(out.transits.Go.childInput, { RowID: '{{x}}' });
});

test('an unknown module field without an explicit type is refused', () => {
  const doc = { workflow: 'P', start: 'A', states: { A: { run: [{ get_row: { notAField: 'x' } }] } } };
  assert.throws(() => compile(doc, buildIndex([]), 'WS'), /get_row\.notAField.*\$t/);
});
