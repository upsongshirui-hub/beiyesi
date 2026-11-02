/** Real MCP cache-hit contract using synthetic public bytes; no resource network requests. */
import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtempSync, mkdirSync, writeFileSync, readFileSync, existsSync, rmSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join, resolve, dirname} from 'node:path';
import {fileURLToPath} from 'node:url';
import {createHash} from 'node:crypto';
import {Client} from '@modelcontextprotocol/sdk/client/index.js';
import {StdioClientTransport} from '@modelcontextprotocol/sdk/client/stdio.js';
import {createSharedCache} from './shared_cache.mjs';
import {cleanEnvironment} from './workspace.mjs';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '../../..');
const digest = value => createHash('sha256').update(value).digest('hex');
const officialUrl = 'https://cdn.jsdelivr.net/npm/word-authoring-cache-fixture@1.2.3/fixture.js';
const payload = Buffer.from('/* Synthetic public cache fixture. Never downloaded or executed. */\n');

async function fixture(t) {
  const parent = resolve(tmpdir()), folder = mkdtempSync(join(parent, 'word-mcp-asset-cache-'));
  const cacheRoot = join(folder, 'shared'), cache = createSharedCache(cacheRoot);
  const workspace = join(folder, 'workspace');
  for (const directory of ['input', 'output/site/assets', 'evidence']) mkdirSync(join(workspace, directory), {recursive: true});
  writeFileSync(join(workspace, 'input/context.json'), JSON.stringify({selected_blocks: []}));
  const source = join(folder, 'public-fixture.js'); writeFileSync(source, payload);
  function seed(url, finalUrl = url) {
    return cache.saveAsset(url, {path: source, bytes: payload.length, sha256: digest(payload), content_type: 'application/javascript', final_url: finalUrl});
  }
  seed(officialUrl);
  const transport = new StdioClientTransport({command: process.execPath, args: [join(ROOT, 'tools/dsh/word_server_efficient.mjs')], cwd: ROOT,
    env: cleanEnvironment({JINKE_WORD_WORKSPACE: workspace, JINKE_WORD_CACHE_DIR: cacheRoot,
      JINKE_WORD_STAGE: 'making', JINKE_WORD_RUN_ID: 'asset-cache-test', JINKE_WORD_RESULT: join(workspace, 'result.json'),
      // Any accidental cache miss cannot reach a public resource through this fixture.
      HTTP_PROXY: 'http://127.0.0.1:9', HTTPS_PROXY: 'http://127.0.0.1:9', NO_PROXY: '',
      http_proxy: 'http://127.0.0.1:9', https_proxy: 'http://127.0.0.1:9', no_proxy: ''})});
  const client = new Client({name: 'asset-cache-tests', version: '1.0.0'});
  await client.connect(transport);
  t.after(async () => {
    await client.close();
    if (dirname(resolve(folder)) === parent && folder.startsWith(join(parent, 'word-mcp-asset-cache-'))) rmSync(folder, {recursive: true, force: true});
  });
  return {workspace, folder, cache, seed,
    raw: args => client.callTool({name: 'fetch_asset', arguments: args}, undefined, {timeout: 10000}),
    ledger: () => readFileSync(join(workspace, 'evidence/asset-cache-test/tools.jsonl'), 'utf8').trim().split('\n').map(JSON.parse)};
}

test('real MCP fetch_asset copies an integrity-checked cache hit and records matching file evidence', {timeout: 30000}, async t => {
  const f = await fixture(t), path = 'output/site/assets/fixture.js';
  const raw = await f.raw({url: officialUrl, path, sha256: digest(payload).toUpperCase()});
  assert.equal(raw.isError, undefined, raw.content?.[0]?.text);
  const result = raw.structuredContent || JSON.parse(raw.content[0].text);
  assert.equal(result.cache_hit, true); assert.equal(result.path, path); assert.equal(result.bytes, payload.length);
  assert.equal(result.sha256, digest(payload)); assert.equal(result.final_url, officialUrl);
  const actual = readFileSync(join(f.workspace, path));
  assert.deepEqual(actual, payload); assert.equal(digest(actual), result.sha256);
  const evidence = JSON.parse(readFileSync(join(f.workspace, result.evidence_path), 'utf8'));
  for (const key of ['path', 'url', 'final_url', 'sha256', 'bytes', 'cache_hit', 'content_type']) assert.deepEqual(evidence[key], result[key]);
  assert.ok(Number.isFinite(Date.parse(evidence.at)));
  assert.ok(f.ledger().some(row => row.tool === 'fetch_asset' && row.ok && row.evidence_path === result.evidence_path));
  assert.ok(!JSON.stringify(result).includes(f.folder), 'Shared cache paths are not returned through MCP');
  writeFileSync(join(f.workspace, path), 'workspace-only revision');
  assert.equal(f.cache.asset(officialUrl).sha256, digest(payload), 'Output files are independent copies of immutable cached bytes');
  const again = await f.raw({url: officialUrl, path: 'output/site/assets/second-copy.js'});
  assert.equal(again.isError, undefined, again.content?.[0]?.text);
  const second = again.structuredContent || JSON.parse(again.content[0].text);
  assert.equal(second.cache_hit, true);
  assert.deepEqual(readFileSync(join(f.workspace, second.path)), payload);
  assert.equal(f.cache.asset(officialUrl, '0'.repeat(64)), null, 'Wrong expected integrity is a cache miss; do not attempt a network test');
});

test('real MCP rejects disallowed cached URLs and cached redirect targets before any resource access', {timeout: 30000}, async t => {
  const f = await fixture(t);
  const blocked = [
    ['https://not-allowlisted.example.invalid/library@1.2.3/fixture.js', /官方HTTPS源/],
    ['https://raw.githubusercontent.com/not-pyodide/repository/main/fixture.js', /Pyodide官方资料/],
  ];
  for (const [index, [url, expected]] of blocked.entries()) {
    f.seed(url);
    assert.ok(f.cache.asset(url), 'Deliberately seed the shared store to prove the tool still checks its URL boundary');
    const path = `output/site/assets/blocked-${index}.js`, raw = await f.raw({url, path});
    assert.equal(raw.isError, true); assert.match(raw.content[0].text, expected);
    assert.equal(existsSync(join(f.workspace, path)), false);
    assert.equal(f.ledger().at(-1).ok, false);
  }
  f.seed(officialUrl, 'https://not-allowlisted.example.invalid/redirect.js');
  const redirected = await f.raw({url: officialUrl, path: 'output/site/assets/blocked-redirect.js'});
  assert.equal(redirected.isError, true); assert.match(redirected.content[0].text, /官方HTTPS源/);
  assert.equal(existsSync(join(f.workspace, 'output/site/assets/blocked-redirect.js')), false);
});
