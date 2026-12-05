const ACTIVE_STATUSES=new Set(['submitting','queued','running']);
const STOPPED_STATUSES=new Set(['failed','cancelled','interrupted','needs_revision','paused']);
const STAGES=['making','reviewing','revising'];
const STAGE_LABELS=['制作教案与配套资源','质量审核','按需修订与复核'];
const STATUS_LABELS={submitting:'正在提交任务',queued:'任务已排队',running:'制作进行中',succeeded:'审核通过，可以使用',failed:'任务未完成',cancelled:'任务已取消',interrupted:'任务已中断',needs_revision:'仍有问题需要处理',paused:'生成已暂停'};
const RUNNING_LABELS={making:'制作进行中',reviewing:'正在质量审核',revising:'正在修订',rechecking:'正在复核'};
const CHECK_LABELS={source_coverage:'教材内容覆盖',formulas:'公式保真与一致性',word_render:'Word 排版与可编辑性',web_runtime:'网页交互与运行',labs_runtime:'Python 实验运行'};
const encode=encodeURIComponent;
const jobStatusLabel=job=>job.pause_requested&&ACTIVE_STATUSES.has(job.status)?'正在暂停…':job.status==='running'?(RUNNING_LABELS[job.stage]||STATUS_LABELS.running):(STATUS_LABELS[job.status]||'正在获取任务状态');
function formatMinuteTime(value){
  if(!value)return '';
  const raw=String(value).trim();
  const date=new Date(/(?:Z|[+-]\d\d:\d\d)$/i.test(raw)?raw:raw.replace(' ','T')+'Z');
  if(Number.isNaN(date.getTime()))return '';
  const pad=n=>String(n).padStart(2,'0');
  return `${date.getFullYear()}-${pad(date.getMonth()+1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

export function wordAuthoringIsActive(job){return ACTIVE_STATUSES.has(job?.status);}

export function wordAuthoringProgress(job={}){
  const total=3,fallback=job.status==='succeeded'?total:job.stage==='reviewing'?1:['revising','rechecking'].includes(job.stage)?2:0;
  const completed=Number.isFinite(job.completed_stages)?Math.max(0,Math.min(total,Math.floor(job.completed_stages))):fallback;
  const percent=Number.isFinite(job.progress)?Math.max(0,Math.min(100,Math.round(job.progress*10)/10)):Math.round(completed/total*100);
  return {completed,total,percent};
}

function progressPanel(job,esc){
  const {completed,total,percent}=wordAuthoringProgress(job),decimal=percent.toFixed(1),text=`计划完成度 ${decimal}% · 已完成 ${completed} / ${total} 阶段`;
  return `<div class="generation-progress-track" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${decimal}" aria-valuetext="${esc(text)}" style="display:block;width:min(550px,100%);height:12px;margin:22px auto;background:#eef1ea;border-radius:99px;overflow:hidden"><i style="display:block;height:100%;width:${decimal}%;border-radius:99px;background:linear-gradient(90deg,var(--green),#73b39c);transition:width .3s ease"></i></div><p class="word-authoring-progress-text" role="status">${esc(text)}</p>`;
}

function activityPanel(job,esc){
  const activity=job.runtime_activity;if(!activity||typeof activity!=='object')return '';
  const active=wordAuthoringIsActive(job),stopped=STOPPED_STATUSES.has(job.status);
  const label=typeof activity.label==='string'?activity.label.trim():'';
  const action=active?label:label.replace(/^正在\s*/, '');
  const parts=[];
  const count=value=>Number.isFinite(value)&&value>=0?Math.floor(value):null;
  const responses=count(activity.model_response_count),calls=count(activity.tool_call_count),completed=count(activity.tool_completed_count);
  if(responses!==null)parts.push(`模型响应 ${responses} 次`);
  if(completed!==null)parts.push(`工具已完成 ${completed} 次${calls!==null?`（已发起 ${calls} 次）`:''}`);
  else if(calls!==null)parts.push(`工具已发起 ${calls} 次`);
  const date=typeof activity.last_activity_at==='string'?new Date(activity.last_activity_at):null;
  const time=date&&Number.isFinite(date.getTime())?date.toLocaleTimeString('zh-CN',{hour12:false}):'';
  if(!action&&!parts.length&&!time)return '';
  return `<div class="word-authoring-activity">${action?`<p>${stopped?'停止前动作':active?'当前动作':'最近动作'}：${esc(action)}</p>`:''}${parts.length?`<p class="muted">${esc(parts.join(' · '))}</p>`:''}${time?`<p class="muted">最近实际活动：<time datetime="${esc(activity.last_activity_at)}">${esc(time)}</time></p>`:''}</div>`;
}

// A completed stage is backed by a later server stage, never by elapsed time.
export function wordAuthoringStages(job={}){
  const current=job.stage==='rechecking'?2:Math.max(0,STAGES.indexOf(job.stage));
  const success=job.status==='succeeded';
  const revised=Boolean(job.revision_performed||Number(job.revision_round)>0||current===2);
  return STAGE_LABELS.map((label,index)=>{
    let status='waiting',detail='等待前序步骤';
    if(success){status=index===2&&!revised?'skipped':'done';detail=index===2?(revised?'修订与复核完成':'无需修订'):'已完成';}
    else if(index<current){status='done';detail='已完成';}
    else if(index===current){
      status=wordAuthoringIsActive(job)?'active':STOPPED_STATUSES.has(job.status)?'stopped':'waiting';
      detail=job.status==='needs_revision'?'仍有待处理问题':job.status==='queued'?'等待执行':jobStatusLabel(job);
    }
    return {label,status,detail};
  });
}

function jobFileUrl(job,artifact,download=false){
  const path=String(artifact?.path||'').split('/').map(encode).join('/');
  return `/api/v1/word-authoring/jobs/${encode(job.job_id)}/files/${path}${download?'?download=1':''}`;
}
function safeJobUrl(job,value){
  const prefix=`/api/v1/word-authoring/jobs/${encode(job.job_id)}/`;
  return typeof value==='string'&&value.startsWith(prefix)&&!value.includes('\\')&&!value.includes('..')?value:'';
}
function previewUrl(value){
  return typeof value==='string'&&/^\/api\/v1\/word-authoring\/preview\/[A-Za-z0-9_-]+\//.test(value)&&!value.includes('\\')&&!value.includes('..')?value:'';
}
function reviewText(value){
  if(typeof value==='string')return value;
  return value?.message||value?.description||value?.detail||value?.issue||value?.summary||JSON.stringify(value??'');
}
function evidenceText(value){
  if(typeof value==='string')return value;
  if(Array.isArray(value))return value.map(evidenceText).filter(Boolean).join('；');
  if(value&&typeof value==='object'){
    const parts=[value.summary||value.message||value.detail,evidenceText(value.paths||value.path)].filter(Boolean);
    return parts.length?parts.join('；'):JSON.stringify(value);
  }
  return '';
}
function reviewPanel(job,esc){
  const review=job.review;if(!review)return '';
  const items=Array.isArray(review)?review:review.issues||review.findings||review.blockers||[],checks=Array.isArray(review.checks)?review.checks:[];
  const summary=typeof review==='string'?review:review.summary||review.message||'';
  return `<details class="word-authoring-review"${job.status==='needs_revision'?' open':''}><summary>质量审核记录${Array.isArray(items)&&items.length?` · ${items.length} 项待处理`:''}</summary>${summary?`<p>${esc(summary)}</p>`:''}${Array.isArray(items)&&items.length?`<ul>${items.map(item=>`<li>${esc(reviewText(item))}</li>`).join('')}</ul>`:''}${checks.length?`<ul>${checks.map(check=>`<li>${esc(CHECK_LABELS[check.id]||check.name||check.label||check.id||'检查项')}：${esc(({passed:'已通过',failed:'未通过',not_verified:'未验证',skipped:'未执行'})[check.status]||'未验证')}${check.summary||check.message?' · '+esc(check.summary||check.message):''}${evidenceText(check.evidence)?`<br><span class="muted">核验依据：${esc(evidenceText(check.evidence))}</span>`:''}</li>`).join('')}</ul>`:''}${!summary&&(!Array.isArray(items)||!items.length)&&!checks.length?'<p class="muted">审核记录已保存，可下载验收报告查看具体证据。</p>':''}</details>`;
}
function usagePanel(job,esc){
  let usage=job.usage;if(!usage||typeof usage!=='object')return '';
  if(Array.isArray(usage))usage=usage.reduce((total,row)=>{
    for(const [name,alias] of [['prompt_tokens','input_tokens'],['completion_tokens','output_tokens'],['total_tokens','total_tokens']]){
      const value=row?.[name]??row?.[alias];if(Number.isFinite(value))total[name]=(total[name]||0)+value;
    }return total;
  },{});
  const input=usage.prompt_tokens??usage.input_tokens,total=usage.total_tokens,output=usage.completion_tokens??usage.output_tokens;
  const parts=[];
  if(Number.isFinite(input))parts.push(`输入 ${input.toLocaleString('zh-CN')}`);
  if(Number.isFinite(output))parts.push(`输出 ${output.toLocaleString('zh-CN')}`);
  if(!parts.length&&Number.isFinite(total))parts.push(`共 ${total.toLocaleString('zh-CN')}`);
  return parts.length?`<p class="muted word-authoring-usage">本次 DSH 用量：${esc(parts.join(' / '))} tokens</p>`:'';
}

function actionsPanel(job,{active,busy,lastCheckedAt,hasPreview,bundle,esc}){
  if(job.status==='succeeded'){
    return `<div class="word-authoring-actions">${hasPreview?`<button type="button" class="btn primary" data-word-action="preview"${busy?' disabled':''}>预览配套网页</button>`:''}<a class="btn" href="${esc(bundle)}" download>下载完整资源包</a></div><p class="muted word-authoring-refresh-feedback">下载后请完整解压并保留目录结构；运行 Python 实验请使用包内的启动脚本。</p>`;
  }
  const pausePending=Boolean(job.pause_requested&&active);
  const feedback=pausePending?'正在暂停…已完成的阶段会保留。':job.status==='paused'?'已暂停，已完成的阶段已保留；继续时会重新执行尚未完成的当前阶段。':'页面会自动更新；“刷新任务”只查询状态，不会重新生成。';
  return `<div class="word-authoring-actions"><button type="button" class="btn" data-word-action="refresh"${busy?' disabled':''}>刷新任务</button><button type="button" class="btn" data-word-action="scope"${busy||active?' disabled':''}>返回目录调整范围</button><button type="button" class="btn primary" data-word-action="retry"${busy||active||job.status==='succeeded'?' disabled':''}>重试当前步骤</button>${active?`<button type="button" class="btn" data-word-action="pause"${busy||pausePending||!job.job_id?' disabled':''}>${pausePending?'正在暂停…':'暂停生成'}</button>`:job.status==='paused'?`<button type="button" class="btn" data-word-action="continue"${busy?' disabled':''}>继续生成</button>`:''}</div><p class="generation-refresh-feedback word-authoring-refresh-feedback" role="status" aria-live="polite">${esc(feedback)}${lastCheckedAt?`<span>最近检查：${esc(lastCheckedAt)}</span>`:''}</p>`;
}

export function renderWordAuthoring(job,{esc,title='',revisionRequest='',pollError='',busy=false,lastCheckedAt=''}={}){
  const stages=wordAuthoringStages(job),active=wordAuthoringIsActive(job),artifacts=Array.isArray(job.artifacts)?job.artifacts:[];
  const downloads=artifacts.filter(item=>item.kind==='lesson'&&/\.docx?$/i.test(item.path)||item.kind==='site'&&/(^|\/)index\.html?$/i.test(item.path)||item.kind==='labs'&&/\.py$/i.test(item.path)||['readme','report'].includes(item.kind)).slice(0,40);
  if(!downloads.length)downloads.push(...artifacts.slice(0,10));
  const extraFiles=Math.max(0,artifacts.length-downloads.length);
  const hasPreview=Boolean(previewUrl(job.preview_url));
  const bundle=safeJobUrl(job,job.bundle_url)||`/api/v1/word-authoring/jobs/${encode(job.job_id)}/bundle`;
  const stageIndex=job.stage==='rechecking'||job.stage==='revising'?3:job.stage==='reviewing'?2:1;
  const titleText=job.status==='succeeded'?'教案与配套资源已就绪':`阶段 ${stageIndex} / 3 · ${job.stage_label||STAGE_LABELS[stageIndex-1]}`;
  const createdAtText=formatMinuteTime(job.created_at),finishedAtText=job.status==='succeeded'?formatMinuteTime(job.updated_at):'';
  const timeSummary=createdAtText?`<p class="muted word-authoring-time">制作时间：${esc(createdAtText)}${finishedAtText&&finishedAtText!==createdAtText?` · 完成于 ${esc(finishedAtText)}`:''}</p>`:'';
  return `<section class="panel word-authoring" aria-label="Word 教案制作"><div class="word-authoring-inner"><div class="word-authoring-mark${active?' is-working':''}" aria-hidden="true">${job.status==='succeeded'?'✓':'↻'}</div><h2>${esc(titleText)}</h2>${title?`<p class="muted word-authoring-title">${esc(title)}</p>`:''}${timeSummary}<ol class="word-authoring-stages" aria-label="制作阶段">${stages.map((stage,index)=>`<li class="is-${stage.status}"${stage.status==='active'?' aria-current="step"':''}><span class="word-stage-number">${stage.status==='done'?'✓':index+1}</span><strong>${stage.label}</strong><small>${esc(stage.detail)}</small></li>`).join('')}</ol><div class="word-authoring-status" role="status"><strong>${esc(jobStatusLabel(job))}</strong><p>${esc(job.detail||'DSH 将依据已确认的 Word 范围和 v12 规则制作、审核并按需修订。')}</p>${activityPanel(job,esc)}${job.status==='succeeded'?'<p class="muted">可以预览、下载成果；如有新的教学要求，可在下方提出修改并重新复核。</p>':''}</div>${job.error_message?`<div class="word-authoring-error" role="alert">${esc(job.error_message)}</div>`:''}${pollError?`<p class="word-authoring-error" role="alert">${esc(pollError)}</p>`:''}${progressPanel(job,esc)}${usagePanel(job,esc)}${actionsPanel(job,{active,busy,lastCheckedAt,hasPreview,bundle,esc})}${reviewPanel(job,esc)}${artifacts.length&&job.status!=='succeeded'?`<section class="word-authoring-results" aria-label="制作成果"><div class="between"><div><h3>${job.status==='succeeded'?'制作成果':'已保留的成果'}</h3>${job.status!=='succeeded'?'<p class="muted">当前成果尚未通过本轮审核。</p>':''}</div>${hasPreview?'<button type="button" class="btn primary" data-word-action="preview">预览配套网页</button>':''}</div><ul class="word-authoring-files">${downloads.map(item=>`<li><span><strong>${esc(item.name||item.path||'成果文件')}</strong><small>${esc(({lesson:'可编辑 Word 教案',site:'交互网页',labs:'Python 实验',readme:'使用说明',report:'验收报告'})[item.kind]||'成果文件')}</small></span><a class="btn small" href="${esc(jobFileUrl(job,item,true))}" download>下载</a></li>`).join('')}</ul>${extraFiles?`<p class="muted">另有 ${extraFiles} 个配套文件，请下载完整资源包。</p>`:''}<a class="btn" href="${esc(bundle)}" download>下载完整资源包</a></section>`:''}${job.status==='succeeded'?'<div class="editor-next-paths"><div class="editor-next-path primary-path"><div><strong>继续讲解演示与发布</strong><p>可为需要的小节制作讲解和教学视频，也可进入后直接预览并发布。</p></div><button type="button" class="btn primary" data-course-action="go-narration">下一步：讲解演示</button></div></div>':''}${!active&&job.status!=='paused'&&job.job_id?`<section class="word-authoring-revision"><h3>按需修订与复核</h3><label for="word-revision-request">告诉 DSH 需要怎样修改</label><textarea id="word-revision-request" rows="4" maxlength="5000" placeholder="例如：把案例换为本地企业，并为移动平均法补充一个可操作的对照实验。">${esc(revisionRequest)}</textarea><p class="muted">将基于当前成果修改，并重新进行质量审核。</p><button type="button" class="btn primary" data-word-action="revise"${busy?' disabled':''}>提交修改并复核</button></section>`:''}</div></section>`;
}

export function createWordAuthoring({api,content,esc,notify,openDialog,dialog,getContext,update,onScope,onPreview}){
  let capability=null,capabilityError='',capabilityRequest=null,timer=null,pollRequest=null,epoch=0,pollError='',busy=false,lastCheckedAt='';
  const snapshot=()=>getContext();
  const same=(sourceId,token)=>token===epoch&&snapshot().sourceDocumentId===sourceId;
  const checkedNow=()=>new Date().toLocaleTimeString('zh-CN',{hour12:false});
  function stop(){epoch++;clearTimeout(timer);timer=null;pollRequest=null;pollError='';lastCheckedAt='';}
  function capabilityPanel(){
    const ready=capability?.ready===true;
    return `<section class="panel generation-readiness word-authoring-readiness"><div class="panel-body"><div class="between"><strong>${ready?'Word 教案制作已就绪':'Word 教案制作服务'}</strong><button type="button" class="btn" data-word-action="capabilities">刷新服务状态</button></div><p class="muted">${esc(capabilityError||(!capability?'正在检查 DSH 制作服务。':ready?'DSH 按 v12 制作教案、配套网页和实验，再进行质量审核。':capability.message||capability.detail||'服务尚未就绪，请检查 DSH 配置。'))}</p></div></section>`;
  }
  async function checkCapabilities(){
    if(capabilityRequest)return capabilityRequest;
    capabilityRequest=(async()=>{try{capability=await api('/word-authoring/capabilities');capabilityError='';}catch(error){capability=null;capabilityError='暂时无法检查 Word 制作服务：'+error.message;}finally{capabilityRequest=null;update({});}return capability;})();
    return capabilityRequest;
  }
  function ensureCapabilities(){if(!capability&&!capabilityError&&!capabilityRequest)checkCapabilities();}
  async function requireReady(){await checkCapabilities();if(!capability?.ready)throw new Error(capabilityError||capability?.message||'Word 教案制作服务尚未就绪。');}
  function schedule(){
    clearTimeout(timer);timer=null;
    if(!wordAuthoringIsActive(snapshot().wordAuthoringJob)||document.hidden)return;
    timer=setTimeout(()=>refresh().catch(()=>{}),2000);
  }
  async function refresh(){
    const context=snapshot(),job=context.wordAuthoringJob;if(!job?.job_id)return;
    if(pollRequest)return pollRequest;
    const sourceId=context.sourceDocumentId,jobId=job.job_id,token=epoch;
    pollRequest=(async()=>{
      try{const output=await api('/word-authoring/jobs/'+encode(jobId));if(!same(sourceId,token)||snapshot().wordAuthoringJob?.job_id!==jobId)return;pollError='';lastCheckedAt=checkedNow();update({wordAuthoringJob:output.job||output});}
      catch(error){if(!same(sourceId,token))return;pollError='任务状态暂时无法刷新，后台任务不会因此停止：'+error.message;update({});}
      finally{if(same(sourceId,token)){pollRequest=null;schedule();}}
    })();return pollRequest;
  }
  async function start({previousJobId=null,retryJobId=null,revisionRequest=''}={}){
    if(busy)return;
    const context=snapshot(),sourceId=context.sourceDocumentId;if(!sourceId)throw new Error('请先确认 Word 教材范围。');
    busy=true;update({});
    try{
      await requireReady();if(snapshot().sourceDocumentId!==sourceId)return;
      stop();const token=epoch;
      const output=await api('/word-authoring/jobs',{method:'POST',body:{source_document_id:sourceId,authoring_requirements:context.authoringRequirements||'',revision_request:revisionRequest,previous_job_id:previousJobId,retry_job_id:retryJobId}});
      if(!same(sourceId,token))return;
      const job=output.job||output;if(!job.job_id)throw new Error('制作响应缺少任务编号。');
      lastCheckedAt=checkedNow();update({stage:'word-authoring',wordAuthoringActive:true,wordAuthoringJob:job,wordRevisionRequest:''});schedule();
    }finally{busy=false;update({});}
  }
  async function resume(job){stop();lastCheckedAt=checkedNow();update({stage:'word-authoring',wordAuthoringActive:true,wordAuthoringJob:job});schedule();}
  async function pause(){
    const context=snapshot(),job=context.wordAuthoringJob;if(busy||!job?.job_id||!wordAuthoringIsActive(job)||job.pause_requested)return;
    stop();const sourceId=context.sourceDocumentId,token=epoch;busy=true;update({});
    try{const output=await api('/word-authoring/jobs/'+encode(job.job_id)+'/pause',{method:'POST'});if(same(sourceId,token)&&snapshot().wordAuthoringJob?.job_id===job.job_id){lastCheckedAt=checkedNow();update({wordAuthoringJob:output.job||output});}}
    finally{busy=false;update({});schedule();}
  }
  async function cancel(){
    const context=snapshot(),job=context.wordAuthoringJob;if(!job?.job_id)return;
    const sourceId=context.sourceDocumentId,token=epoch;busy=true;update({});
    try{const output=await api('/word-authoring/jobs/'+encode(job.job_id)+'/cancel',{method:'POST'});if(same(sourceId,token))update({wordAuthoringJob:output.job||output});}
    finally{busy=false;update({});schedule();}
  }
  async function preview(){
    const job=snapshot().wordAuthoringJob;if(!job)return;
    if(job.status==='succeeded'&&onPreview)return await onPreview();
    const url=previewUrl(job.preview_url);
    if(!url)throw new Error('当前还没有可预览的配套网页。');
    openDialog('教学资源 · 网页预览',`<div class="word-authoring-preview"><iframe title="生成的学生交互网页" src="${esc(url)}" sandbox="allow-scripts allow-downloads"></iframe></div>`);
    dialog.classList.add('course-preview-dialog','word-authoring-preview-dialog');
    dialog.addEventListener('close',()=>dialog.classList.remove('word-authoring-preview-dialog'),{once:true});
  }
  function bind(){
    const input=content.querySelector('#word-revision-request');if(input)input.oninput=()=>update({wordRevisionRequest:input.value},false);
    content.querySelectorAll('[data-word-action]').forEach(button=>button.onclick=async()=>{
      if(button.disabled)return;button.disabled=true;
      try{
        const action=button.dataset.wordAction,job=snapshot().wordAuthoringJob;
        if(action==='capabilities')await checkCapabilities();
        else if(action==='refresh')await refresh();
        else if(action==='cancel')await cancel();
        else if(action==='pause')await pause();
        else if(action==='retry'||action==='continue'){if(!wordAuthoringIsActive(job)&&job?.status!=='succeeded')await start({retryJobId:job?.job_id||null});}
        else if(action==='scope'){if(!wordAuthoringIsActive(job)){stop();onScope();}}
        else if(action==='preview')await preview();
        else if(action==='revise'){
          const request=(snapshot().wordRevisionRequest||'').trim();if(!request)throw new Error('请先填写具体修改要求。');
          await start({previousJobId:job.job_id,revisionRequest:request});
        }
      }catch(error){notify(error.message,true);}finally{if(button.isConnected)button.disabled=false;}
    });
  }
  if(typeof document!=='undefined')document.addEventListener('visibilitychange',()=>{if(!document.hidden&&wordAuthoringIsActive(snapshot().wordAuthoringJob))refresh();});
  return {checkCapabilities,ensureCapabilities,requireReady,capabilityPanel,start,resume,refresh,stop,bind,isActive:()=>wordAuthoringIsActive(snapshot().wordAuthoringJob),render:()=>renderWordAuthoring(snapshot().wordAuthoringJob||{},{esc,title:snapshot().chapterTitle||snapshot().fileName,revisionRequest:snapshot().wordRevisionRequest||'',pollError,busy,lastCheckedAt})};
}
