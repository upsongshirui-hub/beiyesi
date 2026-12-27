// 智慧讲解工作室：选课程 → 勾选小节 → 生成 → 预览 / 改稿 / 重配音 / 确认。
import {renderNarrationPlayer,mountNarrationPlayer,narrationDuration,formatClock} from './narration-player.js?v=20261224-video-opt2';
import {renderLessonPreview,mountLessonPreview} from './lesson-preview.js?v=20261224-video-opt2';
import {renderWordCoursePreview,mountWordCoursePreview} from './word-course-preview.js?v=20261224-video-opt2';
import {createDisclosureState} from './disclosure-state.js';
import {renderWaiting,renderTaskProgress} from './request-feedback.js';

const escape=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const LAYOUT_LABELS={question:'开场提问',formula:'公式拆解',points:'要点卡',compare:'对比',steps:'步骤',figure:'教材原图',table:'例题表',summary:'小结'};
const STATUS_LABEL={ready:'已确认',review_required:'待确认',draft:'草稿',generating:'生成中',stale:'教材已修改，待复核',failed:'生成失败'};
const STATUS_KINDS={ready:'ok',review_required:'wait',draft:'wait',generating:'busy',stale:'warn',failed:'bad'};

// 哪些小节还需要做讲解（T5.1）：缺讲稿的、还没确认的、以及正文改动后过期的。
// 抽成纯函数导出，便于直接测试这条判定规则。畸形条目（缺小节 id）直接忽略——
// 选进去也没法为它生成任何东西。
export const sectionsNeedingWork=entries=>(Array.isArray(entries)?entries:[])
  .filter(entry=>entry&&typeof entry==='object'&&typeof entry.section_block_id==='string'&&entry.section_block_id)
  .filter(entry=>{
    const record=entry.narration;
    return !record||Boolean(record.stale)||record.status!=='ready';
  });

// 整章确认（T5.3）：哪些讲解可以直接确认、哪些不行、为什么。
// 规则与后端 confirm-batch 保持一致，前端据此提前显示，避免"点了才报错"。
export function confirmableNarrations(entries){
  const confirmable=[],blocked=[];
  let alreadyReady=0;
  for(const entry of (Array.isArray(entries)?entries:[])){
    const record=entry&&entry.narration;
    if(!record||!record.narration_id)continue;
    const row={narration_id:record.narration_id,section_block_id:entry.section_block_id,title:entry.title||''};
    if(record.status==='ready'){alreadyReady+=1;continue;}
    if(record.status==='generating'){blocked.push({...row,reason:'正在生成，请等它完成'});continue;}
    if((Number(record.sentence_count)||0)>(Number(record.dubbed)||0)){
      blocked.push({...row,reason:'还有句子没有配音'});continue;
    }
    if(record.stale){blocked.push({...row,reason:'教材内容已修改，请重新生成后再确认'});continue;}
    confirmable.push(row);
  }
  return {confirmable,blocked,alreadyReady};
}

// 连续试听（T5.3）：把多个讲解按小节顺序摊平成一条音频队列。
// 没有配音的句子直接跳过，而不是插一段静音。
export function sentenceAudioQueue(records){
  const queue=[];
  for(const record of (Array.isArray(records)?records:[])){
    if(!record||!record.id)continue;
    for(const scene of (record.scenes||[])){
      for(const sentence of (scene.sentences||[])){
        if(!sentence.audio_hash)continue;
        queue.push({url:`/api/v1/narrations/${encodeURIComponent(record.id)}/audio/${sentence.audio_hash}`,
          section_title:record.section_title||'',sentence_id:sentence.id||''});
      }
    }
  }
  return queue;
}

// 把后端返回的预估整理成展示口径（T5.2）。纯函数导出，便于直接测。
// 关键规则：没有单价表就说"无法折算"，绝不显示 0 元。
export function summarizeEstimate(estimate){
  const cost=(estimate&&estimate.cost)||{};
  const minutes=Number((estimate&&estimate.estimated_minutes)||0);
  const seconds=Number((estimate&&estimate.estimated_seconds)||0);
  return {
    durationText:minutes>=1?`${minutes} 分钟`:`${seconds} 秒`,
    characters:Number((estimate&&estimate.total_characters)||0),
    costText:cost.configured
      ?`约 ${cost.currency||'CNY'} ${cost.total_min}–${cost.total_max}`
      :'未配置单价表，无法折算金额',
    missing:(cost.missing||[]).map(String),
    skippedCount:((estimate&&estimate.skipped_sections)||[]).length,
    assumptions:((estimate&&estimate.assumptions)||[]).map(String),
  };
}

// 自动重做账本的展示口径（T5.4）。纯函数导出，便于直接测。
export function summarizeAutoRedo(ledger){
  const month=(ledger&&ledger.this_month)||{};
  const events=Array.isArray(ledger&&ledger.events)?ledger.events:[];
  return {
    monthEvents:Number(month.events)||0,
    monthSections:Number(month.sections)||0,
    autoRedo:(ledger&&ledger.auto_redo)!==false,
    warning:(ledger&&ledger.warning)||null,
    rows:events.map(event=>({
      at:String((event&&event.at)||''),
      count:((event&&event.section_block_ids)||[]).length,
      autoRedo:(event&&event.auto_redo)!==false,
      titles:((event&&event.sections)||[]).map(item=>item&&item.title).filter(Boolean),
    })),
  };
}

// 同一门课里出现过几种音色（T5.5）：讲解与智能助教共用音色，课件内部也不该出现两种嗓音。
// 纯函数导出，便于直接测。
export function voiceUsage(entries){
  const voices=new Set();
  for(const entry of (Array.isArray(entries)?entries:[])){
    const voice=entry&&entry.narration&&entry.narration.voice&&entry.narration.voice.voice;
    if(voice)voices.add(String(voice));
  }
  return {voices:[...voices],mixed:voices.size>1};
}

// 讲解工作室里的“学生视角预览”要让教师在点“确认无误”前就看到当前小节在网页里的
// 灯泡入口与左侧栏“讲解”标识，因此把当前正在审核的小节合并进已确认播放清单中；
// 已发布与“预览与发布”页面仍严格只读已确认清单，不把未确认内容放进学生端。
export function previewNarrationsForStudio(playbackNarrations,record){
  const list=(Array.isArray(playbackNarrations)?playbackNarrations:[])
    .filter(item=>item&&typeof item==='object'&&typeof item.section_block_id==='string'&&item.section_block_id&&Array.isArray(item.scenes)&&item.scenes.length)
    .map(item=>({section_block_id:item.section_block_id,section_title:item.section_title||'',scenes:item.scenes}));
  if(record&&typeof record==='object'&&typeof record.section_block_id==='string'&&record.section_block_id&&Array.isArray(record.scenes)&&record.scenes.length){
    const current={section_block_id:record.section_block_id,section_title:record.section_title||'',scenes:record.scenes};
    const index=list.findIndex(item=>item.section_block_id===current.section_block_id);
    if(index>=0)list[index]=current;else list.push(current);
  }
  return list;
}

export function createNarrationStudio({api,content,notify,openDialog,dialog,dialogBody,icon,esc,loadPublication}){
  const disclosures=createDisclosureState(content);
  const state={sources:[],sourceId:'',publication:null,sections:[],selected:new Set(),style:'concept',minutes:3,voice:'',
               speechRate:1,ttsReady:true,voiceOptions:[],jobId:'',poll:null,narrationId:'',record:null,
               view:'list',busy:'',error:'',estimate:null,estimating:false,playing:null,confirmReport:null,
               autoRedo:null,sharedVoice:null,jobProgress:null,videoJobs:{},videoBusy:'',videoError:'',insertedVideos:new Set()};
  let timer=null,videoTimer=null,videoRead=null,currentAudio=null,active=false,mountEpoch=0,sectionEpoch=0,jobRead=null;

  function leave(){active=false;mountEpoch++;sectionEpoch++;disclosures.leave();if(timer){clearTimeout(timer);timer=null;}clearTimeout(videoTimer);videoTimer=null;state.jobId='';}

  async function mount(preferred){
    disclosures.leave();
    active=true;const epoch=++mountEpoch;
    content.innerHTML='<div class="loading-state"><span class="loading-dot"></span>正在打开智慧讲解agent…</div>';
    const listing=await api('/source-documents');
    if(!active||epoch!==mountEpoch)return;
    // Word 成果经过审核即可接入现有小节讲解；准备索引不会再次生成教案。
    const narratable=['qmd_ready','resources_ready','resources_review_draft'];
    const isNarratable=item=>Boolean(item&&(narratable.includes(item.status)||item.latest_word_authoring_job?.status==='succeeded'));
    state.sources=(listing.items||[]).filter(isNarratable);
    if(!state.sources.length){
      state.sourceId='';state.publication=null;
      content.innerHTML=`<div class="empty-state tg-studio-empty"><span class="empty-icon">${icon('mic')}</span><h3>还没有可制作讲解的课程</h3><p>先在「制作教学网页」中完成一份教学网页（或从「教学网页库」打开已有课程），即可在这里选择它制作小节讲解与教学视频；也可以切换到上方「自主教学视频」按主题直接创作。</p><div class="row tg-studio-empty-actions"><a class="btn primary" href="#upload">${icon('upload')}前往制作教学网页</a><a class="btn" href="#lessons">${icon('webpage')}查看教学网页库</a></div></div>`;
      return;
    }
    const wanted=preferred||state.sourceId;
    const nextSource=state.sources.some(item=>item.source_document_id===wanted)?wanted:state.sources[0].source_document_id;
    if(nextSource!==state.sourceId){state.view='list';state.record=null;state.selected.clear();}
    state.sourceId=nextSource;
    await loadSections();
  }

  async function loadSections(){
    const sourceId=state.sourceId,epoch=++sectionEpoch;
    clearTimeout(videoTimer);videoTimer=null;
    state.videoBusy='';
    state.publication=null;
    const source=state.sources.find(item=>item.source_document_id===sourceId);
    const wordJob=source?.latest_word_authoring_job;
    if(wordJob?.status==='succeeded'){
      await api(`/word-authoring/jobs/${encodeURIComponent(wordJob.job_id)}/prepare-course`,{method:'POST',body:{}});
      if(!active||epoch!==sectionEpoch||sourceId!==state.sourceId)return;
    }
    const pubPromise=typeof loadPublication==='function'?loadPublication(sourceId).catch(()=>null):Promise.resolve(null);
    const [data,ledger,videos,publication]=await Promise.all([
      api(`/source-documents/${encodeURIComponent(sourceId)}/narration-sections`),
      api('/narration-auto-redo').catch(()=>state.autoRedo),
      api(`/source-documents/${encodeURIComponent(sourceId)}/teaching-video-jobs`).catch(()=>({items:[]})),
      pubPromise,
    ]);
    if(!active||epoch!==sectionEpoch||sourceId!==state.sourceId)return;
    state.publication=publication||null;
    state.autoRedo=ledger;
    state.sharedVoice=data.shared_voice||null;
    state.sections=data.items||[];
    state.videoJobs={};state.videoError='';
    for(const job of videos.items||[]){
      const entry=state.sections.find(item=>item.narration?.narration_id===job.narration_id);
      if(entry)state.videoJobs[entry.section_block_id]=job;
    }
    state.voiceOptions=data.voice_options||[];
    state.ttsReady=data.tts_ready!==false;
    if(!state.voice)state.voice=state.voiceOptions[0]?.id||'';
    for(const id of [...state.selected])if(!state.sections.some(item=>item.section_block_id===id))state.selected.delete(id);
    render();
    scheduleVideoPoll();
  }

  function sourceLabel(item){
    return item?.chapter_title||item?.chapters?.[0]?.title||item?.filename||'未命名教学网页';
  }
  function sourceSelector(){
    return `<select id="narration-source" aria-label="选择教学网页">${state.sources.map(item=>`<option value="${esc(item.source_document_id)}"${item.source_document_id===state.sourceId?' selected':''}>${esc(sourceLabel(item))}</option>`).join('')}</select>`;
  }

  function sectionRow(entry){
    const record=entry.narration,checked=state.selected.has(entry.section_block_id);
    const status=record?`<span class="nar-status ${STATUS_KINDS[record.status]||''}">${esc(record.status_label)}</span>`:'<span class="nar-status">未制作</span>';
    const meta=[`${entry.characters} 字`,entry.formulas?`${entry.formulas} 个公式`:'',entry.figures?`${entry.figures} 张图`:'',
                entry.tables?`${entry.tables} 张表`:'',entry.experiments?`${entry.experiments} 个实验`:''].filter(Boolean).join(' · ');
    const video=state.videoJobs[entry.section_block_id],videoWorking=video&&['queued','running','retrying'].includes(video.status);
    const actions=(record&&record.status!=='generating'?`<button type="button" class="btn small" data-nar-open="${esc(record.narration_id)}">${record.status==='ready'?'查看':'预览与审核'}</button>`:'')+
      (record?.status==='ready'&&!record.stale?`<button type="button" class="btn small" data-nar-video="${esc(entry.section_block_id)}"${videoWorking||state.videoBusy?' disabled':''}>${videoWorking?'视频制作中':video?.status==='succeeded'?'查看教学视频':'制作教学视频'}</button>`:'');
    return `<li class="nar-section${checked?' selected':''}${entry.level===3?' sub':''}">
      <label class="nar-pick"><input type="checkbox" data-nar-pick="${esc(entry.section_block_id)}"${checked?' checked':''}${record&&record.status==='generating'?' disabled':''}>
      <span class="nar-section-title">${esc(entry.title)}</span></label>
      <span class="nar-section-meta">${esc(meta)}</span><span class="nar-section-status">${status}</span><span class="nar-section-actions">${actions}</span></li>`;
  }

  // 一门课一次生成全部小节（T5.1）：一键选出所有还没确认的小节。
  function pendingIds(){
    return sectionsNeedingWork(state.sections).map(entry=>entry.section_block_id);
  }
  // 生成前的总时长与费用预估（T5.2）：只做本地计算，不生成、不合成。
  // 整章确认与连续试听（T5.3）。
  async function confirmAll(){
    const plan=confirmableNarrations(state.sections);
    if(!plan.confirmable.length){notify('没有需要确认的讲解。',true);return;}
    state.busy=`正在确认 ${plan.confirmable.length} 个讲解…`;state.error='';state.confirmReport=null;render();
    try{
      const titles=new Map(plan.confirmable.concat(plan.blocked).map(row=>[row.narration_id,row.title]));
      const data=await api(`/source-documents/${encodeURIComponent(state.sourceId)}/narrations/confirm-batch`,
        {method:'POST',body:{narration_ids:plan.confirmable.map(row=>row.narration_id)}});
      state.confirmReport={confirmed_count:data.confirmed_count||0,
        blocked:(data.blocked||[]).map(item=>({...item,
          title:titles.get(item.narration_id)||item.section_block_id||item.narration_id}))};
      state.busy='';
      await loadSections();
      notify(`已确认 ${state.confirmReport.confirmed_count} 个讲解${state.confirmReport.blocked.length?'，部分未能确认':''}。`);
    }catch(error){state.busy='';state.error='批量确认失败：'+error.message;render();}
  }
  async function playAll(){
    const ids=state.sections.filter(entry=>entry.narration&&(entry.narration.dubbed||0)>0)
      .map(entry=>entry.narration.narration_id);
    if(!ids.length){notify('还没有可以试听的配音。',true);return;}
    state.busy=`正在准备连续试听（${ids.length} 个小节）…`;state.error='';render();
    try{
      const records=await Promise.all(ids.map(id=>
        api(`/narrations/${encodeURIComponent(id)}`).then(data=>data.narration)));
      const queue=sentenceAudioQueue(records);
      state.busy='';
      if(!queue.length){state.error='这些讲解还没有可播放的音频。';render();return;}
      let index=0;
      const step=()=>{
        if(!state.playing||index>=queue.length){
          const finished=index>=queue.length;
          state.playing=null;currentAudio=null;render();
          if(finished)notify('连续试听结束。');
          return;
        }
        const item=queue[index];
        state.playing={index:index+1,total:queue.length,title:item.section_title};
        render();
        currentAudio=new Audio(item.url);
        const next=()=>{index+=1;step();};
        currentAudio.addEventListener('ended',next);
        currentAudio.addEventListener('error',next);
        const started=currentAudio.play();
        if(started&&started.catch)started.catch(next);
      };
      state.playing={index:0,total:queue.length,title:''};
      step();
    }catch(error){state.busy='';state.error='连续试听失败：'+error.message;render();}
  }
  function stopPlayback(){
    if(currentAudio){try{currentAudio.pause();}catch{/* 已经停止 */}currentAudio=null;}
    state.playing=null;render();
  }
  // 自动重做账本与开关（T5.4 第 2/2 步）。账本是可见性，不是限制：
  // 这里只把规模说清楚，并给一个可逆的偏好开关。
  function autoRedoPanel(){
    if(!state.autoRedo)return '';
    const view=summarizeAutoRedo(state.autoRedo);
    const warning=view.warning?`<p class="nar-warning" role="alert">${esc(String(view.warning.message||''))}</p>`:'';
    const rows=view.rows.length
      ?`<details class="nar-auto-redo-log"><summary>最近 ${view.rows.length} 次记录</summary><ul>${view.rows.map(row=>`<li><span>${esc(row.at.replace('T',' ').replace('+00:00',''))}</span> ${row.count} 个小节${row.titles.length?`：${esc(row.titles.join('、'))}`:''}${row.autoRedo?'':' · 未自动重做'}</li>`).join('')}</ul></details>`
      :'<p class="muted">还没有自动重做记录。</p>';
    return `<section class="panel nar-panel"><div class="panel-heading"><h2>自动重做账本</h2><span class="tag">本月 ${view.monthEvents} 次</span></div>
      <div class="panel-body">${warning}
      <p class="muted">正文改动后，受影响小节的讲稿与配音会<strong>自动重新生成</strong>，并沿用原来的风格、音色与语速。这里只记录规模，不设上限。</p>
      <label class="nar-check"><input type="checkbox" data-nar-auto-redo${view.autoRedo?' checked':''}><span>正文改动后自动重做讲解</span></label>
      <p class="muted">本月共 ${view.monthEvents} 次自动重做、涉及 ${view.monthSections} 个小节。关闭后需要手动重新生成；已确认但正文已改的讲解不会随发布。</p>
      ${rows}</div></section>`;
  }
  // 共用音色与课内一致性提示（T5.5 / §2.7 D2）。
  function voiceNote(){
    const shared=state.sharedVoice;
    const usage=voiceUsage(state.sections);
    const parts=[];
    if(shared&&shared.voice){
      parts.push(`讲解与智能助教共用音色：<strong>${esc(String(shared.voice))}</strong>${
        shared.shared_with_tutor?'':`（智能助教当前是 ${esc(String(shared.tutor_voice||'未配置'))}）`}。`);
    }
    if(usage.mixed){
      parts.push(`本课程已出现 ${usage.voices.length} 种音色（${usage.voices.map(item=>esc(item)).join('、')}），同一课件的讲解听起来会不一致。`);
    }
    return parts.length?`<p class="nar-hint">${parts.join('')}</p>`:'';
  }
  const videoWorking=job=>job&&['queued','running','retrying'].includes(job.status);
  function videoPanel(){
    const entries=state.sections.filter(entry=>state.videoJobs[entry.section_block_id]);
    if(!entries.length&&!state.videoError)return '';
    return `<section class="panel nar-panel"><div class="panel-heading"><h2>小节教学视频</h2><span class="tag">${entries.length} 个</span></div><div class="panel-body">
      <p class="muted">确认讲解后可制作带声音和字幕的视频，预览后插入本小节，再点击“下一步：预览与发布”。不制作视频也可以直接发布课件。</p>
      ${state.videoError?`<p class="nar-error" role="alert">${esc(state.videoError)}</p>`:''}
      ${entries.map(entry=>{
        const job=state.videoJobs[entry.section_block_id],result=job.result,inserted=result&&state.insertedVideos.has(state.sourceId+'|'+result.digest);
        return `<article class="section-gap" data-nar-video-card="${esc(entry.section_block_id)}"><h3>${esc(entry.title)}</h3>
          ${videoWorking(job)?renderTaskProgress(job.progress,esc,job.status==='queued'?'视频任务已提交，正在排队…':'正在制作教学视频…'):''}
          ${job.status==='failed'||job.status==='cancelled'?`<p class="nar-error" role="alert">${esc(job.error||'视频制作已停止，可以继续未完成步骤。')}</p><button type="button" class="btn" data-nar-video-retry="${esc(entry.section_block_id)}"${state.videoBusy?' disabled':''}>继续制作视频</button>`:''}
          ${videoWorking(job)?`<button type="button" class="btn small" data-nar-video-cancel="${esc(entry.section_block_id)}"${state.videoBusy?' disabled':''}>停止制作视频</button>`:''}
          ${job.status==='succeeded'&&result?`<video class="video-studio-player" controls preload="metadata" src="${esc(result.url)}"></video><div class="row"><a class="btn" href="${esc(result.url)}" download>下载 MP4</a><button type="button" class="btn primary" data-nar-video-insert="${esc(entry.section_block_id)}"${state.videoBusy||inserted?' disabled':''}>${inserted?'已插入本小节':'插入本小节'}</button><a class="btn" href="#review">下一步：预览与发布</a></div>`:''}
        </article>`;
      }).join('')}</div></section>`;
  }
  function scheduleVideoPoll(){
    clearTimeout(videoTimer);videoTimer=null;
    if(active&&Object.values(state.videoJobs).some(videoWorking))videoTimer=setTimeout(()=>pollVideoJobs(),4000);
  }
  async function pollVideoJobs(){
    if(videoRead)return videoRead;
    const sourceId=state.sourceId,epoch=sectionEpoch;
    const pending=Object.entries(state.videoJobs).filter(([,job])=>videoWorking(job));
    if(!active||!pending.length)return;
    const request=(async()=>{
      const responses=await Promise.allSettled(pending.map(([,job])=>api(`/teaching-video-jobs/${encodeURIComponent(job.job_id)}`)));
      if(!active||sourceId!==state.sourceId||epoch!==sectionEpoch)return;
      responses.forEach((result,index)=>{
        const [sectionId,previous]=pending[index];
        if(state.videoJobs[sectionId]?.job_id!==previous.job_id)return;
        if(result.status==='fulfilled')state.videoJobs[sectionId]=result.value;
        else state.videoError='视频进度暂时无法读取，将自动重试：'+result.reason.message;
      });
      render();
    })();
    videoRead=request;
    try{await request;}finally{if(videoRead===request)videoRead=null;scheduleVideoPoll();}
  }
  async function createSectionVideo(sectionId){
    const entry=state.sections.find(item=>item.section_block_id===sectionId);
    if(!entry||entry.narration?.status!=='ready'||entry.narration.stale)throw new Error('请先完成本小节的讲解配音并确认，再制作教学视频。');
    if(state.videoJobs[sectionId]?.status==='succeeded'){
      [...content.querySelectorAll('[data-nar-video-card]')].find(card=>card.dataset.narVideoCard===sectionId)?.scrollIntoView({behavior:'smooth',block:'center'});return;
    }
    if(state.videoBusy||videoWorking(state.videoJobs[sectionId]))return;
    const sourceId=state.sourceId,epoch=sectionEpoch;
    state.videoBusy=sectionId;state.videoError='';render();
    try{
      const job=await api(`/source-documents/${encodeURIComponent(sourceId)}/teaching-video-jobs`,{method:'POST',body:{narration_id:entry.narration.narration_id}});
      if(!active||sourceId!==state.sourceId||epoch!==sectionEpoch)return;
      state.videoJobs[sectionId]=job;
      notify('已提交本小节教学视频制作，可以在这里查看进度。');
    }catch(error){if(sourceId===state.sourceId&&epoch===sectionEpoch)state.videoError=error.message;}
    finally{if(sourceId===state.sourceId&&epoch===sectionEpoch){state.videoBusy='';render();scheduleVideoPoll();}}
  }
  async function updateSectionVideo(sectionId,action){
    const job=state.videoJobs[sectionId];if(!job||state.videoBusy)return;
    const sourceId=state.sourceId,epoch=sectionEpoch;state.videoBusy=sectionId;state.videoError='';render();
    try{
      const result=await api(`/teaching-video-jobs/${encodeURIComponent(job.job_id)}/${action}`,{method:'POST',body:{}});
      if(!active||sourceId!==state.sourceId||epoch!==sectionEpoch)return;
      state.videoJobs[sectionId]=result;
    }catch(error){if(sourceId===state.sourceId&&epoch===sectionEpoch)state.videoError=error.message;}
    finally{if(sourceId===state.sourceId&&epoch===sectionEpoch){state.videoBusy='';render();scheduleVideoPoll();}}
  }
  async function insertSectionVideo(sectionId){
    const job=state.videoJobs[sectionId],entry=state.sections.find(item=>item.section_block_id===sectionId);
    if(!entry||job?.status!=='succeeded'||!job.result?.digest||state.videoBusy)return;
    const sourceId=state.sourceId,epoch=sectionEpoch;state.videoBusy=sectionId;state.videoError='';render();
    try{
      const attached=await api(`/teaching-video-jobs/${encodeURIComponent(job.job_id)}/attach`,{method:'POST',body:{source_document_id:sourceId}});
      const source=await api(`/source-documents/${encodeURIComponent(sourceId)}`),qmd=source.qmd||{},blocks=[...(qmd.blocks||source.blocks||[])];
      if(!active||sourceId!==state.sourceId||epoch!==sectionEpoch)return;
      const result=attached.result;
      if(!result?.digest)throw new Error('服务器未返回可插入的视频。');
      const contentOf=block=>{if(typeof block.content!=='string')return block.content||{};try{return JSON.parse(block.content);}catch{return {};}};
      if(!blocks.some(block=>(block.block_type||block.type)==='video'&&contentOf(block).media_digest===result.digest)){
        const start=blocks.findIndex(block=>(block.block_id||block.id)===sectionId&&(block.block_type||block.type)==='heading');
        if(start<0)throw new Error('当前小节已变化，请刷新后重新选择插入位置。');
        const level=blocks[start].heading_level||entry.level||2;
        let end=start+1;
        while(end<blocks.length){const block=blocks[end];if((block.block_type||block.type)==='heading'&&(block.heading_level||2)<=level)break;end++;}
        const id='teacher:video-'+result.digest.slice(0,24);
        blocks.splice(end,0,{block_id:id,block_type:'video',content:{media_digest:result.digest,caption:entry.title+' · 教学视频',section_block_id:sectionId},source_anchor:[id],origin:'teacher',runnable:false,needs_review:false});
        const saved=await api(`/resource-revisions/${encodeURIComponent(sourceId)}`,{method:'POST',body:{blocks,expected_head_revision_id:source.head_revision_id,
          course_title:qmd.course_title,chapter_title:qmd.chapter_title,audience:qmd.audience,learning_objectives:qmd.learning_objectives||[]}});
        if(!saved.head_revision_id&&!saved.revision_id)throw new Error('服务器未确认保存视频，请刷新后检查。');
      }
      if(!active||sourceId!==state.sourceId||epoch!==sectionEpoch)return;
      state.insertedVideos.add(sourceId+'|'+result.digest);
      notify('视频已保存到本小节，可点击“下一步：预览与发布”。');
    }catch(error){if(sourceId===state.sourceId&&epoch===sectionEpoch)state.videoError=error.code==='REVISION_CONFLICT'?'课程已被更新，请刷新小节后重新插入视频。':error.message;}
    finally{if(sourceId===state.sourceId&&epoch===sectionEpoch){state.videoBusy='';render();}}
  }
  function listView(){
    const ready=state.sections.filter(item=>item.narration&&item.narration.status==='ready').length;
    const pending=state.sections.filter(item=>item.narration&&['review_required','draft','stale'].includes(item.narration.status)).length;
    const notStarted=state.sections.filter(item=>!item.narration).length;
    const todo=pendingIds().length;
    const confirmPlan=confirmableNarrations(state.sections);
    const playable=state.sections.filter(entry=>entry.narration&&(entry.narration.dubbed||0)>0).length;
    const chosen=[...state.selected];
    const source=state.sources.find(item=>item.source_document_id===state.sourceId);
    const pub=state.publication;
    const pubTag=pub?.status==='published'
      ?`<span class="tg-studio-pub-pill is-published">已发布${pub.version?` · ${esc(String(pub.version).slice(0,12))}`:''}</span>`
      :pub?.status==='withdrawn'
        ?'<span class="tg-studio-pub-pill is-withdrawn">已撤回</span>'
        :(typeof loadPublication==='function'?'<span class="tg-studio-pub-pill is-draft">未发布草稿</span>':'');
    const sourceMeta=source?.filename&&source.filename!==sourceLabel(source)?`来源文件：${source.filename}`:'';
    const publishLabel=pub?.status==='published'?'下一步：预览与发布（更新版本）':'下一步：预览与发布';
    return `<section class="panel nar-panel tg-studio-course-bar" aria-label="选择目标教学网页">
      <div class="tg-studio-course-main">
        <span class="tg-studio-course-icon" aria-hidden="true">${icon('webpage')}</span>
        <div class="tg-studio-course-picker">
          <div class="tg-studio-course-label"><span>目标教学网页</span>${pubTag}<span class="tg-studio-course-count">共 ${state.sources.length} 份可选</span></div>
          <div class="tg-studio-course-controls">${sourceSelector()}<button type="button" class="btn small" data-nar-refresh>${icon('refresh')}刷新</button><a class="btn small" href="#review">${publishLabel}</a></div>
          ${sourceMeta?`<p class="tg-studio-course-meta">${esc(sourceMeta)}</p>`:''}
        </div>
      </div>
      <div class="tg-studio-stats" aria-label="小节讲解概览">
        <span class="tg-studio-stat"><b>${state.sections.length}</b><small>全部小节</small></span>
        <span class="tg-studio-stat is-ok"><b>${ready}</b><small>已确认</small></span>
        <span class="tg-studio-stat is-wait"><b>${pending}</b><small>待确认</small></span>
        <span class="tg-studio-stat"><b>${notStarted}</b><small>未制作</small></span>
      </div>
    </section>
    <section class="panel nar-panel tg-studio-card">
      <div class="nar-toolbar">
        <div class="tg-studio-toolbar-title"><h2>小节讲解与教学视频</h2><span class="nar-summary">${state.sections.length} 个小节 · 已确认 ${ready} 个${pending?` · 待确认 ${pending} 个`:''}${notStarted?` · 未制作 ${notStarted} 个`:''}</span></div>
        <div class="tg-studio-toolbar-actions">
          <button type="button" class="btn small" data-nar-select-pending${todo?'':' disabled'}>全选待制作（${todo}）</button>
          <button type="button" class="btn small" data-nar-select-none${chosen.length?'':' disabled'}>清空选择</button>
          <button type="button" class="btn small" data-nar-play-all${playable?'':' disabled'}>连续试听（${playable}）</button>
          <button type="button" class="btn small" data-nar-confirm-all${confirmPlan.confirmable.length?'':' disabled'}>确认全部可确认（${confirmPlan.confirmable.length}）</button>
        </div>
      </div>
      ${state.playing?`<p class="nar-busy" role="status">${icon('clock')}连续试听：第 ${state.playing.index}/${state.playing.total} 句${state.playing.title?` · ${esc(state.playing.title)}`:''} <button type="button" class="btn small" data-nar-stop-play>停止试听</button></p>`:''}
      ${state.playing?'':state.confirmReport?`<div class="nar-confirm-report"><p>已确认 ${state.confirmReport.confirmed_count} 个讲解${state.confirmReport.blocked.length?`；${state.confirmReport.blocked.length} 个未能确认`:''}。</p>${state.confirmReport.blocked.length?`<ul>${state.confirmReport.blocked.map(item=>`<li>${esc(String(item.title||''))}：${esc(String(item.message||item.reason||''))}</li>`).join('')}</ul>`:''}</div>`:''}
      ${state.ttsReady?'':`<p class="nar-warning">尚未配置语音服务（服务器 DASHSCOPE_API_KEY），可以先生成讲稿，配音稍后补做。</p>`}
      <ol class="nar-section-list">${state.sections.map(sectionRow).join('')||'<li class="nar-empty">当前教学网页还没有可制作讲解的小节，请返回课程编辑检查课程成果。</li>'}</ol>
    </section>
    <section class="panel nar-panel tg-studio-card">
      <div class="panel-heading"><h2>生成设置</h2><span class="tag">已选 ${chosen.length} 个小节</span></div>
      <div class="panel-body">
      <div class="nar-settings">
        <label>讲解风格<select data-nar-style>${[['concept','概念讲透'],['example','例题导向'],['review','复习梳理']].map(([id,label])=>`<option value="${id}"${state.style===id?' selected':''}>${label}</option>`).join('')}</select></label>
        <label>目标时长<select data-nar-minutes>${[[1,'约 1 分钟'],[2,'约 2 分钟'],[3,'约 3 分钟'],[5,'约 5 分钟']].map(([value,label])=>`<option value="${value}"${state.minutes===value?' selected':''}>${label}</option>`).join('')}</select></label>
        <label>音色<select data-nar-voice${state.voiceOptions.length?'':' disabled'}>${state.voiceOptions.length?state.voiceOptions.map(item=>`<option value="${esc(item.id)}"${state.voice===item.id?' selected':''}>${esc(item.label)}</option>`).join(''):'<option>语音服务未配置</option>'}</select></label>
        <label class="nar-rate-control"><span>语速 <output data-nar-rate-out>${state.speechRate.toFixed(2)}×</output></span><input type="range" data-nar-rate min="0.7" max="1.3" step="0.05" value="${state.speechRate}"></label>
      </div>
      <p class="nar-hint">${chosen.length?`已选 ${chosen.length} 个小节。`:'请先在上方勾选要讲解的小节。'}生成按小节推进：先写讲稿，再逐句配音，完成后进入预览审核，确认无误后可制作教学视频并发布。</p>
      ${voiceNote()}
      <div class="nar-actions"><button type="button" class="btn primary" data-nar-generate${chosen.length?'':' disabled'}>${icon('mic')}生成智慧讲解</button>
        <label class="nar-check"><input type="checkbox" data-nar-regenerate><span>重新生成已有讲解</span></label></div>
      ${state.busy?`<p class="nar-busy" role="status">${renderWaiting(state.busy,esc)}</p>`:''}
      ${state.error?`<p class="nar-error" role="alert">${esc(state.error)}</p>`:''}
      ${state.jobId?`<div class="nar-progress" data-nar-progress>${renderTaskProgress(state.jobProgress,esc,'任务已提交，正在排队…')}</div>`:''}
      </div>
    </section>
    ${autoRedoPanel()}`;
  }

  function studioView(){
    const record=state.record;
    if(!record)return listView();
    const scenes=record.scenes||[];
    const view=state.sectionView||{};
    const undubbed=scenes.reduce((sum,scene)=>sum+(scene.sentences||[]).filter(sentence=>!sentence.audio_hash).length,0);
    const ready=record.status==='ready';
    return `<div class="nar-studio-head tg-studio-bar"><button type="button" class="btn small" data-nar-back>${icon('arrow')}返回小节列表</button>
      <div><strong>${esc(record.section_title)}</strong><span class="muted">${scenes.length} 个场景 · ${formatClock(narrationDuration(scenes))} · ${esc(STATUS_LABEL[record.status]||'')}</span></div>
      <div class="nar-head-actions"><button type="button" class="btn small" data-nar-lesson-preview>学生视角预览</button>${undubbed?`<button type="button" class="btn small" data-nar-dub>${icon('mic')}配音（${undubbed} 句待补）</button>`:''}
        ${ready?`<button type="button" class="btn small" data-nar-video="${esc(record.section_block_id)}"${state.videoBusy?' disabled':''}>制作教学视频</button><a class="btn small primary" href="#review">下一步：预览与发布</a>`:`<button type="button" class="btn small primary" data-nar-confirm${undubbed?' disabled':''}>确认无误</button>`}</div></div>
    <div class="workflow-note nar-review-note"><strong>${ready?'讲解已确认':'请审核后确认'}</strong><span>${ready?'这段讲解会随下次发布或更新版本同步给学生。之后再修改会回到“待确认”。':'先在下方播放完整讲解，检查字幕、读音、画面和思考题；有问题在右侧逐句修改，或让 AI 重写场景。点“学生视角预览”可以看到它在教学网页里的样子。确认无误后点“确认无误”。'}</span></div>
    ${view.stale?`<p class="nar-warning">教材内容已修改，请复核讲稿后再确认。</p>`:''}
    ${state.busy?`<p class="nar-busy" role="status">${renderWaiting(state.busy,esc)}</p>`:''}
    ${state.error?`<p class="nar-error" role="alert">${esc(state.error)}</p>`:''}
    <div class="nar-studio">
      <div class="nar-preview">${renderNarrationPlayer({narration:record,audioBase:`/api/v1/narrations/${encodeURIComponent(record.id)}/audio/`})}</div>
      <aside class="nar-editor">
        <details class="nar-script-disclosure" data-disclosure-key="narration-script" open>
        <summary><strong>讲解脚本</strong><span class="muted">展开／收起</span></summary>
        <div class="nar-script-content">
        <ol class="nar-scene-list">${scenes.map((scene,index)=>`<li><button type="button" data-nar-scene="${esc(scene.id)}" class="${state.sceneId===scene.id?'active':''}">
          <span>SCENE ${String(index+1).padStart(2,'0')}</span><strong>${esc(scene.title)}</strong>
          <em>${esc(LAYOUT_LABELS[scene.layout]||scene.layout)} · ${(scene.sentences||[]).length} 句 · ${formatClock(narrationDuration([scene]))}${scene.pause?' · 含思考题':''}</em></button></li>`).join('')}</ol>
        ${sceneEditor()}
        </div></details>
      </aside>
    </div>`;
  }

  function sceneEditor(){
    const scene=(state.record?.scenes||[]).find(item=>item.id===state.sceneId);
    if(!scene)return '<p class="nar-hint">选择左侧场景进行编辑。</p>';
    return `<section class="nar-scene-editor">
      <h4>编辑：${esc(scene.title)}</h4>
      <label>场景标题<input type="text" data-scene-title value="${esc(scene.title)}" maxlength="120"></label>
      ${(scene.sentences||[]).map((sentence,index)=>`<div class="nar-sentence">
        <div class="nar-sentence-head"><span>第 ${index+1} 句</span>${sentence.audio_hash?`<button type="button" class="text-button" data-sentence-play="${esc(sentence.audio_hash)}">试听</button>`:'<span class="nar-undubbed">待配音</span>'}</div>
        <label>朗读文本<textarea rows="2" data-sentence-speak="${esc(sentence.id)}">${esc(sentence.speak)}</textarea></label>
        <label>字幕<textarea rows="2" data-sentence-caption="${esc(sentence.id)}">${esc(sentence.caption)}</textarea></label>
      </div>`).join('')}
      <label class="nar-instruction">让 AI 重写这个场景<input type="text" data-scene-instruction maxlength="300" placeholder="例如：换一个生活化的例子，把公式读得更慢"></label>
      <div class="nar-actions"><button type="button" class="btn small primary" data-scene-save>保存修改</button>
        <button type="button" class="btn small" data-scene-rewrite>AI 重写本场景</button></div>
    </section>`;
  }

  function render(){
    disclosures.remember();
    content.innerHTML=(state.view==='studio'?studioView():listView())+videoPanel();
    disclosures.restore(JSON.stringify([state.sourceId,state.view,state.view==='studio'?state.narrationId:'']));
    if(state.view==='studio'&&state.record)mountPlayer();
    if(state.jobId)pollJob();
  }

  function mountPlayer(){
    const host=content.querySelector('.nar-preview');
    if(!host||!state.record)return;
    if(state.cleanup){state.cleanup();state.cleanup=null;}
    state.cleanup=mountNarrationPlayer(host,{scenes:state.record.scenes,
      audioBase:`/api/v1/narrations/${encodeURIComponent(state.record.id)}/audio/`,
      mediaBase:`/api/v1/source-documents/${encodeURIComponent(state.record.source_document_id)}/media/`});
  }

  // Renders the real lesson preview with the current (even unconfirmed) narration
  // so the teacher sees exactly where the "听讲解" entry appears for students.
  async function lessonPreview(){
    const record=state.record;
    if(!record)return;
    state.busy='正在打开学生视角预览…';render();
    try{
      const sourceId=encodeURIComponent(record.source_document_id);
      const source=await api(`/source-documents/${sourceId}`);
      // 用发布前的播放清单接口（T5.6）取已确认小节，并合并当前正在审核的小节（含待确认），
      // 这样教师在点击“确认无误”前就能在学生视角里看到灯泡入口与左侧栏“讲解”标识。
      const playback=await api(`/source-documents/${sourceId}/narration-playback`);
      const narrations=previewNarrationsForStudio(playback.narrations,record);
      if(record.status!=='ready')notify('当前正在预览待确认的本节讲解；点“确认无误”并发布后，学生端才会看到。');
      const qmd=source.qmd||{};
      const preview={chapterTitle:qmd.chapter_title||'',courseTitle:qmd.course_title||'',blocks:qmd.blocks||[],
        prerequisiteBlocks:source.prerequisite_blocks||[],resources:source.resources||[],learningObjectives:qmd.learning_objectives||[],
        sourceDocumentId:record.source_document_id,narrations,
        narrationAudioBase:playback.audio_base||`/api/v1/source-documents/${sourceId}/narration-audio/`};
      if(source.word_site){
        const output=await api(`/source-documents/${sourceId}/word-course-preview`);
        if(!output.wordSite?.url)throw new Error('完整网页预览暂时不可用，请稍后重试。');
        preview.wordSite=output.wordSite;
        if(Array.isArray(output.blocks))preview.blocks=output.blocks;
        preview.onOpenExperimentLab=()=>{
          const match=/第\s*([1-8一二三四五六七八])\s*章/.exec(String(preview.chapterTitle||preview.courseTitle||''));
          const zhMap={'一':1,'二':2,'三':3,'四':4,'五':5,'六':6,'七':7,'八':8};
          const chNo=match?(zhMap[match[1]]||Number(match[1])||0):0;
          const query=new URLSearchParams({scene:'teacher-preview',portal:'teacher',return:'/teacher/#studio'});
          if(chNo)query.set('chapter_no',String(chNo));
          const url=`/lab/?${query.toString()}`;
          const opened=window.open(url,'_blank');
          if(opened){try{opened.opener=null;}catch(_){}}
          else window.location.assign(url);
        };
      }
      state.busy='';render();
      const dialogTitle=record.status==='ready'?'学生视角 · 含智慧讲解':'学生视角 · 含智慧讲解（当前小节待确认）';
      openDialog(dialogTitle,preview.wordSite?renderWordCoursePreview(preview):renderLessonPreview(preview));
      dialog.classList.add('course-preview-dialog');
      const cleanup=preview.wordSite?mountWordCoursePreview(dialogBody,preview):mountLessonPreview(dialogBody,preview.resources);
      if(preview.wordSite)cleanup.jump?.(record.section_block_id);
      dialog.addEventListener('close',()=>{cleanup();dialog.classList.remove('course-preview-dialog');},{once:true});
      const index=preview.blocks.findIndex(block=>block.block_id===record.section_block_id);
      dialogBody.querySelector(`#lesson-block-${index}`)?.scrollIntoView({block:'start'});
    }catch(error){state.busy='';state.error='无法打开学生视角预览：'+error.message;render();}
  }

  async function openNarration(narrationId){
    try{
      const data=await api(`/narrations/${encodeURIComponent(narrationId)}`);
      state.record=data.narration;
      state.sectionView=data.view||{};
      state.narrationId=narrationId;
      state.sceneId=state.record.scenes?.[0]?.id||'';
      state.view='studio';
      state.error='';
      render();
    }catch(error){notify('无法打开讲解：'+error.message,true);}
  }

  function collectScene(){
    const scene=(state.record?.scenes||[]).find(item=>item.id===state.sceneId);
    if(!scene)return null;
    const title=content.querySelector('[data-scene-title]').value.trim()||scene.title;
    const sentences=(scene.sentences||[]).map(sentence=>{
      const speak=content.querySelector(`[data-sentence-speak="${CSS.escape(sentence.id)}"]`)?.value.trim()||sentence.speak;
      const caption=content.querySelector(`[data-sentence-caption="${CSS.escape(sentence.id)}"]`)?.value.trim()||sentence.caption;
      return {...sentence,speak,caption};
    });
    return {...scene,title,sentences};
  }

  async function saveScene(){
    const scene=collectScene();
    if(!scene)return;
    state.busy='正在保存场景…';render();
    try{
      const data=await api(`/narrations/${encodeURIComponent(state.narrationId)}/scenes/${encodeURIComponent(scene.id)}`,
        {method:'PUT',body:{scene}});
      state.record=data.narration;
      state.busy='';state.error='';
      notify(data.needs_dubbing?`场景已保存，有 ${data.needs_dubbing} 句需要重新配音。`:'场景已保存。');
      render();
    }catch(error){state.busy='';state.error=error.message;render();}
  }

  async function rewriteScene(){
    const instruction=content.querySelector('[data-scene-instruction]')?.value.trim();
    if(!instruction){notify('请先写下希望怎样改写。',true);return;}
    state.busy='正在让 AI 重写这个场景…';render();
    try{
      const data=await api(`/narrations/${encodeURIComponent(state.narrationId)}/scenes/${encodeURIComponent(state.sceneId)}/rewrite`,
        {method:'POST',body:{instruction}});
      state.record=data.narration;state.busy='';
      notify('场景已重写。');
      render();
    }catch(error){state.busy='';state.error=error.message;render();}
  }

  async function dub(){
    state.busy='正在补齐配音…';render();
    try{
      const data=await api(`/narrations/${encodeURIComponent(state.narrationId)}/dub`,{method:'POST'});
      state.record=data.narration;state.busy='';
      notify('配音已完成。');
      state.view='studio';render();
    }catch(error){state.busy='';state.error=error.message;render();}
  }

  async function confirm(){
    state.busy='正在确认…';render();
    try{
      const data=await api(`/narrations/${encodeURIComponent(state.narrationId)}/confirm`,{method:'POST'});
      state.record=data.narration;
      state.busy='';
      notify('讲解已确认，可随课件发布。');
      await loadSections();
      state.view='studio';render();
    }catch(error){state.busy='';state.error=error.message;render();}
  }

  async function generate(){
    if(state.busy||state.jobId)return;
    const sections=[...state.selected];
    if(!sections.length){notify('请先勾选要制作讲解的小节。',true);return;}
    const regenerate=Boolean(content.querySelector('[data-nar-regenerate]')?.checked);
    state.busy=`正在生成 ${sections.length} 个小节的讲解…`;state.error='';state.jobProgress=null;
    render();
    try{
      const data=await api(`/source-documents/${encodeURIComponent(state.sourceId)}/narrations`,
        {method:'POST',body:{section_block_ids:sections,style:state.style,minutes:state.minutes,
                             voice:state.voice||null,speech_rate:state.speechRate,regenerate}});
      state.jobId=data.job_id;
      state.busy='任务已提交，正在等待讲稿与配音…';render();
    }catch(error){state.busy='';state.error=error.message;render();}
  }

  function pollJob(){
    if(jobRead)return jobRead;
    const id=state.jobId;
    jobRead=readJob().finally(()=>{
      jobRead=null;
      if(active&&state.jobId&&state.jobId!==id)pollJob();
    });
    return jobRead;
  }

  async function readJob(){
    if(!state.jobId)return;
    const id=state.jobId;
    if(timer){clearTimeout(timer);timer=null;}
    try{
      const job=await api(`/narration-jobs/${encodeURIComponent(id)}`);
      if(!active||state.jobId!==id)return;
      const progress=job.progress;
      state.jobProgress=progress||null;
      const host=content.querySelector('[data-nar-progress]');
      if(host&&progress)host.innerHTML=renderTaskProgress(progress,esc);
      if(job.status==='succeeded'){
        state.jobId='';state.busy='';
        // 批量任务会如实报告跳过的小节，别让"已确认"的小节看起来像白跑一趟。
        notify(progress?.message||'讲解已生成，可试听并确认。');
        await loadSections();
        const fresh=state.sections.find(item=>item.narration&&item.narration.section_block_id===state.selected.values().next().value);
        if(fresh?.narration)await openNarration(fresh.narration.narration_id);else render();
        return;
      }
      if(job.status==='failed'){
        state.jobId='';state.busy='';state.error=job.error||'讲解生成失败';
        notify(state.error,true);
        await loadSections();
        return;
      }
      state.busy=progress?`${progress.stage}：${progress.done}/${progress.total}`:'正在生成…';
      timer=setTimeout(pollJob,4000);
    }catch(error){
      if(!active||state.jobId!==id)return;
      state.error='查询任务失败：'+error.message;
      const host=content.querySelector('[data-nar-progress]');
      if(host)host.innerHTML=renderTaskProgress(null,esc,'进度暂时无法读取，正在重新连接…')+`<p class="nar-error">${esc(error.message)}</p>`;
      timer=setTimeout(pollJob,8000);
    }
  }

  async function onClick(event){
    const videoAction=event.target.closest('[data-nar-video],[data-nar-video-retry],[data-nar-video-cancel],[data-nar-video-insert]');
    if(videoAction){
      if(videoAction.disabled)return;
      if(videoAction.dataset.narVideo)await createSectionVideo(videoAction.dataset.narVideo);
      else if(videoAction.dataset.narVideoRetry)await updateSectionVideo(videoAction.dataset.narVideoRetry,'retry');
      else if(videoAction.dataset.narVideoCancel)await updateSectionVideo(videoAction.dataset.narVideoCancel,'cancel');
      else await insertSectionVideo(videoAction.dataset.narVideoInsert);
      return;
    }
    const pick=event.target.closest('[data-nar-pick]');
    if(pick){
      const id=pick.dataset.narPick;
      if(pick.checked)state.selected.add(id);else state.selected.delete(id);
      render();
      return;
    }
    const open=event.target.closest('[data-nar-open]');
    if(open){await openNarration(open.dataset.narOpen);return;}
    if(event.target.closest('[data-nar-refresh]')){state.selected.clear();await loadSections();notify('小节状态已刷新。');return;}
    if(event.target.closest('[data-nar-select-pending]')){for(const id of pendingIds())state.selected.add(id);state.estimate=null;render();return;}
    if(event.target.closest('[data-nar-select-none]')){state.selected.clear();state.estimate=null;render();return;}
    if(event.target.closest('[data-nar-confirm-all]')){await confirmAll();return;}
    if(event.target.closest('[data-nar-play-all]')){await playAll();return;}
    if(event.target.closest('[data-nar-stop-play]')){stopPlayback();return;}
    if(event.target.closest('[data-nar-generate]')){await generate();return;}
    if(event.target.closest('[data-nar-back]')){
      if(state.cleanup){state.cleanup();state.cleanup=null;}
      state.view='list';state.record=null;state.sceneId='';await loadSections();return;
    }
    const scene=event.target.closest('[data-nar-scene]');
    if(scene){state.sceneId=scene.dataset.narScene;render();return;}
    if(event.target.closest('[data-scene-save]')){await saveScene();return;}
    if(event.target.closest('[data-scene-rewrite]')){await rewriteScene();return;}
    if(event.target.closest('[data-nar-dub]')){await dub();return;}
    if(event.target.closest('[data-nar-confirm]')){await confirm();return;}
    if(event.target.closest('[data-nar-lesson-preview]')){await lessonPreview();return;}
    const play=event.target.closest('[data-sentence-play]');
    if(play){
      const audio=new Audio(`/api/v1/narrations/${encodeURIComponent(state.narrationId)}/audio/${play.dataset.sentencePlay}`);
      audio.play().catch(()=>notify('试听失败，请检查网络。',true));
      return;
    }
  }

  async function onChange(event){
    if(event.target.closest('[data-nar-auto-redo]')){
      const enabled=event.target.checked;
      try{
        const updated=await api('/narration-preferences',{method:'PUT',body:{auto_redo:enabled}});
        state.autoRedo={...(state.autoRedo||{}),auto_redo:updated.auto_redo!==false};
        notify(updated.auto_redo!==false?'已开启：正文改动后自动重做讲解。':'已关闭：正文改动后需要手动重新生成讲解。');
      }catch(error){notify('设置未能保存：'+error.message,true);}
      render();return;
    }
    if(event.target.id==='narration-source'){state.sourceId=event.target.value;state.selected.clear();state.estimate=null;state.view='list';return loadSections();}
    const pick=event.target.closest('[data-nar-pick]');
    // 选择一变，上一次的预估就不再对应当前选择，必须清掉而不是留在屏幕上误导人。
    if(pick){if(pick.checked)state.selected.add(pick.dataset.narPick);else state.selected.delete(pick.dataset.narPick);state.estimate=null;render();return;}
    if(event.target.closest('[data-nar-style]')){state.style=event.target.value;return;}
    if(event.target.closest('[data-nar-minutes]')){state.minutes=Number(event.target.value);return;}
    if(event.target.closest('[data-nar-voice]')){state.voice=event.target.value;return;}
  }
  function onInput(event){
    if(event.target.closest('[data-nar-rate]')){
      state.speechRate=Number(event.target.value)||1;
      state.estimate=null;   // 语速变了，时长预估随之失效
      const out=content.querySelector('[data-nar-rate-out]');
      if(out)out.textContent=`${state.speechRate.toFixed(2)}×`;
    }
  }

  return {mount,leave,onClick,onChange,onInput,state};
}
