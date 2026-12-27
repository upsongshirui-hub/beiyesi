// Trusted gallery shell. Bundle files always open in an opaque origin, including from a shared preview link.
const el = (tag, text) => { const n=document.createElement(tag); if (text != null) n.textContent=text; return n; };
const $ = id => document.getElementById(id);
const types = {html:'网页',htm:'网页',ipynb:'笔记本',pdf:'PDF',csv:'表格',tsv:'表格',xlsx:'表格',docx:'文档',md:'说明',png:'图片',jpg:'图片',jpeg:'图片',gif:'图片',webp:'图片',svg:'图片',mp4:'视频',webm:'视频'};
const code = new Set('py js mjs ts tsx jsx css r sql json geojson yaml yml toml ini txt xml sh log markdown tex'.split(' '));
const size = x => x < 1024 ? `${x} B` : x < 1048576 ? `${Math.ceil(x/1024)} KiB` : `${(x/1048576).toFixed(1)} MiB`;
function frame(url,title,active=false) {
  const n=el('iframe'); n.sandbox=active ? 'allow-scripts allow-popups allow-forms allow-modals allow-downloads' : ''; n.title=title; n.referrerPolicy='no-referrer'; n.allow='fullscreen'; n.src=url; return n;
}
function link(url,text,download=false) { const a=el('a',text); a.href=url; a.rel='noopener noreferrer'; a.referrerPolicy='no-referrer'; if(download) a.download=''; else a.target='_blank'; return a; }
function tree(files,select,entry) {
  const root={dirs:new Map(),files:[]};
  for(const f of files){const parts=f.path.split('/'); let d=root; for(const p of parts.slice(0,-1)){ if(!d.dirs.has(p))d.dirs.set(p,{dirs:new Map(),files:[]}); d=d.dirs.get(p); }d.files.push([parts.at(-1),f]);}
  function append(d,parent,prefix='') {
    for(const [name,sub] of [...d.dirs].sort(([a],[b])=>a.localeCompare(b,'zh-CN'))){const node=el('details');node.open=entry.startsWith(prefix+name+'/');node.append(el('summary',name));append(sub,node,prefix+name+'/');parent.append(node);}
    for(const [name,f] of d.files.sort(([a],[b])=>a.localeCompare(b,'zh-CN'))){const ext=name.split('.').pop().toLowerCase();const b=el('button'); b.type='button'; b.className='file-choice'; b.dataset.path=f.path; b.title=f.path;b.append(el('small',types[ext]||(code.has(ext)?'代码':'文件')),el('span',name),el('small',size(f.size)));b.onclick=()=>select(f);parent.append(b);}
  }
  const n=el('div');append(root,n);return n;
}
export async function bundleView(id, token='') {
  const endpoint=token?`/works-info/${encodeURIComponent(token)}`:`/api/v1/public/gallery/${encodeURIComponent(id)}/bundle`;
  const response=await fetch(endpoint,{credentials:'omit',cache:'no-store',referrerPolicy:'no-referrer'});
  if(!response.ok) {if(!token && response.status===404)return false;throw new Error(String(response.status));}
  const data=await response.json(); if(!Array.isArray(data.files)||!data.base||!data.entry)return false;
  const base=new URL(data.base,location.origin);
  if(base.origin!==location.origin||!base.pathname.startsWith('/works/'))throw new Error('Bad base');
  const fileURL=(p,mode='')=>{const u=new URL(base);u.pathname=base.pathname.replace(/\/?$/,'/')+p.split('/').map(encodeURIComponent).join('/'); if(mode) u.searchParams.set(mode,'1');return u.href;};
  const archive=data.archive && new URL(data.archive,location.origin); const published= !token;
  const main=$('frame'),tools=$('tools'),panel=$('bundle-files'),tabs=$('bundle-tabs');
  const title=data.title || data.metadata?.title || '学生作品';document.title=`${title} · 智商博学作业展示`;$('title').textContent=title;$('meta').textContent=published?'学生作品 · 内容由作者提供':'审核前预览 · 仅展示可公开的文件';
  if(data.author || data.className) $('meta').append(el('span',[data.author,data.className].filter(Boolean).join(' · ')));
  const domains=(data.domains||[]).map(d=>typeof d==='string'?d:d.domain).filter(Boolean);
  if(domains.length)$('meta').append(el('span',`实时数据${data.paused?'（已暂停）':''} · 内容来自 ${domains.join('、')}，未经逐条审核`));
  $('back').href=published?`/assignments?work=${encodeURIComponent(id)}`:'/assignments';
  tools.hidden=false; tabs.hidden=false; $('download').hidden=true;
  if(archive && archive.origin===location.origin){const dl=$('download'); dl.href=archive.href; dl.hidden=false; dl.querySelector('.label').textContent='下载全部 ZIP'; dl.setAttribute('aria-label','下载全部 ZIP');}
  const entryUrl=!token&&data.legacy?`/api/v1/public/gallery/${encodeURIComponent(id)}/content`:fileURL(data.entry);
  $('newtab').href=entryUrl; $('newtab').referrerPolicy='no-referrer'; $('full').onclick=()=>($('bundle-tree-tab').getAttribute('aria-selected')==='true'?panel:main).requestFullscreen?.().catch(()=>{});
  $('bundle-tree-tab').textContent=`全部文件（${data.files.length}）`;
  $('bundle-notes').hidden=!data.notes;$('bundle-notes').textContent=data.notes||'';
  const entryFrame=frame(entryUrl,`主展示：${data.entry}`,true);
  const indicator=el('div','正在加载作品…');indicator.className='loading work-entry-loading';indicator.setAttribute('role','status');
  entryFrame.addEventListener('load',()=>indicator.remove(),{once:true});
  main.replaceChildren(indicator,entryFrame);
  const shown=$('file-viewer'),label=$('file-name'),list=$('bundle-tree'); let initialized=false;
  function select(f){
    list.querySelector('[aria-current]')?.removeAttribute('aria-current');for(const b of list.querySelectorAll('button'))if(b.dataset.path===f.path){b.setAttribute('aria-current','true');break;}
    const ext=f.path.split('.').pop().toLowerCase();label.textContent=f.path;const down=$('file-download');down.href=fileURL(f.path,'download');down.download='';
    const raw=fileURL(f.path), viewed=fileURL(f.path,'view'); let n;
    if(ext==='pdf'){n=el('p','PDF 使用浏览器内置阅读器。 ');n.append(link(raw,'在新标签页打开 PDF'));}
    else if(ext==='mp4'||ext==='webm'){n=el('video');n.controls=true;n.preload='metadata';n.src=raw;}
    else if(['png','jpg','jpeg','gif','webp'].includes(ext)){n=el('img');n.alt=f.path;n.src=raw;}
    else if(types[ext]||code.has(ext)){n=frame(viewed,f.path,['htm','html','ipynb'].includes(ext));}
    else{n=el('p','此格式没有在线查看器。 ');n.append(link(fileURL(f.path,'download'),'下载原文件',true));}
    shown.replaceChildren(n);
  }
  list.replaceChildren(tree(data.files,select,data.entry));
  function switchTab(files){main.hidden=files;panel.hidden=!files;$('bundle-main-tab').setAttribute('aria-selected',String(!files));$('bundle-tree-tab').setAttribute('aria-selected',String(files));if(files&&!initialized){select(data.files.find(f=>f.path===data.entry)||data.files[0]);initialized=true;}}
  $('bundle-main-tab').onclick=()=>switchTab(false);$('bundle-tree-tab').onclick=()=>switchTab(true);return true;
}
