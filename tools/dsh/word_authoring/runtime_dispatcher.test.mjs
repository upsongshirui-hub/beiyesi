/** Spawn the real dispatcher against isolated stub runtimes, never DSH or Word. */
import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtempSync, mkdirSync, writeFileSync, copyFileSync} from 'node:fs';
import {join} from 'node:path';
import {tmpdir} from 'node:os';
import {fileURLToPath} from 'node:url';
import {spawnSync} from 'node:child_process';

const OLD_JOB = 'wa_' + 'a'.repeat(32), NEW_JOB = 'wa_' + 'b'.repeat(32);
const stages = ['making', 'reviewing', 'revising', 'rechecking'];

function fixture(routing = {version: 1, enabled: true, legacy_jobs: [OLD_JOB]}) {
  const folder = mkdtempSync(join(tmpdir(), 'word-runtime-routing-'));
  const authoring = join(folder, 'word_authoring');
  mkdirSync(authoring);
  for (const name of ['runtime_dispatcher.mjs', 'runtime_router.mjs']) copyFileSync(fileURLToPath(new URL('./' + name, import.meta.url)), join(authoring, name));
  const dispatcher = join(authoring, 'runtime_dispatcher.mjs');
  if (routing !== null) writeFileSync(join(authoring, 'runtime-routing.json'), typeof routing === 'string' ? routing : JSON.stringify(routing));
  for (const [runtime, name] of [['legacy', 'word_runtime_legacy_20261021.mjs'], ['efficient', 'word_runtime_efficient.mjs']]) {
    writeFileSync(join(folder, name), `const request=globalThis[Symbol.for('jinke.word.runtime.request')];
if(!request)throw Error('request not passed to runtime');
process.stdout.write(JSON.stringify({runtime:${JSON.stringify(runtime)},request}));`);
  }
  function workspace(id, job = {job_id: id}) {
    const path = join(folder, id); mkdirSync(path);
    if (job !== null) writeFileSync(join(path, 'job.json'), typeof job === 'string' ? job : JSON.stringify(job));
    return path;
  }
  function run(request) {
    const result = spawnSync(process.execPath, [dispatcher], {input: typeof request === 'string' ? request : JSON.stringify(request), encoding: 'utf8', windowsHide: true, timeout: 10000});
    assert.equal(result.error, undefined, String(result.error));
    assert.equal(result.stderr, '');
    return {status: result.status, output: JSON.parse(result.stdout)};
  }
  return {folder, workspace, run};
}

test('existing jobs use legacy for all four phases and new jobs use efficient with full request intact', () => {
  const f = fixture(), old = f.workspace(OLD_JOB), fresh = f.workspace(NEW_JOB);
  for (const stage of stages) {
    for (const [workspace, expected] of [[old, 'legacy'], [fresh, 'efficient']]) {
      const request = {workspace, stage, context: {selected_blocks: ['synthetic 中文']}, revision_request: 'keep this unchanged', timeout_ms: 7200000};
      const actual = f.run(request);
      assert.equal(actual.status, 0);
      assert.equal(actual.output.runtime, expected);
      assert.deepEqual(actual.output.request, request);
    }
  }
});

test('missing or corrupt routing safely falls back to legacy', () => {
  for (const routing of [null, '{malformed', {}, {version: 1, enabled: false, legacy_jobs: []}, {version: 1, enabled: true, legacy_jobs: 'invalid'}]) {
    const f = fixture(routing), workspace = f.workspace(NEW_JOB);
    const actual = f.run({workspace, stage: 'making'});
    assert.equal(actual.status, 0); assert.equal(actual.output.runtime, 'legacy');
  }
});

test('missing, corrupt or mismatched job identity never switches to efficient runtime', () => {
  for (const job of [null, '{bad', {}, {job_id: OLD_JOB}, {job_id: 'not-a-job'}]) {
    const f = fixture(), workspace = f.workspace(NEW_JOB, job);
    const actual = f.run({workspace, stage: 'reviewing'});
    assert.equal(actual.status, 0); assert.equal(actual.output.runtime, 'legacy');
  }
});

test('invalid stdin returns a structured error with exit code 2 and no request or configuration disclosure', () => {
  const f = fixture();
  for (const request of ['', '{bad-json-secret-value', 'null', '[]', '{}', {workspace: '../relative', stage: 'making'}, {workspace: f.folder, stage: 'unknown', api_key: 'secret-configuration-must-never-appear'}]) {
    const actual = f.run(request);
    assert.equal(actual.status, 2);
    assert.equal(actual.output.error.code, 'WORD_REQUEST_INVALID');
    assert.deepEqual(actual.output.error.diagnostics, []);
    assert.doesNotMatch(JSON.stringify(actual.output), /secret|api_key|configuration/);
    assert.equal(actual.output.runtime, undefined);
  }
});
