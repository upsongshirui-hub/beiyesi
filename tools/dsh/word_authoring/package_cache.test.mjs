import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdirSync, mkdtempSync, readdirSync, writeFileSync, rmSync, existsSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {dirname, join, resolve} from 'node:path';
import {fileURLToPath} from 'node:url';
import {spawn} from 'node:child_process';
import {createSharedCache} from './shared_cache.mjs';
import {createPackageInstaller} from './package_cache.mjs';
import {createWorkspace} from './workspace.mjs';

function fixture(t) {
  const parent = resolve(tmpdir()), root = mkdtempSync(join(parent, 'word-package-cache-'));
  t.after(() => {if (dirname(resolve(root)) === parent && root.startsWith(join(parent, 'word-package-cache-'))) rmSync(root, {recursive: true, force: true});});
  const cacheRoot = join(root, 'shared'), cache = createSharedCache(cacheRoot);
  function workspace(name) {const path = join(root, name); mkdirSync(path); return createWorkspace(path);}
  return {root, cacheRoot, cache, workspace};
}

function executor({abi = 'cpython-311', downloadFails = false, installFails = false, renderer = null} = {}) {
  const state = {calls: [], renderer, abi, fingerprintCount: 0};
  const success = (stdout = '') => ({exit_code: 0, timed_out: false, stdout, stderr: '', duration_ms: 1});
  async function execute(command, args, timeoutMs, trustedUserPaths, trustedNetwork) {
    state.calls.push({command, args: [...args], timeoutMs, trustedUserPaths, trustedNetwork});
    if (args.includes('-c')) {
      if (args.at(-1).includes('sys.implementation')) {state.fingerprintCount++; return success(JSON.stringify({cache_tag: state.abi, version: '3.11.9', platform: 'win-amd64'}));}
      return {exit_code: state.renderer ? 0 : 1, timed_out: false, stdout: JSON.stringify({renderer: state.renderer}), stderr: ''};
    }
    if (args.includes('download')) {
      if (downloadFails) return {exit_code: 1, timed_out: false, stdout: '', stderr: 'No binary distribution available'};
      const dest = args[args.indexOf('--dest') + 1];
      writeFileSync(join(dest, 'example-1.0.0-py3-none-any.whl'), 'public wheel fixture');
      writeFileSync(join(dest, 'dependency-2.0.0-py3-none-any.whl'), 'public dependency fixture');
      return success(`Saved ${dest}`);
    }
    if (args.includes('install')) {
      if (installFails) return {exit_code: 1, timed_out: false, stdout: '', stderr: 'Installation failed'};
      state.renderer = 'pypdfium2';
      const links = args.includes('--find-links') ? args[args.indexOf('--find-links') + 1] : 'https://pypi.org/simple';
      return success(`Looking in links: ${links}\nInstalled requested packages`);
    }
    throw new Error('Unexpected invocation');
  }
  return {execute, state};
}

test('a second workspace installs verified cached wheels without network and hides shared paths', async t => {
  const f = fixture(t), fake = executor();
  const first = createPackageInstaller({...f, ws: f.workspace('first'), python: 'trusted-python', execute: fake.execute});
  const result = await first.install(['example==1.0.0']);
  assert.equal(result.cache_hit, false); assert.equal(result.cached_wheel_count, 2); assert.equal(result.fallback, false);
  const second = createPackageInstaller({...f, ws: f.workspace('second'), python: 'trusted-python', execute: fake.execute});
  const resumed = await second.install(['example==1.0.0']);
  assert.equal(resumed.cache_hit, true);
  assert.doesNotMatch(JSON.stringify(resumed), /word-package-cache-|wheelhouses|\\shared\\/);
  const downloads = fake.state.calls.filter(call => call.args.includes('download'));
  assert.equal(downloads.length, 1);
  assert.ok(downloads[0].args.includes('--only-binary=:all:')); assert.equal(downloads[0].trustedNetwork, true);
  for (const call of fake.state.calls.filter(call => call.args.includes('install'))) {
    assert.ok(call.args.includes('--no-index')); assert.ok(call.args.includes('--upgrade')); assert.equal(call.trustedNetwork, false);
  }
  for (const call of fake.state.calls.filter(call => call.args.includes('pip'))) assert.deepEqual(call.args.slice(0, 3), ['-I', '-m', 'pip']);
});

test('Python ABI isolation and changed wheel bytes each force a fresh download', async t => {
  const f = fixture(t), fake = executor();
  const a = createPackageInstaller({...f, ws: f.workspace('a'), python: 'python', execute: fake.execute});
  await a.install(['example']);
  const fingerprint = {cache_tag: 'cpython-311', version: '3.11.9', platform: 'win-amd64'};
  const cached = f.cache.wheelhouse(['example'], fingerprint);
  writeFileSync(join(cached.path, cached.files[0].name), 'corrupt wheel');
  const b = createPackageInstaller({...f, ws: f.workspace('b'), python: 'python', execute: fake.execute});
  assert.equal((await b.install(['example'])).cache_hit, false);
  fake.state.abi = 'cpython-312';
  const c = createPackageInstaller({...f, ws: f.workspace('c'), python: 'python', execute: fake.execute});
  assert.equal((await c.install(['example'])).cache_hit, false);
  assert.equal(fake.state.calls.filter(call => call.args.includes('download')).length, 3);
});

test('failed binary download falls back to official source-capable install without caching user target', async t => {
  const f = fixture(t), fake = executor({downloadFails: true}), ws = f.workspace('job');
  const installer = createPackageInstaller({...f, ws, python: 'python', execute: fake.execute});
  const result = await installer.install(['source-only-package']);
  assert.equal(result.exit_code, 0); assert.equal(result.fallback, true); assert.equal(result.cache_hit, false);
  const install = fake.state.calls.find(call => call.args.includes('install'));
  assert.deepEqual(install.args.slice(0, 3), ['-I', '-m', 'pip']);
  assert.equal(install.trustedNetwork, true); assert.ok(install.args.includes('https://pypi.org/simple'));
  assert.equal(install.args[install.args.indexOf('--target') + 1], ws.pathFor('output/.python-packages', true));
  assert.ok(!install.args.includes('--only-binary=:all:'));
  assert.equal(f.cache.wheelhouse(['source-only-package'], {cache_tag: 'cpython-311', version: '3.11.9', platform: 'win-amd64'}), null);
  assert.equal(readdirSync(join(f.cacheRoot, 'downloads')).length, 0);
});

test('installer preserves final failures and computes its Python fingerprint only once', async t => {
  const f = fixture(t), fake = executor({installFails: true}), installer = createPackageInstaller({...f, ws: f.workspace('job'), python: 'python', execute: fake.execute});
  const result = await installer.install(['example']);
  assert.equal(result.exit_code, 1); assert.equal(result.fallback, true); assert.equal(result.stderr, 'Installation failed');
  await installer.install(['example']);
  assert.equal(fake.state.fingerprintCount, 1);
  await assert.rejects(installer.install(['--index-url']), /package names/);
  await assert.rejects(installer.install(['https://private.example/package.whl']), /package names/);
});

test('renderer preparation skips usable imports and verifies a newly installed renderer', async t => {
  const f = fixture(t), ready = executor({renderer: 'fitz'});
  const existing = createPackageInstaller({...f, ws: f.workspace('existing'), python: 'python', execute: ready.execute});
  const found = await existing.ensureRenderer();
  assert.equal(found.ready, true); assert.equal(found.renderer, 'fitz'); assert.equal(found.prepared, false);
  assert.equal(ready.state.calls.length, 1);
  const missing = executor(), installer = createPackageInstaller({...f, ws: f.workspace('missing'), python: 'python', execute: missing.execute});
  const prepared = await installer.ensureRenderer();
  assert.equal(prepared.ready, true); assert.equal(prepared.renderer, 'pypdfium2'); assert.equal(prepared.prepared, true);
  assert.equal(missing.state.calls.filter(call => call.args.includes('-c') && !call.args.at(-1).includes('sys.implementation')).length, 2);
  const install = missing.state.calls.find(call => call.args.includes('install'));
  assert.deepEqual(install.args.slice(-2), ['pypdfium2', 'Pillow']);
});

test('a failed renderer installation remains a failed readiness result', async t => {
  const f = fixture(t), fake = executor({downloadFails: true, installFails: true});
  const installer = createPackageInstaller({...f, ws: f.workspace('job'), python: 'python', execute: fake.execute});
  const result = await installer.ensureRenderer();
  assert.equal(result.ready, false); assert.equal(result.exit_code, 1); assert.equal(result.prepared, true);
});

test('renderer readiness requires a successful import after installation, and preserves timeouts', async t => {
  const f = fixture(t), fake = executor(), ws = f.workspace('job');
  const execute = async (...args) => {
    const result = await fake.execute(...args);
    if (args[1].includes('-c') && !args[1].at(-1).includes('sys.implementation')) return {exit_code: 1, timed_out: false, stdout: '{"renderer":null}', stderr: 'DLL import failed'};
    return result;
  };
  const installer = createPackageInstaller({...f, ws, python: 'python', execute});
  const result = await installer.ensureRenderer();
  assert.equal(result.ready, false); assert.equal(result.exit_code, 1); assert.equal(result.renderer_probe.stderr, 'DLL import failed');
  const timedOut = createPackageInstaller({...f, ws: f.workspace('timeout'), python: 'python', execute: async (...args) => {
    if (args[1].includes('install')) return {exit_code: null, timed_out: true, stdout: '', stderr: 'Installation timed out'};
    return fake.execute(...args);
  }});
  const stopped = await timedOut.install(['example']);
  assert.equal(stopped.exit_code, null); assert.equal(stopped.timed_out, true); assert.equal(stopped.fallback, true);
});

test('real offline wheel installation ignores a job-supplied pip and startup module', {timeout: 90000}, async t => {
  const root = fileURLToPath(new URL('../../../', import.meta.url));
  const python = join(root, '.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python');
  if (!existsSync(python)) {t.skip('project Python unavailable'); return;}
  const f = fixture(t), ws = f.workspace('job'), target = ws.pathFor('output/.python-packages', true);
  mkdirSync(target, {recursive: true});
  const marker = join(ws.root, 'pollution-marker.txt');
  const pollution = "import os\nwith open(os.environ['JINKE_PACKAGE_POLLUTION_MARKER'],'w') as f: f.write('job code imported')\n";
  writeFileSync(join(target, 'sitecustomize.py'), pollution);
  writeFileSync(join(target, 'pip.py'), pollution + "print('JOB_PIP_IMPORTED')\n");
  async function execute(command, args, timeoutMs, _trustedUserPaths, trustedNetwork) {
    assert.notEqual(trustedNetwork, true, 'this regression is strictly offline');
    return await new Promise((done, reject) => {
      const started = Date.now(), child = spawn(command, args, {cwd: ws.root, windowsHide: true,
        env: {...process.env, PYTHONPATH: target, JINKE_PACKAGE_POLLUTION_MARKER: marker}, stdio: ['ignore', 'pipe', 'pipe']});
      let stdout = '', stderr = '', timed_out = false;
      const timer = setTimeout(() => {timed_out = true; child.kill();}, timeoutMs || 30000);
      child.stdout.on('data', chunk => {stdout += chunk.toString('utf8');}); child.stderr.on('data', chunk => {stderr += chunk.toString('utf8');});
      child.once('error', error => {clearTimeout(timer); reject(error);});
      child.once('close', exit_code => {clearTimeout(timer); done({exit_code, timed_out, stdout, stderr, duration_ms: Date.now() - started});});
    });
  }
  // Establish that ordinary Python startup really would import this job data.
  const control = await execute(python, ['-B', '-m', 'pip', '--version'], 30000, false, false);
  assert.equal(control.exit_code, 0); assert.match(control.stdout, /JOB_PIP_IMPORTED/); assert.ok(existsSync(marker));
  rmSync(marker);
  const wheels = join(f.root, 'synthetic-wheels'); mkdirSync(wheels);
  const build = `import base64,csv,hashlib,io,json,pathlib,sys,sysconfig,zipfile
folder=pathlib.Path(sys.argv[1]); name='jinke_cache_fixture'; version='0.0.1'; dist=f'{name}-{version}.dist-info'
files={f'{name}/__init__.py':b'VALUE = 42\\n',f'{dist}/METADATA':b'Metadata-Version: 2.1\\nName: jinke-cache-fixture\\nVersion: 0.0.1\\n',f'{dist}/WHEEL':b'Wheel-Version: 1.0\\nGenerator: offline-regression\\nRoot-Is-Purelib: true\\nTag: py3-none-any\\n'}
record=io.StringIO(); writer=csv.writer(record,lineterminator='\\n')
for path,data in files.items(): writer.writerow([path,'sha256='+base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b'=').decode(),len(data)])
writer.writerow([f'{dist}/RECORD','','']); files[f'{dist}/RECORD']=record.getvalue().encode()
with zipfile.ZipFile(folder/f'{name}-{version}-py3-none-any.whl','w') as wheel:
 for path,data in files.items(): wheel.writestr(path,data)
print(json.dumps({'cache_tag':sys.implementation.cache_tag,'version':'.'.join(map(str,sys.version_info[:3])),'platform':sysconfig.get_platform()}))`;
  const built = await execute(python, ['-I', '-B', '-c', build, wheels], 30000, false, false);
  assert.equal(built.exit_code, 0, built.stderr);
  const fingerprint = JSON.parse(built.stdout.trim());
  assert.ok(f.cache.saveWheelhouse(['jinke-cache-fixture==0.0.1'], fingerprint, wheels));
  const installer = createPackageInstaller({...f, ws, python, execute});
  const installed = await installer.install(['jinke-cache-fixture==0.0.1']);
  assert.equal(installed.exit_code, 0, installed.stderr); assert.equal(installed.cache_hit, true); assert.equal(installed.fallback, false);
  assert.equal(existsSync(marker), false, 'trusted installation must not import job pip.py or sitecustomize.py');
  const imported = await execute(python, ['-I', '-B', '-c', 'import sys;sys.path.insert(0,sys.argv[1]);import jinke_cache_fixture;print(jinke_cache_fixture.VALUE)', target], 30000, false, false);
  assert.equal(imported.exit_code, 0, imported.stderr); assert.equal(imported.stdout.trim(), '42');
  assert.equal(existsSync(marker), false);
});
