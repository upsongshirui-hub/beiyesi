import {renderNarrationPlayer,mountNarrationPlayer} from './narration-player.js?v=20261224-video-opt2';

const escape=value=>String(value??'').replace(/[&<>"']/g,char=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));
const valueOf=block=>{
  const value=block.content??block.body??'';
  if(typeof value!=='string')return value;
  try{return JSON.parse(value);}catch{return value;}
};
const textOf=value=>typeof value==='string'?value:String(value?.text??value?.caption??'');

export function hasWordCoursePreview(preview){
  // Only the server-issued, scoped asset capability can run inside this frame.
  return /^\/api\/v1\/word-course-assets\/[A-Za-z0-9_-]{43}\/[^?#\\\x00-\x20]+\.html?$/i.test(preview?.wordSite?.url||'');
}

function attachments(preview){
  const sections=new Map();
  const anchors=preview.wordSite?.sectionAnchors||{};
  const hasAnchors=Object.keys(anchors).length>0;
  const headings=new Map((preview.blocks||[]).filter(block=>(block.block_type||block.type)==='heading').map(block=>[block.block_id||block.id,{id:block.block_id||block.id,title:textOf(valueOf(block))||'小节'}]));
  const firstAnchored=[...headings.values()].find(heading=>typeof anchors[heading.id]==='string'&&anchors[heading.id])||null;
  let current={id:'',title:preview.chapterTitle||'课程'};
  let currentAnchored=firstAnchored;
  for(const block of preview.blocks||[]){
    const type=block.block_type||block.type;
    if(type==='heading'){
      const id=block.block_id||block.id;
      current={id,title:textOf(valueOf(block))||'小节'};
      if(typeof anchors[id]==='string'&&anchors[id])currentAnchored=current;
    }
    if(type!=='video')continue;
    const config=valueOf(block);
    const explicit=headings.get(config?.section_block_id);
    const owner=(explicit&&(!hasAnchors||anchors[explicit.id]))?explicit:(hasAnchors&&currentAnchored?currentAnchored:(explicit||current));
    const digest=String(config?.media_digest||'');
    const local=/^[a-f0-9]{64}$/.test(digest)?`${preview.mediaBase||`/api/v1/source-documents/${encodeURIComponent(preview.sourceDocumentId)}/media/`}${digest}${preview.mediaQuery||''}`:'';
    const raw=String(block.url||config?.url||local);
    // Older saved blocks may retain a teacher-only URL alongside the digest.
    // Student playback must use its version-scoped course authorization route.
    const url=local&&/^\/api\/v1\/courses\/[^/]+\/media\/$/.test(preview.mediaBase||'')&&/^\/api\/v1\/source-documents\/[^/?#]+\/media\//.test(raw)?local:raw;
    if(!/^https?:\/\//i.test(url)&&!/^\/api\/v1\//.test(url))continue;
    if(!sections.has(owner.id))sections.set(owner.id,{...owner,videos:[],narration:null});
    sections.get(owner.id).videos.push({url,caption:config?.caption||'小节教学视频'});
  }
  for(const narration of preview.narrations||[]){
    // Published/playback manifests omit status; direct records must be confirmed.
    if(!narration.scenes?.length||(narration.status&&narration.status!=='ready'))continue;
    const id=narration.section_block_id;
    if(!sections.has(id))sections.set(id,{id,title:narration.section_title||'小节讲解',videos:[],narration:null});
    sections.get(id).narration=narration;
  }
  return [...sections.values()].filter(section=>section.videos.length||section.narration);
}

const audioBase=preview=>preview.narrationAudioBase||`/api/v1/source-documents/${encodeURIComponent(preview.sourceDocumentId)}/narration-audio/`;
const sectionHtml=(section,preview)=>section.videos.map(video=>`<figure class="word-course-video"><video controls preload="metadata" playsinline src="${escape(video.url)}"></video><figcaption>${escape(video.caption)}</figcaption></figure>`).join('')+(section.narration?renderNarrationPlayer({narration:section.narration,audioBase:audioBase(preview)}):'');
const mountSection=(host,section,preview)=>section.narration?mountNarrationPlayer(host,{scenes:section.narration.scenes,audioBase:audioBase(preview),audioQuery:preview.narrationAudioQuery||'',mediaBase:preview.mediaBase||`/api/v1/source-documents/${encodeURIComponent(preview.sourceDocumentId)}/media/`,mediaQuery:preview.mediaQuery||''}):()=>{};
const pauseVideos=host=>host?.querySelectorAll('video').forEach(video=>video.pause());

export function renderWordCoursePreview(preview){
  if(!hasWordCoursePreview(preview))return '<p role="alert">课程网页地址已失效，请刷新后重新预览。</p>';
  const sections=attachments(preview);
  return `<div class="word-course-preview" data-word-course-preview>${sections.length&&!preview.published?`<details class="word-course-extras" data-word-extras><summary>小节讲解与视频 <span>${sections.length} 个小节</span></summary><div class="word-course-extra-controls"><label>选择小节 <select data-word-section>${sections.map((section,index)=>`<option value="${index}">${escape(section.title)}</option>`).join('')}</select></label><button type="button" class="btn small" data-word-locate>定位正文</button><button type="button" class="btn small" data-word-open-explanation>浮窗讲解</button></div><div class="word-course-extra-content" data-word-extra-content></div></details>`:''}<iframe data-word-course-frame title="${escape(preview.chapterTitle||'完整互动课件')}" sandbox="allow-scripts allow-downloads" referrerpolicy="no-referrer" src="${escape(preview.wordSite.url)}"></iframe>${sections.length?'<div class="word-course-explanation" data-word-explanation hidden><section class="word-course-explanation-dialog" role="dialog" aria-modal="true" aria-label="小节讲解" tabindex="-1" data-word-explanation-dialog><header class="word-course-explanation-header"><div><span>小节讲解</span><h2 data-word-explanation-title></h2></div><button type="button" class="word-course-explanation-close" aria-label="关闭小节讲解" data-word-explanation-close>×</button></header><div class="word-course-explanation-content" data-word-explanation-content></div></section></div>':''}</div>`;
}

export function mountWordCoursePreview(root,preview){
  const frame=root.querySelector('[data-word-course-frame]');
  if(!frame){const empty=()=>{};empty.jump=()=>{};empty.openKnowledgeGraph=()=>{};return empty;}
  const sections=attachments(preview);
  const select=root.querySelector('[data-word-section]');
  const host=root.querySelector('[data-word-extra-content]');
  const wrapper=root.querySelector('[data-word-course-preview]');
  const overlay=root.querySelector('[data-word-explanation]');
  const modal=root.querySelector('[data-word-explanation-dialog]');
  const modalTitle=root.querySelector('[data-word-explanation-title]');
  const modalContent=root.querySelector('[data-word-explanation-content]');
  const closeButton=root.querySelector('[data-word-explanation-close]');
  const anchors=preview.wordSite?.sectionAnchors||{};
  const blockByAnchor=new Map(Object.entries(anchors).map(([id,anchor])=>[anchor,id]));
  const explanations=new Map();
  for(const section of sections){
    const anchor=anchors[section.id];
    if(typeof anchor!=='string'||!anchor)continue;
    const existing=explanations.get(anchor);
    if(!existing)explanations.set(anchor,{...section,videos:[...section.videos]});
    else{
      existing.videos.push(...section.videos);
      if(!existing.narration&&section.narration)existing.narration=section.narration;
    }
  }
  const metadata=[...explanations].map(([anchor,section])=>({anchor,title:section.title}));
  let unmount=()=>{},unmountModal=()=>{},pendingAnchor=null,openAnchor=null,previousFocus=null,restoreFrameFocus=false,disposed=false;
  const sendMetadata=()=>frame.contentWindow?.postMessage({type:'jinke-word-course-explanations',sections:metadata},'*');
  const queryKnowledgeGraph=()=>frame.contentWindow?.postMessage({type:'jinke-word-course-query-graph'},'*');
  const openKnowledgeGraph=()=>frame.contentWindow?.postMessage({type:'jinke-word-course-open-graph'},'*');
  let pendingOffset=0;
  const postJump=anchor=>frame.contentWindow?.postMessage({type:'jinke-word-course-jump',anchor,...(pendingOffset?{offset:pendingOffset}:{})},'*');
  const jump=(id,offset=0)=>{
    const anchor=anchors[id];
    if(typeof anchor!=='string'||!anchor)return;
    pendingAnchor=anchor;pendingOffset=Number.isFinite(offset)&&offset>0&&offset<1?offset:0;
    postJump(anchor);
  };
  const showSection=()=>{
    unmount();
    pauseVideos(host);
    const section=sections[Number(select?.value||0)];
    if(!host||!section)return;
    host.innerHTML=sectionHtml(section,preview);
    unmount=mountSection(host,section,preview);
  };
  const details=root.querySelector('[data-word-extras]');
  const previousFrameInert=frame.inert,previousDetailsInert=details?.inert;
  const closeExplanation=(restoreFocus=true)=>{
    if(!overlay||overlay.hidden)return;
    const anchor=openAnchor;
    unmountModal();unmountModal=()=>{};pauseVideos(modalContent);
    overlay.hidden=true;modalContent.innerHTML='';openAnchor=null;
    wrapper?.classList.remove('is-word-explaining');
    frame.inert=previousFrameInert;if(details)details.inert=previousDetailsInert;
    if(restoreFocus){
      if(details?.open&&!disposed)showSection();
      if(previousFocus?.isConnected)previousFocus.focus?.({preventScroll:true});
      if(restoreFrameFocus)frame.contentWindow?.postMessage({type:'jinke-word-course-explanation-closed',anchor},'*');
    }
    previousFocus=null;restoreFrameFocus=false;
  };
  const openExplanation=(anchor,fromFrame=false)=>{
    const section=explanations.get(anchor);
    if(disposed||!section||!overlay||!modalContent)return;
    // Pause the optional legacy player so only the floating explanation plays.
    unmount();unmount=()=>{};pauseVideos(host);
    if(!overlay.hidden)closeExplanation(false);
    previousFocus=document.activeElement;restoreFrameFocus=fromFrame;
    openAnchor=anchor;modalTitle.textContent=section.title;
    modalContent.innerHTML=sectionHtml(section,preview);
    overlay.hidden=false;wrapper?.classList.add('is-word-explaining');
    frame.inert=true;if(details)details.inert=true;
    unmountModal=mountSection(modalContent,section,preview);
    closeButton?.focus({preventScroll:true});
  };
  const onKey=event=>{
    if(!overlay||overlay.hidden)return;
    if(event.key==='Escape'){
      event.preventDefault();event.stopPropagation();closeExplanation();return;
    }
    if(event.key!=='Tab')return;
    const focusable=[...modal.querySelectorAll('button:not([disabled]),a[href],input:not([disabled]),select:not([disabled]),textarea:not([disabled]),video[controls],[tabindex]:not([tabindex="-1"])')].filter(node=>!node.hidden&&!node.closest('[hidden]')&&node.getClientRects().length);
    const first=focusable[0]||modal,last=focusable.at(-1)||modal;
    if(event.shiftKey&&(document.activeElement===first||!modal.contains(document.activeElement))){event.preventDefault();last.focus();}
    else if(!event.shiftKey&&(document.activeElement===last||!modal.contains(document.activeElement))){event.preventDefault();first.focus();}
  };
  const onMessage=event=>{
    if(event.source!==frame.contentWindow||event.origin!=='null'||event.data?.source!=='jinke-word-course')return;
    if(event.data.type==='ready'){sendMetadata();queryKnowledgeGraph();return;}
    if(event.data.type==='knowledge-graph'){preview.onKnowledgeGraph?.({available:event.data.available===true});return;}
    if(event.data.type==='open-experiment-lab'){preview.onOpenExperimentLab?.({anchor:typeof event.data.anchor==='string'?event.data.anchor:'lab'});return;}
    if(event.data.type==='explain'){openExplanation(event.data.anchor,true);return;}
    if(event.data.type==='practice'){
      const {qid,selected}=event.data;
      if(preview.published && typeof qid==='string' && /^site:(quick|static|form|summary|check|lda|git|target|triage|source|role|measure|fill|factor|shap|judge|outlier|cycle|audit|diagnose|finder):[0-9]{1,3}$/.test(qid)
        && Array.isArray(selected) && selected.length>0 && selected.length<=10 && selected.every(i=>Number.isInteger(i)&&i>=0&&i<10)){
        preview.onPractice?.({qid,selected});
      }
      return;
    }
    if(event.data.type==='reading-window'){
      const {start,end,offset,active,anchor}=event.data;
      const id=blockByAnchor.get(anchor);
      if(id&&[start,end,offset].every(Number.isFinite)&&start>=0&&end<=1&&end>start&&offset>=0&&offset<1){
        preview.onReadingWindow?.({anchor:id,start,end,offset,active:active===true&&!openAnchor});
      }
      return;
    }
    if(event.data.type!=='position')return;
    const id=blockByAnchor.get(event.data.anchor);
    if(id)preview.onPosition?.(id);
  };
  const onLoad=()=>{sendMetadata();queryKnowledgeGraph();if(pendingAnchor)postJump(pendingAnchor);};
  const locate=()=>jump(sections[Number(select?.value||0)]?.id);
  const button=root.querySelector('[data-word-locate]');
  const openButton=root.querySelector('[data-word-open-explanation]');
  const openSelected=()=>openExplanation(anchors[sections[Number(select?.value||0)]?.id]);
  const onClose=()=>closeExplanation();
  const onBackdrop=event=>{if(event.target===overlay)closeExplanation();};
  const onToggle=()=>{if(!details.open){unmount();pauseVideos(host);}else if(overlay?.hidden!==false)showSection();};
  select?.addEventListener('change',showSection);
  button?.addEventListener('click',locate);
  openButton?.addEventListener('click',openSelected);
  closeButton?.addEventListener('click',onClose);
  overlay?.addEventListener('click',onBackdrop);
  details?.addEventListener('toggle',onToggle);
  frame.addEventListener('load',onLoad);
  window.addEventListener('message',onMessage);
  document.addEventListener('keydown',onKey,true);
  sendMetadata();
  queryKnowledgeGraph();
  const cleanup=()=>{disposed=true;closeExplanation(false);unmount();pauseVideos(host);select?.removeEventListener('change',showSection);button?.removeEventListener('click',locate);openButton?.removeEventListener('click',openSelected);closeButton?.removeEventListener('click',onClose);overlay?.removeEventListener('click',onBackdrop);details?.removeEventListener('toggle',onToggle);frame.removeEventListener('load',onLoad);window.removeEventListener('message',onMessage);document.removeEventListener('keydown',onKey,true);};
  cleanup.jump=jump;
  cleanup.openKnowledgeGraph=openKnowledgeGraph;
  return cleanup;
}
