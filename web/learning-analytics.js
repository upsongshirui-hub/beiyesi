const escapeHtml = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
export function activityTime(value) {
  if (!value) return '尚无学习记录';
  const date = new Date(/(?:Z|[+-]\d\d:\d\d)$/.test(value) ? value : value + 'Z');
  return Number.isNaN(date.getTime()) ? '时间不可用' : date.toLocaleString('zh-CN', {month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit',second:'2-digit'});
}
function relativeTime(value) {
  if (!value) return '尚未开始';
  const date = new Date(/(?:Z|[+-]\d\d:\d\d)$/.test(value) ? value : value + 'Z');
  if (Number.isNaN(date.getTime())) return '时间不可用';
  const diff = Math.max(0, Date.now() - date.getTime());
  const minute = 60000, hour = 60 * minute, day = 24 * hour;
  if (diff < minute) return '刚刚';
  if (diff < hour) return Math.floor(diff / minute) + ' 分钟前';
  if (diff < day) return Math.floor(diff / hour) + ' 小时前';
  if (diff < 7 * day) return Math.floor(diff / day) + ' 天前';
  return date.toLocaleDateString('zh-CN', { month: 'numeric', day: 'numeric' });
}
export function readingProgress(item) {
  if (!item.total) return '<span class="muted">暂无已发布内容</span>';
  const percent = Math.max(0, Math.min(100, Number(item.percent) || 0));
  return `<div class="student-progress"><span class="progress-track" role="progressbar" aria-label="阅读完成率" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${percent}"><i style="width:${percent}%"></i></span><strong>${percent}%</strong></div><small class="muted">${item.completed}/${item.total} 小节已读</small>`;
}
export function studentReadingDetail(member) {
  return `<p class="muted">${escapeHtml(member.student_number || '学生账号')} · 当前筛选范围 · ${escapeHtml(activityTime(member.updated_at))}</p>${member.courses.map(course => `<section class="analytics-detail-course"><h3>${escapeHtml(course.title)}</h3>${readingProgress(course)}${course.has_previous_version ? '<p class="muted">此学生有旧发布版本记录；这里仅统计当前版本。</p>' : ''}<ul class="analytics-section-list">${course.sections.map(section => `<li><span>${escapeHtml(section.title)}</span><span class="badge${section.completed ? '' : ' pending'}">${section.completed ? '已读' : '未读'}</span></li>`).join('')}</ul>${course.current_section ? `<p class="muted">最近阅读位置：${escapeHtml(course.current_section)}</p>` : ''}</section>`).join('') || '<p>尚无发布到此班级的课程。</p>'}<p class="muted">已读表示学生已标记完成阅读，不等同于测验通过或知识掌握。</p>`;
}

const DISTRIBUTION_PAGE_SIZE = 12;
export function readingDistributionGroups(result, {search='', completion='all', pages=new Map()}={}) {
  const catalog=new Map((result.courses||[]).map(course=>[String(course.id),course]));
  const owners=new Map();
  for(const course of result.courses||[])for(const section of course.sections||[])owners.set(String(section.id),String(course.id));
  const grouped=new Map(), keyword=search.trim().toLocaleLowerCase('zh-CN');
  for(const section of result.sections||[]){
    const id=String(section.course_id||owners.get(String(section.section_id))||`title:${section.course_title||'未命名课程'}`);
    if(!grouped.has(id))grouped.set(id,{id,key:JSON.stringify([id,catalog.get(id)?.version??null]),title:section.course_title||catalog.get(id)?.title||'未命名课程',items:[]});
    grouped.get(id).items.push(section);
  }
  return Array.from(grouped.values(),group=>{
    const completed=group.items.reduce((sum,section)=>sum+Number(section.completed||0),0);
    const total=group.items.reduce((sum,section)=>sum+Number(section.total||0),0);
    const matches=group.items.filter(section=>{
      if(keyword&&!String(section.title||'').toLocaleLowerCase('zh-CN').includes(keyword))return false;
      if(completion==='all')return true;
      if(!(Number(section.total)>0))return false;
      if(completion==='low')return Number(section.percent)<40;
      if(completion==='incomplete')return Number(section.completed)<Number(section.total);
      if(completion==='complete')return Number(section.completed)>=Number(section.total);
      return true;
    });
    const count=Math.max(1,Math.ceil(matches.length/DISTRIBUTION_PAGE_SIZE));
    const page=Math.max(1,Math.min(count,Math.floor(Number(pages.get(group.key))||1)));
    return {id:group.id,key:group.key,title:group.title,totalSections:group.items.length,matchedSections:matches.length,
      completed,total,percent:total?Math.round(completed/total*100):null,page,pages:count,
      sections:matches.slice((page-1)*DISTRIBUTION_PAGE_SIZE,page*DISTRIBUTION_PAGE_SIZE)};
  });
}

export function createLearningAnalytics({api, content, openDialog, icon, pageHead, button, empty,
  schedule=setTimeout, cancel=clearTimeout, visible=()=>document.visibilityState !== 'hidden'}) {
  let classroom, courseId='', sectionId='', data=null, timer=null, generation=0, active=false, busy=false;
  const distribution={search:'',completion:'all',pages:new Map(),open:new Map()};
  let distributionHtml='';
  const node = id => content.querySelector('#'+id);
  function status(text, error=false) {
    const label=node('analytics-sync-label');
    if(label){label.textContent=text;label.className=error?'error-text':'muted';}
  }
  function leave() {active=false;generation++;cancel(timer);timer=null;busy=false;data=null;}
  async function mount(selectedClass, classSelector) {
    const sameClass=classroom?.id===selectedClass?.id;
    leave();classroom=selectedClass;active=true;
    if(!sameClass){courseId='';sectionId='';resetDistribution();}
    distributionHtml='';
    const metric=(id,title,symbol,hint)=>`<section class="panel metric"><span class="metric-icon">${icon(symbol)}</span><div class="metric-body"><div class="metric-name">${title}</div><div class="metric-num" id="${id}">—</div><div class="metric-hint" id="${id}-hint">${hint||''}</div></div></section>`;
    content.innerHTML=pageHead('LEARNING INSIGHTS','看见每一步学习',classroom?`${escapeHtml(classroom.name)} · ${escapeHtml(classroom.term||'班级学习概览')}`:'创建班级，邀请学生一起学习。',button('管理班级','goto-classes','','users'))+
      `<div class="filters analytics-filters">${classSelector}<select id="analytics-course-filter" aria-label="选择课程" disabled><option>正在读取课程…</option></select><select id="analytics-section-filter" aria-label="选择小节" disabled><option>先选择课程</option></select></div><p id="analytics-sync-label" class="muted" role="status" aria-live="polite">正在读取学习记录…</p><div class="metrics">${metric('analytics-member-count','班级人数','users','已加入班级')}${metric('analytics-completion','阅读完成率','book','')}${metric('analytics-started','已开始阅读','clock','')}${metric('analytics-finished','已读完当前范围','check','')}</div>
      <div class="analytics-charts">
        <section class="chart-card"><div class="chart-head"><h3>学习状态分布</h3><span id="analytics-chart-donut-note" class="chart-note"></span></div><div id="analytics-chart-donut" class="chart-body"></div></section>
        <section class="chart-card"><div class="chart-head"><h3>各小节已读人数</h3><span id="analytics-chart-bars-note" class="chart-note"></span></div><div id="analytics-chart-bars" class="chart-body chart-scroll"></div></section>
        <section class="chart-card"><div class="chart-head"><h3>章节完成度曲线</h3><span id="analytics-chart-line-note" class="chart-note"></span></div><div id="analytics-chart-line" class="chart-body"></div></section>
      </div>
      <section class="panel analytics-progress-panel"><div class="panel-heading"><div><h2>学生学习进度</h2><p class="panel-heading-note">学生标记已读后同步；每 15 秒自动刷新。</p></div><div class="analytics-tools"><input id="analytics-search" type="search" placeholder="搜索学生姓名或账号" aria-label="搜索学生"><select id="analytics-sort" aria-label="排序方式"><option value="progress">按进度排序</option><option value="recent">按最近学习</option><option value="name">按姓名排序</option></select>${button('刷新','refresh-members','small','refresh')}</div></div><div class="table-wrap"><table><thead><tr><th>学生</th><th>阅读进度</th><th>最近阅读位置</th><th>最近学习</th><th>明细</th></tr></thead><tbody id="student-rows"><tr><td colspan="5"><div class="loading-state">正在读取学习数据…</div></td></tr></tbody></table></div><div class="table-footer"><span id="member-count"></span><span id="analytics-last-sync"></span></div></section>
      <section class="panel analytics-distribution-panel"><div class="panel-heading"><div><h2>小节阅读分布</h2><p class="panel-heading-note">按课程展开，每页 12 项；悬停标题可查看完整名称。</p></div></div><div class="analytics-distribution-tools"><label>查找小节<input id="analytics-dist-search" type="search" placeholder="搜索小节标题"></label><label>阅读完成情况<select id="analytics-dist-filter"><option value="all">全部小节</option><option value="low">完成率低于 40%</option><option value="incomplete">未全部读完</option><option value="complete">全部已读</option></select></label><button type="button" class="btn small" id="analytics-dist-reset">清除筛选</button><p class="muted">仅筛选本区域，上方学情统计不变。</p></div><p id="analytics-dist-summary" class="muted analytics-distribution-summary" role="status" aria-live="polite"></p><div id="analytics-sections" class="panel-body analytics-distribution analytics-distribution-groups"></div></section><details class="analytics-scope-details"><summary>统计范围与口径说明</summary><div class="analytics-scope"><p>仅统计发布到当前班级的课程，以及学生在此班级、当前发布版本中的阅读记录。公开课程与其他班级单独记录。</p><p>阅读完成率＝已读小节数 ÷ 应读小节数；全部课程按小节数量加权汇总。</p><p>更新发布版本后，旧版记录保留，当前版本重新统计。已读不代表掌握。</p><p>课内练习反馈、Python 运行和实验操作尚未计入学情统计。</p></div></details>`;
    const searchBox=node('analytics-search'), sortBox=node('analytics-sort');
    if(searchBox)searchBox.oninput=()=>{ui.search=searchBox.value;if(lastResult)renderRows(lastResult);};
    if(sortBox)sortBox.onchange=()=>{ui.sort=sortBox.value;if(lastResult)renderRows(lastResult);};
    syncDistributionControls();
    node('analytics-dist-search').oninput=()=>changeDistribution(node('analytics-dist-search').value,distribution.completion);
    node('analytics-dist-filter').onchange=()=>changeDistribution(distribution.search,node('analytics-dist-filter').value);
    node('analytics-dist-reset').onclick=()=>changeDistribution('','all');
    node('analytics-sections').onclick=event=>{
      const target=event.target.closest('[data-dist-action]');
      if(!target||target.disabled||!data)return;
      const group=readingDistributionGroups(data,distribution).find(group=>group.key===target.dataset.distGroup);
      if(!group)return;
      if(target.dataset.distAction==='toggle')distribution.open.set(group.key,!distribution.open.get(group.key));
      else if(target.dataset.distAction==='previous')distribution.pages.set(group.key,Math.max(1,group.page-1));
      else if(target.dataset.distAction==='next')distribution.pages.set(group.key,Math.min(group.pages,group.page+1));
      renderDistribution(data);
    };
    if(!classroom){
      node('student-rows').innerHTML=`<tr><td colspan="5">${empty('users','你的课堂，即将开始','创建班级并分享班级码，学生加入后会出现在这里。',button('创建第一个班级','create-class','primary','plus'))}</td></tr>`;
      node('analytics-course-filter').innerHTML='<option>尚无班级</option>';status('请先创建班级。');return;
    }
    await refresh();
  }
  let lastResult = null;
  const ui = { search: '', sort: 'progress' };
  function resetDistribution(){
    distribution.search='';distribution.completion='all';distribution.pages.clear();distribution.open.clear();distributionHtml='';
  }
  function syncDistributionControls(){
    const search=node('analytics-dist-search'), filter=node('analytics-dist-filter');
    if(search&&search.value!==distribution.search)search.value=distribution.search;
    if(filter&&filter.value!==distribution.completion)filter.value=distribution.completion;
    const reset=node('analytics-dist-reset');if(reset)reset.disabled=!distribution.search&&distribution.completion==='all';
  }
  function changeDistribution(search,completion){
    distribution.search=search;distribution.completion=completion;distribution.pages.clear();
    syncDistributionControls();
    if(data){
      if(search.trim()||completion!=='all')for(const group of readingDistributionGroups(data,distribution)){
        if(group.matchedSections)distribution.open.set(group.key,true);
      }
      renderDistribution(data);
    }
  }
  function renderDistribution(result){
    const groups=readingDistributionGroups(result,distribution),keys=new Set(groups.map(group=>group.key));
    for(const map of [distribution.pages,distribution.open])for(const key of map.keys())if(!keys.has(key))map.delete(key);
    const filtered=Boolean(distribution.search.trim()||distribution.completion!=='all');
    const shown=groups.filter(group=>group.matchedSections);
    node('analytics-dist-summary').textContent=groups.length
      ? `${filtered?'筛选结果：':''}共 ${shown.reduce((sum,group)=>sum+group.matchedSections,0)} / ${result.sections.length} 项 · ${shown.length} 门课程`
      : '暂无可统计的小节';
    const html=shown.length?shown.map((group,index)=>{
      if(!distribution.open.has(group.key))distribution.open.set(group.key,Boolean(courseId||groups.length===1));
      distribution.pages.set(group.key,group.page);
      const open=distribution.open.get(group.key),panelId='analytics-dist-group-'+index;
      const overview=group.percent===null?'暂无学生':`整体阅读完成率 ${group.percent}%`;
      return `<section class="analytics-dist-course"><h3><button type="button" class="analytics-dist-toggle" data-dist-action="toggle" data-dist-group="${escapeHtml(group.key)}" aria-expanded="${open}" aria-controls="${panelId}"><span class="analytics-dist-chevron" aria-hidden="true">${open?'▾':'▸'}</span><span class="analytics-dist-course-title">${escapeHtml(group.title)}</span><span class="analytics-dist-course-note">共 ${group.totalSections} 项 · ${overview}</span></button></h3><div id="${panelId}"${open?'':' hidden'}>${open?`<div class="analytics-dist-items">${group.sections.map(section=>{
        const percent=Math.max(0,Math.min(100,Math.round(Number(section.percent)||0)));
        const tone=percent>=80?'high':percent>=40?'mid':'low';
        return `<div class="analytics-dist-row"><div class="analytics-dist-head"><strong title="${escapeHtml(section.title)}">${escapeHtml(section.title)}</strong><span>${section.completed}/${section.total} 人已读</span></div><div class="analytics-dist-bar"><i class="${tone}" style="width:${percent}%"></i></div><div class="analytics-dist-foot"><small>${Number(section.total)>0?`完成 ${percent}%`:'暂无学生'}</small></div></div>`;
      }).join('')}</div><div class="analytics-dist-pagination"><span>${filtered?`匹配 ${group.matchedSections} / ${group.totalSections} 项`:`共 ${group.totalSections} 项`} · 第 ${group.page} / ${group.pages} 页</span><div><button type="button" class="btn small" data-dist-action="previous" data-dist-group="${escapeHtml(group.key)}" aria-label="${escapeHtml(group.title)}：上一页" aria-controls="${panelId}"${group.page===1?' disabled':''}>上一页</button><button type="button" class="btn small" data-dist-action="next" data-dist-group="${escapeHtml(group.key)}" aria-label="${escapeHtml(group.title)}：下一页" aria-controls="${panelId}"${group.page===group.pages?' disabled':''}>下一页</button></div></div>`:''}</div></section>`;
    }).join(''):`<p class="muted analytics-dist-empty">${groups.length?'没有符合条件的小节，可调整关键词或点击“清除筛选”。':'暂无发布到此班级的课程，请到“预览与发布”选择此班级。'}</p>`;
    if(html===distributionHtml)return;
    const host=node('analytics-sections');
    const focus=typeof document!=='undefined'?document.activeElement:null;
    const focusData=focus&&host.contains?.(focus)?{...focus.dataset}:null;
    distributionHtml=html;host.innerHTML=html;
    if(focusData){
      const buttons=Array.from(host.querySelectorAll('[data-dist-action]'));
      const sameGroup=buttons.filter(button=>button.dataset.distGroup===focusData.distGroup&&!button.disabled);
      const next=sameGroup.find(button=>button.dataset.distAction===focusData.distAction)
        ||sameGroup.find(button=>button.dataset.distAction!=='toggle')
        ||sameGroup[0]||buttons.find(button=>button.dataset.distAction==='toggle');
      next?.focus({preventScroll:true});
    }
  }
  function memberState(member) {
    if (member.total && member.completed >= member.total) return { label: '已完成', kind: 'done' };
    if (member.updated_at || member.completed) return { label: '学习中', kind: 'active' };
    return { label: '未开始', kind: 'idle' };
  }
  function renderRows(result) {
    const keyword = ui.search.trim().toLowerCase();
    let items = result.items.filter(member => !keyword || String(member.display_name || '').toLowerCase().includes(keyword) || String(member.student_number || '').toLowerCase().includes(keyword));
    if (ui.sort === 'progress') items = items.slice().sort((a, b) => (Number(b.percent) || 0) - (Number(a.percent) || 0));
    else if (ui.sort === 'recent') items = items.slice().sort((a, b) => String(b.updated_at || '').localeCompare(String(a.updated_at || '')));
    else items = items.slice().sort((a, b) => String(a.display_name || '').localeCompare(String(b.display_name || ''), 'zh-CN'));
    node('member-count').textContent = keyword ? `搜索到 ${items.length} / ${result.items.length} 位学生` : `${result.items.length} 位班级成员 · 累计已读 ${result.summary.completed_sections}/${result.summary.total_sections} 小节`;
    node('student-rows').innerHTML = items.length ? items.map(member => {
      const state = memberState(member);
      const location = member.current_section ? escapeHtml(member.current_section) : '<span class="muted">尚未开始阅读</span>';
      return `<tr><td><div class="student"><span class="student-avatar">${escapeHtml(Array.from(member.display_name)[0] || '生')}</span><div class="analytics-student-main"><strong>${escapeHtml(member.display_name)}</strong><small>${escapeHtml(member.student_number || '学生账号')}</small></div><span class="analytics-state ${state.kind}">${state.label}</span></div></td><td>${readingProgress(member)}${member.has_previous_version && !member.updated_at ? '<small class="muted">有旧版记录，当前版本尚未阅读</small>' : ''}</td><td class="analytics-reading-location">${location}${member.current_course ? `<small class="muted">${escapeHtml(member.current_course)}</small>` : ''}</td><td class="analytics-time" title="${escapeHtml(activityTime(member.updated_at))}">${escapeHtml(relativeTime(member.updated_at))}</td><td><button type="button" class="text-button analytics-detail" data-analytics-student="${escapeHtml(member.member_id)}">明细 <span aria-hidden="true">→</span></button></td></tr>`;
    }).join('') : `<tr><td colspan="5">${result.items.length ? empty('refresh', '没有匹配的学生', '换个关键词试试，或清空搜索查看全部成员。', '') : empty('users', '等待第一位同学', '学生加入班级后即可查看阅读进度。', button('管理班级', 'goto-classes'), true)}</td></tr>`;
  }
  function chartPlaceholder(text) {
    return `<div class="chart-empty">${text}</div>`;
  }
  function renderCharts(result) {
    const donut = node('analytics-chart-donut');
    const bars = node('analytics-chart-bars');
    const line = node('analytics-chart-line');
    const donutNote = node('analytics-chart-donut-note');
    const barsNote = node('analytics-chart-bars-note');
    const lineNote = node('analytics-chart-line-note');
    const items = result.items || [];
    const sections = result.sections || [];
    // 环形图：已完成 / 学习中 / 未开始
    if (donut) {
      if (!items.length) {
        donut.innerHTML = chartPlaceholder('学生加入班级后显示');
        if (donutNote) donutNote.textContent = '';
      } else {
        const counts = { done: 0, active: 0, idle: 0 };
        items.forEach(member => { counts[memberState(member).kind]++; });
        const total = items.length;
        const donePct = counts.done / total * 100;
        const activePct = (counts.done + counts.active) / total * 100;
        donut.innerHTML = `<div class="donut-wrap"><div class="donut" style="background:conic-gradient(var(--green) 0 ${donePct}%,#d9a45a ${donePct}% ${activePct}%,#e4e9e2 ${activePct}% 100%)"><div class="donut-center"><b>${total}</b><small>位学生</small></div></div><ul class="chart-legend">
          <li><i class="dot done"></i>已完成 <b>${counts.done}</b></li>
          <li><i class="dot active"></i>学习中 <b>${counts.active}</b></li>
          <li><i class="dot idle"></i>未开始 <b>${counts.idle}</b></li></ul></div>`;
        if (donutNote) donutNote.textContent = `完成率 ${Math.round(donePct)}%`;
      }
    }
    // 柱状图：各小节已读人数
    if (bars) {
      if (!sections.length) {
        bars.innerHTML = chartPlaceholder('发布课程后显示小节数据');
        if (barsNote) barsNote.textContent = '';
      } else {
        const shown = sections.slice(0, 14);
        bars.innerHTML = `<div class="bars">${shown.map((section, index) => {
          const percent = Math.max(0, Math.min(100, Math.round(Number(section.percent) || 0)));
          const label = String(section.title || '').replace(/^\s*#{1,6}\s+/, '');
          return `<div class="bar-col" title="${escapeHtml(label)} · ${section.completed}/${section.total} 人已读"><div class="bar-track"><i style="height:${percent}%"></i></div><span class="bar-val">${section.completed}</span><span class="bar-label">${index + 1}</span></div>`;
        }).join('')}</div>`;
        if (barsNote) barsNote.textContent = `${sections.length} 个小节 · 悬停查看名称`;
      }
    }
    // 折线图：按小节顺序的完成度
    if (line) {
      if (sections.length < 2) {
        line.innerHTML = chartPlaceholder('至少需要 2 个小节数据');
        if (lineNote) lineNote.textContent = '';
      } else {
        const width = 320, height = 120, padX = 12, padTop = 10, padBottom = 20;
        const innerW = width - padX * 2, innerH = height - padTop - padBottom;
        const points = sections.map((section, index) => {
          const percent = Math.max(0, Math.min(100, Number(section.percent) || 0));
          const x = padX + (sections.length === 1 ? innerW / 2 : index / (sections.length - 1) * innerW);
          const y = padTop + (1 - percent / 100) * innerH;
          return { x: Math.round(x * 10) / 10, y: Math.round(y * 10) / 10, percent, title: String(section.title || '') };
        });
        const polyline = points.map(point => `${point.x},${point.y}`).join(' ');
        const labelEvery = Math.max(1, Math.ceil(sections.length / 6));
        const xLabels = points.map((point, index) => index % labelEvery === 0 || index === points.length - 1 ? `<text x="${point.x}" y="${height - 5}" class="axis" text-anchor="middle">${index + 1}</text>` : '').join('');
        const area = `M${padX},${padTop + innerH} L${points.map(point => `${point.x},${point.y}`).join(' L')} L${padX + innerW},${padTop + innerH} Z`;
        line.innerHTML = `<svg class="line-chart" viewBox="0 0 ${width} ${height}" role="img" aria-label="章节完成度曲线">
          ${[0, 50, 100].map(level => { const y = padTop + (1 - level / 100) * innerH; return `<line x1="${padX}" y1="${y}" x2="${padX + innerW}" y2="${y}" class="grid"/><text x="2" y="${y + 3}" class="axis">${level}</text>`; }).join('')}
          <path d="${area}" class="area"/>
          <polyline points="${polyline}" class="line"/>
          ${xLabels}${points.map(point => `<circle cx="${point.x}" cy="${point.y}" r="2.6" class="dot"><title>${escapeHtml(point.title)} · ${Math.round(point.percent)}%</title></circle>`).join('')}
        </svg>`;
        if (lineNote) lineNote.textContent = `平均 ${Math.round(sections.reduce((sum, section) => sum + (Number(section.percent) || 0), 0) / sections.length)}%`;
      }
    }
  }
  function render(result) {
    const summary=result.summary;
    node('analytics-course-filter').innerHTML='<option value="">全部已发布课程</option>'+result.courses.map(course=>`<option value="${escapeHtml(course.id)}"${course.id===courseId?' selected':''}>${escapeHtml(course.title)}</option>`).join('');
    node('analytics-course-filter').disabled=!result.courses.length;
    const course=result.courses.find(course=>course.id===courseId);
    node('analytics-section-filter').innerHTML=`<option value="">${course?'全部小节':'先选择课程'}</option>`+(course?.sections||[]).map(section=>`<option value="${escapeHtml(section.id)}"${section.id===sectionId?' selected':''}>${escapeHtml(section.title)}</option>`).join('');
    node('analytics-section-filter').disabled=!course;
    node('analytics-member-count').textContent=summary.members+' 人';
    node('analytics-completion').textContent=summary.content_completion_rate==null?'—':summary.content_completion_rate+'%';
    node('analytics-started').textContent=summary.active_learners+' 人';
    node('analytics-finished').textContent=summary.finished_learners+' 人';
    const memberHint=node('analytics-member-count-hint');if(memberHint)memberHint.textContent=`${summary.members} 位成员已加入班级`;
    const completionHint=node('analytics-completion-hint');if(completionHint)completionHint.textContent=summary.content_completion_rate==null?'尚未发布课程':`${summary.completed_sections}/${summary.total_sections} 小节已读`;
    const startedHint=node('analytics-started-hint');if(startedHint)startedHint.textContent=summary.members?`占班级 ${Math.round(summary.active_learners/summary.members*100)}%`:'暂无数据';
    const finishedHint=node('analytics-finished-hint');if(finishedHint)finishedHint.textContent=summary.members?`占班级 ${Math.round(summary.finished_learners/summary.members*100)}%`:'暂无数据';
    lastResult=result;
    renderRows(result);
    node('analytics-last-sync').textContent='最近检查：'+activityTime(result.checked_at);
    renderCharts(result);
    renderDistribution(result);
  }
  async function refresh({manual=false,background=false}={}) {
    if(!active||!classroom||background&&busy)return;
    cancel(timer);timer=null;
    if(background&&!visible()){timer=schedule(()=>refresh({background:true}),15000);return;}
    const ticket=++generation;busy=true;
    const refreshButton=content.querySelector('[data-action="refresh-members"]');
    if(refreshButton){refreshButton.disabled=true;refreshButton.textContent='刷新中…';}
    status(manual?'正在检查学生最新学习记录…':'正在同步学习记录…');
    try {
      const query=new URLSearchParams();if(courseId)query.set('course_id',courseId);if(sectionId)query.set('section_id',sectionId);
      const result=await api('/classrooms/'+encodeURIComponent(classroom.id)+'/learning-analytics'+(query.size?'?'+query:''));
      if(!active||ticket!==generation)return;
      data=result;render(result);
      status((manual?'刷新完成 · ':'')+`${result.summary.active_learners} 人已开始阅读 · 每 15 秒自动刷新`);
    } catch(error) {
      if(!active||ticket!==generation)return;
      // A republished course can remove a selected section; recover the catalog.
      if(['ANALYTICS_COURSE_NOT_FOUND','ANALYTICS_SECTION_NOT_FOUND'].includes(error.code)){
        if(error.code==='ANALYTICS_COURSE_NOT_FOUND')courseId='';sectionId='';data=null;
        await refresh({manual});return;
      }
      status('同步失败：'+error.message+'；可点击刷新重试。'+(data?' 当前保留上次成功数据。':''),true);
      if(!data)node('student-rows').innerHTML=`<tr><td colspan="5"><p class="error-text analytics-error">${escapeHtml(error.message)}</p></td></tr>`;
    } finally {
      if(active&&ticket===generation){
        busy=false;if(refreshButton){refreshButton.disabled=false;refreshButton.innerHTML=icon('refresh')+'刷新';}
        timer=schedule(()=>refresh({background:true}),15000);
      }
    }
  }
  function changeFilter(course,section) {
    courseId=course;sectionId=section;data=null;
    resetDistribution();syncDistributionControls();
    if(!section){node('analytics-section-filter').disabled=true;node('analytics-section-filter').innerHTML='<option>正在读取小节…</option>';}
    for(const id of ['analytics-completion','analytics-started','analytics-finished'])if(node(id))node(id).textContent='—';
    node('student-rows').innerHTML='<tr><td colspan="5"><div class="loading-state">正在读取所选范围…</div></td></tr>';
    node('analytics-sections').textContent='正在读取…';
    node('member-count').textContent='正在读取所选范围…';
    node('analytics-last-sync').textContent='当前筛选尚未同步';
    return refresh();
  }
  return {mount,leave,refresh,selectCourse:value=>changeFilter(value,''),selectSection:value=>changeFilter(courseId,value),
    showStudent(id){const member=data?.items.find(item=>item.member_id===id);if(member)openDialog(member.display_name+' · 阅读明细',studentReadingDetail(member));}};
}
