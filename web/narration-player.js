// Shared narration playback core: a 16:9 slide stage driven by sentence audio.
// Scene data is a whitelist (layouts, element kinds, actions); no model-provided
// HTML, JS or selector ever reaches the DOM. Used by the teacher studio, the
// teacher's student-view preview and the published student lesson.
import {createPlaybackMachine} from './playback-state.js';

const narEscape=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const narJson=value=>JSON.stringify(value??null).replace(/</g,'\\u003c').replace(/>/g,'\\u003e').replace(/&/g,'\\u0026');
const LAYOUT_NAMES={question:'问题',statement:'观点',formula:'公式',points:'要点',compare:'对比',steps:'步骤',figure:'看图',chart:'数据',table:'例题',summary:'小结'};

export function narrationDuration(scenes){
  return (scenes||[]).reduce((total,scene)=>total+(scene.sentences||[]).reduce((sum,sentence)=>sum+(Number(sentence.duration_ms)||0),0),0);
}
export function formatClock(ms){
  const total=Math.max(0,Math.round((Number(ms)||0)/1000));
  return `${Math.floor(total/60)}:${String(total%60).padStart(2,'0')}`;
}

// Text with mark targets: every phrase a sentence may mark gets a span now so
// the highlighter only toggles classes later (no HTML rebuilt while playing).
function markedText(value,phrases){
  let html=narEscape(value);
  for(const phrase of [...new Set(phrases)].filter(Boolean).sort((a,b)=>b.length-a.length)){
    const safe=narEscape(phrase);
    if(!safe||!html.includes(safe))continue;
    html=html.split(safe).join(`<span class="nar-mark" data-mark="${narEscape(phrase)}">${safe}</span>`);
  }
  return html;
}

function elementHtml(element,phrases){
  const id=narEscape(element.id),icon=element.icon?`<span class="nar-icon" aria-hidden="true">${narEscape(element.icon)}</span>`:'';
  const text=markedText(element.text||'',phrases),label=markedText(element.label||'',phrases),detail=markedText(element.detail||'',phrases);
  const latex=element.latex?`<span class="nar-latex" data-latex="${narEscape(element.latex)}">${narEscape(element.latex)}</span>`:'';
  switch(element.kind){
    case 'heading':return `<h3 class="nar-el nar-headline" data-el="${id}">${icon}${text||label}</h3>`;
    case 'note':case 'text':return `<p class="nar-el nar-note" data-el="${id}">${icon}${text||label}${detail?` <span class="nar-detail">${detail}</span>`:''}</p>`;
    case 'formula':return `<div class="nar-el nar-formula" data-el="${id}">${label?`<span class="nar-formula-label">${label}</span>`:''}${latex||`<span class="nar-formula-text">${text}</span>`}${latex&&text?`<span class="nar-formula-note">${text}</span>`:''}</div>`;
    case 'token':return `<div class="nar-el nar-token" data-el="${id}">${latex?latex:`<strong>${label||text}</strong>`}${latex||label?`<span>${latex?label||text:text}</span>`:''}</div>`;
    case 'card':return `<article class="nar-el nar-card" data-el="${id}">${icon}${label?`<h4>${label}</h4>`:''}${text?`<p>${text}</p>`:''}${detail?`<p class="nar-detail">${detail}</p>`:''}</article>`;
    case 'step':return `<li class="nar-el nar-step" data-el="${id}">${label?`<strong>${label}</strong>`:''}<span>${text||detail}</span></li>`;
    case 'row':return `<tr class="nar-el nar-row" data-el="${id}"><th>${label}</th><td>${text||detail}</td></tr>`;
    case 'value':{
      // A value without a number is just a label: show it as a chip, never as "0".
      if(!Number.isFinite(element.from_value)&&!Number.isFinite(element.value))return `<span class="nar-el nar-chip" data-el="${id}">${icon}${label||text}</span>`;
      const from=Number.isFinite(element.from_value)?element.from_value:element.value;
      return `<div class="nar-el nar-stat" data-el="${id}" data-from="${from}" data-unit="${narEscape(element.unit||'')}"><strong data-value>${from}${narEscape(element.unit||'')}</strong>${label?`<span>${label}</span>`:''}</div>`;
    }
    case 'bar':return '';
    case 'image':return `<figure class="nar-el nar-image" data-el="${id}"><div class="nar-image-frame"><img data-asset="${narEscape(element.asset_path||'')}" alt="${narEscape(element.label||'教材原图')}"><span class="nar-hotspot" data-hotspot hidden></span></div>${label?`<figcaption>${label}</figcaption>`:''}</figure>`;
    default:return `<p class="nar-el nar-note" data-el="${id}">${text||label}</p>`;
  }
}

// Bar chart as HTML (not a stretched SVG) so labels keep their shape. Values
// map into 10–90% of the plot; negative bars hang below the zero line.
function chartHtml(bars){
  if(bars.length<2)return '';
  const values=bars.map(bar=>Number(bar.value)||0),high=Math.max(0,...values),low=Math.min(0,...values),span=high-low||1;
  const y=value=>10+(high-value)/span*80,zero=y(0);
  const columns=bars.map((bar,index)=>{
    const value=values[index],top=Math.min(y(value),zero),height=Math.max(.8,Math.abs(y(value)-zero));
    const shown=`${Number.isInteger(value)?value:Number(value.toFixed(3))}${narEscape(bar.unit||'')}`;
    return `<div class="nar-col"><div class="nar-el nar-bar" data-el="${narEscape(bar.id)}" style="top:${top}%;height:${height}%"><span class="nar-bar-value ${value<0?'below':''}">${shown}</span></div></div>`;
  }).join('');
  const labels=bars.map(bar=>`<span>${narEscape(bar.label||'')}</span>`).join('');
  return `<div class="nar-chart"><div class="nar-chart-plot"><span class="nar-chart-zero" style="top:${zero}%"></span>${columns}</div><div class="nar-chart-labels">${labels}</div></div>`;
}

function sceneBody(scene){
  const elements=scene.elements||[];
  const phrases=new Map();
  for(const sentence of scene.sentences||[])for(const action of sentence.actions||[])
    if(action.type==='mark'&&action.element_id&&action.text){if(!phrases.has(action.element_id))phrases.set(action.element_id,[]);phrases.get(action.element_id).push(action.text);}
  const html=kinds=>elements.filter(element=>kinds.includes(element.kind)).map(element=>elementHtml(element,phrases.get(element.id)||[])).join('');
  const headline=html(['heading']),notes=html(['note','text']),cards=html(['card']),formulas=html(['formula']),tokens=html(['token']);
  const stats=html(['value']),steps=html(['step']),rows=html(['row']),images=html(['image']),chart=chartHtml(elements.filter(element=>element.kind==='bar'));
  const region=(name,content,tag='div')=>content?`<${tag} class="nar-r nar-r-${name}">${content}</${tag}>`:'';
  const side=region('headline',headline)+region('stats',stats)+region('cards',cards)+region('notes',notes);
  switch(scene.layout){
    case 'figure':return `<div class="nar-split">${region('figure',images)}<div class="nar-split-side">${side}${region('tokens',tokens)}</div></div>`;
    case 'chart':return `<div class="nar-split nar-split-chart">${region('chart',chart)}<div class="nar-split-side">${side}${region('tokens',tokens)}</div></div>`;
    case 'formula':return region('headline',headline)+region('formula',formulas)+region('tokens',tokens)+region('stats',stats)+region('cards',cards)+region('notes',notes);
    case 'steps':return region('headline',headline)+region('steps',steps,'ol')+region('cards',cards)+region('notes',notes);
    case 'table':return region('headline',headline)+region('stats',stats)+(rows?`<table class="nar-r nar-r-table"><tbody>${rows}</tbody></table>`:'')+region('notes',notes)+region('cards',cards);
    default:return region('headline',headline)+region('formula',formulas)+region('stats',stats)+region('cards',cards)+region('steps',steps,'ol')+region('tokens',tokens)+region('figure',images)+region('notes',notes)+(chart?region('chart',chart):'');
  }
}

function pauseHtml(pause,index){
  const options=(pause.options||[]).map((option,oi)=>`<label class="nar-option"><input type="radio" name="nar-pause-${index}" data-pause-option="${oi}"><span>${narEscape(option)}</span></label>`).join('');
  return `<div class="nar-pause" data-pause hidden><div class="nar-pause-card"><span class="nar-pause-kicker">停一下 · 想一想</span><p class="nar-pause-question">${narEscape(pause.question||'')}</p><div class="nar-pause-options">${options}</div><p class="nar-pause-feedback" data-pause-feedback role="status"></p><div class="nar-pause-actions"><button type="button" class="nar-btn nar-btn-primary" data-pause-check>提交答案</button><button type="button" class="nar-btn" data-pause-continue>继续讲解 ›</button></div><script type="application/json" data-pause-key>${narJson({answer_index:pause.answer_index,explanation:pause.explanation||''})}</script></div></div>`;
}

function sceneHtml(scene,index){
  return `<section class="nar-slide" data-scene="${narEscape(scene.id)}" data-layout="${narEscape(scene.layout||'points')}" data-index="${index}"${index?' hidden':''}>
    <header class="nar-slide-head"><span>${String(index+1).padStart(2,'0')} · ${narEscape(LAYOUT_NAMES[scene.layout]||'讲解')}</span><h2>${narEscape(scene.title||'')}</h2></header>
    <div class="nar-slide-body">${sceneBody(scene)}</div>${scene.pause?pauseHtml(scene.pause,index):''}</section>`;
}

export function renderNarrationPlayer({narration,audioBase=''}){
  const scenes=narration?.scenes||[];
  if(!scenes.length)return '';
  const total=narrationDuration(scenes)||1;
  const chapters=scenes.map((scene,index)=>`<button type="button" class="nar-chapter" data-nar-jump="${index}" style="flex:${Math.max(1,narrationDuration([scene]))}" title="${narEscape(`${index+1}. ${scene.title||''}`)}"><span data-chapter-fill></span></button>`).join('');
  const transcript=scenes.map((scene,index)=>`<li><button type="button" data-nar-jump="${index}"><strong>${String(index+1).padStart(2,'0')} ${narEscape(scene.title||'')}</strong><span>${formatClock(narrationDuration([scene]))}</span></button><p>${(scene.sentences||[]).map(sentence=>narEscape(sentence.caption||'')).join(' ')}</p></li>`).join('');
  return `<div class="narration-player" data-narration-player data-audio-base="${narEscape(audioBase)}">
  <div class="nar-stage" data-nar-stage>
    ${scenes.map(sceneHtml).join('')}
    <div class="nar-subtitle" data-nar-subtitle hidden><span data-nar-caption></span></div>
    <button type="button" class="nar-big-play" data-nar-big-play aria-label="开始播放讲解">▶</button>
    <span class="nar-brand">贝叶斯 · 智慧讲解</span>
  </div>
  <div class="nar-chapters" role="group" aria-label="场景进度">${chapters}</div>
  <div class="nar-controls">
    <button type="button" class="nar-play" data-nar-toggle aria-label="播放">▶</button>
    <span class="nar-time" data-nar-time>0:00 / ${formatClock(total)}</span>
    <span class="nar-now" data-nar-now>${narEscape(scenes[0].title||'')}</span>
    <input type="range" class="nar-seek" data-nar-seek min="0" max="${total}" value="0" step="100" aria-label="播放进度">
    <select class="nar-rate" data-nar-rate aria-label="播放倍速"><option value="0.75">0.75×</option><option value="1" selected>1.0×</option><option value="1.25">1.25×</option><option value="1.5">1.5×</option></select>
    <button type="button" class="nar-icon-btn" data-nar-cc aria-pressed="true" title="字幕">字幕</button>
    <button type="button" class="nar-icon-btn" data-nar-fullscreen title="全屏">⤢</button>
  </div>
  <p class="nar-error" data-nar-error role="alert" hidden></p>
  <details class="nar-transcript"><summary>讲解目录与文字稿（${scenes.length} 个场景 · ${formatClock(total)}）</summary><ol>${transcript}</ol></details>
</div>`;
}

export function mountNarrationPlayer(root,options={}){
  const box=root.querySelector('[data-narration-player]');
  if(!box)return ()=>{};
  const scenes=options.scenes||[];
  const audioBase=options.audioBase??box.dataset.audioBase??'';
  const audioQuery=options.audioQuery||'';
  const mediaBase=options.mediaBase||'';
  const stage=box.querySelector('[data-nar-stage]');
  const subtitle=box.querySelector('[data-nar-subtitle]');
  const caption=box.querySelector('[data-nar-caption]');
  const errorLine=box.querySelector('[data-nar-error]');
  const toggle=box.querySelector('[data-nar-toggle]');
  const bigPlay=box.querySelector('[data-nar-big-play]');
  const timeLabel=box.querySelector('[data-nar-time]');
  const nowLabel=box.querySelector('[data-nar-now]');
  const seek=box.querySelector('[data-nar-seek]');
  const rate=box.querySelector('[data-nar-rate]');
  const slides=[...box.querySelectorAll('.nar-slide')];
  const chapters=[...box.querySelectorAll('.nar-chapter')];
  if(!scenes.length||!slides.length)return ()=>{};

  // Formulas: KaTeX when the page loaded it (trust stays off: no \href/\html*).
  if(window.katex)box.querySelectorAll('.nar-latex[data-latex]').forEach(node=>{
    try{window.katex.render(node.dataset.latex,node,{throwOnError:false,displayMode:false,output:'html'});}catch{}
  });
  // Textbook images come from the same authorised media route as the lesson.
  box.querySelectorAll('img[data-asset]').forEach(img=>{
    if(!img.dataset.asset)return;
    img.src=`${mediaBase}${img.dataset.asset.split('/').map(encodeURIComponent).join('/')}${options.mediaQuery||''}`;
  });

  // Flatten sentences: each slot knows its scene and cumulative start time.
  const flat=[];
  let cumulative=0;
  scenes.forEach((scene,sceneIndex)=>{
    let sceneOffset=0;
    (scene.sentences||[]).forEach((sentence,sentenceIndex)=>{
      const duration=Math.max(1,Number(sentence.duration_ms)||0);
      flat.push({sceneIndex,sentenceIndex,sentence,start:cumulative,duration,sceneOffset,hash:sentence.audio_hash});
      cumulative+=duration;sceneOffset+=duration;
    });
  });
  if(!flat.length)return ()=>{};
  const total=cumulative;
  const sceneStart=sceneIndex=>flat.find(slot=>slot.sceneIndex===sceneIndex)?.start??0;
  const sceneLength=sceneIndex=>narrationDuration([scenes[sceneIndex]]);
  let index=0,playing=false,rateValue=1,current=null,disposed=false,frame=0,shownChars=-1,firedMarks=new Set();
  // 对外暴露播放状态机：页面可监听 narration:state 做联动（进度环、目录高亮等）
  const playback=createPlaybackMachine({total:flat.length});
  playback.subscribe(detail=>{
    box.dataset.playback=detail.state;
    box.dispatchEvent(new CustomEvent('narration:state',{detail:{...detail,sceneIndex:flat[detail.index]?.sceneIndex??0},bubbles:true}));
  });
  playback.send('LOAD',{total:flat.length,index:0});
  const quizDone=new Set(),audios=new Map();
  const cssEscape=value=>String(value).replace(/["\\]/g,'\\$&');
  const round=value=>Number.isInteger(value)?value:Number(value.toFixed(2));
  const fail=message=>{errorLine.hidden=false;errorLine.textContent=message;stop();};

  const audioOf=slot=>{
    if(!slot.hash)return null;
    if(!audios.has(slot.hash)){
      const audio=new Audio(`${audioBase}${slot.hash}${audioQuery}`);
      audio.preload='auto';
      audio.addEventListener('ended',()=>{if(!disposed&&current===audio)advance();});
      audio.addEventListener('error',()=>{if(!disposed&&current===audio)fail('这一句的音频无法播放，请检查网络后重试。');});
      audios.set(slot.hash,audio);
    }
    return audios.get(slot.hash);
  };

  // Shrink a slide's type scale until its content fits the 16:9 frame, so long
  // generated text is never clipped (the previous fixed layout cut text off).
  const fit=slide=>{
    if(!slide||slide.hidden)return;
    const body=slide.querySelector('.nar-slide-body');
    let scale=1;
    slide.style.setProperty('--fit','1');
    while(scale>.55&&(slide.scrollHeight>slide.clientHeight+1||body.scrollWidth>body.clientWidth+1)){
      scale-=.05;slide.style.setProperty('--fit',scale.toFixed(2));
    }
  };
  const observer=typeof ResizeObserver==='function'?new ResizeObserver(()=>fit(slides[flat[index]?.sceneIndex])):null;
  observer?.observe(stage);
  box.querySelectorAll('img[data-asset]').forEach(img=>img.addEventListener('load',()=>fit(img.closest('.nar-slide')),{once:true}));

  const applyAction=(slide,action)=>{
    const target=action.element_id?slide.querySelector(`[data-el="${cssEscape(action.element_id)}"]`):null;
    if(!target)return;
    if(action.type==='show'||action.type==='reveal')target.classList.add('is-in');
    else if(action.type==='highlight')target.classList.add('is-on');
    else if(action.type==='spotlight'){slide.classList.add('has-spotlight');target.classList.add('is-spot');}
    else if(action.type==='mark'){
      target.classList.add('is-in');
      target.querySelectorAll(`[data-mark="${cssEscape(action.text||'')}"]`).forEach(node=>node.classList.add('is-marked'));
    }else if(action.type==='set_value'){
      const valueNode=target.querySelector('[data-value]'),unit=target.dataset.unit||'';
      if(valueNode&&Number.isFinite(Number(action.to_value)))valueNode.textContent=`${round(Number(action.to_value))}${unit}`;
    }else if(action.type==='compare'){
      target.classList.add('is-compare');
      const second=action.second_element_id?slide.querySelector(`[data-el="${cssEscape(action.second_element_id)}"]`):null;
      second?.classList.add('is-compare');
      slide.classList.add('has-compare');
    }else if(action.type==='callout'){
      target.classList.add('is-callout');
      target.dataset.callout=action.text||'';
    }else if(action.type==='zoom'){target.classList.add('is-zoom');slide.classList.add('has-zoom');}
    else if(action.type==='underline'){target.classList.add('is-underline');}
    else if(action.type==='laser'){slide.classList.add('has-laser');target.classList.add('is-laser');}
    else if(action.type==='box'||action.type==='arrow'){
      const spot=target.querySelector('[data-hotspot]');
      if(spot){
        spot.hidden=false;
        spot.style.left=`${(action.x||0)*100}%`;spot.style.top=`${(action.y||0)*100}%`;
        spot.style.width=`${Math.max(.04,action.width||.2)*100}%`;spot.style.height=`${Math.max(.04,action.height||.2)*100}%`;
        spot.classList.toggle('nar-arrow',action.type==='arrow');
      }
    }
  };
  // Elements a reveal/show/mark brings in start hidden; everything else is fully visible.
  slides.forEach((slide,sceneIndex)=>{
    for(const sentence of scenes[sceneIndex]?.sentences||[])for(const action of sentence.actions||[])
      if((action.type==='reveal'||action.type==='show')&&action.element_id)slide.querySelector(`[data-el="${cssEscape(action.element_id)}"]`)?.classList.add('is-pending');
  });
  const timedAt=action=>action.type==='mark'&&Number.isFinite(action.at_ms)?action.at_ms:0;

  // Rebuild a slide from its first sentence up to (slot, offset). Seeking and
  // replaying therefore always show the same picture as playing forward.
  const paintScene=(slot,offset)=>{
    const slide=slides[slot.sceneIndex];
    slide.classList.remove('has-spotlight','has-zoom','has-laser','has-compare');
    slide.querySelectorAll('[data-el]').forEach(element=>element.classList.remove('is-in','is-on','is-spot','is-zoom','is-underline','is-laser','is-compare','is-callout'));
    slide.querySelectorAll('.nar-mark').forEach(node=>node.classList.remove('is-marked'));
    slide.querySelectorAll('[data-hotspot]').forEach(spot=>{spot.hidden=true;});
    slide.querySelectorAll('[data-value]').forEach(node=>{const parent=node.closest('[data-el]');node.textContent=`${parent?.dataset.from??''}${parent?.dataset.unit||''}`;});
    const sentences=scenes[slot.sceneIndex]?.sentences||[];
    firedMarks=new Set();
    for(let i=0;i<=slot.sentenceIndex&&i<sentences.length;i++){
      (sentences[i].actions||[]).forEach((action,actionIndex)=>{
        if(i<slot.sentenceIndex||timedAt(action)<=offset){applyAction(slide,action);if(i===slot.sentenceIndex)firedMarks.add(actionIndex);}
      });
    }
  };

  // Karaoke subtitle: characters light up following the voice. Word timestamps
  // give exact keyframes; older audio without them falls back to even pacing.
  const setCaption=sentence=>{
    caption.innerHTML=Array.from(sentence.caption||'').map(ch=>`<span>${narEscape(ch)}</span>`).join('');
    shownChars=-1;
  };
  const spokenFraction=(sentence,ms,duration)=>{
    const frames=Array.isArray(sentence.timing)?sentence.timing:[];
    if(frames.length<2)return Math.min(1,Math.max(0,ms/duration));
    if(ms<=frames[0][0])return frames[0][1]*(frames[0][0]?ms/frames[0][0]:1);
    for(let i=1;i<frames.length;i++)if(ms<=frames[i][0]){
      const [t0,f0]=frames[i-1],[t1,f1]=frames[i];
      return f0+(f1-f0)*(t1>t0?(ms-t0)/(t1-t0):1);
    }
    return 1;
  };
  const paintCaption=(slot,ms)=>{
    const chars=caption.children,count=Math.round(spokenFraction(slot.sentence,ms,slot.duration)*chars.length);
    if(count===shownChars)return;
    for(let i=0;i<chars.length;i++)chars[i].classList.toggle('is-said',i<count);
    shownChars=count;
  };

  const showScene=sceneIndex=>{
    slides.forEach((slide,i)=>{slide.hidden=i!==sceneIndex;});
    nowLabel.textContent=scenes[sceneIndex]?.title||'';
    fit(slides[sceneIndex]);
  };
  const paintProgress=elapsed=>{
    timeLabel.textContent=`${formatClock(elapsed)} / ${formatClock(total)}`;
    seek.value=String(elapsed);
    chapters.forEach((chapter,i)=>{
      const start=sceneStart(i),length=sceneLength(i)||1;
      chapter.querySelector('[data-chapter-fill]').style.width=`${Math.max(0,Math.min(1,(elapsed-start)/length))*100}%`;
      chapter.classList.toggle('is-current',elapsed>=start&&elapsed<start+length);
    });
  };
  const paint=(slotIndex,offset=0)=>{
    const slot=flat[slotIndex];
    if(!slot)return;
    const sceneChanged=flat[index]?.sceneIndex!==slot.sceneIndex||!slides[slot.sceneIndex].dataset.shown;
    index=slotIndex;
    if(sceneChanged){showScene(slot.sceneIndex);slides[slot.sceneIndex].dataset.shown='1';}
    paintScene(slot,offset);
    setCaption(slot.sentence);
    paintCaption(slot,offset);
    paintProgress(slot.start+offset);
  };

  const tick=()=>{
    frame=0;
    if(!playing||!current)return;
    const slot=flat[index],ms=current.currentTime*1000;
    paintCaption(slot,ms);
    paintProgress(slot.start+Math.min(ms,slot.duration));
    (slot.sentence.actions||[]).forEach((action,actionIndex)=>{
      if(!firedMarks.has(actionIndex)&&timedAt(action)<=ms){firedMarks.add(actionIndex);applyAction(slides[slot.sceneIndex],action);}
    });
    frame=requestAnimationFrame(tick);
  };
  const setPlaying=value=>{
    playing=value;
    playback.send(value?'PLAY':'PAUSE');
    toggle.textContent=value?'❚❚':'▶';toggle.setAttribute('aria-label',value?'暂停':'播放');
    box.classList.toggle('is-playing',value);
    if(value&&!frame)frame=requestAnimationFrame(tick);
  };
  const stop=()=>{setPlaying(false);current?.pause();cancelAnimationFrame(frame);frame=0;};
  const playSlot=async()=>{
    const slot=flat[index];
    if(!slot){stop();return;}
    errorLine.hidden=true;bigPlay.hidden=true;subtitle.hidden=box.dataset.cc==='off';
    if(!slot.hash){advance();return;}
    const audio=audioOf(slot);
    audios.forEach(other=>{if(other!==audio)other.pause();});
    current=audio;
    audio.playbackRate=rateValue;
    try{await audio.play();setPlaying(true);}
    catch{/* blocked autoplay or a seek interrupted play(); the next click resumes */}
  };
  const atSceneEnd=slot=>slot.sentenceIndex===((scenes[slot.sceneIndex].sentences||[]).length-1);
  const openQuiz=sceneIndex=>{
    const panel=slides[sceneIndex]?.querySelector('[data-pause]');
    if(!panel)return false;
    stop();
    panel.hidden=false;subtitle.hidden=true;
    panel.querySelector('[data-pause-feedback]').textContent='';
    quizDone.add(sceneIndex);
    return true;
  };
  const closeQuiz=()=>slides.forEach(slide=>{const panel=slide.querySelector('[data-pause]');if(panel)panel.hidden=true;});
  const advance=()=>{
    const slot=flat[index];
    if(slot&&scenes[slot.sceneIndex]?.pause&&!quizDone.has(slot.sceneIndex)&&atSceneEnd(slot)&&openQuiz(slot.sceneIndex))return;
    if(index+1<flat.length){const wasPlaying=playing;paint(index+1);playback.send('SEEK',{index:index+1});if(wasPlaying||playing)playSlot();}
    else{stop();playback.send('END');paintProgress(total);bigPlay.hidden=false;bigPlay.textContent='↺';bigPlay.setAttribute('aria-label','重新播放');}
  };
  const seekTo=milliseconds=>{
    const target=Math.max(0,Math.min(total-1,milliseconds));
    let low=0,high=flat.length-1,chosen=0;
    while(low<=high){const mid=(low+high)>>1;if(flat[mid].start<=target){chosen=mid;low=mid+1;}else high=mid-1;}
    const wasPlaying=playing;
    current?.pause();
    closeQuiz();
    const slot=flat[chosen],offset=target-slot.start;
    paint(chosen,offset);
    playback.send('SEEK',{index:chosen});
    const audio=audioOf(slot);
    current=audio;
    if(audio){try{audio.currentTime=offset/1000;}catch{}}
    if(wasPlaying)playSlot();
  };
  const restart=()=>{quizDone.clear();bigPlay.textContent='▶';seekTo(0);playSlot();};

  toggle.addEventListener('click',()=>{if(playing)stop();else if(index===flat.length-1&&!bigPlay.hidden&&bigPlay.textContent==='↺')restart();else playSlot();});
  bigPlay.addEventListener('click',()=>{if(bigPlay.textContent==='↺')restart();else playSlot();});
  seek.addEventListener('input',()=>seekTo(Number(seek.value)));
  rate.addEventListener('change',()=>{rateValue=Number(rate.value)||1;if(current)current.playbackRate=rateValue;});
  box.querySelectorAll('[data-nar-jump]').forEach(button=>button.addEventListener('click',()=>{seekTo(sceneStart(Number(button.dataset.narJump)));}));
  box.querySelector('[data-nar-cc]')?.addEventListener('click',event=>{
    const off=box.dataset.cc!=='off';box.dataset.cc=off?'off':'on';
    event.currentTarget.setAttribute('aria-pressed',String(!off));subtitle.hidden=off||bigPlay.hidden===false&&!playing;
  });
  box.querySelector('[data-nar-fullscreen]')?.addEventListener('click',()=>{
    if(document.fullscreenElement)document.exitFullscreen?.();else stage.requestFullscreen?.().catch(()=>{});
  });
  stage.addEventListener('keydown',event=>{if(event.key===' '){event.preventDefault();toggle.click();}});
  slides.forEach(slide=>{
    const panel=slide.querySelector('[data-pause]');
    if(!panel)return;
    let key={answer_index:0,explanation:''};
    try{key=JSON.parse(slide.querySelector('[data-pause-key]')?.textContent||'{}');}catch{}
    panel.querySelector('[data-pause-check]')?.addEventListener('click',()=>{
      const picked=[...panel.querySelectorAll('[data-pause-option]')].find(input=>input.checked);
      const feedback=panel.querySelector('[data-pause-feedback]');
      if(!picked){feedback.textContent='请先选择一个答案。';return;}
      const correct=Number(picked.dataset.pauseOption)===Number(key.answer_index||0);
      panel.querySelectorAll('.nar-option').forEach((option,i)=>{option.classList.toggle('is-right',i===Number(key.answer_index||0));option.classList.toggle('is-wrong',!correct&&option.contains(picked));});
      feedback.textContent=`${correct?'✅ 回答正确。':'再想一想：'}${key.explanation||''}`;
      feedback.classList.toggle('ok',correct);feedback.classList.toggle('bad',!correct);
    });
    panel.querySelector('[data-pause-continue]')?.addEventListener('click',()=>{
      closeQuiz();
      if(index+1<flat.length){paint(index+1);playSlot();}
    });
  });
  paint(0);
  return ()=>{disposed=true;stop();playback.send('RESET');observer?.disconnect();audios.forEach(audio=>{audio.pause();audio.src='';});audios.clear();};
}
