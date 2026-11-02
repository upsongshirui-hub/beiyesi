import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtempSync, mkdirSync, writeFileSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {selectRuntime} from './runtime_router.mjs';

test('existing jobs remain on their original runtime through every later stage', () => {
  const folder = mkdtempSync(join(tmpdir(), 'word-runtime-routing-'));
  const oldId = 'wa_' + 'a'.repeat(32), newId = 'wa_' + 'b'.repeat(32);
  for (const id of [oldId, newId]) {mkdirSync(join(folder, id)); writeFileSync(join(folder, id, 'job.json'), JSON.stringify({job_id: id}));}
  const routing = {version: 1, enabled: true, legacy_jobs: [oldId]};
  for (const stage of ['making', 'reviewing', 'revising', 'rechecking']) {
    assert.equal(selectRuntime({workspace: join(folder, oldId), stage}, routing), 'legacy');
    assert.equal(selectRuntime({workspace: join(folder, newId), stage}, routing), 'efficient');
  }
  assert.equal(selectRuntime({workspace: folder}, routing), 'legacy');
  assert.equal(selectRuntime({workspace: join(folder, newId)}, {}), 'legacy');
});
