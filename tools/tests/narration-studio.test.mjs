/** 讲解工作室的"哪些小节还需要做"判定（T5.1）。纯函数，直接测。 */
import test from 'node:test';
import assert from 'node:assert/strict';

import {sectionsNeedingWork,summarizeEstimate,confirmableNarrations,sentenceAudioQueue,summarizeAutoRedo,voiceUsage,previewNarrationsForStudio,createNarrationStudio} from '../../web/narration-studio.js';

function studioHarness(t,{sources,sections,history=[],respond,loadPublication}={}){
  const calls=[],notices=[],timers=new Map();let nextTimer=0,html='';
  const previous={setTimeout:globalThis.setTimeout,clearTimeout:globalThis.clearTimeout};
  globalThis.setTimeout=callback=>{timers.set(++nextTimer,callback);return nextTimer;};
  globalThis.clearTimeout=id=>timers.delete(id);
  const esc=value=>String(value??'').replace(/[&<>"']/g,char=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));
  const content={get innerHTML(){return html;},set innerHTML(value){html=value;},querySelector:()=>null,querySelectorAll:()=>[]};
  const sourceId='source_word';
  const blocks=[{block_id:'section_one',block_type:'heading',heading_level:2,content:'第一小节'},{block_id:'body_one',block_type:'paragraph',content:'已生成的第一小节正文'},
    {block_id:'section_two',block_type:'heading',heading_level:2,content:'第二小节'},{block_id:'body_two',block_type:'paragraph',content:'第二小节正文'}];
  const source={head_revision_id:'fresh_revision',qmd:{course_title:'课程',chapter_title:'章节',audience:'本科生',learning_objectives:[],blocks},word_site:{snapshotId:'snapshot'}};
  const api=async(path,options)=>{
    calls.push({path,...options});const result=respond?.(path,options);if(result!==undefined)return result;
    if(path==='/source-documents')return {items:sources||[{source_document_id:sourceId,filename:'教材.docx',status:'directory_confirmed',latest_word_authoring_job:{job_id:'wa_approved',status:'succeeded'}}]};
    if(path==='/word-authoring/jobs/wa_approved/prepare-course')return source;
    if(path===`/source-documents/${sourceId}/narration-sections`)return {items:sections||[{section_block_id:'section_one',title:'第一小节',level:2,characters:100,narration:{narration_id:'nar_one',status:'ready',status_label:'已确认',dubbed:3}}],voice_options:[]};
    if(path==='/narration-auto-redo')return null;
    if(path===`/source-documents/${sourceId}/teaching-video-jobs`&&options?.method!=='POST')return {items:history};
    if(path===`/source-documents/${sourceId}`)return source;
    if(path===`/resource-revisions/${sourceId}`)return {revision_id:'saved_video_revision'};
    throw new Error('Unexpected request '+path);
  };
  const studio=createNarrationStudio({api,content,esc,notify:(message,error)=>notices.push({message,error}),icon:()=>'',openDialog(){},dialog:{},dialogBody:{},...(loadPublication?{loadPublication}:{})});
  t.after(()=>{studio.leave();globalThis.setTimeout=previous.setTimeout;globalThis.clearTimeout=previous.clearTimeout;});
  return {studio,content,calls,notices,source,sourceId,
    async click(attribute,value){const button={dataset:{[attribute]:value},disabled:false};const key=attribute.replace(/[A-Z]/g,char=>'-'+char.toLowerCase());await studio.onClick({target:{closest:selector=>selector.split(',').includes(`[data-${key}]`)?button:null}});},
    async poll(){const next=[...timers][0];assert(next,'video polling is scheduled');timers.delete(next[0]);await next[1]();},
    get scheduled(){return timers.size;}};
}

test('a completed Word course is available in narration before its section index has been prepared',async t=>{
  const h=studioHarness(t);await h.studio.mount(h.sourceId);
  assert.equal(h.studio.state.sourceId,h.sourceId);assert.match(h.content.innerHTML,/第一小节/);assert.doesNotMatch(h.content.innerHTML,/还没有可制作讲解的课程/);
  const prepare=h.calls.findIndex(call=>call.path.endsWith('/prepare-course')),sections=h.calls.findIndex(call=>call.path.endsWith('/narration-sections'));
  assert(prepare>=0&&prepare<sections);assert.match(h.content.innerHTML,/制作教学视频/);assert.match(h.content.innerHTML,/下一步：预览与发布/);
  assert(!h.calls.some(call=>call.path==='/word-authoring/jobs'||call.path.endsWith('/narrations')));
});

test('unfinished Word courses do not appear as ready courses for narration',async t=>{
  const h=studioHarness(t,{sources:[{source_document_id:'pending',status:'directory_confirmed',latest_word_authoring_job:{job_id:'wa_pending',status:'running'}}]});
  await h.studio.mount('pending');assert.match(h.content.innerHTML,/还没有可制作讲解的课程/);assert(!h.calls.some(call=>call.method==='POST'));
});

test('entering narration agent while another course is still generating selects a ready course instead of failing',async t=>{
  const h=studioHarness(t,{
    sources:[
      {source_document_id:'pending_job',filename:'正在生成.docx',status:'directory_confirmed',latest_word_authoring_job:{job_id:'wa_pending',status:'running'}},
      {source_document_id:'source_word',filename:'已完成课程.docx',chapter_title:'第1章 贝叶斯基础',status:'resources_ready',latest_word_authoring_job:{job_id:'wa_approved',status:'succeeded'}},
    ],
    loadPublication:async()=>({status:'published',version:'v20261222'}),
  });
  await h.studio.mount('pending_job');
  assert.equal(h.studio.state.sourceId,'source_word');
  assert.match(h.content.innerHTML,/第1章 贝叶斯基础/);
  assert.match(h.content.innerHTML,/已发布/);
  assert.match(h.content.innerHTML,/下一步：预览与发布（更新版本）/);
  assert.doesNotMatch(h.content.innerHTML,/正在生成\.docx/);
});

test('section video creation uses confirmed narration, polls its real job and saves it only in the selected section',async t=>{
  const digest='a'.repeat(64),queued={job_id:'video_job',narration_id:'nar_one',status:'queued'},complete={...queued,status:'succeeded',result:{digest,url:'/api/v1/video.mp4',duration_seconds:60}};
  const h=studioHarness(t,{respond:(path,options)=>{
    if(path==='/source-documents/source_word/teaching-video-jobs'&&options?.method==='POST')return queued;
    if(path==='/teaching-video-jobs/video_job')return complete;
    if(path==='/teaching-video-jobs/video_job/attach')return {source_document_id:'source_word',result:complete.result};
  }});
  await h.studio.mount(h.sourceId);await h.click('narVideo','section_one');
  const submitted=h.calls.find(call=>call.path.endsWith('/teaching-video-jobs')&&call.method==='POST');
  assert.deepEqual(submitted.body,{narration_id:'nar_one'});assert.match(h.content.innerHTML,/视频任务已提交/);
  await h.poll();assert.match(h.content.innerHTML,/插入本小节/);assert.match(h.content.innerHTML,/<video/);
  await h.click('narVideoInsert','section_one');
  const saved=h.calls.find(call=>call.path==='/resource-revisions/source_word');assert(saved);assert.equal(saved.body.expected_head_revision_id,'fresh_revision');
  assert.deepEqual(saved.body.blocks.map(block=>block.block_id),['section_one','body_one','teacher:video-'+digest.slice(0,24),'section_two','body_two']);
  assert.equal(saved.body.blocks[2].content.media_digest,digest);assert.equal(saved.body.blocks[2].content.section_block_id,'section_one');assert.equal(saved.body.blocks[2].runnable,false);
  assert.match(h.content.innerHTML,/已插入本小节/);assert.equal(h.scheduled,0);
  assert(!h.calls.some(call=>call.path==='/teaching-video-jobs'&&call.method==='POST'));
  assert(!h.calls.some(call=>/\/narrations$/.test(call.path)&&call.method==='POST'));
});

test('section video retry and cancellation target the existing job without making a new narration',async t=>{
  const failed={job_id:'video_failed',narration_id:'nar_one',status:'failed',error:'合成失败'};
  const h=studioHarness(t,{history:[failed],respond:path=>path==='/teaching-video-jobs/video_failed/retry'?{...failed,status:'queued'}:path==='/teaching-video-jobs/video_failed/cancel'?{...failed,status:'cancelled'}:undefined});
  await h.studio.mount(h.sourceId);assert.match(h.content.innerHTML,/合成失败/);
  await h.click('narVideoRetry','section_one');assert.equal(h.studio.state.videoJobs.section_one.status,'queued');
  await h.click('narVideoCancel','section_one');assert.equal(h.studio.state.videoJobs.section_one.status,'cancelled');assert.equal(h.scheduled,0);
  assert(!h.calls.some(call=>call.path.endsWith('/narrations')||call.path==='/teaching-video-jobs'));
});

test('an unconfirmed narration cannot start a section video',async t=>{
  const h=studioHarness(t,{sections:[{section_block_id:'section_one',title:'第一小节',narration:{narration_id:'nar_one',status:'review_required'}}]});
  await h.studio.mount(h.sourceId);assert.doesNotMatch(h.content.innerHTML,/data-nar-video="section_one"/);
  await assert.rejects(h.click('narVideo','section_one'),/先完成本小节的讲解配音并确认/);
  assert(!h.calls.some(call=>call.path.endsWith('/teaching-video-jobs')&&call.method==='POST'));
});

test('a revision conflict leaves the video available and does not report that it was inserted',async t=>{
  const complete={job_id:'video_job',narration_id:'nar_one',status:'succeeded',result:{digest:'b'.repeat(64),url:'/api/v1/video.mp4'}};
  const h=studioHarness(t,{history:[complete],respond:path=>{
    if(path==='/teaching-video-jobs/video_job/attach')return {source_document_id:'source_word',result:complete.result};
    if(path==='/resource-revisions/source_word')throw Object.assign(new Error('版本冲突'),{code:'REVISION_CONFLICT'});
  }});
  await h.studio.mount(h.sourceId);await h.click('narVideoInsert','section_one');assert.match(h.content.innerHTML,/课程已被更新/);assert.doesNotMatch(h.content.innerHTML,/已插入本小节/);
  assert(!h.notices.some(notice=>notice.message.includes('已保存到本小节')));
});

const entry=(id,narration)=>({section_block_id:id,narration});

test('sections without a narration always need work',()=>{
  const result=sectionsNeedingWork([entry('s1',null),entry('s2',undefined)]);
  assert.deepEqual(result.map(item=>item.section_block_id),['s1','s2']);
});

test('only confirmed narrations are considered done',()=>{
  const result=sectionsNeedingWork([
    entry('ready',{status:'ready'}),
    entry('draft',{status:'draft'}),
    entry('review',{status:'review_required'}),
    entry('generating',{status:'generating'}),
  ]);
  assert.deepEqual(result.map(item=>item.section_block_id),['draft','review','generating'],
    '已确认的才排除；其余都要重做或继续');
});

test('a confirmed narration whose text changed still needs work',()=>{
  const result=sectionsNeedingWork([entry('stale',{status:'ready',stale:true})]);
  assert.deepEqual(result.map(item=>item.section_block_id),['stale'],
    '正文改动后的讲解虽然已确认，也必须重做');
});

test('a whole course collapses to one selection',()=>{
  const sections=[entry('a',null),entry('b',{status:'ready'}),entry('c',{status:'draft'}),entry('d',{status:'ready',stale:true})];
  assert.deepEqual(sectionsNeedingWork(sections).map(item=>item.section_block_id),['a','c','d']);
});

test('a missing or malformed list is handled without throwing',()=>{
  assert.deepEqual(sectionsNeedingWork(undefined),[]);
  assert.deepEqual(sectionsNeedingWork(null),[]);
  assert.deepEqual(sectionsNeedingWork([null,{},entry('ok',null)]).map(item=>item.section_block_id),['ok']);
});

// ── 生成前的时长与费用预估（T5.2）──────────────────────────────────
test('the estimate summarises duration and money for the teacher',()=>{
  const view=summarizeEstimate({estimated_minutes:12.5,estimated_seconds:750,total_characters:3300,
    skipped_sections:['a'],assumptions:['假设一','假设二'],
    cost:{configured:true,currency:'CNY',total_min:1.6,total_max:2.3}});
  assert.equal(view.durationText,'12.5 分钟');
  assert.equal(view.characters,3300);
  assert.equal(view.costText,'约 CNY 1.6–2.3');
  assert.equal(view.skippedCount,1);
  assert.deepEqual(view.assumptions,['假设一','假设二']);
});

test('short estimates are shown in seconds rather than a rounded-down zero',()=>{
  assert.equal(summarizeEstimate({estimated_minutes:0.4,estimated_seconds:24}).durationText,'24 秒');
  assert.equal(summarizeEstimate({estimated_seconds:59}).durationText,'59 秒');
  assert.equal(summarizeEstimate({estimated_seconds:60,estimated_minutes:1}).durationText,'1 分钟');
});

test('unconfigured pricing says so instead of showing zero yuan',()=>{
  const view=summarizeEstimate({estimated_seconds:60,cost:{configured:false,currency:'CNY'}});
  assert.equal(view.costText,'未配置单价表，无法折算金额');
  assert(!view.costText.includes('0'));
});

test('partially configured pricing lists what is missing',()=>{
  const view=summarizeEstimate({estimated_seconds:60,skipped_sections:[],
    cost:{configured:true,currency:'CNY',total_min:0.4,total_max:1.1,missing:['配音单价']}});
  assert.deepEqual(view.missing,['配音单价']);
  assert.equal(view.skippedCount,0);
});

test('an empty or absent estimate degrades quietly',()=>{
  for(const value of [undefined,null,{}]){
    const view=summarizeEstimate(value);
    assert.equal(view.durationText,'0 秒');
    assert.equal(view.characters,0);
    assert.equal(view.costText,'未配置单价表，无法折算金额');
    assert.deepEqual(view.assumptions,[]);
  }
});

// ── 整章确认与连续试听（T5.3）─────────────────────────────────────
const narration=(id,extra={})=>({narration_id:`nar_${id}`,status:'review_required',
  sentence_count:4,dubbed:4,stale:false,...extra});

test('only fully dubbed and unchanged narrations can be confirmed in bulk',()=>{
  const plan=confirmableNarrations([
    {section_block_id:'a',title:'第一节',narration:narration('a')},
    {section_block_id:'b',title:'第二节',narration:narration('b',{dubbed:2})},
    {section_block_id:'c',title:'第三节',narration:narration('c',{stale:true})},
    {section_block_id:'d',title:'第四节',narration:narration('d',{status:'generating'})},
    {section_block_id:'e',title:'第五节',narration:narration('e',{status:'ready'})},
  ]);
  assert.deepEqual(plan.confirmable.map(row=>row.narration_id),['nar_a']);
  assert.equal(plan.alreadyReady,1,'已确认的既不重复提交，也不算被拦下');
  assert.deepEqual(plan.blocked.map(row=>[row.narration_id,row.reason]),[
    ['nar_b','还有句子没有配音'],
    ['nar_c','教材内容已修改，请重新生成后再确认'],
    ['nar_d','正在生成，请等它完成'],
  ]);
});

test('the confirm plan ignores sections that have no narration yet',()=>{
  const plan=confirmableNarrations([{section_block_id:'a',narration:null},{section_block_id:'b'},null,{}]);
  assert.deepEqual(plan.confirmable,[]);
  assert.deepEqual(plan.blocked,[]);
  assert.equal(plan.alreadyReady,0);
});

test('the audio queue flattens narrations in order and skips undubbed sentences',()=>{
  const queue=sentenceAudioQueue([
    {id:'nar_1',section_title:'第一节',scenes:[
      {sentences:[{id:'s1',audio_hash:'h1'},{id:'s2',audio_hash:null}]},
      {sentences:[{id:'s3',audio_hash:'h3'}]}]},
    {id:'nar_2',section_title:'第二节',scenes:[{sentences:[{id:'s4',audio_hash:'h4'}]}]},
  ]);
  assert.deepEqual(queue.map(item=>item.url),[
    '/api/v1/narrations/nar_1/audio/h1',
    '/api/v1/narrations/nar_1/audio/h3',
    '/api/v1/narrations/nar_2/audio/h4',
  ]);
  assert.deepEqual(queue.map(item=>item.section_title),['第一节','第一节','第二节']);
});

test('the audio queue tolerates missing pieces',()=>{
  assert.deepEqual(sentenceAudioQueue(undefined),[]);
  assert.deepEqual(sentenceAudioQueue([null,{},{id:'nar_1'},{id:'nar_2',scenes:null}]),[]);
});

// ── 自动重做账本与开关（T5.4 第 2/2 步）──────────────────────────
test('the auto-redo ledger summarises this month and keeps the switch state',()=>{
  const view=summarizeAutoRedo({auto_redo:true,
    this_month:{month:'2026-10',events:3,sections:5,scheduled:3},
    warning:{threshold:2,count:3,message:'本月已自动重做 3 次讲解，超过提醒阈值 2 次。只提醒，不限制。'},
    events:[{at:'2026-10-09T10:00:00+00:00',auto_redo:true,section_block_ids:['a','b'],
             sections:[{title:'一'},{title:'二'}]},
            {at:'2026-10-08T10:00:00+00:00',auto_redo:false,section_block_ids:['c'],sections:[]}]});
  assert.equal(view.monthEvents,3);
  assert.equal(view.monthSections,5);
  assert.equal(view.autoRedo,true);
  assert.equal(view.warning.count,3);
  assert.deepEqual(view.rows.map(row=>[row.count,row.autoRedo,row.titles]),[
    [2,true,['一','二']],
    [1,false,[]],
  ]);
});

test('an empty ledger degrades quietly and defaults to auto-redo on',()=>{
  const view=summarizeAutoRedo({auto_redo:false,this_month:{events:0,sections:0},warning:null,events:[]});
  assert.equal(view.monthEvents,0);
  assert.equal(view.autoRedo,false);
  assert.equal(view.warning,null);
  assert.deepEqual(view.rows,[]);
  for(const value of [undefined,null,{}]){
    const empty=summarizeAutoRedo(value);
    assert.equal(empty.monthEvents,0);
    assert.equal(empty.autoRedo,true,'缺字段时按"默认开启自动重做"理解');
  }
});

// ── 讲解与助教共用音色（T5.5）──────────────────────────────────────
test('one voice across the course is not flagged as mixed',()=>{
  const usage=voiceUsage([
    {section_block_id:'a',narration:{voice:{voice:'longxiaochun_v2'}}},
    {section_block_id:'b',narration:{voice:{voice:'longxiaochun_v2'}}},
    {section_block_id:'c',narration:null},
  ]);
  assert.deepEqual(usage.voices,['longxiaochun_v2']);
  assert.equal(usage.mixed,false);
});

test('two voices in one course are flagged so the teacher notices',()=>{
  const usage=voiceUsage([
    {section_block_id:'a',narration:{voice:{voice:'longxiaochun_v2'}}},
    {section_block_id:'b',narration:{voice:{voice:'longcheng_v2'}}},
  ]);
  assert.deepEqual(usage.voices.sort(),['longcheng_v2','longxiaochun_v2']);
  assert.equal(usage.mixed,true);
});

test('sections without a voice do not count as a mixture',()=>{
  for(const value of [undefined,null,[]]){
    assert.deepEqual(voiceUsage(value),{voices:[],mixed:false});
  }
  assert.deepEqual(voiceUsage([{narration:null},{},{narration:{voice:{}}}]).voices,[]);
});

test('studio preview merges an unconfirmed section narration alongside confirmed sections without status filtering',()=>{
  const confirmed=[{section_block_id:'sec_six',section_title:'实体经济的网络传播',scenes:[{id:'s6',title:'旧讲解',sentences:[]}]}];
  const draft={section_block_id:'sec_three',section_title:'序贯违约：把级联变成可计算的递推',status:'review_required',scenes:[{id:'s3',title:'新讲解',sentences:[]}]};
  const merged=previewNarrationsForStudio(confirmed,draft);
  assert.deepEqual(merged.map(item=>item.section_block_id),['sec_six','sec_three']);
  assert.equal(Object.hasOwn(merged[1],'status'),false);
  const updated=previewNarrationsForStudio(confirmed,{section_block_id:'sec_six',section_title:'实体经济的网络传播（已改）',status:'review_required',scenes:[{id:'s6_new',title:'改后讲解',sentences:[]}]});
  assert.equal(updated.length,1);
  assert.equal(updated[0].scenes[0].id,'s6_new');
  assert.deepEqual(previewNarrationsForStudio(confirmed,{section_block_id:'sec_empty',scenes:[]}).map(item=>item.section_block_id),['sec_six']);
});

test('clicking student preview in narration studio includes the current unconfirmed Word section so its lightbulb and sidebar badge render',async t=>{
  const dialogs=[];
  const url=`/api/v1/word-course-assets/${'z'.repeat(43)}/site/index.html`;
  const confirmedNarration={section_block_id:'section_two',section_title:'第二小节',scenes:[{id:'sc2',title:'已确认',sentences:[{id:'s2',caption:'旧讲稿',audio_hash:'a'.repeat(64),duration_ms:1000}]}]};
  const pendingRecord={id:'nar_one',source_document_id:'source_word',section_block_id:'section_one',section_title:'第一小节',status:'review_required',scenes:[{id:'sc1',title:'待确认场景',sentences:[{id:'s1',caption:'新讲稿',audio_hash:'b'.repeat(64),duration_ms:1000}]}]};
  const calls=[],notices=[];let html='';
  const esc=value=>String(value??'').replace(/[&<>"']/g,char=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));
  const content={get innerHTML(){return html;},set innerHTML(value){html=value;},querySelector:()=>null,querySelectorAll:()=>[]};
  const source={head_revision_id:'rev1',qmd:{course_title:'课程',chapter_title:'章节',audience:'本科生',learning_objectives:[],blocks:[{block_id:'section_one',block_type:'heading',heading_level:2,content:'第一小节'},{block_id:'section_two',block_type:'heading',heading_level:2,content:'第二小节'}]},word_site:{snapshotId:'ws',entry:'site/index.html',sectionAnchors:{section_one:'sec-1',section_two:'sec-2'}}};
  const api=async(path,options)=>{
    calls.push({path,...options});
    if(path==='/source-documents')return {items:[{source_document_id:'source_word',filename:'教材.docx',status:'resources_ready'}]};
    if(path==='/source-documents/source_word/narration-sections')return {items:[{section_block_id:'section_one',title:'第一小节',level:2,characters:100,narration:{narration_id:'nar_one',status:'review_required',status_label:'待确认',dubbed:1}},{section_block_id:'section_two',title:'第二小节',level:2,characters:100,narration:{narration_id:'nar_two',status:'ready',status_label:'已确认',dubbed:1}}],voice_options:[]};
    if(path==='/narration-auto-redo')return null;
    if(path==='/source-documents/source_word/teaching-video-jobs')return {items:[]};
    if(path==='/narrations/nar_one')return {narration:pendingRecord,view:{stale:false}};
    if(path==='/source-documents/source_word')return source;
    if(path==='/source-documents/source_word/narration-playback')return {narrations:[confirmedNarration],audio_base:'/api/v1/source-documents/source_word/narration-audio/'};
    if(path==='/source-documents/source_word/word-course-preview')return {wordSite:{...source.word_site,url}};
    throw new Error('Unexpected '+path);
  };
  const dialog={classList:{add(){},remove(){}},addEventListener(){}};
  const dialogBody={querySelector:()=>null};
  const studio=createNarrationStudio({api,content,esc,notify:(message,error)=>notices.push({message,error}),icon:()=>'',openDialog:(title,body)=>dialogs.push({title,body}),dialog,dialogBody});
  t.after(()=>studio.leave());
  await studio.mount('source_word');
  const openBtn={dataset:{narOpen:'nar_one'},disabled:false};
  await studio.onClick({target:{closest:sel=>sel==='[data-nar-open]'?openBtn:null}});
  const previewBtn={dataset:{},disabled:false};
  await studio.onClick({target:{closest:sel=>sel==='[data-nar-lesson-preview]'?previewBtn:null}});
  assert.equal(dialogs.length,1);
  assert.match(dialogs[0].title,/当前小节待确认/);
  assert.match(dialogs[0].body,/2 个小节/);
  assert.match(dialogs[0].body,/第一小节/);
  assert.match(dialogs[0].body,/第二小节/);
  assert(notices.some(item=>item.message.includes('待确认')));
});
