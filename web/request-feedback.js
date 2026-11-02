// Share only in-flight reads: later reads always fetch fresh server state.
export function createSharedReads(){
  const pending=new Map();
  return (key,operation)=>{
    if(pending.has(key))return pending.get(key);
    const request=Promise.resolve().then(operation).finally(()=>pending.delete(key));
    pending.set(key,request);
    return request;
  };
}

export function renderWaiting(label,esc,startedAt){
  const start=Number(startedAt)||0;
  const seconds=start?Math.max(0,Math.floor((Date.now()-start)/1000)):0;
  const elapsed=start?`<span class="wait-elapsed" data-start="${start}">${seconds>=60?`已用 ${Math.floor(seconds/60)} 分 ${seconds%60} 秒`:`已用 ${seconds} 秒`}</span>`:'';
  return `<span class="waiting-feedback"${start?` data-started-at="${start}"`:''}><span class="wait-spinner" aria-hidden="true"></span><span>${esc(label)}</span>${elapsed}</span>`;
}

export function renderTaskProgress(progress,esc,fallback='正在等待任务状态…'){
  const done=Number(progress?.done),total=Number(progress?.total);
  const measured=Number.isFinite(done)&&Number.isFinite(total)&&total>0&&done>=0;
  const stage=progress?.stage||fallback;
  return `<div class="task-wait" role="status">${renderWaiting(stage,esc)}${measured?`<span class="muted">本步骤 ${Math.min(done,total)} / ${total}</span><progress aria-label="${esc(stage)}的步骤进度" max="${total}" value="${Math.min(done,total)}"></progress>`:'<progress aria-label="正在等待任务处理"></progress>'}${progress?.message?`<p class="muted">${esc(progress.message)}</p>`:''}</div>`;
}

export function setButtonPending(button,label,esc){
  if(!button)return ()=>{};
  const original=button.innerHTML,disabled=button.disabled;
  button.disabled=true;
  button.setAttribute?.('aria-busy','true');
  button.innerHTML=renderWaiting(label,esc);
  return ()=>{
    button.innerHTML=original;button.disabled=disabled;
    button.removeAttribute?.('aria-busy');
  };
}

export function requestLabel(path,method){
  if(method!=='GET'){
    if(path==='/generation-jobs')return '正在提交课件制作任务…';
    if(path==='/teaching-video-jobs')return '正在提交教学视频需求…';
    if(path.endsWith('/confirm-outline'))return '正在确认目录…';
    if(path.endsWith('/narrations'))return '正在提交小节讲解任务…';
    if(path.endsWith('/rewrite'))return '正在改写讲解脚本…';
    if(path.startsWith('/resource-revisions/'))return '正在保存课件修改…';
    if(path.endsWith('/publish'))return '正在发布课程…';
    return '正在处理你的操作…';
  }
  if(path==='/auth/me')return '正在连接教师空间…';
  if(path==='/source-documents')return '正在读取教材列表…';
  if(path.endsWith('/narration-sections'))return '正在读取小节讲解…';
  if(path.includes('capabilit'))return '正在检查制作服务…';
  if(path.includes('/narration-jobs/')||path.includes('/generation-jobs/')||path.includes('/teaching-video-jobs/'))return '正在获取最新任务进度…';
  return '正在读取平台数据…';
}

export function createRequestFeedback(host,esc){
  const active=new Map();
  let timer=null;
  function paint(){
    host.hidden=!active.size;
    if(!active.size){clearInterval(timer);timer=null;host.innerHTML='';return;}
    const first=active.values().next().value;
    host.innerHTML=renderWaiting(first.label,esc)+`<span class="request-elapsed" aria-hidden="true">已等待 ${Math.floor((Date.now()-first.started)/1000)} 秒</span>`;
    if(!timer)timer=setInterval(()=>{
      const elapsed=host.querySelector('.request-elapsed');
      const item=active.values().next().value;
      if(elapsed&&item)elapsed.textContent=`已等待 ${Math.floor((Date.now()-item.started)/1000)} 秒`;
    },1000);
  }
  return {
    begin(label){
      const token=Symbol();active.set(token,{label,started:Date.now()});paint();
      return ()=>{active.delete(token);paint();};
    },
    clear(){active.clear();paint();},
  };
}
