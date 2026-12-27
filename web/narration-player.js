// Shared narration playback core: a 16:9 slide stage driven by sentence audio.
// Scene data is a whitelist (layouts, element kinds, actions); no model-provided
// HTML, JS or selector ever reaches the DOM. Used by the teacher studio, the
// teacher's student-view preview and the published student lesson.
import {createPlaybackMachine} from './playback-state.js';

const narEscape=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const narJson=value=>JSON.stringify(value??null).replace(/</g,'\\u003c').replace(/>/g,'\\u003e').replace(/&/g,'\\u0026');
const LAYOUT_NAMES={question:'问题',statement:'观点',formula:'公式',points:'要点',compare:'对比',steps:'步骤',figure:'看图',chart:'数据',table:'例题',summary:'小结'};

// Self-contained vector icon registry for all 28 narration icons so rendered
// slides & MP4 videos never depend on OS emoji fonts (which Linux servers lack).
const NAR_SVG_ICONS={
  '📈':['emerald','<path d="M3 19h18" stroke="currentColor" stroke-width="2" stroke-linecap="round"/><path d="M5 15l4.5-4.5 3.5 3 6-6.5" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"/><path d="M15 7h4v4" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"/>'],
  '📉':['coral','<path d="M3 19h18" stroke="currentColor" stroke-width="2" stroke-linecap="round"/><path d="M5 8l4.5 4.5 3.5-3 6 6.5" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"/><path d="M15 16h4v-4" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"/>'],
  '📊':['sky','<path d="M3 19h18" stroke="currentColor" stroke-width="2" stroke-linecap="round"/><rect x="5" y="11" width="3.5" height="8" rx="1" fill="currentColor" opacity=".28" stroke="currentColor" stroke-width="1.8"/><rect x="10.25" y="6" width="3.5" height="13" rx="1" fill="currentColor" opacity=".28" stroke="currentColor" stroke-width="1.8"/><rect x="15.5" y="9" width="3.5" height="10" rx="1" fill="currentColor" opacity=".28" stroke="currentColor" stroke-width="1.8"/>'],
  '🔍':['sky','<circle cx="10.5" cy="10.5" r="6" fill="currentColor" opacity=".14" stroke="currentColor" stroke-width="2"/><path d="M15.2 15.2L20 20" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"/>'],
  '💡':['amber','<path d="M9 18h6M10 21h4" stroke="currentColor" stroke-width="2" stroke-linecap="round"/><path d="M12 3a6 6 0 0 0-3.6 10.8c.7.6 1.1 1.3 1.1 2.2h5c0-.9.4-1.6 1.1-2.2A6 6 0 0 0 12 3Z" fill="currentColor" opacity=".16" stroke="currentColor" stroke-width="2" stroke-linejoin="round"/>'],
  '⚠':['amber','<path d="M12 3.5L21 19.5H3L12 3.5Z" fill="currentColor" opacity=".16" stroke="currentColor" stroke-width="2" stroke-linejoin="round"/><path d="M12 9.5v4.5" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"/><circle cx="12" cy="16.8" r="1.15" fill="currentColor"/>'],
  '✅':['emerald','<circle cx="12" cy="12" r="8.5" fill="currentColor" opacity=".15" stroke="currentColor" stroke-width="2"/><path d="M8.4 12.2l2.4 2.5 5-5.3" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>'],
  '❌':['coral','<circle cx="12" cy="12" r="8.5" fill="currentColor" opacity=".15" stroke="currentColor" stroke-width="2"/><path d="M9 9l6 6M15 9l-6 6" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"/>'],
  '🧮':['indigo','<rect x="5" y="3.5" width="14" height="17" rx="2.5" fill="currentColor" opacity=".12" stroke="currentColor" stroke-width="2"/><rect x="8" y="6.5" width="8" height="3.2" rx=".8" fill="currentColor" opacity=".28"/><circle cx="8.8" cy="13.2" r="1" fill="currentColor"/><circle cx="12" cy="13.2" r="1" fill="currentColor"/><circle cx="15.2" cy="13.2" r="1" fill="currentColor"/><circle cx="8.8" cy="16.6" r="1" fill="currentColor"/><circle cx="12" cy="16.6" r="1" fill="currentColor"/><circle cx="15.2" cy="16.6" r="1" fill="currentColor"/>'],
  '📐':['indigo','<path d="M4.5 19.5V4.5l15 15h-15Z" fill="currentColor" opacity=".15" stroke="currentColor" stroke-width="2" stroke-linejoin="round"/><path d="M8.5 15.5v-4.2l4.2 4.2H8.5Z" fill="#fff" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round"/>'],
  '🎯':['coral','<circle cx="12" cy="12" r="8.5" fill="currentColor" opacity=".1" stroke="currentColor" stroke-width="1.9"/><circle cx="12" cy="12" r="4.8" stroke="currentColor" stroke-width="1.9"/><circle cx="12" cy="12" r="1.8" fill="currentColor"/>'],
  '🔁':['mint','<path d="M17 4.5l3 3-3 3" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/><path d="M4 11.5V10a2.5 2.5 0 0 1 2.5-2.5H20" stroke="currentColor" stroke-width="2" stroke-linecap="round"/><path d="M7 19.5l-3-3 3-3" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/><path d="M20 12.5V14a2.5 2.5 0 0 1-2.5 2.5H4" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>'],
  '⏱':['sky','<path d="M9.5 3h5M12 3v2.5" stroke="currentColor" stroke-width="2" stroke-linecap="round"/><circle cx="12" cy="13.5" r="7" fill="currentColor" opacity=".14" stroke="currentColor" stroke-width="2"/><path d="M12 13.5l3-2.5M12 13.5V9.8" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>'],
  '📦':['amber','<path d="M12 3.5L20 7.8v8.4L12 20.5 4 16.2V7.8L12 3.5Z" fill="currentColor" opacity=".14" stroke="currentColor" stroke-width="2" stroke-linejoin="round"/><path d="M4 7.8L12 12l8-4.2M12 12v8.5" stroke="currentColor" stroke-width="1.9" stroke-linejoin="round"/>'],
  '🛒':['mint','<path d="M3.5 5h2.3l2.1 9.5h9.8l2-6.8H7.2" fill="currentColor" opacity=".14" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/><circle cx="9.5" cy="18.2" r="1.4" fill="currentColor"/><circle cx="16.5" cy="18.2" r="1.4" fill="currentColor"/>'],
  '🏪':['amber','<path d="M4 9.5l1.3-5h13.4l1.3 5a2.3 2.3 0 0 1-4.2 1.2 2.3 2.3 0 0 1-3.8 0 2.3 2.3 0 0 1-3.8 0A2.3 2.3 0 0 1 4 9.5Z" fill="currentColor" opacity=".16" stroke="currentColor" stroke-width="1.9" stroke-linejoin="round"/><path d="M5.5 11.5v8h13v-8M10 19.5v-5h4v5" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"/>'],
  '💰':['amber','<circle cx="12" cy="12" r="8.5" fill="currentColor" opacity=".16" stroke="currentColor" stroke-width="2"/><path d="M9 7.8L12 11.4l3-3.6M8.8 12.2h6.4M8.8 14.8h6.4M12 11.4v5.8" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"/>'],
  '🧪':['indigo','<path d="M9.5 4h5M10.5 4v5.2L5.8 17.5A2 2 0 0 0 7.5 20.5h9a2 2 0 0 0 1.7-3l-4.7-8.3V4" fill="currentColor" opacity=".14" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/><path d="M8.2 15h7.6" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/>'],
  '📚':['mint','<path d="M4.5 6.5A2.5 2.5 0 0 1 7 4h12.5v15H7a2.5 2.5 0 0 0-2.5 2.5V6.5Z" fill="currentColor" opacity=".14" stroke="currentColor" stroke-width="2" stroke-linejoin="round"/><path d="M7 16.5h12.5M9 8.2h7M9 11.5h5" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/>'],
  '🧠':['indigo','<path d="M9.5 5a3 3 0 0 0-3 3 2.8 2.8 0 0 0-1.8 4.8A3 3 0 0 0 7 18h2.5a2.5 2.5 0 0 0 2.5-2.5V7.5A2.5 2.5 0 0 0 9.5 5Z" fill="currentColor" opacity=".14" stroke="currentColor" stroke-width="1.9" stroke-linejoin="round"/><path d="M14.5 5a3 3 0 0 1 3 3 2.8 2.8 0 0 1 1.8 4.8A3 3 0 0 1 17 18h-2.5a2.5 2.5 0 0 1-2.5-2.5V7.5A2.5 2.5 0 0 1 14.5 5Z" fill="currentColor" opacity=".14" stroke="currentColor" stroke-width="1.9" stroke-linejoin="round"/>'],
  '❓':['mint','<circle cx="12" cy="12" r="8.5" fill="currentColor" opacity=".14" stroke="currentColor" stroke-width="2"/><path d="M9.6 9.4a2.5 2.5 0 0 1 4.8.8c0 1.6-2.4 2-2.4 3.4" stroke="currentColor" stroke-width="2.1" stroke-linecap="round"/><circle cx="12" cy="16.8" r="1.15" fill="currentColor"/>'],
  '🔗':['sky','<path d="M10.5 13.5l3-3M9 15l-1.8 1.8a3.2 3.2 0 1 1-4.5-4.5L4.5 10.5M15 9l1.8-1.8a3.2 3.2 0 1 1 4.5 4.5L19.5 13.5" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>'],
  '🌊':['sky','<path d="M3 10c2-2 4-2 6 0s4 2 6 0 4-2 6 0M3 15.2c2-2 4-2 6 0s4 2 6 0 4-2 6 0" stroke="currentColor" stroke-width="2.1" stroke-linecap="round"/>'],
  '🎲':['indigo','<rect x="4.5" y="4.5" width="15" height="15" rx="3" fill="currentColor" opacity=".14" stroke="currentColor" stroke-width="2"/><circle cx="9" cy="9" r="1.15" fill="currentColor"/><circle cx="15" cy="9" r="1.15" fill="currentColor"/><circle cx="12" cy="12" r="1.15" fill="currentColor"/><circle cx="9" cy="15" r="1.15" fill="currentColor"/><circle cx="15" cy="15" r="1.15" fill="currentColor"/>'],
  '🧩':['mint','<path d="M9.5 4.5a2 2 0 1 1 4 0h3a1.5 1.5 0 0 1 1.5 1.5v3a2 2 0 1 1 0 4v3a1.5 1.5 0 0 1-1.5 1.5h-3a2 2 0 1 0-4 0h-3A1.5 1.5 0 0 1 5 16v-3a2 2 0 1 0 0-4V6a1.5 1.5 0 0 1 1.5-1.5h3Z" fill="currentColor" opacity=".14" stroke="currentColor" stroke-width="1.9" stroke-linejoin="round"/>'],
  '📏':['sky','<rect x="3" y="8" width="18" height="8" rx="1.6" fill="currentColor" opacity=".14" stroke="currentColor" stroke-width="2"/><path d="M7 8v3.2M10.5 8v2.2M14 8v3.2M17.5 8v2.2" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/>'],
  '🗂':['amber','<path d="M3.5 7.5A2 2 0 0 1 5.5 5.5h4.2l1.8 2h7a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2v-10Z" fill="currentColor" opacity=".14" stroke="currentColor" stroke-width="2" stroke-linejoin="round"/><path d="M7.5 12h9M7.5 15.2h6" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/>'],
  '👩‍🏫':['emerald','<rect x="3.5" y="4.5" width="17" height="11" rx="2" fill="currentColor" opacity=".14" stroke="currentColor" stroke-width="2"/><path d="M8 19.5h8M12 15.5v4M7.5 9.5h5M7.5 12.2h3.5" stroke="currentColor" stroke-width="1.9" stroke-linecap="round"/>'],
  '👩🏫':['emerald','<rect x="3.5" y="4.5" width="17" height="11" rx="2" fill="currentColor" opacity=".14" stroke="currentColor" stroke-width="2"/><path d="M8 19.5h8M12 15.5v4M7.5 9.5h5M7.5 12.2h3.5" stroke="currentColor" stroke-width="1.9" stroke-linecap="round"/>'],
};
const NAR_FALLBACK_ICON=['mint','<path d="M12 3.5l2.1 5.9L20 11.5l-5.9 2.1L12 19.5l-2.1-5.9L4 11.5l5.9-2.1L12 3.5Z" fill="currentColor" opacity=".16" stroke="currentColor" stroke-width="1.9" stroke-linejoin="round"/>'];
const normalizeIconKey=raw=>String(raw??'').trim().replace(/[\uFE0E\uFE0F]/g,'');
function renderNarIcon(raw,cls='nar-icon'){
  const key=normalizeIconKey(raw);
  if(!key)return '';
  const [tone,body]=NAR_SVG_ICONS[key]||NAR_SVG_ICONS[key.replace(/\u200D/g,'')]||NAR_FALLBACK_ICON;
  return `<span class="${cls} nar-icon-${tone}" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" focusable="false">${body}</svg></span>`;
}
const NAR_INLINE_EMOJI_RE=new RegExp('(?:'+Object.keys(NAR_SVG_ICONS).sort((a,b)=>b.length-a.length).map(k=>k.replace(/[.*+?^${}()|[\]\\]/g,'\\$&')).join('|')+')[\\uFE0E\\uFE0F]?','g');
function replaceInlineIcons(escapedHtml){
  if(!escapedHtml)return '';
  return escapedHtml.replace(NAR_INLINE_EMOJI_RE,match=>renderNarIcon(match,'nar-icon nar-icon-inline'));
}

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
  return html.replace(/(<[^>]+>)|([^<]+)/g,(m,tag,text)=>tag||replaceInlineIcons(text));
}

function elementHtml(element,phrases){
  const id=narEscape(element.id),icon=renderNarIcon(element.icon);
  const text=markedText(element.text||'',phrases),label=markedText(element.label||'',phrases),detail=markedText(element.detail||'',phrases);
  const latex=element.latex?`<span class="nar-latex" data-latex="${narEscape(element.latex)}">${narEscape(element.latex)}</span>`:'';
  switch(element.kind){
    case 'heading':return `<h3 class="nar-el nar-headline" data-el="${id}">${icon}<span class="nar-headline-text">${text||label}</span></h3>`;
    case 'note':case 'text':return `<p class="nar-el nar-note" data-el="${id}">${icon}<span class="nar-note-text">${text||label}${detail?` <span class="nar-detail">${detail}</span>`:''}</span></p>`;
    case 'formula':{
      const note=text||detail;
      return `<div class="nar-el nar-formula" data-el="${id}">${label?`<span class="nar-formula-label">${icon}<span>${label}</span></span>`:''}${latex||`<span class="nar-formula-text">${note}</span>`}${latex&&note?`<span class="nar-formula-note">${note}</span>`:''}</div>`;
    }
    case 'token':{
      const head=latex||`<strong>${label||text}</strong>`;
      const sub=latex?(label||text):(label?text:'');
      const extra=sub&&detail&&detail!==sub?`<span class="nar-token-detail">${detail}</span>`:(!sub&&detail?`<span class="nar-token-label">${detail}</span>`:'');
      return `<div class="nar-el nar-token" data-el="${id}">${head}${sub?`<span class="nar-token-label">${sub}</span>`:''}${extra}</div>`;
    }
    case 'card':return `<article class="nar-el nar-card" data-el="${id}">${icon}${label?`<h4>${label}</h4>`:''}${text?`<p>${text}</p>`:''}${detail?`<p class="nar-detail">${detail}</p>`:''}</article>`;
    case 'step':return `<li class="nar-el nar-step" data-el="${id}">${label?`<strong>${label}</strong>`:''}<span>${text||detail}</span></li>`;
    case 'row':return `<tr class="nar-el nar-row" data-el="${id}"><th>${label}</th><td>${text||detail}</td></tr>`;
    case 'value':{
      // A value without a number is just a label: show it as a chip, never as "0".
      if(!Number.isFinite(element.from_value)&&!Number.isFinite(element.value))return `<span class="nar-el nar-chip" data-el="${id}">${icon}<span>${label||text}</span></span>`;
      const from=Number.isFinite(element.from_value)?element.from_value:element.value;
      return `<div class="nar-el nar-stat" data-el="${id}" data-from="${from}" data-unit="${narEscape(element.unit||'')}"><strong data-value>${from}${narEscape(element.unit||'')}</strong>${label?`<span>${label}</span>`:''}</div>`;
    }
    case 'bar':return '';
    case 'image':return `<figure class="nar-el nar-image" data-el="${id}"><div class="nar-image-frame"><img data-asset="${narEscape(element.asset_path||'')}" alt="${narEscape(element.label||'教材原图')}"><span class="nar-hotspot" data-hotspot hidden></span></div>${label?`<figcaption>${label}</figcaption>`:''}</figure>`;
    default:return `<p class="nar-el nar-note" data-el="${id}">${icon}<span class="nar-note-text">${text||label}</span></p>`;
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
  const table=rows?`<table class="nar-r nar-r-table"><tbody>${rows}</tbody></table>`:'';
  const region=(name,content,tag='div')=>content?`<${tag} class="nar-r nar-r-${name}">${content}</${tag}>`:'';
  const side=region('headline',headline)+region('formula',formulas)+region('stats',stats)+region('cards',cards)+table+region('notes',notes);
  switch(scene.layout){
    case 'figure':return `<div class="nar-split">${region('figure',images)}<div class="nar-split-side">${side}${region('tokens',tokens)}</div></div>`;
    case 'chart':return `<div class="nar-split nar-split-chart">${region('chart',chart)}<div class="nar-split-side">${side}${region('tokens',tokens)}</div></div>`;
    case 'formula':return region('headline',headline)+region('formula',formulas)+region('tokens',tokens)+region('stats',stats)+region('cards',cards)+table+region('notes',notes);
    case 'steps':return region('headline',headline)+region('formula',formulas)+region('steps',steps,'ol')+region('cards',cards)+table+region('notes',notes);
    case 'table':return region('headline',headline)+region('formula',formulas)+region('stats',stats)+table+region('notes',notes)+region('cards',cards);
    default:return region('headline',headline)+region('formula',formulas)+region('stats',stats)+region('cards',cards)+table+region('steps',steps,'ol')+region('tokens',tokens)+region('figure',images)+region('notes',notes)+(chart?region('chart',chart):'');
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
    <span class="nar-brand">智商博学 · 智慧讲解</span>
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
