import {renderLessonPreview,mountLessonPreview} from './lesson-preview.js?v=20261224-video-opt2';
import {mountLessonReader} from './lesson-reader.js';
import {hasWordCoursePreview,renderWordCoursePreview,mountWordCoursePreview} from './student-word-course-preview.js?v=20261224-video-opt2';
import {mountWordCourseReader} from './word-course-reader.js?v=20261022-word-reading';

const root=document.querySelector('#lesson-root');
let cleanup=()=>{},currentPreview=null,lastKey='';
let assessmentEnabled=false,assessmentSequence=0;
const pendingAssessments=new Map();
const notify=(type,detail={})=>window.parent.postMessage({source:'jinke-published-lesson',type,...detail},location.origin);

function normalizeAssessmentState(value){
  const state={};
  if(!value||typeof value!=='object'||Array.isArray(value))return state;
  for(const [id,entry] of Object.entries(value)){
    if(!id||!entry||typeof entry!=='object'||Array.isArray(entry))continue;
    if(!Number.isInteger(entry.selectedIndex)||entry.selectedIndex<0||typeof entry.isCorrect!=='boolean')continue;
    state[id]={selectedIndex:entry.selectedIndex,isCorrect:entry.isCorrect,
      explanation:typeof entry.explanation==='string'?entry.explanation:'',
      attemptCount:Number.isInteger(entry.attemptCount)&&entry.attemptCount>0?entry.attemptCount:1};
  }
  return state;
}

function rejectPendingAssessments(message){
  for(const pending of pendingAssessments.values()){clearTimeout(pending.timer);pending.reject(new Error(message));}
  pendingAssessments.clear();
}

function submitAssessment(payload){
  return new Promise((resolve,reject)=>{
    if(!assessmentEnabled){reject(new Error('当前页面未开启自测提交。'));return;}
    if(!payload||typeof payload.questionId!=='string'||!payload.questionId||!Number.isInteger(payload.selectedIndex)||payload.selectedIndex<0||typeof payload.clientEventId!=='string'||!payload.clientEventId){reject(new Error('作答信息不完整，请刷新后重试。'));return;}
    const requestId=`assessment-${Date.now().toString(36)}-${++assessmentSequence}`;
    const timer=setTimeout(()=>{if(pendingAssessments.delete(requestId))reject(new Error('提交超时，请检查网络后重试。'));},30000);
    pendingAssessments.set(requestId,{resolve,reject,timer});
    window.parent.postMessage({source:'jinke-published-lesson',type:'assessment-submit',requestId,questionId:payload.questionId,sectionId:typeof payload.sectionId==='string'?payload.sectionId:'',selectedIndex:payload.selectedIndex,clientEventId:payload.clientEventId},location.origin);
  });
}

window.addEventListener('message',event=>{
  if(event.origin!==location.origin||event.source!==window.parent)return;
  if(event.data?.type==='open-knowledge-graph'){
    cleanup.openKnowledgeGraph?.();
    return;
  }
  if(event.data?.type==='jump'){
    const anchor=event.data.anchor;
    if(hasWordCoursePreview(currentPreview)){cleanup.jump?.(anchor,event.data.offset);return;}
    const index=currentPreview?.blocks.findIndex(block=>block.block_id===anchor);
    const main=root.querySelector('.lesson-main-scroll');
    const target=anchor==='chapter_exercises'?root.querySelector('#lesson-exercises'):index>=0?root.querySelector(`#lesson-block-${index}`):root.querySelector('[data-lesson-heading]');
    if(main&&target){
      const offset=event.data.offset;
      const nodes=[...root.querySelectorAll('[data-lesson-heading],#lesson-exercises')];
      const y=target.getBoundingClientRect().top-main.getBoundingClientRect().top+main.scrollTop;
      const next=nodes[nodes.indexOf(target)+1];
      const height=next?next.getBoundingClientRect().top-target.getBoundingClientRect().top:main.scrollHeight-y;
      main.scrollTo({top:y-22+(Number.isFinite(offset)&&offset>0&&offset<1?Math.max(0,height)*offset:0),behavior:'instant'});
      cleanup.reset?.();
    }
    return;
  }
  const message=event.data;
  if(message?.type==='assessment-result'){
    const pending=pendingAssessments.get(message.requestId);
    if(!pending)return;
    pendingAssessments.delete(message.requestId);
    clearTimeout(pending.timer);
    if(message.ok===true&&message.result&&typeof message.result==='object'&&typeof message.result.isCorrect==='boolean')pending.resolve(message.result);
    else pending.reject(new Error(typeof message.error==='string'&&message.error?message.error:'作答提交失败，请稍后重试。'));
    return;
  }
  if(message?.type!=='lesson-data')return;
  const {preview,courseId,scene,version,assessmentState}=message;
  if(!preview||!Array.isArray(preview.blocks)||!Array.isArray(preview.resources)||
     ![courseId,scene,version].every(value=>typeof value==='string'&&value.length))return;
  const allow=message.allowAssessmentSubmit===true,state=normalizeAssessmentState(assessmentState);
  const key=`${courseId}|${scene}|${version}|${preview.wordSite?.url||''}|${allow?'1':'0'}`;
  if(key===lastKey){
    if(assessmentEnabled)cleanup.applyAssessmentState?.(state);
    return;
  }
  cleanup();
  rejectPendingAssessments('课件内容已更新，请重新提交作答。');
  currentPreview=preview;
  lastKey=key;
  assessmentEnabled=allow&&!hasWordCoursePreview(preview);
  const mediaBase=`/api/v1/courses/${encodeURIComponent(courseId)}/media/`;
  const mediaQuery=`?scene=${encodeURIComponent(scene)}&version=${encodeURIComponent(version)}`;
  // Narration audio is served only for sentences listed in this published version.
  const narrationAudioBase=`/api/v1/courses/${encodeURIComponent(courseId)}/narration-audio/`;
  if(hasWordCoursePreview(preview)){
    const wordPreview={...preview,narrationAudioBase,narrationAudioQuery:mediaQuery,mediaBase,mediaQuery,published:true,onPractice:attempt=>notify('practice',attempt),onPosition:anchor=>notify('position',{anchor}),onReadingWindow:sample=>notify('reading-window',sample),onKnowledgeGraph:detail=>notify('knowledge-graph',detail),onOpenExperimentLab:detail=>notify('open-experiment-lab',detail)};
    root.innerHTML=renderWordCoursePreview(wordPreview);
    const unmount=mountWordCoursePreview(root,wordPreview);
    const unmountReader=mountWordCourseReader(root,wordPreview);
    cleanup=()=>{unmountReader();unmount();};
    cleanup.jump=unmount.jump;
    cleanup.openKnowledgeGraph=unmount.openKnowledgeGraph;
    notify('mounted',{headings:Object.keys(preview.wordSite.sectionAnchors||{}).length});
    return;
  }
  const assessmentOptions=allow?{allowAssessmentSubmit:true,initialAssessments:state}:{};
  root.innerHTML=renderLessonPreview({...preview,narrationAudioBase,narrationAudioQuery:mediaQuery,mediaBase,mediaQuery,published:true,...assessmentOptions});
  // 讲解播放状态标识：监听播放器发出的 narration:state；未播放时保持隐藏，不改变页面既有行为。
  let narrationBadge=null;
  const onNarrationState=event=>{
    const detail=event.detail||{};
    if(!narrationBadge){
      narrationBadge=document.createElement('div');
      narrationBadge.id='narration-state';
      Object.assign(narrationBadge.style,{position:'fixed',right:'18px',bottom:'18px',zIndex:60,
        padding:'6px 12px',borderRadius:'999px',background:'rgba(36,48,42,.9)',color:'#fff',
        font:'12px/1.5 "Noto Sans SC","Microsoft YaHei",sans-serif',pointerEvents:'none',
        opacity:'0',transition:'opacity .2s'});
      root.appendChild(narrationBadge);
    }
    if(detail.state==='idle'){narrationBadge.style.opacity='0';return;}
    const label=detail.state==='playing'?'正在讲解':detail.state==='paused'?'已暂停':'讲解结束';
    narrationBadge.textContent=`${label} · 第 ${Number(detail.index||0)+1}/${Number(detail.total||0)} 句`;
    narrationBadge.style.opacity='1';
  };
  root.addEventListener('narration:state',onNarrationState);
  const unmount=mountLessonPreview(root,preview.resources,allow?{...assessmentOptions,onAssessmentSubmit:submitAssessment}:{});
  const onPractice=event=>{
    const button=event.target.closest?.('button[data-lesson-answer]');
    const id=button?.dataset.lessonAnswer;
    const chosen=button?.closest('fieldset')?.querySelector('input:checked');
    if(!event.isTrusted || !chosen || !/^\d+:\d+$/.test(id))return;
    const [ri,qi]=id.split(':').map(Number), resource=preview.resources[ri];
    const q=(resource?.questions||resource?.config?.questions||[])[qi];
    if(q?.server_graded || (q?.correct_index??q?.answer_index??q?.answer)!=null)
      notify('practice',{qid:`class:${id}`,selected:[Number(chosen.value)]});
  };
  root.addEventListener('click',onPractice);
  const unmountReader=mountLessonReader(root);
  const main=root.querySelector('.lesson-main-scroll');
  const headings=[...root.querySelectorAll('[data-lesson-heading]')];
  const exercises=root.querySelector('#lesson-exercises');
  let last=-1,lastAction=-Infinity;
  const track=()=>{
    if(!main||!headings.length)return;
    const top=main.getBoundingClientRect().top+Math.min(150,main.clientHeight/3);
    let index=0;
    for(let i=0;i<headings.length;i++)if(headings[i].getBoundingClientRect().top<=top)index=i;
    const anchor=exercises&&exercises.getBoundingClientRect().top<=top?'chapter_exercises':preview.blocks[Number(headings[index].dataset.lessonHeading)]?.block_id;
    if(anchor!==last){last=anchor;notify('position',{anchor});}
    const current=anchor==='chapter_exercises'?exercises:headings[index];
    const next=current===exercises?null:headings[index+1]||exercises;
    const y=current.getBoundingClientRect().top-main.getBoundingClientRect().top;
    const h=next?next.getBoundingClientRect().top-current.getBoundingClientRect().top:main.scrollHeight-main.scrollTop-y;
    if(h>0&&y<main.clientHeight&&y+h>0)notify('reading-window',{anchor,
      start:Math.max(0,-y/h),end:Math.min(1,(main.clientHeight-y)/h),offset:Math.max(0,(22-y)/h),
      active:performance.now()-lastAction<60000&&!document.activeElement?.matches('input,textarea,select,[contenteditable="true"]')});
  };
  const interaction=event=>{if(event.isTrusted){lastAction=performance.now();track();}};
  const events=['pointerdown','wheel','keydown','touchmove'];
  events.forEach(name=>main?.addEventListener(name,interaction,{passive:true,capture:true}));
  window.addEventListener('resize',track);
  main?.addEventListener('scroll',track,{passive:true});
  track();
  cleanup=()=>{root.removeEventListener('click',onPractice);events.forEach(name=>main?.removeEventListener(name,interaction,true));window.removeEventListener('resize',track);main?.removeEventListener('scroll',track);root.removeEventListener('narration:state',onNarrationState);narrationBadge?.remove();unmountReader();unmount();assessmentEnabled=false;rejectPendingAssessments('课件内容已更新，请重新提交作答。');};
  cleanup.reset=()=>{lastAction=-Infinity;track();};
  cleanup.applyAssessmentState=unmount.applyAssessmentState;
  notify('mounted',{headings:headings.length,experiments:root.querySelectorAll('[data-interactive-resource],[data-computed-lab],[data-experiment]').length,questions:root.querySelectorAll('[data-lesson-answer]').length,notebooks:root.querySelectorAll('[data-python-notebook]').length});
  notify('knowledge-graph',{available:false});
});

window.addEventListener('beforeunload',()=>cleanup());
notify('ready');
