import {renderLessonPreview,mountLessonPreview} from './lesson-preview.js?v=20261031-bayes-phase1';
import {mountLessonReader} from './lesson-reader.js';
import {hasWordCoursePreview,renderWordCoursePreview,mountWordCoursePreview} from './word-course-preview.js?v=20261204-reader-clean';
import {mountWordCourseReader} from './word-course-reader.js?v=20261022-word-reading';

const root=document.querySelector('#lesson-root');
let cleanup=()=>{},currentPreview=null,lastKey='';
const notify=(type,detail={})=>window.parent.postMessage({source:'jinke-published-lesson',type,...detail},location.origin);

window.addEventListener('message',event=>{
  if(event.origin!==location.origin||event.source!==window.parent)return;
  if(event.data?.type==='jump'){
    const anchor=event.data.anchor;
    if(hasWordCoursePreview(currentPreview)){cleanup.jump?.(anchor);return;}
    const index=currentPreview?.blocks.findIndex(block=>block.block_id===anchor);
    const main=root.querySelector('.lesson-main-scroll');
    const target=anchor==='chapter_exercises'?root.querySelector('#lesson-exercises'):index>=0?root.querySelector(`#lesson-block-${index}`):root.querySelector('[data-lesson-heading]');
    if(main&&target)main.scrollTo({top:main.scrollTop+target.getBoundingClientRect().top-main.getBoundingClientRect().top-22,behavior:'auto'});
    return;
  }
  if(event.data?.type!=='lesson-data')return;
  const {preview,courseId,scene,version}=event.data;
  if(!preview||!Array.isArray(preview.blocks)||!Array.isArray(preview.resources)||
     ![courseId,scene,version].every(value=>typeof value==='string'&&value.length))return;
  const key=`${courseId}|${scene}|${version}|${preview.wordSite?.url||''}`;
  if(key===lastKey)return;
  cleanup();
  currentPreview=preview;
  lastKey=key;
  const mediaBase=`/api/v1/courses/${encodeURIComponent(courseId)}/media/`;
  const mediaQuery=`?scene=${encodeURIComponent(scene)}&version=${encodeURIComponent(version)}`;
  // Narration audio is served only for sentences listed in this published version.
  const narrationAudioBase=`/api/v1/courses/${encodeURIComponent(courseId)}/narration-audio/`;
  if(hasWordCoursePreview(preview)){
    const wordPreview={...preview,narrationAudioBase,narrationAudioQuery:mediaQuery,mediaBase,mediaQuery,published:true,onPosition:anchor=>notify('position',{anchor})};
    root.innerHTML=renderWordCoursePreview(wordPreview);
    const unmount=mountWordCoursePreview(root,wordPreview);
    const unmountReader=mountWordCourseReader(root,wordPreview);
    cleanup=()=>{unmountReader();unmount();};
    cleanup.jump=unmount.jump;
    notify('mounted',{headings:Object.keys(preview.wordSite.sectionAnchors||{}).length});
    return;
  }
  root.innerHTML=renderLessonPreview({...preview,narrationAudioBase,narrationAudioQuery:mediaQuery,mediaBase,mediaQuery,published:true});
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
  const unmount=mountLessonPreview(root,preview.resources);
  const unmountReader=mountLessonReader(root);
  const main=root.querySelector('.lesson-main-scroll');
  const headings=[...root.querySelectorAll('[data-lesson-heading]')];
  const exercises=root.querySelector('#lesson-exercises');
  let last=-1;
  const track=()=>{
    if(!main||!headings.length)return;
    const top=main.getBoundingClientRect().top+Math.min(150,main.clientHeight/3);
    let index=0;
    for(let i=0;i<headings.length;i++)if(headings[i].getBoundingClientRect().top<=top)index=i;
    const anchor=exercises&&exercises.getBoundingClientRect().top<=top?'chapter_exercises':preview.blocks[Number(headings[index].dataset.lessonHeading)]?.block_id;
    if(anchor!==last){last=anchor;notify('position',{anchor});}
  };
  main?.addEventListener('scroll',track,{passive:true});
  track();
  cleanup=()=>{main?.removeEventListener('scroll',track);root.removeEventListener('narration:state',onNarrationState);narrationBadge?.remove();unmountReader();unmount();};
  notify('mounted',{headings:headings.length,experiments:root.querySelectorAll('[data-interactive-resource],[data-computed-lab],[data-experiment]').length,questions:root.querySelectorAll('[data-lesson-answer]').length,notebooks:root.querySelectorAll('[data-python-notebook]').length});
});

window.addEventListener('beforeunload',()=>cleanup());
notify('ready');
