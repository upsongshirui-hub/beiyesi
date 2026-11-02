/** Real DSH profile and MCP roundtrip against a local model fixture; no paid API. */
import test from 'node:test';
import assert from 'node:assert/strict';
import {createServer} from 'node:http';
import {spawn} from 'node:child_process';
import {mkdtempSync, mkdirSync, writeFileSync, readFileSync} from 'node:fs';
import {join, dirname, resolve} from 'node:path';
import {fileURLToPath} from 'node:url';
import {cleanEnvironment} from './workspace.mjs';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '../../..');
const testRoot = join(ROOT, 'backend/data/word-efficient-tests');
mkdirSync(testRoot, {recursive: true});
const rules = readFileSync(join(ROOT, 'docs/prompts/word_authoring_v12.md'), 'utf8');

test('efficient profile preserves v12 and transmits compact confirmed content in all stages', {timeout: 180000}, async t => {
  const folder = mkdtempSync(join(testRoot, 'runtime-prompt-中文-'));
  const config = join(folder, 'config');
  mkdirSync(config);
  writeFileSync(join(config, 'settings.yaml'), JSON.stringify({'llm-deepseek': {apiKeyEnv: 'WORD_PROMPT_TEST_KEY'}}));
  writeFileSync(join(config, '.credentials.yaml'), '{}', {mode: 0o600});
  const requests = [];
  const richContext = {chapter_title: 'Confirmed 8.1', audience: 'Undergraduates', authoring_requirements: 'Keep all formulas', selected_blocks: [{block_id: 'eq1', block_type: 'formula', content: {text: 'Confirmed equation', native_math: [{latex: 'x+y', latex_supported: true, omml: '<m:oMath>' + 'raw-original'.repeat(9000) + '</m:oMath>', mathml: '<math><mi>x</mi></math>', structure: {type: 'oMath'}}]}}]};
  let stage, currentWorkspace;
  const server = createServer(async (request, response) => {
    try {
      assert.equal(request.url, '/chat/completions');
      const chunks = [];
      for await (const chunk of request) chunks.push(chunk);
      const payload = JSON.parse(Buffer.concat(chunks).toString('utf8'));
      requests.push({stage, payload});
      const toolResults = payload.messages.filter(message => message.role === 'tool').length;
      const submitted = toolResults >= 2;
      const submit = payload.tools.find(tool => tool.function.name.endsWith('submit_result'));
      const planner = payload.tools.find(tool => tool.function.name.endsWith('set_work_plan'));
      assert.ok(submit, 'real MCP submit_result must be available on the first request');
      assert.ok(planner, 'real MCP work planner must be available on the first request');
      for (const name of ['write_files_and_run','inspect_images','read_selection_blocks','get_verification_summary']) assert.ok(payload.tools.some(tool => tool.function.name.endsWith(name)), name + ' must be available');
      const activity = JSON.parse(readFileSync(join(currentWorkspace, 'runtime-status.json'), 'utf8'));
      if (toolResults) assert.ok(activity.model_response_count >= 1 && activity.tool_completed_count >= 1);
      const review = ['reviewing', 'rechecking'].includes(stage);
      const result = review
        ? {verdict: 'revise', summary: 'Local protocol fixture only; no quality claim', issues: [], checks: [], limitations: ['Not a generated teaching resource']}
        : {summary: 'Local protocol fixture only', artifacts: [{kind: 'lesson', path: 'lesson.docx'}, {kind: 'site', path: 'site/index.html'}, {kind: 'labs', path: 'labs'}], limitations: ['Not a generated teaching resource']};
      const tool = toolResults === 0 ? planner : submit;
      const args = toolResults === 0 ? {tasks: [
        {id: 'lesson', group: 'lesson', unit: 'lesson_created', path: 'output/lesson.docx'},
        {id: 'site', group: 'site', unit: 'site_created', path: 'output/site/index.html'},
        {id: 'experiment', group: 'labs', unit: 'lab_runtime', path: 'output/labs/example.py'},
      ]} : {result};
      const delta = submitted ? {role: 'assistant', content: 'Local fixture complete.'} : {role: 'assistant', content: null,
        tool_calls: [{index: 0, id: 'fixture-' + toolResults, type: 'function', function: {name: tool.function.name, arguments: JSON.stringify(args)}}]};
      response.writeHead(200, {'Content-Type': 'text/event-stream', 'Cache-Control': 'no-cache'});
      for (const item of [
        {choices: [{index: 0, delta, finish_reason: null}]},
        {choices: [{index: 0, delta: {}, finish_reason: submitted ? 'stop' : 'tool_calls'}], usage: {prompt_tokens: 1, completion_tokens: 1, total_tokens: 2}},
      ]) response.write('data: ' + JSON.stringify({id: 'local-fixture', object: 'chat.completion.chunk', created: 1, model: payload.model, ...item}) + '\n\n');
      response.end('data: [DONE]\n\n');
    } catch (error) {
      response.writeHead(500, {'Content-Type': 'application/json'});
      response.end(JSON.stringify({error: {message: error.message}}));
    }
  });
  await new Promise(done => server.listen(0, '127.0.0.1', done));
  t.after(() => {server.closeAllConnections(); server.close();});

  for (stage of ['making', 'reviewing', 'revising', 'rechecking']) {
    const workspace = join(folder, stage);
    currentWorkspace = workspace;
    for (const child of ['input', 'output/site', 'output/labs']) mkdirSync(join(workspace, child), {recursive: true});
    writeFileSync(join(workspace, 'input/rules_v12.md'), rules);
    writeFileSync(join(workspace, 'input/context.json'), JSON.stringify(richContext));
    writeFileSync(join(workspace, 'input/source.docx'), 'Synthetic protocol fixture; not read as a Word document');
    writeFileSync(join(workspace, 'output/lesson.docx'), 'Synthetic protocol fixture; not a generated lesson');
    writeFileSync(join(workspace, 'output/site/index.html'), '<html>Local protocol fixture</html>');
    writeFileSync(join(workspace, 'output/labs/example.py'), 'print(42)');
    const child = spawn(process.execPath, [join(ROOT, 'tools/dsh/word_runtime_efficient.mjs')], {cwd: ROOT, windowsHide: true,
      env: cleanEnvironment({JINKE_DSH_CONFIG_HOME: config, JINKE_DSH_JOBS_DIR: join(folder, 'jobs'),
        JINKE_DSH_PROVIDER: 'deepseek-official', JINKE_DSH_MODEL: 'deepseek-flash',
        JINKE_DSH_BASE_URL: `http://127.0.0.1:${server.address().port}`, WORD_PROMPT_TEST_KEY: 'local-fixture-only'})});
    let stdout = '', stderr = '';
    child.stdout.on('data', chunk => {stdout += chunk;});
    child.stderr.on('data', chunk => {stderr += chunk;});
    const kill = setTimeout(() => child.kill(), 40000);
    const exited = new Promise((done, reject) => {child.once('error', reject); child.once('exit', done);});
    child.stdin.end(JSON.stringify({workspace, stage, context: richContext, timeout_ms: 30000}));
    const exitCode = await exited;
    clearTimeout(kill);
    const actual = JSON.parse(stdout);
    assert.equal(exitCode, 0, JSON.stringify(actual) + stderr);
    assert.ok(actual.result, JSON.stringify(actual));
    assert.equal(actual.evidence.execution_profile, 'efficient-v1');
    assert.ok(actual.evidence.tools.includes('submit_result'), 'real MCP submission must complete');
    assert.ok(actual.evidence.tools.includes('set_work_plan'));
    const activity = JSON.parse(readFileSync(join(workspace, 'runtime-status.json'), 'utf8'));
    assert.equal(activity.model_response_count, 3);
    assert.equal(activity.tool_call_count, 2);
    assert.equal(activity.tool_completed_count, 2);
    assert.equal(activity.network_verified, true);
    assert.equal(JSON.parse(readFileSync(join(workspace, 'work-plan.json'), 'utf8')).tasks.length, 3);
    const first = requests.find(item => item.stage === stage)?.payload;
    assert.ok(first, 'actual DSH HTTP request must reach the local fixture');
    const system = first.messages.filter(message => message.role === 'system').map(message => message.content).join('\n\n');
    let mismatch = 0;
    while (mismatch < rules.length && system[mismatch] === rules[mismatch]) mismatch++;
    assert.ok(system.startsWith(rules), `v12 differs at ${mismatch}: expected ${JSON.stringify(rules.slice(mismatch, mismatch + 60))}, received ${JSON.stringify(system.slice(mismatch, mismatch + 60))}`);
    assert.ok(system.includes(`当前阶段：${stage}`));
    const user = first.messages.filter(message => message.role === 'user').map(message => typeof message.content === 'string' ? message.content : JSON.stringify(message.content)).join('\n');
    assert.ok(user.includes('Confirmed equation'));
    assert.ok(user.includes('x+y'));
    assert.ok(user.includes('original_structure'));
    assert.ok(!user.includes('raw-original'));
    assert.ok(user.length < JSON.stringify(richContext).length / 4);
    assert.equal(JSON.parse(readFileSync(join(workspace,'input/context.json'),'utf8')).selected_blocks[0].content.native_math[0].omml, richContext.selected_blocks[0].content.native_math[0].omml);
    assert.equal(requests.filter(item => item.stage === stage).length, 3, 'one MCP work plan, one submit, one final response');
  }
});
