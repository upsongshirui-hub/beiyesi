/** Local MCP integration only: no model, network, Word, or browser process. */
import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtempSync, mkdirSync, writeFileSync, readFileSync, existsSync} from 'node:fs';
import {join, dirname, resolve} from 'node:path';
import {fileURLToPath} from 'node:url';
import {createHash} from 'node:crypto';
import {Client} from '@modelcontextprotocol/sdk/client/index.js';
import {StdioClientTransport} from '@modelcontextprotocol/sdk/client/stdio.js';
import {cleanEnvironment} from './workspace.mjs';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '../../..');
const testRoot = join(ROOT, 'backend/data/word-tool-tests');
mkdirSync(testRoot, {recursive: true});
const digest = value => createHash('sha256').update(value).digest('hex');

async function localServer(files, run) {
  const workspace = mkdtempSync(join(testRoot, 'work-plan-'));
  mkdirSync(join(workspace, 'output'));
  mkdirSync(join(workspace, 'input'));
  writeFileSync(join(workspace, 'input/source.docx'), 'Immutable synthetic source fixture');
  for (const [relative, content] of Object.entries(files)) {
    mkdirSync(dirname(join(workspace, relative)), {recursive: true});
    writeFileSync(join(workspace, relative), content);
  }
  const client = new Client({name: 'local-work-plan-test', version: '1.0.0'});
  const transport = new StdioClientTransport({command: process.execPath,
    args: [join(ROOT, 'tools/dsh/word_server.mjs')], cwd: ROOT,
    env: cleanEnvironment({JINKE_WORD_WORKSPACE: workspace, JINKE_WORD_STAGE: 'making',
      JINKE_WORD_RESULT: join(workspace, 'result.json'), JINKE_WORD_RUN_ID: 'work-plan-test'})});
  try {
    await client.connect(transport);
    await run({workspace, client,
      call: (name, args) => client.callTool({name, arguments: args}),
      read: relative => JSON.parse(readFileSync(join(workspace, relative), 'utf8')),
      ledger: () => readFileSync(join(workspace, 'evidence/work-plan-test/tools.jsonl'), 'utf8')
        .trim().split('\n').filter(Boolean).map(line => JSON.parse(line))});
  } finally {await client.close();}
}

test('startup records the exact hashes of resumed products and excludes private analysis and dependencies', async () => {
  const products = {'output/Word/lesson.docx': 'Synthetic generated Word bytes',
    'output/site/index.html': '<!doctype html><html><body>Existing site</body></html>',
    'output/labs/example.py': 'print(42)\n'};
  await localServer({...products, 'output/analysis/private.docx': 'private extracted source',
    'output/analysis/lab.py': 'private analysis', 'output/.python-packages/private.docx': 'dependency',
    'output/labs/empty.py': '', 'output/README.md': 'not a product checkpoint'}, ({read, ledger}) => {
    const registrations = ledger().filter(row => row.tool === 'record_outputs' && row.ok);
    assert.equal(registrations.length, 1);
    const record = read(registrations[0].evidence_path);
    assert.equal(record.tool, 'record_outputs');
    assert.deepEqual(record.files.map(row => row.path).sort(), Object.keys(products).sort());
    for (const row of record.files) {
      assert.equal(row.sha256, digest(products[row.path]));
      assert.equal(row.bytes, Buffer.byteLength(products[row.path]));
    }
  });
});

test('set_work_plan rejects escaping paths, mismatched units, duplicate IDs and incomplete audit tasks', async () => {
  await localServer({}, async ({workspace, call}) => {
    const badPlans = [
      [{id: 'escape', group: 'lesson', unit: 'lesson_created', path: '../outside.docx'}],
      [{id: 'absolute', group: 'lesson', unit: 'lesson_created', path: 'C:/outside.docx'}],
      [{id: 'source', group: 'source', unit: 'source_extract', path: 'input/other.docx'}],
      [{id: 'readonly', group: 'lesson', unit: 'lesson_created', path: 'input/source.docx'}],
      [{id: 'traversal', group: 'site', unit: 'site_created', path: 'output/site/../../input/source.docx'}],
      [{id: 'sibling', group: 'site', unit: 'site_created', path: 'output/site/../other/index.html'}],
      [{id: 'backslash', group: 'site', unit: 'site_created', path: 'output/site/..\\..\\input/source.docx'}],
      [{id: 'lab', group: 'labs', unit: 'lab_created', path: 'output/scripts/generator.py'}],
      [{id: 'unit', group: 'site', unit: 'lab_runtime', path: 'output/site/index.html'}],
      [{id: 'duplicate', group: 'source', unit: 'source_extract'},
        {id: 'duplicate', group: 'source', unit: 'source_extract'}],
      [{id: 'review', group: 'review', unit: 'review_check'}],
    ];
    for (const tasks of badPlans) {
      const result = await call('set_work_plan', {tasks});
      assert.equal(result.isError, true, JSON.stringify(tasks));
      assert.equal(existsSync(join(workspace, 'work-plan.json')), false);
    }
    assert.equal(readFileSync(join(workspace, 'input/source.docx'), 'utf8'), 'Immutable synthetic source fixture');
    assert.equal(existsSync(join(workspace, 'outside.docx')), false);
  });
});

test('work-plan denominator is immutable and write_text records actual UTF-8 bytes and current hashes', async () => {
  await localServer({}, async ({workspace, call, read, ledger}) => {
    const tasks = [
      {id: 'source', group: 'source', unit: 'source_extract', path: 'input/source.docx'},
      {id: 'lesson', group: 'lesson', unit: 'lesson_created', path: 'output/lesson.docx'},
      {id: 'site', group: 'site', unit: 'site_created', path: 'output/site/index.html'},
      {id: 'lab', group: 'labs', unit: 'lab_runtime', path: 'output/labs/example.py'},
      {id: 'review', group: 'review', unit: 'review_check', check_id: 'web_runtime'},
    ];
    const first = await call('set_work_plan', {tasks});
    assert.equal(first.isError, undefined, first.content?.[0]?.text);
    const original = readFileSync(join(workspace, 'work-plan.json'), 'utf8');
    const second = await call('set_work_plan', {tasks: [tasks[0]]});
    assert.equal(second.structuredContent.reused, true);
    assert.deepEqual(second.structuredContent.plan.tasks, tasks);
    assert.equal(readFileSync(join(workspace, 'work-plan.json'), 'utf8'), original);

    const path = 'output/site/index.html';
    const prefix = '<!doctype html><html><body>中文教学';
    const suffix = '资源</body></html>';
    const writes = [];
    for (const [content, append, expected] of [[prefix, false, prefix], [suffix, true, prefix + suffix]]) {
      const response = await call('write_text', {path, content, append});
      assert.equal(response.isError, undefined, response.content?.[0]?.text);
      const value = response.structuredContent;
      const persisted = read(value.evidence_path);
      assert.equal(persisted.tool, 'write_text');
      assert.equal(persisted.path, path);
      assert.equal(persisted.sha256, digest(expected));
      assert.equal(persisted.bytes, Buffer.byteLength(expected));
      assert.equal(value.sha256, persisted.sha256);
      assert.equal(readFileSync(join(workspace, path), 'utf8'), expected);
      writes.push(value);
    }
    assert.notEqual(writes[0].sha256, writes[1].sha256);
    assert.notEqual(writes[0].evidence_path, writes[1].evidence_path);
    const recorded = ledger().filter(row => row.tool === 'write_text' && row.ok);
    assert.deepEqual(recorded.map(row => row.evidence_path), writes.map(row => row.evidence_path));
    const denied = await call('write_text', {path: 'input/source.docx', content: 'do not overwrite'});
    assert.equal(denied.isError, true);
    assert.equal(readFileSync(join(workspace, 'input/source.docx'), 'utf8'), 'Immutable synthetic source fixture');
  });
});
