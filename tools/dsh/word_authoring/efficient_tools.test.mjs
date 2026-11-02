/** Real MCP tools with local Python/browser and a fake paid-vision CLI. */
import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtempSync, mkdirSync, writeFileSync, readFileSync, existsSync} from 'node:fs';
import {join, resolve, dirname} from 'node:path';
import {fileURLToPath} from 'node:url';
import {spawnSync} from 'node:child_process';
import {createHash} from 'node:crypto';
import {Client} from '@modelcontextprotocol/sdk/client/index.js';
import {StdioClientTransport} from '@modelcontextprotocol/sdk/client/stdio.js';
import {cleanEnvironment} from './workspace.mjs';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '../../..');
const python = join(ROOT, '.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python');
const testRoot = join(ROOT, 'backend/data/word-tool-tests');
mkdirSync(testRoot, {recursive: true});
const digest = data => createHash('sha256').update(data).digest('hex');
const png = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a+XkAAAAASUVORK5CYII=', 'base64');

async function fixture(t) {
  const folder = mkdtempSync(join(testRoot, 'efficient-'));
  const workspace = join(folder, 'workspace');
  for (const dir of ['input', 'output/analysis', 'output/site', 'output/labs']) mkdirSync(join(workspace, dir), {recursive: true});
  writeFileSync(join(workspace, 'input/context.json'), JSON.stringify({selected_blocks: [
    {block_id: 'selected-1', text: 'Confirmed section', omml: '<m:oMath/>', html: '<math><mi>x</mi></math>'},
    {block_id: 'selected-2', text: '第二块', raw_xml: '<w:p/>'},
  ]}));
  const made = spawnSync(python, ['-c', 'from docx import Document;import sys;d=Document();d.add_paragraph("Local efficiency fixture only");d.save(sys.argv[1])', join(workspace, 'input/source.docx')], {encoding: 'utf8', windowsHide: true});
  assert.equal(made.status, 0, made.stderr);
  const vision = join(folder, 'vision-fixture.mjs'), visionLog = join(folder, 'vision.jsonl');
  writeFileSync(vision, `import {appendFileSync} from 'node:fs';
const path=process.argv[process.argv.indexOf('--image')+1];
const log=process.env.WORD_EFFICIENT_FIXTURE_LOG;
appendFileSync(log,JSON.stringify({event:'start',path,at:Date.now()})+'\\n');
await new Promise(done=>setTimeout(done,60));
if(process.argv[process.argv.indexOf('--prompt')+1]?.includes('simulate concurrent modification'))appendFileSync(path,'changed-during-vision');
appendFileSync(log,JSON.stringify({event:'end',path,at:Date.now()})+'\\n');
if(path.endsWith('error.png'))process.stdout.write(JSON.stringify({error:{type:'fixture_failure'}}));
else process.stdout.write(JSON.stringify({text:'Synthetic image observation. '+ 'x'.repeat(10000)}));
`);
  const transport = new StdioClientTransport({command: process.execPath, args: [join(ROOT, 'tools/dsh/word_server_efficient.mjs')], cwd: ROOT,
    env: cleanEnvironment({JINKE_WORD_WORKSPACE: workspace, JINKE_WORD_STAGE: 'reviewing', JINKE_WORD_RESULT: join(workspace, 'result.json'),
      JINKE_WORD_RUN_ID: 'efficient-test', JINKE_BL_BIN: vision, WORD_EFFICIENT_FIXTURE_LOG: visionLog, OCR_MODEL: 'local-fake-vision'})});
  const client = new Client({name: 'efficient-tool-tests', version: '1.0.0'});
  await client.connect(transport);
  t.after(() => client.close());
  const raw = (name, args = {}) => client.callTool({name, arguments: args}, undefined, {timeout: 360000});
  async function call(name, args = {}) {
    const result = await raw(name, args);
    assert.equal(result.isError, undefined, result.content?.[0]?.text);
    return result.structuredContent || JSON.parse(result.content[0].text);
  }
  return {folder, workspace, call, raw, visionLog, ledger: () => readFileSync(join(workspace, 'evidence/efficient-test/tools.jsonl'), 'utf8').trim().split('\n').map(JSON.parse)};
}

test('batch writes execute real Python, preserve restrictions and keep full evidence', {timeout: 60000}, async t => {
  const f = await fixture(t), original = readFileSync(join(f.workspace, 'input/context.json'), 'utf8');
  const rejected = await f.raw('write_files_and_run', {files: [{path: 'output/should-not-exist.txt', content: 'first'}, {path: 'input/context.json', content: 'forbidden'}]});
  assert.equal(rejected.isError, true);
  assert.equal(existsSync(join(f.workspace, 'output/should-not-exist.txt')), false);
  assert.equal(readFileSync(join(f.workspace, 'input/context.json'), 'utf8'), original);
  assert.equal((await f.raw('write_files_and_run', {files: [{path: 'evidence/forged.json', content: '{}'}]})).isError, true);
  assert.equal((await f.raw('write_files_and_run', {files: Array.from({length: 31}, (_, index) => ({path: `output/${index}.txt`, content: 'too many'}))})).isError, true);
  const result = await f.call('write_files_and_run', {files: [
    {path: 'output/build.py', content: 'from pathlib import Path\nPath("output/labs/actual.py").write_text("print(42)\\n")\nprint("x"*24000)\n'},
    {path: 'output/site/index.html', content: '<!doctype html><title>Local</title><p>Fixture only</p>'},
  ], run: {path: 'output/build.py'}});
  assert.equal(result.files.length, 2);
  for (const record of result.files) {
    assert.equal(record.sha256, digest(readFileSync(join(f.workspace, record.path))));
    assert.ok(f.ledger().some(row => row.tool === 'write_text' && row.evidence_path === record.evidence_path && row.ok));
  }
  assert.equal(result.execution.exit_code, 0, result.execution.stderr);
  assert.equal(result.execution.output_excerpted, true);
  assert.ok(result.execution.stdout.length <= 10000);
  const full = JSON.parse(readFileSync(join(f.workspace, result.execution.evidence_path), 'utf8'));
  assert.ok(full.stdout.length > 20000);
  assert.ok(f.ledger().some(row => row.tool === 'run_python' && row.evidence_path === result.execution.evidence_path));
  assert.equal(readFileSync(join(f.workspace, 'output/labs/actual.py'), 'utf8').replaceAll('\r\n', '\n'), 'print(42)\n');
  const blocked = await f.call('write_files_and_run', {files: [{path: 'output/blocked.py', content: 'from pathlib import Path\nPath("input/context.json").write_text("bad")\n'}], run: {path: 'output/blocked.py'}});
  assert.notEqual(blocked.execution.exit_code, 0);
  assert.match(blocked.execution.stderr, /PermissionError/);
  assert.equal(readFileSync(join(f.workspace, 'input/context.json'), 'utf8'), original);
});

test('selected blocks and real DOCX extraction reuse remain scoped and invalidate changed extraction', {timeout: 60000}, async t => {
  const f = await fixture(t);
  const selection = await f.call('read_selection_blocks', {block_ids: ['selected-2', 'selected-1']});
  assert.equal(selection.blocks[0].block_id, 'selected-2');
  assert.equal(selection.blocks[1].omml, '<m:oMath/>');
  assert.equal((await f.raw('read_selection_blocks', {block_ids: ['outside']})).isError, true);
  assert.equal((await f.raw('read_selection_blocks', {block_ids: ['selected-1', 'selected-1']})).isError, true);
  const first = await f.call('read_docx'), second = await f.call('read_docx');
  assert.equal(second.reused, true);
  assert.equal(second.evidence_path, first.evidence_path);
  const evidence = JSON.parse(readFileSync(join(f.workspace, first.evidence_path), 'utf8'));
  assert.ok(Object.keys(evidence.extraction_hashes).length >= 2);
  writeFileSync(join(f.workspace, first.path), JSON.stringify({blocks: [], media: [], ooxml_parts: []}));
  const third = await f.call('read_docx');
  assert.notEqual(third.evidence_path, first.evidence_path);
  assert.notEqual(third.reused, true);
});

test('batched vision limits concurrency, registers each observation, reuses identical checks and invalidates changes', {timeout: 60000}, async t => {
  const f = await fixture(t);
  const paths = ['one.png', 'two.png', 'three.png', 'error.png'].map(name => 'output/analysis/' + name);
  for (const path of paths) writeFileSync(join(f.workspace, path), png);
  assert.equal((await f.raw('inspect_images', {images: Array.from({length: 31}, () => ({path: paths[0]}))})).isError, true);
  assert.equal((await f.raw('inspect_images', {images: [{path: paths[0]}, {path: paths[0]}]})).isError, true);
  const first = await f.call('inspect_images', {images: paths.map(path => ({path}))});
  assert.equal(first.observed, 3);
  assert.equal(first.failed, 1);
  assert.ok(JSON.stringify(first).length < 22000);
  for (const result of first.results.filter(row => row.evidence_path)) {
    assert.equal(result.more, true);
    assert.ok(result.observation.length <= 1600);
    const record = JSON.parse(readFileSync(join(f.workspace, result.evidence_path), 'utf8'));
    assert.equal(record.tool, 'inspect_image');
    assert.equal(record.image_sha256, digest(png));
    assert.ok(record.observation.length > 9000);
    assert.match(record.question_sha256, /^[a-f0-9]{64}$/);
    assert.ok(f.ledger().some(row => row.tool === 'inspect_image' && row.ok && row.evidence_path === result.evidence_path));
  }
  const log = readFileSync(f.visionLog, 'utf8').trim().split('\n').map(JSON.parse);
  let running = 0, max = 0;
  for (const row of log) {running += row.event === 'start' ? 1 : -1; max = Math.max(max, running);}
  assert.equal(running, 0); assert.equal(max, 2);
  const linesBefore = log.length;
  const second = await f.call('inspect_images', {images: paths.slice(0, 3).map(path => ({path}))});
  assert.ok(second.results.every(row => row.reused));
  assert.equal(readFileSync(f.visionLog, 'utf8').trim().split('\n').length, linesBefore);
  const specific = await f.call('inspect_image', {path: paths[0], question: 'Different formula verification task'});
  assert.notEqual(specific.reused, true);
  assert.ok(specific.observation.length <= 6000);
  writeFileSync(join(f.workspace, paths[1]), Buffer.concat([png, Buffer.from('changed')]));
  const changed = await f.call('inspect_images', {images: [{path: paths[1]}]});
  assert.equal(changed.results[0].reused, false);
  assert.notEqual(changed.results[0].evidence_path, first.results[1].evidence_path);
  const summary = await f.call('get_verification_summary');
  assert.match(summary.note, /不代表内容质量审核通过/);
  assert.ok(summary.visual_observations.some(row => row.evidence_path === changed.results[0].evidence_path));
  assert.ok(!summary.visual_observations.some(row => row.evidence_path === first.results[1].evidence_path));
  const raced = await f.raw('inspect_image', {path: paths[0], question: 'simulate concurrent modification'});
  assert.equal(raced.isError, true);
  assert.match(raced.content[0].text, /图片发生变化/);
  assert.equal(f.ledger().at(-1).tool, 'inspect_image');
  assert.equal(f.ledger().at(-1).ok, false);
});

test('real browser facts are compact, reused only for unchanged site and identical assertions', {timeout: 120000}, async t => {
  const f = await fixture(t);
  await f.call('write_text', {path: 'output/site/index.html', content: '<!doctype html><title>Local check</title><p id="answer">42</p>' + '<p>sample</p>'.repeat(3000)});
  const args = {steps: [{action: 'evaluate', value: 'document.querySelector("#answer").textContent', expect: '42'}]};
  const first = await f.call('check_site', args);
  assert.equal(first.passed, true, JSON.stringify(first));
  assert.equal(first.body_text, undefined);
  assert.equal(first.site_hashes, undefined);
  assert.ok(first.body_text_chars > 10000);
  const evidence = JSON.parse(readFileSync(join(f.workspace, first.evidence_path), 'utf8'));
  assert.ok(evidence.body_text.length > 10000);
  assert.match(evidence.request_sha256, /^[a-f0-9]{64}$/);
  assert.ok(Object.keys(evidence.screenshot_hashes).length >= 1);
  const second = await f.call('check_site', args);
  assert.equal(second.reused, true); assert.equal(second.evidence_path, first.evidence_path);
  await f.call('write_text', {path: 'output/site/index.html', content: '<!doctype html><title>Changed local check</title><p id="answer">43</p>'});
  const failed = await f.call('check_site', args);
  assert.equal(failed.passed, false);
  assert.notEqual(failed.evidence_path, first.evidence_path);
  const fixed = await f.call('check_site', {steps: [{action: 'evaluate', value: 'document.querySelector("#answer").textContent', expect: '43'}]});
  assert.equal(fixed.passed, true);
  const summary = await f.call('get_verification_summary');
  assert.ok(summary.site_checks.some(row => row.evidence_path === fixed.evidence_path));
  assert.ok(!summary.site_checks.some(row => row.evidence_path === first.evidence_path));
  const raced = f.raw('check_site', {steps: [{action: 'wait', milliseconds: 1000}]});
  const timer = setTimeout(() => writeFileSync(join(f.workspace, 'output/site/index.html'), '<!doctype html><title>Changed during check</title><p>new</p>'), 200);
  const raceResult = await raced; clearTimeout(timer);
  assert.equal(raceResult.isError, true);
  assert.match(raceResult.content[0].text, /网页或资源发生变化/);
});
