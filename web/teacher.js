import {initPasswordVisibility} from './password-visibility.js';
import {BRAND} from './brand.js?v=20261222-zsboxue';
import {courseProductionStatus} from './course-status.js';
import {createCourseFlow} from './course-flow.js?v=20261224-video-opt2';
import {withReadTimeout,withTimeout} from './request-timeout.js';
import {requestJson} from './api-response.js?v=20261104-role-sessions';
import {createLearningAnalytics} from './learning-analytics.js?v=20261223-jupyter-lab3';
import {createNarrationStudio} from './narration-studio.js?v=20261224-video-opt2';
import {createVideoStudio} from './video-studio.js?v=20261222-narration-agent';
import {createSharedReads,createRequestFeedback,requestLabel} from './request-feedback.js';
import {createPracticeStudio} from './practice-studio.js?v=20261129-academy';
import {createClassAcademy} from './academy-classroom.js?v=20261201-bookshelf-layout';
import {createWorkReview} from './work-review.js?v=20261223-student-topbar';

const iconPaths={
  home:'<path d="M4 11.2 12 4l8 7.2"/><path d="M6 9.8V20h12V9.8"/><path d="M10 20v-5.4h4V20"/>',
  upload:'<path d="M12 15V4"/><path d="m7.5 8.5 4.5-4.5 4.5 4.5"/><path d="M4.5 20h15"/>',
  book:'<path d="M12 6.6C9.5 4.9 6.5 4.6 4 5.3v13.6c2.5-.7 5.5-.4 8 1.3 2.5-1.7 5.5-2 8-1.3V5.3c-2.5-.7-5.5-.4-8 1.3Z"/><path d="M12 6.6V20"/>',
  mic:'<rect x="9.2" y="3" width="5.6" height="11" rx="2.8"/><path d="M6 11.5a6 6 0 0 0 12 0"/><path d="M12 17.5V21"/><path d="M8.5 21h7"/>',
  shield:'<path d="M12 3.2 20 6v5.6c0 4.4-8 9.2-8 9.2s-8-4.8-8-9.2V6Z"/><path d="m8.6 11.6 2.3 2.3 4.5-4.6"/>',
  chart:'<path d="M4.5 20h15"/><path d="M7.5 17v-5"/><path d="M12 17V7.5"/><path d="M16.5 17v-6.5"/>',
  users:'<circle cx="9.5" cy="8" r="3.4"/><path d="M3.5 20c0-3.1 2.7-5.4 6-5.4s6 2.3 6 5.4"/><path d="M16.2 5.4a3.4 3.4 0 0 1 0 6.2"/><path d="M17.5 14.9c1.9.8 3 2.4 3 4.1"/>',
  settings:'<path d="M4.5 7.5h4.9M14.6 7.5h4.9M4.5 16.5h8.4M17.9 16.5h1.6"/><circle cx="11.8" cy="7.5" r="2.1"/><circle cx="15.4" cy="16.5" r="2.1"/>',
  check:'<path d="m5 12.6 4.5 4.4L19 7.2"/>',
  flask:'<path d="M9 3h6"/><path d="M10 3v5.2L5.2 18a2 2 0 0 0 1.7 3h10.2a2 2 0 0 0 1.7-3L14 8.2V3"/><path d="M7.5 14h9"/>',
  plus:'<path d="M12 5v14M5 12h14"/>',
  refresh:'<path d="M20 12a8 8 0 1 1-2.6-5.9"/><path d="M20 4v4.5h-4.5"/>',
  arrow:'<path d="M4.5 12h15"/><path d="m13.5 6 6 6-6 6"/>',
  key:'<circle cx="8.5" cy="15.5" r="4"/><path d="m11.5 12.5 8-8"/><path d="m16.5 7.5 2 2M14.5 9.5l2 2"/>',
  copy:'<rect x="8.5" y="8.5" width="11" height="11" rx="2.5"/><path d="M15.5 5.5h-9A2.5 2.5 0 0 0 4 8v9"/>',
  logout:'<path d="M14 4.5H6.5A2 2 0 0 0 4.5 6.5v11a2 2 0 0 0 2 2H14"/><path d="M10 12h9.5"/><path d="m16.5 8.5 3.5 3.5-3.5 3.5"/>',
  layers:'<path d="m12 4 8.5 4.5L12 13 3.5 8.5Z"/><path d="m4.2 12.4 7.8 4.1 7.8-4.1"/><path d="m4.2 16.2 7.8 4.1 7.8-4.1"/>',
  message:'<path d="M20.5 12a7.5 7.5 0 0 1-7.5 7.5H5.5L3.5 21v-9a7.5 7.5 0 0 1 7.5-7.5h2a7.5 7.5 0 0 1 7.5 7.5Z"/><path d="M8 10h8M8 13.5h5"/>',
  clock:'<circle cx="12" cy="12" r="8"/><path d="M12 7.5V12l3 2"/>',
  edit:'<path d="M4.5 19.5h4l10-10a2.5 2.5 0 0 0-3.5-3.5l-10 10Z"/><path d="m13.5 7.5 3 3"/>',
  error:'<circle cx="12" cy="12" r="8"/><path d="M12 8v5"/><path d="M12 16.1h.01"/>',
  filter:'<path d="M4.5 6h15"/><path d="M7 12h10"/><path d="M10 18h4"/>',
  webpage:'<rect x="3.5" y="4.5" width="17" height="15" rx="2.5"/><path d="M3.5 9.5h17"/><path d="M7.5 13.8h4.5M7.5 16.6h8"/>',
  trash:'<path d="M4.5 6.5h15"/><path d="M9.5 6.5V4.8a1.3 1.3 0 0 1 1.3-1.3h2.4a1.3 1.3 0 0 1 1.3 1.3v1.7"/><path d="M6.5 6.5 7.4 19a1.8 1.8 0 0 0 1.8 1.5h5.6a1.8 1.8 0 0 0 1.8-1.5l.9-12.5"/><path d="M10 10.5v6M14 10.5v6"/>'
};
const icon=name=>`<svg class="icon" viewBox="0 0 24 24" aria-hidden="true">${iconPaths[name]||iconPaths.book}</svg>`;
const esc=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const pages={
  dashboard:['教学工作台','home'],upload:['制作教学网页','upload'],materials:['素材管理','layers'],editor:['课程编辑','book'],studio:['智慧讲解agent','mic'],review:['预览与发布','shield'],lessons:['教学网页库','webpage'],analytics:['班级学情','chart'],works:['作业审核智能体','check'],practice:['经管实验室','flask'],academy:['班级阅读与学者','book'],classes:['班级管理','users'],account:['账号设置','settings']};
const navTones={dashboard:'celadon',upload:'apricot',materials:'apricot',editor:'apricot',studio:'lavender',review:'apricot',lessons:'celadon',analytics:'sky',works:'coral',practice:'sky',academy:'lavender',classes:'lavender',account:'celadon'};
// 页面层级只用于转场方向：首页 → 一级页 → 二级页。同级切换仅淡入淡出，不横向位移。
const pageLevels={dashboard:0,upload:1,studio:1,lessons:1,analytics:1,works:1,practice:1,academy:1,classes:1,account:1,materials:2,editor:2,review:2};
let worksPending=0,identity,classes=[],selectedClass='',currentPage='dashboard',dialogSequence=0,pageEpoch=0,pendingStudioSource='';
// 教案台账：教材制作状态（/source-documents）与已发布课程（/teacher/published-courses）。
const lessonState={sources:[],courses:[],publicationOf:new Map(),pending:null,error:'',filter:'all',deleted:null,deletedError:'',deletedPending:null};
const content=document.querySelector('#page-content');
const dialog=document.querySelector('#dialog');
const dialogBody=document.querySelector('#dialog-body');
const message=document.querySelector('#message');
const feedbackHost=document.createElement('div');
feedbackHost.id='request-feedback';feedbackHost.className='request-feedback';
feedbackHost.hidden=true;feedbackHost.setAttribute('role','status');
document.body.append(feedbackHost);
const requestFeedback=createRequestFeedback(feedbackHost,esc);
const sharedRead=createSharedReads();

async function api(path,{method='GET',body,key}={}){
  method=method.toUpperCase();
  const headers={'X-Jinke-Portal':'teacher'};
  const multipart=body instanceof FormData;
  if(body!==undefined&&!multipart)headers['Content-Type']='application/json';
  if(method!=='GET'){headers['X-CSRF-Token']=identity?.csrf_token||'';headers['Idempotency-Key']=key||crypto.randomUUID();}
  const request=async signal=>{
    try{return await requestJson('/api/v1'+path,{method,credentials:'same-origin',headers,body:body===undefined||multipart?body:JSON.stringify(body),signal});}
    catch(error){if(error.status===401)location.replace('/login?portal=teacher');throw error;}
  };
  const execute=async()=>{
    const finish=requestFeedback.begin(method==='DELETE'&&path.startsWith('/classrooms/')?'正在删除班级…':requestLabel(path,method));
    try{
      // 写入类请求同样必须有超时与中止能力（问题清单 P0-16）：
      // 之前只有 GET 套了 withReadTimeout，后端一卡按钮就被 pendingActions 永久锁死。
      return await (method==='GET'
        ?withReadTimeout(request)
        :withTimeout(request,{message:'提交超时（120 秒），请检查网络后重试；已提交的后台任务不会重复执行。'}));
    }
    finally{finish();}
  };
  return method==='GET'?sharedRead(path,execute):execute();
}
function notify(text,error=false){
  let host=document.getElementById('jk-toasts');
  if(!host){host=document.createElement('div');host.id='jk-toasts';host.setAttribute('role','status');host.setAttribute('aria-live','polite');document.body.appendChild(host);}
  const toast=document.createElement('div');
  toast.className='jk-toast'+(error?' jk-toast--err':' jk-toast--ok');
  toast.innerHTML=`<span class="jk-toast-mark" aria-hidden="true">${error?'!':'✓'}</span><span class="jk-toast-text">${esc(String(text))}</span>`;
  host.appendChild(toast);
  requestAnimationFrame(()=>toast.classList.add('in'));
  setTimeout(()=>{toast.classList.add('out');setTimeout(()=>toast.remove(),260);},error?6000:3600);
  message.textContent=text;message.className='notice'+(error?' error':'');message.hidden=true;
}
function skeletonPage(count=3){
  const card=`<section class="panel skeleton-card" aria-hidden="true"><span class="skeleton-line w30"></span><span class="skeleton-line w65"></span><span class="skeleton-line w50"></span></section>`;
  return `<div class="skeleton-page" aria-busy="true" aria-label="正在载入"><div class="skeleton-grid">${card.repeat(count)}</div></div>`;
}
function openDialog(title,html){dialogSequence++;document.querySelector('#dialog-title').textContent=title;dialogBody.innerHTML=html;initPasswordVisibility(dialogBody);if(!dialog.open)dialog.showModal();}
function dateText(value){if(!value)return '—';const raw=String(value).trim();const date=new Date(/(?:Z|[+-]\d\d:\d\d)$/i.test(raw)?raw:raw.replace(' ','T')+'Z');if(Number.isNaN(date.getTime()))return '—';const pad=n=>String(n).padStart(2,'0');return `${date.getFullYear()}-${pad(date.getMonth()+1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`;}
function button(label,action,kind='',symbol){return `<button type="button" class="btn ${kind}" data-action="${action}">${symbol?icon(symbol):''}${label}</button>`;}
function pageHead(english,title,subtitle,action=''){return `<div class="page-head"><div><div class="eyebrow">${english}</div><h1>${title}</h1><p>${subtitle}</p></div>${action}</div>`;}
function metric(symbol,name,value,unit=''){return `<section class="panel metric"><span class="metric-icon">${icon(symbol)}</span><div><div class="metric-name">${name}</div><div class="metric-num">${esc(value)}${unit?`<small>${unit}</small>`:''}</div></div></section>`;}
function empty(symbol,title,description,action='',compact=false){return `<div class="empty-state${compact?' compact':''}"><span class="empty-icon">${icon(symbol)}</span><h3>${title}</h3><p>${description}</p>${action}</div>`;}
function sidebarIsMobile(){return typeof window.matchMedia==='function'&&window.matchMedia('(max-width:760px)').matches;}
// 移动端抽屉收起时把整条侧栏从 Tab 顺序与无障碍树里摘掉；桌面端侧栏始终可达。
function syncDrawerInert(){
  const sidebar=document.querySelector('#sidebar');
  if(!sidebar)return;
  if(sidebarIsMobile()&&!sidebar.classList.contains('open'))sidebar.setAttribute('inert','');
  else sidebar.removeAttribute('inert');
}
function closeMenu(restoreFocus=false){
  const sidebar=document.querySelector('#sidebar');
  const wasOpen=Boolean(sidebar?.classList.contains('open'));
  sidebar?.classList.remove('open');
  const scrim=document.querySelector('#sidebar-scrim');
  if(scrim)scrim.hidden=true;
  document.querySelector('#menu-button')?.setAttribute('aria-expanded','false');
  syncDrawerInert();
  if(restoreFocus&&wasOpen)document.querySelector('#menu-button')?.focus();
}
function updateNavigation(){
  const pending=classes.reduce((sum,c)=>sum+c.pending_count,0);
  const selectedPage=['materials','editor','review'].includes(currentPage)?'upload':currentPage;
  const nav=(keys)=>keys.map(key=>`<a class="nav-item${selectedPage===key?' active':''}" href="#${key}" data-tone="${navTones[key]||'celadon'}"${selectedPage===key?' aria-current="page"':''}><span class="nav-icon-wrap">${icon(pages[key][1])}</span><span class="nav-text">${pages[key][0]}</span>${key==='classes'&&pending?`<span class="nav-count" title="历史待审申请">${pending}</span>`:''}${key==='works'&&worksPending?`<span class="nav-count" title="待审核作品">${worksPending}</span>`:''}</a>`).join('');
  document.querySelector('#teaching-nav').innerHTML=nav(['dashboard','upload','studio']);
  document.querySelector('#management-nav').innerHTML=nav(['lessons','analytics','works','practice','academy','classes']);
  document.querySelectorAll('#teaching-nav .nav-item,#management-nav .nav-item').forEach(item=>{
    const label=item.querySelector('.nav-text')?.textContent?.trim();
    if(label)item.title=label;
  });
  const profileBtn=document.querySelector('#profile-button');
  if(profileBtn){
    const onAccount=selectedPage==='account';
    profileBtn.classList.toggle('active',onAccount);
    if(onAccount)profileBtn.setAttribute('aria-current','page');
    else profileBtn.removeAttribute('aria-current');
  }
  document.querySelector('#breadcrumb-page').textContent=pages[currentPage][0];
  document.title=`${pages[currentPage][0]} · ${BRAND.name}教师空间`;
}
async function loadClasses(){const result=await api('/classrooms');classes=result.items;if(!classes.some(c=>c.id===selectedClass))selectedClass=classes[0]?.id||'';updateNavigation();}
// 教材制作状态映射为教案台账里的三档状态。state 取值见 backend/app/qmd.py（parsed / directory_confirmed / qmd_ready / resources_ready / resources_review_draft）。
const lessonStatusOf=courseProductionStatus;
// 教材列表只有制作状态，发布状态要逐份再查一次；两份数据都在后端现成，前端合并即可。
// 同一时刻只发一轮请求：并发调用共享同一次加载，避免先返回的旧数据覆盖新数据。
function loadLessons(){
  if(!lessonState.pending)lessonState.pending=(async()=>{
    try{
      const result=await api('/source-documents');
      const sources=result.items||result.sources||[];
      const [entries,courses]=await Promise.all([
        Promise.all(sources.map(async source=>{
          const id=source.source_document_id||source.id;if(!id)return [id,null];
          try{const one=await api('/source-documents/'+encodeURIComponent(id)+'/publication');return [id,one.publication||null];}
          catch(error){if(error.status!==404)throw error;return [id,null];}
        })),
        api('/teacher/published-courses').then(r=>r.items||[]),
      ]);
      lessonState.sources=sources;lessonState.publicationOf=new Map(entries);lessonState.courses=courses;
      lessonState.error='';
    }catch(error){lessonState.error=error.message;lessonState.sources=[];lessonState.courses=[];lessonState.publicationOf=new Map();throw error;}
    finally{lessonState.pending=null;}
  })();
  return lessonState.pending;
}
function selected(){return classes.find(c=>c.id===selectedClass);}
function classSelector(){return `<select id="class-filter" aria-label="选择班级"${classes.length?'':' disabled'}>${classes.length?classes.map(c=>`<option value="${esc(c.id)}"${c.id===selectedClass?' selected':''}>${esc(c.name)}</option>`).join(''):'<option>尚未创建班级</option>'}</select>`;}
const courseFlow=createCourseFlow({api,identity:()=>identity,classrooms:()=>classes,content,notify,openDialog,dialog,dialogBody,icon,esc});
const analyticsView=createLearningAnalytics({api,content,openDialog,icon,pageHead,button,empty,classrooms:()=>classes});
const practiceStudio=createPracticeStudio({api,content,notify,openDialog,dialog,icon,esc,pageHead});
const classAcademy=createClassAcademy({api,content,notify,esc,pageHead});
const workReview=createWorkReview({api,content,notify,icon,esc,pageHead,empty,classrooms:()=>classes,onCount:n=>{if(n!==worksPending){worksPending=n;updateNavigation();}}});
// Each work area renders into its own host so narration updates preserve video drafts and playback.
const narrationContent=document.createElement('section');
narrationContent.setAttribute('aria-label','课件小节讲解');
const videoContent=document.createElement('section');
videoContent.id='teaching-video-workspace';
videoContent.className='section-gap';
videoContent.setAttribute('aria-label','教学视频制作');
const narrationStudio=createNarrationStudio({api,content:narrationContent,notify,openDialog,dialog,dialogBody,icon,esc,loadPublication:async id=>{
  try{const one=await api('/source-documents/'+encodeURIComponent(id)+'/publication');return one.publication||null;}
  catch(error){return null;}
}});
let videoEditorSource='';
const videoStudio=createVideoStudio({api,content:videoContent,notify,esc,icon,insertVideo:async(source,result)=>{
  videoEditorSource=source;
  try{await courseFlow.useVideo(source,result);}
  catch(error){videoEditorSource='';throw error;}
}});
function applySidebarState(collapsed){
  const shell=document.querySelector('.app-shell');
  if(shell)shell.dataset.sidebar=collapsed?'collapsed':'';
  const toggle=document.getElementById('sidebar-toggle');
  if(toggle){toggle.setAttribute('aria-label',collapsed?'展开导航':'收起导航');toggle.title=collapsed?'展开导航':'收起导航';toggle.setAttribute('aria-expanded',String(!collapsed));}
}
function initSidebar(){
  let collapsed=false;
  try{const saved=localStorage.getItem('jinke-sidebar')??localStorage.getItem('jin'+'ke-sidebar');collapsed=saved==='collapsed';if(saved!==null){localStorage.setItem('jinke-sidebar',saved);}}catch(error){}
  applySidebarState(collapsed);
  const sidebar=document.querySelector('#sidebar');
  // 点当前路由的链接不会触发 hashchange，也要把移动抽屉收起来。
  sidebar?.addEventListener('click',event=>{if(event.target.closest('a[href]'))closeMenu();});
  if(typeof window.matchMedia==='function'){
    const query=window.matchMedia('(max-width:760px)');
    const onChange=()=>{
      if(!query.matches){
        sidebar?.classList.remove('open');
        const scrim=document.querySelector('#sidebar-scrim');
        if(scrim)scrim.hidden=true;
        document.querySelector('#menu-button')?.setAttribute('aria-expanded','false');
      }
      syncDrawerInert();
    };
    if(typeof query.addEventListener==='function')query.addEventListener('change',onChange);
    else if(typeof query.addListener==='function')query.addListener(onChange);
  }
  syncDrawerInert();
  const toggle=document.getElementById('sidebar-toggle');
  if(!toggle)return;
  toggle.addEventListener('click',()=>{
    const shell=document.querySelector('.app-shell');
    const next=!(shell&&shell.dataset.sidebar==='collapsed');
    applySidebarState(next);
    try{localStorage.setItem('jinke-sidebar',next?'collapsed':'expanded');}catch(error){}
  });
}
/* ---------- 体验增强：命令面板 / 整行点击 / 未保存提醒 ---------- */
let paletteDirtyGuard=false;
function buildPalette(){
  const host=document.createElement('div');
  host.id='jinke-cmdk';host.className='cmdk';host.hidden=true;
  host.innerHTML=`<div class="cmdk-box" role="dialog" aria-label="快速跳转">
    <input id="cmdk-input" class="cmdk-input" type="search" placeholder="跳转到页面…（输入可过滤）" autocomplete="off" aria-label="搜索页面">
    <div class="cmdk-list" id="cmdk-list" role="listbox"></div>
    <div class="cmdk-foot"><span>↑↓ 选择 · Enter 跳转 · Esc 关闭</span><span>Ctrl / ⌘ + K</span></div>
  </div>`;
  document.body.appendChild(host);
  const list=host.querySelector('#cmdk-list');
  const items=Object.keys(pages).map(key=>({key,label:pages[key][0]}));
  const render=(query='')=>{
    const kw=query.trim().toLowerCase();
    const visible=items.filter(item=>!kw||item.label.toLowerCase().includes(kw)||item.key.includes(kw));
    list.innerHTML=visible.length?visible.map((item,index)=>`<button type="button" role="option" aria-selected="${index===0?'true':'false'}" class="cmdk-item${index===0?' on':''}" data-key="${item.key}"><strong>${item.label}</strong><small>#${item.key}</small></button>`).join(''):'<p class="cmdk-empty" role="status">没有匹配的页面</p>';
    list.dataset.count=String(visible.length);
  };
  const move=(dir)=>{
    const rows=[...list.querySelectorAll('.cmdk-item')];
    if(!rows.length)return;
    const current=rows.findIndex(row=>row.classList.contains('on'));
    const next=(current+dir+rows.length)%rows.length;
    rows.forEach((row,index)=>{const on=index===next;row.classList.toggle('on',on);row.setAttribute('aria-selected',on?'true':'false');});
    rows[next].scrollIntoView({block:'nearest'});
  };
  let lastFocus=null;
  const open=()=>{
    if(document.querySelector('dialog[open]'))return;
    closeMenu();
    lastFocus=document.activeElement;host.hidden=false;render('');const input=host.querySelector('#cmdk-input');input.value='';input.focus();
  };
  const close=()=>{const wasOpen=!host.hidden;host.hidden=true;if(wasOpen&&lastFocus&&typeof lastFocus.focus==='function'){try{lastFocus.focus();}catch(error){}lastFocus=null;}};
  const run=(key)=>{close();location.hash='#'+key;};
  host.addEventListener('click',event=>{
    if(event.target===host){close();return;}
    const item=event.target.closest('.cmdk-item');
    if(item)run(item.getAttribute('data-key'));
  });
  host.querySelector('#cmdk-input').addEventListener('input',event=>render(event.target.value));
  host.addEventListener('keydown',event=>{
    if(event.key==='Escape'){event.preventDefault();close();return;}
    if(event.key==='ArrowDown'){event.preventDefault();move(1);return;}
    if(event.key==='ArrowUp'){event.preventDefault();move(-1);return;}
    if(event.key==='Enter'){event.preventDefault();const row=list.querySelector('.cmdk-item.on');if(row)run(row.getAttribute('data-key'));return;}
    if(event.key==='Tab'){
      // 焦点必须留在面板内，否则 Tab 会跑到遮罩后的页面上（问题清单 UI-07）。
      const focusable=[...host.querySelectorAll('input,button')].filter(node=>!node.disabled);
      if(!focusable.length)return;
      const index=focusable.indexOf(document.activeElement);
      const next=event.shiftKey?(index<=0?focusable.length-1:index-1):(index+1)%focusable.length;
      event.preventDefault();focusable[next].focus();return;
    }
  });
  document.addEventListener('keydown',event=>{
    if((event.metaKey||event.ctrlKey)&&event.key.toLowerCase()==='k'){event.preventDefault();host.hidden?open():close();}
    else if(event.key==='Escape'&&!host.hidden){close();}
  });
  return {open,close};
}
const palette=buildPalette();
// 顶栏快速跳转入口复用同一个命令面板实例，只负责打开，不重复挂键盘监听。
document.querySelector('#cmdk-trigger')?.addEventListener('click',()=>{
  if(document.querySelector('dialog[open]'))return;
  palette.open();
});
(()=>{
  const shortcut=document.querySelector('#cmdk-shortcut');
  if(!shortcut)return;
  const platform=(navigator.platform||navigator.userAgent||'');
  if(/Mac|iPhone|iPad/.test(platform))shortcut.textContent='⌘K';
})();
/* 表格/列表整行点击：只对“打开详情”类行生效，危险操作仍必须点按钮 */
document.addEventListener('click',event=>{
  const row=event.target.closest('tr');
  if(!row||event.target.closest('button,a,input,select,label,textarea'))return;
  const safeAction=row.querySelector('[data-published-preview]')||row.querySelector('[data-lesson-open],[data-members]');
  if(safeAction){safeAction.click();}
});
/* 未保存提醒：编辑页输入后拦截离开 */
document.addEventListener('input',event=>{
  if(currentPage!=='editor')return;
  if(event.target.closest('#page-content input,#page-content textarea,#page-content select'))paletteDirtyGuard=true;
});
document.addEventListener('click',event=>{
  if(event.target.closest?.('#cmdk-trigger,#jinke-cmdk'))return;
  if(paletteDirtyGuard&&event.target.closest('button'))paletteDirtyGuard=false;
});
window.addEventListener('beforeunload',event=>{
  if(!paletteDirtyGuard)return;
  event.preventDefault();event.returnValue='';
});
/* 离开编辑页由 showPage 自动保存，不再弹确认。 */
let pageEnterObserver=null,pageEnterTimer=0,pageEnterSignature='';
function reducedMotion(){return typeof window.matchMedia==='function'&&window.matchMedia('(prefers-reduced-motion: reduce)').matches;}
function clearPageTransition(){
  if(pageEnterObserver){pageEnterObserver.disconnect();pageEnterObserver=null;}
  clearTimeout(pageEnterTimer);pageEnterTimer=0;
  content.classList.remove('tg-page-leave','tg-page-leave-forward','tg-page-leave-back','tg-page-leave-fade','tg-page-enter','tg-page-enter-forward','tg-page-enter-back','tg-page-enter-fade');
}
function transitionDirection(from,to){
  if(!from||from===to)return '';
  const a=pageLevels[from]??1,b=pageLevels[to]??1;
  if(a===b)return 'fade';
  return b>a?'forward':'back';
}
function pageSignature(){
  const first=content.firstElementChild;
  return first?`${first.tagName}.${first.className}|${content.childElementCount}`:'';
}
// 只给 #page-content 做转场：旧内容已淡出并清空后，新内容第一次落位时播一次入场，不重播整页。
function armPageEnter(direction,epoch){
  if(pageEnterObserver){pageEnterObserver.disconnect();pageEnterObserver=null;}
  clearTimeout(pageEnterTimer);pageEnterSignature='';
  const finish=()=>{
    if(pageEnterObserver){pageEnterObserver.disconnect();pageEnterObserver=null;}
    clearTimeout(pageEnterTimer);pageEnterTimer=0;
  };
  const play=()=>{
    if(epoch!==pageEpoch){finish();return;}
    const signature=pageSignature();
    if(!signature||signature===pageEnterSignature)return;
    pageEnterSignature=signature;
    content.classList.remove('tg-page-enter','tg-page-enter-forward','tg-page-enter-back','tg-page-enter-fade');
    void content.offsetWidth;
    content.classList.add('tg-page-enter',`tg-page-enter-${direction}`);
  };
  if(typeof MutationObserver==='function'){
    pageEnterObserver=new MutationObserver(play);
    pageEnterObserver.observe(content,{childList:true});
  }
  pageEnterTimer=setTimeout(finish,1600);
  play();
}
async function showPage(){
  if(!identity)return;
  const epoch=++pageEpoch;
  // 讲解工作室可以切换课程；从工作室去编辑/发布时，要接着处理工作室里选中的那份教材，
  // 否则会发布课程编辑里残留的另一份教案，刚确认的讲解就不会进入学生端。
  const studioSource=currentPage==='studio'?(videoEditorSource||narrationStudio.state.sourceId):'';
  videoEditorSource='';
  let nextHashPage=(location.hash.slice(1)||'dashboard');
  // 生成任务属于“课程编辑”阶段：此时点“教材导入”不应把生成页挂在导入路由下。
  if(nextHashPage==='upload'&&courseFlow.isGenerating()){
    nextHashPage='editor';
    try{history.replaceState(null,'','#editor');}catch(error){}
  }
  if(['upload','editor'].includes(currentPage)&&!['upload','editor'].includes(nextHashPage)){
    try{await courseFlow.autoSaveIfDirty();}catch(error){notify('自动保存失败：'+error.message,true);}
  }
  if(epoch!==pageEpoch)return;
  // M1 页面转场：首页 → 一级页 → 二级页有方向，同级只做轻淡入淡出；降级模式直接换页。
  const direction=reducedMotion()?'':transitionDirection(currentPage,nextHashPage);
  if(direction){
    clearPageTransition();
    content.classList.add(`tg-page-leave-${direction}`);
    await new Promise(resolve=>setTimeout(resolve,direction==='fade'?90:115));
    if(epoch!==pageEpoch)return;
    content.classList.remove(`tg-page-leave-${direction}`);
    content.replaceChildren();
  }
  courseFlow.leave();analyticsView.leave();workReview.leave();practiceStudio.leave();classAcademy.leave();narrationStudio.leave();videoStudio.leave();
  currentPage=location.hash.slice(1)||(()=>{try{return localStorage.getItem('jinke-last-page')??localStorage.getItem('jin'+'ke-last-page')??'dashboard';}catch(error){return 'dashboard';}})();
  const openVideo=['videos','studio-video'].includes(currentPage);
  if(openVideo)currentPage='studio';
  if(!Object.hasOwn(pages,currentPage)){
    // 未知路由：明确提示页面不存在，不再静默劫持回工作台（问题清单 UI-08）。
    const unknown=currentPage;
    currentPage='dashboard';
    message.hidden=true;closeMenu();updateNavigation();
    content.innerHTML=missingPage(unknown);
    return;
  }
    try{localStorage.setItem('jinke-last-page',currentPage);}catch(error){}
  if(location.hash!=='#'+currentPage)history.replaceState(null,'','#'+currentPage);
  message.hidden=true;closeMenu();updateNavigation();
  if(currentPage==='analytics'){await analyticsView.mount(selected(),classSelector());}
  else if(currentPage==='works'){await workReview.mount();}
  else if(currentPage==='practice'){await practiceStudio.mount(selected(),classSelector());}
  else if(currentPage==='academy'){await classAcademy.mount(selected(),classSelector());}
  else if(currentPage==='dashboard'){content.innerHTML=skeletonPage();await loadLessons().catch(()=>{});if(epoch!==pageEpoch)return;content.innerHTML=dashboard();}
  else if(currentPage==='lessons'){content.innerHTML=skeletonPage();await loadLessons().catch(error=>{if(epoch===pageEpoch)notify(error.message,true);});if(epoch!==pageEpoch)return;lessonState.filter=lessonState.courses.some(course=>course.status==='published')?'published':savedLessonFilter();content.innerHTML=lessonLibrary();}
  else if(currentPage==='classes')content.innerHTML=classManagement();
  else if(currentPage==='account'){content.innerHTML=account();loadUsage();loadModelStatus();}
  else if(currentPage==='studio'){
    const preferredSource=pendingStudioSource||courseFlow.currentSource();
    pendingStudioSource='';
    content.innerHTML=`<div class="tg-studio">
      <div class="page-head studio-head tg-studio-head">
        <div class="tg-studio-title">
          <div class="eyebrow">SMART NARRATION AGENT · 智慧讲解</div>
          <h1>智慧讲解agent</h1>
          <p>选择任意已制作或已发布的教学网页，为指定小节制作语音讲解与教学视频，或按主题独立创作教学视频；完成后前往预览与发布即可同步至学生端。</p>
        </div>
        <div class="studio-head-side tg-studio-head-side">
          <div class="studio-mode tg-expanding-tabs" id="studio-mode" role="tablist" aria-label="讲解方式">
            <button type="button" role="tab" id="studio-mode-narration" class="tg-exp-tab" data-studio-mode="narration" data-tone="lavender" aria-selected="true" aria-controls="studio-pane-narration" aria-label="课件小节讲解" title="课件小节讲解">${icon('mic').replace('class="icon"','class="tg-exp-icon"')}<span class="tg-exp-label"><span><span class="tg-exp-text">课件小节讲解</span></span></span></button>
            <button type="button" role="tab" id="studio-mode-video" class="tg-exp-tab" data-studio-mode="video" data-tone="sky" aria-selected="false" aria-controls="studio-pane-video" aria-label="自主教学视频" title="自主教学视频">${icon('layers').replace('class="icon"','class="tg-exp-icon"')}<span class="tg-exp-label"><span><span class="tg-exp-text">自主教学视频</span></span></span></button>
          </div>
          <div class="studio-actions tg-studio-actions">
            <a class="btn" href="#editor">返回课程编辑</a>
            <a class="btn primary" href="#review">下一步：预览与发布</a>
          </div>
        </div>
      </div>
      <div class="studio-host" id="tg-studio-host"></div>
      <div class="editor-next-paths tg-studio-footer" id="studio-publish-next">
        <div class="editor-next-path primary-path">
          <div>
            <strong>完成讲解后发布或更新版本</strong>
            <p>已确认的智慧讲解和已插入小节的教学视频会随教学网页一并发布；如为已发布的教学网页新增讲解视频，进入「预览与发布」点击「更新发布版本」即可同步给学生。</p>
          </div>
          <a class="btn primary" href="#review">下一步：预览与发布</a>
        </div>
      </div>
    </div>`;
    const studioHost=content.querySelector('#tg-studio-host');
    studioHost.append(narrationContent,videoContent);
    narrationContent.id='studio-pane-narration'; narrationContent.setAttribute('role','tabpanel');
    videoContent.id='studio-pane-video'; videoContent.setAttribute('role','tabpanel');
    const studioFooter=content.querySelector('#studio-publish-next');
    const STUDIO_MODE_KEY='jinke-studio-mode';
    let studioMode=openVideo?'video':(sessionStorage.getItem(STUDIO_MODE_KEY)==='video'?'video':'narration');
    const applyStudioMode=next=>{
      studioMode=next==='video'?'video':'narration';
      const isVideo=studioMode==='video';
      narrationContent.hidden=isVideo; videoContent.hidden=!isVideo;
      if(studioFooter)studioFooter.hidden=isVideo;
      content.querySelectorAll('#studio-mode [data-studio-mode]').forEach(button=>{
        const on=button.getAttribute('data-studio-mode')===studioMode;
        button.classList.toggle('active',on);button.setAttribute('aria-selected',String(on));
      });
      try{sessionStorage.setItem(STUDIO_MODE_KEY,studioMode);}catch(error){}
      window.scrollTo({top:0,behavior:'smooth'});
    };
    content.querySelector('#studio-mode').addEventListener('click',event=>{
      const button=event.target.closest('[data-studio-mode]');
      if(!button)return;
      applyStudioMode(button.getAttribute('data-studio-mode'));
    });
    applyStudioMode(studioMode);
    await Promise.all([
      narrationStudio.mount(preferredSource).catch(error=>{
        narrationContent.innerHTML=`<p class="notice error" role="alert">小节讲解暂时无法载入：${esc(error.message)}</p>`;
      }),
      videoStudio.mount(),
    ]);
  }
  else if(['editor','review'].includes(currentPage)&&studioSource){content.innerHTML=skeletonPage();await courseFlow.open(studioSource,currentPage,{reload:true});}
  else if(['upload','materials','editor','review'].includes(currentPage))courseFlow.mount(currentPage);
  else {content.innerHTML=missingPage();}
  if(direction&&epoch===pageEpoch)armPageEnter(direction,epoch);
}
function dashboard(){
  const count=classes.reduce((sum,c)=>sum+c.members,0),pending=classes.reduce((sum,c)=>sum+c.pending_count,0);
  const published=lessonState.courses.filter(course=>course.status==='published');
  const inProgress=lessonState.sources.filter(source=>lessonStatusOf(source).key==='progress');
  const recent=lessonState.sources.slice(0,4).map(source=>{
    const id=source.source_document_id||source.id,status=lessonStatusOf(source),publication=lessonState.publicationOf.get(id);
    const created=dateText(source.created_at||source.parsed_at);
    const meta=(publication?.status==='published'?`已发布 · 版本 ${esc(publication.version)}`:sourceStatusLabel(source))+(created!=='—'?` · 制作时间 ${created}`:'');
    const release=publication?.status==='published'&&publication.interactive_ready?publication:null;
    const action=release?`<button type="button" class="text-button" data-published-preview="${esc(release.course_id)}" data-published-version="${esc(release.version)}">打开网页</button>` : source.generation_evidence?.class_html_import?'<span class="muted">已撤回</span>':`<button type="button" class="text-button" data-lesson-open="${esc(id)}">继续编辑</button>`;
    const tone=publication?.status==='published'?'celadon':status.key==='progress'?'apricot':status.key==='done'?'lavender':'sky';
    return `<li class="tg-ledger-row" data-tone="${tone}"><span class="tg-ledger-icon">${icon('book')}</span><div class="tg-ledger-copy"><strong>${esc(release?.title||source.filename||'教材')}</strong><small>${meta}</small></div>${lessonBadge(status)}${action}</li>`;
  }).join('');
  const resumeCandidates=lessonState.sources.map(source=>{
    const id=source.source_document_id||source.id,publication=lessonState.publicationOf.get(id),status=lessonStatusOf(source);
    return {source,id,status,publication};
  }).filter(row=>!row.source.generation_evidence?.class_html_import&&row.publication?.status!=='published');
  const resumeRow=resumeCandidates[0];
  const resumeCard=(()=>{
    if(!resumeRow)return '';
    const {source,id,publication}=resumeRow;
    const steps=source.status==='parsed'?1:source.status==='directory_confirmed'?2:source.status==='qmd_ready'?3:source.status==='resources_review_draft'?4:source.status==='resources_ready'?4:publication?.status==='published'?5:1;
    const percent=Math.round(steps/5*100);
    const descriptions={
      parsed:'教材已导入，接下来确认目录范围，再开始生成课件。',
      directory_confirmed:'目录已确认，正在生成课程资源；完成后可以继续编辑内容。',
      qmd_ready:'正文已整理完成，接下来生成课程资源并制作讲解。',
      resources_review_draft:'资源草稿已生成，审核通过后即可继续制作讲解与发布。',
      resources_ready:'课件内容已就绪，接下来制作讲解，或直接审查发布。'
    };
    const note=descriptions[source.status]||'继续完成这份课件的制作，然后发布到班级。';
    const label=sourceTitle(source)||source.filename||'未命名课程';
    const others=resumeCandidates.length-1;
    const circumference=2*Math.PI*46;
    const dash=(percent/100*circumference).toFixed(1);
    return `<section class="tg-resume-card" aria-label="继续制作">
      <div class="tg-resume-main">
        <span class="tg-resume-pill"><i></i>进行中 · 第 ${steps}/5 步</span>
        <h2>继续：${esc(label)}</h2>
        <p>${esc(note)}</p>
        <div class="tg-resume-actions">
          <button type="button" class="btn white-solid" data-lesson-open="${esc(id)}">继续制作</button>
          <button type="button" class="btn ghost-warm" data-lesson-review="${esc(id)}">去审查与发布</button>
        </div>
      </div>
      <div class="tg-resume-side">
        <div class="tg-resume-ring" role="img" aria-label="完成进度 ${percent}%">
          <svg viewBox="0 0 108 108" aria-hidden="true"><circle class="tg-ring-track" cx="54" cy="54" r="46"/><circle class="tg-ring-fill" cx="54" cy="54" r="46" stroke-dasharray="${dash} ${(circumference-Number(dash)).toFixed(1)}"/></svg>
          <span class="tg-ring-center"><b>${percent}%</b><small>${steps} / 5 步</small></span>
        </div>
        ${others>0?`<small class="tg-resume-more">还有 ${others} 份进行中</small>`:''}
      </div>
    </section>`;
  })();
  const agenda=published.slice(0,3).map(course=>`<li class="tg-agenda-row"><span class="tg-agenda-mark" aria-hidden="true"></span><div><strong>${esc(course.title)}</strong><small>已发布 · ${course.sections} 个小节${course.updated_at?` · 发布于 ${esc(dateText(course.updated_at))}`:''}${course.interactive_ready?'':' · 学生端为旧版互动内容'}</small></div></li>`).join('');
  const pendingRows=classes.filter(c=>c.pending_count>0).map(c=>`<li class="tg-agenda-row"><span class="tg-agenda-mark" aria-hidden="true"></span><div><strong>${esc(c.name)}</strong><small>${c.pending_count} 条历史待审申请</small></div><button type="button" class="text-button" data-requests="${esc(c.id)}">查看 →</button></li>`).join('');
  const resume=inProgress[0],resumeId=resume&&(resume.source_document_id||resume.id);
  return `<div class="tg-home">
  <div class="tg-bento-top${resumeCard?'':' tg-bento-top--solo'}">
    <section class="tg-card tg-hero-card tg-reveal">
      <div class="tg-hero-main">
        <div class="eyebrow">TEACHING · 教学工作台</div>
        <h1>${esc(identity.display_name)}，${inProgress.length?'继续把课上完。':'今天从哪开始？'}</h1>
        <p>${published.length?`已有 ${published.length} 门课程发布到学生端${inProgress.length?`，还有 ${inProgress.length} 份教案正在制作中。`:'。'}`:'创建课堂、导入教材，把教材里的知识变成可以探索的学习体验。'}</p>
        <div class="tg-hero-actions">
          <a class="btn primary" href="#upload">${icon('upload')}制作教学网页</a>
          ${button('创建班级','create-class','','plus')}
          <a class="tg-text-link" href="#lessons">教学网页库 →</a>
        </div>
      </div>
      <div class="tg-kpi-strip">
        <div class="tg-kpi-chip" data-tone="lavender"><span class="tg-kpi-label"><i class="tg-kpi-dot"></i>授课班级</span><b>${classes.length}<small> 个</small></b></div>
        <div class="tg-kpi-chip" data-tone="sky"><span class="tg-kpi-label"><i class="tg-kpi-dot"></i>班级成员</span><b>${count}<small> 人次</small></b></div>
        <div class="tg-kpi-chip" data-tone="coral"><span class="tg-kpi-label"><i class="tg-kpi-dot"></i>待处理申请</span><b>${pending}<small> 条</small></b></div>
        <div class="tg-kpi-chip" data-tone="celadon"><span class="tg-kpi-label"><i class="tg-kpi-dot"></i>已发布课程</span><b>${published.length}<small> 门</small></b></div>
      </div>
    </section>
    ${resumeCard}
  </div>
  <div class="tg-bento-bottom">
    <section class="tg-card tg-recent-card tg-reveal">
      <div class="tg-card-head"><div><h2>最近使用</h2><p>打开已发布的网页，或继续制作草稿。</p></div><a class="tg-text-link" href="#lessons">教学网页库 →</a></div>
      ${recent?`<ul class="tg-ledger">${recent}</ul>`:empty('upload','还没有教材','导入一份 Word 或 PDF 教材，开始制作你的第一份教案。','<a class="btn" href="#upload">导入教材</a>',true)}
    </section>
    <aside class="tg-side-stack">
      <section class="tg-card tg-todo-card tg-reveal">
        <div class="tg-card-head"><h2>需要你处理</h2>${pending?`<span class="badge pending">${pending} 条</span>`:'<span class="badge">暂无待办</span>'}</div>
        ${pendingRows?`<ul class="tg-agenda">${pendingRows}</ul>`:`<p class="tg-muted-note">学生的入班申请会显示在这里；没有待办时，可以先去完善教案。</p>`}
      </section>
      <section class="tg-card tg-published-card tg-reveal">
        <div class="tg-card-head"><h2>${published.length?'已发布到学生端':'准备好你的第一堂课'}</h2></div>
        ${published.length?`<ul class="tg-agenda">${agenda}</ul>${published.length>3?`<a class="text-button" href="#lessons">查看全部 ${published.length} 门课程 →</a>`:''}`:`<ol class="tg-steps"><li><span class="tg-step-number">1</span><div><h3>创建班级</h3><p>填写班级名称与学期。</p></div></li><li><span class="tg-step-number">2</span><div><h3>把班级码交给学生</h3><p>学生输入有效代码后直接加入。</p></div></li><li><span class="tg-step-number">3</span><div><h3>查看班级成员</h3><p>在班级学情中查看真实入班名单。</p></div></li></ol><a href="#classes" class="text-button">进入班级管理 →</a>`}
      </section>
    </aside>
  </div>
</div>`;
}
// 教案台账：状态徽章 + 按三档状态筛选。状态三档由教材制作状态与发布状态合并得出。
function lessonBadge(status){return `<span class="lesson-badge ${status.kind}">${status.label}</span>`;}
// chapters 是整棵大纲树（含各级标题），一级小节才是老师口中的“章节”。
function sectionCount(source){const outline=source.chapters||[];if(!outline.length)return 0;return outline.filter(item=>item.level===1).length||outline.length;}
// 后端 state 是英文枚举，直接显示对老师没有意义，这里翻成中文。
const sourceStatusLabels={parsed:'待确认目录',directory_confirmed:'目录已确认',qmd_ready:'正文已生成',resources_ready:'课程资源已就绪',resources_review_draft:'审核草稿待处理'};
function sourceStatusLabel(source){return sourceStatusLabels[source.status]||'制作中';}
// 教材的课程名取大纲根节点的标题，不显示内部 ID。
function sourceTitle(source){const root=(source.chapters||[])[0];return (root&&root.title)||'未命名课程';}
function savedLessonFilter(){try{const key=localStorage.getItem('jinke-lesson-filter');return ['draft','progress','done'].includes(key)?key:'all';}catch(error){return 'all';}}
async function loadDeletedHistory(force){
  if(lessonState.deletedPending&&!force)return lessonState.deletedPending;
  lessonState.deletedPending=(async()=>{
    try{
      const data=await api('/source-documents?deleted=true');
      lessonState.deleted=Array.isArray(data.items)?data.items:[];
      lessonState.deletedError='';
    }catch(error){
      lessonState.deleted=[];
      lessonState.deletedError=error.message||'删除历史读取失败';
    }finally{lessonState.deletedPending=null;}
  })();
  return lessonState.deletedPending;
}

function publishedLibrary(courses){
  if(lessonState.error)return empty('refresh','暂时无法读取教学网页',esc(lessonState.error),button('重新加载','refresh-lessons','small','refresh'));
  if(!courses.length)return empty('book','还没有发布的教学网页','在制作流程中预览并发布，网页就会出现在这里。','<a class="btn primary" href="#upload">制作教学网页</a>');
  const sourceByCourse=new Map();
  for(const [sid,pub] of lessonState.publicationOf.entries()){if(pub?.course_id)sourceByCourse.set(pub.course_id,sid);}
  return `<div class="published-grid">${courses.map(course=>{
    const matchedSourceId=sourceByCourse.get(course.course_id)||'';
    return `<article class="panel published-page">
    <header><span>${icon('book')}${esc(course.subject||'教学网页')}</span><small>${course.sections} 个小节</small></header>
    <h2>${course.interactive_ready?`<button type="button" data-published-preview="${esc(course.course_id)}" data-published-version="${esc(course.version)}">${esc(course.title)}<span>打开网页 →</span></button>`:esc(course.title)}</h2>
    <footer><small>${course.interactive_ready?'已发布':'旧版课程'} · ${esc(dateText(course.updated_at))}</small>
      <span class="row" style="gap:10px">${matchedSourceId?`<button type="button" class="text-button" data-lesson-studio="${esc(matchedSourceId)}">智慧讲解</button>`:''}<button type="button" class="text-button" data-withdraw="${esc(course.course_id)}" data-withdraw-title="${esc(course.title)}">撤回</button></span></footer>
    </article>`;
  }).join('')}</div>`;
}
const lessonTabSpecs=[['published','已发布网页','celadon','book'],['all','制作记录','sky','layers'],['draft','待制作','apricot','edit'],['progress','制作中','apricot','clock'],['done','已完成','celadon','check'],['deleted','删除历史','coral','refresh']];
function lessonTabIcon(name){return icon(name).replace('class="icon"','class="tg-exp-icon"');}
function lessonCounts(){
  const published=lessonState.courses.filter(course=>course.status==='published').length;
  const counts={published,all:lessonState.sources.length,draft:0,progress:0,done:0};
  lessonState.sources.forEach(source=>{counts[lessonStatusOf(source).key]++;});
  counts.deleted=lessonState.deleted?lessonState.deleted.length:'·';
  return counts;
}
function lessonTabsHtml(){
  const counts=lessonCounts();
  return lessonTabSpecs.map(([key,label,tone,symbol])=>{
    const on=lessonState.filter===key;
    return `<button type="button" class="tg-exp-tab${on?' active':''}" data-lesson-filter="${key}" data-tone="${tone}" aria-pressed="${on}" aria-label="${label}" title="${label}">${lessonTabIcon(symbol)}<span class="tg-exp-label"><span><span class="tg-exp-text">${label}</span></span></span><span class="tg-exp-count">${counts[key]}</span></button>`;
  }).join('');
}
// 只同步标签的选中态与计数，不重写标签节点：键盘焦点留在原按钮上。
function syncLessonTabs(){
  const host=document.querySelector('#lesson-tabs');
  if(!host)return;
  const counts=lessonCounts();
  host.querySelectorAll('[data-lesson-filter]').forEach(button=>{
    const key=button.dataset.lessonFilter,on=key===lessonState.filter;
    button.classList.toggle('active',on);
    button.setAttribute('aria-pressed',String(on));
    const count=button.querySelector('.tg-exp-count');
    if(count&&counts[key]!==undefined)count.textContent=String(counts[key]);
  });
}
function renderLessonBody(){
  const host=document.querySelector('#lesson-library-body');
  if(!host)return;
  host.innerHTML=lessonBody();
}
// 局部刷新：保留页头与标签，只替换列表区域。
function renderLessonLibraryLocal(){
  if(currentPage!=='lessons')return;
  syncLessonTabs();
  renderLessonBody();
}
function lessonLibrary(){
  return pageHead('TEACHING WEB LIBRARY','教学网页库','点击标题查看学生端当前版本。需要修改教案时，请打开制作记录。',button('制作教学网页','goto-upload','primary','plus'))
    +`<div class="lesson-tabs tg-expanding-tabs" id="lesson-tabs" role="tablist" aria-label="教学网页筛选">${lessonTabsHtml()}</div>`
    +`<div id="lesson-library-body">${lessonBody()}</div>`;
}
function lessonBody(){
  const filter=lessonState.filter;
  const published=lessonState.courses.filter(course=>course.status==='published');
  const rows=lessonState.sources.map(source=>{
    const id=source.source_document_id||source.id,status=lessonStatusOf(source),publication=lessonState.publicationOf.get(id);
    return {source,id,status,publication};
  });
  const visible=rows.filter(row=>filter==='all'||row.status.key===filter);
  // 三种空态要分开：读取失败、当前筛选为空、一份教案都还没有。
  const emptyView=lessonState.error
    ? empty('refresh','暂时读不到教案',esc(lessonState.error),button('重新加载','refresh-lessons','small','refresh'))
    : empty('layers','这一档还没有教案',rows.length?'换个状态看看，其他状态里还有教案。':'导入一份 Word 或 PDF 教材，开始制作你的第一份教案。',rows.length?'':`<a class="btn primary" href="#upload">导入教材</a>`);
  const deletedRows=lessonState.deleted||[];
  const deletedError=lessonState.deletedError;
  const deletedTable=deletedError
    ? `<section class="panel">${empty('refresh','暂时读不到删除历史',esc(deletedError),'<button type="button" class="btn" data-lesson-refresh-deleted>重新加载</button>')}</section>`
    : (lessonState.deleted===null
      ? '<section class="panel"><div class="panel-body" aria-busy="true"><div class="skeleton-line" style="width:30%"></div><div class="skeleton-line"></div><div class="skeleton-line"></div></div></section>'
      : deletedRows.length
        ? `<div class="table-wrap"><table><thead><tr><th>已删除课件</th><th>原文件</th><th>制作时间</th><th>操作</th></tr></thead><tbody>${deletedRows.map(item=>{const id=item.source_document_id||item.id||'';const when=dateText(item.created_at||item.parsed_at);return `<tr><td><div class="lesson-name"><span class="lesson-file">${icon('book')}</span><div><strong>${esc(item.chapter_title||item.filename||'未命名课件')}</strong><small>${esc(when!=='—'?'制作于 '+when:'已从教案列表移除')}</small></div></div></td><td><small class="muted">${esc(item.filename||'—')}</small></td><td><small class="muted">${esc(when)}</small></td><td><div class="row"><button type="button" class="btn small" data-lesson-restore="${esc(id)}">恢复课件</button></div></td></tr>`;}).join('')}</tbody></table></div><div class="table-footer"><span>恢复后回到教案列表，学生端需要重新发布后才会出现</span><span>共 ${deletedRows.length} 份</span></div>`
        : `<section class="panel">${empty('layers','还没有删除的课件','删除课件后会进入这里，误删可以随时恢复。','')}</section>`);
  const narratable=source=>['qmd_ready','resources_ready','resources_review_draft'].includes(source.status)||source.latest_word_authoring_job?.status==='succeeded';
  const table=filter==='deleted'?deletedTable:(visible.length?`<div class="table-wrap"><table><thead><tr><th>教案 / 教材</th><th>状态</th><th>小节</th><th>学生端版本</th><th>制作时间</th><th>操作</th></tr></thead><tbody>${visible.map(({source,id,status,publication})=>`<tr><td><div class="lesson-name"><span class="lesson-file">${icon('book')}</span><div><strong>${esc(source.filename||'教材')}</strong><small>${esc(sourceTitle(source))}</small></div></div></td><td>${lessonBadge(status)}</td><td><small class="muted">${sectionCount(source)} 个小节</small></td><td>${publication?.status==='published'?`<span class="badge">已发布 · ${esc(publication.version)}</span>`:publication?.status==='withdrawn'?'<span class="badge pending">已撤回</span>':'<small class="muted">尚未发布</small>'}</td><td><small class="muted">${esc(dateText(source.created_at||source.parsed_at))}</small></td><td><div class="row">${source.generation_evidence?.class_html_import?'<small class="muted">导入网页</small>':`<button type="button" class="btn small" data-lesson-open="${esc(id)}">继续编辑</button>`}${narratable(source)?`<button type="button" class="btn small" data-lesson-studio="${esc(id)}">智慧讲解</button>`:''}${publication?.status==='published'&&publication.interactive_ready?`<button type="button" class="btn small" data-published-preview="${esc(publication.course_id)}" data-published-version="${esc(publication.version)}">打开网页</button>`:''}</div></td></tr>`).join('')}</tbody></table></div><div class="table-footer"><span>按最近更新排序</span><span>共 ${visible.length} 份教案</span></div>`:emptyView);
  return filter==='published'?publishedLibrary(published):`<section class="panel">${table}</section>`;
}
function classManagement(){
  return pageHead('CLASSROOM MANAGEMENT','让每一位同学，走进课堂','创建班级，将专属课程／班级码交给学生。',button('创建班级','create-class','primary','plus'))+
  `<div class="intro-note">${icon('key')}<div><strong>有效代码，即可入班</strong>学生注册并登录后，输入教师发放的代码即可加入，无需审核。班级码有效期为 30 天；重新生成后，旧码立即失效，已加入的学生不受影响。</div></div><div class="between" style="margin-bottom:20px"><h2>我的班级 <small class="muted">${classes.length} 个</small></h2>${button('刷新列表','refresh-classes','small','refresh')}</div>`+
  (classes.length?`<div class="class-grid">${classes.map(c=>`<section class="panel class-card"><div class="between"><span class="tag">授课班级</span><span class="muted">${c.members} 名学生</span></div><h3>${esc(c.name)}</h3><p class="class-meta">${esc(c.term||'未设置学期')}</p><div class="row"><button type="button" class="btn primary small" data-members="${esc(c.id)}">${icon('users')}查看成员</button><button type="button" class="btn small" data-code="${esc(c.id)}">${icon('key')}重新生成班级码</button><button type="button" class="btn tg-btn-danger small" data-delete-class="${esc(c.id)}">${icon('trash')}删除班级</button></div><div class="class-card-footer"><span>学生凭有效代码直接加入</span>${c.pending_count?`<button type="button" class="text-button" data-requests="${esc(c.id)}">历史待审 ${c.pending_count} 条 →</button>`:'<span class="badge">正常授课</span>'}</div></section>`).join('')}</div>`:`<section class="panel">${empty('users','一间新课堂，等待你的命名','创建班级后会生成专属代码，保存并发给你的学生。',button('创建第一个班级','create-class','primary','plus'))}</section>`);
}
function account(){
  return pageHead('ACCOUNT SETTINGS','照顾好你的教学账号','管理登录信息与账号安全。')+`<div class="account-grid"><section class="panel"><div class="panel-heading"><h2>个人信息</h2><span class="tag">教师</span></div><div class="panel-body"><div class="account-identity"><span class="avatar">${esc(Array.from(identity.display_name)[0]||'师')}</span><div><h2>${esc(identity.display_name)}</h2><p class="muted">智商博学 · 教师空间</p></div></div><dl class="detail-list"><dt>登录账号</dt><dd>${esc(identity.login_name)}</dd><dt>当前身份</dt><dd>教师</dd><dt>授课班级</dt><dd>${classes.length} 个</dd><dt>入班方式</dt><dd>学生输入教师发放的有效班级码直接加入</dd></dl></div></section><section class="panel"><div class="panel-heading"><h2>账号安全</h2>${icon('shield')}</div><div class="panel-body"><div class="security-action"><h3>登录密码</h3><p>支持修改密码。密码至少 8 位，包含英文字母和数字。</p>${button('修改密码','change-password','','key')}</div><div class="security-action"><h3>退出当前账号</h3><p>在公用设备完成教学后，记得退出登录。</p>${button('退出登录','logout','','logout')}</div></div></section><section class="panel" id="usage-panel"><div class="panel-heading"><h2>模型服务与用量</h2>${icon('chart')}</div><div class="panel-body"><div id="model-status-section" class="model-status-box"><div class="loading-state"><span class="loading-dot"></span>正在检查模型服务状态…</div></div><div id="usage-summary-section"><div class="loading-state"><span class="loading-dot"></span>正在统计最近 30 天的用量…</div></div></div></section></div>`;
}
async function loadUsage(){
  const body=document.querySelector('#usage-summary-section');
  if(!body)return;
  try{
    const data=await api('/usage/summary?days=30');
    const t=data.totals||{},num=value=>Number(value||0).toLocaleString('zh-CN');
    const warning=data.warning?`<div class="security-action"><h3>用量告警</h3><p>${esc(data.warning.message)}</p></div>`:'';
    const days=(data.by_day||[]).slice(0,7);
    const rows=days.length?`<div class="table-wrap"><table><thead><tr><th>日期</th><th>调用</th><th>输入</th><th>输出</th><th>缓存命中</th><th>合计</th></tr></thead><tbody>${days.map(day=>`<tr><td>${esc(day.day)}</td><td>${num(day.calls)}</td><td>${num(day.input_tokens)}</td><td>${num(day.output_tokens)}</td><td>${num(day.cached_tokens)}</td><td>${num(day.total_tokens)}</td></tr>`).join('')}</tbody></table></div>`:'<p class="muted">最近 30 天还没有记录到模型调用。</p>';
    const limitNote=data.limit?.configured?`告警阈值：每日 ${num(data.limit.daily_token_warning)} tokens`:'未配置告警阈值（服务端可设 USAGE_DAILY_TOKEN_WARNING）';
    body.innerHTML=warning+`<dl class="detail-list"><dt>统计范围</dt><dd>最近 ${esc(String(data.window_days))} 天 · ${data.scope==='tenant'?'全部教师':'仅本人'} · ${num(data.jobs_counted)} 个任务</dd><dt>模型调用</dt><dd>${num(t.calls)} 次</dd><dt>输入 tokens</dt><dd>${num(t.input_tokens)}</dd><dt>输出 tokens</dt><dd>${num(t.output_tokens)}</dd><dt>缓存命中 tokens</dt><dd>${num(t.cached_tokens)}</dd><dt>合计</dt><dd>${num(t.total_tokens)}</dd></dl>`+rows+`<p class="muted">${esc(limitNote)}。用量只统计与告警，不限制任何人的使用。</p>`;
  }catch(error){
    body.innerHTML=`<p class="muted">暂时读不到用量：${esc(error.message)}</p><p><button type="button" class="btn small" id="usage-retry">重试</button></p>`;
    const retry=document.querySelector('#usage-retry');
    if(retry)retry.onclick=()=>{body.innerHTML='<div class="loading-state"><span class="loading-dot"></span>正在统计最近 30 天的用量…</div>';loadUsage();};
  }
}
let modelStatusSequence=0;
const modelStatusLoading='<div class="loading-state"><span class="loading-dot"></span>正在检查模型服务状态…</div>';
function modelStatusView({ready,failed}){
  const badge=ready
    ?`<span class="model-status-badge is-ready" role="img" aria-label="模型可用"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m5 12.6 4.5 4.4L19 7.2"/></svg></span>`
    :`<span class="model-status-badge is-unavailable" role="img" aria-label="模型不可用"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6.5 6.5l11 11M17.5 6.5l-11 11"/></svg></span>`;
  const title=failed?'模型状态检查失败':ready?'模型服务已就绪':'模型服务待配置';
  const description=failed?'暂时无法检查生成服务，请刷新状态后重试。':ready?'模型由教学智能体统一调度 · 已就绪。配置检查不代表模型网络连通性验证。':'模型由教学智能体统一调度 · 待运维配置。完成服务器模型配置后可生成；已有课程仍可编辑、预览和导出。';
  return `<div class="model-status-head"><div class="model-status-main">${badge}<div class="model-status-copy"><strong>${title}</strong><p class="muted">${description}</p></div></div><button type="button" class="btn small" id="model-status-refresh">刷新服务状态</button></div>`;
}
async function loadModelStatus(){
  const section=document.querySelector('#model-status-section');
  if(!section)return;
  const sequence=++modelStatusSequence;
  section.innerHTML=modelStatusLoading;
  let data=null,failed=false;
  try{data=await api('/generation-capabilities');}catch(error){failed=true;}
  if(sequence!==modelStatusSequence)return;
  const target=document.querySelector('#model-status-section');
  if(!target)return;
  const PIPELINE_VERSION='design-review-v1';
  const ready=!failed&&Boolean(data&&(data.default_pipeline_version||data.pipeline_version)===PIPELINE_VERSION&&(data.resource_generation_ready??data.ready)&&(data.qmd_generation_ready??data.ready));
  target.innerHTML=modelStatusView({ready,failed});
  const refresh=target.querySelector('#model-status-refresh');
  if(refresh)refresh.onclick=()=>{loadModelStatus();};
}
function missingPage(unknown=''){return `<section class="page-head"><h1>这个页面不存在</h1><p>${unknown?`没有名为 <code>${esc(unknown)}</code> 的页面。`:''}可能是链接过期或页面已下线；旧版演示预览已随改版下线。</p></section><div class="empty-state"><h3>回到教学工作台</h3><p>从工作台继续备课，或打开教学网页库查看已有课程。</p><a class="btn primary" href="#dashboard">回到工作台</a></div>`;}

function createClass(){
  openDialog('创建一个新班级',`<form id="class-form" class="stack"><label for="class-name">班级名称<input id="class-name" name="name" required maxlength="120" placeholder="例如：经济数据分析 2026 秋季一班"></label><label for="class-term">学期 <small class="muted">选填</small><input id="class-term" name="term" maxlength="60" placeholder="例如：2026–2027 第一学期"></label><p class="muted">创建后会生成课程／班级码，学生凭码直接加入。</p><p class="error-text" id="class-error" role="alert"></p><div class="form-actions"><button type="button" class="btn" data-dialog-close>取消</button><button type="submit" class="btn primary">创建并生成班级码</button></div></form>`);
  document.querySelector('#class-form').onsubmit=async event=>{
    event.preventDefault();const form=event.currentTarget,submit=form.querySelector('[type="submit"]');submit.disabled=true;
    try{const result=await api('/classrooms',{method:'POST',body:Object.fromEntries(new FormData(form))});selectedClass=result.id;const {join_code:discardedCode,...classroom}=result;classes=[classroom,...classes.filter(c=>c.id!==result.id)];showClassCode(result,result.name);await showPage();}
    catch(error){form.querySelector('#class-error').textContent=error.message;submit.disabled=false;}
  };
}
function showClassCode(result,name){
  const code=result.join_code;
  openDialog('班级已准备好',`<p><strong>${esc(name||'你的班级')}</strong></p>${code?`<div class="credential" aria-label="班级码">${esc(code)}</div><div class="row code-actions">${button('复制班级码','copy-code','','copy')}</div>`:'<p class="notice">此请求已处理。代码未保存时，请重新生成班级码。</p>'}<p>将代码交给学生。学生登录后，在“加入班级”中输入有效代码即可加入。</p><p class="muted">${result.expires_at?'有效期至 '+dateText(result.expires_at)+'。':'有效期为 30 天。'}请在关闭窗口前保存此码，关闭后不再显示。</p><p id="copy-status" role="status" class="muted"></p><div class="form-actions"><button type="button" class="btn primary" data-dialog-close>已保存，完成</button></div>`);
  dialogBody.querySelector('[data-action="copy-code"]')?.addEventListener('click',async()=>{try{await navigator.clipboard.writeText(code);document.querySelector('#copy-status').textContent='班级码已复制。';notify('班级码已复制');}catch{document.querySelector('#copy-status').textContent='浏览器未允许复制，请选中上方班级码手动复制。';}});
}
function rotateCode(id){
  const classroom=classes.find(c=>c.id===id);if(!classroom)return;
  openDialog('重新生成班级码',`<p>为 <strong>${esc(classroom.name)}</strong> 生成新码。</p><p class="muted">旧码会立即失效；已经加入的学生与历史申请保留。新码有效期为 30 天。</p><p class="error-text" id="rotate-error" role="alert"></p><div class="form-actions"><button type="button" class="btn" data-dialog-close>取消</button><button type="button" class="btn primary" id="rotate-submit">确认重新生成</button></div>`);
  const errorText=document.querySelector('#rotate-error');
  document.querySelector('#rotate-submit').onclick=async event=>{const submit=event.currentTarget;submit.disabled=true;try{const result=await api('/classrooms/'+encodeURIComponent(id)+'/join-code',{method:'POST',body:{}});showClassCode(result,classroom.name);}catch(error){errorText.textContent=error.message;submit.disabled=false;}};
}
function deleteClass(id){
  const classroom=classes.find(c=>c.id===id);if(!classroom)return;
  openDialog('删除班级',`<p>确认删除 <strong>${esc(classroom.name)}</strong> 吗？</p><p class="muted">删除后，该班级的班级码立即失效，并会从教师班级列表与学生课堂列表中移除（当前 ${Number(classroom.members||0)} 名学生）；已发布课件与历史记录保留。此操作无法撤销。</p><p class="error-text" id="delete-class-error" role="alert"></p><div class="form-actions"><button type="button" class="btn" data-dialog-close>取消</button><button type="button" class="btn tg-btn-danger" id="delete-class-submit">确认删除</button></div>`);
  const errorText=document.querySelector('#delete-class-error');
  document.querySelector('#delete-class-submit').onclick=async event=>{
    const submit=event.currentTarget;submit.disabled=true;
    try{
      await api('/classrooms/'+encodeURIComponent(id),{method:'DELETE'});
      dialog.close();
      await loadClasses();
      await showPage();
      notify(`已删除班级「${classroom.name}」`);
    }catch(error){errorText.textContent=error.message;submit.disabled=false;}
  };
}
async function showRequests(id){
  const classroom=classes.find(c=>c.id===id);if(!classroom)return;
  openDialog('历史入班申请',`<p>${esc(classroom.name)}</p><div class="loading-state">正在加载申请…</div>`);
  const sequence=dialogSequence;
  try{
    const result=await api('/classrooms/'+encodeURIComponent(id)+'/join-requests');
    if(!dialog.open||sequence!==dialogSequence)return;
    const pending=result.items.filter(r=>r.status==='pending');
    dialogBody.innerHTML=`<p class="muted">这里仅处理此前提交的待审申请。现在，学生输入有效班级码后会直接加入。</p><div class="stack">${pending.length?pending.map(r=>`<section class="panel panel-body"><div class="between"><div><h3>${esc(r.display_name)}</h3><small class="muted">${esc(r.student_number||'学生账号')} · ${dateText(r.requested_at)}</small></div><span class="badge pending">待审核</span></div><div class="row" style="margin-top:14px"><button type="button" class="btn primary small" data-decision="approved" data-request="${esc(r.id)}" data-revision="${r.revision_no}">批准入班</button><button type="button" class="btn small" data-decision="rejected" data-request="${esc(r.id)}" data-revision="${r.revision_no}">拒绝申请</button></div></section>`).join(''):'<p>历史申请已全部处理。</p>'}</div><p class="error-text" id="request-error" role="alert"></p>`;
    dialogBody.querySelectorAll('[data-decision]').forEach(b=>{b.onclick=async()=>{dialogBody.querySelectorAll('[data-decision]').forEach(item=>item.disabled=true);try{await api('/classroom-join-requests/'+encodeURIComponent(b.dataset.request)+'/decision',{method:'POST',body:{decision:b.dataset.decision,expected_revision_no:Number(b.dataset.revision),reason:''}});await loadClasses();await showPage();await showRequests(id);}catch(error){document.querySelector('#request-error').textContent=error.message;dialogBody.querySelectorAll('[data-decision]').forEach(item=>item.disabled=false);}};});
  }catch(error){if(dialog.open&&sequence===dialogSequence)dialogBody.innerHTML=`<p class="error-text" role="alert">${esc(error.message)}</p>`;}
}
function changePassword(){
  openDialog('修改登录密码',`<form id="password-form" class="stack"><div class="password-field"><label for="current-password">当前密码</label><input id="current-password" name="current_password" type="password" autocomplete="current-password" required></div><div class="password-field"><label for="new-password">新密码</label><input id="new-password" name="new_password" type="password" autocomplete="new-password" minlength="8" maxlength="128" required></div><small class="muted">至少 8 位，包含英文字母和数字。修改成功后需要重新登录。</small><p class="error-text" id="password-error" role="alert"></p><div class="form-actions"><button type="button" class="btn" data-dialog-close>取消</button><button type="submit" class="btn primary">保存密码</button></div></form>`);
  document.querySelector('#password-form').onsubmit=async event=>{event.preventDefault();const form=event.currentTarget,submit=form.querySelector('[type="submit"]');submit.disabled=true;try{await api('/auth/change-password',{method:'POST',body:Object.fromEntries(new FormData(form))});location.assign('/login?portal=teacher');}catch(error){form.querySelector('#password-error').textContent=error.message;submit.disabled=false;}};
}
function withdrawCourse(courseId,title){
  openDialog('撤回发布版本',`<p>撤回后，学生将无法再从课程列表进入《${esc(title||'该课程')}》。已发布版本不会被删除，需要时可以回到“预览与发布”重新发布。</p><p class="error-text" id="withdraw-error" role="alert"></p><div class="form-actions"><button type="button" class="btn" data-dialog-close>取消</button><button type="button" class="btn primary" id="withdraw-confirm">确认撤回</button></div>`);
  document.querySelector('#withdraw-confirm').onclick=async event=>{
    const confirmButton=event.currentTarget;confirmButton.disabled=true;
    try{
      await api('/teacher/published-courses/'+encodeURIComponent(courseId)+'/withdraw',{method:'POST',body:{}});
      dialog.close();await loadLessons();await showPage();notify('课程已撤回，学生端不再可见。');
    }catch(error){document.querySelector('#withdraw-error').textContent=error.message;confirmButton.disabled=false;}
  };
}
async function action(name,target){
  if(name.startsWith('goto-')){location.hash=name.slice(5);return;}
  if(name==='create-class'){createClass();return;}
  if(name==='change-password'){changePassword();return;}
  if(name==='refresh-members'){await analyticsView.refresh({manual:true});return;}
  if(name==='refresh-classes'){target.disabled=true;try{await loadClasses();await showPage();}finally{target.disabled=false;}return;}
  if(name==='open-deleted-lessons'){await courseFlow.openDeletedSources();return;}
  if(name==='refresh-lessons'){
    target.disabled=true;
    try{await loadLessons();if(currentPage==='lessons')renderLessonLibraryLocal();else await showPage();}
    finally{if(target.isConnected)target.disabled=false;}
    return;
  }
  if(name==='logout'){target.disabled=true;try{await api('/auth/logout',{method:'POST',body:{}});location.assign('/login?portal=teacher');}catch(error){target.disabled=false;throw error;}}
}
content.addEventListener('click',event=>{
  if(currentPage==='studio'){narrationStudio.onClick(event).catch(error=>notify(error.message,true));}
  const lessonButton=event.target.closest('[data-published-preview],[data-lesson-open],[data-lesson-studio],[data-lesson-filter],[data-lesson-restore],[data-lesson-refresh-deleted],[data-lesson-review]');
  const target=event.target.closest('button');if(!target&&!lessonButton)return;
  if(lessonButton?.dataset.lessonStudio){pendingStudioSource=lessonButton.dataset.lessonStudio;location.hash='studio';return;}
  if(lessonButton?.dataset.lessonFilter){
    lessonState.filter=lessonButton.dataset.lessonFilter;
    try{if(!['published','deleted'].includes(lessonState.filter))localStorage.setItem('jinke-lesson-filter',lessonState.filter);}catch(error){}
    syncLessonTabs();
    if(lessonState.filter==='deleted'&&lessonState.deleted===null){
      renderLessonBody();
      loadDeletedHistory().then(()=>{if(currentPage==='lessons'&&lessonState.filter==='deleted')renderLessonLibraryLocal();});
      return;
    }
    renderLessonBody();
    return;
  }
  if(lessonButton?.dataset.lessonRestore){
      lessonButton.disabled=true;
      api('/source-documents/'+encodeURIComponent(lessonButton.dataset.lessonRestore)+'/restore',{method:'POST',body:{}})
        .then(async()=>{await loadLessons();await loadDeletedHistory(true);renderLessonLibraryLocal();notify('课件已恢复，回到教案列表；学生端需要重新发布后才会出现。');})
        .catch(error=>{lessonButton.disabled=false;notify(error.message,true);});
      return;
    }
    if(lessonButton?.dataset.lessonRefreshDeleted){
      const host=document.querySelector('#lesson-library-body');
      if(host)host.innerHTML='<section class="panel"><div class="panel-body" aria-busy="true"><div class="skeleton-line" style="width:30%"></div><div class="skeleton-line"></div><div class="skeleton-line"></div></div></section>';
      loadDeletedHistory(true).then(()=>{if(currentPage==='lessons'&&lessonState.filter==='deleted')renderLessonLibraryLocal();});return;
    }
    if(lessonButton?.dataset.publishedPreview){
      lessonButton.disabled=true;
      courseFlow.openPublished(lessonButton.dataset.publishedPreview,lessonButton.dataset.publishedVersion)
        .catch(error=>notify(error.message,true)).finally(()=>{if(lessonButton.isConnected)lessonButton.disabled=false;});
      return;
    }
  if(lessonButton?.dataset.lessonReview){
      lessonButton.disabled=true;
      courseFlow.open(lessonButton.dataset.lessonReview,'review').catch(error=>{lessonButton.disabled=false;notify(error.message,true);});
      return;
    }
    if(lessonButton?.dataset.lessonOpen){lessonButton.disabled=true;courseFlow.open(lessonButton.dataset.lessonOpen).catch(error=>{lessonButton.disabled=false;notify(error.message,true);});return;}
  if(target.dataset.action)action(target.dataset.action,target).catch(error=>notify(error.message,true));
  else if(target.dataset.analyticsStudent)analyticsView.showStudent(target.dataset.analyticsStudent);
  else if(target.dataset.member&&target.closest('#analytics-assessment-body'))analyticsView.showStudent(target.dataset.member);
  else if(target.dataset.code)rotateCode(target.dataset.code);
  else if(target.dataset.deleteClass)deleteClass(target.dataset.deleteClass);
  else if(target.dataset.members){selectedClass=target.dataset.members;location.hash='analytics';}
  else if(target.dataset.requests)showRequests(target.dataset.requests);
  else if(target.dataset.withdraw)withdrawCourse(target.dataset.withdraw,target.dataset.withdrawTitle);
});
content.addEventListener('change',event=>{if(currentPage==='studio')narrationStudio.onChange(event);if(event.target.id==='class-filter'){selectedClass=event.target.value;showPage().catch(error=>notify(error.message,true));}else if(event.target.id==='analytics-course-filter'){analyticsView.selectCourse(event.target.value).catch(error=>notify(error.message,true));}else if(event.target.id==='analytics-section-filter'){analyticsView.selectSection(event.target.value).catch(error=>notify(error.message,true));}});
content.addEventListener('input',event=>{if(currentPage==='studio')narrationStudio.onInput(event);});
dialogBody.addEventListener('click',event=>{if(event.target.closest('[data-dialog-close]'))dialog.close();});
document.querySelector('#dialog-close').onclick=()=>dialog.close();
dialog.addEventListener('close',()=>{dialogBody.textContent='';});
document.querySelector('#profile-button').onclick=()=>{location.hash='account';};
document.querySelector('#menu-button').onclick=()=>{
  const sidebar=document.querySelector('#sidebar');
  const open=sidebar.classList.toggle('open');
  document.querySelector('#sidebar-scrim').hidden=!open;
  document.querySelector('#menu-button').setAttribute('aria-expanded',String(open));
  syncDrawerInert();
  if(open){const first=sidebar.querySelector('a[href],button:not([disabled])');if(first)first.focus();}
};
document.querySelector('#sidebar-scrim').onclick=()=>closeMenu(true);
document.addEventListener('keydown',event=>{
  if(event.key!=='Escape')return;
  const sidebar=document.querySelector('#sidebar');
  if(sidebar&&sidebar.classList.contains('open'))closeMenu(true);
  else closeMenu();
});
window.addEventListener('hashchange',()=>showPage().catch(error=>notify(error.message,true)));
window.addEventListener('pagehide',()=>{requestFeedback.clear();analyticsView.leave();narrationStudio.leave();videoStudio.leave();});
window.addEventListener('focus',()=>{if(currentPage==='analytics')analyticsView.refresh({background:true});});
document.addEventListener('visibilitychange',()=>{if(!document.hidden&&currentPage==='analytics')analyticsView.refresh({background:true});});
async function boot(){
  try{
    identity=await api('/auth/me');if(identity.role!=='teacher'){location.replace(identity.portal_path);return;}
    document.querySelector('#profile-name').textContent=identity.display_name;document.querySelector('#profile-avatar').textContent=Array.from(identity.display_name)[0]||'师';
    await Promise.all([loadClasses(),courseFlow.restore()]);document.querySelector('#connection-label').textContent='教师空间 · 已连接';await showPage();if(currentPage!=='works')workReview.refreshCount();
  }catch(error){document.querySelector('#connection-label').textContent='连接待恢复';content.innerHTML=`<section class="panel">${empty('refresh','暂时无法打开教师空间',esc(error.message),'<button type="button" class="btn" id="reload-page">重新加载</button>')}</section>`;document.querySelector('#reload-page').onclick=()=>location.reload();}
}
boot();

/* ---------- 体验增强：滚动阴影 / 回到顶部 / 表单校验反馈 / 等待计时 ---------- */
(function enhanceTeacherUx(){
  /* 顶部全局进度条：做课件 / 做视频等长任务跨页面可见 */
  const gp=document.createElement('div');
  gp.id='jinke-global-progress';gp.className='jinke-global-progress';gp.hidden=true;
  gp.innerHTML='<span class="gp-bar"></span><span class="gp-label" role="status" aria-live="polite"></span>';
  document.body.appendChild(gp);
  window.jinkeProgress={
    show(percent,label){
      const value=percent==null?null:Math.max(0,Math.min(100,Number(percent)||0));
      gp.hidden=false;
      gp.classList.toggle('indeterminate',value==null);
      gp.querySelector('.gp-bar').style.width=value==null?'100%':value+'%';
      gp.querySelector('.gp-label').textContent=(label||'处理中')+(value!=null&&value>0?` · ${Math.round(value)}%`:'');
    },
    hide(){gp.hidden=true;}
  };
  const topbar=document.querySelector('.topbar');
  const backTop=document.createElement('button');
  backTop.type='button';backTop.id='jinke-back-top';backTop.className='jinke-back-top';backTop.hidden=true;
  backTop.setAttribute('aria-label','回到顶部');backTop.title='回到顶部';
  backTop.innerHTML='<span aria-hidden="true">↑</span>';
  document.body.appendChild(backTop);
  backTop.addEventListener('click',()=>window.scrollTo({top:0,behavior:'smooth'}));
  window.addEventListener('scroll',()=>{
    const y=window.scrollY||document.documentElement.scrollTop;
    if(topbar)topbar.classList.toggle('scrolled',y>8);
    backTop.hidden=y<420;
  },{passive:true});
  /* 表单即时校验 */
  document.addEventListener('submit',event=>{
    const form=event.target;
    if(!(form instanceof HTMLFormElement))return;
    const fields=[...form.querySelectorAll('input,textarea,select')].filter(field=>!field.disabled&&field.willValidate&&!field.checkValidity());
    if(!fields.length)return;
    event.preventDefault();
    fields.forEach(field=>field.closest('label')?.classList.add('field-invalid'));
    const first=fields[0];
    first.focus({preventScroll:false});
    notify(first.validationMessage||'请检查表单填写',true);
  },true);
  document.addEventListener('input',event=>{
    const label=event.target.closest?.('.field-invalid');
    if(label)label.classList.remove('field-invalid');
  });
  /* 原生校验拦截：invalid 事件（submit 事件在原生校验失败时不会触发） */
  document.addEventListener('invalid',event=>{
    const field=event.target;
    if(!(field instanceof HTMLElement))return;
    field.closest('label')?.classList.add('field-invalid');
    notify(field.validationMessage||'请检查表单填写',true);
  },true);
  /* 等待计时：所有等待提示显示已用时间
     - 同一任务跨轮询/重渲染保持同一个起点，不归零、不回跳；
     - 预计等待做全局平滑，避免每次刷新重新计算导致数字乱跳；
     - 只给最外层等待容器挂一个计时，避免重复显示。 */
  setInterval(()=>{
    const waiters=[...document.querySelectorAll('.waiting-feedback,.task-wait')]
      .filter(el=>!el.parentElement?.closest('.waiting-feedback,.task-wait'));
    if(!waiters.length){window.__jinkeWaitStartedAt=null;return;}
    waiters.forEach(el=>{
      const parentStart=Number(el.dataset.startedAt||el.closest('[data-started-at]')?.dataset.startedAt||0);
      let timer=el.querySelector('.wait-elapsed');
      if(!timer){
        timer=document.createElement('span');timer.className='wait-elapsed';
        el.appendChild(timer);
      }
      const started=parentStart||Number(timer.dataset.start)||window.__jinkeWaitStartedAt||Date.now();
      if(!window.__jinkeWaitStartedAt)window.__jinkeWaitStartedAt=started;
      timer.dataset.start=String(started);
      const seconds=Math.max(0,Math.floor((Date.now()-started)/1000));
      let label=seconds>=60?`已用 ${Math.floor(seconds/60)} 分 ${seconds%60} 秒`:`已用 ${seconds} 秒`;
      const bar=el.querySelector('progress[max][value]');
      let estimate=null,done=0,total=0;
      if(bar){
        total=Number(bar.getAttribute('max'));done=Number(bar.getAttribute('value'));
        if(total>0){
          const cache=window.__jinkeWaitEstimate||(window.__jinkeWaitEstimate={});
          if(cache.start!==started){cache.start=started;cache.value=0;}
          if(done>=2&&seconds>=15&&done<total){
            const raw=Math.max(1,Math.round(seconds/done*(total-done)));
            const prev=Number(cache.value||0);
            estimate=prev?Math.round(prev*0.6+raw*0.4):raw;
            cache.value=estimate;
          }
          if(!estimate)label+=`（${done}/${total}）`;
        }
      }
      if(estimate!=null)label+=` · 预计还需约 ${estimate>=60?`${Math.floor(estimate/60)} 分钟`:`${estimate} 秒`}（${done}/${total}）`;
      else if(seconds>=45)label+=' · 比平时久一些，仍在处理…';
      timer.textContent=label;
    });
    document.querySelectorAll('[data-job-timer]').forEach(el=>{
      const start=Number(el.dataset.start||0);if(!start)return;
      const seconds=Math.max(0,Math.floor((Date.now()-start)/1000));
      const base=seconds>=60?`已用 ${Math.floor(seconds/60)} 分 ${seconds%60} 秒`:`已用 ${seconds} 秒`;
      el.textContent=base+(el.dataset.percent?` · ${el.dataset.percent}%`:'');
    });
  },1000);
})();
/* 快捷键帮助（按 ? 打开） */
document.addEventListener('keydown',event=>{
  if(event.key!=='?'||event.metaKey||event.ctrlKey||event.altKey)return;
  const target=event.target;
  if(target&&target.closest&&target.closest('input,textarea,select,[contenteditable="true"]'))return;
  if(document.querySelector('dialog[open]'))return;
  event.preventDefault();
  openDialog('快捷键与操作提示',`<div class="shortcut-list">
    <div class="shortcut-row"><kbd>Ctrl / ⌘</kbd><kbd>K</kbd><span>打开快速跳转（命令面板）</span></div>
    <div class="shortcut-row"><kbd>?</kbd><span>打开这个快捷键说明</span></div>
    <div class="shortcut-row"><kbd>Esc</kbd><span>关闭弹窗或命令面板</span></div>
    <div class="shortcut-row"><kbd>↑</kbd><kbd>↓</kbd><span>在命令面板中移动选择</span></div>
    <div class="shortcut-row"><kbd>Enter</kbd><span>在命令面板中跳到选中页面</span></div>
    <p class="muted">提示：左侧导航可以点击右上角箭头收起；表单提交前会做即时校验。</p></div>`);
});
/* 网络断开 / 恢复提示 */
window.addEventListener('offline',()=>{notify('网络已断开，连接恢复前操作可能失败。',true);const label=document.getElementById('connection-label');if(label)label.textContent='连接已断开';});
window.addEventListener('online',()=>{notify('网络已恢复，可以继续操作。');const label=document.getElementById('connection-label');if(label)label.textContent='教师空间 · 已连接';});

initSidebar();
