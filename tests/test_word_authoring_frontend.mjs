// Run from any directory: node --test path/to/tests/test_word_authoring_frontend.mjs
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import test from 'node:test';

// The browser module has no dependencies; loading it as data avoids changing
// the host project's CommonJS/ESM package configuration just to run these tests.
const source=await readFile(new URL('../web/word-authoring.js',import.meta.url),'utf8');
const {wordAuthoringStages,wordAuthoringProgress,wordAuthoringIsActive,isStaleJobUpdate,renderWordAuthoring,createWordAuthoring,wordReadinessMessage}=await import('data:text/javascript;base64,'+Buffer.from(source).toString('base64'));
globalThis.document={hidden:true,addEventListener(){}};
const esc=value=>String(value??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;');
const sampleJob=(overrides={})=>({job_id:'job-1',source_document_id:'source-1',status:'succeeded',stage:'complete',revision_performed:false,
  artifacts:[{kind:'lesson',name:'教案.docx',path:'Word/教案.docx'},{kind:'site',name:'index.html',path:'site/index.html'}],
  preview_url:'/api/v1/word-authoring/preview/sample_token/site/index.html',...overrides});

function controllerFixture({job=sampleJob(),api:respond,onPreview}={}){
  let state={sourceDocumentId:'source-1',chapterTitle:'流程验收',authoringRequirements:'面向本科生',wordRevisionRequest:'',wordAuthoringJob:job};
  const calls=[],updates=[],messages=[],buttons=[],dialogContent=[];
  const dialog={classList:{add(){},remove(){}},addEventListener(){}};
  const content={querySelector(){return null},querySelectorAll(){return buttons}};
  const controller=createWordAuthoring({esc,content,dialog,onPreview,getContext:()=>state,
    notify:(message,error)=>messages.push({message,error}),
    openDialog:(title,body)=>dialogContent.push({title,body}),
    onScope(){state.scopeOpened=true;},
    update(patch,redraw=true){updates.push({patch,redraw});Object.assign(state,patch);},
    api:async(path,options)=>{calls.push({path,options});if(respond)return respond(path,options);return path.endsWith('/capabilities')?{ready:true}:state.wordAuthoringJob;}});
  return {controller,calls,updates,messages,buttons,dialogContent,get state(){return state},set state(value){state=value},
    button(action){const button={dataset:{wordAction:action},disabled:false,isConnected:true};buttons.push(button);controller.bind();return button;}};
}

test('making activates only the first stage',()=>{
  assert.deepEqual(wordAuthoringStages({status:'running',stage:'making'}).map(item=>item.status),['active','waiting','waiting']);
});
test('a failure during review does not mark review as complete',()=>{
  assert.deepEqual(wordAuthoringStages({status:'failed',stage:'reviewing'}).map(item=>item.status),['done','stopped','waiting']);
});
test('unresolved recheck preserves the stopped third stage',()=>{
  assert.deepEqual(wordAuthoringStages({status:'needs_revision',stage:'rechecking',revision_round:2}).map(item=>item.status),['done','done','stopped']);
});
test('first-pass success explicitly skips unnecessary revision',()=>{
  const result=wordAuthoringStages(sampleJob());assert.equal(result[2].status,'skipped');assert.equal(result[2].detail,'无需修订');
});

test('only an approved Word result offers direct publication and the narration agent entry',()=>{
  const html=renderWordAuthoring(sampleJob(),{esc});
  assert.match(html,/data-course-action="go-review">直接预览与发布/);
  assert.match(html,/data-course-action="go-narration">进入智慧讲解agent/);
  assert.match(html,/class="word-authoring-actions"><button[^>]+data-word-action="preview">预览配套网页<\/button><a[^>]+href="\/api\/v1\/word-authoring\/jobs\/job-1\/bundle" download>下载完整资源包<\/a>/);
  assert.doesNotMatch(html,/data-word-action="(?:refresh|scope|retry|pause|continue)"|word-authoring-results|word-authoring-files|\?download=1/);
  assert.match(html,/完整解压并保留目录结构/);
  for(const status of ['queued','running','failed','needs_revision','paused']){
    const pending=renderWordAuthoring(sampleJob({status}),{esc});
    assert.doesNotMatch(pending,/data-course-action="go-narration"/,status);
    assert.doesNotMatch(pending,/data-course-action="go-review"/,status);
  }
});
test('success after revision records the third stage as completed',()=>{
  const result=wordAuthoringStages(sampleJob({revision_performed:true}));assert.equal(result[2].status,'done');assert.equal(result[2].detail,'修订与复核完成');
});
test('all terminal states end active polling eligibility',()=>{
  for(const status of ['succeeded','failed','cancelled','interrupted','needs_revision','paused'])assert.equal(wordAuthoringIsActive({status}),false,status);
  for(const status of ['submitting','queued','running'])assert.equal(wordAuthoringIsActive({status}),true,status);
});
test('running status shows 教学智能体 heading while stages describe actual production, review or revision stage',()=>{
  for(const [stage,label] of Object.entries({making:'制作进行中',reviewing:'正在质量审核',revising:'正在修订',rechecking:'正在复核'})){
    const html=renderWordAuthoring(sampleJob({status:'running',stage}),{esc});
    assert.match(html,/role="status"><strong>教学智能体<\/strong>/);
    assert.equal(wordAuthoringStages({status:'running',stage}).find(item=>item.status==='active').detail,label);
  }
  assert.match(renderWordAuthoring(sampleJob({status:'running',stage:'making',pause_requested:true}),{esc}),/role="status"><strong>正在暂停…<\/strong>/);
  assert.match(renderWordAuthoring(sampleJob({status:'succeeded'}),{esc}),/role="status"><strong>审核通过，可以使用<\/strong>/);
  assert.match(renderWordAuthoring(sampleJob({status:'failed',stage:'making'}),{esc}),/role="status"><strong>任务未完成<\/strong>/);
});
test('all required review checks use Chinese labels and expose escaped evidence',()=>{
  const checks=[
    {id:'source_coverage',evidence:'evidence/read_docx/coverage.json'},
    {id:'formulas',evidence:{message:'原式与规范源已逐式核对',path:'evidence/read_docx/formulas.json'}},
    {id:'word_render',evidence:['evidence/render_docx/page-1.json','evidence/render_docx/page-2.json']},
    {id:'web_runtime',evidence:{paths:['evidence/browser/site.json']}},
    {id:'labs_runtime',evidence:'<实验运行记录>'}
  ].map(item=>({...item,status:'passed'}));
  const html=renderWordAuthoring(sampleJob({review:{checks}}),{esc});
  for(const label of ['教材内容覆盖','公式保真与一致性','Word 排版与可编辑性','网页交互与运行','Python 实验运行'])assert.ok(html.includes(label),label);
  assert.match(html,/核验依据：evidence\/read_docx\/coverage.json/);assert.match(html,/原式与规范源已逐式核对；evidence\/read_docx\/formulas.json/);
  assert.match(html,/page-1.json；evidence\/render_docx\/page-2.json/);assert.match(html,/&lt;实验运行记录&gt;/);assert.doesNotMatch(html,/<实验运行记录>/);
});
test('usage aggregates actual mixed token field aliases',()=>{
  const html=renderWordAuthoring(sampleJob({usage:[{prompt_tokens:20,completion_tokens:4},{input_tokens:8,output_tokens:3},{reused_checkpoint:true}]}),{esc});
  assert.match(html,/本次教学智能体用量：输入 28 \/ 输出 7 tokens/);assert.doesNotMatch(html,/QMD|word_to_qmd|DSH/i);
});
test('source titles, filenames and status details are escaped',()=>{
  const html=renderWordAuthoring(sampleJob({status:'needs_revision',detail:'<script>bad()</script>',artifacts:[{kind:'lesson',name:'<教案>.docx',path:'Word/教案.docx'}]}),{esc,title:'<教材>'});
  assert.match(html,/&lt;教材&gt;/);assert.match(html,/&lt;教案&gt;/);assert.doesNotMatch(html,/<script>bad/);
});
test('preview is offered only for a scoped preview token URL',()=>{
  assert.match(renderWordAuthoring(sampleJob(),{esc}),/data-word-action="preview"/);
  for(const url of ['https://example.com/','//example.com/','/api/v1/word-authoring/jobs/job-1/files/site/index.html','/api/v1/word-authoring/preview/token/../inputs/book.docx']){
    assert.doesNotMatch(renderWordAuthoring(sampleJob({preview_url:url}),{esc}),/data-word-action="preview"/,url);
  }
});
test('retained unapproved download paths preserve non-ASCII names without raw markup',()=>{
  const html=renderWordAuthoring(sampleJob({status:'needs_revision'}),{esc});
  assert.match(html,/files\/Word\/%E6%95%99%E6%A1%88.docx\?download=1/);assert.match(html,/jobs\/job-1\/bundle/);
});
test('large site dependency lists are hidden on success and stay bounded during recovery',()=>{
  const artifacts=Array.from({length:2000},(_,index)=>({kind:'site',name:`module${index}.js`,path:`site/vendor/module${index}.js`}));
  artifacts.unshift({kind:'lesson',name:'教案.docx',path:'Word/教案.docx'});
  const html=renderWordAuthoring(sampleJob({artifacts}),{esc});
  assert.doesNotMatch(html,/module\d+\.js|教案\.docx|word-authoring-results|另有 \d+ 个配套文件/);assert.ok(html.length<15000);
  assert.match(renderWordAuthoring(sampleJob({status:'needs_revision',artifacts}),{esc}),/另有 2000 个配套文件/);
});
test('creation carries confirmed source, requirements and revision lineage',async()=>{
  const fixture=controllerFixture({api:path=>path.endsWith('/capabilities')?{ready:true}:sampleJob({status:'queued',stage:'making'})});
  await fixture.controller.start({previousJobId:'job-0',revisionRequest:'补充例题'});
  const create=fixture.calls.find(call=>call.path==='/word-authoring/jobs');assert.equal(create.options.method,'POST');
  assert.deepEqual(create.options.body,{source_document_id:'source-1',authoring_requirements:'面向本科生',revision_request:'补充例题',previous_job_id:'job-0',retry_job_id:null});
  assert.equal(fixture.state.wordAuthoringActive,true);fixture.controller.stop();
});
test('a stopped task can retry using its checkpoint job id',async()=>{
  const fixture=controllerFixture({job:sampleJob({status:'failed',stage:'making'}),api:path=>path.endsWith('/capabilities')?{ready:true}:sampleJob({status:'queued',stage:'making'})});
  await fixture.button('retry').onclick();
  assert.equal(fixture.calls.find(call=>call.path==='/word-authoring/jobs').options.body.retry_job_id,'job-1');fixture.controller.stop();
});
test('preview iframe keeps the generated site in a unique origin sandbox',async()=>{
  const fixture=controllerFixture();await fixture.button('preview').onclick();
  const html=fixture.dialogContent[0].body;assert.match(html,/sandbox="allow-scripts allow-downloads"/);assert.doesNotMatch(html,/allow-same-origin/);assert.match(html,/preview\/sample_token/);
});

test('completed Word preview awaits the shared course and explanation loader',async()=>{
  let resolvePreview;
  const fixture=controllerFixture({onPreview:()=>new Promise(resolve=>resolvePreview=resolve)});
  const button=fixture.button('preview'),pending=button.onclick();
  assert.equal(button.disabled,true);assert.equal(fixture.dialogContent.length,0);
  resolvePreview();await pending;assert.equal(button.disabled,false);
});

test('shared preview failures reach the existing error notification',async()=>{
  const fixture=controllerFixture({onPreview:async()=>{throw Error('讲解预览暂时不可用');}});
  await fixture.button('preview').onclick();
  assert.deepEqual(fixture.messages,[{message:'讲解预览暂时不可用',error:true}]);
  assert.equal(fixture.dialogContent.length,0);
});

test('unapproved artifact preview does not prepare a course or load confirmed explanations',async()=>{
  let sharedCalls=0;
  const fixture=controllerFixture({job:sampleJob({status:'needs_revision'}),onPreview:()=>sharedCalls++});
  await fixture.button('preview').onclick();
  assert.equal(sharedCalls,0);assert.match(fixture.dialogContent[0].body,/sandbox="allow-scripts allow-downloads"/);
});
test('empty teacher revision is rejected before sending a model task',async()=>{
  const fixture=controllerFixture();await fixture.button('revise').onclick();
  assert.equal(fixture.calls.length,0);assert.match(fixture.messages[0].message,/填写具体修改要求/);
});
test('cancel posts to the current task and preserves its response',async()=>{
  const fixture=controllerFixture({job:sampleJob({status:'running',stage:'making'}),api:()=>sampleJob({status:'cancelled',stage:'making'})});
  await fixture.button('cancel').onclick();assert.equal(fixture.calls[0].path,'/word-authoring/jobs/job-1/cancel');assert.equal(fixture.calls[0].options.method,'POST');assert.equal(fixture.state.wordAuthoringJob.status,'cancelled');fixture.controller.stop();
});
test('a read finishing after a source switch cannot overwrite the new source',async()=>{
  let resolveRead;
  const fixture=controllerFixture({job:sampleJob({status:'running',stage:'reviewing'}),api:()=>new Promise(resolve=>resolveRead=resolve)});
  const pending=fixture.controller.refresh();
  fixture.state={sourceDocumentId:'source-2',wordAuthoringJob:sampleJob({job_id:'job-2',status:'running',stage:'making'})};
  resolveRead(sampleJob());await pending;
  assert.equal(fixture.state.wordAuthoringJob.job_id,'job-2');assert.equal(fixture.updates.length,0);fixture.controller.stop();
});
test('invalidating an in-flight read prevents same-source stale updates',async()=>{
  let resolveRead;
  const fixture=controllerFixture({api:()=>new Promise(resolve=>resolveRead=resolve)});const pending=fixture.controller.refresh();
  fixture.controller.stop();resolveRead(sampleJob({status:'failed'}));await pending;
  assert.equal(fixture.state.wordAuthoringJob.status,'succeeded');assert.equal(fixture.updates.length,0);
});
test('transient polling failure leaves the backend task active and visible',async()=>{
  const fixture=controllerFixture({job:sampleJob({status:'running',stage:'making'}),api:()=>{throw Error('连接暂时不可用')}});
  await fixture.controller.refresh();assert.equal(fixture.state.wordAuthoringJob.status,'running');assert.match(fixture.controller.render(),/后台任务不会因此停止/);fixture.controller.stop();
});
test('readiness failure prevents new task creation',async()=>{
  const fixture=controllerFixture({api:()=>({ready:false})});await assert.rejects(fixture.controller.start(),/尚未就绪/);
  assert.equal(fixture.calls.filter(call=>call.path==='/word-authoring/jobs').length,0);fixture.controller.stop();
});

test('missing project metadata is shown as a server dependency issue and refresh can unblock creation',async()=>{
  let capability={ready:false,network_verified:false,
    missing_configuration:['DSH / MCP Node 依赖（按 package.json 锁定版本）'],
    checks:{dsh_packages:{ready:false,missing:['package.json dependencies'],label:'DSH / MCP Node 依赖（按 package.json 锁定版本）'},dsh_configuration:{ready:true}}};
  const fixture=controllerFixture({api:path=>path.endsWith('/capabilities')?capability:sampleJob({status:'queued',stage:'making'})});
  await fixture.controller.checkCapabilities();
  assert.match(fixture.controller.capabilityPanel(),/服务器项目依赖清单 package\.json 缺失或无效/);
  assert.doesNotMatch(fixture.controller.capabilityPanel(),/请检查 DSH 配置/);
  await assert.rejects(fixture.controller.start(),/服务器项目依赖清单 package\.json 缺失或无效/);
  assert.equal(fixture.calls.filter(call=>call.path==='/word-authoring/jobs').length,0);
  capability={ready:true,network_verified:false,missing_configuration:[]};
  await fixture.controller.checkCapabilities();
  assert.match(fixture.controller.capabilityPanel(),/本地依赖检查通过/);
  assert.match(wordReadinessMessage(capability),/实际生成时仍需验证/);
  await fixture.controller.start();
  assert.equal(fixture.calls.filter(call=>call.path==='/word-authoring/jobs').length,1);
  fixture.controller.stop();
});

test('progress uses server values without inventing batch counts or elapsed progress',()=>{
  const job=sampleJob({status:'paused',stage:'reviewing',progress:37,completed_stages:1,total_stages:3});
  assert.deepEqual(wordAuthoringProgress(job),{completed:1,total:3,percent:37});
  const html=renderWordAuthoring(job,{esc});
  assert.match(html,/class="generation-progress-track"/);assert.match(html,/aria-valuenow="37.0"/);
  assert.match(html,/width:37.0%/);assert.match(html,/width:min\(550px,100%\);height:12px/);
  assert.match(html,/计划完成度 37.0% · 已完成 1 \/ 3 阶段/);assert.doesNotMatch(html,/已完成.*批/);
  assert.deepEqual(wordAuthoringProgress({status:'running',stage:'making'}),{completed:0,total:3,percent:0});
  assert.deepEqual(wordAuthoringProgress({status:'running',stage:'reviewing'}),{completed:1,total:3,percent:33});
  assert.deepEqual(wordAuthoringProgress({status:'running',stage:'rechecking'}),{completed:2,total:3,percent:67});
  assert.deepEqual(wordAuthoringProgress(sampleJob()),{completed:3,total:3,percent:100});
});

test('checkpoint progress keeps one decimal in its label, bar width and accessibility value',()=>{
  const job=sampleJob({status:'running',stage:'making',progress:42.7,progress_basis:'checkpoints',completed_stages:0});
  assert.equal(wordAuthoringProgress(job).percent,42.7);
  const html=renderWordAuthoring(job,{esc});
  assert.match(html,/计划完成度 42.7% · 已完成 0 \/ 3 阶段/);
  assert.match(html,/aria-valuenow="42.7"/);assert.match(html,/width:42.7%/);
  assert.equal(wordAuthoringProgress({...job,progress:42.74}).percent,42.7);
  assert.equal(wordAuthoringProgress({...job,progress:-3}).percent,0);
  assert.equal(wordAuthoringProgress({...job,progress:103}).percent,100);
  assert.match(renderWordAuthoring({...job,progress:0},{esc}),/计划完成度 0.0%/);
  assert.match(renderWordAuthoring({...job,status:'succeeded',progress:100},{esc}),/计划完成度 100.0%/);
});

test('a zero-percent job still exposes real runtime activity without inventing progress',()=>{
  const job=sampleJob({status:'running',stage:'making',progress:0,runtime_activity:{
    label:'正在读取 Word 教材',model_response_count:2,tool_call_count:3,tool_completed_count:2,last_activity_at:'2026-10-21T12:30:00+00:00'
  }});
  const html=renderWordAuthoring(job,{esc,lastCheckedAt:'20:31:00'});
  assert.match(html,/当前动作：正在读取 Word 教材/);assert.match(html,/智能体响应 2 次/);
  assert.match(html,/智能体已完成 2 次（已发起 3 次）/);assert.match(html,/计划完成度 0.0%/);
  assert.match(html,/最近实际活动：<time datetime="2026-10-21T12:30:00\+00:00">/);
  assert.match(html,/最近检查：20:31:00/);
  assert.equal(renderWordAuthoring(job,{esc,lastCheckedAt:'20:32:00'}).match(/最近实际活动：[\s\S]*?<\/time>/)[0],html.match(/最近实际活动：[\s\S]*?<\/time>/)[0]);
});

test('paused and failed jobs preserve progress and describe activity as stopped',()=>{
  for(const status of ['paused','failed','cancelled','interrupted','needs_revision']){
    const html=renderWordAuthoring(sampleJob({status,stage:'making',progress:28.4,runtime_activity:{label:'正在生成 Word 教案',model_response_count:4}}),{esc});
    assert.match(html,/停止前动作：生成 Word 教案/);assert.doesNotMatch(html,/当前动作：|正在生成 Word 教案/);
    assert.match(html,/计划完成度 28.4%/);
  }
});

test('runtime labels and timestamps cannot introduce markup and invalid counters stay hidden',()=>{
  const html=renderWordAuthoring(sampleJob({status:'running',stage:'making',runtime_activity:{
    label:'<img src=x onerror=bad()>',last_activity_at:'<script>bad()</script>',model_response_count:'<script>',tool_call_count:-1,tool_completed_count:NaN
  }}),{esc});
  assert.match(html,/当前动作：&lt;img src=x onerror=bad\(\)&gt;/);
  assert.doesNotMatch(html,/<img|<script>|最近实际活动：|模型响应|工具已|智能体响应|智能体已/);
  assert.doesNotMatch(renderWordAuthoring(sampleJob({status:'failed',stage:'making'}),{esc,lastCheckedAt:'20:30:00'}),/最近实际活动：|当前动作：/);
});

test('active jobs keep polling every two seconds during a long generation',async()=>{
  const originalSet=globalThis.setTimeout,originalClear=globalThis.clearTimeout,hidden=document.hidden;
  const delays=[];let fixture;
  globalThis.setTimeout=(callback,delay)=>{delays.push(delay);return delays.length;};
  globalThis.clearTimeout=()=>{};document.hidden=false;
  try{
    fixture=controllerFixture({job:sampleJob({status:'running',stage:'making',progress:12.3})});
    await fixture.controller.resume(fixture.state.wordAuthoringJob);
    for(let index=0;index<65;index++)await fixture.controller.refresh();
    assert.equal(delays.length,66);assert.ok(delays.every(delay=>delay===2000));
    assert.equal(fixture.state.wordAuthoringJob.progress,12.3);
  }finally{fixture?.controller.stop();globalThis.setTimeout=originalSet;globalThis.clearTimeout=originalClear;document.hidden=hidden;}
});

test('unfinished tasks keep the three original controls and active work offers pause',()=>{
  for(const status of ['running','paused','failed']){
    const html=renderWordAuthoring(sampleJob({status,stage:'making'}),{esc});
    assert.ok(html.indexOf('>刷新任务</button>')<html.indexOf('>返回目录调整范围</button>'));
    assert.ok(html.indexOf('>返回目录调整范围</button>')<html.indexOf('>重试当前步骤</button>'));
    assert.doesNotMatch(html,/data-word-action="cancel"/);
    if(status==='running'){
      assert.match(html,/data-word-action="scope" disabled/);assert.match(html,/data-word-action="retry" disabled/);
      assert.match(html,/data-word-action="pause">暂停生成/);
    }
    if(status==='paused'){
      assert.match(html,/data-word-action="continue">继续生成/);assert.doesNotMatch(html,/data-word-action="pause"/);
      assert.match(html,/已完成的阶段已保留/);assert.doesNotMatch(html,/word-authoring-revision"/);
      assert.equal(wordAuthoringStages({status,stage:'making'})[0].status,'stopped');
    }
  }
});

test('pause posts once and disables repeated pending pause requests',async()=>{
  const fixture=controllerFixture({job:sampleJob({status:'running',stage:'making'}),api:()=>sampleJob({status:'running',stage:'making',pause_requested:true})});
  await fixture.button('pause').onclick();await fixture.button('pause').onclick();
  assert.equal(fixture.calls.length,1);assert.equal(fixture.calls[0].path,'/word-authoring/jobs/job-1/pause');assert.equal(fixture.calls[0].options.method,'POST');
  assert.match(fixture.controller.render(),/data-word-action="pause" disabled>正在暂停…/);
  fixture.controller.stop();
});

test('continue resumes a paused job through its checkpoint lineage',async()=>{
  const fixture=controllerFixture({job:sampleJob({status:'paused',stage:'reviewing'}),api:path=>path.endsWith('/capabilities')?{ready:true}:sampleJob({status:'queued',stage:'reviewing'})});
  await fixture.button('continue').onclick();
  const create=fixture.calls.find(call=>call.path==='/word-authoring/jobs');assert.equal(create.options.body.retry_job_id,'job-1');
  assert.equal(fixture.state.wordAuthoringJob.status,'queued');fixture.controller.stop();
});

test('an active job cannot navigate scope or create a competing retry',async()=>{
  const fixture=controllerFixture({job:sampleJob({status:'running',stage:'making'})});
  await fixture.button('scope').onclick();await fixture.button('retry').onclick();
  assert.equal(fixture.calls.length,0);assert.equal(fixture.state.scopeOpened,undefined);fixture.controller.stop();
});

test('an older in-flight refresh cannot undo a successful pause',async()=>{
  let resolveRead;
  const fixture=controllerFixture({job:sampleJob({status:'running',stage:'making'}),api:(path,options)=>options?.method==='POST'?sampleJob({status:'paused',stage:'making'}):new Promise(resolve=>resolveRead=resolve)});
  const pending=fixture.controller.refresh();await fixture.button('pause').onclick();resolveRead(sampleJob({status:'running',stage:'making'}));await pending;
  assert.equal(fixture.state.wordAuthoringJob.status,'paused');fixture.controller.stop();
});

test('last checked time appears only after a real status response',async()=>{
  const fixture=controllerFixture({job:sampleJob({status:'running',stage:'making'})});
  assert.doesNotMatch(fixture.controller.render(),/最近检查：/);await fixture.controller.refresh();
  assert.match(fixture.controller.render(),/最近检查：\d{2}:\d{2}:\d{2}/);fixture.controller.stop();
});

test('stale poll responses with older version or timestamp never overwrite newer state',async()=>{
  assert.equal(isStaleJobUpdate({job_id:'j1',status:'running',status_version:5},{job_id:'j1',status:'running',status_version:4}),true);
  assert.equal(isStaleJobUpdate({job_id:'j1',status:'running',status_version:5},{job_id:'j1',status:'running',status_version:6}),false);
  assert.equal(isStaleJobUpdate({job_id:'j1',status:'running',updated_at:'2026-12-08T12:00:10Z'},{job_id:'j1',status:'running',updated_at:'2026-12-08T12:00:05Z'}),true);
  let resolveFirst,resolveSecond,callCount=0;
  const fixture=controllerFixture({
    job:sampleJob({status:'running',stage:'reviewing',progress:55.0,status_version:2,updated_at:'2026-12-08T12:00:02Z'}),
    api:()=>++callCount===1?new Promise(r=>resolveFirst=r):new Promise(r=>resolveSecond=r),
  });
  const first=fixture.controller.refresh();
  const second=fixture.controller.refresh({manual:true});
  resolveSecond(sampleJob({status:'running',stage:'rechecking',revision_round:1,progress:78.5,status_version:4,updated_at:'2026-12-08T12:00:10Z'}));
  await second;
  assert.equal(fixture.state.wordAuthoringJob.progress,78.5);
  resolveFirst(sampleJob({status:'running',stage:'reviewing',progress:55.0,status_version:3,updated_at:'2026-12-08T12:00:04Z'}));
  await first;
  assert.equal(fixture.state.wordAuthoringJob.progress,78.5);
  assert.equal(fixture.state.wordAuthoringJob.stage,'rechecking');
  fixture.controller.stop();
});

test('poll timeout preserves progress and timestamp, backs off, and recovers cleanly',async()=>{
  const originalSet=globalThis.setTimeout,originalClear=globalThis.clearTimeout,hidden=document.hidden;
  const delays=[];let fail=false,fixture;
  globalThis.setTimeout=(cb,d)=>{delays.push(d);return delays.length;};
  globalThis.clearTimeout=()=>{};document.hidden=false;
  try{
    fixture=controllerFixture({
      job:sampleJob({status:'running',stage:'rechecking',revision_round:2,progress:71.8,pending_review_items:3}),
      api:()=>{if(fail)throw Error('请求超时');return sampleJob({status:'running',stage:'rechecking',revision_round:2,progress:71.8,pending_review_items:3});},
    });
    await fixture.controller.refresh();
    fail=true;
    await fixture.controller.refresh();
    await fixture.controller.refresh();
    await fixture.controller.refresh();
    const html=fixture.controller.render();
    assert.match(html,/word-authoring-poll-notice/);
    assert.match(html,/计划完成度 71\.8%/);
    assert.match(html,/第 2 轮复核 · 3 项待处理/);
    assert.match(html,/已保留上次有效进度/);
    assert.deepEqual(delays,[2000,2000,4000,8000]);
    fail=false;
    await fixture.controller.refresh();
    assert.equal(delays.at(-1),2000);
    assert.doesNotMatch(fixture.controller.render(),/word-authoring-poll-notice/);
  }finally{fixture?.controller.stop();globalThis.setTimeout=originalSet;globalThis.clearTimeout=originalClear;document.hidden=hidden;}
});

test('stage 3 rechecking keeps completed stages done and shows round and pending count',()=>{
  const job=sampleJob({status:'running',stage:'rechecking',revision_round:2,review:{issues:[{message:'公式缺符号'},{message:'图表无图例'}]}});
  const stages=wordAuthoringStages(job);
  assert.deepEqual(stages.map(s=>s.status),['done','done','active']);
  assert.equal(stages[2].detail,'第 2 轮复核 · 2 项待处理');
  const html=renderWordAuthoring(job,{esc});
  assert.match(html,/第 2 轮复核 · 2 项待处理/);
});

test('worker lease expiry unconfirmed interruption surfaces no-auto-replay guidance',()=>{
  const html=renderWordAuthoring(sampleJob({status:'interrupted',stage:'revising',execution_unconfirmed:true,error_message:'执行器已中断，成果与检查点已保留；可手动继续。'}),{esc});
  assert.match(html,/执行器租约已超时且旧进程状态未确认/);
  assert.match(html,/不会自动重放付费请求/);
});

test('409 active job conflict reconnects to the existing running job without duplicating',async()=>{
  const existing=sampleJob({job_id:'job-existing',status:'running',stage:'reviewing',progress:48.0});
  const fixture=controllerFixture({
    job:null,
    api:(path,options)=>{
      if(path.endsWith('/capabilities'))return {ready:true};
      if(path==='/word-authoring/jobs'&&options?.method==='POST')throw Object.assign(new Error('已有制作任务运行中'),{status:409,code:'WORD_JOB_ACTIVE'});
      if(path==='/source-documents/source-1/word-authoring')return {job:existing};
      return existing;
    },
  });
  await fixture.controller.start();
  assert.equal(fixture.state.wordAuthoringJob.job_id,'job-existing');
  assert.equal(fixture.state.wordAuthoringActive,true);
  fixture.controller.stop();
});

test('all teacher-facing authoring states avoid exposing DSH and normalize legacy DSH labels',()=>{
  const runningHtml=renderWordAuthoring(sampleJob({
    status:'running',stage:'making',detail:'',
    runtime_activity:{label:'正在初始化 DSH 制作环境',model_response_count:7,tool_call_count:10,tool_completed_count:9,last_activity_at:'2026-12-22T06:12:30+00:00'}
  }),{esc});
  assert.match(runningHtml,/role="status"><strong>教学智能体<\/strong>/);
  assert.match(runningHtml,/教学智能体将依据已确认的 Word 范围和 v12 规则制作、审核并按需修订。/);
  assert.match(runningHtml,/当前动作：正在初始化教学智能体制作环境/);
  assert.match(runningHtml,/智能体响应 7 次 · 智能体已完成 9 次（已发起 10 次）/);
  assert.doesNotMatch(runningHtml,/\bDSH\b/i);

  const callsOnlyHtml=renderWordAuthoring(sampleJob({
    status:'running',stage:'making',
    runtime_activity:{label:'DSH 正在处理下一步制作任务',tool_call_count:3}
  }),{esc});
  assert.match(callsOnlyHtml,/智能体已发起 3 次/);
  assert.match(callsOnlyHtml,/当前动作：教学智能体正在处理下一步制作任务/);
  assert.doesNotMatch(callsOnlyHtml,/\bDSH\b/i);

  const reviewHtml=renderWordAuthoring(sampleJob({
    status:'needs_revision',stage:'rechecking',
    usage:{input_tokens:248797,output_tokens:190621},
    error_message:'DSH 制作超时，请重试',
    detail:'工具返回问题，等待 DSH 处理'
  }),{esc});
  assert.match(reviewHtml,/本次教学智能体用量：输入 248,797 \/ 输出 190,621 tokens/);
  assert.match(reviewHtml,/告诉教学智能体需要怎样修改/);
  assert.match(reviewHtml,/教学智能体制作超时，请重试/);
  assert.match(reviewHtml,/工具返回问题，等待教学智能体处理/);
  assert.doesNotMatch(reviewHtml,/\bDSH\b/i);

  const readiness=wordReadinessMessage({ready:false,missing_configuration:['DSH 模型配置/凭据未就绪','DSH / MCP Node 依赖']});
  assert.match(readiness,/教学智能体模型配置\/凭据未就绪/);
  assert.match(readiness,/教学智能体 \/ MCP Node 依赖/);
  assert.doesNotMatch(readiness,/\bDSH\b/i);
});
