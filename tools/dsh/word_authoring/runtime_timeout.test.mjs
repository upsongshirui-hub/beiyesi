/** Exercise the real bridge watchdog against a stalled local RPC subprocess. */
import test from 'node:test';
import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {existsSync, mkdirSync, mkdtempSync, readFileSync, writeFileSync} from 'node:fs';
import {dirname, join, resolve} from 'node:path';
import {fileURLToPath} from 'node:url';
import {cleanEnvironment} from './workspace.mjs';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '../../..');
const testRoot = join(ROOT, 'backend/data/word-tool-tests');

async function terminateTree(pid) {
  if (!Number.isInteger(pid) || pid < 1) return;
  if (process.platform === 'win32') {
    await new Promise(done => {
      const killer = spawn('taskkill', ['/PID', String(pid), '/T', '/F'], {windowsHide: true, stdio: 'ignore'});
      killer.once('error', done);
      killer.once('exit', done);
    });
  } else {
    try {process.kill(-pid, 'SIGKILL');} catch {try {process.kill(pid, 'SIGKILL');} catch {}}
  }
}

test('idle watchdog interrupts a pending session/prompt and terminates its subprocess', {timeout: 45000}, async t => {
  mkdirSync(testRoot, {recursive: true});
  const folder = mkdtempSync(join(testRoot, 'runtime-timeout-中文-'));
  const workspace = join(folder, 'workspace');
  const config = join(folder, 'config');
  const pidPath = join(folder, 'stalled-runtime.pid');
  const promptPath = join(folder, 'prompt-received.json');
  for (const path of [config, join(workspace, 'input')]) mkdirSync(path, {recursive: true});
  writeFileSync(join(config, 'settings.yaml'), JSON.stringify({'llm-deepseek': {apiKeyEnv: 'WORD_TIMEOUT_TEST_KEY'}}));
  writeFileSync(join(config, '.credentials.yaml'), '{}');
  writeFileSync(join(workspace, 'input/source.docx'), 'Local timeout protocol fixture; never sent to a model');
  writeFileSync(join(workspace, 'input/rules_v12.md'), 'Local timeout protocol fixture only.');
  const fakeBin = join(folder, 'stalled_runtime.mjs');
  writeFileSync(fakeBin, `import {writeFileSync} from 'node:fs';
import {createInterface} from 'node:readline';
writeFileSync(process.env.WORD_TIMEOUT_TEST_PID, String(process.pid));
setInterval(() => {}, 1000); // Keep running even when the bridge closes stdin.
createInterface({input: process.stdin}).on('line', line => {
  const frame = JSON.parse(line);
  if (frame.method === 'initialize') {
    process.stdout.write(JSON.stringify({jsonrpc: '2.0', id: frame.id,
      result: {serverInfo: {name: 'local-stalled-fixture', version: '1'}}}) + '\\n');
  }
  if (frame.method === 'session/prompt') {
    writeFileSync(process.env.WORD_TIMEOUT_TEST_PROMPT, JSON.stringify({received: true}));
    // Deliberately never acknowledge: an idle timeout must interrupt send(),
    // rather than waiting for the much longer RPC/hard deadline.
  }
});
`);
  const child = spawn(process.execPath, [join(ROOT, 'tools/dsh/word_runtime.mjs')], {
    cwd: ROOT, windowsHide: true,
    env: cleanEnvironment({JINKE_DSH_CONFIG_HOME: config, JINKE_DSH_JOBS_DIR: join(folder, 'jobs'),
      JINKE_DSH_BIN: fakeBin, JINKE_DSH_PROVIDER: 'deepseek-official', JINKE_DSH_MODEL: 'deepseek-flash',
      WORD_TIMEOUT_TEST_KEY: 'local-timeout-fixture-only', WORD_TIMEOUT_TEST_PID: pidPath,
      WORD_TIMEOUT_TEST_PROMPT: promptPath}),
  });
  let stdout = '', stderr = '', forced = false;
  child.stdout.on('data', chunk => {stdout += chunk;});
  child.stderr.on('data', chunk => {stderr += chunk;});
  const started = Date.now();
  const guard = setTimeout(() => {forced = true; void terminateTree(child.pid);}, 40000);
  t.after(async () => {
    clearTimeout(guard);
    if (child.exitCode === null && child.signalCode === null) await terminateTree(child.pid);
    if (existsSync(pidPath)) await terminateTree(Number(readFileSync(pidPath, 'utf8')));
  });
  const exited = new Promise((done, reject) => {
    child.once('error', reject);
    child.once('close', (code, signal) => done({code, signal}));
  });
  child.stdin.end(JSON.stringify({workspace, stage: 'making', timeout_ms: 60000, idle_timeout_ms: 30000}));
  const exit = await exited;
  clearTimeout(guard);
  const elapsed = Date.now() - started;
  assert.equal(forced, false, `Bridge required forced cleanup after ${elapsed}ms: ${stderr}`);
  assert.ok(elapsed >= 29000 && elapsed < 39000, `Expected the 30s idle deadline, observed ${elapsed}ms`);
  assert.equal(exit.code, 2, stdout + stderr);
  assert.equal(exit.signal, null);
  assert.deepEqual(JSON.parse(readFileSync(promptPath, 'utf8')), {received: true});
  const result = JSON.parse(stdout);
  assert.equal(result.error?.code, 'DSH_IDLE_TIMEOUT', stdout + stderr);
  assert.equal(result.result, undefined);
  const runtimePid = Number(readFileSync(pidPath, 'utf8'));
  assert.throws(() => process.kill(runtimePid, 0), error => error.code === 'ESRCH', 'The stalled DSH subprocess must be gone');
  const activity = JSON.parse(readFileSync(join(workspace, 'runtime-status.json'), 'utf8'));
  assert.equal(activity.network_verified, false);
  assert.equal(activity.model_response_count, 0);
  assert.equal(activity.action, 'stopped');
  assert.doesNotMatch(stdout, /local-timeout-fixture-only/);
});
