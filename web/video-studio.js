import {createDisclosureState} from './disclosure-state.js';
import {renderWaiting,renderTaskProgress,setButtonPending} from './request-feedback.js';

export function createVideoStudio({api,content,notify,esc,icon,insertVideo}) {
  const disclosures=createDisclosureState({querySelectorAll:()=>content.querySelectorAll('#video-output details')});
  const briefDisclosures=createDisclosureState({querySelectorAll:()=>content.querySelectorAll('.video-brief-disclosure')});
  let active=false,epoch=0,selectionEpoch=0,timer=null,items=[],sources=[],capability=null,selected=null,submitting=false;
  let aiJob=null,aiTimer=null,aiSubmitting=false;
  const notifiedJobs=new Set();
  const draft={topic:'',requirements:'',audience:'本科生，经济学入门',minutes:2,voice:'',reference_source_id:''};
  try{const legacyDraft=localStorage.getItem('jinke-video-draft')??localStorage.getItem('jin'+'ke-video-draft');const saved=JSON.parse(legacyDraft||'{}');if(legacyDraft!==null)localStorage.setItem('jinke-video-draft',legacyDraft);for(const key of Object.keys(draft))if(saved[key]!==undefined)draft[key]=saved[key];}catch(error){}
  const busy=job=>job&&['queued','running'].includes(job.status);
  const NODE_STATUS={succeeded:'完成',running:'进行中',pending:'等待',failed:'失败',skipped:'跳过'};
  const ERROR_KIND={retryable:'可以重试',permanent:'需要处理输入',needs_manual:'需人工确认'};
  function renderNodes(job){
    if(!Array.isArray(job?.nodes)||!job.nodes.length)return '';
    const rows=job.nodes.map(node=>`<li class="video-node" data-status="${esc(node.status||'pending')}"><span>${esc(node.label||node.name)}</span><em>${esc(NODE_STATUS[node.status]||node.status||'')}</em>${node.error?.message?`<small>${esc(node.error.message)}</small>`:''}</li>`).join('');
    return `<ol class="video-nodes" aria-label="制作步骤">${rows}</ol>`;
  }
  function nodePanel(job){
    if(!job?.nodes?.length)return '';
    const done=job.node_summary?.done??job.nodes.filter(node=>['succeeded','skipped'].includes(node.status)).length;
    return `<details class="video-node-disclosure" ${busy(job)?'open':''}><summary>制作步骤 ${done}/${job.nodes.length}${job.error_kind?` · ${esc(ERROR_KIND[job.error_kind]||job.error_kind)}`:''}</summary>${renderNodes(job)}</details>`;
  }
  function rememberForm(){
    const form=content.querySelector('#video-brief'); if(!form)return;
    for(const name of Object.keys(draft))draft[name]=form.elements.namedItem(name)?.value??draft[name];
    try{localStorage.setItem('jinke-video-draft',JSON.stringify(draft));}catch(error){}
  }
  function sourcesOptions(){return sources.map(s=>`<option value="${esc(s.source_document_id)}">${esc(s.filename||'教材')}</option>`).join('');}
  function watchJob(job){
    clearTimeout(timer);timer=null;
    if(typeof EventSource!=='function')return false;
    let source=null;
    try{source=new EventSource('/api/v1/teaching-video-jobs/'+encodeURIComponent(job.job_id)+'/stream',{withCredentials:true});}
    catch(error){return false;}
    let finished=false;
    const finish=()=>{
      if(finished)return;finished=true;
      try{source.close();}catch(error){}
      select(job.job_id).catch(error=>notify('任务状态刷新失败：'+error.message,true));
    };
    const onEvent=event=>{
      try{
        const payload=JSON.parse(event.data||'{}');
        if(payload.message&&selected?.job_id===job.job_id){
          selected={...selected,progress:{...(selected.progress||{}),stage:payload.message}};
          paintResult();
        }
      }catch(error){}
    };
    for(const name of ['progress','stage_changed','completed','failed','cancelled'])source.addEventListener(name,onEvent);
    source.addEventListener('end',finish);
    source.onerror=finish;
    return true;
  }
  function paintHistory(){
    const host=content.querySelector('#video-history');if(!host)return;
    host.innerHTML=items.length?items.map(job=>`<button type="button" class="video-history-row${selected?.job_id===job.job_id?' active':''}" data-video-job="${esc(job.job_id)}"><strong>${esc(job.topic)}</strong><span>${esc({succeeded:'已完成',failed:'失败，可重试',running:'制作中',queued:'排队中',cancelled:'已停止'}[job.status]||job.status)}</span></button>`).join(''):'<p class="muted">暂无视频</p>';
    host.querySelectorAll('[data-video-job]').forEach(button=>button.onclick=()=>select(button.dataset.videoJob).catch(error=>notify(error.message,true)));
  }
  function paintResult(){
    const host=content.querySelector('#video-output');if(!host)return;
    const job=selected,result=job?.result;
    const current=host.querySelector('video');
    // Preserve playback while refreshing a completed job's metadata.
    if(current&&job?.status==='succeeded'&&current.dataset.job===job.job_id)return;
    disclosures.remember();
    host.innerHTML=!job?'<p class="muted">尚未选择视频</p>':`<h2>${esc(job.topic||'教学视频')}</h2>
      ${busy(job)?renderTaskProgress(job.progress,esc,job.status==='queued'?'已提交，正在排队…':'正在制作教学视频…')+nodePanel(job)+'<p class="muted video-busy-hint">制作通常需要 1–3 分钟；可以离开此页面，回来仍会显示进度。</p><div class="row"><button type="button" class="btn" id="video-cancel">停止制作</button></div>':''}
      ${job.status==='cancelled'?`<p class="notice" role="status">视频制作已停止；已生成的半成品不会保存，可以重新制作。</p><button type="button" class="btn primary" id="video-restart">重新制作</button>`:''} ${job.error||job.status==='failed'?`<p class="notice error" role="alert">${esc(job.error||'制作未完成')}</p>${job.error_code?`<p class="muted">失败代码：${esc(job.error_code)} · ${esc(job.error_details?.stage||'制作')}${job.error_kind?` · ${esc(ERROR_KIND[job.error_kind]||job.error_kind)}`:''}</p>`:''}${job.error_details?.errors?.length?`<ul>${job.error_details.errors.map(value=>`<li>${esc(value)}</li>`).join('')}</ul>`:''}${job.recovery_attempts?.length?`<details><summary>平台检查与恢复记录（${job.recovery_attempts.length} 项）</summary><ul>${job.recovery_attempts.map(item=>`<li>${esc(item.action_taken)}：${esc(item.reason)}</li>`).join('')}</ul></details>`:''}${nodePanel(job)}<button type="button" class="btn" id="video-retry">继续未完成步骤</button>`:''}
      ${result?`<video class="video-studio-player" data-job="${esc(job.job_id)}" controls preload="metadata" src="${esc(result.url)}"></video><p class="muted">${Math.round(result.duration_seconds)} 秒 · 中文讲解 · 同步字幕 · ${(result.bytes/1048576).toFixed(1)} MB</p>
        <div class="row"><a class="btn primary" href="${esc(result.url)}" download="${esc(job.topic)}.mp4">${icon('arrow')}下载 MP4</a><button type="button" class="btn" data-export="pptx">导出 PPTX</button><button type="button" class="btn" data-export="bundle">导出离线包</button></div>
        ${(result.clips||[]).length?`<details class="video-clips"><summary>含 ${result.clips.length} 段可插入课件的片段</summary><ul>${result.clips.map(clip=>`<li>第 ${clip.index} 段${clip.title?` · ${esc(clip.title)}`:''} · ${Math.round(clip.duration_seconds)} 秒 · <button type="button" class="btn small" data-clip-attach="${clip.index}">插入课件</button> <a href="/api/v1/teaching-video-jobs/${encodeURIComponent(job.job_id)}/clips/${clip.index}" download>下载片段</a></li>`).join('')}</ul></details>`:''}
        <div class="video-attach"><label>插入课件（可选）<select id="video-attach-source"><option value="">选择一份课件</option>${sourcesOptions()}</select></label><button type="button" class="btn" id="video-attach" disabled>${icon('plus')}选择插入位置</button></div>`:''}`;
    disclosures.restore(job?.job_id||'empty');
  try{
    if(job&&!notifiedJobs.has(job.job_id)){
      if(job.status==='succeeded'){notifiedJobs.add(job.job_id);notify('教学视频已生成，可以预览或插入课件。');}
      else if(job.status==='failed'){notifiedJobs.add(job.job_id);notify('教学视频制作失败，可查看原因后重试。',true);}
    }
  }catch(error){}
  try{ if(busy(job)) window.jinkeProgress?.show(Number(job?.progress)||0, job?.status==='queued'?'视频任务排队中':'正在制作教学视频'); else window.jinkeProgress?.hide(); }catch(error){}
    const cancelBtn=host.querySelector('#video-cancel');
    if(cancelBtn)cancelBtn.onclick=async()=>{
      cancelBtn.disabled=true;
      try{
        const output=await api('/teaching-video-jobs/'+encodeURIComponent(job.job_id)+'/cancel',{method:'POST',body:{}});
        clearTimeout(timer);
        selected=output;items=items.map(item=>item.job_id===job.job_id?output:item);
        paintHistory();paintResult();
        window.jinkeProgress?.hide();
        notify('已停止视频制作。');
      }catch(error){cancelBtn.disabled=false;notify(error.message,true);}
    };
    async function resumeJob(button){
      if(!button)return;button.disabled=true;
      try{
        const output=await api('/teaching-video-jobs/'+encodeURIComponent(job.job_id)+'/retry',{method:'POST',body:{}});
        selected=output;items=items.map(item=>item.job_id===job.job_id?output:item);
        paintHistory();paintResult();
        notify('已从上次完成的位置继续制作。');
      }catch(error){button.disabled=false;notify(error.message,true);}
    }
    const restart=host.querySelector('#video-restart');
    if(restart)restart.onclick=()=>resumeJob(restart);
    const retry=host.querySelector('#video-retry');
    if(retry)retry.onclick=()=>resumeJob(retry);
    const target=host.querySelector('#video-attach-source'),attach=host.querySelector('#video-attach');
    if(target)target.onchange=()=>{attach.disabled=!target.value;};
    host.querySelectorAll('[data-export]').forEach(button=>button.onclick=async()=>{
      button.disabled=true;
      const label=button.textContent;
      button.textContent='正在导出…';
      try{
        const output=await api('/teaching-video-jobs/'+encodeURIComponent(job.job_id)+'/export',{method:'POST',body:{kind:button.dataset.export}});
        button.textContent=label;
        notify(output.kind==='pptx'?'PPTX 已生成，正在下载。':'离线包已生成，正在下载。');
        window.location.href=output.download_url;
      }catch(error){button.textContent=label;button.disabled=false;notify(error.message,true);}
    });
    host.querySelectorAll('[data-clip-attach]').forEach(button=>button.onclick=async()=>{
      const source=host.querySelector('#video-attach-source')?.value;
      if(!source){notify('请先在下方“插入课件”处选择一份课件。',true);return;}
      button.disabled=true;
      try{
        const output=await api('/teaching-video-jobs/'+encodeURIComponent(job.job_id)+'/attach',{method:'POST',body:{source_document_id:source,clip_index:Number(button.dataset.clipAttach)}});
        await insertVideo(output.source_document_id,{...output.result,caption:`${job.topic||'教学视频'} · 片段${button.dataset.clipAttach}`});
        notify('片段已插入课件，保存后写入版本。');
      }catch(error){button.disabled=false;notify(error.message,true);}
    });
    if(attach)attach.onclick=async()=>{
      attach.disabled=true;
      try{const output=await api('/teaching-video-jobs/'+encodeURIComponent(job.job_id)+'/attach',{method:'POST',body:{source_document_id:target.value}});
        await insertVideo(output.source_document_id,{...output.result,caption:job.topic});
      }catch(error){attach.disabled=false;notify(error.message,true);}
    };
  }
  function aiStatusLabel(job){
    return {queued:'已提交，等待云端处理…',running:'云端生成中…',succeeded:'已生成',failed:'生成失败',cancelled:'已停止'}[job?.status]||'';
  }
  function paintAi(){
    const host=content.querySelector('#video-ai-result');if(!host)return;
    const job=aiJob;
    host.innerHTML=!job?'':`<article class="video-ai-card">
      <h3>AI 情境视频</h3>
      <p class="muted">${esc(aiStatusLabel(job))}${job.status==='succeeded'?' · 已保存到媒体库':''}</p>
      ${job.status==='succeeded'&&job.result?`<video controls preload="metadata" src="${esc(job.result.url)}"></video><div class="row"><a class="btn primary" href="${esc(job.result.url)}" download>下载视频</a><button type="button" class="btn" id="video-ai-insert">插入课件</button></div>`:''}
      ${['queued','running'].includes(job.status)?`<div class="row"><button type="button" class="btn" id="video-ai-cancel">停止等待</button><p class="muted">停止等待不会取消云端任务；平台不会重复提交。</p></div>`:''}
      ${job.error?`<p class="notice error" role="alert">${esc(job.error)}</p><p class="muted">${esc(job.error_code||'')}${job.error_kind?` · ${esc({retryable:'可重试',permanent:'需处理',needs_manual:'需人工确认'}[job.error_kind]||job.error_kind)}`:''}</p>`:''}
    </article>`;
    const cancel=host.querySelector('#video-ai-cancel');
    if(cancel)cancel.onclick=async()=>{
      cancel.disabled=true;
      try{aiJob=await api('/teaching-video-jobs/'+encodeURIComponent(aiJob.job_id)+'/cancel',{method:'POST',body:{}});paintAi();notify('已停止等待云端视频。');}
      catch(error){cancel.disabled=false;notify(error.message,true);}
    };
    const insert=host.querySelector('#video-ai-insert');
    if(insert)insert.onclick=async()=>{
      const source=content.querySelector('#video-ai-source')?.value;
      if(!source){notify('请先在表单里选择要插入的课件。',true);return;}
      insert.disabled=true;
      try{await insertVideo(source,{...aiJob.result,caption:'AI 情境视频'});notify('AI 视频已插入课件，保存后写入版本。');}
      catch(error){insert.disabled=false;notify(error.message,true);}
    };
  }
  function stopAiPolling(){clearTimeout(aiTimer);aiTimer=null;}
  async function pollAi(){
    if(!aiJob)return;
    try{
      const job=await api('/remote-video-jobs/'+encodeURIComponent(aiJob.job_id));
      aiJob=job;paintAi();
      if(['queued','running'].includes(job.status))aiTimer=setTimeout(()=>pollAi().catch(()=>{}),2500);
    }catch(error){notify('AI 视频状态暂时无法读取：'+error.message,true);}
  }
  function bindAi(){
    const form=content.querySelector('#video-ai-brief');if(!form)return;
    form.onsubmit=async event=>{
      event.preventDefault();
      if(aiSubmitting)return;
      const data=new FormData(form);
      const prompt=String(data.get('prompt')||'').trim();
      const size=String(data.get('size')||'1280*720');
      const source=String(data.get('source_id')||'');
      if(prompt.length<6){notify('请把画面描述写得更具体一些（至少 6 个字）。',true);return;}
      if(!source){notify('请选择要生成素材的课件。',true);return;}
      aiSubmitting=true;stopAiPolling();
      const button=form.querySelector('#video-ai-create'),status=content.querySelector('#video-ai-status');
      if(button)button.disabled=true;if(status)status.textContent='正在提交云端任务…';
      try{
        aiJob=await api('/source-documents/'+encodeURIComponent(source)+'/remote-video-jobs',{method:'POST',body:{mode:'knowledge',prompt,size}});
        if(status)status.textContent='已提交，云端生成通常需要 1–5 分钟。';
        paintAi();pollAi();
      }catch(error){if(status)status.textContent=error.message;notify(error.message,true);}
      finally{aiSubmitting=false;if(button)button.disabled=false;}
    };
  }

  function render(){
    disclosures.leave();
    briefDisclosures.remember();
    content.innerHTML=`<div class="page-head"><div><h2>自主教学视频制作</h2><p>输入讲解主题和教学要求，制作带中文讲解与字幕的视频。可独立下载，也可选择位置插入课件。</p></div></div>
      <div class="video-workspace"><section class="video-brief-section"><details class="video-brief-disclosure" data-disclosure-key="video-brief" open><summary><strong>视频制作需求</strong><span class="muted">展开／收起</span></summary><form id="video-brief" class="stack">
        <label>讲解主题<input name="topic" required minlength="2" maxlength="160" placeholder="例如：需求价格弹性为什么影响企业定价" value="${esc(draft.topic)}"></label>
        <label>教学对象<input name="audience" required maxlength="160" value="${esc(draft.audience)}"></label>
        <label>讲解要求<textarea name="requirements" rows="5" maxlength="3000" placeholder="例如：用咖啡店涨价举例，解释弹性与收入的关系，突出容易混淆的地方">${esc(draft.requirements)}</textarea></label>
        <div class="video-brief-options"><label>目标时长<select name="minutes">${[1,2,3,5].map(m=>`<option value="${m}" ${Number(draft.minutes)===m?'selected':''}>约 ${m} 分钟</option>`).join('')}</select></label>
        <label>讲解声音<select name="voice">${(capability?.voices||[]).map(v=>`<option value="${esc(v.id)}" ${(draft.voice||capability.default_voice)===v.id?'selected':''}>${esc(v.label)}</option>`).join('')}</select></label></div>
        <label>参考课件（可选）<select name="reference_source_id"><option value="">不参考课件</option>${sourcesOptions()}</select></label>
        <button type="submit" class="btn primary" id="video-create-demand" ${capability?.ready?'':'disabled'}>${icon('mic')}制作教学视频</button>
        <p id="video-submit-status" role="status">${capability&&!capability.ready?'模型、语音或视频处理工具待配置':''}</p>
        <p class="muted">${capability?.judge?'讲解语义审查：自动开启（模型异常时自动降级，不阻塞制作）':'讲解语义审查：已关闭（环境变量 JINKE_VIDEO_JUDGE=0）'}</p>
      </form></details><section class="video-ai-section"><details class="video-brief-disclosure" data-disclosure-key="video-ai" open><summary><strong>AI 生成视频（情境素材）</strong><span class="muted">云端生成 · 适合片头、情境与氛围</span></summary>
      <form id="video-ai-brief" class="stack">
        <p class="muted">这是云端文生视频：适合片头、情境、氛围镜头；讲解、公式与推导请用上面的教学视频（本地合成）。</p>
        <label>画面描述<textarea name="prompt" rows="3" minlength="6" maxlength="600" placeholder="例如：清晨的咖啡店，暖光，顾客排队，镜头缓慢推近柜台" required></textarea></label>
        <div class="video-brief-options"><label>画面比例<select name="size"><option value="1280*720">横屏 16:9</option><option value="720*1280">竖屏 9:16</option><option value="1920*1080">横屏 1080P</option></select></label>
        <label>参考课件<select name="source_id" id="video-ai-source"><option value="">选择一份课件</option>${sourcesOptions()}</select></label></div>
        <button type="submit" class="btn primary" id="video-ai-create">生成情境视频</button>
        <p id="video-ai-status" role="status" class="muted"></p>
      </form></details>
      <div id="video-ai-result" aria-live="polite"></div></section><section class="video-library"><h2>我的视频</h2><div id="video-history"></div></section></section>
      <section class="video-output" id="video-output" aria-label="视频成品"></section></div>`;
    const form=content.querySelector('#video-brief');
    form.elements.namedItem('reference_source_id').value=draft.reference_source_id;
    form.oninput=rememberForm;form.onchange=rememberForm;
    form.onsubmit=async event=>{event.preventDefault();rememberForm();await submit({...draft,minutes:Number(draft.minutes),voice:draft.voice||null,reference_source_id:draft.reference_source_id||null});};
    briefDisclosures.restore('video-brief');briefDisclosures.restore('video-ai');paintHistory();paintResult();bindAi();paintAi();
  }
  async function submit(body){
    if(submitting)return;
    submitting=true;
    const button=content.querySelector('#video-create-demand'),status=content.querySelector('#video-submit-status');
    const reset=setButtonPending(button,'正在提交…',esc);
    if(status)status.innerHTML=renderWaiting('正在提交视频需求…',esc);
    const token=epoch;
    try{
      const job=await api('/teaching-video-jobs',{method:'POST',body});
      if(!active||token!==epoch)return;
      selected=job;items=[job,...items.filter(j=>j.job_id!==job.job_id)];
      if(status)status.textContent=job.status==='succeeded'?'已复用同一需求的成品':'已提交制作';
      paintHistory();paintResult();await select(job.job_id);
    }catch(error){if(active&&token===epoch){if(status)status.textContent=error.message;notify(error.message,true);}}
    finally{submitting=false;reset();if(active&&token===epoch&&button)button.disabled=!capability?.ready;}
  }
  async function select(id){
    clearTimeout(timer);const token=epoch,selection=++selectionEpoch;
    const job=await api('/teaching-video-jobs/'+encodeURIComponent(id));
    if(!active||token!==epoch||selection!==selectionEpoch)return;
    selected=job;items=items.map(j=>j.job_id===id?job:j);paintHistory();paintResult();
    if(busy(job)&&watchJob(job)){/* SSE 已接管进度；断线时页面回退到轮询 */return;}
    if(busy(job))timer=setTimeout(()=>select(id).catch(error=>{if(active)notify('任务状态暂时无法读取，重新点击视频可刷新：'+error.message,true);}),2000);
  }
  async function mount(){
    disclosures.leave();
    briefDisclosures.leave();
    active=true;const token=++epoch;content.innerHTML=`<div class="loading-state" role="status">${renderWaiting('正在读取视频工作室…',esc)}</div>`;
    try{
      const [info,history,materials]=await Promise.all([api('/teaching-video-capability'),api('/teaching-video-jobs'),api('/source-documents')]);
      if(!active||token!==epoch)return;
      capability=info;items=history.items||[];sources=materials.items||[];
      selected=items.find(j=>j.job_id===selected?.job_id)||items[0]||null;
      render();if(selected)await select(selected.job_id);
    }catch(error){if(active&&token===epoch){content.innerHTML='<p role="alert">'+esc(error.message)+'</p>';notify(error.message,true);}}
  }
  function leave(){stopAiPolling();try{window.jinkeProgress?.hide();}catch(error){}rememberForm();briefDisclosures.leave();disclosures.leave();briefDisclosures.leave();active=false;epoch++;clearTimeout(timer);}
  return {mount,leave};
}
