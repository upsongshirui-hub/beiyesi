import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtempSync, mkdirSync, writeFileSync, readFileSync, existsSync, readdirSync} from 'node:fs';
import {join, resolve, dirname} from 'node:path';
import {fileURLToPath} from 'node:url';
import {spawnSync} from 'node:child_process';
import {Client} from '@modelcontextprotocol/sdk/client/index.js';
import {StdioClientTransport} from '@modelcontextprotocol/sdk/client/stdio.js';
import {createWorkspace, cleanEnvironment} from './workspace.mjs';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '../../..');
const python = join(ROOT, '.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python');
const testRoot = join(ROOT, 'backend/data/word-tool-tests');
mkdirSync(testRoot, {recursive: true});
const workspace = mkdtempSync(join(testRoot, 'tools-'));
mkdirSync(join(workspace, 'input'));
mkdirSync(join(workspace, 'output'));
writeFileSync(join(workspace, 'input/context.json'), JSON.stringify({test: true}));
writeFileSync(join(workspace, 'input/rules_v12.md'), 'Synthetic test rules only.');
const created = spawnSync(python, ['-c', 'from docx import Document;import sys;d=Document();d.add_heading("Synthetic lesson",0);d.add_paragraph("Only synthetic source content.");d.save(sys.argv[1])', join(workspace, 'input/source.docx')], {encoding: 'utf8', windowsHide: true});
assert.equal(created.status, 0, created.stderr);
const transport = new StdioClientTransport({command: process.execPath, args: [join(ROOT, 'tools/dsh/word_server.mjs')], cwd: ROOT,
  env: {...cleanEnvironment({JINKE_WORD_WORKSPACE: workspace, JINKE_WORD_STAGE: 'making', JINKE_WORD_RESULT: join(workspace, 'result.json'), JINKE_WORD_RUN_ID: 'tool-test'}), ...Object.fromEntries(['HTTP_PROXY', 'HTTPS_PROXY', 'NO_PROXY'].filter(name => process.env[name]).map(name => [name, process.env[name]]))}});
const client = new Client({name: 'word-tool-tests', version: '1.0.0'});
await client.connect(transport);
async function call(name, args = {}) {
  const result = await client.callTool({name, arguments: args}, undefined, {timeout: 360000});
  assert.equal(result.isError, undefined, result.content?.[0]?.text);
  return result.structuredContent || JSON.parse(result.content[0].text);
}

test('restricted paths, actual Python/docx/Edge/Word tool roundtrip', async t => {
  try {
    const ws = createWorkspace(workspace);
    assert.throws(() => ws.pathFor('../outside'));
    assert.throws(() => ws.pathFor('input/source.docx', true));
    assert.throws(() => ws.pathFor('evidence/forged.json', true));
    const forbidden = await client.callTool({name: 'write_text', arguments: {path: 'input/source.docx', content: 'forbidden'}});
    assert.equal(forbidden.isError, true);
    const source = await call('read_docx');
    assert.equal(source.blocks, 2);
    assert.ok(existsSync(join(workspace, source.evidence_path)));
    const extraction = await call('read_text', {path: source.path, offset: 0, max_chars: 20000});
    assert.match(extraction.text, /Only synthetic source/);
    const fetched = await call('fetch_asset', {url: 'https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/katex.min.css', path: 'output/download-test/katex.min.css'});
    assert.ok(fetched.bytes > 1000);
    assert.match(fetched.sha256, /^[a-f0-9]{64}$/);
    await call('write_text', {path: 'output/make.py', content: `from pathlib import Path\nfrom docx import Document\nout=Path('output')\n(out/'site').mkdir(exist_ok=True)\n(out/'labs').mkdir(exist_ok=True)\nd=Document();d.add_heading('Synthetic test lesson',0);d.add_paragraph('This is a synthetic Word rendering test.');d.save(out/'lesson.docx')\n(out/'site/index.html').write_text('<!doctype html><title>Tool test</title><button id="run" onclick="this.nextElementSibling.textContent=6*7">Compute</button><output>0</output>',encoding='utf-8')\n(out/'labs/example.py').write_text('print(6*7)',encoding='utf-8')\n(out/'README.md').write_text('Synthetic test only',encoding='utf-8')\nprint('created actual artifacts')\n`});
    const executed = await call('run_python', {path: 'output/make.py', timeout_ms: 30000});
    assert.equal(executed.exit_code, 0, executed.stderr);
    assert.match(executed.stdout, /created actual/);
    const lab = await call('run_python', {path: 'output/labs/example.py'});
    assert.equal(lab.stdout.trim(), '42');
    await call('write_text', {path: 'output/blocked.py', content: 'from pathlib import Path\nPath("input/context.json").write_text("bad")\n'});
    const blocked = await call('run_python', {path: 'output/blocked.py'});
    assert.notEqual(blocked.exit_code, 0);
    assert.match(blocked.stderr, /PermissionError/);
    assert.deepEqual(JSON.parse(readFileSync(join(workspace, 'input/context.json'))), {test: true});
    await call('write_text', {path: 'output/timeout.py', content: 'while True: pass\n'});
    const timed = await call('run_python', {path: 'output/timeout.py', timeout_ms: 1000});
    assert.equal(timed.timed_out, true);
    const page = await call('check_site', {steps: [{action: 'click', selector: '#run'}, {action: 'evaluate', value: 'document.querySelector("output").textContent', expect: '42'}]});
    assert.equal(page.passed, true, JSON.stringify(page));
    assert.ok(page.browser_version);
    const installed = await call('install_python_packages', {packages: ['pypdfium2', 'Pillow']});
    assert.equal(installed.exit_code, 0, installed.stderr);
    const document = await call('render_docx', {path: 'output/lesson.docx'});
    assert.equal(document.exported, true, JSON.stringify(document));
    assert.equal(document.page_render?.rendered, true, JSON.stringify(document));
    assert.ok(document.page_render.pages.length >= 1);
    const image = await client.callTool({name: 'view_image', arguments: {path: document.page_render.pages[0].image.replace(workspace + '\\', '').replaceAll('\\', '/')}});
    assert.equal(image.isError, undefined, image.content?.[0]?.text);
    assert.equal(image.content[0].type, 'image');
    await call('report_progress', {detail: 'Synthetic tool test complete'});
    assert.match(readFileSync(join(workspace, 'progress.json'), 'utf8'), /Synthetic/);
    await call('submit_result', {result: {summary: 'Synthetic only', artifacts: [{kind: 'lesson', path: 'lesson.docx'}, {kind: 'site', path: 'site/index.html'}, {kind: 'labs', path: 'labs'}, {kind: 'readme', path: 'README.md'}], limitations: []}});
    assert.ok(existsSync(join(workspace, 'result.json')));
    t.diagnostic(JSON.stringify({workspace, source, python: executed.evidence_path, browser: page.evidence_path, word: document.evidence_path, pages: document.page_render.pages.length}));
  } finally {
    await client.close();
  }
});
