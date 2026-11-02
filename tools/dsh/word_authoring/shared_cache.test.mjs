import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtempSync, mkdirSync, readFileSync, readdirSync, writeFileSync, rmSync, rmdirSync, symlinkSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {dirname, join, resolve} from 'node:path';
import {createHash} from 'node:crypto';
import {Worker} from 'node:worker_threads';
import {createSharedCache} from './shared_cache.mjs';

const hash = value => createHash('sha256').update(value).digest('hex');
function fixture(t) {
  const parent = resolve(tmpdir()), root = mkdtempSync(join(parent, 'word-public-cache-'));
  t.after(() => {if (dirname(resolve(root)) === parent && root.startsWith(join(parent, 'word-public-cache-'))) rmSync(root, {recursive: true, force: true});});
  const cacheRoot = join(root, 'cache');
  return {root, cacheRoot, cache: createSharedCache(cacheRoot)};
}
function assetSource(root, name, value = 'public javascript') {
  const path = join(root, name); writeFileSync(path, value);
  return {path, sha256: hash(value), bytes: Buffer.byteLength(value), content_type: 'application/javascript', final_url: 'https://cdn.example.test/library/v1.2.3/library.js'};
}
function wheelSource(root, name = 'source-wheels') {
  const folder = join(root, name); mkdirSync(folder);
  writeFileSync(join(folder, 'example_package-1.2.3-py3-none-any.whl'), 'public package content');
  writeFileSync(join(folder, 'dependency-2.0.0-py3-none-any.whl'), 'public dependency content');
  return folder;
}
function editJson(path, modify) {const value = JSON.parse(readFileSync(path, 'utf8')); modify(value); writeFileSync(path, JSON.stringify(value));}
function assetMetadata(cacheRoot, url) {return join(cacheRoot, 'assets', hash(new URL(url).href), 'entry.json');}

test('asset snapshots validate hashes and expected integrity, and survive source removal', t => {
  const {root, cacheRoot, cache} = fixture(t), url = 'https://cdn.example.test/library/v1.2.3/library.js';
  const source = assetSource(root, 'library.js');
  const saved = cache.saveAsset(url, source);
  assert.equal(saved.sha256, source.sha256);
  writeFileSync(source.path, 'changed workspace file');
  assert.equal(readFileSync(cache.asset(url, source.sha256).path, 'utf8'), 'public javascript');
  assert.equal(cache.asset(url, source.sha256.toUpperCase()).sha256, source.sha256);
  assert.equal(cache.asset(url, '0'.repeat(64)), null);
  assert.equal(cache.asset(url, '../invalid'), null);
  editJson(assetMetadata(cacheRoot, url), value => {value.bytes += 1;});
  assert.equal(cache.asset(url), null);
});

test('non-pinned resource URLs expire after one day, while pinned releases remain reusable', t => {
  const {root, cacheRoot, cache} = fixture(t), source = assetSource(root, 'library.js');
  for (const url of ['https://cdn.example.test/latest/library.js', 'https://cdn.example.test/library@1.2/library.js', 'https://cdn.example.test/library@1.2.3/library.js']) {
    cache.saveAsset(url, source);
    editJson(assetMetadata(cacheRoot, url), value => {value.created_at = new Date(Date.now() - 2 * 86400000).toISOString();});
  }
  assert.equal(cache.asset('https://cdn.example.test/latest/library.js'), null);
  assert.equal(cache.asset('https://cdn.example.test/library@1.2/library.js'), null, 'partial semver is a mutable version range');
  assert.ok(cache.asset('https://cdn.example.test/library@1.2.3/library.js'));
  editJson(assetMetadata(cacheRoot, 'https://cdn.example.test/library@1.2.3/library.js'), value => {value.url = 'https://other.example.test/poisoned.js';});
  assert.equal(cache.asset('https://cdn.example.test/library@1.2.3/library.js'), null);
});

test('raw GitHub cache lifetime depends on its exact commit ref rather than later semver paths', t => {
  const {root, cacheRoot, cache} = fixture(t), source = assetSource(root, 'raw-library.js');
  const branch = 'https://raw.githubusercontent.com/pyodide/pyodide/main/vendor/v1.2.3/library.js';
  const tag = 'https://raw.githubusercontent.com/pyodide/pyodide/v1.2.3/library.js';
  const commit = `https://raw.githubusercontent.com/pyodide/pyodide/${'a'.repeat(40)}/vendor/v1.2.3/library.js`;
  const standardPinned = 'https://cdn.jsdelivr.net/pyodide/v0.27.7/full/pyodide.js';
  const npmPinned = 'https://cdn.jsdelivr.net/npm/mathjax@3.2.2/es5/tex-mml-chtml.js';
  for (const url of [branch, tag, commit, standardPinned, npmPinned]) {
    cache.saveAsset(url, {...source, final_url: url});
    assert.ok(cache.asset(url), 'all verified snapshots are initially fresh');
    editJson(assetMetadata(cacheRoot, url), value => {value.created_at = new Date(Date.now() - 2 * 86400000).toISOString();});
  }
  assert.equal(cache.asset(branch), null); assert.equal(cache.asset(tag), null);
  assert.ok(cache.asset(commit)); assert.ok(cache.asset(standardPinned)); assert.ok(cache.asset(npmPinned));
});

test('asset writes reject changed hashes and links without following them', t => {
  const {root, cache} = fixture(t), source = assetSource(root, 'library.js'), url = source.final_url;
  assert.throws(() => cache.saveAsset(url, {...source, sha256: '0'.repeat(64)}), /hash or size mismatch/);
  assert.equal(cache.asset(url), null);
  assert.throws(() => cache.saveAsset('file:///private', source), /public resource URL/);
  const linked = join(root, 'linked-library.js');
  try {symlinkSync(source.path, linked, 'file');} catch (error) {
    if (['EPERM', 'EACCES', 'ENOTSUP'].includes(error.code)) {t.diagnostic('File symlink creation unavailable; directory junction boundary is checked separately.'); return;}
    throw error;
  }
  assert.throws(() => cache.saveAsset(url, {...source, path: linked}), /links/);
});

test('cache root rejects linked directory parents, including Windows junctions', t => {
  const {root} = fixture(t), real = join(root, 'real'); mkdirSync(real);
  const linked = join(root, 'link');
  try {symlinkSync(real, linked, process.platform === 'win32' ? 'junction' : 'dir');} catch (error) {
    if (['EPERM', 'EACCES', 'ENOTSUP'].includes(error.code)) {t.skip('Directory links unavailable'); return;}
    throw error;
  }
  assert.throws(() => createSharedCache(join(linked, 'cache')), /links/);
});

test('wheelhouse keys normalize package order and names but separate Python fingerprints', t => {
  const {root, cache} = fixture(t), source = wheelSource(root);
  const saved = cache.saveWheelhouse(['Example_Package==1.2.3', 'dependency==2.0.0'], {abi: 'cp311', platform: 'win_amd64'}, source);
  assert.equal(saved.files.length, 2);
  const hit = cache.wheelhouse(['dependency==2.0.0', 'example-package==1.2.3'], {platform: 'win_amd64', abi: 'cp311'});
  assert.ok(hit);
  assert.equal(cache.wheelhouse(['dependency==2.0.0', 'example-package==1.2.3'], {abi: 'cp312', platform: 'win_amd64'}), null);
  writeFileSync(join(hit.path, hit.files[0].name), 'damaged cached wheel');
  assert.equal(cache.wheelhouse(['dependency==2.0.0', 'example-package==1.2.3'], {abi: 'cp311', platform: 'win_amd64'}), null);
});

test('wheelhouses reject unrelated files, nested directories, metadata traversal, and stale unpinned resolutions', t => {
  const {root, cacheRoot, cache} = fixture(t), source = wheelSource(root);
  writeFileSync(join(source, 'user-material.docx'), 'private data');
  assert.throws(() => cache.saveWheelhouse(['example'], 'cp311', source), /only regular wheel files/);
  rmSync(join(source, 'user-material.docx'));
  mkdirSync(join(source, 'nested'));
  assert.throws(() => cache.saveWheelhouse(['example'], 'cp311', source), /only regular wheel files/);
  rmdirSync(join(source, 'nested'));
  const saved = cache.saveWheelhouse(['example'], 'cp311', source);
  const manifest = join(dirname(saved.path), 'manifest.json');
  editJson(manifest, value => {value.created_at = new Date(Date.now() - 2 * 86400000).toISOString();});
  assert.equal(cache.wheelhouse(['example'], 'cp311'), null);
  editJson(manifest, value => {value.created_at = new Date().toISOString(); value.files[0].name = '../../private.whl';});
  assert.equal(cache.wheelhouse(['example'], 'cp311'), null);
  const keyFolder = join(cacheRoot, 'wheelhouses', readdirSync(join(cacheRoot, 'wheelhouses'))[0]);
  editJson(join(keyFolder, 'entry.json'), value => {value.snapshot = '..';});
  assert.equal(cache.wheelhouse(['example'], 'cp311'), null);
});

test('independent concurrent publishers leave complete integrity-checked cache snapshots', async t => {
  const {root, cacheRoot, cache} = fixture(t), source = assetSource(root, 'library.js'), wheels = wheelSource(root), url = source.final_url;
  const moduleUrl = new URL('./shared_cache.mjs', import.meta.url).href;
  await Promise.all(Array.from({length: 4}, () => new Promise((done, reject) => {
    const worker = new Worker(`const {parentPort,workerData}=require('node:worker_threads');
      import(workerData.moduleUrl).then(({createSharedCache})=>{
        const cache=createSharedCache(workerData.cacheRoot);
        for(let i=0;i<3;i++) {cache.saveAsset(workerData.url,workerData.source);cache.saveWheelhouse(['example==1.2.3'],'cp311',workerData.wheels);}
        parentPort.postMessage('ok');
      }).catch(error=>{throw error;});`, {eval: true, workerData: {moduleUrl, cacheRoot, source, wheels, url}});
    worker.once('error', reject); worker.once('exit', code => code === 0 ? done() : reject(new Error(`Worker exited ${code}`)));
  })));
  assert.equal(cache.asset(url, source.sha256).sha256, source.sha256);
  assert.equal(cache.wheelhouse(['example==1.2.3'], 'cp311').files.length, 2);
});
