import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtempSync, writeFileSync, mkdirSync, readFileSync, rmSync, existsSync} from 'node:fs';
import {spawnSync} from 'node:child_process';
import {join, resolve} from 'node:path';
import {registerTool} from '../mcp/tool_gate.mjs';
import {generateVideo, normalizeVideo, videoArguments} from '../mcp/bl_video.mjs';
import {extractText, runBl} from '../mcp/bl_runtime.mjs';
import {renderFailure} from '../mcp/render_error.mjs';

const root = resolve('artifacts/dsh-unit');
mkdirSync(root, {recursive: true});

test('local renderer preserves a recoverable error code and removes sensitive diagnostics',()=>{
  const result=renderFailure(new Error('child failed'),'Traceback\nPermissionError: file locked api_key=sk-private123 https://host/path?token=secret');
  assert.equal(result.code,'VIDEO_RENDER_IO');assert.match(result.message,/file locked/);
  assert.doesNotMatch(result.message,/private123|https:\/\/host/);
  assert.equal(renderFailure({killed:true,message:'expired'},'').code,'VIDEO_RENDER_TIMEOUT');
});

test('tool errors retain structured codes for deterministic platform recovery',async()=>{
  const prior=process.env.JINKE_DSH_REQUEST;delete process.env.JINKE_DSH_REQUEST;
  try{
    let handler;
    registerTool({registerTool:(_name,_definition,callback)=>{handler=callback;}},'render',{},async()=>{throw Object.assign(new Error('file occupied'),{code:'VIDEO_RENDER_IO'});});
    const result=await handler({});assert(result.isError);assert.equal(result.structuredContent.error.code,'VIDEO_RENDER_IO');
  }finally{if(prior!==undefined)process.env.JINKE_DSH_REQUEST=prior;}
});

test('CLI uses its profile without inherited direct-API credentials', async () => {
  const dir = mkdtempSync(join(root, 'cli-env-'));
  const names = ['JINKE_BL_BIN', 'DASHSCOPE_API_KEY', 'DASHSCOPE_BASE_URL', 'DASHSCOPE_WS_URL', 'DASHSCOPE_WORKSPACE_ID'];
  const prior = Object.fromEntries(names.map(name => [name, process.env[name]]));
  const bin = join(dir, 'fake.mjs');
  writeFileSync(bin, `process.stdout.write(JSON.stringify({clean: !['DASHSCOPE_API_KEY','DASHSCOPE_BASE_URL','DASHSCOPE_WS_URL','DASHSCOPE_WORKSPACE_ID'].some(name=>process.env[name]), profile:process.argv.includes('media')}));`);
  try {
    for (const name of names) process.env[name] = 'legacy';
    process.env.JINKE_BL_BIN = bin;
    assert.deepEqual(await runBl(['speech', 'synthesize', '--config', 'media']), {clean: true, profile: true});
  } finally {
    for (const name of names) if (prior[name] === undefined) delete process.env[name]; else process.env[name] = prior[name];
    rmSync(dir, {recursive: true, force: true});
  }
});

test('CLI quota errors on stderr retain the service code without disclosing raw diagnostics', async()=>{
  const dir=mkdtempSync(join(root,'cli-error-'));
  const prior=process.env.JINKE_BL_BIN;
  const bin=join(dir,'fake.mjs');
  writeFileSync(bin,`process.stderr.write('[Model: cosyvoice-v2] [Voice: longxiaochun_v2]\\n'+JSON.stringify({error:{api_code:'insufficient_quota',message:'sensitive diagnostic'}}));process.exit(1);`);
  process.env.JINKE_BL_BIN=bin;
  try {
    await assert.rejects(runBl(['vision','describe']),error=>error.code==='insufficient_quota'&&!error.message.includes('sensitive diagnostic'));
  } finally {
    if(prior===undefined)delete process.env.JINKE_BL_BIN;else process.env.JINKE_BL_BIN=prior;
    rmSync(dir,{recursive:true,force:true});
  }
});

test('DSH sees only the selected tool; changed args never execute; duplicate calls reuse result', async () => {
  const dir = mkdtempSync(join(root, 'gate-'));
  const saved = {...process.env};
  try {
    process.env.JINKE_DSH_REQUEST = join(dir, 'request.json');
    process.env.JINKE_DSH_OUTPUT = join(dir, 'result.json');
    writeFileSync(process.env.JINKE_DSH_REQUEST, JSON.stringify({tool: 'preview', arguments: {prompt: 'fixed'}}));
    const tools = new Map();
    const server = {registerTool: (name, _, handler) => tools.set(name, handler)};
    let submitted = 0, inspected = 0;
    registerTool(server, 'generate', {}, () => { submitted++; });
    registerTool(server, 'preview', {}, async args => { inspected++; return {structuredContent: args}; });
    assert.deepEqual([...tools.keys()], ['preview']);
    assert.equal((await tools.get('preview')({prompt: 'changed'})).isError, true);
    await Promise.all([tools.get('preview')({prompt: 'fixed'}), tools.get('preview')({prompt: 'fixed'})]);
    assert.equal(inspected, 1);
    assert.equal(submitted, 0);
    assert.equal(JSON.parse(readFileSync(process.env.JINKE_DSH_OUTPUT)).tool, 'preview');
  } finally {
    for (const name of ['JINKE_DSH_REQUEST', 'JINKE_DSH_OUTPUT']) {
      if (saved[name] === undefined) delete process.env[name]; else process.env[name] = saved[name];
    }
    rmSync(dir, {recursive: true, force: true});
  }
});

test('video retry resumes the durable task; uncertain submissions never charge again', async () => {
  const dir = mkdtempSync(join(root, 'video-'));
  const prior = process.env.JINKE_ROOT;
  process.env.JINKE_ROOT = dir;
  try {
    const args = {prompt: 'lesson', request_key: 'a'.repeat(64)};
    let calls = 0;
    const invoke = async () => { calls++; return {task_id: 'paid-task', task_status: 'RUNNING'}; };
    assert.equal((await generateVideo(args, {wait: false, invoke})).task_id, 'paid-task');
    assert.equal((await generateVideo(args, {wait: false, invoke})).task_id, 'paid-task');
    assert.equal(calls, 1);
    const uncertain = {...args, request_key: 'b'.repeat(64)};
    await assert.rejects(generateVideo(uncertain, {wait: false, invoke: async () => { calls++; throw new Error('lost response'); }}));
    await assert.rejects(generateVideo(uncertain, {wait: false, invoke}), /状态不确定/);
    assert.equal(calls, 2);
  } finally {
    if (prior === undefined) delete process.env.JINKE_ROOT; else process.env.JINKE_ROOT = prior;
    rmSync(dir, {recursive: true, force: true});
  }
});

test('video sizing and normalized output preserve CLI contracts', () => {
  assert.deepEqual(videoArguments({prompt: 'x & y', size: '720*1280'}).slice(-4), ['--resolution', '720P', '--ratio', '9:16']);
  assert.throws(() => videoArguments({prompt: 'x', size: '600*400'}));
  assert.equal(normalizeVideo({output: {task_id: 't', task_status: 'SUCCEEDED', results: [{url: 'https://test/video'}]}}).video_url, 'https://test/video');
  assert.equal(extractText({choices: [{message: {content: 'actual OCR'}}]}), 'actual OCR');
});

test('structured delivery rejects schema violations before accepting an artifact', async () => {
  const {Client} = await import('@modelcontextprotocol/sdk/client/index.js');
  const {StdioClientTransport} = await import('@modelcontextprotocol/sdk/client/stdio.js');
  const dir = mkdtempSync(join(root, 'schema-'));
  const request = join(dir, 'request.json'), output = join(dir, 'result.json');
  writeFileSync(request, JSON.stringify({schema: {type: 'object', properties: {answer: {type: 'integer'}}, required: ['answer'], additionalProperties: false}}));
  const client = new Client({name: 'test', version: '1'});
  try {
    await client.connect(new StdioClientTransport({command: process.execPath, args: [resolve('tools/dsh/result_server.mjs')],
      env: {...process.env, JINKE_DSH_REQUEST: request, JINKE_DSH_OUTPUT: output}, stderr: 'pipe'}));
    assert.equal((await client.callTool({name: 'submit_result', arguments: {result: {answer: 'invented'}}})).isError, true);
    assert.equal(existsSync(output), false);
    assert.equal((await client.callTool({name: 'submit_result', arguments: {result: {answer: 42}}})).isError, undefined);
    assert.equal(JSON.parse(readFileSync(output)).answer, 42);
  } finally { await client.close(); rmSync(dir, {recursive: true, force: true}); }
});

test('DSH requires this session to complete; idle, foreign completion and failed turns never succeed', () => {
  const dir = mkdtempSync(join(root, 'session-'));
  const bin = join(dir, 'fake.mjs');
  writeFileSync(join(dir, '.credentials.yaml'), 'refs:\n  DEEPSEEK_API_KEY: test-credential-only\n');
  writeFileSync(bin, `
    import {createInterface} from 'node:readline';
    import {writeFileSync, readFileSync} from 'node:fs';
    import {join} from 'node:path';
    const send=x=>process.stdout.write(JSON.stringify(x)+'\\n');
    createInterface({input:process.stdin}).on('line',line=>{
      const r=JSON.parse(line);
      if(r.method==='initialize'){
        const patch=JSON.parse(readFileSync(join(process.env.DSH_HOME,'profiles/authoring/cordis.patch.yml'),'utf8'));
        if(patch.find(row=>row.id==='llm-deepseek').config.baseURL!=='https://api.deepseek.com') process.exit(9);
        const instructions=patch.find(row=>row.id==='system-prompt').config.personaPrefix;
        if(!instructions.includes('references/course-design.md')||instructions.includes('技能参考 references/narration-video.md')) process.exit(10);
      }
      send({jsonrpc:'2.0',id:r.id,result:r.method==='initialize'?{serverInfo:{name:'fake'}}:{}});
      if(r.method==='session/prompt'){
        writeFileSync(join(process.env.DSH_HOME,'result.json'),JSON.stringify({answer:42}));
        const event=(sessionId,type,data)=>send({method:'session.event',params:{sessionId,event:{type,data}}});
        event('foreign-session','turn/end',{reason:{kind:'completed'}});
        event(r.params.sessionId,'session/idle',{});
        if(process.env.TEST_SCENARIO!=='missing_skill') event(r.params.sessionId,'tool/call',{call:{name:'skill',arguments:{name:'lesson-authoring'}}});
        if(process.env.TEST_SCENARIO!=='idle') event(r.params.sessionId,'turn/end',{reason:{kind:process.env.TEST_SCENARIO==='missing_skill'?'completed':process.env.TEST_SCENARIO}});
        if(process.env.TEST_SCENARIO==='idle') setTimeout(()=>process.exit(0),20);
      }
      if(r.method==='shutdown') process.exit(0);
    });
  `);
  try {
    for (const scenario of ['idle', 'failed', 'missing_skill', 'completed']) {
      const result = spawnSync(process.execPath, [resolve('tools/dsh/runtime.mjs')], {encoding: 'utf8', timeout: 10000,
        input: JSON.stringify({operation: 'generate', task: 'interaction_planning', timeout_ms: 3000}),
        env: {...process.env, DEEPSEEK_BASE_URL: 'https://legacy.invalid/compatible-mode/v1',
          JINKE_DSH_CONFIG_HOME: dir, JINKE_DSH_BIN: bin, JINKE_DSH_JOBS_DIR: join(dir, 'jobs'), TEST_SCENARIO: scenario}});
      const payload = JSON.parse(result.stdout);
      if (scenario === 'completed') assert.equal(payload.result.answer, 42);
      else assert.ok(payload.error, scenario + ' must fail');
      if (scenario === 'missing_skill') assert.equal(payload.error.code, 'DSH_SKILL_NOT_LOADED');
    }
  } finally { rmSync(dir, {recursive: true, force: true}); }
});

test('missing DSH plugin is reported by name before any model call', () => {
  const dir = mkdtempSync(join(root, 'missing-plugin-'));
  const bin = join(dir, 'fake.mjs');
  writeFileSync(bin, `process.stderr.write("Error [ERR_MODULE_NOT_FOUND]: Cannot find package '@deepseek-ai/cordis-plugin-group' imported from runtime\\n");process.exit(1);`);
  try {
    const result = spawnSync(process.execPath, [resolve('tools/dsh/runtime.mjs')], {
      encoding: 'utf8', timeout: 10000, input: JSON.stringify({operation: 'initialize', timeout_ms: 3000}),
      env: {...process.env, JINKE_DSH_CONFIG_HOME: dir, JINKE_DSH_BIN: bin, JINKE_DSH_JOBS_DIR: join(dir, 'jobs')},
    });
    const payload = JSON.parse(result.stdout);
    assert.equal(payload.error.code, 'DSH_DEPENDENCY_MISSING');
    assert.match(payload.error.message, /@deepseek-ai\/cordis-plugin-group/);
    assert.match(payload.error.message, /API 配置与课件会保留/);
  } finally { rmSync(dir, {recursive: true, force: true}); }
});
