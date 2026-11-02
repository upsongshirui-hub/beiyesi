import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtempSync, mkdirSync, writeFileSync, existsSync} from 'node:fs';
import {join, dirname, resolve} from 'node:path';
import {fileURLToPath} from 'node:url';
import {Client} from '@modelcontextprotocol/sdk/client/index.js';
import {StdioClientTransport} from '@modelcontextprotocol/sdk/client/stdio.js';
import {cleanEnvironment, createWorkspace} from './workspace.mjs';
import {validateReviewEvidence} from './review_contract.mjs';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '../../..');
const testRoot = join(ROOT, 'backend/data/word-tool-tests');
mkdirSync(testRoot, {recursive: true});
const workspace = mkdtempSync(join(testRoot, 'submit-contract-'));
const ws = createWorkspace(workspace);
mkdirSync(join(workspace, 'input'));
mkdirSync(join(workspace, 'evidence', 'fixture'), {recursive: true});
const evidence = join(workspace, 'evidence', 'fixture');
const records = {
  source: {tool: 'read_docx', source: 'input/source.docx', exit_code: 0, timed_out: false, extraction: {}},
  lesson_extract: {tool: 'read_docx', source: 'output/lesson.docx', exit_code: 0, timed_out: false, extraction: {}},
  render: {tool: 'render_docx', source: 'output/lesson.docx', exported: true, page_render: {rendered: true}},
  source_render: {tool: 'render_docx', source: 'input/source.docx', exported: true, page_render: {rendered: true}},
  image: {tool: 'inspect_image', path: 'output/analysis/page.png', observation: 'Fixture observation only'},
  web: {tool: 'check_site', passed: true},
  lab: {tool: 'run_python', script: 'output/labs/example.py', exit_code: 0, timed_out: false},
  maker: {tool: 'run_python', script: 'output/make.py', exit_code: 0, timed_out: false},
  'submission-making': {tool: 'submit_result', stage: 'making', result: {artifacts: [{kind: 'lesson', path: 'lesson.docx'}, {kind: 'labs', path: 'labs'}]}},
};
// Deliberate tool-owned record fixtures test metadata routing only, not execution.
const ledger = [];
for (const [name, record] of Object.entries(records)) {
  writeFileSync(join(evidence, name + '.json'), JSON.stringify({...record, at: new Date().toISOString()}));
  ledger.push({tool: record.tool, ok: true, evidence_path: `evidence/fixture/${name}.json`});
}
writeFileSync(join(evidence, 'tools.jsonl'), ledger.map(row => JSON.stringify(row)).join('\n') + '\n');
function review() {
  return {verdict: 'pass', summary: 'Metadata contract fixture only', issues: [], limitations: [], checks: [
    ['source_coverage', 'source'], ['formulas', 'source'], ['word_render', 'render'], ['web_runtime', 'web'], ['labs_runtime', 'lab'],
  ].map(([id, path]) => ({id, status: 'passed', required: true, evidence: 'Contract fixture only', evidence_path: `evidence/fixture/${path}.json`}))};
}

test('review evidence routes accept the correct source/tool/artifact mapping', () => {
  assert.doesNotThrow(() => validateReviewEvidence(ws, review()));
});
for (const [id, wrong, reason] of [
  ['source_coverage', 'lesson_extract', /原教材 input\/source\.docx/],
  ['formulas', 'lesson_extract', /原教材 input\/source\.docx/],
  ['word_render', 'image', /render_docx/],
  ['word_render', 'source_render', /不是已提交的 Word 教案/],
  ['web_runtime', 'source', /check_site/],
  ['labs_runtime', 'maker', /不是已提交的 labs 成果/],
]) test(`reject ${id} pointing to ${wrong} without requesting content regeneration`, () => {
  const value = review();
  value.checks.find(row => row.id === id).evidence_path = `evidence/fixture/${wrong}.json`;
  assert.throws(() => validateReviewEvidence(ws, value), error => reason.test(error.message) && /只更正审核/.test(error.message));
});
test('MCP rejects wrong metadata, then accepts corrected resubmission in the same session', async () => {
  const resultPath = join(workspace, 'result.json');
  const transport = new StdioClientTransport({command: process.execPath, args: [join(ROOT, 'tools/dsh/word_server.mjs')], cwd: ROOT,
    env: cleanEnvironment({JINKE_WORD_WORKSPACE: workspace, JINKE_WORD_STAGE: 'reviewing', JINKE_WORD_RESULT: resultPath, JINKE_WORD_RUN_ID: 'review-test'})});
  const client = new Client({name: 'review-contract-test', version: '1.0.0'});
  await client.connect(transport);
  try {
    const wrong = review();
    wrong.checks.find(row => row.id === 'word_render').evidence_path = 'evidence/fixture/image.json';
    const rejected = await client.callTool({name: 'submit_result', arguments: {result: wrong}});
    assert.equal(rejected.isError, true);
    assert.match(rejected.content[0].text, /word_render\.evidence_path/);
    assert.match(rejected.content[0].text, /只更正审核/);
    assert.equal(existsSync(resultPath), false);
    const accepted = await client.callTool({name: 'submit_result', arguments: {result: review()}});
    assert.equal(accepted.isError, undefined, accepted.content[0]?.text);
    assert.equal(accepted.structuredContent.accepted, true);
    assert.equal(existsSync(resultPath), true);
  } finally {await client.close();}
});
