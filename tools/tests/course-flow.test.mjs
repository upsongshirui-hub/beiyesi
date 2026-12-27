import test from 'node:test';
import assert from 'node:assert/strict';
import {createCourseFlow,narrationImpactNotice,wordImprovementRequest} from '../../web/course-flow.js';

const esc=value=>String(value??'').replace(/[&<>"']/g,char=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));
// 浏览器里 textarea 的 .value 是解码后的文本；harness 直接从 innerHTML 里抠内容，
// 必须自己解码，否则会把未修改的块误判成"内容变了"。
const unescapeHtml=value=>String(value??'').replace(/&lt;/g,'<').replace(/&gt;/g,'>').replace(/&quot;/g,'"').replace(/&#39;/g,"'").replace(/&amp;/g,'&');
const presetFixtures=[{id:'undergrad-standard',label:'本科 · 常规（默认）',audience:'本科生 · 常规',difficulty:'standard',resource_target:{min:12,max:24},default:true},{id:'undergrad-intro',label:'本科 · 入门（解释优先）',audience:'本科生 · 入门',difficulty:'intro',resource_target:{min:8,max:16},default:false}];
const readyCapabilities={default_pipeline_version:'design-review-v1',qmd_generation_ready:true,resource_generation_ready:true,network_verified:false,providers:{gpt:{configured:true,model:'GPT model'},deepseek:{configured:true,model:'DeepSeek model'}},generation_presets:presetFixtures,default_preset_id:'undergrad-standard'};

function harness(t,{source,job,record={},sources=[],result={resources:[]},capabilities=readyCapabilities,reviewDraft={},installed={},installError=null,classrooms=[],apiOverride}){
  let currentJob=job,currentResult=result,currentCapabilities=capabilities,html='',buttons=[],sourceButtons=[],inputs=[],outlineInputs=[],scopes=[],dryInput=null,presetSelect=null,publishPublicInput=null,publishClassInputs=[],dirRenameInputs=[],dirTitleInput=null,tableCells=[],formulaTextareas=[],editResourceButtons=[],blockRunnableInputs=[],draftItemInputs=[],reviewAckInputs=[],dialogActionButtons=[],nextTimer=0,downloaded=null,stored=record===null?null:{sourceId:'source',...record};
  const timers=new Map(),events=new Map(),requests=[],notices=[],dialogs=[];
  const globals={window:{addEventListener:(type,callback)=>events.set(type,callback),removeEventListener:type=>events.delete(type),dispatchEvent(){}},
    history:{replaceState(){}},location:{hash:''},HashChangeEvent:class{},
    sessionStorage:{getItem:()=>JSON.stringify(stored),setItem:(_key,value)=>{stored=JSON.parse(value);},removeItem:()=>{stored=null;}},
    setTimeout:callback=>{timers.set(++nextTimer,callback);return nextTimer;},clearTimeout:id=>timers.delete(id),
    document:{hidden:false,addEventListener:(type,callback)=>events.set(type,callback),removeEventListener:type=>events.delete(type),createElement:()=>({click(){requests.push({path:'download'});},remove(){}}),body:{append(){}}},
    URL:{createObjectURL:blob=>{downloaded=blob;return 'blob:test';},revokeObjectURL(){}},
  };
  const previous=Object.fromEntries(Object.keys(globals).map(key=>[key,Object.getOwnPropertyDescriptor(globalThis,key)]));
  for(const [key,value] of Object.entries(globals))Object.defineProperty(globalThis,key,{value,configurable:true,writable:true});
  t.after(()=>{for(const [key,descriptor] of Object.entries(previous)){if(descriptor)Object.defineProperty(globalThis,key,descriptor);else delete globalThis[key];}});
  const content={
    get innerHTML(){return html;},
    set innerHTML(value){html=value;buttons=[...value.matchAll(/data-course-action="([^"]+)"/g)].map(match=>({dataset:{courseAction:match[1]},disabled:false}));
      sourceButtons=[...value.matchAll(/data-source-id="([^"]+)"/g)].map(match=>({dataset:{sourceId:match[1]},disabled:false}));
      inputs=[...value.matchAll(/data-qmd-index="(\d+)"[^>]*>([\s\S]*?)<\/textarea>/g)].map(match=>({dataset:{qmdIndex:match[1]},value:unescapeHtml(match[2]),addEventListener(type,callback){this['on'+type]=callback;}}));
      tableCells=[...value.matchAll(/data-table-cell="([^"]+)"[^>]*>([\s\S]*?)<\/textarea>/g)].map(match=>({dataset:{tableCell:match[1]},value:unescapeHtml(match[2]),addEventListener(type,callback){this['on'+type]=callback;}}));
      formulaTextareas=[...value.matchAll(/data-formula-latex="([^"]+)"[^>]*>([\s\S]*?)<\/textarea>/g)].map(match=>({dataset:{formulaLatex:match[1]},value:unescapeHtml(match[2]),addEventListener(type,callback){this['on'+type]=callback;}}));
      editResourceButtons=[...value.matchAll(/data-edit-resource="(\d+)"/g)].map(match=>({dataset:{editResource:match[1]},onclick:null}));
      const fields=[...value.matchAll(/<input\b[^>]*>/g)].map(match=>{const attrs=Object.fromEntries([...match[0].matchAll(/([\w-]+)="([^"]*)"/g)].map(attr=>[attr[1],attr[2]]));
        // 通用地把 data-* 映射成 dataset，测试才能驱动任意带 data 属性的控件。
        const dataset=Object.fromEntries(Object.entries(attrs).filter(([key])=>key.startsWith('data-')).map(([key,val])=>[key.slice(5).replace(/-(\w)/g,(_,char)=>char.toUpperCase()),val]));
        if(/\sdata-publish-classroom(?:\s|>)/.test(match[0]))dataset.publishClassroom=attrs.value;
        return {...attrs,checked:/\schecked(?:\s|>)/.test(match[0]),disabled:/\sdisabled(?:\s|>)/.test(match[0]),dataset,addEventListener(type,callback){this['on'+type]=callback;}};});
      outlineInputs=fields.filter(input=>input.dataset.outlineIndex!==undefined);scopes=fields.filter(input=>input.name==='course-scope');dryInput=fields.find(input=>input.id==='dry-run')||null;publishPublicInput=fields.find(input=>input.id==='publish-public')||null;publishClassInputs=fields.filter(input=>input.dataset.publishClassroom!==undefined);dirRenameInputs=fields.filter(input=>input.dataset.dirRename!==undefined);dirTitleInput=fields.find(input=>input.id==='dir-new-title')||null;blockRunnableInputs=fields.filter(input=>input.dataset.blockRunnable!==undefined);draftItemInputs=fields.filter(input=>input.dataset.draftItem!==undefined);reviewAckInputs=fields.filter(input=>input.dataset.reviewAcknowledge!==undefined);
      // 生成预设是 <select>（不是 <input>），单独解析；option 的 selected 决定初值。
      const presetMatch=/<select[^>]*id="generation-preset"[^>]*>([\s\S]*?)<\/select>/.exec(value);
      presetSelect=presetMatch?(()=>{const options=[...presetMatch[1].matchAll(/<option value="([^"]*)"([^>]*)>([\s\S]*?)<\/option>/g)].map(item=>({value:item[1],selected:/(^|\s)selected(\s|$)/.test(item[2]),label:unescapeHtml(item[3])}));return {options,value:(options.find(item=>item.selected)||options[0]||{}).value||''};})():null;},
    querySelector:selector=>selector==='#dry-run'?dryInput:selector==='#generation-preset'?presetSelect:selector==='#publish-public'?publishPublicInput:selector==='#dir-new-title'?dirTitleInput:selector==='[name="course-scope"]:checked'?scopes.find(input=>input.checked):null,
    querySelectorAll:selector=>selector==='[data-course-action]'?buttons:selector==='[data-source-id]'?sourceButtons:selector==='[data-qmd-index]'||selector==='[data-qmd-index],#editor-goals,#editor-chapter-title'?inputs:selector==='[data-outline-index]'?outlineInputs:selector==='[data-publish-classroom]'?publishClassInputs:selector==='[data-dir-rename]'?dirRenameInputs:selector==='[data-block-runnable]'?blockRunnableInputs:selector==='[data-draft-item]'?draftItemInputs:selector==='[data-review-acknowledge]'?reviewAckInputs:selector==='[data-edit-resource]'?editResourceButtons:selector==='[data-table-cell]'?tableCells:selector==='[data-formula-latex]'?formulaTextareas:selector==='[data-formula-preview]'?[]:selector==='[name="course-scope"],[data-outline-index],#dry-run'?[...scopes,...outlineInputs,...(dryInput?[dryInput]:[])]:[],
  };
  const api=async(path,options)=>{
    requests.push({path,...options});
    const overridden=apiOverride?.(path,options);if(overridden!==undefined)return overridden;
    if(path==='/generation-capabilities'){if(currentCapabilities instanceof Error)throw currentCapabilities;return currentCapabilities;}
    if(path==='/source-documents')return {items:sources};
    if(path==='/source-documents/source')return source;
    if(path.endsWith('/word-authoring'))throw Object.assign(new Error('No Word authoring task'),{status:404});
    if(path==='/word-authoring/capabilities')return {ready:true};
    if(path==='/generation-jobs/job'){if(currentJob instanceof Error)throw currentJob;return currentJob;}
    if(path==='/generation-jobs/job/result')return currentResult;
    if(path==='/generation-jobs')return {job_id:'job',status:currentJob?.status||'queued'};
    if(path==='/source-document-versions/source/confirm-outline')return {...baseSource,head_revision_id:'confirmed-revision'};
    if(path==='/source-documents/source/publication')return {publication:null};
    if(path==='/source-documents/source/publish')return {status:'published',title:'Published course',sections:1,version:1,student_url:'/student/kecheng/course'};
    if(path==='/generation-jobs/job/review-draft'){if(options?.method==='POST'){if(installError)throw installError;return {...source,...installed,review_draft_job_id:'job'};}return reviewDraft;}
    if(path==='/resource-revisions/source')return {revision_id:'teacher-revision',blocks:options.body.blocks,qmd_text:options.body.blocks.map(block=>block.content).join('\n')};
    if(path==='/source-documents/source/directory-edit'){
      // 忠实模拟服务端：改名/调层级/删除/新增都落到返回的目录上。
      const body=options?.body||{},renames=body.renames||{},levels=body.levels||{},removed=new Set(body.removed||[]);
      const chapters=(source.source_document&&source.source_document.chapters)||source.chapters||[];
      const kept=chapters.filter(item=>!removed.has(item.id))
        .map(item=>({...item,title:renames[item.id]??item.title,level:levels[item.id]??item.level,selected:true}));
      (body.added||[]).forEach((addition,index)=>kept.push({id:`teacher:added${index}`,title:addition.title,level:1,selected:true,source_anchor:'teacher'}));
      return {outline:kept,removed_node_ids:[...removed],added_node_ids:[],directory_edit:body};
    }
    throw new Error(`Unexpected request ${path}`);
  };
  // 资源编辑对话框需要最小的表单替身：能读 #resource-edit-form、按 data-param 取标量值、
  // 并把校验错误写到 .error-text 上供断言。
  const dialogParamValues={},dialogErrorNode={textContent:''};
  const dialogForm={onsubmit:null,elements:{payload:{value:''},title:{value:''},description:{value:''},message:{value:''}},
    querySelector(selector){
      const param=/^\[data-param="(.+)"\]$/.exec(selector);
      if(param)return {value:dialogParamValues[param[1]]??'',type:'text',checked:false};
      if(selector==='.error-text')return dialogErrorNode;
      if(selector==='[type=submit]')return {disabled:false};
      return null;
    },
    querySelectorAll(){return [];}};
  let dialogButtons=[];
  const dialogBody={html:'',querySelector:selector=>(selector==='form'||selector==='#resource-edit-form')?dialogForm:dialogButtons.find(button=>'#'+button.id===selector)||null,querySelectorAll:selector=>selector==='[data-conflict-action]'?dialogActionButtons:dialogButtons.filter(button=>selector==='[data-draft-restore]'?button.dataset.draftRestore:selector==='[data-source-restore]'?button.dataset.sourceRestore:false),matches:()=>false};
  const flow=createCourseFlow({api,identity:()=>({id:'teacher'}),classrooms:()=>classrooms,content,notify:(message,error)=>notices.push({message,error}),openDialog:(title,body)=>{dialogs.push({title,body});dialogBody.html=body;dialogActionButtons=[...body.matchAll(/data-conflict-action="([^"]+)"/g)].map(match=>({dataset:{conflictAction:match[1]},disabled:false,onclick:null}));dialogButtons=[...body.matchAll(/<button\b([^>]*)>/g)].map(match=>{const attrs=Object.fromEntries([...match[1].matchAll(/([\w-]+)="([^"]*)"/g)].map(part=>[part[1],part[2]]));return {id:attrs.id,dataset:{draftRestore:attrs['data-draft-restore'],sourceRestore:attrs['data-source-restore']},disabled:false};});},dialog:{addEventListener(){},close(){},classList:{add(){},remove(){}}},dialogBody,icon:()=>'',esc});
  return {flow,content,requests,notices,events,dialogs,get downloaded(){return downloaded;},get stored(){return stored;},get scheduledPolls(){return timers.size;},setHidden:value=>{globals.document.hidden=value;},outline:index=>outlineInputs[index],
    resumeSource:async id=>{const button=sourceButtons.find(item=>item.dataset.sourceId===id);assert(button,'recent source exists');await button.onclick();},
    setCapabilities:value=>{currentCapabilities=value;},scope:value=>{const field=scopes.find(input=>input.value===value);assert(field);scopes.forEach(input=>{input.checked=input===field;});field.onchange();},
    select:index=>{const input=outlineInputs[index];assert(input&&!input.disabled);input.checked=!input.checked;input.onchange();},dry:value=>{assert(dryInput);dryInput.checked=value;dryInput.onchange();},
    preset:value=>{assert(presetSelect,'generation preset select exists');presetSelect.value=value;if(presetSelect.onchange)presetSelect.onchange();},
    get presetOptions(){return presetSelect?presetSelect.options:[];},
    get presetValue(){return presetSelect?presetSelect.value:null;},
    setJob:value=>{currentJob=value;},setResult:value=>{currentResult=value;},edit:(index,value)=>{const input=inputs[index];assert(input,'editable block exists');input.value=value;input.oninput();},
    publishPublic:value=>{assert(publishPublicInput,'public audience exists');publishPublicInput.checked=value;},publishClass:value=>{const input=publishClassInputs.find(item=>item.value===value);assert(input,'class audience exists');input.checked=true;},get hash(){return globals.location.hash;},
    poll:async()=>{const entry=[...timers][0];assert(entry,'generation polling is scheduled');timers.delete(entry[0]);await entry[1]();},
    click:async action=>{const button=buttons.find(item=>item.dataset.courseAction===action);assert(button,`missing ${action}`);await button.onclick();},
    dir:(id,value)=>{const input=dirRenameInputs.find(item=>item.dataset.dirRename===id);assert(input,`rename input for ${id}`);input.value=value;input.onchange();},
    dirTitle:value=>{assert(dirTitleInput,'new section title input exists');dirTitleInput.value=value;},
    tableCell:(key,value)=>{const cell=tableCells.find(item=>item.dataset.tableCell===key);assert(cell,`table cell ${key}`);cell.value=value;cell.onchange();},
    formulaLatex:(key,value)=>{const input=formulaTextareas.find(item=>item.dataset.formulaLatex===key);assert(input,`formula input ${key}`);input.value=value;input.onchange();},
    editResource:async index=>{const button=editResourceButtons.find(item=>item.dataset.editResource===String(index));assert(button,`edit button ${index}`);await button.onclick();},
    setParam:(key,value)=>{dialogParamValues[key]=value;},
    setImprovementRequest:value=>{dialogForm.elements.message.value=value;},
    setRunnable:(index,checked)=>{const input=blockRunnableInputs.find(item=>item.dataset.blockRunnable===String(index));assert(input,`runnable toggle ${index}`);input.checked=checked;input.onchange();},
    draftItem:(index,checked)=>{const input=draftItemInputs.find(item=>item.dataset.draftItem===String(index));assert(input,`draft item ${index}`);input.checked=checked;input.onchange();},
    conflict:async action=>{const button=dialogActionButtons.find(item=>item.dataset.conflictAction===action);assert(button,`conflict action ${action}`);await button.onclick();},
    acknowledgeReview:(checked=true)=>{const input=reviewAckInputs[0];assert(input,'review acknowledge checkbox');input.checked=checked;input.onchange();},
    confirmDialog:async id=>{const button=dialogButtons.find(button=>button.id===id);assert(button,`dialog button ${id}`);await button.onclick({currentTarget:button});},
    submitResource:async()=>{assert(dialogForm.onsubmit,'resource form is open');await dialogForm.onsubmit({preventDefault(){},currentTarget:dialogForm});},
    get dialogError(){return dialogErrorNode.textContent;},
    get dialogBodyHtml(){return dialogBody.html;}};
}

const baseSource={source_document:{filename:'chapter.pdf'},qmd:{chapter_title:'chapter',blocks:[{id:'b1',type:'heading',content:'Section',source_refs:['p1']}]}};

const deferred=()=>{let resolve,reject;const promise=new Promise((ok,no)=>{resolve=ok;reject=no;});return {promise,resolve,reject};};

const completedWordJob={job_id:'wa_completed',source_document_id:'source',status:'succeeded',stage:'complete',artifacts:[{kind:'site',path:'site/index.html'}],preview_url:'/api/v1/word-authoring/preview/job_token/site/index.html'};
const wordSource={source_document:{filename:'Word教材.docx'},confirmation:{course_title:'经济数据分析',chapter_title:'第8章8.1',audience:'本科生',learning_objectives:[]}};
const wordCourse={...wordSource,head_revision_id:'word-revision',word_site:{snapshotId:'snapshot',entry:'index.html',sectionAnchors:{word_heading:'section-1'}},qmd:{course_title:'经济数据分析',chapter_title:'第8章8.1',blocks:[{block_id:'word_heading',block_type:'heading',heading_level:2,content:'8.1.1 风险'},{block_id:'word_body',block_type:'paragraph',content:'生成网页中的正文'}]},resources:[]};
const wordEvidence={word_authoring_job_id:'wa_completed',final_review_report:{verdict:'pass',summary:'成果可使用，存在细节提醒。',
  checks:['source_coverage','formulas','word_render','web_runtime','labs_runtime'].map(id=>({id,status:'passed'})),
  issues:[{id:'WORD-LINK',severity:'warning',message:'Word 目录链接需要更新',paths:['output/Word/lesson.docx']},{id:'LAB-TEXT',severity:'warning',message:'实验输出含多余星号',paths:['output/labs/experiment.py']} ]}};
const reviewedWordCourse={...wordCourse,generation_evidence:wordEvidence,warnings:['有 5 个公式未能转成 LaTeX，课件里会显示为线性文本；OMML 原文已保留，请教师逐条核对']};
function wordReviewHarness(t,override=()=>undefined){
  return harness(t,{source:reviewedWordCourse,record:null,apiOverride:(path,options)=>{
    const result=override(path,options);if(result!==undefined)return result;
    if(path==='/source-documents/source/word-authoring')return {job:completedWordJob};
    if(path==='/word-authoring/jobs/wa_completed/prepare-course')return reviewedWordCourse;
    if(path==='/word-authoring/jobs/wa_completed')return completedWordJob;
    if(path==='/word-authoring/jobs')return {...completedWordJob,job_id:'wa_revision',status:'queued',stage:'revising'};
    if(path==='/source-documents/source/narration-sections')return {items:[]};
  }});
}

test('Word review optimization revises the linked completed job with findings, never starts the QMD pipeline',async t=>{
  const h=wordReviewHarness(t);await h.flow.open('source','review');await h.click('improve-course');
  const writes=h.requests.filter(row=>row.method==='POST'&&row.path==='/word-authoring/jobs');
  assert.equal(writes.length,1);assert.equal(writes[0].body.previous_job_id,'wa_completed');
  assert.match(writes[0].body.revision_request,/Word 目录链接需要更新/);assert.match(writes[0].body.revision_request,/output\/labs\/experiment.py/);
  assert(!h.requests.some(row=>row.path==='/generation-jobs'));
  assert.equal(h.hash,'editor');assert.match(h.content.innerHTML,/等待按教师要求修订|正在修订|按需修订与复核/);
  h.flow.leave();
});

test('Word teacher feedback uses the same existing-artifact revision endpoint and preserves the custom request',async t=>{
  const h=wordReviewHarness(t);await h.flow.open('source','review');await h.click('discuss-course');
  assert.match(h.dialogs.at(-1).title,/教学智能体/);assert.doesNotMatch(h.dialogs.at(-1).title,/DSH/i);assert.match(h.dialogBodyHtml,/当前生成的 Word 教案/);assert.doesNotMatch(h.dialogBodyHtml,/DSH/i);
  assert(!h.requests.some(row=>row.method==='POST'&&row.path==='/word-authoring/jobs'));
  h.setImprovementRequest('只修正目录链接，保留实验算法');await h.submitResource();
  const create=h.requests.find(row=>row.method==='POST'&&row.path==='/word-authoring/jobs');
  assert.equal(create.body.previous_job_id,'wa_completed');assert.match(create.body.revision_request,/只修正目录链接，保留实验算法/);
  assert(!h.requests.some(row=>row.path==='/generation-jobs'));h.flow.leave();
});

test('Word review displays the real check record and excludes a covered import-only formula warning',async t=>{
  const h=wordReviewHarness(t);await h.flow.open('source','review');
  assert.match(h.content.innerHTML,/Word 制作与验收/);assert.match(h.content.innerHTML,/5 \/ 5 项检查通过/);
  assert.match(h.content.innerHTML,/Python 实验运行/);assert.match(h.content.innerHTML,/实验输出含多余星号/);
  assert.doesNotMatch(h.content.innerHTML,/有 5 个公式未能转成|0 项核心实验|尚无执行记录|未记录流程/);
});

test('a failed Word optimization request retains the existing publication page and permits retry',async t=>{
  let fail=true;
  const h=wordReviewHarness(t,(path,options)=>{if(path==='/word-authoring/jobs'&&options?.method==='POST'&&fail)return Promise.reject(new Error('制作服务暂时不可用'));});
  await h.flow.open('source','review');await h.click('improve-course');
  assert.equal(h.hash,'review');assert.match(h.content.innerHTML,/发布到学生端/);assert.match(h.notices.at(-1).message,/制作服务暂时不可用/);
  fail=false;await h.click('improve-course');assert.equal(h.hash,'editor');h.flow.leave();
});

test('Word optimization rejects a stale course before creating any paid task',async t=>{
  let changed=false;
  const h=wordReviewHarness(t,path=>path==='/source-documents/source'&&changed?{...reviewedWordCourse,head_revision_id:'newer-revision'}:undefined);
  await h.flow.open('source','review');changed=true;await h.click('improve-course');
  assert(!h.requests.some(row=>row.method==='POST'&&row.path==='/word-authoring/jobs'));
  assert.match(h.notices.at(-1).message,/课件版本已更新/);assert.equal(h.hash,'review');
});

test('Word revision instructions fit the server limit and retain the complete teacher request',()=>{
  const request='教师要求'.repeat(480),evidence={final_review_report:{issues:[{message:'长审核意见'.repeat(3000)}]}};
  const result=wordImprovementRequest(evidence,request);
  assert(result.length<=5000);assert(result.includes(request));assert.match(result,/重新运行相关检查/);
});

test('an approved Word result prepares the same course before entering narration without regeneration',async t=>{
  const h=harness(t,{source:wordSource,apiOverride:path=>path==='/source-documents/source/word-authoring'?{job:completedWordJob}:path==='/word-authoring/jobs/wa_completed/prepare-course'?wordCourse:undefined});
  h.flow.mount('editor');await h.flow.restore();
  assert.match(h.content.innerHTML,/直接预览与发布/);
  assert.match(h.content.innerHTML,/进入智慧讲解agent/);
  await h.click('go-narration');
  assert.equal(h.hash,'studio');
  const prepared=h.requests.filter(request=>request.path.endsWith('/prepare-course'));
  assert.equal(prepared.length,1);assert.equal(prepared[0].method,'POST');
  assert(!h.requests.some(request=>request.path==='/generation-jobs'||request.path==='/word-authoring/jobs'));
  assert.equal(h.flow.currentSource(),'source');
});

test('an approved Word result can go directly from authoring completion to preview and publication',async t=>{
  const h=harness(t,{source:wordSource,apiOverride:path=>path==='/source-documents/source/word-authoring'?{job:completedWordJob}:path==='/word-authoring/jobs/wa_completed/prepare-course'?wordCourse:path==='/source-documents/source/narration-sections'?{items:[]}:path==='/source-documents/source/publication/versions'?{items:[]}:undefined});
  h.flow.mount('editor');await h.flow.restore();
  await h.click('go-review');
  assert.equal(h.hash,'review');
  assert.match(h.content.innerHTML,/发布到学生端/);
  assert.match(h.content.innerHTML,/前往智慧讲解agent/);
  assert.equal(h.requests.filter(request=>request.path.endsWith('/prepare-course')).length,1);
});

test('an approved Word course can go from narration to publication without making a video',async t=>{
  const h=harness(t,{source:wordSource,record:null,apiOverride:path=>path==='/source-documents/source/word-authoring'?{job:completedWordJob}:path==='/word-authoring/jobs/wa_completed/prepare-course'?wordCourse:path==='/source-documents/source/narration-sections'?{items:[]}:undefined});
  await h.flow.open('source','review');
  assert.equal(h.hash,'review');assert.match(h.content.innerHTML,/发布到学生端/);assert.doesNotMatch(h.content.innerHTML,/导出已保存 QMD/);
  h.publishPublic(true);await h.click('publish');
  const published=h.requests.find(request=>request.path==='/source-documents/source/publish');
  assert(published);assert.equal(published.body.public,true);
  assert(!h.requests.some(request=>/teaching-video-jobs/.test(request.path)));
});

test('Word student preview retains the complete generated webpage and saved section video after reloading from narration',async t=>{
  const digest='a'.repeat(64),video={block_id:'teacher:video-a',block_type:'video',content:{media_digest:digest,caption:'风险教学视频'}};
  const saved={...wordCourse,qmd:{...wordCourse.qmd,blocks:[...wordCourse.qmd.blocks,video]}};
  const url='/api/v1/word-course-assets/'+'x'.repeat(43)+'/index.html';
  let current=wordCourse;
  const h=harness(t,{source:wordCourse,record:null,apiOverride:path=>path==='/source-documents/source'?current:path==='/source-documents/source/word-authoring'?{job:completedWordJob}:path==='/word-authoring/jobs/wa_completed/prepare-course'?current:path==='/source-documents/source/narration-sections'?{items:[]}:path==='/source-documents/source/narration-playback'?{narrations:[],audio_base:'/audio/'}:path==='/source-documents/source/word-course-preview'?{wordSite:{...current.word_site,url},blocks:current.qmd.blocks}:undefined});
  await h.flow.open('source','editor');
  current=saved; // narration studio saved the video while the course editor was unmounted
  await h.flow.open('source','review',{reload:true});await h.click('preview');
  assert.equal(h.requests.filter(request=>request.path==='/source-documents/source').length,2);
  assert.match(h.dialogBodyHtml,/data-word-course-frame/);assert(h.dialogBodyHtml.includes(url));assert.match(h.dialogBodyHtml,/小节讲解与视频/);
  assert.doesNotMatch(h.dialogBodyHtml,/data-lesson-preview/);
});

test('a failed Word course preparation preserves the result and does not navigate to a different course',async t=>{
  const h=harness(t,{source:wordSource,apiOverride:path=>{
    if(path==='/source-documents/source/word-authoring')return {job:completedWordJob};
    if(path==='/word-authoring/jobs/wa_completed/prepare-course')throw Object.assign(new Error('当前课程成果已更新，请刷新'),{status:409});
  }});
  h.flow.mount('editor');await h.flow.restore();await h.click('go-narration');
  assert.equal(h.hash,'editor');assert.match(h.content.innerHTML,/进入智慧讲解agent/);
  assert(h.notices.some(notice=>notice.error&&notice.message.includes('成果已更新')));
});

test('unfinished Word work cannot bypass review by opening the publication page',async t=>{
  const h=harness(t,{source:wordSource,record:null,apiOverride:path=>path==='/source-documents/source/word-authoring'?{job:{...completedWordJob,status:'running',stage:'reviewing'}}:undefined});
  await h.flow.open('source','review');
  assert.equal(h.hash,'editor');assert.doesNotMatch(h.content.innerHTML,/data-course-action="publish"/);
  assert(!h.requests.some(request=>request.path.endsWith('/prepare-course')));h.flow.leave();
});

test('refreshing the narration route keeps an approved Word course on narration',async t=>{
  const h=harness(t,{source:wordSource,apiOverride:path=>path==='/source-documents/source/word-authoring'?{job:completedWordJob}:undefined});
  globalThis.location.hash='#studio';await h.flow.restore();
  assert.equal(h.hash,'#studio');assert.equal(h.flow.currentSource(),'source');
  assert(!h.requests.some(request=>request.path.endsWith('/prepare-course')),'the narration controller prepares its own selected source');
});

test('completion dialog waits until every related task finishes',async t=>{
  const job={status:'succeeded',operation:'qmd_to_resources',active_task_count:1,completion_ready:false};
  const h=harness(t,{source:baseSource,record:{jobId:'job',jobOperation:'qmd_to_resources'},job,result:baseSource});
  h.flow.mount('upload');await h.flow.restore();
  assert.equal(h.dialogs.length,0);
  assert(!h.requests.some(r=>r.path==='/generation-jobs/job/result'));
  assert.equal(h.scheduledPolls,1);
  h.setJob({...job,active_task_count:0,completion_ready:true});await h.poll();
  assert.equal(h.dialogs.length,1);
});

test('choosing a video position does not reopen the completed course generation dialog',async t=>{
  const source={...baseSource,latest_generation_job:{job_id:'job',operation:'qmd_to_resources',status:'succeeded'}};
  const h=harness(t,{source,record:null,job:{status:'succeeded',operation:'qmd_to_resources'},result:baseSource});
  h.flow.mount('editor');
  await h.flow.useVideo('source',{digest:'test-video',url:'/test.mp4',caption:'教学视频'});
  assert.equal(h.dialogs.length,0);
  assert.match(h.content.innerHTML,/video-insert-position/);
  assert.equal(h.stored.completionNoticeJobId,'job');
});

test('materials can open before the first source listing has arrived',async t=>{
  const pending=deferred();
  const h=harness(t,{record:null,apiOverride:path=>path==='/source-documents'?pending.promise:undefined});
  assert.doesNotThrow(()=>h.flow.mount('materials'));
  // 2026-10 UI 改版后加载态改为骨架屏，断言跟随实现（问题清单 UI-04 的产物）。
  assert.match(h.content.innerHTML,/aria-busy="true"|skeleton-line/);
  pending.resolve({items:[]});
  for(let turn=0;turn<10;turn++)await Promise.resolve();
  assert.match(h.content.innerHTML,/还没有任何素材/);
});

test('manual refresh waits for an in-flight poll and reports unchanged final-review status',async t=>{
  const running={status:'running',operation:'qmd_to_resources',stage:'final_review',stage_label:'GPT 复核修订结果',completed_items:0,total_items:1};
  const h=harness(t,{source:baseSource,record:{jobId:'job',jobOperation:'qmd_to_resources'},job:running});
  h.flow.mount('upload');await h.flow.restore();
  assert.match(h.content.innerHTML,/正在等待最后一次模型复核，尚未完成/);
  const pending=deferred();h.setJob(pending.promise);const poll=h.poll();
  const count=h.requests.length;const refresh=h.click('job-refresh');
  assert.match(h.content.innerHTML,/正在刷新…/);assert.match(h.content.innerHTML,/正在获取服务器最新状态/);
  assert.equal(h.requests.length,count,'manual refresh shares the pending GET');
  pending.resolve(running);await Promise.all([poll,refresh]);
  assert.match(h.content.innerHTML,/已刷新：GPT 复核修订结果，暂无完成结果/);
  assert.match(h.content.innerHTML,/最近检查：/);assert.doesNotMatch(h.content.innerHTML,/正在刷新…/);
  assert.equal(h.dialogs.length,0);assert.equal(h.scheduledPolls,1);
  assert(!h.requests.some(request=>request.method==='POST'));
});

test('completion opens a themed dialog once after the saved resource result loads',async t=>{
  const h=harness(t,{source:baseSource,record:{jobId:'job',jobOperation:'qmd_to_resources'},job:{status:'running',operation:'qmd_to_resources'},result:{...baseSource,dry_run:false,resources:[{id:'quiz',type:'quiz',title:'Practice'}]}});
  h.flow.mount('editor');await h.flow.restore();
  h.setJob({status:'succeeded',operation:'qmd_to_resources',provider:'real-model'});await h.poll();
  assert.equal(h.dialogs.length,1);assert.equal(h.dialogs[0].title,'课程已成功生成');
  assert.match(h.dialogs[0].body,/generation-success/);assert.match(h.dialogs[0].body,/预览课程/);assert.match(h.dialogs[0].body,/继续编辑/);
  assert.match(h.dialogs[0].body,/当前为教师草稿/);assert.equal(h.stored.completionNoticeJobId,'job');
  h.flow.mount('editor');h.flow.mount('review');assert.equal(h.dialogs.length,1);
  await h.flow.restore();assert.equal(h.dialogs.length,1,'same saved job does not notify twice');
});

test('restoring a completed resource job shows its unacknowledged result, with local mode labelled honestly',async t=>{
  const h=harness(t,{source:baseSource,record:{jobId:'job',jobOperation:'qmd_to_resources'},job:{status:'succeeded',operation:'qmd_to_resources',provider:'local-deterministic'},result:{...baseSource,dry_run:true}});
  h.flow.mount('editor');await h.flow.restore();
  assert.equal(h.dialogs[0].title,'本地结构验证完成');assert.match(h.dialogs[0].body,/未调用模型生成或审核/);
  assert.doesNotMatch(h.dialogs[0].body,/课程已成功生成/);
});

test('successful computation with pending review is announced as a draft',async t=>{
  const h=harness(t,{source:baseSource,record:{jobId:'job',jobOperation:'qmd_to_resources'},job:{status:'succeeded',operation:'qmd_to_resources',provider:'real-model'},result:{...baseSource,dry_run:false,generation_evidence:{delivery:{status:'editable_with_suggestions'}}}});
  h.flow.mount('editor');await h.flow.restore();
  assert.equal(h.dialogs[0].title,'草稿已保存，仍需修订');
  assert.match(h.dialogs[0].body,/尚未通过内容复核/);
  assert.doesNotMatch(h.dialogs[0].body,/课程内容已生成并保存/);
});

test('QMD completion starts resources without announcing course completion',async t=>{
  const h=harness(t,{source:baseSource,record:{jobId:'job',jobOperation:'word_to_qmd'},job:{status:'succeeded',operation:'word_to_qmd'},result:baseSource,
    apiOverride:(path,options)=>{if(path==='/generation-jobs'&&options?.method==='POST'){h.setJob({status:'running',operation:'qmd_to_resources',stage:'planning'});return {job_id:'job',status:'running'};}}});
  h.flow.mount('upload');await h.flow.restore();
  assert.equal(h.dialogs.length,0);assert.equal(h.requests.filter(request=>request.path==='/generation-jobs').length,1);
  assert.match(h.content.innerHTML,/阶段 2 \/ 2/);assert.equal(h.scheduledPolls,1);
});

test('restoring an old successful job preserves the newer saved teacher revision',async t=>{
  const source={...baseSource,head_revision_id:'teacher-new',qmd_text:'Teacher correction',qmd:{...baseSource.qmd,blocks:[{id:'b1',type:'heading',content:'Teacher correction',source_refs:[]}]}};
  const h=harness(t,{source,record:{jobId:'job',jobOperation:'qmd_to_resources'},job:{status:'succeeded',operation:'qmd_to_resources'},result:{...baseSource,head_revision_id:'old-generated',qmd_text:'Old generated text'}});
  h.flow.mount('editor');await h.flow.restore();
  assert.match(h.content.innerHTML,/Teacher correction/);assert.match(h.content.innerHTML,/teacher-new/);
  assert.doesNotMatch(h.content.innerHTML,/Old generated text/);assert.equal(h.dialogs.length,0);
});

test('retrying a historical result read preserves the newer teacher revision after a timeout',async t=>{
  let rejectResult=true;
  const source={...baseSource,head_revision_id:'teacher-new',qmd_text:'Teacher correction',qmd:{...baseSource.qmd,blocks:[{id:'b1',type:'heading',content:'Teacher correction',source_refs:[]}]}};
  const h=harness(t,{source,record:{jobId:'job',jobOperation:'qmd_to_resources'},job:{status:'succeeded',operation:'qmd_to_resources',input_revision_id:'original-input'},
    apiOverride:path=>{if(path==='/generation-jobs/job/result'){if(rejectResult)return Promise.reject(new Error('read timed out'));return {...baseSource,head_revision_id:'old-generated',qmd_text:'Old generated text'};}}});
  h.flow.mount('editor');await h.flow.restore();assert.match(h.content.innerHTML,/任务状态更新失败/);
  rejectResult=false;await h.click('job-refresh');
  assert.match(h.content.innerHTML,/Teacher correction/);assert.match(h.content.innerHTML,/teacher-new/);
  assert.doesNotMatch(h.content.innerHTML,/Old generated text/);assert.equal(h.dialogs.length,0);
});

test('saving while a successful result is loading keeps the newly saved content',async t=>{
  const h=harness(t,{source:{...baseSource,head_revision_id:'input'},record:{jobId:'job',jobOperation:'qmd_to_resources'},job:{status:'running',operation:'qmd_to_resources'}});
  h.flow.mount('editor');await h.flow.restore();
  const pending=deferred();h.setJob({status:'succeeded',operation:'qmd_to_resources',input_revision_id:'input'});h.setResult(pending.promise);const poll=h.poll();
  await Promise.resolve();await Promise.resolve();await h.click('editor');h.edit(0,'Latest saved edit');await h.click('save');
  pending.resolve({...baseSource,head_revision_id:'generated',qmd_text:'Old generated result'});await poll;
  assert.match(h.content.innerHTML,/Latest saved edit/);assert.match(h.content.innerHTML,/teacher-revision/);
  assert.doesNotMatch(h.content.innerHTML,/Old generated result/);assert.equal(h.dialogs.length,0);
});

test('a delayed old result cannot overwrite a newly selected source or stop its polling',async t=>{
  const source2={...baseSource,source_document:{filename:'second.docx'},qmd:{chapter_title:'Second course',blocks:[{id:'b2',type:'heading',content:'Second section',source_refs:[]}]},latest_generation_job:{job_id:'job2',operation:'qmd_to_resources'}};
  const h=harness(t,{source:baseSource,record:{jobId:'job',jobOperation:'qmd_to_resources'},job:{status:'running',operation:'qmd_to_resources'},sources:[{source_document_id:'source2',filename:'second.docx'}],
    apiOverride:path=>path==='/source-documents/source2'?source2:path==='/source-documents/source2/publication'?{publication:null}:path==='/generation-jobs/job2'?{status:'running',operation:'qmd_to_resources',stage:'reviewing'}:undefined});
  h.flow.mount('upload');await h.flow.restore();
  const pending=deferred();h.setJob({status:'succeeded',operation:'qmd_to_resources'});h.setResult(pending.promise);const poll=h.poll();
  await Promise.resolve();await Promise.resolve();
  await h.click('editor');h.flow.mount('upload');await h.resumeSource('source2');
  pending.resolve({...baseSource,qmd_text:'OLD RESULT'});await poll;
  assert.equal(h.stored.sourceId,'source2');assert.equal(h.stored.jobId,'job2');assert.equal(h.dialogs.length,0);
  assert.doesNotMatch(h.content.innerHTML,/OLD RESULT/);assert.equal(h.scheduledPolls,1);
  await h.poll();assert.equal(h.requests.at(-1).path,'/generation-jobs/job2');
});

test('result fetch failure and failed final review never display a success dialog',async t=>{
  const h=harness(t,{source:baseSource,record:{jobId:'job',jobOperation:'qmd_to_resources'},job:{status:'running',operation:'qmd_to_resources'}});
  h.flow.mount('upload');await h.flow.restore();h.setJob({status:'failed',operation:'qmd_to_resources',stage:'final_review',error_message:'模型未完整返回内容'});
  await h.click('job-refresh');assert.equal(h.dialogs.length,0);assert.match(h.content.innerHTML,/已刷新：任务已停止/);
  const pending=deferred();h.setJob({status:'succeeded',operation:'qmd_to_resources'});h.setResult(pending.promise);
  const refresh=h.click('job-refresh');pending.reject(new Error('result read failed'));await refresh;
  assert.equal(h.dialogs.length,0);assert.match(h.content.innerHTML,/任务状态更新失败/);
  h.setResult(baseSource);await h.click('job-refresh');assert.equal(h.dialogs.length,1);
});

test('changing generation stage clears stale counts and shows the real stage label',async t=>{
  const h=harness(t,{source:baseSource,record:{jobId:'job',jobOperation:'qmd_to_resources'},job:{status:'failed',stage:'drafting',stage_label:'DeepSeek 初稿',completed_items:8,total_items:12,progress:42}});
  h.flow.mount('editor');await h.flow.restore();
  assert.match(h.content.innerHTML,/当前步骤：已完成 8 \/ 12 项/);
  h.setJob({status:'failed',stage:'reviewing',stage_label:'GPT 审核 <当前结果>',progress:65});
  await h.click('job-refresh');
  assert.match(h.content.innerHTML,/GPT 审核 &lt;当前结果&gt;/);
  assert.doesNotMatch(h.content.innerHTML,/已完成 8 \/ 12|<当前结果>/);
  assert.match(h.content.innerHTML,/<li class="active" aria-current="step"><span>4<\/span>质量审核/);
});

test('word conversion retains batch progress without the resource design stepper',async t=>{
  const h=harness(t,{source:baseSource,record:{jobId:'job',jobOperation:'word_to_qmd'},job:{status:'failed',completed_items:2,total_items:43,progress:12}});
  h.flow.mount('editor');await h.flow.restore();
  assert.match(h.content.innerHTML,/已完成 2 \/ 43 批/);
  assert.match(h.content.innerHTML,/结构化转换/);
  assert.doesNotMatch(h.content.innerHTML,/class="generation-stages"/);
});

test('persisted acceptance evidence distinguishes runtime, browser coverage and teacher edits and escapes model text',async t=>{
  const attack='<img src=x onerror=alert(1)>';
  const evidence={pipeline_version:'design-review-v1',teacher_changes:{requires_review:true},
    design_blueprint:{items:[{kind:'rich',title:attack,learning_question:'Why '+attack,source_block_ids:['b1']}],capability_gaps:[{topic:'Gibbs',requested_mechanism:attack,reason:'未支持',source_block_ids:['b1']}]},
    execution_report:{engine:'registered-python-reference-v1',browser_ui_tested:false,items:[{item_id:'r1',status:'passed',tested_runtime:'registered-python-reference',browser_ui_tested:false}]},
    review_report:{verdict:'revise',summary:'待修改',issues:[{item_id:'r1',severity:'blocking',problem:attack,requested_fix:attack}]},
    final_review_report:{verdict:'pass',summary:'已复核',issues:[]},revision_report:{performed:true}};
  const h=harness(t,{source:{...baseSource,resources:{resources:[],generation_evidence:evidence}}});
  h.flow.mount('editor');await h.flow.restore();
  assert.match(h.content.innerHTML,/交互设计与验收/);
  assert.match(h.content.innerHTML,/固定 Python 参考算法/);
  assert.match(h.content.innerHTML,/尚未验收；需在预览中检查/);
  assert.match(h.content.innerHTML,/教师已修改，历史审核不代表当前版本/);
  assert.match(h.content.innerHTML,/审核通过/);
  assert.match(h.content.innerHTML,/Gibbs/);
  assert.match(h.content.innerHTML,/&lt;img src=x onerror=alert\(1\)&gt;/);
  assert.doesNotMatch(h.content.innerHTML,/<img src=x|"parameter_changes_json"|"generation_evidence"/);
});

test('local evidence explicitly reports that model review did not run',async t=>{
  const h=harness(t,{source:{...baseSource,generation_evidence:{dry_run:true,design_blueprint:{items:[],capability_gaps:[]},review_report:{verdict:'not_run',summary:'本地模式未调用 GPT 审核',issues:[]},revision_report:{performed:false}}}});
  h.flow.mount('editor');await h.flow.restore();
  assert.match(h.content.innerHTML,/未运行模型审核/);
  assert.match(h.content.innerHTML,/未调用模型审核/);
  assert.doesNotMatch(h.content.innerHTML,/模型审核<\/strong> 审核通过/);
});

test('teacher edits stay unsaved when resource generation finishes and are saved before export',async t=>{
  const h=harness(t,{source:baseSource,record:{jobId:'job',jobOperation:'qmd_to_resources'},
    job:{status:'running',operation:'qmd_to_resources'},result:{...baseSource,qmd_text:'server QMD before teacher edit',head_revision_id:'generated-revision'}});
  h.flow.mount('editor');await h.flow.restore();
  await h.click('editor');h.edit(0,'Teacher draft while generation runs');
  h.setJob({status:'succeeded',operation:'qmd_to_resources'});await h.poll();
  assert.match(h.content.innerHTML,/id="qmd-save-state">有未保存修改/);
  assert.match(h.content.innerHTML,/Teacher draft while generation runs/);
  let prevented=false;const event={preventDefault(){prevented=true;}};h.events.get('beforeunload')(event);
  assert(prevented,'leaving still warns about the unsaved draft');
  await h.click('download');
  const saves=h.requests.filter(request=>request.path==='/resource-revisions/source');
  assert.equal(saves.length,1,'export saves the preserved draft');
  assert.equal(saves[0].body.blocks[0].content,'Teacher draft while generation runs');
  assert.equal(saves[0].body.expected_head_revision_id,'generated-revision');
  assert(h.requests.indexOf(saves[0])<h.requests.findIndex(request=>request.path==='download'));
  assert.equal(await h.downloaded.text(),'Teacher draft while generation runs');
  assert.match(h.content.innerHTML,/id="qmd-save-state">已保存/);
  assert.deepEqual(h.notices.filter(notice=>notice.error),[]);
});

test('generation completion without teacher changes keeps the saved state',async t=>{
  const h=harness(t,{source:baseSource,record:{jobId:'job',jobOperation:'qmd_to_resources'},
    job:{status:'running',operation:'qmd_to_resources'},result:{...baseSource,qmd_text:'saved QMD',head_revision_id:'generated-revision'}});
  h.flow.mount('editor');await h.flow.restore();
  h.setJob({status:'succeeded',operation:'qmd_to_resources'});await h.poll();
  assert.match(h.content.innerHTML,/id="qmd-save-state">已保存/);
  assert.doesNotMatch(h.content.innerHTML,/有未保存修改/);
  await h.click('download');
  assert.equal(h.requests.filter(request=>request.path==='/resource-revisions/source').length,0);
  assert.equal(await h.downloaded.text(),'saved QMD');
});

const parsedSource={status:'parsed',source_document:{filename:'chapter.pdf',chapters:[{id:'s1',title:'6.1 First',level:1},{id:'s11',title:'6.1.1 Child',level:2},{id:'s2',title:'6.2 Second',level:1}]}};

test('successful refinement replaces obsolete generation warnings',async t=>{
  const h=harness(t,{source:{...baseSource,resource_warnings:['旧版本仍有内容问题']},
    record:{jobId:'job',jobOperation:'qmd_to_resources'},job:{status:'running',operation:'qmd_to_resources'},
    result:{...baseSource,head_revision_id:'new-revision',resources:[],resource_warnings:[]}});
  h.flow.mount('editor');await h.flow.restore();
  h.setJob({status:'succeeded',operation:'qmd_to_resources'});await h.poll();
  assert.doesNotMatch(h.content.innerHTML,/旧版本仍有内容问题/);
});

test('saved course improvement submits a real refinement with its current revision',async t=>{
  const evidence={design_blueprint:{items:[],capability_gaps:[{topic:'模拟',requested_mechanism:'模拟',source_block_ids:['b1']}]}};
  const h=harness(t,{source:{...baseSource,head_revision_id:'saved-revision',resources:[],generation_evidence:evidence,dry_run:true},job:{status:'queued'}});
  h.flow.mount('editor');await h.flow.restore();
  await h.click('improve-course');
  const calls=h.requests.filter(row=>row.path==='/generation-jobs'&&row.method==='POST');
  assert.equal(calls.length,1);
  assert.equal(calls[0].body.refine_existing,true);
  assert.equal(calls[0].body.dry_run,false);
  assert.equal(calls[0].body.expected_head_revision_id,'saved-revision');
  assert.equal(calls[0].body.review_job_id,undefined);
});
const hierarchicalSource={status:'parsed',source_document:{filename:'chapter6.pdf',chapters:[
  {id:'chapter6',title:'第6章 时间序列预测',level:0},
  {id:'s0',title:'6.0 开篇',level:1},
  {id:'s1',title:'6.1 认知与分解',level:1},
  {id:'s11',title:'6.1.1 趋势',level:2},
  {id:'s12',title:'6.1.2 季节性',level:2},
  {id:'s2',title:'6.2 评估与基准',level:1},
  {id:'s21',title:'6.2.1 评估',level:2},
  {id:'s3',title:'6.3 平稳性',level:1},
]}};

test('selecting 6.1 and 6.2 cascades to descendants, leaves the chapter mixed, and sends only the two section roots',async t=>{
  const h=harness(t,{source:hierarchicalSource,job:{status:'failed',operation:'word_to_qmd'}});
  h.flow.mount('upload');await h.flow.restore();h.scope('selected');h.select(2);h.select(5);
  assert(h.outline(3).checked);assert(h.outline(4).checked);assert(h.outline(6).checked);
  assert(!h.outline(0).checked);assert(h.outline(0).indeterminate);assert.equal(h.outline(0)['aria-checked'],'mixed');
  assert(!h.outline(1).checked);assert(!h.outline(7).checked);
  assert.deepEqual(h.stored.selectedNodeIds,['s1','s2']);
  await h.click('confirm');
  assert.deepEqual(h.requests.find(request=>request.path.endsWith('/confirm-outline')).body.chapter_ids,['s1','s2']);
  assert.deepEqual(h.requests.find(request=>request.path==='/generation-jobs').body.chapter_ids,['s1','s2']);
  assert(!h.content.innerHTML.includes('整章标题已勾选'));
});

test('unchecking a section after selecting the chapter clears every ancestor covering that section',async t=>{
  const h=harness(t,{source:hierarchicalSource,job:{status:'failed',operation:'word_to_qmd'}});
  h.flow.mount('upload');await h.flow.restore();h.scope('selected');h.select(0);
  assert(h.content.innerHTML.includes('整章标题已勾选'));
  assert(h.outline(7).checked);
  h.select(7);h.select(1);h.select(3);
  assert(!h.outline(0).checked);assert(h.outline(0).indeterminate);
  assert(!h.outline(2).checked);assert(h.outline(2).indeterminate);
  assert.deepEqual(h.stored.selectedNodeIds,['s12','s2']);
  await h.click('confirm');
  assert.deepEqual(h.requests.find(request=>request.path.endsWith('/confirm-outline')).body.chapter_ids,['s12','s2']);
});

test('selecting every child section does not add an unselected chapter introduction',async t=>{
  const source={status:'parsed',source_document:{filename:'chapter6.pdf',chapters:[
    {id:'chapter6',title:'第6章 时间序列预测',level:0},
    {id:'s1',title:'6.1 认知与分解',level:1},
    {id:'s2',title:'6.2 评估与基准',level:1},
  ]}};
  const h=harness(t,{source,job:{status:'failed',operation:'word_to_qmd'}});
  h.flow.mount('upload');await h.flow.restore();h.scope('selected');h.select(1);h.select(2);
  assert(!h.outline(0).checked);assert(h.outline(0).indeterminate);
  assert.deepEqual(h.stored.selectedNodeIds,['s1','s2']);
  assert(!h.content.innerHTML.includes('整章标题已勾选'));
  await h.click('confirm');
  assert.deepEqual(h.requests.find(request=>request.path.endsWith('/confirm-outline')).body.chapter_ids,['s1','s2']);
  assert.deepEqual(h.requests.find(request=>request.path==='/generation-jobs').body.chapter_ids,['s1','s2']);
});

test('legacy failed chapter scope is shown accurately and can be cleared and replaced without silently retrying',async t=>{
  const source={...hierarchicalSource,status:'directory_confirmed',confirmation:{include_full_text:false,selected_node_ids:['chapter6','s0','s1','s11','s12'],course_title:'Course',chapter_title:'Chapter'},latest_generation_job:{job_id:'job',operation:'word_to_qmd',status:'failed'}};
  const h=harness(t,{source,record:{includeFullText:false,selectedNodeIds:['s1','s2']},job:{status:'failed',operation:'word_to_qmd',error_message:'模型返回结构无效',error_code:'QMD_VALIDATION_FAILED',error_details:{chunk:1,errors:['content must be string <unsafe>'],raw_response:'DO_NOT_SHOW'},completed_items:0,total_items:43,generation_scope:{include_full_text:false,selected_titles:['第6章 时间序列预测'],selected_block_count:758,total_source_block_count:758}}});
  h.flow.mount('upload');await h.flow.restore();
  assert(h.content.innerHTML.includes('整章标题已勾选'));
  assert(h.content.innerHTML.includes('758 个正文内容块 / 原文共 758 块'));
  assert(h.content.innerHTML.includes('任务已停止，尚未成功生成'));
  assert(h.content.innerHTML.includes('失败批次：第 1 批'));
  assert(h.content.innerHTML.includes('<details class="generation-error-details">'));
  assert(h.content.innerHTML.includes('content must be string &lt;unsafe&gt;'));
  assert(!h.content.innerHTML.includes('DO_NOT_SHOW'));assert(!h.content.innerHTML.includes('GPT 正在转换'));
  assert.equal(h.scheduledPolls,0);assert(!h.requests.some(request=>request.method==='POST'));
  await h.click('back-outline');assert(h.outline(0).checked);assert(h.outline(7).checked);
  await h.click('scope-clear');h.select(2);h.select(5);
  assert(!h.outline(0).checked);assert(h.outline(0).indeterminate);
  assert(!h.requests.some(request=>request.method==='POST'));
  await h.click('confirm');assert.deepEqual(h.requests.find(request=>request.path.endsWith('/confirm-outline')).body.chapter_ids,['s1','s2']);
});

test('a cancelled task restores a stopped screen with scope adjustment and no polling',async t=>{
  const h=harness(t,{source:hierarchicalSource,record:{jobId:'job',jobOperation:'word_to_qmd'},job:{status:'canceled',operation:'word_to_qmd'}});
  h.flow.mount('upload');await h.flow.restore();
  assert(h.content.innerHTML.includes('生成任务已取消'));
  assert(h.content.innerHTML.includes('返回目录调整范围'));
  assert(!h.content.innerHTML.includes('GPT 正在转换'));assert.equal(h.scheduledPolls,0);
});

test('a polling failure replaces active narration with an unknown status and refresh can recover',async t=>{
  const h=harness(t,{source:baseSource,record:{jobId:'job',jobOperation:'word_to_qmd'},job:{status:'running',operation:'word_to_qmd',completed_items:0,total_items:10}});
  h.flow.mount('upload');await h.flow.restore();
  h.setJob(new Error('network failed'));await h.poll();
  assert(h.content.innerHTML.includes('后台任务可能仍在运行'));
  assert(!h.content.innerHTML.includes('GPT 正在转换'));assert(!h.content.innerHTML.includes('data-course-action="retry"'));
  h.setJob({status:'running',operation:'word_to_qmd',completed_items:1,total_items:10});await h.click('job-refresh');
  assert(h.content.innerHTML.includes('正在按确认范围做结构化转换'));
  assert(h.content.innerHTML.includes('已完成 1 / 10 批'));
  assert(!h.content.innerHTML.includes('后台任务可能仍在运行'));
});

test('failure to read a just-submitted job does not mark the background job as failed or offer a duplicate retry',async t=>{
  const h=harness(t,{source:hierarchicalSource,job:new Error('network failed')});
  h.flow.mount('upload');await h.flow.restore();h.scope('selected');h.select(2);h.select(5);await h.click('confirm');
  assert(h.content.innerHTML.includes('后台任务可能仍在运行'));
  assert(!h.content.innerHTML.includes('data-course-action="retry"'));assert(!h.content.innerHTML.includes('data-course-action="back-outline"'));
  assert.equal(h.requests.filter(request=>request.path==='/generation-jobs').length,1);
});

test('failure to restore job status keeps the confirmed scope locked until refresh resolves the task',async t=>{
  const source={...hierarchicalSource,status:'directory_confirmed',confirmation:{include_full_text:false,selected_node_ids:['s1','s2'],course_title:'Course',chapter_title:'Chapter'},latest_generation_job:{job_id:'job',operation:'word_to_qmd',status:'running'}};
  const h=harness(t,{source,job:new Error('network failed')});
  h.flow.mount('upload');await h.flow.restore();
  assert(h.content.innerHTML.includes('后台任务可能仍在运行'));
  assert(!h.content.innerHTML.includes('data-course-action="confirm"'));
  assert(!h.content.innerHTML.includes('data-course-action="retry"'));assert(!h.content.innerHTML.includes('data-course-action="back-outline"'));
  assert(!h.requests.some(request=>request.method==='POST'));
  h.setJob({status:'failed',operation:'word_to_qmd',error_message:'模型输出未通过校验'});await h.click('job-refresh');
  assert(h.content.innerHTML.includes('data-course-action="back-outline"'));
  assert(!h.content.innerHTML.includes('后台任务可能仍在运行'));
});

test('a genuinely removed historical job leaves a saved document available without a stale resume record',async t=>{
  const h=harness(t,{source:baseSource,record:{jobId:'job',jobOperation:'word_to_qmd'},job:Object.assign(new Error('missing job'),{status:404})});
  h.flow.mount('editor');await h.flow.restore();
  assert(h.content.innerHTML.includes('Section'));assert(!h.content.innerHTML.includes('后台任务可能仍在运行'));
  assert.equal(h.stored.jobId,'');
});

test('confirmed conversion scope reports the backend batch plan and character count rather than claiming token use',async t=>{
  const source={...hierarchicalSource,status:'directory_confirmed',confirmation:{include_full_text:false,selected_node_ids:['s1','s2'],chapter_title:'Selected',course_title:'Course'}};
  const h=harness(t,{source,record:{jobId:'job',jobOperation:'word_to_qmd'},job:{status:'failed',operation:'word_to_qmd',generation_scope:{include_full_text:false,selected_titles:['6.1 认知与分解','6.2 评估与基准'],selected_block_count:172,total_source_block_count:758,total_batches:6,input_chars:68769}}});
  h.flow.mount('upload');await h.flow.restore();
  assert(h.content.innerHTML.includes('172 个正文内容块 / 原文共 758 块'));
  assert(h.content.innerHTML.includes('QMD 转换计划：6 批'));
  assert(h.content.innerHTML.includes('68,769 字符（非 token 数）'));
  assert(!h.content.innerHTML.includes('整章标题已勾选'));
});

test('text-only conversion reports model work separately from locally preserved blocks and cached batches',async t=>{
  const source={...hierarchicalSource,status:'directory_confirmed',confirmation:{include_full_text:false,selected_node_ids:['s0','s1'],chapter_title:'Selected',course_title:'Course'}};
  const h=harness(t,{source,record:{jobId:'job',jobOperation:'word_to_qmd'},job:{status:'failed',operation:'word_to_qmd',generation_scope:{include_full_text:false,selected_titles:['6.0 开篇','6.1 认知与分解'],selected_block_count:101,total_source_block_count:758,total_batches:4,model_batches:3,text_block_count:78,preserved_block_count:23,input_chars:12345}}});
  h.flow.mount('upload');await h.flow.restore();
  assert(h.content.innerHTML.includes('QMD 转换计划：4 批 · 其中 3 批含需整理正文'));
  assert(h.content.innerHTML.includes('正文输入约 12,345 字符（非 token 数）'));
  assert(h.content.innerHTML.includes('智能整理正文 78 块；结构内容 23 块在本地保留，不交给模型改写'));
  assert(h.content.innerHTML.includes('也不等于收费次数'));
  assert(h.content.innerHTML.includes('已校验的相同输入可复用缓存'));
});

test('a local structure check does not claim that its text blocks were sent to GPT',async t=>{
  const h=harness(t,{source:baseSource,record:{jobId:'job',jobOperation:'word_to_qmd',dryRun:true},job:{status:'failed',operation:'word_to_qmd',generation_scope:{include_full_text:true,total_batches:2,model_batches:1,text_block_count:7,preserved_block_count:3,input_chars:1234}}});
  h.flow.mount('upload');await h.flow.restore();
  assert(h.content.innerHTML.includes('正文 7 块仅作本地验证'));
  assert(h.content.innerHTML.includes('结构内容 3 块在本地保留'));
  assert(!h.content.innerHTML.includes('GPT 整理正文'));
});

test('selected section scope sends explicit pipeline and preserves parent selection without adding unrelated sections',async t=>{
  const h=harness(t,{source:parsedSource,job:{status:'failed',operation:'word_to_qmd'}});
  h.flow.mount('upload');await h.flow.restore();h.scope('selected');h.select(0);
  assert.equal(h.stored.includeFullText,false);assert.deepEqual(h.stored.selectedNodeIds,['s1']);
  await h.click('confirm');
  const confirmation=h.requests.find(request=>request.path.endsWith('/confirm-outline'));
  assert.equal(confirmation.body.include_full_text,false);assert.deepEqual(confirmation.body.chapter_ids,['s1']);
  const job=h.requests.find(request=>request.path==='/generation-jobs');
  assert.equal(job.body.pipeline_version,'design-review-v1');assert.deepEqual(job.body.chapter_ids,['s1']);
  assert.equal(job.body.dry_run,false);assert(!h.content.innerHTML.includes('审查发布'));
});

test('full scope remains explicit and an empty selected scope cannot confirm or start generation',async t=>{
  const h=harness(t,{source:parsedSource,job:{status:'failed',operation:'word_to_qmd'}});
  h.flow.mount('upload');await h.flow.restore();h.scope('selected');await h.click('confirm');
  assert(!h.requests.some(request=>request.method==='POST'));
  assert(h.notices.some(notice=>notice.message.includes('至少选择一个小节')));
  h.scope('all');await h.click('confirm');
  const confirmation=h.requests.find(request=>request.path.endsWith('/confirm-outline'));
  assert.equal(confirmation.body.include_full_text,true);assert.deepEqual(confirmation.body.chapter_ids,['s1','s11','s2']);
});

test('restored server confirmation retains partial scope instead of selecting all sections',async t=>{
  const source={...parsedSource,status:'directory_confirmed',confirmation:{include_full_text:false,selected_node_ids:['s2'],chapter_title:'Partial',course_title:'Course'}};
  const h=harness(t,{source,record:{includeFullText:true,selectedNodeIds:['s1']},job:{status:'failed',operation:'word_to_qmd'}});
  h.flow.mount('upload');await h.flow.restore();
  assert(h.content.innerHTML.includes('value="selected" checked'));
  assert(h.outline(2).checked);
  assert(!h.outline(0).checked);
  await h.click('confirm');assert.deepEqual(h.requests.find(request=>request.path.endsWith('/confirm-outline')).body.chapter_ids,['s2']);
});

test('upload keeps only its core entry: no library shortcuts or model banner before or after outline restore',async t=>{
  const removed=['使用已有素材','教学网页库','模型服务待配置','generation-readiness','配置检查不代表模型网络连通性验证'];
  const initial=harness(t,{});
  initial.flow.mount('upload');
  assert(initial.content.innerHTML.includes('从一份教材，开始一堂新的课。'));
  for(const text of removed)assert(!initial.content.innerHTML.includes(text),`upload first screen should not include ${text}`);
  const h=harness(t,{source:parsedSource,capabilities:{...readyCapabilities,resource_generation_ready:false},job:{status:'failed',operation:'word_to_qmd'}});
  h.flow.mount('upload');await h.flow.restore();
  assert(h.content.innerHTML.includes('确认章节与教学结构'));
  for(const text of removed)assert(!h.content.innerHTML.includes(text),`outline confirmation should not include ${text}`);
});

test('live generation waits for configured providers and readiness refresh lives in editor settings without starting work',async t=>{
  const missing={...readyCapabilities,resource_generation_ready:false,providers:{...readyCapabilities.providers,deepseek:{configured:false,model:'<img src=x>'}}};
  const h=harness(t,{source:parsedSource,capabilities:missing,job:{status:'failed',operation:'word_to_qmd'}});
  h.flow.mount('upload');await h.flow.restore();await h.click('confirm');
  assert(!h.requests.some(request=>request.method==='POST'));assert(!h.content.innerHTML.includes('模型服务待配置'));
  assert(!h.content.innerHTML.includes('<img src=x>'));
  assert(h.notices.some(notice=>notice.error&&notice.message.includes('模型服务尚未就绪')));
  h.flow.mount('editor');
  assert(h.content.innerHTML.includes('generation-settings')&&h.content.innerHTML.includes('制作设置'));
  assert(h.content.innerHTML.includes('模型服务待配置')&&h.content.innerHTML.includes('capabilities-refresh'));
  assert(!h.content.innerHTML.includes('<img src=x>'));
  h.setCapabilities(readyCapabilities);await h.click('capabilities-refresh');
  assert(h.content.innerHTML.includes('配置检查不代表模型网络连通性验证'));
  assert(!h.requests.some(request=>request.method==='POST'));
  h.flow.mount('upload');
  await h.click('confirm');assert(h.requests.some(request=>request.path==='/generation-jobs'));
});

test('explicit local validation can run with unavailable model configuration',async t=>{
  const h=harness(t,{source:parsedSource,capabilities:new Error('unavailable'),job:{status:'failed',operation:'word_to_qmd'}});
  h.flow.mount('upload');await h.flow.restore();h.dry(true);await h.click('confirm');
  const job=h.requests.find(request=>request.path==='/generation-jobs');assert(job);assert.equal(job.body.dry_run,true);
  assert.equal(job.body.pipeline_version,'design-review-v1');
});

const failedReviewJob={status:'failed',operation:'qmd_to_resources',error_code:'PIPELINE_REVIEW_FAILED',error_message:'Final review requires changes',candidate_available:true};
const candidateEvidence={pipeline_version:'design-review-v1',final_review_report:{verdict:'revise',summary:'Check candidate',issues:[{severity:'blocking',problem:'Revise this explanation'}]}};
const prerequisite={block_id:'setup',block_type:'paragraph',content:{code_role:'source',language:'python',text:'sales = [1, 2, 3]',code_group:'setup'}};
const candidateDraft={status:'failed',input_revision_id:'input-revision',qmd:{chapter_title:'Frozen candidate',blocks:[{id:'candidate-text',type:'paragraph',content:'Frozen candidate body',source_refs:[]}]},prerequisite_blocks:[prerequisite],resources:[{id:'candidate-quiz',type:'quiz',title:'Candidate exercise',questions:[]}],generation_evidence:candidateEvidence};
test('failed review candidates are read-only until an explicit install and preview uses the frozen source',async t=>{
  const source={...baseSource,head_revision_id:'input-revision'},installed={...candidateDraft,head_revision_id:'draft-revision',review_draft_job_id:'job'};
  const h=harness(t,{source,record:{jobId:'job',jobOperation:'qmd_to_resources'},job:failedReviewJob,reviewDraft:candidateDraft,installed});
  h.flow.mount('editor');await h.flow.restore();
  assert(h.content.innerHTML.includes('查看已有草稿'));assert(!h.content.innerHTML.includes('载入草稿继续修订'));
  assert(h.content.innerHTML.includes('按建议继续优化'));
  assert(!h.content.innerHTML.includes('data-course-action="retry"'));
  assert(!h.requests.some(request=>request.method==='POST'));
  await h.click('review-draft');
  assert(h.content.innerHTML.includes('载入草稿继续修订'));assert(h.content.innerHTML.includes('仍有改进建议'));
  assert(!h.requests.some(request=>request.method==='POST'));
  await h.click('preview-review-draft');
  assert(h.dialogs.at(-1).body.includes('Frozen candidate body'));assert(h.dialogs.at(-1).body.includes('sales = [1, 2, 3]'));
  assert(h.dialogs.at(-1).body.includes('章末习题'));assert(h.dialogs.at(-1).title.includes('未通过审核'));
  await h.click('install-review-draft');
  const installs=h.requests.filter(request=>request.path.endsWith('/review-draft')&&request.method==='POST');
  assert.equal(installs.length,1);assert.equal(installs[0].body.expected_head_revision_id,'input-revision');
  assert.equal(h.stored.reviewDraftJobId,'job');assert(h.content.innerHTML.includes('Frozen candidate body'));
  assert(h.content.innerHTML.includes('draft-revision'));assert(h.content.innerHTML.includes('class="course-warnings review-warning"'));
  assert(!h.content.innerHTML.includes('模型审核</strong> 审核通过'));
  assert(!h.requests.some(request=>request.path==='/generation-jobs'));
});

test('installing a stale candidate first preserves teacher edits then blocks any overwrite',async t=>{
  const h=harness(t,{source:{...baseSource,head_revision_id:'input-revision'},record:{jobId:'job',jobOperation:'qmd_to_resources'},job:failedReviewJob,reviewDraft:candidateDraft});
  h.flow.mount('editor');await h.flow.restore();await h.click('review-draft');await h.click('editor');h.edit(0,'Teacher correction');
  await h.click('install-review-draft');
  const save=h.requests.find(request=>request.path==='/resource-revisions/source');assert(save);
  assert.equal(save.body.blocks[0].content,'Teacher correction');assert.equal(save.body.expected_head_revision_id,'input-revision');
  assert(!h.requests.some(request=>request.path.endsWith('/review-draft')&&request.method==='POST'));
  assert(h.content.innerHTML.includes('Teacher correction'));assert(h.content.innerHTML.includes('teacher-revision'));
  assert(h.notices.some(notice=>notice.error&&notice.message.includes('已保存的修改会保留')));
});

test('server revision conflicts leave the existing course intact and keep the candidate available',async t=>{
  const conflict=Object.assign(new Error('版本已更新，请刷新后重试。'),{status:409});
  const h=harness(t,{source:{...baseSource,head_revision_id:'input-revision'},record:{jobId:'job',jobOperation:'qmd_to_resources'},job:failedReviewJob,reviewDraft:candidateDraft,installError:conflict});
  h.flow.mount('editor');await h.flow.restore();await h.click('review-draft');await h.click('install-review-draft');
  assert(h.notices.some(notice=>notice.error&&notice.message===conflict.message));
  assert(h.content.innerHTML.includes('载入草稿继续修订'));assert.equal(h.stored.reviewDraftJobId,'');
  await h.click('editor');assert(h.content.innerHTML.includes('input-revision'));assert(!h.content.innerHTML.includes('Frozen candidate body'));
});

test('review page uses the real saved draft and source prerequisites with the connected publication controls',async t=>{
  const evidence={...candidateEvidence,review_draft:{job_id:'job',status:'needs_review',requires_review:true}};
  const h=harness(t,{source:{...baseSource,head_revision_id:'saved-draft',prerequisite_blocks:[prerequisite],generation_evidence:evidence},record:{jobId:'job',jobOperation:'qmd_to_resources'},job:failedReviewJob});
  h.flow.mount('review');await h.flow.restore();
  assert(h.content.innerHTML.includes('saved-draft'));assert(h.content.innerHTML.includes('预览与发布'));
  assert(h.content.innerHTML.includes('发布到学生端'));assert(!h.content.innerHTML.includes('<iframe'));
  assert(!h.content.innerHTML.includes('载入草稿继续修订'));assert(h.content.innerHTML.includes('继续编辑'));
  await h.click('preview');assert(h.dialogs.at(-1).body.includes('sales = [1, 2, 3]'));
  assert(h.dialogs.at(-1).body.includes('id="lesson-block-prerequisite-0"'));
});

test('editor states its next step clearly and advancing does not save again',async t=>{
  const h=harness(t,{source:baseSource,job:{status:'failed',operation:'qmd_to_resources'}});
  h.flow.mount('editor');await h.flow.restore();
  // 编辑完成后可直接发布，也可进入独立的智慧讲解agent再发布。
  assert(h.content.innerHTML.includes('直接预览与发布'));
  assert(h.content.innerHTML.includes('进入智慧讲解agent'));
  const saves=h.requests.filter(request=>request.path==='/resource-revisions/source').length;
  await h.click('go-narration');
  assert.equal(h.hash,'studio');
  assert.equal(h.requests.filter(request=>request.path==='/resource-revisions/source').length,saves);
});

test('next step saves pending edits before publication and keeps a review draft warning visible',async t=>{
  const source={...baseSource,review_draft_job_id:'job'};
  const h=harness(t,{source,record:{reviewDraftJobId:'job'},job:{status:'failed',operation:'qmd_to_resources'}});
  h.flow.mount('editor');await h.flow.restore();h.edit(0,'Teacher publication edit');
  await h.click('go-review');
  const save=h.requests.find(request=>request.path==='/resource-revisions/source');
  assert(save);assert.equal(save.body.blocks[0].content,'Teacher publication edit');
  assert.equal(h.hash,'review');assert(h.content.innerHTML.includes('本草稿尚未通过模型审核'));
});

test('publication requires an audience and sends the selected public or classroom scope',async t=>{
  const h=harness(t,{source:baseSource,job:{status:'failed',operation:'qmd_to_resources'},classrooms:[{id:'class-1',name:'数据分析一班',term:'2026 秋',members:24}]});
  h.flow.mount('review');await h.flow.restore();
  assert(h.content.innerHTML.includes('公开课程'));assert(h.content.innerHTML.includes('数据分析一班'));
  await h.click('publish');
  assert(h.notices.some(notice=>notice.error&&notice.message==='请至少选择公开课程或一个班级。'));
  assert(!h.requests.some(request=>request.path==='/source-documents/source/publish'));
  h.publishClass('class-1');await h.click('publish');
  const request=h.requests.find(item=>item.path==='/source-documents/source/publish');
  assert.deepEqual(request.body,{public:false,classroom_ids:['class-1'],acknowledged_review_items:[]});
  assert(h.content.innerHTML.includes('已发布'));assert(h.notices.some(notice=>notice.message.includes('已发布到学生端')));
});

test('a recent source restores its failed review candidate without any session record',async t=>{
  const source={...baseSource,head_revision_id:'input-revision',latest_generation_job:{job_id:'job',operation:'qmd_to_resources',status:'failed'}};
  const h=harness(t,{source,record:null,sources:[{source_document_id:'source',filename:'chapter.docx'}],job:failedReviewJob,reviewDraft:candidateDraft});
  h.flow.mount('upload');await h.flow.restore();
  assert(!h.requests.some(request=>request.path==='/generation-jobs/job'));
  await h.resumeSource('source');
  assert(h.requests.some(request=>request.path==='/generation-jobs/job'));
  assert(h.content.innerHTML.includes('查看已有草稿'));
  assert.equal(h.stored.jobId,'job');assert.equal(h.stored.jobOperation,'qmd_to_resources');
  await h.click('review-draft');assert(h.content.innerHTML.includes('载入草稿继续修订'));
  assert(!h.requests.some(request=>request.method==='POST'));
});

test('the latest source job supersedes a stale session and installed candidate evidence survives restoration',async t=>{
  const source={...baseSource,head_revision_id:'installed-draft',latest_generation_job:{job_id:'job',operation:'qmd_to_resources',status:'failed'},
    generation_evidence:{...candidateEvidence,review_draft:{job_id:'job',status:'needs_review',requires_review:true}}};
  const h=harness(t,{source,record:{jobId:'older-job',jobOperation:'word_to_qmd'},job:failedReviewJob});
  h.flow.mount('editor');await h.flow.restore();
  assert(!h.requests.some(request=>request.path==='/generation-jobs/older-job'));
  assert(h.requests.some(request=>request.path==='/generation-jobs/job'));
  assert.equal(h.stored.jobId,'job');assert.equal(h.stored.jobOperation,'qmd_to_resources');
  assert(h.content.innerHTML.includes('installed-draft'));
  assert(h.content.innerHTML.includes('交互设计与验收'));
  assert(!h.content.innerHTML.includes('查看审核草稿'));
});

test('a delayed readiness response after QMD completion cannot start resources for another source',async t=>{
  const source2={...baseSource,source_document:{filename:'second.docx'},qmd:{chapter_title:'Second course',blocks:[{id:'b2',type:'heading',content:'Second section',source_refs:[]}]},latest_generation_job:{job_id:'job2',operation:'qmd_to_resources'}};
  const h=harness(t,{source:baseSource,record:{jobId:'job',jobOperation:'word_to_qmd'},job:{status:'running',operation:'word_to_qmd'},result:baseSource,sources:[{source_document_id:'source2',filename:'second.docx'}],
    apiOverride:path=>path==='/source-documents/source2'?source2:path==='/source-documents/source2/publication'?{publication:null}:path==='/generation-jobs/job2'?{status:'running',operation:'qmd_to_resources',stage:'reviewing'}:undefined});
  h.flow.mount('upload');await h.flow.restore();
  const pending=deferred();h.setCapabilities(pending.promise);h.setJob({status:'succeeded',operation:'word_to_qmd'});
  const initialReadinessRequests=h.requests.filter(request=>request.path==='/generation-capabilities').length;
  const poll=h.poll();
  for(let turn=0;turn<12&&h.requests.filter(request=>request.path==='/generation-capabilities').length===initialReadinessRequests;turn++)await Promise.resolve();
  assert.equal(h.requests.filter(request=>request.path==='/generation-capabilities').length,initialReadinessRequests+1);
  await h.click('editor');h.flow.mount('upload');await h.resumeSource('source2');
  pending.resolve(readyCapabilities);await poll;
  assert.equal(h.stored.sourceId,'source2');assert.equal(h.stored.jobId,'job2');
  assert.equal(h.requests.filter(request=>request.method==='POST').length,0,'old QMD continuation must never submit another source');
  assert.equal(h.scheduledPolls,1);await h.poll();assert.equal(h.requests.at(-1).path,'/generation-jobs/job2');
});

test('a delayed readiness response cannot confirm or generate a newly selected source',async t=>{
  const source2={...baseSource,source_document:{filename:'second.docx'},qmd:{chapter_title:'Second course',blocks:[{id:'b2',type:'heading',content:'Second section',source_refs:[]}]}};
  const h=harness(t,{source:parsedSource,sources:[{source_document_id:'source2',filename:'second.docx'}],
    apiOverride:path=>path==='/source-documents/source2'?source2:path==='/source-documents/source2/publication'?{publication:null}:undefined});
  h.flow.mount('upload');await h.flow.restore();
  const pending=deferred();h.setCapabilities(pending.promise);const confirm=h.click('confirm');
  h.flow.mount('review');await h.resumeSource('source2');pending.resolve(readyCapabilities);await confirm;
  assert.equal(h.stored.sourceId,'source2');assert.match(h.content.innerHTML,/Second section/);
  assert.equal(h.requests.filter(request=>request.method==='POST').length,0,'stale readiness must not confirm or start model work');
});

// ── 目录编辑界面（T2.5）─────────────────────────────────────────────
// 不变量：确认页面不得有任何自动请求或定时器；编辑只在本地暂存，点「应用目录修改」才写回。

test('outline rows expose inline directory editing without any automatic request',async t=>{
  const h=harness(t,{source:hierarchicalSource,job:{status:'failed',operation:'word_to_qmd'}});
  h.flow.mount('upload');await h.flow.restore();
  const baseline=h.requests.length;
  assert(h.content.innerHTML.includes('data-dir-rename="s1"'),'row title is editable inline');
  assert(h.content.innerHTML.includes('data-course-action="dir-delete~s1"'),'row offers delete');
  assert(h.content.innerHTML.includes('data-course-action="dir-level~s1~-1"'),'row offers level up');
  assert(h.content.innerHTML.includes('id="dir-new-title"'),'inline new-section input exists');
  assert(!h.content.innerHTML.includes('尚未应用'),'nothing pending before the teacher edits');
  assert.equal(h.requests.length,baseline,'rendering the outline must not send anything');
  assert.equal(h.scheduledPolls,0,'rendering the outline must not schedule timers');
});

test('renaming a section is local until applied',async t=>{
  const h=harness(t,{source:hierarchicalSource,job:{status:'failed',operation:'word_to_qmd'}});
  h.flow.mount('upload');await h.flow.restore();
  const before=h.requests.length;
  h.dir('s1','6.1 改名后的认知与分解');
  assert(h.content.innerHTML.includes('6.1 改名后的认知与分解'),'the new title is visible immediately');
  assert(h.content.innerHTML.includes('有 1 处目录修改尚未应用'));
  assert.equal(h.requests.length,before,'local editing must not call the server');
  assert(!h.requests.some(request=>request.method==='POST'||request.method==='PUT'));
});

test('applying directory edits sends exactly one PUT and adopts the server outline',async t=>{
  const h=harness(t,{source:hierarchicalSource,job:{status:'failed',operation:'word_to_qmd'}});
  h.flow.mount('upload');await h.flow.restore();
  h.dir('s1','改名的 6.1');
  await h.click('dir-level~s12~-1');
  await h.click('dir-apply');
  const writes=h.requests.filter(request=>request.path==='/source-documents/source/directory-edit');
  assert.equal(writes.length,1,'exactly one write');
  assert.equal(writes[0].method,'PUT');
  assert.deepEqual(writes[0].body.renames,{s1:'改名的 6.1'});
  assert.deepEqual(writes[0].body.levels,{s12:1});
  assert(h.content.innerHTML.includes('改名的 6.1'),'server outline is adopted');
  assert(!h.content.innerHTML.includes('尚未应用'),'pending notice clears after apply');
  assert(!h.content.innerHTML.includes('data-course-action="dir-apply"'));
});

test('confirm is blocked until directory edits are applied',async t=>{
  const h=harness(t,{source:hierarchicalSource,job:{status:'failed',operation:'word_to_qmd'}});
  h.flow.mount('upload');await h.flow.restore();
  h.dir('s1','改名的 6.1');
  await h.click('confirm');
  assert.equal(h.requests.filter(request=>request.path.endsWith('/confirm-outline')).length,0,'no confirm while edits are pending');
  assert.match(h.notices.at(-1).message,/未应用的目录修改/);
  await h.click('dir-apply');
  await h.click('confirm');
  assert.equal(h.requests.filter(request=>request.path.endsWith('/confirm-outline')).length,1,'confirm proceeds once applied');
});

test('a new section is added locally under the chosen parent and sent on apply',async t=>{
  const h=harness(t,{source:hierarchicalSource,job:{status:'failed',operation:'word_to_qmd'}});
  h.flow.mount('upload');await h.flow.restore();
  await h.click('dir-add~s1');
  h.dirTitle('6.1.3 教师补充');
  await h.click('dir-add-confirm');
  assert(h.content.innerHTML.includes('6.1.3 教师补充'),'new section is visible locally');
  assert(h.content.innerHTML.includes('教师新增'),'it is marked as teacher-added');
  assert(h.content.innerHTML.indexOf('6.1.3 教师补充')<h.content.innerHTML.indexOf('6.2 评估与基准'),'placed inside its parent section');
  assert.equal(h.requests.filter(request=>request.path.endsWith('directory-edit')).length,0,'still local');
  await h.click('dir-apply');
  const write=h.requests.filter(request=>request.path==='/source-documents/source/directory-edit');
  assert.equal(write.length,1);
  assert.deepEqual(write[0].body.added,[{title:'6.1.3 教师补充',parent_id:'s1'}]);
});

test('resetting pending edits restores the server directory without a request',async t=>{
  const h=harness(t,{source:hierarchicalSource,job:{status:'failed',operation:'word_to_qmd'}});
  h.flow.mount('upload');await h.flow.restore();
  h.dir('s1','临时改名');
  assert(h.content.innerHTML.includes('临时改名'));
  const before=h.requests.length;
  await h.click('dir-reset');
  assert(!h.content.innerHTML.includes('临时改名'),'local edit is discarded');
  assert(h.content.innerHTML.includes('6.1 认知与分解'),'server title is back');
  assert.equal(h.requests.length,before,'resetting is local');
});

// ── 可视化块编辑（T3.1 表格 / T3.2 公式）────────────────────────────
const richSource={...baseSource,qmd:{chapter_title:'chapter',blocks:[
  {id:'b1',type:'heading',content:'Section',source_refs:['p1']},
  {id:'t1',type:'table',source_refs:['p2'],content:{rows:[
    [{paragraphs:[{text:'年份',payload:{}}]},{paragraphs:[{text:'销量',payload:{}}]}],
    [{paragraphs:[{text:'2024',payload:{}}]},{paragraphs:[{text:'120',payload:{}}]}],
  ]}},
  {id:'f1',type:'formula',source_refs:['p3'],content:{native_math:[
    {mathml:'<math><mi>x</mi></math>',linear_text_not_rendering:'x = y + 1'}]}},
]}};

test('table blocks render as an editable grid instead of raw JSON',async t=>{
  const h=harness(t,{source:richSource});
  h.flow.mount('editor');await h.flow.restore();
  assert(h.content.innerHTML.includes('data-table-cell="1:0:0"'),'cells are editable');
  assert(h.content.innerHTML.includes('data-course-action="table-row-add~1"'),'row can be added');
  assert(h.content.innerHTML.includes('data-course-action="table-column-remove~1~0"'),'column can be removed');
  assert(!h.content.innerHTML.includes('&quot;paragraphs&quot;'),'raw JSON is not shown to the teacher');
  h.tableCell('1:1:1','150');
  h.flow.mount('editor');
  assert(h.content.innerHTML.includes('>150<'),'edited cell is persisted on the block');
  assert.match(h.content.innerHTML,/有未保存修改/,'editing marks the draft dirty');
});

test('table rows and columns can be added and removed without JSON',async t=>{
  const h=harness(t,{source:richSource});
  h.flow.mount('editor');await h.flow.restore();
  await h.click('table-row-add~1');
  assert(h.content.innerHTML.includes('data-table-cell="1:2:0"'),'a third row appears');
  await h.click('table-column-add~1');
  assert(h.content.innerHTML.includes('data-table-cell="1:0:2"'),'a third column appears');
  await h.click('table-row-remove~1~2');
  assert(!h.content.innerHTML.includes('data-table-cell="1:2:0"'),'the third row is gone');
  await h.click('table-column-remove~1~2');
  assert(!h.content.innerHTML.includes('data-table-cell="1:0:2"'),'the third column is gone');
});

test('formula blocks offer LaTeX editing with a preview instead of raw JSON',async t=>{
  const h=harness(t,{source:richSource});
  h.flow.mount('editor');await h.flow.restore();
  assert(h.content.innerHTML.includes('data-formula-latex="2:0"'),'LaTeX input exists');
  assert(h.content.innerHTML.includes('data-formula-preview="2:0"'),'live preview target exists');
  assert(h.content.innerHTML.includes('x = y + 1'),'existing linear form seeds the input');
  assert(!h.content.innerHTML.includes('&quot;native_math&quot;'),'raw JSON is not shown');
  h.formulaLatex('2:0','\\frac{a}{b}');
  h.flow.mount('editor');
  assert(h.content.innerHTML.includes('\\frac{a}{b}'),'LaTeX is stored on the block');
  assert(h.content.innerHTML.includes('尚未转写为 LaTeX')===false,'once written it is no longer flagged as unwritten');
});

test('unrecognised table or formula structure falls back to the source view',async t=>{
  const oddSource={...baseSource,qmd:{chapter_title:'chapter',blocks:[
    {id:'t9',type:'table',source_refs:['p9'],content:{unexpected:true}},
    {id:'f9',type:'formula',source_refs:['p9'],content:{mathml:'<math/>'}},
  ]}};
  const h=harness(t,{source:oddSource});
  h.flow.mount('editor');await h.flow.restore();
  assert(h.content.innerHTML.includes('为避免破坏原文'),'the fallback explains itself');
  assert(h.content.innerHTML.includes('data-qmd-index="0"'),'table keeps a source textarea');
  assert(h.content.innerHTML.includes('data-qmd-index="1"'),'formula keeps a source textarea');
});

// ── 资源参数表单（T3.3）──────────────────────────────────────────────
const paramCapabilities={...readyCapabilities,interaction_templates:{
  'forecast-lab-v1':{purpose:'可编辑序列实验',param_schema:{
    values:{kind:'number_list',label:'序列数值',min_items:2,max_items:200,required:true},
    method:{kind:'select',label:'预测方法',default:'sma',options:[['naive','朴素'],['sma','移动平均']]},
    window:{kind:'integer',label:'移动窗口',min:1,default:3,max_ref:'values'},
  }},
}};
const templatedResourceSource={...richSource,resources:[
  {id:'r1',type:'experiment',template_id:'forecast-lab-v1',title:'移动平均实验',params:{values:[1,2,3],method:'sma'}},
]};
const plainResourceSource={...richSource,resources:[
  {id:'r2',type:'experiment',template_id:'legacy-lab-v9',title:'旧版实验',params:{values:[1,2]}},
]};

test('a templated resource opens a schema form instead of a raw JSON textarea',async t=>{
  const h=harness(t,{source:templatedResourceSource,capabilities:paramCapabilities});
  h.flow.mount('editor');await h.flow.restore();
  const before=h.requests.length;
  await h.editResource(0);
  const body=h.dialogBodyHtml;
  assert(body.includes('data-param="values"'),'the number list becomes a form field');
  assert(body.includes('data-param="method"'),'the select becomes a form field');
  assert(body.includes('1, 2, 3'),'current values seed the form');
  assert(!body.includes('name="payload"'),'no raw JSON textarea for a templated resource');
  assert.equal(h.requests.length,before,'opening the dialog sends nothing');
});

test('a resource whose template has no schema keeps the JSON fallback',async t=>{
  const h=harness(t,{source:plainResourceSource,capabilities:paramCapabilities});
  h.flow.mount('editor');await h.flow.restore();
  await h.editResource(0);
  const body=h.dialogBodyHtml;
  assert(body.includes('name="payload"'),'an unknown/legacy template still shows JSON');
  assert(body.includes('还没有表单 schema'));
  assert(!body.includes('data-param="values"'),'no form is invented for an unknown template');
});

// ── 批次级重试（T4.2）────────────────────────────────────────────────
test('a failed batch is listed among its neighbours and can be retried on its own',async t=>{
  const h=harness(t,{source:hierarchicalSource,record:{jobId:'job',jobOperation:'word_to_qmd'},
    job:{status:'failed',operation:'word_to_qmd',
      error_message:'模型返回结构无效',error_code:'QMD_RESPONSE_INVALID',
      error_details:{chunk:2,errors:['content must be string']},
      total_items:3,completed_items:1,
      usage:[{chunk:1,reused_checkpoint:true},{chunk:3,local_preservation:true}]}});
  h.flow.mount('upload');await h.flow.restore();
  assert(h.content.innerHTML.includes('批次明细（共 3 批 · 第 2 批失败）'),'明细列出失败批次');
  assert(h.content.innerHTML.includes('复用检查点'),'复用检查点的批次被标注');
  assert(h.content.innerHTML.includes('本地保留'),'本地保留的批次被标注');
  assert(!h.content.innerHTML.includes('DO_NOT_SHOW'));

  const before=h.requests.filter(request=>request.path==='/generation-jobs').length;
  await h.click('retry-batch~2~3');
  const created=h.requests.filter(request=>request.path==='/generation-jobs');
  assert.equal(created.length,before+1,'只提交一个新任务');
  assert.deepEqual(created.at(-1).body.retry_chunks,[2],'只重试第 2 批');
  assert.equal(created.at(-1).body.expected_total_batches,3,'带上当时的批次数以避免错位重试');
});

test('a plain retry still asks for the whole operation',async t=>{
  const h=harness(t,{source:hierarchicalSource,record:{jobId:'job',jobOperation:'word_to_qmd'},
    job:{status:'failed',operation:'word_to_qmd',
      error_message:'模型返回结构无效',error_code:'QMD_RESPONSE_INVALID'}});
  h.flow.mount('upload');await h.flow.restore();
  assert(!h.content.innerHTML.includes('retry-batch~'),'没有失败批次时不显示批次重试');
  await h.click('retry');
  const created=h.requests.filter(request=>request.path==='/generation-jobs').at(-1);
  assert.equal(created.body.retry_chunks,undefined,'整段重试不限定批次');
});

// ── 两种导出分开（T6.4）────────────────────────────────────────────
test('the two export entries ask for different editions',async t=>{
  const seen=[];
  const original=globalThis.fetch;
  globalThis.fetch=async path=>{seen.push(String(path));return {ok:true,status:200,blob:async()=>new Blob(['<html></html>'])};};
  t.after(()=>{globalThis.fetch=original;});

  const h=harness(t,{source:richSource});
  h.flow.mount('review');await h.flow.restore();
  await h.click('export-archive');
  await h.click('export-student');
  assert(seen.some(url=>url.includes('profile=archive')),'存档版入口要真的请求 archive');
  assert(seen.some(url=>url.includes('profile=student')),'学生版入口要真的请求 student');
  assert.match(h.notices.at(-1).message,/学生版已导出.*联网播放/,'学生版导出要说明联网依赖');
});

// ── 发布历史与回滚（T6.3）──────────────────────────────────────────
const versionHistory={current_version:'pub_b',status:'published',items:[
  {version:'pub_bbbbbbbbbbbb',created_at:'2026-10-09T12:00:00+00:00',restored_from:null,sections:3,title:'章节',current:true},
  {version:'pub_aaaaaaaaaaaa',created_at:'2026-10-08T12:00:00+00:00',restored_from:null,sections:2,title:'章节',current:false},
]};

test('the publication history lists versions and rolls back to an earlier one',async t=>{
  const h=harness(t,{source:richSource,apiOverride:(path,options)=>{
    if(path==='/source-documents/source/publication/versions')return versionHistory;
    if(path==='/source-documents/source/publication/rollback')return {status:'published',title:'章节',sections:2,version:'pub_rb',student_url:'/student/x'};
    return undefined;
  }});
  h.flow.mount('review');await h.flow.restore();
  assert(h.content.innerHTML.includes('发布历史'),'历史要显示出来');
  assert(h.content.innerHTML.includes('2 个版本'));
  assert(h.content.innerHTML.includes('pub_bbbbbbbb'),'版本号要能看到');
  assert(h.content.innerHTML.includes('当前'));

  await h.click('rollback~pub_aaaaaaaaaaaa');
  const sent=h.requests.find(request=>request.path==='/source-documents/source/publication/rollback');
  assert(sent,'回滚请求要发出');
  assert.deepEqual(sent.body,{version:'pub_aaaaaaaaaaaa'},'回滚要针对被点的那一版');
  assert.match(h.notices.at(-1).message,/已回滚/);
});

test('a course without publication history shows no history panel',async t=>{
  const h=harness(t,{source:richSource});
  h.flow.mount('review');await h.flow.restore();
  assert(!h.content.innerHTML.includes('发布历史'),'没有历史就不该出现空面板');
});

// ── 发布前检查项的可执行阻断（T6.2）────────────────────────────────
const reviewGateBlockers=[{id:'teacher_changes',label:'教师改动后尚未复核',detail:'正文被修改过，模型审核结论尚未覆盖这些改动'}];

test('saving teacher edits refreshes publication checks before the first publish attempt',async t=>{
  let saved=false;
  const h=harness(t,{source:richSource,classrooms:[{id:'class-one',name:'测试班级'}],apiOverride:(path,options)=>{
    if(path==='/resource-revisions/source'){saved=true;return {revision_id:'edited',blocks:options.body.blocks};}
    if(path==='/source-documents/source/publication')return {publication:null,review_blockers:saved?reviewGateBlockers:[]};
  }});
  h.flow.mount('editor');await h.flow.restore();h.edit(0,'Teacher correction');
  await h.click('go-review');
  assert.match(h.content.innerHTML,/教师改动后尚未复核/);
  h.publishClass('class-one');await h.click('publish');
  assert(!h.requests.some(request=>request.path.endsWith('/publish')));
  h.acknowledgeReview();await h.click('publish');
  assert.deepEqual(h.requests.find(request=>request.path.endsWith('/publish')).body.acknowledged_review_items,['teacher_changes']);
});

test('updating a published course confirms the selected audience and sends one new version',async t=>{
  const h=harness(t,{source:richSource,classrooms:[{id:'class-one',name:'测试班级'}],apiOverride:path=>{
    if(path==='/source-documents/source/publication')return {publication:{status:'published',version:'v1',scenes:['banji:class-one']},review_blockers:[]};
  }});
  h.flow.mount('review');await h.flow.restore();await h.click('publish');
  assert(!h.requests.some(request=>request.path.endsWith('/publish')));
  assert.match(h.dialogBodyHtml,/测试班级/);
  await h.confirmDialog('publish-update-confirm');
  const requests=h.requests.filter(request=>request.path.endsWith('/publish'));
  assert.equal(requests.length,1);
  assert.deepEqual(requests[0].body.classroom_ids,['class-one']);
  assert.match(h.notices.at(-1).message,/已更新为新版本/);
});

test('acknowledging review retains the selected class audience through rerender',async t=>{
  const h=harness(t,{source:richSource,classrooms:[{id:'class-one',name:'测试班级'}],apiOverride:path=>{
    if(path==='/source-documents/source/publication')return {publication:null,review_blockers:reviewGateBlockers};
    if(path==='/source-documents/source/publish')return {status:'published',scenes:['banji:class-one'],version:'v1'};
  }});
  h.flow.mount('review');await h.flow.restore();h.publishClass('class-one');h.acknowledgeReview();await h.click('publish');
  const submission=h.requests.find(request=>request.path==='/source-documents/source/publish');
  assert.deepEqual(submission.body.classroom_ids,['class-one']);assert.equal(submission.body.public,false);
  assert.deepEqual(submission.body.acknowledged_review_items,['teacher_changes']);
});

test('draft rollback uses the current revision and reloads the restored source',async t=>{
  let restored=false;
  const h=harness(t,{source:{...richSource,head_revision_id:'current-rev'},apiOverride:(path,options)=>{
    if(path==='/source-documents/source/rollback'){restored=true;return {...richSource,head_revision_id:'restored-rev'};}
    if(path==='/source-documents/source'&&restored)return {...richSource,head_revision_id:'restored-rev'};
  }});
  h.flow.mount('editor');await h.flow.restore();await h.click('draft-previous');await h.confirmDialog('draft-rollback-confirm');
  const request=h.requests.find(request=>request.path.endsWith('/rollback'));
  assert.deepEqual(request.body,{expected_head_revision_id:'current-rev'});
  assert.match(h.content.innerHTML,/restored-rev/);assert.equal(h.notices.at(-1).error,undefined);
});

test('deleting the selected draft clears its stored context and refreshes materials',async t=>{
  const h=harness(t,{source:richSource,apiOverride:(path,options)=>{
    if(options?.method==='DELETE')return {deleted:true,recoverable:true};
  }});
  h.flow.mount('editor');await h.flow.restore();await h.click('delete-source~source');await h.confirmDialog('source-delete-confirm');
  assert(h.requests.some(request=>request.method==='DELETE'));
  assert.equal(h.stored,null);assert.match(h.content.innerHTML,/素材管理/);
  // 删除历史入口已移到教案管理（UI 收尾），素材页不再显示旧入口。
  assert(!h.content.innerHTML.includes('已删除课件'),'素材页不应再保留“已删除课件”入口');
  assert.match(h.notices.at(-1).message,/已删除课件/,'删除提示要指向教案管理里的删除历史');
});

test('publishing is gated until the review items are acknowledged',async t=>{
  const h=harness(t,{source:richSource,apiOverride:(path,options)=>{
    if(path==='/source-documents/source/publication')return {publication:null,review_blockers:reviewGateBlockers};
    if(path==='/source-documents/source/publish')return {status:'published',title:'章节',sections:1,version:'v1',student_url:'/student/x'};
    return undefined;
  }});
  h.flow.mount('review');await h.flow.restore();
  assert(h.content.innerHTML.includes('发布前还有 1 项需要你确认'),'阻断项要显示出来，而不是只在点了之后报错');
  assert(h.content.innerHTML.includes('教师改动后尚未复核'));
  h.publishPublic(true);

  await h.click('publish');
  assert.equal(h.requests.filter(request=>request.path==='/source-documents/source/publish').length,0,
    '未确认时不允许发出发布请求');
  assert.match(h.notices.at(-1).message,/请先勾选确认/);

  h.acknowledgeReview();
  await h.click('publish');
  const sent=h.requests.find(request=>request.path==='/source-documents/source/publish');
  assert(sent,'确认后应当真的发布');
  assert.deepEqual(sent.body.acknowledged_review_items,['teacher_changes'],'确认要逐项带上，而不是一个笼统的"我知道了"');
});

test('a server-side review gate refreshes the blocker list instead of publishing',async t=>{
  const h=harness(t,{source:richSource,apiOverride:(path,options)=>{
    if(path==='/source-documents/source/publication')return {publication:null,review_blockers:reviewGateBlockers};
    if(path==='/source-documents/source/publish'){
      const error=new Error('发布前还有未复核的检查项，请先处理，或逐项确认后带风险发布');
      error.status=409;error.code='REVIEW_REQUIRED';
      error.details={blockers:[{id:'review_draft',label:'载入的是未通过审核的草稿',detail:'该草稿的模型终审未通过'}]};
      throw error;
    }
    return undefined;
  }});
  h.flow.mount('review');await h.flow.restore();
  // 先确认（会触发一次重渲染），再勾选发布范围——否则重渲染会把还没被 capture 读过的勾选状态冲掉。
  h.acknowledgeReview();
  h.publishPublic(true);
  await h.click('publish');
  assert(h.content.innerHTML.includes('载入的是未通过审核的草稿'),'以服务端返回的阻断项为准');
  assert(!h.content.innerHTML.includes('教师改动后尚未复核'),'本地那份过期信息要被替换掉');
  assert.match(h.notices.at(-1).message,/未复核/);
});

test('a course with no review items publishes without asking for confirmation',async t=>{
  const h=harness(t,{source:richSource,apiOverride:(path,options)=>{
    if(path==='/source-documents/source/publish')return {status:'published',title:'章节',sections:1,version:'v1',student_url:'/student/x'};
    return undefined;
  }});
  h.flow.mount('review');await h.flow.restore();
  assert(!h.content.innerHTML.includes('需要你确认'),'没有阻断项就不该多问一句');
  h.publishPublic(true);
  await h.click('publish');
  const sent=h.requests.find(request=>request.path==='/source-documents/source/publish');
  assert(sent,'干净课程可以直接发布');
  assert.deepEqual(sent.body.acknowledged_review_items,[]);
});

// ── 发布前的学生视角预览带讲解（T5.6）──────────────────────────────
const playbackFixture={count:1,stale_count:0,
  audio_base:'/api/v1/source-documents/source/narration-audio/',
  narrations:[{section_block_id:'src_h',section_title:'时间序列',narration_id:'nar_1',
    scenes:[{id:'s1',title:'开场',layout:'points',elements:[{id:'e1',kind:'heading',text:'标题'}],
      sentences:[{id:'x1',speak:'这是讲解里才有的句子。',caption:'这是讲解里才有的句子。',audio_hash:'deadbeef01',actions:[]}]}]}]};

test('the student preview carries the confirmed narration',async t=>{
  const h=harness(t,{source:richSource,apiOverride:path=>
    path==='/source-documents/source/narration-playback'?playbackFixture:undefined});
  h.flow.mount('editor');await h.flow.restore();
  await h.click('preview');
  assert(h.requests.some(request=>request.path==='/source-documents/source/narration-playback'),
    '预览前必须先取讲解清单');
  const body=h.dialogs.at(-1).body;
  assert(body.includes('这是讲解里才有的句子。'),'学生视角预览里必须真的带讲解数据');
  assert(body.includes('data-narration-base="/api/v1/source-documents/source/narration-audio/"'),
    '音频地址要指向当前课程的讲解音频');
});

test('a stale confirmed narration is called out before publishing',async t=>{
  const h=harness(t,{source:richSource,apiOverride:path=>
    path==='/source-documents/source/narration-playback'?{count:0,stale_count:2,narrations:[],audio_base:''}:undefined});
  h.flow.mount('editor');await h.flow.restore();
  await h.click('preview');
  assert.match(h.notices.at(-1).message,/2 个已确认讲解的正文已修改/);
});

test('a failing narration lookup does not block the preview',async t=>{
  const h=harness(t,{source:richSource,apiOverride:path=>{
    if(path==='/source-documents/source/narration-playback')throw new Error('讲解服务不可用');
    return undefined;
  }});
  h.flow.mount('editor');await h.flow.restore();
  await h.click('preview');
  assert(h.dialogs.length>=1,'正文预览仍然要打开');
  assert(!h.dialogs.at(-1).body.includes('这是讲解里才有的句子。'),'读不到讲解就不显示讲解');
  assert.match(h.notices.at(-1).message,/只显示正文/);
});

// ── 正文变更自动重做的影响面提示（T5.4）──────────────────────────
test('the impact notice says what happened to the affected narrations',()=>{
  const one={affected:[{section_block_id:'a',title:'时间序列',narration_id:'nar_1'}]};
  assert.equal(narrationImpactNotice({...one,auto_redo:true}),
    '本次修改影响 “时间序列”的讲解，已自动重新生成讲稿与配音，请重新试听确认。');
  assert.equal(narrationImpactNotice({...one,auto_redo:false}),
    '本次修改影响 “时间序列”的讲解；自动重做已关闭，需要手动重新生成。');
  assert.equal(narrationImpactNotice({...one,auto_redo:null,reason:'自动重做未能启动：磁盘已满'}),
    '本次修改影响 “时间序列”的讲解。自动重做未能启动：磁盘已满');
  assert.equal(narrationImpactNotice({affected:[{section_block_id:'a'},{section_block_id:'b'}],auto_redo:true}),
    '本次修改影响 2 个小节的讲解，已自动重新生成讲稿与配音，请重新试听确认。');
  for(const value of [undefined,null,{},{affected:[]},'nonsense'])assert.equal(narrationImpactNotice(value),'');
});

test('saving a body edit shows the narration impact to the teacher',async t=>{
  const h=harness(t,{source:richSource,apiOverride:(path,options)=>{
    if(path==='/resource-revisions/source')return {revision_id:'teacher-revision',blocks:options.body.blocks,qmd_text:'',
      narration_impact:{affected:[{section_block_id:'src_h',title:'时间序列',narration_id:'nar_1'}],
        auto_redo:true,scheduled_job_ids:['narjob_1'],reason:''}};
    return undefined;
  }});
  h.flow.mount('editor');await h.flow.restore();
  await h.click('save');
  assert(h.content.innerHTML.includes('本次修改影响 “时间序列”的讲解，已自动重新生成讲稿与配音'),
    '保存后必须告诉教师哪些讲解被重做了');
  assert.equal(h.requests.filter(request=>request.path==='/resource-revisions/source').length,1);
});

test('a save without narration impact shows no notice',async t=>{
  const h=harness(t,{source:richSource});
  h.flow.mount('editor');await h.flow.restore();
  await h.click('save');
  assert(!h.content.innerHTML.includes('本次修改影响'),'没影响就不该出现提示');
});

// ── 版本冲突恢复（T4.5）────────────────────────────────────────────
const conflictOnSave=path=>{
  if(path==='/resource-revisions/source'){
    const error=new Error('课程已更新，请重新载入后再保存');
    error.status=409;error.code='REVISION_CONFLICT';
    throw error;
  }
  return undefined;
};

test('a save conflict offers a copy download and a reload instead of a bare toast',async t=>{
  const h=harness(t,{source:richSource,apiOverride:conflictOnSave});
  h.flow.mount('editor');await h.flow.restore();
  h.edit(0,'教师本地修改');
  h.flow.mount('editor');
  assert(h.content.innerHTML.includes('有未保存修改'),'先制造一份未保存的本地修改');

  await h.click('save');
  const dialog=h.dialogs.at(-1);
  assert(dialog&&dialog.title.includes('课程已被更新'),'弹出恢复选项而不是只提示一句');
  assert(dialog.body.includes('下载我的修改副本')&&dialog.body.includes('放弃我的修改，载入最新版本'));
  assert.equal(h.requests.filter(request=>request.path==='/resource-revisions/source').length,1,'保存确实尝试过一次');

  // 下载副本：本地修改不丢
  await h.conflict('download');
  assert(h.requests.some(request=>request.path==='download'),'副本被下载');
  assert.match(h.notices.at(-1).message,/副本已下载/);
  assert(h.content.innerHTML.includes('教师本地修改'),'下载副本不会顺手丢掉本地修改');

  // 载入最新版本：重新拉取服务器版本，本地修改被明确放弃
  const before=h.requests.filter(request=>request.path==='/source-documents/source').length;
  await h.conflict('reload');
  assert(h.requests.filter(request=>request.path==='/source-documents/source').length>before,'重新载入最新版本');
  assert(!h.content.innerHTML.includes('有未保存修改'),'载入后不再标记为有未保存修改');
  assert(!h.content.innerHTML.includes('教师本地修改'),'本地修改已被明确放弃');
});

test('a non-conflict save failure still surfaces as an error, not a conflict dialog',async t=>{
  const h=harness(t,{source:richSource,apiOverride:path=>{
    if(path==='/resource-revisions/source'){const error=new Error('服务器暂时不可用');error.status=503;throw error;}
    return undefined;
  }});
  h.flow.mount('editor');await h.flow.restore();
  await h.click('save');
  assert.equal(h.dialogs.length,0,'不是冲突就不该弹恢复窗口');
  assert.match(h.notices.at(-1).message,/服务器暂时不可用/);
});

// ── 审核草稿逐条采纳（T4.4）────────────────────────────────────────
const draftWithTwo={...candidateDraft,resources:[
  ...candidateDraft.resources,
  {id:'candidate-lab',type:'experiment',template_id:'forecast-lab-v1',title:'Candidate lab'},
]};

test('a review draft can be adopted one item at a time',async t=>{
  const h=harness(t,{source:{...baseSource,head_revision_id:'input-revision'},
    record:{jobId:'job',jobOperation:'qmd_to_resources'},job:failedReviewJob,reviewDraft:draftWithTwo});
  h.flow.mount('editor');await h.flow.restore();await h.click('review-draft');
  assert(h.content.innerHTML.includes('手动选择内容（已选 2 / 2）'),'默认全选');
  assert(h.content.innerHTML.includes('Candidate exercise'));
  assert(h.content.innerHTML.includes('Candidate lab'));

  h.draftItem(0,false);
  assert(h.content.innerHTML.includes('手动选择内容（已选 1 / 2）'),'取消后计数更新');
  assert(h.content.innerHTML.includes('载入选中的 1 项'),'按钮文案跟着变');
  await h.click('install-review-draft');
  const writes=()=>h.requests.filter(request=>request.method==='POST'&&request.path.endsWith('/review-draft'));
  assert.equal(writes().length,1);
  assert.deepEqual(writes()[0].body.accepted_resource_ids,['candidate-lab'],'只提交选中的资源');
  assert.equal(writes()[0].body.expected_head_revision_id,'input-revision');
});

test('adopting everything keeps the whole-draft contract',async t=>{
  const h=harness(t,{source:{...baseSource,head_revision_id:'input-revision'},
    record:{jobId:'job',jobOperation:'qmd_to_resources'},job:failedReviewJob,reviewDraft:draftWithTwo});
  h.flow.mount('editor');await h.flow.restore();await h.click('review-draft');
  await h.click('install-review-draft');
  const install=h.requests.find(request=>request.method==='POST'&&request.path.endsWith('/review-draft'));
  assert(install,'载入请求已发出');
  assert.equal(install.body.accepted_resource_ids,undefined,'全选时仍按整份草稿安装');
});

test('adopting nothing is refused before any request',async t=>{
  const h=harness(t,{source:{...baseSource,head_revision_id:'input-revision'},
    record:{jobId:'job',jobOperation:'qmd_to_resources'},job:failedReviewJob,reviewDraft:draftWithTwo});
  h.flow.mount('editor');await h.flow.restore();await h.click('review-draft');
  await h.click('draft-select-none');
  assert(h.content.innerHTML.includes('手动选择内容（已选 0 / 2）'),'全不选后计数归零');
  await h.click('install-review-draft');
  assert.equal(h.requests.filter(request=>request.method==='POST'&&request.path.endsWith('/review-draft')).length,0,'一项都不选时不提交');
  assert.match(h.notices.at(-1).message,/至少保留一项资源/);
});

// ── 实时用量与费用（T4.3）──────────────────────────────────────────
test('the generation page shows live usage and cost while it runs',async t=>{
  const h=harness(t,{source:hierarchicalSource,record:{jobId:'job',jobOperation:'word_to_qmd'},
    job:{status:'running',operation:'word_to_qmd',completed_items:1,total_items:3,
      usage:[{chunk:1,input_tokens:100,output_tokens:20}],
      usage_summary:{calls:1,input_tokens:100,output_tokens:20,cached_tokens:0,total_tokens:120,
        cost:{configured:true,currency:'CNY',amount:0.42}}}});
  h.flow.mount('upload');await h.flow.restore();
  assert(h.content.innerHTML.includes('1 次模型调用'),'显示已发生的调用次数');
  assert(h.content.innerHTML.includes('输入 100 / 输出 20 tokens'),'显示输入输出 token');
  assert(h.content.innerHTML.includes('CNY 0.42'),'配置了单价表就显示金额');

  h.setJob({status:'running',operation:'word_to_qmd',completed_items:1,total_items:3,
    usage_summary:{calls:1,input_tokens:100,output_tokens:20,cached_tokens:0,total_tokens:120,
      cost:{configured:false}}});
  await h.poll();
  assert(h.content.innerHTML.includes('未配置单价表，无法折算金额'),'未配置单价表时如实说明而不是显示 0 元');
});

test('the resource form blocks an out-of-range value before calling the server',async t=>{
  const h=harness(t,{source:templatedResourceSource,capabilities:paramCapabilities});
  h.flow.mount('editor');await h.flow.restore();
  await h.editResource(0);
  h.setParam('values','1');h.setParam('method','sma');h.setParam('window','2');
  const writes=()=>h.requests.filter(request=>request.path==='/resource-revisions/source').length;
  await h.submitResource();
  assert.equal(writes(),0,'nothing is sent while validation fails');
  assert.match(h.dialogError,/至少 2 个数字/);
  h.setParam('values','1, 2, 3');
  await h.submitResource();
  assert.equal(writes(),1,'a valid form reaches the server');
});

// ── 插入新块与 runnable（T3.4）──────────────────────────────────────
const codeSource={...baseSource,qmd:{chapter_title:'chapter',blocks:[
  {id:'b1',type:'heading',content:'Section',source_refs:['p1']},
  {id:'c1',type:'pylab',content:{code:'print(1)',language:'python'},source_refs:['p2'],runnable:true},
]}};

test('code blocks expose a runnable toggle that only they get',async t=>{
  const h=harness(t,{source:codeSource});
  h.flow.mount('editor');await h.flow.restore();
  assert(h.content.innerHTML.includes('data-block-runnable="1"'),'代码块有运行开关');
  assert(h.content.innerHTML.includes('允许学生运行这段代码'));
  assert(!h.content.innerHTML.includes('data-block-runnable="0"'),'标题块没有运行开关');
  h.setRunnable(1,false);
  h.flow.mount('editor');
  assert(!/data-block-runnable="1" checked/.test(h.content.innerHTML),'锁定状态被保留');
  h.setRunnable(1,true);
  h.flow.mount('editor');
  assert(/data-block-runnable="1" checked/.test(h.content.innerHTML),'可以再改回允许运行');
});

test('inserted blocks are teacher-owned, runnable and saved with the version',async t=>{
  const h=harness(t,{source:codeSource});
  h.flow.mount('editor');await h.flow.restore();
  await h.click('block-insert~table');
  assert(h.content.innerHTML.includes('data-table-cell="2:0:0"'),'插入的表立刻可以按网格编辑');
  await h.click('block-insert~code');
  assert(h.content.innerHTML.includes('id="edit-block-3"'),'第二个新块也出现在列表里');
  assert.match(h.notices.at(-1).message,/已插入新的代码块/);
  await h.click('save');
  const saved=h.requests.find(request=>request.path==='/resource-revisions/source');
  assert(saved,`保存请求已发出（最后通知：${h.notices.at(-1)?.message||'无'}）`);
  const inserted=saved.body.blocks.at(-1);
  assert(inserted.block_id.startsWith('teacher:'),'新块用 teacher: 前缀的稳定 id');
  assert.equal(inserted.origin,'teacher','新块来源标记为教师');
  assert.equal(inserted.runnable,true,'插入的代码块默认可运行');
  assert.equal(inserted.block_type,'code');
});

test('the generation preset is chosen on the outline page and travels with the job',async t=>{
  // T2.6 / §2.9 F4：预设真正影响 ③ 的规划，所以在 ② 选、随生成请求发出；
  // 它刻意**不进**冻结快照——放进快照会让"换个预设"变成一次教材版本变更。
  const h=harness(t,{source:hierarchicalSource,job:{job_id:'job',status:'queued'}});
  h.flow.mount('upload');await h.flow.restore();
  for(let turn=0;turn<20&&!h.presetValue;turn++)await Promise.resolve();
  assert(h.presetValue,'②页要加载能力目录并渲染生成预设');
  assert.equal(h.presetValue,'undergrad-standard','默认预设来自 capabilities.default_preset_id');
  assert.deepEqual(h.presetOptions.map(option=>option.value),['undergrad-standard','undergrad-intro']);
  assert(h.content.innerHTML.includes('目标 12–24 项互动'),'要写明这个预设会生成多少互动');
  assert(h.content.innerHTML.includes('本科生 · 常规'),'也要写明教学对象');

  h.preset('undergrad-intro');
  assert.equal(h.presetValue,'undergrad-intro');
  assert(h.content.innerHTML.includes('目标 8–16 项互动'),'换预设后说明随之更新，教师才知道自己选了什么');

  h.scope('selected');h.select(2);h.select(5);
  await h.click('confirm');
  const posted=h.requests.filter(request=>request.path==='/generation-jobs').pop();
  assert.equal(posted.body.preset_id,'undergrad-intro','预设必须随生成请求发出');
});

test('the upload page describes the available OCR queue and formula review',async t=>{
  const h=harness(t,{});
  h.flow.mount('upload');
  assert(!h.content.innerHTML.includes('扫描页需先进行 OCR'),'不许暗示平台能替他 OCR');
  assert(h.content.innerHTML.includes('纯扫描页要在平台上排队识别'),'要如实说明当前能力');
  assert(h.content.innerHTML.includes('公式仍需你复核'));
});

test('pages without a text layer are listed for the teacher',async t=>{
  // T1.4：可用块先给教师，问题页列清单——而不是整份拒绝、也不是只丢一句警告。
  const partlyScanned={status:'parsed',source_document:{filename:'chapter7.pdf',
    summary:{pages:9,blocks:12,ocr_required_pages:[3,7]},warnings:[],
    chapters:[{id:'s1',title:'7.1 First',level:1}]}};
  const h=harness(t,{source:partlyScanned,record:{sourceId:'source'}});
  h.flow.mount('upload');await h.flow.restore();
  assert(h.content.innerHTML.includes('2 页没有可提取文字'),'要点明有几页没进来');
  assert(h.content.innerHTML.includes('第 3、7 页'),'要列出具体页码');
  assert(h.content.innerHTML.includes('不会出现在课件里'),'要说清后果');
  assert(h.content.innerHTML.includes('排进识别队列'),'给出可执行的识别入口');
});

test("后台页面暂停轮询、切回前台立即补一次",async t=>{
  const h=harness(t,{source:baseSource,record:{jobId:'job',jobOperation:'word_to_qmd'},job:{status:'running',operation:'word_to_qmd',completed_items:0,total_items:10}});
  h.flow.mount('upload');
  await h.flow.restore();
  // 前台：任务在跑，应排下一次轮询
  assert.ok(h.scheduledPolls>=1,'前台应继续轮询');
  // 页面切到后台：消费当前定时器后不得再排新的
  h.setHidden(true);
  await h.poll();
  assert.equal(h.scheduledPolls,0,'后台不应继续排轮询');
  // 切回前台：通过 visibilitychange 立即补一次
  h.setHidden(false);
  assert.equal(typeof h.events.get('visibilitychange'),'function','应注册 visibilitychange');
  await h.events.get('visibilitychange')();
  await new Promise(resolve=>setImmediate(resolve));
  assert.ok(h.requests.filter(item=>item.path==='/generation-jobs/job').length>=2,'切回前台应立刻补一次读取');
});
