const escapeHtml = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
export function activityTime(value) {
  if (!value) return '暂无更新时间';
  const date = new Date(/(?:Z|[+-]\d\d:\d\d)$/.test(value) ? value : value + 'Z');
  return Number.isNaN(date.getTime()) ? '时间不可用' : date.toLocaleString('zh-CN', {month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit',second:'2-digit'});
}
function relativeTime(value) {
  if (!value) return '—';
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
  return `<p class="muted">${escapeHtml(member.student_number || '学生账号')} · 当前筛选范围 · ${escapeHtml(activityTime(member.updated_at))}</p>${(member.courses||[]).map(course => `<section class="analytics-detail-course"><h3>${escapeHtml(course.title)}</h3>${readingProgress(course)}${course.has_previous_version ? '<p class="muted">此学生有旧发布版本记录；这里仅统计当前版本。</p>' : ''}<ul class="analytics-section-list">${(course.sections||[]).map(section => `<li><span>${escapeHtml(section.title)}</span><span class="badge${section.completed ? '' : ' pending'}">${section.completed ? '已读' : '未标记'}</span></li>`).join('')}</ul>${course.current_section ? `<p class="muted">最近阅读位置：${escapeHtml(course.current_section)}</p>` : ''}</section>`).join('') || '<p>尚无发布到此班级的课程。</p>'}<p class="muted">已读表示学生已标记完成阅读，不等同于测验通过或知识掌握。</p>`;
}

const DISTRIBUTION_PAGE_SIZE = 12;
// Chromium 不触发 onfocusin/onfocusout 事件属性；聚焦浮窗必须显式监听，重复绑定前先解绑，避免监听叠加。
const stageFocusHandlers = new WeakMap();
function bindFocusWithin(stage, focus, blur) {
  const previous = stageFocusHandlers.get(stage);
  if (previous) {
    stage.removeEventListener('focusin', previous.focus);
    stage.removeEventListener('focusout', previous.blur);
  }
  stageFocusHandlers.set(stage, {focus, blur});
  stage.addEventListener('focusin', focus);
  stage.addEventListener('focusout', blur);
}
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

const percentageNumber = value => {
  if(value===null || value===undefined || value==='') return null;
  const number=Number(value);
  return Number.isFinite(number)?Math.max(0,Math.min(100,Math.round(number))):null;
};
export function assessmentPercent(value) {
  const percent=percentageNumber(value);
  return percent===null?'—':percent+'%';
}
function compareAssessmentAccuracy(left,right) {
  const a=percentageNumber(left), b=percentageNumber(right);
  if(a===null || b===null) return a===b?0:a===null?1:-1;
  return a-b;
}
export function assessmentKnowledgePoints(result) {
  return (Array.isArray(result?.knowledge_points)?result.knowledge_points:[]).slice()
    .sort((a,b)=>compareAssessmentAccuracy(a.first_try_accuracy,b.first_try_accuracy));
}
export function assessmentQuestions(result,knowledgePoint='') {
  return (Array.isArray(result?.questions)?result.questions:[]).filter(question=>
    !knowledgePoint || String(question.knowledge_point??'')===knowledgePoint
  ).sort((a,b)=>compareAssessmentAccuracy(a.first_try_accuracy,b.first_try_accuracy));
}
export function assessmentStudents(result, {filter='all', search='', sort='first', knowledgePoint=''}={}) {
  const keyword=String(search??'').trim().toLocaleLowerCase('zh-CN');
  const selectedPoint=String(knowledgePoint??'');
  const indexed=(Array.isArray(result?.items)?result.items:[]).filter(member=>{
    if(keyword){
      const name=String(member.display_name??'').toLocaleLowerCase('zh-CN');
      const number=String(member.student_number??'').toLocaleLowerCase('zh-CN');
      if(!name.includes(keyword) && !number.includes(keyword)) return false;
    }
    if(selectedPoint && !(Array.isArray(member.weak_points)?member.weak_points:[]).some(point=>String(point)===selectedPoint)) return false;
    const answered=Number(member.answered_questions)||0;
    const total=Number(member.total_questions)||0;
    if(filter==='unparticipated' && answered>0) return false;
    if(filter==='low' && (answered<=0 || percentageNumber(member.first_try_accuracy)===null || percentageNumber(member.first_try_accuracy)>=60)) return false;
    if(filter==='complete' && !(total>0 && answered>=total)) return false;
    return true;
  }).map((member,index)=>({member,index}));
  const timestamp=value=>{
    if(!value) return -Infinity;
    const date=new Date(/(?:Z|[+-]\d\d:\d\d)$/.test(value)?value:value+'Z');
    return Number.isNaN(date.getTime())?-Infinity:date.getTime();
  };
  indexed.sort((a,b)=>{
    if(sort==='latest') return compareAssessmentAccuracy(a.member.latest_accuracy,b.member.latest_accuracy)||a.index-b.index;
    if(sort==='recent') return timestamp(b.member.last_submitted_at)-timestamp(a.member.last_submitted_at)||a.index-b.index;
    if(sort==='name') return String(a.member.display_name??'').localeCompare(String(b.member.display_name??''),'zh-CN')||a.index-b.index;
    return compareAssessmentAccuracy(a.member.first_try_accuracy,b.member.first_try_accuracy)||a.index-b.index;
  });
  return indexed.map(entry=>entry.member);
}

function assessmentOptionLetter(index) {
  const value=Number(index);
  if(!Number.isInteger(value) || value<0) return '?';
  return value<26?String.fromCharCode(65+value):String(value+1);
}
function assessmentSelectedOption(detail, questions) {
  const index=Number(detail.latest_selected_index);
  if(!Number.isInteger(index) || index<0) return '';
  const question=(Array.isArray(questions)?questions:[]).find(item=>
    String(item.question_id)===String(detail.question_id) &&
    (!detail.course_id || String(item.course_id)===String(detail.course_id))
  );
  const option=question?.options?.[index] ?? question?.option_counts?.[index]?.option_text;
  return option==null?'':`${assessmentOptionLetter(index)}. ${option}`;
}
export function studentAssessmentDetail(member, {questions=[], notice=''}={}) {
  if(!member) return `<p class="muted analytics-assessment-detail-empty">${escapeHtml(notice || '尚未读取到该学生的自测明细。')}</p>`;
  const weak=(Array.isArray(member.weak_points)?member.weak_points:[]).map(point=>escapeHtml(point)).join('、') || '—';
  const details=Array.isArray(member.question_details)?member.question_details:[];
  const rows=details.map(detail=>{
    const answered=detail.answered===true;
    const verdict=(value,empty)=>!answered?'未作答':value===true?'正确':value===false?'错误':(empty||'暂无判定');
    const attempts=Math.max(0,Number(detail.attempt_count)||0);
    const selected=answered?assessmentSelectedOption(detail,questions):'';
    const response=`首次作答：${verdict(detail.first_is_correct)} · 最新作答：${verdict(detail.latest_is_correct)}${selected?` · 最新选择：${selected}`:''} · 尝试 ${attempts} 次`;
    return `<li class="analytics-assessment-detail-item"><strong>${escapeHtml(detail.stem_summary || '题干摘要暂不可用')}</strong><span>${escapeHtml(detail.knowledge_point || '未标注知识点')}</span><small>${escapeHtml(response)}${detail.last_submitted_at?` · ${escapeHtml(activityTime(detail.last_submitted_at))}`:''}</small></li>`;
  }).join('');
  return `<p class="muted">${escapeHtml(member.student_number || '学生账号')} · 当前筛选范围${member.last_submitted_at?` · 最近提交 ${escapeHtml(activityTime(member.last_submitted_at))}`:''}</p>
    <p class="analytics-assessment-detail-summary">已答 <strong>${Number(member.answered_questions)||0}/${Number(member.total_questions)||0}</strong> 题 · 首次正确率 ${assessmentPercent(member.first_try_accuracy)} · 最新正确率 ${assessmentPercent(member.latest_accuracy)}</p>
    <p class="muted">薄弱知识点：${weak}</p>
    ${member.has_previous_version?'<p class="muted">此学生有旧版自测记录；这里仅统计当前版本，旧版记录未混入。</p>':''}
    ${details.length?`<ul class="analytics-assessment-detail-list">${rows}</ul>`:'<p class="muted">当前范围暂无自测题目。</p>'}
    ${notice?`<p class="muted">${escapeHtml(notice)}</p>`:''}`;
}
export function studentAnalyticsDetail(member, {assessment=null, questions=[], notice=''}={}) {
  return `<div class="student-analytics-detail">
    <section class="analytics-detail-block" aria-labelledby="analytics-detail-reading-heading"><h3 id="analytics-detail-reading-heading">阅读明细</h3>${studentReadingDetail(member)}</section>
    <section class="analytics-detail-block" aria-labelledby="analytics-detail-assessment-heading"><h3 id="analytics-detail-assessment-heading">自测明细</h3>${studentAssessmentDetail(assessment,{questions,notice})}</section>
    <p class="analytics-detail-disclaimer">阅读进度与自测结果分别统计，不合并为综合成绩，也不等同于考试成绩。</p>
  </div>`;
}

export function experimentTierLabel(tier) {
  return ({excellent:'优秀',good:'良好',needs_work:'待改进',not_started:'未开始'})[String(tier||'not_started')] || '未开始';
}
export function experimentStatusLabel(status) {
  return ({submitted:'已提交',in_progress:'进行中',started:'已启动',not_started:'未开始'})[String(status||'not_started')] || '未开始';
}
export function experimentStudents(result, {filter='all', search='', sort='progress', chapterCourseId=''}={}) {
  const keyword=String(search??'').trim().toLocaleLowerCase('zh-CN');
  const selectedCourse=String(chapterCourseId??'');
  const viewOf=member=>{
    if(!selectedCourse){
      const status=member.total_experiments>0&&member.submitted_experiments>=member.total_experiments?'submitted':
        member.submitted_experiments>0?'submitted':member.started_experiments>0?'in_progress':'not_started';
      return {
        member,
        status,
        progress:Number(member.overall_progress)||0,
        score:member.avg_quality_score==null?null:Number(member.avg_quality_score),
        tier:member.quality_tier||'not_started',
        runs:Number(member.total_runs)||0,
        lastAt:member.last_activity_at||'',
        focusExp:null,
      };
    }
    const exp=(Array.isArray(member.experiments)?member.experiments:[]).find(item=>String(item.course_id)===selectedCourse) || null;
    return {
      member,
      status:exp?.status||'not_started',
      progress:Number(exp?.progress_percent)||0,
      score:exp?.quality_score==null?null:Number(exp.quality_score),
      tier:exp?.quality_tier||'not_started',
      runs:Number(exp?.run_count)||0,
      lastAt:exp?.submitted_at||exp?.last_run_at||'',
      focusExp:exp,
    };
  };
  const indexed=(Array.isArray(result?.items)?result.items:[]).map((member,index)=>({...viewOf(member),index})).filter(entry=>{
    if(keyword){
      const name=String(entry.member.display_name??'').toLocaleLowerCase('zh-CN');
      const number=String(entry.member.student_number??'').toLocaleLowerCase('zh-CN');
      if(!name.includes(keyword)&&!number.includes(keyword))return false;
    }
    if(filter==='submitted' && entry.status!=='submitted')return false;
    if(filter==='in_progress' && !['started','in_progress'].includes(entry.status))return false;
    if(filter==='not_started' && entry.status!=='not_started')return false;
    if(filter==='needs_work' && entry.tier!=='needs_work')return false;
    if(filter==='excellent' && entry.tier!=='excellent')return false;
    return true;
  });
  const ts=value=>{
    if(!value)return -Infinity;
    const d=new Date(/(?:Z|[+-]\d\d:\d\d)$/.test(value)?value:value+'Z');
    return Number.isNaN(d.getTime())?-Infinity:d.getTime();
  };
  const cmpScore=(a,b)=>{
    if(a===null||b===null)return a===b?0:a===null?1:-1;
    return a-b;
  };
  indexed.sort((a,b)=>{
    if(sort==='quality_asc')return cmpScore(a.score,b.score)||a.progress-b.progress||a.index-b.index;
    if(sort==='quality_desc')return cmpScore(b.score,a.score)||b.progress-a.progress||a.index-b.index;
    if(sort==='recent')return ts(b.lastAt)-ts(a.lastAt)||a.index-b.index;
    if(sort==='name')return String(a.member.display_name??'').localeCompare(String(b.member.display_name??''),'zh-CN')||a.index-b.index;
    return b.progress-a.progress||cmpScore(b.score,a.score)||a.index-b.index;
  });
  return indexed;
}
export function studentExperimentDetailModal(detail, {memberExperiments=[], activeCourseId=''}={}) {
  if(!detail)return '<p class="muted">正在读取该同学的实验代码与质量核验明细…</p>';
  const switcher=Array.isArray(memberExperiments)&&memberExperiments.length>1
    ?`<div class="exp-dialog-switcher" role="tablist" aria-label="切换实验章节">${memberExperiments.map(exp=>{
      const active=String(exp.course_id)===String(activeCourseId||detail.course?.id);
      const label=exp.chapter_no?`第${exp.chapter_no}章`:shortChartLabel(exp.course_title||'实验',6);
      return `<button type="button" class="exp-switch-pill${active?' is-active':''}" data-exp-dialog-course="${escapeHtml(exp.course_id)}" data-tier="${escapeHtml(exp.quality_tier||'not_started')}" aria-selected="${active}">${escapeHtml(label)} · ${exp.quality_score==null?experimentStatusLabel(exp.status):exp.quality_score+'分'}</button>`;
    }).join('')}</div>`:'';
  const cps=Array.isArray(detail.checkpoints)?detail.checkpoints:[];
  const cells=Array.isArray(detail.cells)?detail.cells.filter(c=>c&&c.cell_type==='code'):[];
  const subs=Array.isArray(detail.submissions)?detail.submissions:[];
  const tier=detail.quality_tier||'not_started';
  const scoreText=detail.quality_score==null?'—':`${detail.quality_score} 分`;
  const cpHtml=cps.length?`<ul class="exp-detail-cps">${cps.map(cp=>`<li class="${cp.passed?'is-passed':''}"><span class="exp-cp-icon">${cp.passed?'✓':'○'}</span><div><strong>${escapeHtml(cp.label||cp.id)}</strong><small>${escapeHtml(cp.detail||cp.hint||'')}</small></div></li>`).join('')}</ul>`:'<p class="muted">暂无检查点。</p>';
  const cellsHtml=cells.length?`<div class="exp-detail-cells">${cells.map((cell,idx)=>`<article class="exp-detail-cell">
    <header class="exp-detail-cell-head"><strong>In [${Number(cell.execution_count)||0}] · ${escapeHtml(cell.title||`代码单元 ${idx+1}`)}</strong><span class="exp-cell-state is-${escapeHtml(cell.status||'idle')}">${cell.status==='ok'?'运行通过':cell.status==='error'?'运行报错':'未运行'}</span></header>
    <pre class="exp-detail-code">${escapeHtml(cell.source||'')}</pre>
    ${cell.stdout?`<pre class="exp-detail-out"><strong>输出：</strong>\n${escapeHtml(cell.stdout)}</pre>`:''}
    ${cell.stderr?`<pre class="exp-detail-err"><strong>错误：</strong>\n${escapeHtml(cell.stderr)}</pre>`:''}
    ${Number(cell.plots_count)>0?`<p class="muted exp-detail-plot-note">本单元已生成 ${Number(cell.plots_count)} 张 Matplotlib 可视化图表。</p>`:''}
  </article>`).join('')}</div>`:'<p class="muted">该生尚未在实验台运行或保存本章代码。</p>';
  const subsHtml=subs.length?`<div class="exp-detail-subs"><h4>提交记录（共 ${subs.length} 次）</h4><ul>${subs.map(sub=>`<li>第 ${sub.submission_no} 次 · ${escapeHtml(activityTime(sub.submitted_at))} · 进度 ${sub.progress_percent}% · 质量 ${sub.quality_score} 分（${experimentTierLabel(sub.quality_tier)}）</li>`).join('')}</ul></div>`:'';
  return `<div class="exp-detail-dialog" data-exp-detail-member="${escapeHtml(detail.member?.member_id||'')}">
    ${switcher}
    <div class="exp-detail-summary">
      <div><strong>${escapeHtml(detail.experiment?.chapter_label||'实验')} · ${escapeHtml(detail.experiment?.title||detail.course?.title||'')}</strong><small class="muted">${escapeHtml(detail.member?.display_name||'')}（${escapeHtml(detail.member?.student_number||'学生账号')}） · 状态：${experimentStatusLabel(detail.status)}${detail.submitted_at?` · 最近提交 ${escapeHtml(activityTime(detail.submitted_at))}`:''}</small></div>
      <div class="exp-detail-badges">
        <span class="exp-score-pill" data-tier="${escapeHtml(tier)}">${escapeHtml(scoreText)} · ${experimentTierLabel(tier)}</span>
        <span class="exp-prog-pill">进度 ${Number(detail.progress_percent)||0}%（${Number(detail.completed_cells)||0}/${Number(detail.required_cells)||0} 必做）</span>
      </div>
    </div>
    ${detail.student_note?`<div class="exp-detail-note"><strong>学生实验结论：</strong><p>${escapeHtml(detail.student_note)}</p></div>`:''}
    <section class="exp-detail-block"><h4>自动检查点核验</h4>${cpHtml}</section>
    ${subsHtml}
    <section class="exp-detail-block"><h4>实验代码与运行输出（只读）</h4>${cellsHtml}</section>
    <p class="analytics-detail-disclaimer">实验进度与质量独立于阅读行为和自测结果统计，不合并为综合成绩。</p>
  </div>`;
}

const ACCURACY_PRIMARY_COLOR = '#287A61';
const ACCURACY_COMPARE_COLORS = ['#3374B5', '#D9822B', '#665CC2'];
const TREND_COLOR = '#428b73';
function accuracyValue(entry, mode) {
  if (!entry) return null;
  const raw = mode === 'latest' ? entry.latest_accuracy : entry.first_try_accuracy;
  if (raw === null || raw === undefined || raw === '') return null;
  const value = Number(raw);
  return Number.isFinite(value) ? Math.max(0, Math.min(100, value)) : null;
}
function formatAccuracy(value) {
  const number = Number(value);
  if (value === null || value === undefined || !Number.isFinite(number)) return '—';
  const rounded = Math.round(number * 10) / 10;
  return `${Number.isInteger(rounded) ? rounded : rounded.toFixed(1)}%`;
}
function smoothPath(points, minY, maxY) {
  if (!Array.isArray(points) || points.length < 2) return '';
  const clamp = y => Math.max(minY, Math.min(maxY, y));
  let d = `M ${points[0].x.toFixed(1)} ${points[0].y.toFixed(1)}`;
  for (let i = 0; i < points.length - 1; i++) {
    const p0 = points[Math.max(0, i - 1)], p1 = points[i], p2 = points[i + 1], p3 = points[Math.min(points.length - 1, i + 2)];
    const cp1x = p1.x + (p2.x - p0.x) / 6, cp1y = clamp(p1.y + (p2.y - p0.y) / 6);
    const cp2x = p2.x - (p3.x - p1.x) / 6, cp2y = clamp(p2.y - (p3.y - p1.y) / 6);
    d += ` C ${cp1x.toFixed(1)} ${cp1y.toFixed(1)}, ${cp2x.toFixed(1)} ${cp2y.toFixed(1)}, ${p2.x.toFixed(1)} ${p2.y.toFixed(1)}`;
  }
  return d;
}
function shortChartLabel(value, maxChars = 8) {
  const chars = Array.from(String(value ?? '未命名课程'));
  return chars.length > maxChars ? chars.slice(0, Math.max(1, maxChars - 1)).join('') + '…' : chars.join('');
}
const nextPaintFrame = callback => typeof requestAnimationFrame === 'function' ? requestAnimationFrame(callback) : setTimeout(callback, 16);
const cancelPaintFrame = id => { if (typeof cancelAnimationFrame === 'function') cancelAnimationFrame(id); else clearTimeout(id); };

export function createLearningAnalytics({api, content, openDialog, icon, pageHead, button, empty,
  classrooms=()=>[], schedule=setTimeout, cancel=clearTimeout, visible=()=>document.visibilityState !== 'hidden'}) {
  let classroom, courseId='', sectionId='', data=null, timer=null, generation=0, active=false, busy=false;
  const distribution={search:'',completion:'all',pages:new Map(),open:new Map()};
  let distributionHtml='';
  const ui={search:'',sort:'progress',state:'',tab:'reading'};
  const assessment={data:null,error:null,loading:false,ticket:0,scopeKey:'',requestKey:'',pending:null,lastDataKey:'',
    filter:'all',search:'',sort:'first',knowledgePoint:''};
  const experiment={data:null,error:null,loading:false,ticket:0,scopeKey:'',requestKey:'',pending:null,lastDataKey:'',
    filter:'all',search:'',sort:'progress',chapterCourseId:''};
  const stableAnalyticsKey=result=>{try{return JSON.stringify({...result,checked_at:''});}catch{return '';}};
  const preserveScrollAndFocus=(inputId,fn)=>{
    const hasWin=typeof window!=='undefined';
    const hasDoc=typeof document!=='undefined';
    const sx=hasWin?window.scrollX:0,sy=hasWin?window.scrollY:0;
    const activeEl=hasDoc?document.activeElement:null;
    const keepFocus=Boolean(inputId&&activeEl&&activeEl.id===inputId);
    const selStart=keepFocus&&typeof activeEl.selectionStart==='number'?activeEl.selectionStart:null;
    const selEnd=keepFocus&&typeof activeEl.selectionEnd==='number'?activeEl.selectionEnd:null;
    fn();
    if(keepFocus){
      const nextInput=node(inputId);
      if(nextInput&&typeof nextInput.focus==='function'){
        try{nextInput.focus({preventScroll:true});}catch{nextInput.focus();}
        if(selStart!=null&&typeof nextInput.setSelectionRange==='function'){
          try{nextInput.setSelectionRange(selStart,selEnd??selStart);}catch{}
        }
      }
    }
    if(hasWin&&typeof window.scrollTo==='function'&&(window.scrollX!==sx||window.scrollY!==sy)){
      window.scrollTo(sx,sy);
    }
  };
  const accuracy={mode:'first',compare:new Set(),cache:new Map(),pending:new Map(),errors:new Map(),ticket:0,
    observer:null,raf:0,activePoint:null,pinnedPoint:null,layout:null,lastSize:'',series:[],courses:[],hasAny:false};
  const trend={observer:null,raf:0,activePoint:null,pinnedPoint:null,layout:null,lastSize:'',days:[],peak:1,summary:''};
  const tabs=[
    {id:'reading',label:'阅读行为',pane:'analytics-reading-pane',tone:'celadon',icon:'book'},
    {id:'assessment',label:'自测结果',pane:'analytics-assessment-pane',tone:'sky',icon:'check'},
    {id:'experiment',label:'实验结果',pane:'analytics-experiment-pane',tone:'lavender',icon:'flask'}
  ];
  const tabIcon=name=>{
    const raw=typeof icon==='function'?String(icon(name)||''):'';
    const svg=raw.replace(/class=(["'])icon\1/,'class="tg-exp-icon"');
    return /<svg\b/.test(svg)?svg:'<svg class="tg-exp-icon" viewBox="0 0 24 24" aria-hidden="true"></svg>';
  };
  const node = id => content.querySelector('#'+id);
  const metric=(id,title,symbol,hint)=>`<section class="panel metric"><span class="metric-icon">${icon(symbol)}</span><div class="metric-body"><div class="metric-name">${title}</div><div class="metric-num" id="${id}">—</div><div class="metric-hint" id="${id}-hint">${hint||''}</div></div></section>`;
  const assessmentMetric=(id,title,value,hint,symbol='book')=>`<section class="panel metric"><span class="metric-icon">${icon(symbol)}</span><div class="metric-body"><div class="metric-name">${escapeHtml(title)}</div><div class="metric-num" id="${id}">${escapeHtml(value)}</div><div class="metric-hint" id="${id}-hint">${escapeHtml(hint)}</div></div></section>`;
  function status(text, error=false) {
    const label=node('analytics-sync-label');
    if(label){label.textContent=text;label.className=error?'error-text':'muted';}
  }
  function resetAssessment(clearFilters=false) {
    assessment.ticket++;
    assessment.data=null;assessment.error=null;assessment.loading=false;
    assessment.scopeKey='';assessment.requestKey='';assessment.pending=null;assessment.lastDataKey='';
    resetAccuracyState();
    if(clearFilters){assessment.filter='all';assessment.search='';assessment.sort='first';assessment.knowledgePoint='';}
  }
  function resetExperiment(clearFilters=false) {
    experiment.ticket++;
    experiment.data=null;experiment.error=null;experiment.loading=false;
    experiment.scopeKey='';experiment.requestKey='';experiment.pending=null;experiment.lastDataKey='';
    if(clearFilters){experiment.filter='all';experiment.search='';experiment.sort='progress';experiment.chapterCourseId='';}
  }
  function onDocumentKeydown(event) {
    if(!active||event.key!=='Escape')return;
    if(accuracy.pinnedPoint!==null||accuracy.activePoint!==null){accuracy.pinnedPoint=null;hideAccuracyPoint();}
    if(trend.pinnedPoint!==null||trend.activePoint!==null){trend.pinnedPoint=null;hideTrendPoint();}
  }
  function leave() {active=false;generation++;cancel(timer);timer=null;busy=false;data=null;if(typeof document!=='undefined'&&document.removeEventListener)document.removeEventListener('keydown',onDocumentKeydown);resetAssessment();resetExperiment();resetTrendState();}
  function assessmentScope() {return [classroom?.id||'',courseId,sectionId].join('|');}
  function experimentScope() {return [classroom?.id||'',courseId].join('|');}
  async function mount(selectedClass, classSelector) {
    const sameClass=classroom?.id===selectedClass?.id;
    leave();classroom=selectedClass;active=true;
    if(typeof document!=='undefined'&&document.addEventListener)document.addEventListener('keydown',onDocumentKeydown);
    if(!sameClass){courseId='';sectionId='';resetDistribution();}
    ui.search='';ui.sort='progress';ui.state='';ui.tab='reading';
    resetAssessment(true);
    resetExperiment(true);
    distributionHtml='';
    const tabsHtml=`<div class="analytics-evidence-tabs tg-expanding-tabs" id="analytics-evidence-tabs" role="tablist" aria-label="学情证据维度">${tabs.map(tab=>`<button type="button" role="tab" id="analytics-tab-${tab.id}" class="tg-exp-tab${ui.tab===tab.id?' active':''}" data-analytics-tab="${tab.id}" data-tone="${tab.tone}" aria-controls="${tab.pane}" aria-selected="${ui.tab===tab.id}" tabindex="${ui.tab===tab.id?0:-1}" aria-label="${escapeHtml(tab.label)}" title="${escapeHtml(tab.label)}">${tabIcon(tab.icon)}<span class="tg-exp-label"><span><span class="tg-exp-text">${escapeHtml(tab.label)}</span></span></span></button>`).join('')}</div>`;
    content.innerHTML=pageHead('LEARNING INSIGHTS','班级学情',classroom?`${escapeHtml(classroom.name)} · ${escapeHtml(classroom.term||'班级学习概览')}`:'创建班级，邀请学生一起学习。',button('管理班级','goto-classes','','users'))+
      `<div class="filters analytics-filters">${classSelector}<select id="analytics-course-filter" aria-label="选择课程" disabled><option>正在读取课程…</option></select><select id="analytics-section-filter" aria-label="选择小节" disabled><option>先选择课程</option></select></div>${tabsHtml}<section class="analytics-evidence-pane" id="analytics-reading-pane" role="tabpanel" aria-labelledby="analytics-tab-reading" tabindex="0"><p id="analytics-sync-label" class="muted" role="status" aria-live="polite">正在读取学习记录…</p><div class="metrics analytics-metrics">${metric('analytics-member-count','班级人数','users','已加入班级')}${metric('analytics-completion','小节已读比例','book','')}${metric('analytics-started','有阅读记录','clock','')}${metric('analytics-finished','全部标记已读','check','')}</div>
      <div class="analytics-charts">
        <section class="chart-card" id="analytics-states-card"><div class="chart-head"><h3>阅读状态分布</h3><span id="analytics-chart-donut-note" class="chart-note"></span></div><div id="analytics-chart-donut" class="chart-body"></div></section>
        <section class="chart-card" id="analytics-trend-card"><div class="chart-head"><h3>近 7 日首次阅读记录</h3><span id="analytics-trend-note" class="chart-note"></span></div><div id="analytics-chart-first-record" class="chart-body"></div></section>
        <section class="chart-card" id="analytics-comparison"><div class="chart-head"><h3 id="analytics-comparison-title">教学网页已读进度</h3><span id="analytics-chart-bars-note" class="chart-note"></span></div><div id="analytics-chart-bars"></div></section>
      </div>
      <p class="analytics-evidence-note">阅读位置自动保存，已读由学生主动标记。趋势按所选范围内每位学生第一次保存记录的日期统计。阅读记录无法说明在线时长、答题成绩或掌握程度。</p>
      <section class="panel analytics-progress-panel"><div class="panel-heading"><div><h2>学生阅读进度</h2><p class="panel-heading-note">每 15 秒刷新，可点击明细查看各小节。</p></div><div class="analytics-tools"><select id="analytics-state" aria-label="按阅读状态筛选"><option value="">全部状态</option><option value="done">全部标记已读</option><option value="active">有记录，未全标</option><option value="idle">暂无记录</option></select><input id="analytics-search" type="search" placeholder="搜索学生姓名或账号" aria-label="搜索学生"><select id="analytics-sort" aria-label="排序方式"><option value="progress">按进度排序</option><option value="recent">按最近更新</option><option value="name">按姓名排序</option></select>${button('刷新','refresh-members','small','refresh')}</div></div><div class="table-wrap"><table><thead><tr><th>学生</th><th>阅读进度</th><th>最近阅读位置</th><th>最近更新</th><th>明细</th></tr></thead><tbody id="student-rows"><tr><td colspan="5"><div class="loading-state">正在读取学习数据…</div></td></tr></tbody></table></div><div class="table-footer"><span id="member-count"></span><span id="analytics-last-sync"></span></div></section>
      <section class="panel analytics-distribution-panel"><div class="panel-heading"><div><h2>小节阅读分布</h2><p class="panel-heading-note">按课程展开，每页 12 项；悬停标题可查看完整名称。</p></div></div><div class="analytics-distribution-tools"><label>查找小节<input id="analytics-dist-search" type="search" placeholder="搜索小节标题"></label><label>阅读完成情况<select id="analytics-dist-filter"><option value="all">全部小节</option><option value="low">完成率低于 40%</option><option value="incomplete">未全部读完</option><option value="complete">全部已读</option></select></label><button type="button" class="btn small" id="analytics-dist-reset">清除筛选</button><p class="muted">仅筛选本区域，上方学情统计不变。</p></div><p id="analytics-dist-summary" class="muted analytics-distribution-summary" role="status" aria-live="polite"></p><div id="analytics-sections" class="panel-body analytics-distribution analytics-distribution-groups"></div></section><details class="analytics-scope-details"><summary>统计范围与口径说明</summary><div class="analytics-scope"><p>仅统计发布到当前班级的课程，以及学生在此班级、当前发布版本中的阅读记录。公开课程与其他班级单独记录。</p><p>阅读完成率＝已读小节数 ÷ 应读小节数；全部课程按小节数量加权汇总。</p><p>更新发布版本后，旧版记录保留，当前版本重新统计。已读不代表掌握。</p><p>阅读完成率不包含自测结果、Python 运行和实验操作；自测结果在“自测结果”中按独立口径展示，实验尚未接入。</p></div></details></section>
      <section class="analytics-evidence-pane" id="analytics-assessment-pane" role="tabpanel" aria-labelledby="analytics-tab-assessment" tabindex="0" hidden><div id="analytics-assessment-body" class="analytics-assessment-body"><div class="panel analytics-assessment-empty"><div class="panel-body"><p class="muted">打开“自测结果”后，将按当前筛选范围读取本平台首次作答与订正记录。</p></div></div></div></section>
      <section class="analytics-evidence-pane" id="analytics-experiment-pane" role="tabpanel" aria-labelledby="analytics-tab-experiment" tabindex="0" hidden><div id="analytics-experiment-body" class="analytics-experiment-body"><div class="panel analytics-experiment-panel"><div class="panel-heading"><div><h2>实验结果</h2><p class="panel-heading-note">独立证据 · 尚未接入</p></div></div><div class="panel-body"><div class="chart-empty analytics-experiment-empty"><strong>尚未接入</strong><p>实验结果将在自测口径确认后的下一阶段接入，届时将独立统计实验启动、运行结果与提交。</p><p class="muted">当前不展示模拟指标，也不影响阅读行为与自测结果。</p></div></div></div></div></section>`;
    const tabsBox=node('analytics-evidence-tabs');
    tabsBox.onclick=event=>{
      const button=event.target?.closest?.('[data-analytics-tab]');
      if(button)selectTab(button.dataset.analyticsTab);
    };
    tabsBox.onkeydown=event=>{
      const button=event.target?.closest?.('[data-analytics-tab]');
      if(!button)return;
      const order=tabs.map(tab=>tab.id),current=order.indexOf(button.dataset.analyticsTab);
      let next=null;
      if(event.key==='ArrowRight'||event.key==='ArrowDown')next=order[(current+1)%order.length];
      else if(event.key==='ArrowLeft'||event.key==='ArrowUp')next=order[(current-1+order.length)%order.length];
      else if(event.key==='Home')next=order[0];
      else if(event.key==='End')next=order[order.length-1];
      if(!next)return;
      event.preventDefault();selectTab(next);
      node('analytics-tab-'+next)?.focus?.({preventScroll:true});
    };
    const assessmentBody=node('analytics-assessment-body');
    assessmentBody.onclick=handleAssessmentClick;
    assessmentBody.onchange=event=>{
      if(!assessment.data)return;
      const target=event.target;
      if(target.id==='analytics-assess-filter')assessment.filter=target.value;
      else if(target.id==='analytics-assess-sort')assessment.sort=target.value;
      else return;
      renderAssessmentStudents(assessment.data);
    };
    assessmentBody.oninput=event=>{
      if(!assessment.data||event.target.id!=='analytics-assess-search')return;
      assessment.search=event.target.value;renderAssessmentStudents(assessment.data);
    };
    const experimentBody=node('analytics-experiment-body');
    if(experimentBody){
      experimentBody.onclick=handleExperimentClick;
      experimentBody.onchange=event=>{
        if(!experiment.data)return;
        const target=event.target;
        if(target.id==='analytics-exp-filter')experiment.filter=target.value;
        else if(target.id==='analytics-exp-sort')experiment.sort=target.value;
        else if(target.id==='analytics-exp-chapter'){experiment.chapterCourseId=target.value;renderExperimentChapters(experiment.data);renderExperimentCheckpoints(experiment.data);}
        else return;
        renderExperimentStudents(experiment.data);
      };
      experimentBody.oninput=event=>{
        if(!experiment.data||event.target.id!=='analytics-exp-search')return;
        experiment.search=event.target.value;renderExperimentStudents(experiment.data);
      };
    }
    syncTabs();
    const stateBox=node('analytics-state');
    stateBox.onchange=()=>{
      ui.state=stateBox.value;
      node('analytics-chart-donut').querySelectorAll('[data-reading-state]').forEach(button=>button.setAttribute('aria-pressed',String(button.dataset.readingState===ui.state)));
      if(data)renderRows(data);
    };
    node('analytics-chart-donut').onclick=event=>{
      const button=event.target.closest('[data-reading-state]');if(!button||!data)return;
      stateBox.value=button.dataset.readingState===ui.state?'':button.dataset.readingState;
      stateBox.onchange();
    };
    node('analytics-chart-bars').onclick=event=>{
      const button=event.target.closest('[data-reading-target]');if(!button||!data)return;
      const target=button.dataset.readingTarget;
      return courseId?changeFilter(courseId,target):changeFilter(target,'');
    };
    const searchBox=node('analytics-search'), sortBox=node('analytics-sort');
    if(searchBox)searchBox.oninput=()=>{ui.search=searchBox.value;if(data)renderRows(data);};
    if(sortBox)sortBox.onchange=()=>{ui.sort=sortBox.value;if(data)renderRows(data);};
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
    if (member.total && member.completed >= member.total) return { label: '全标已读', kind: 'done' };
    if (member.updated_at || member.completed) return { label: '有记录', kind: 'active' };
    return { label: '无记录', kind: 'idle' };
  }
  function renderRows(result) {
    const keyword = ui.search.trim().toLowerCase();
    let items = result.items.filter(member => !keyword || String(member.display_name || '').toLowerCase().includes(keyword) || String(member.student_number || '').toLowerCase().includes(keyword));
    if(ui.state)items=items.filter(member=>memberState(member).kind===ui.state);
    if (ui.sort === 'progress') items = items.slice().sort((a, b) => (Number(b.percent) || 0) - (Number(a.percent) || 0));
    else if (ui.sort === 'recent') items = items.slice().sort((a, b) => String(b.updated_at || '').localeCompare(String(a.updated_at || '')));
    else items = items.slice().sort((a, b) => String(a.display_name || '').localeCompare(String(b.display_name || ''), 'zh-CN'));
    node('member-count').textContent = keyword||ui.state ? `筛选出 ${items.length} / ${result.items.length} 位学生` : `${result.items.length} 位班级成员 · 累计已读 ${result.summary.completed_sections}/${result.summary.total_sections} 小节`;
    node('student-rows').innerHTML = items.length ? items.map(member => {
      const state = memberState(member);
      const location = member.current_section ? escapeHtml(member.current_section) : '<span class="muted">暂无位置记录</span>';
      return `<tr><td><div class="student"><span class="student-avatar">${escapeHtml(Array.from(member.display_name)[0] || '生')}</span><div class="analytics-student-main"><strong>${escapeHtml(member.display_name)}</strong><small>${escapeHtml(member.student_number || '学生账号')}</small></div><span class="analytics-state ${state.kind}">${state.label}</span></div></td><td>${readingProgress(member)}${member.has_previous_version && !member.updated_at && !member.completed ? '<small class="muted">有旧版记录，当前版本暂无记录</small>' : ''}</td><td class="analytics-reading-location">${location}${member.current_course ? `<small class="muted">${escapeHtml(member.current_course)}</small>` : ''}</td><td class="analytics-time" title="${escapeHtml(activityTime(member.updated_at))}">${escapeHtml(relativeTime(member.updated_at))}</td><td><button type="button" class="text-button analytics-detail" data-analytics-student="${escapeHtml(member.member_id)}">明细 <span aria-hidden="true">→</span></button></td></tr>`;
    }).join('') : `<tr><td colspan="5">${result.items.length ? empty('refresh', '没有匹配的学生', '请调整阅读状态或清空搜索。', '') : empty('users', '等待第一位同学', '学生加入班级后即可查看阅读进度。', button('管理班级', 'goto-classes'), true)}</td></tr>`;
  }
  function chartPlaceholder(text) {
    return `<div class="chart-empty">${text}</div>`;
  }
  function measureChartStage(stage) {
    if(!stage)return null;
    let w=Math.round(Number(stage.clientWidth)||0), h=Math.round(Number(stage.clientHeight)||0);
    if((!w||!h)&&typeof stage.getBoundingClientRect==='function'){
      const rect=stage.getBoundingClientRect();
      if(rect){if(!w)w=Math.round(Number(rect.width)||0);if(!h)h=Math.round(Number(rect.height)||0);}
    }
    return w>0&&h>0?{w,h}:null;
  }
  function positionChartTip(tip, stage, x, y, width, height) {
    const tw=Math.max(0,Number(tip.offsetWidth)||0)||280;
    const th=Math.max(0,Number(tip.offsetHeight)||0)||104;
    let left=x+16;
    if(left+tw>width-6)left=x-tw-16;
    left=Math.max(6,Math.min(left,Math.max(6,width-tw-6)));
    let top=y-th/2;
    if(top+th>height-6)top=height-th-6;
    if(top<6)top=6;
    try{
      const rect=typeof stage.getBoundingClientRect==='function'?stage.getBoundingClientRect():null;
      if(rect&&typeof window!=='undefined'&&Number(window.innerWidth)>0){
        const maxRight=Number(window.innerWidth)-10-Number(rect.left||0);
        if(left+tw>maxRight)left=Math.max(6,maxRight-tw);
        const maxBottom=Number(window.innerHeight)-10-Number(rect.top||0);
        if(Number.isFinite(maxBottom)&&top+th>maxBottom)top=Math.max(6,maxBottom-th);
      }
    }catch{}
    if(tip.style){tip.style.left=Math.max(0,Math.round(left))+'px';tip.style.top=Math.max(0,Math.round(top))+'px';}
  }
  function trendShell(inner) {
    return `<div class="record-plot tg-chart-stage tg-chart-stage--trend" id="analytics-trend-stage" role="img" aria-label="${escapeHtml('近七天首次保存阅读记录的学生数，不是每日活跃人数。'+trend.summary)}">${inner}</div>`;
  }
  function buildTrendChart(size) {
    const W=Math.max(1,Math.round(size.w)), H=Math.max(1,Math.round(size.h));
    const padL=W<360?34:42, padR=W<360?20:22, padT=18, padB=30;
    const plotW=Math.max(1,W-padL-padR), plotH=Math.max(1,H-padT-padB);
    const days=trend.days, n=days.length||1, peak=Math.max(1,trend.peak||1);
    const xs=days.map((_,i)=>padL+(n===1?plotW/2:plotW*i/(n-1)));
    const yOf=value=>padT+plotH*(1-Math.max(0,Math.min(peak,Number(value)||0))/peak);
    const pts=days.map((day,i)=>({x:xs[i],y:yOf(day.count),value:day.count,index:i}));
    const line=smoothPath(pts,padT,padT+plotH);
    const baseline=yOf(0);
    const area=`${line} L ${pts[pts.length-1].x.toFixed(1)} ${baseline.toFixed(1)} L ${pts[0].x.toFixed(1)} ${baseline.toFixed(1)} Z`;
    const ticks=[0,peak];if(peak>=4)ticks.splice(1,0,Math.round(peak/2));
    const grid=ticks.map(value=>{
      const y=yOf(value).toFixed(1);
      return `<line class="tg-grid-line" x1="${padL}" y1="${y}" x2="${(W-padR).toFixed(1)}" y2="${y}"></line><text class="tg-axis-text" x="${padL-8}" y="${(Number(y)+4).toFixed(1)}" text-anchor="end">${value}</text>`;
    }).join('');
    const bandW=plotW/n;
    const hits=days.map((day,i)=>{
      const cx=xs[i];
      const label=`${day.label} · ${day.count} 位首次记录学生，查看当日首次阅读记录`;
      return `<rect class="tg-curve-hit" data-point="${i}" tabindex="0" role="button" aria-label="${escapeHtml(label)}" x="${Math.max(padL-bandW/2,cx-bandW/2).toFixed(1)}" y="${padT}" width="${bandW.toFixed(1)}" height="${plotH}" fill="transparent" pointer-events="all"></rect>`;
    }).join('');
    const xLabels=days.map((day,i)=>`<text class="tg-axis-text" x="${xs[i].toFixed(1)}" y="${H-10}" text-anchor="middle">${escapeHtml(day.label)}</text>`).join('');
    const dots=pts.map(p=>`<circle class="tg-curve-dot" data-point="${p.index}" cx="${p.x.toFixed(1)}" cy="${p.y.toFixed(1)}" r="4.5" fill="${TREND_COLOR}" stroke="#ffffff" stroke-width="2" style="fill:${TREND_COLOR}"></circle>`).join('');
    const markup=`<svg class="tg-chart-svg" viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" aria-label="近 7 日首次阅读记录人数曲线">
        ${grid}
        <line class="tg-crosshair" id="analytics-trend-crosshair" x1="${padL}" y1="${padT}" x2="${padL}" y2="${(padT+plotH).toFixed(1)}" style="opacity:0"></line>
        <path class="tg-curve-area" d="${area}" fill="${TREND_COLOR}" fill-opacity=".14" style="fill:${TREND_COLOR}"></path>
        <path class="tg-curve-line" d="${line}" fill="none" stroke="${TREND_COLOR}" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round" style="stroke:${TREND_COLOR}"></path>
        ${dots}
        ${xLabels}
        ${hits}
      </svg><div class="tg-chart-tip" id="analytics-trend-tip" role="status" aria-live="polite"></div>`;
    return {markup,layout:{W,H,padL,padR,padT,padB,plotW,plotH,xs,pts}};
  }
  function bindTrendStage(stage) {
    if(!stage)return;
    const pointIndex=event=>{
      const hit=event.target?.closest?.('.tg-curve-hit');if(!hit)return null;
      const index=Number(hit.dataset?.point);return Number.isInteger(index)?index:null;
    };
    const hover=event=>{const index=pointIndex(event);if(index!==null)showTrendPoint(index);};
    stage.onmousemove=hover;stage.onmouseover=hover;
    stage.onmouseleave=()=>{if(trend.pinnedPoint!==null)showTrendPoint(trend.pinnedPoint);else hideTrendPoint();};
    stage.onclick=event=>{
      const index=pointIndex(event);
      if(index===null){trend.pinnedPoint=null;hideTrendPoint();return;}
      if(trend.pinnedPoint===index){trend.pinnedPoint=null;hideTrendPoint();return;}
      trend.pinnedPoint=index;showTrendPoint(index);
    };
    const focus=event=>{const index=pointIndex(event);if(index!==null)showTrendPoint(index);};
    bindFocusWithin(stage, focus, event=>{
      const next=event.relatedTarget;
      if(next&&typeof stage.contains==='function'&&stage.contains(next))return;
      if(trend.pinnedPoint!==null)showTrendPoint(trend.pinnedPoint);else hideTrendPoint();
    });
    stage.onkeydown=event=>{
      if(event.key==='Escape'){if(trend.pinnedPoint!==null||trend.activePoint!==null){event.preventDefault?.();trend.pinnedPoint=null;hideTrendPoint();}return;}
      const index=pointIndex(event);if(index===null)return;
      if(event.key==='Enter'||event.key===' '||event.key==='Spacebar'){
        event.preventDefault?.();
        if(trend.pinnedPoint===index){trend.pinnedPoint=null;hideTrendPoint();}else{trend.pinnedPoint=index;showTrendPoint(index);}
        return;
      }
      const total=trend.days?.length||0;let next=null;
      if(event.key==='ArrowRight'||event.key==='ArrowDown')next=(index+1)%total;
      else if(event.key==='ArrowLeft'||event.key==='ArrowUp')next=(index-1+total)%total;
      else if(event.key==='Home')next=0;else if(event.key==='End')next=total-1;
      if(next===null)return;event.preventDefault?.();
      const hits=typeof stage.querySelectorAll==='function'?Array.from(stage.querySelectorAll('.tg-curve-hit')):[];
      hits[next]?.focus?.({preventScroll:true});showTrendPoint(next);
    };
  }
  function showTrendPoint(index) {
    const layout=trend.layout, day=trend.days?.[index];
    if(!layout||!day)return;
    const stage=node('analytics-trend-stage');if(!stage)return;
    const x=layout.xs[index], y=layout.pts[index]?.y??layout.padT+layout.plotH/2;
    const cross=node('analytics-trend-crosshair');
    if(cross){const value=x.toFixed(1);cross.setAttribute('x1',value);cross.setAttribute('x2',value);cross.classList?.add?.('is-visible');if(cross.style)cross.style.opacity='1';}
    const dots=typeof stage.querySelectorAll==='function'?Array.from(stage.querySelectorAll('.tg-curve-dot')):[];
    for(const dot of dots)dot.classList?.toggle?.('is-active',Number(dot.dataset?.point)===index);
    const tip=node('analytics-trend-tip');if(!tip)return;
    tip.innerHTML=`<div class="tg-tip-title">${escapeHtml(day.label)} · 首次阅读记录</div><div class="tg-tip-sub">近 7 日首次阅读记录 · 按首次保存日期计</div><div class="tg-tip-rows"><div class="tg-tip-row"><span class="tg-tip-left"><i class="tg-tip-dot" style="background:${TREND_COLOR}"></i>首次记录学生</span><span class="tg-tip-val">${day.count} 人<span class="tg-tip-meta">每人只计一次</span></span></div></div>`;
    positionChartTip(tip,stage,x,y,layout.W,layout.H);
    tip.classList?.add?.('is-visible');
    trend.activePoint=index;
  }
  function hideTrendPoint() {
    trend.activePoint=null;
    const cross=node('analytics-trend-crosshair');
    if(cross){cross.classList?.remove?.('is-visible');if(cross.style)cross.style.opacity='0';}
    const stage=node('analytics-trend-stage');
    const dots=stage&&typeof stage.querySelectorAll==='function'?Array.from(stage.querySelectorAll('.tg-curve-dot')):[];
    for(const dot of dots)dot.classList?.remove?.('is-active');
    node('analytics-trend-tip')?.classList?.remove?.('is-visible');
  }
  function detachTrendObserver() {
    if(trend.observer){try{trend.observer.disconnect();}catch{}trend.observer=null;}
    if(trend.raf){cancelPaintFrame(trend.raf);trend.raf=0;}
    trend.layout=null;trend.lastSize='';trend.activePoint=null;trend.pinnedPoint=null;
  }
  function resetTrendState() {detachTrendObserver();trend.days=[];trend.peak=1;trend.summary='';}
  function observeTrendStage(stage) {
    if(trend.observer){try{trend.observer.disconnect();}catch{}trend.observer=null;}
    if(trend.raf){cancelPaintFrame(trend.raf);trend.raf=0;}
    if(typeof ResizeObserver==='undefined'||!stage)return;
    trend.observer=new ResizeObserver(()=>{
      if(trend.raf)return;
      trend.raf=nextPaintFrame(()=>{
        trend.raf=0;
        if(!active||!trend.days?.length)return;
        const current=node('analytics-trend-stage');const size=measureChartStage(current);
        if(!size||trend.lastSize===size.w+'x'+size.h)return;
        const built=buildTrendChart(size);
        current.innerHTML=built.markup;
        trend.layout=built.layout;trend.lastSize=size.w+'x'+size.h;
        bindTrendStage(current);
        if(trend.activePoint!==null&&trend.days[trend.activePoint])showTrendPoint(trend.activePoint);
      });
    });
    trend.observer.observe(stage);
  }
  function renderFirstRecordTrend(result) {
    const host=node('analytics-chart-first-record');
    const note=node('analytics-trend-note');
    const single=Boolean(result.selection?.section_id || sectionId);
    node('analytics-trend-card').hidden=single;
    detachTrendObserver();host.innerHTML='';note.textContent='';
    trend.days=[];trend.peak=1;trend.summary='';
    if(single)return;
    if(!result.items.length || !result.sections.length){
      host.innerHTML=chartPlaceholder('有班级成员和已发布内容后显示');return;
    }
    if(result.items.some(item=>item.updated_at && !item.first_record_at)){
      host.innerHTML=chartPlaceholder('当前记录缺少首次保存时间');return;
    }
    // SQLite timestamps without an offset are UTC, as in activityTime().
    const localDay = date => `${date.getFullYear()}-${date.getMonth()+1}-${date.getDate()}`;
    const end = new Date(result.checked_at || Date.now());end.setHours(12,0,0,0);
    const days = Array.from({length:7},(_,index)=>{
      const day=new Date(end);day.setDate(end.getDate()-6+index);
      return {key:localDay(day),label:`${day.getMonth()+1}/${day.getDate()}`,count:0};
    });
    const buckets=new Map(days.map(day=>[day.key,day]));
    for(const {first_record_at:value} of result.items){
      if(!value)continue;
      const date=new Date(/(?:Z|[+-]\d\d:\d\d)$/i.test(value)?value:value+'Z');
      const bucket=buckets.get(localDay(date));if(bucket)bucket.count++;
    }
    const total=days.reduce((sum,day)=>sum+day.count,0);
    note.textContent=`合计 ${total} 人 · 每人只计一次`;
    const peak=Math.max(1,...days.map(day=>day.count));
    const summary=days.map(day=>`${day.label} ${day.count}人`).join('，');
    trend.days=days;trend.peak=peak;trend.summary=summary;
    host.innerHTML=trendShell('');
    let stage=node('analytics-trend-stage');
    const size=measureChartStage(stage);
    if(!size){host.innerHTML=trendShell('');stage=node('analytics-trend-stage');observeTrendStage(stage);return;}
    const built=buildTrendChart(size);
    host.innerHTML=trendShell(built.markup);
    stage=node('analytics-trend-stage');
    trend.layout=built.layout;trend.lastSize=size.w+'x'+size.h;
    bindTrendStage(stage);
    observeTrendStage(stage);
  }
  function renderCharts(result) {
    renderFirstRecordTrend(result);
    const donut=node('analytics-chart-donut'), note=node('analytics-chart-donut-note');
    const rows=result.items||[], sections=result.sections||[];
    const single=Boolean(result.selection?.section_id || sectionId);
    node('analytics-states-card').classList.toggle('is-single',single);
    if(!rows.length || !sections.length){
      donut.innerHTML=chartPlaceholder(rows.length?'暂无已发布内容':'学生加入班级后显示');note.textContent='';
    }else{
      const counts={done:0,active:0,idle:0};
      for(const member of rows)counts[memberState(member).kind]++;
      const done=100*counts.done/rows.length, started=100*(counts.done+counts.active)/rows.length;
      const groups=[['done','全部标记已读'],['active','有记录，未全标'],['idle','暂无记录']];
      note.textContent='点击图例筛选名单';
      donut.innerHTML=`<div class="donut-wrap"><div class="donut" style="background:conic-gradient(var(--green) 0 ${done}%,#d9a45a ${done}% ${started}%,#e4e9e2 ${started}% 100%)"><div class="donut-center"><b>${rows.length}</b><small>位学生</small></div></div>
        <ul class="chart-legend">${groups.map(([key,title])=>`<li><button type="button" data-reading-state="${key}" aria-pressed="${ui.state===key}"><i class="dot ${key}"></i>${title}<b>${counts[key]} 人</b></button></li>`).join('')}</ul></div>`;
    }
    const bars=node('analytics-chart-bars');
    const bySection=Boolean(courseId || result.selection?.course_id);
    const groups=bySection?[]:readingDistributionGroups(result);
    const recorded=new Map();
    if(!bySection)for(const row of rows)for(const course of row.courses||[]){
      if(course.updated_at||course.completed)recorded.set(course.course_id,(recorded.get(course.course_id)||0)+1);
    }
    node('analytics-comparison').hidden=single || !sections.length;
    node('analytics-comparison-title').textContent=bySection?'各小节标记已读比例':'教学网页已读进度';
    node('analytics-chart-bars-note').textContent=bySection?'选择小节查看学生名单':'百分比为小节已读比例，点击网页查看小节';
    const entries=bySection ? sections.map(section=>({id:section.section_id,title:section.title,percent:section.percent,
      hint:`${section.completed}/${section.total} 人已读`})) : groups.map(group=>({id:group.id,title:group.title,percent:group.percent,
      hint:`${recorded.get(group.id)||0}/${rows.length} 人有记录`}));
    const html=entries.map(entry=>{
      const percent=Math.max(0,Math.min(100,Math.round(entry.percent||0)));
      return `<button type="button" class="chapter-stat" data-reading-target="${escapeHtml(entry.id)}" title="${escapeHtml(entry.title)}">
        <span class="chapter-stat-title">${escapeHtml(entry.title)}</span><small>${entry.hint}</small><strong>${rows.length?percent+'%':'—'}</strong>
        <span class="chapter-meter"><i style="width:${rows.length?percent:0}%"></i></span></button>`;
    }).join('');
    if(bars.innerHTML!==html)bars.innerHTML=html;
  }
  function syncTabs() {
    for(const tab of tabs){
      const button=node('analytics-tab-'+tab.id);
      if(button){button.setAttribute('aria-selected',String(ui.tab===tab.id));button.tabIndex=ui.tab===tab.id?0:-1;if(button.classList)button.classList.toggle('active',ui.tab===tab.id);}
      const pane=node(tab.pane);if(pane)pane.hidden=ui.tab!==tab.id;
    }
  }
  function selectTab(tabId) {
    if(!tabs.some(tab=>tab.id===tabId))return Promise.resolve();
    ui.tab=tabId;syncTabs();
    if(tabId==='assessment')return ensureAssessment();
    if(tabId==='experiment')return ensureExperiment();
    return Promise.resolve();
  }
  function ensureAssessment({force=false,background=false}={}) {
    if(!active||ui.tab!=='assessment')return Promise.resolve();
    return loadAssessments({force,background});
  }
  function ensureExperiment({force=false,background=false}={}) {
    if(!active||ui.tab!=='experiment')return Promise.resolve();
    return loadExperiments({force,background});
  }
  function renderExperimentWaiting(message='正在读取主学情，完成后将按需加载八章实验进度与质量。') {
    const host=node('analytics-experiment-body');if(!host)return;
    host.innerHTML=`<div class="panel analytics-experiment-panel"><div class="panel-body"><p class="muted" role="status">${escapeHtml(message)}</p></div></div>`;
  }
  function renderExperimentLoading() {
    const host=node('analytics-experiment-body');if(!host)return;
    host.innerHTML='<div class="panel analytics-experiment-panel"><div class="panel-body"><div class="loading-state" role="status">正在读取八章实验进度与质量数据…</div></div></div>';
  }
  function renderExperimentError(error) {
    const host=node('analytics-experiment-body');if(!host)return;
    host.innerHTML=`<section class="panel analytics-experiment-panel" role="alert"><div class="panel-body"><span class="analytics-evidence-eyebrow">读取失败</span><h2>实验结果暂时无法读取</h2><p>${escapeHtml(String(error?.message||'网络错误'))}</p><button type="button" class="btn small" data-experiment-retry>重试读取实验结果</button></div></section>`;
  }
  function renderExperimentUnavailable(result) {
    const host=node('analytics-experiment-body');if(!host)return;
    const all=Array.isArray(result?.courses)?result.courses:[];
    const names=all.map(c=>`《${escapeHtml(c.title||'未命名课程')}》`).join('、');
    host.innerHTML=`<div class="panel analytics-experiment-panel"><div class="panel-heading"><div><h2>实验结果</h2><p class="panel-heading-note">独立证据 · 尚未接入</p></div></div><div class="panel-body"><div class="chart-empty analytics-experiment-empty"><strong>当前筛选范围暂无已接入实验台的课程</strong><p>实验结果将在包含 Jupyter 实验台的课程发布至当前班级后自动接入，独立统计实验启动、代码运行、检查点质量与提交记录。</p><p class="muted">${names?`当前课程：${names}`:'请先发布带有实验小节的课程。'}</p></div></div></div>`;
  }
  async function loadExperiments({force=false,background=false}={}) {
    if(!active||!classroom){renderExperimentWaiting('请先创建或选择班级，再查看实验结果。');return;}
    if(!data){renderExperimentWaiting();return;}
    if(data.capabilities?.experiments!==true){
      if(experiment.data||experiment.error||experiment.loading||experiment.pending)resetExperiment();
      renderExperimentUnavailable(data);return;
    }
    const scope=experimentScope();
    if(experiment.loading&&experiment.pending&&experiment.requestKey===scope)return experiment.pending;
    if(!force&&experiment.data&&experiment.scopeKey===scope)return;
    const silent=Boolean(background&&experiment.data&&experiment.scopeKey===scope);
    const ticket=++experiment.ticket;
    experiment.loading=true;experiment.error=null;
    experiment.scopeKey=scope;experiment.requestKey=scope;
    if(!silent){experiment.data=null;experiment.lastDataKey='';renderExperimentLoading();}
    const query=new URLSearchParams();
    if(courseId)query.set('course_id',courseId);
    const request=(async()=>{
      try{
        const result=await api('/classrooms/'+encodeURIComponent(classroom.id)+'/learning-analytics/experiments'+(query.size?'?'+query:''));
        if(!active||ticket!==experiment.ticket||scope!==experimentScope())return;
        const nextKey=stableAnalyticsKey(result);
        const unchanged=Boolean(silent&&nextKey&&nextKey===experiment.lastDataKey&&node('analytics-experiment-body')?.querySelector?.('.analytics-experiment-summary'));
        experiment.data=result;experiment.scopeKey=scope;experiment.error=null;experiment.lastDataKey=nextKey;
        if(experiment.chapterCourseId&&!(result.chapters||[]).some(ch=>String(ch.course_id)===experiment.chapterCourseId)){
          experiment.chapterCourseId='';
        }
        if(unchanged){
          const stamp=node('analytics-experiment-body')?.querySelector?.('.analytics-assessment-updated');
          if(stamp)stamp.textContent='数据校验时间：'+activityTime(result?.checked_at);
        }else if(silent){
          preserveScrollAndFocus('analytics-exp-search',()=>renderExperiment(result));
        }else{
          renderExperiment(result);
        }
      }catch(error){
        if(!active||ticket!==experiment.ticket||scope!==experimentScope())return;
        if(!silent){
          experiment.data=null;experiment.error=error;experiment.lastDataKey='';
          renderExperimentError(error);
        }
      }finally{
        if(active&&ticket===experiment.ticket){experiment.loading=false;experiment.pending=null;}
      }
    })();
    experiment.pending=request;
    return request;
  }
  async function openExperimentDetailDialog(memberId, targetCourseId) {
    if(!active||!classroom||!memberId||!targetCourseId)return;
    const member=(experiment.data?.items||[]).find(item=>String(item.member_id)===String(memberId));
    const memberExps=Array.isArray(member?.experiments)?member.experiments:[];
    const title=`${member?.display_name||'学生'} · 实验代码与质量明细`;
    openDialog(title,studentExperimentDetailModal(null));
    const bindSwitcher=()=>{
      if(typeof document==='undefined')return;
      const body=document.querySelector('#dialog-body');
      if(!body)return;
      body.onclick=event=>{
        const btn=event.target?.closest?.('[data-exp-dialog-course]');
        if(btn&&btn.dataset.expDialogCourse){
          void openExperimentDetailDialog(memberId,btn.dataset.expDialogCourse);
        }
      };
    };
    try{
      const query=new URLSearchParams({member_id:memberId,course_id:targetCourseId});
      const detail=await api('/classrooms/'+encodeURIComponent(classroom.id)+'/learning-analytics/experiments/detail?'+query.toString());
      if(!active)return;
      openDialog(title,studentExperimentDetailModal(detail,{memberExperiments:memberExps,activeCourseId:targetCourseId}));
      bindSwitcher();
    }catch(error){
      if(!active)return;
      openDialog(title,`<p class="error-text">读取实验明细失败：${escapeHtml(String(error?.message||'网络错误'))}</p>`);
    }
  }
  function handleExperimentClick(event) {
    const target=event.target?.closest?.('[data-experiment-retry],[data-exp-chapter-card],[data-exp-inspect],#analytics-exp-reset');
    if(!target)return;
    const ds=target.dataset||{};
    if('experimentRetry' in ds){void loadExperiments({force:true});return;}
    if(!experiment.data)return;
    if(target.id==='analytics-exp-reset'){
      experiment.filter='all';experiment.search='';experiment.sort='progress';experiment.chapterCourseId='';
      renderExperiment(experiment.data);return;
    }
    if('expChapterCard' in ds){
      const cid=String(ds.expChapterCard||'');
      experiment.chapterCourseId=experiment.chapterCourseId===cid?'':cid;
      const sel=node('analytics-exp-chapter');
      if(sel)sel.value=experiment.chapterCourseId;
      renderExperimentChapters(experiment.data);
      renderExperimentCheckpoints(experiment.data);
      renderExperimentStudents(experiment.data);
      return;
    }
    if('expInspect' in ds){
      const memberId=String(ds.expInspect||'');
      const cid=String(ds.expCourse||'');
      if(memberId&&cid)void openExperimentDetailDialog(memberId,cid);
    }
  }
  function renderExperimentChapters(result) {
    const host=node('analytics-exp-chapters');if(!host)return;
    const chapters=Array.isArray(result?.chapters)?result.chapters:[];
    if(!chapters.length){
      host.innerHTML='<p class="muted">当前范围暂无已接入实验台的章节。</p>';return;
    }
    host.innerHTML=`<div class="exp-chapter-grid">${chapters.map(ch=>{
      const selected=String(ch.course_id)===experiment.chapterCourseId;
      const subPct=ch.submission_rate==null?0:Math.max(0,Math.min(100,Number(ch.submission_rate)||0));
      const startPct=ch.participation_rate==null?0:Math.max(0,Math.min(100,Number(ch.participation_rate)||0));
      const qScore=ch.avg_quality_score==null?'—':`${ch.avg_quality_score} 分`;
      const pScore=ch.avg_progress==null?'—':`${ch.avg_progress}%`;
      const dist=ch.quality_distribution||{};
      const tag=ch.chapter_no?`第${ch.chapter_no}章`:escapeHtml(ch.chapter_label||'实验');
      return `<button type="button" class="exp-chapter-card${selected?' is-selected':''}" data-exp-chapter-card="${escapeHtml(ch.course_id)}" aria-pressed="${selected}">
        <div class="exp-chapter-top">
          <span class="exp-chapter-tag">${tag}</span>
          <span class="exp-chapter-score" data-has="${ch.avg_quality_score!=null}">${escapeHtml(qScore)}</span>
        </div>
        <strong class="exp-chapter-title" title="${escapeHtml(ch.experiment_title||ch.course_title)}">${escapeHtml(ch.experiment_title||ch.course_title)}</strong>
        <div class="exp-chapter-meter" aria-hidden="true">
          <i class="is-started" style="width:${startPct}%"></i>
          <i class="is-submitted" style="width:${subPct}%"></i>
        </div>
        <div class="exp-chapter-meta">
          <span>已提交 <b>${Number(ch.submitted_count)||0}/${Number(ch.members)||0}</b></span>
          <span>平均进度 <b>${escapeHtml(pScore)}</b></span>
        </div>
        <div class="exp-chapter-tiers">
          <span class="exp-mini-dot is-excellent">优 ${Number(dist.excellent)||0}</span>
          <span class="exp-mini-dot is-good">良 ${Number(dist.good)||0}</span>
          <span class="exp-mini-dot is-needs">待改 ${Number(dist.needs_work)||0}</span>
        </div>
      </button>`;
    }).join('')}</div>`;
  }
  function renderExperimentCheckpoints(result) {
    const host=node('analytics-exp-checkpoints');if(!host)return;
    const chapters=Array.isArray(result?.chapters)?result.chapters:[];
    const focus=chapters.find(ch=>String(ch.course_id)===experiment.chapterCourseId) || (chapters.length===1?chapters[0]:null);
    if(!focus){
      host.innerHTML='<p class="muted exp-cp-hint">点击上方任意一章卡片，可下钻查看该章的自动检查点通过率与逐生明细。</p>';return;
    }
    const cps=Array.isArray(focus.checkpoints_summary)?focus.checkpoints_summary:[];
    host.innerHTML=`<div class="exp-cp-panel">
      <div class="exp-cp-panel-head"><strong>${focus.chapter_no?`第${focus.chapter_no}章 · `:''}${escapeHtml(focus.experiment_title||focus.course_title)} · 检查点通过率</strong><span class="muted">${Number(focus.started_count)||0} 人已参与 · ${Number(focus.total_runs)||0} 次代码运行</span></div>
      <div class="exp-cp-bars">${cps.map(cp=>{
        const rate=cp.pass_rate==null?0:Math.max(0,Math.min(100,Number(cp.pass_rate)||0));
        return `<div class="exp-cp-bar-row"><div class="exp-cp-bar-head"><span>${escapeHtml(cp.label)}</span><strong>${cp.pass_rate==null?'—':`${rate}%（${Number(cp.passed_learners)||0} 人）`}</strong></div><div class="exp-cp-track"><i style="width:${cp.pass_rate==null?0:rate}%"></i></div></div>`;
      }).join('')}</div>
    </div>`;
  }
  function renderExperimentStudents(result) {
    const host=node('analytics-exp-students');if(!host)return;
    const all=Array.isArray(result?.items)?result.items:[];
    const rows=experimentStudents(result,{filter:experiment.filter,search:experiment.search,sort:experiment.sort,chapterCourseId:experiment.chapterCourseId});
    const count=node('analytics-exp-count');
    const filtering=Boolean(experiment.filter!=='all'||experiment.search.trim()||experiment.chapterCourseId);
    if(count)count.textContent=filtering?`筛选出 ${rows.length} / ${all.length} 位学生`:`${all.length} 位班级成员中，${Number(result?.summary?.participants)||0} 位已开展实验，${Number(result?.summary?.submitted_learners)||0} 位已提交`;
    if(!rows.length){
      host.innerHTML=`<p class="muted analytics-table-empty">${all.length?'没有符合当前筛选条件的学生，请调整条件或搜索词。':'当前班级尚无在籍学生成员。'}</p>`;return;
    }
    host.innerHTML=`<div class="analytics-assessment-table-wrap"><table class="data-table analytics-experiment-table"><caption class="sr-only">学生实验进度与质量明细</caption><thead><tr><th scope="col">学生</th><th scope="col">实验进度</th><th scope="col">实验质量</th><th scope="col">八章实验完成图谱（点击查看代码）</th><th scope="col">运行与成功率</th><th scope="col">最近活动</th><th scope="col">明细</th></tr></thead><tbody>${rows.map(entry=>{
      const m=entry.member;
      const exps=Array.isArray(m.experiments)?m.experiments:[];
      const defaultCid=experiment.chapterCourseId || exps.find(e=>e.status!=='not_started')?.course_id || exps[0]?.course_id || '';
      const progHint=experiment.chapterCourseId
        ?`${Number(entry.focusExp?.completed_cells)||0}/${Number(entry.focusExp?.required_cells)||0} 必做 · ${experimentStatusLabel(entry.status)}`
        :`已提交 ${Number(m.submitted_experiments)||0}/${Number(m.total_experiments)||0} 章 · 已启动 ${Number(m.started_experiments)||0} 章`;
      const scoreDisplay=entry.score==null?'—':`${entry.score} 分`;
      const matrixHtml=exps.map((exp,idx)=>{
        const chTag=exp.chapter_no?`Ch${exp.chapter_no}`:`E${idx+1}`;
        const tip=`${exp.chapter_label||chTag} ${exp.experiment_title}：${experimentStatusLabel(exp.status)} · 进度 ${exp.progress_percent}% · 质量 ${exp.quality_score==null?'未评分':exp.quality_score+'分（'+experimentTierLabel(exp.quality_tier)+'）'}`;
        return `<button type="button" class="exp-matrix-cell is-${escapeHtml(exp.quality_tier||'not_started')}${exp.status==='submitted'?' is-submitted':''}" data-exp-inspect="${escapeHtml(m.member_id)}" data-exp-course="${escapeHtml(exp.course_id)}" title="${escapeHtml(tip)}" aria-label="${escapeHtml(`${m.display_name} ${tip}`)}">${exp.chapter_no||(idx+1)}</button>`;
      }).join('');
      const runInfo=entry.runs>0
        ?(experiment.chapterCourseId?`${entry.runs} 次 · 成功 ${Number(entry.focusExp?.success_run_count)||0} 次`:`${entry.runs} 次 · 成功率 ${m.run_success_rate==null?'—':m.run_success_rate+'%'}`)
        :'尚未运行';
      return `<tr>
        <td data-label="学生"><strong class="analytics-student-name">${escapeHtml(m.display_name||'未命名学生')}</strong><small class="muted analytics-student-number">${escapeHtml(m.student_number||'学生账号')}</small></td>
        <td data-label="实验进度"><div class="student-progress"><span class="progress-track"><i style="width:${entry.progress}%"></i></span><strong>${entry.progress}%</strong></div><small class="muted">${escapeHtml(progHint)}</small></td>
        <td data-label="实验质量"><span class="exp-tier-pill" data-tier="${escapeHtml(entry.tier)}">${escapeHtml(scoreDisplay)} · ${experimentTierLabel(entry.tier)}</span></td>
        <td data-label="八章图谱"><div class="exp-matrix">${matrixHtml}</div></td>
        <td data-label="运行统计">${escapeHtml(runInfo)}</td>
        <td data-label="最近活动" title="${escapeHtml(activityTime(entry.lastAt))}">${escapeHtml(relativeTime(entry.lastAt))}</td>
        <td data-label="明细">${defaultCid?`<button type="button" class="text-button analytics-detail" data-exp-inspect="${escapeHtml(m.member_id)}" data-exp-course="${escapeHtml(defaultCid)}">查看代码 →</button>`:'—'}</td>
      </tr>`;
    }).join('')}</tbody></table></div>`;
  }
  function renderExperiment(result) {
    const host=node('analytics-experiment-body');if(!host)return;
    const summary=result?.summary||{};
    const chapters=Array.isArray(result?.chapters)?result.chapters:[];
    if(!chapters.length){renderExperimentUnavailable(data);return;}
    const dist=summary.quality_distribution||{};
    const filterOptions=[['all','全部状态'],['submitted','已提交'],['in_progress','进行中'],['not_started','未开始'],['excellent','质量优秀（≥85分）'],['needs_work','质量待改进（<65分）']]
      .map(([v,l])=>`<option value="${v}"${experiment.filter===v?' selected':''}>${l}</option>`).join('');
    const chapterOptions='<option value="">全部章节汇总</option>'+chapters.map(ch=>`<option value="${escapeHtml(ch.course_id)}"${experiment.chapterCourseId===String(ch.course_id)?' selected':''}>${ch.chapter_no?`第${ch.chapter_no}章 · `:''}${escapeHtml(ch.experiment_title||ch.course_title)}</option>`).join('');
    const sortOptions=[['progress','按实验进度从高到低'],['quality_asc','按质量分从低到高（优先关注薄弱）'],['quality_desc','按质量分从高到低'],['recent','按最近运行优先'],['name','按姓名排序']]
      .map(([v,l])=>`<option value="${v}"${experiment.sort===v?' selected':''}>${l}</option>`).join('');
    host.innerHTML=`<div class="analytics-assessment-summary analytics-experiment-summary">
      <div class="analytics-assessment-heading">
        <div><span class="analytics-evidence-eyebrow">独立证据 · 八章 Jupyter 实验台进度与质量</span><h2>实验结果</h2><p class="muted">连接本班已发布课程的 Jupyter 实验台，按当前版本独立统计每位同学的实验进度、自动检查点通过情况、质量分与提交代码。</p></div>
        <p class="muted analytics-assessment-updated">数据校验时间：${escapeHtml(activityTime(result?.checked_at))}</p>
      </div>
      <div class="analytics-assessment-metrics">
        ${assessmentMetric('analytics-exp-participation','参与实验人数（参与率）',`${Number(summary.participants)||0} 人`,`参与率 ${assessmentPercent(summary.participation_rate)} · 班级 ${Number(summary.members)||0} 人`,'users')}
        ${assessmentMetric('analytics-exp-progress','已开展实验平均进度',summary.avg_progress==null?'—':`${summary.avg_progress}%`,`已运行 ${Number(summary.total_runs)||0} 次 · 覆盖 ${Number(summary.total_experiments)||0} 章实验`,'flask')}
        ${assessmentMetric('analytics-exp-quality','平均实验质量分',summary.avg_quality_score==null?'—':`${summary.avg_quality_score} 分`,`优秀 ${Number(dist.excellent)||0} 人 · 良好 ${Number(dist.good)||0} 人 · 待改进 ${Number(dist.needs_work)||0} 人`,'check')}
        ${assessmentMetric('analytics-exp-submitted','已提交实验人次',`${Number(summary.total_submissions)||0} 次`,`${Number(summary.submitted_learners)||0} 人已交 · 全部完成 ${Number(summary.completed_all_learners)||0} 人`,'book')}
      </div>
      <section class="analytics-assessment-section" aria-labelledby="analytics-exp-chapters-heading">
        <div class="analytics-assessment-section-heading"><div><h3 id="analytics-exp-chapters-heading">各章实验进度与质量总览</h3><p class="muted">深绿条为已提交占比、浅绿条为已启动占比；点击任意章节卡片可下钻查看该章检查点与学生代码。</p></div></div>
        <div id="analytics-exp-chapters"></div>
        <div id="analytics-exp-checkpoints"></div>
      </section>
      <section class="analytics-assessment-section" aria-labelledby="analytics-exp-students-heading">
        <div class="analytics-assessment-section-heading"><div><h3 id="analytics-exp-students-heading">学生实验进度与质量明细</h3><p class="muted">点击八章图谱中的任意章号方格或「查看代码」，即可审查该同学的完整代码与检查点结果。</p></div><p class="muted" id="analytics-exp-count" role="status" aria-live="polite"></p></div>
        <div class="analytics-assessment-filters">
          <label>实验章节<select id="analytics-exp-chapter">${chapterOptions}</select></label>
          <label>状态与质量<select id="analytics-exp-filter">${filterOptions}</select></label>
          <label>排序<select id="analytics-exp-sort">${sortOptions}</select></label>
          <label class="analytics-assessment-search">搜索学生<input id="analytics-exp-search" type="search" placeholder="姓名或学号" value="${escapeHtml(experiment.search)}"></label>
          <button type="button" class="btn small" id="analytics-exp-reset">清除筛选</button>
        </div>
        <div id="analytics-exp-students"></div>
      </section>
      <p class="muted analytics-assessment-disclaimer">实验进度与质量按学生在本平台 Jupyter 实验台的实际运行与自动检查点独立统计，不与阅读进度或自测结果合并为综合成绩；未开始实验不计为 0 分。</p>
    </div>`;
    renderExperimentChapters(result);
    renderExperimentCheckpoints(result);
    renderExperimentStudents(result);
  }
  function renderAssessmentWaiting(message='正在读取主学情，完成后将按需加载自测结果。') {
    const host=node('analytics-assessment-body');if(!host)return;
    if(host.setAttribute)host.setAttribute('aria-busy','false');
    host.innerHTML=`<div class="panel analytics-assessment-empty"><div class="panel-body"><p class="muted analytics-assessment-message" role="status">${escapeHtml(message)}</p></div></div>`;
  }
  function renderAssessmentLoading() {
    const host=node('analytics-assessment-body');if(!host)return;
    if(host.setAttribute)host.setAttribute('aria-busy','true');
    host.innerHTML='<div class="panel analytics-assessment-empty"><div class="panel-body"><div class="loading-state" role="status">正在读取自测结果与作答分布…</div></div></div>';
  }
  function renderAssessmentError(error) {
    const host=node('analytics-assessment-body');if(!host)return;
    if(host.setAttribute)host.setAttribute('aria-busy','false');
    const message=String(error?.message||'网络错误');
    host.innerHTML=`<section class="panel analytics-assessment-empty" role="alert"><div class="panel-body"><span class="analytics-evidence-eyebrow">读取失败</span><h2>自测结果暂时无法读取</h2><p>${escapeHtml(message)}</p><p class="muted">这不表示没有学生作答，也不显示模拟的 0%。可重试读取。</p><button type="button" class="btn small" data-assessment-retry>重试读取自测结果</button></div></section>`;
  }
  function renderAssessmentUnavailable(result) {
    const host=node('analytics-assessment-body');if(!host)return;
    if(host.setAttribute)host.setAttribute('aria-busy','false');
    const all=Array.isArray(result?.courses)?result.courses:[];
    const courses=courseId?all.filter(course=>course.id===courseId):all;
    const names=courses.map(course=>`《${escapeHtml(course.title||'未命名课程')}》`).join('、');
    host.innerHTML=`<section class="panel analytics-assessment-empty"><div class="panel-body"><span class="analytics-evidence-eyebrow">尚未接入</span><h2>当前课程尚未接入结构化自测题库</h2><p>当前课程尚未接入结构化自测题库，仅展示阅读记录；自测参与率、首次正确率与订正结果暂不可用，不显示模拟的 0%。</p><p class="muted">未覆盖课程：${names||'当前范围暂无已发布课程'}</p><p class="muted">接入结构化题库并发布到当前班级后，自测结果才会按当前版本单独统计。</p></div></section>`;
  }
  async function loadAssessments({force=false,background=false}={}) {
    if(!active||!classroom){renderAssessmentWaiting('请先创建或选择班级，再查看自测结果。');return;}
    if(!data){renderAssessmentWaiting();return;}
    if(data.capabilities?.assessments!==true){
      if(assessment.data||assessment.error||assessment.loading||assessment.pending)resetAssessment();
      renderAssessmentUnavailable(data);return;
    }
    const scope=assessmentScope();
    if(assessment.loading && assessment.pending && assessment.requestKey===scope)return assessment.pending;
    if(!force && assessment.data && assessment.scopeKey===scope)return;
    const silent=Boolean(background&&assessment.data&&assessment.scopeKey===scope);
    const ticket=++assessment.ticket;
    assessment.loading=true;assessment.error=null;
    assessment.scopeKey=scope;assessment.requestKey=scope;
    if(!silent){assessment.data=null;assessment.lastDataKey='';renderAssessmentLoading();}
    const query=new URLSearchParams();
    if(courseId)query.set('course_id',courseId);
    if(sectionId)query.set('section_id',sectionId);
    const request=(async()=>{
      try {
        const result=await api('/classrooms/'+encodeURIComponent(classroom.id)+'/learning-analytics/assessments'+(query.size?'?'+query:''));
        if(!active||ticket!==assessment.ticket||scope!==assessmentScope())return;
        const nextKey=stableAnalyticsKey(result);
        const unchanged=Boolean(silent&&nextKey&&nextKey===assessment.lastDataKey&&node('analytics-assessment-body')?.querySelector?.('.analytics-assessment-summary'));
        assessment.data=result;assessment.scopeKey=scope;assessment.error=null;assessment.lastDataKey=nextKey;
        if(unchanged){
          const stamp=node('analytics-assessment-body')?.querySelector?.('.analytics-assessment-updated');
          if(stamp)stamp.textContent='数据校验时间：'+activityTime(result?.checked_at);
        }else if(silent){
          preserveScrollAndFocus('analytics-assess-search',()=>renderAssessment(result));
        }else{
          renderAssessment(result);
        }
      } catch(error) {
        if(!active||ticket!==assessment.ticket||scope!==assessmentScope())return;
        if(!silent){
          assessment.data=null;assessment.error=error;assessment.lastDataKey='';
          renderAssessmentError(error);
        }
      } finally {
        if(active&&ticket===assessment.ticket){
          assessment.loading=false;assessment.pending=null;
          const host=node('analytics-assessment-body');if(host?.setAttribute)host.setAttribute('aria-busy','false');
        }
      }
    })();
    assessment.pending=request;
    return request;
  }
  function handleAssessmentClick(event) {
    const target=event.target?.closest?.('[data-assessment-retry],[data-assessment-kp-clear],[data-assessment-kp],#analytics-assess-reset,[data-accuracy-mode],[data-compare-class]');
    if(!target)return;
    const dataset=target.dataset||{};
    if('accuracyMode' in dataset){
      const mode=dataset.accuracyMode==='latest'?'latest':'first';
      if(accuracy.mode!==mode){accuracy.mode=mode;renderAccuracyChart({local:true});}
      return;
    }
    if('compareClass' in dataset){
      const classId=String(dataset.compareClass);
      if(accuracy.compare.has(classId))accuracy.compare.delete(classId);else accuracy.compare.add(classId);
      if(accuracy.compare.has(classId))ensureCompareClass(classId);
      renderAccuracyChart({local:true});
      return;
    }
    if('assessmentRetry' in dataset){loadAssessments({force:true});return;}
    if(!assessment.data)return;
    const result=assessment.data;
    if(target.id==='analytics-assess-reset'){
      assessment.filter='all';assessment.search='';assessment.sort='first';assessment.knowledgePoint='';
      renderAssessment(result);return;
    }
    if('assessmentKpClear' in dataset){
      assessment.knowledgePoint='';
      renderAssessmentPoints(result);renderAssessmentQuestions(result);renderAssessmentStudents(result);return;
    }
    if('assessmentKp' in dataset){
      const value=dataset.assessmentKp;
      assessment.knowledgePoint=assessment.knowledgePoint===value?'':value;
      renderAssessmentPoints(result,{focusPoint:value});renderAssessmentQuestions(result);renderAssessmentStudents(result);
    }
  }
  function renderAssessmentActivePoint(result) {
    const host=node('analytics-assessment-active-point');if(!host)return;
    if(!assessment.knowledgePoint){
      host.innerHTML='<p class="muted analytics-active-point-hint">当前查看全部知识点；点击上方知识点可筛选下面的题目与学生。</p>';return;
    }
    const point=assessmentKnowledgePoints(result).find(item=>item.knowledge_point===assessment.knowledgePoint);
    host.innerHTML=`<p class="analytics-assessment-active-note">正在查看知识点「${escapeHtml(assessment.knowledgePoint)}」${point?.low_sample?' <span class="analytics-low-sample">样本较小</span>':''} <button type="button" class="text-button" data-assessment-kp-clear>清除知识点筛选</button></p>`;
  }
  function renderAssessmentPoints(result,{focusPoint}={}) {
    const host=node('analytics-assessment-points');if(!host)return;
    const points=assessmentKnowledgePoints(result);
    host.innerHTML=points.length?`<div class="analytics-kp-grid">${points.map(point=>{
      const title=point.knowledge_point||'未标注知识点', selected=assessment.knowledgePoint===title;
      const answered=Number(point.answered_learners)||0, count=Number(point.question_count)||0;
      const low=point.low_sample===true;
      const first=assessmentPercent(point.first_try_accuracy), latest=assessmentPercent(point.latest_accuracy);
      const value=percentageNumber(point.first_try_accuracy);
      const aria=`${title}，首次正确率 ${first}，订正后 ${latest}，${answered} 位学生作答，${count} 道题${low?'，样本较小':''}`;
      return `<button type="button" class="analytics-kp-row${selected?' selected':''}${low?' low-sample':''}" data-assessment-kp="${escapeHtml(title)}" aria-pressed="${selected}" aria-label="${escapeHtml(aria)}"><span class="analytics-kp-title">${escapeHtml(title)}${low?' <em class="analytics-low-sample">样本较小</em>':''}</span><span class="analytics-kp-value">${first}</span><span class="analytics-kp-meter" aria-hidden="true"><i style="width:${value===null?0:value}%"></i></span><span class="analytics-kp-meta">${answered} 位学生作答 · ${count} 道题 · 订正后 ${latest}</span></button>`;
    }).join('')}</div>`:'<p class="muted analytics-assessment-none">当前筛选范围暂无结构化自测题，因此不计算正确率，也不显示模拟的 0%。</p>';
    if(focusPoint!==undefined){
      const buttons=Array.from(host.querySelectorAll?.('[data-assessment-kp]')||[]);
      buttons.find(button=>button.dataset.assessmentKp===focusPoint)?.focus?.({preventScroll:true});
    }
  }
  function renderAssessmentQuestions(result) {
    const host=node('analytics-assessment-questions');if(!host)return;
    renderAssessmentActivePoint(result);
    const questions=assessmentQuestions(result,assessment.knowledgePoint);
    host.innerHTML=questions.length?`<div class="analytics-question-list">${questions.map((question,index)=>{
      const counts=Array.isArray(question.option_counts)?question.option_counts:[];
      const max=Math.max(1,...counts.map(option=>Number(option.count)||0));
      const stem=question.stem_summary||'题干摘要暂不可用';
      return `<article class="analytics-assessment-question" aria-label="自测题 ${index+1}，首次正确率 ${assessmentPercent(question.first_try_accuracy)}"><header class="analytics-question-heading"><strong>${index+1}. ${escapeHtml(stem)}</strong><span class="muted">${escapeHtml(question.knowledge_point||'未标注知识点')} · 首次正确率 ${assessmentPercent(question.first_try_accuracy)} · 订正后 ${assessmentPercent(question.latest_accuracy)}</span></header>${counts.length?`<ul class="analytics-option-list">${counts.map(option=>{
        const count=Number(option.count)||0,value=Math.round(count/max*100);
        return `<li class="analytics-option-row"><span class="analytics-option-label">${escapeHtml(assessmentOptionLetter(option.option_index))}. ${escapeHtml(option.option_text??'未命名选项')}</span><span class="analytics-option-meter" aria-hidden="true"><i style="width:${value}%"></i></span><strong class="analytics-option-count">${count} 人</strong></li>`;
      }).join('')}</ul><p class="muted analytics-question-note">首次作答选择分布 · ${Number(question.answered_learners)||0} 位学生作答 · 共 ${counts.reduce((sum,option)=>sum+(Number(option.count)||0),0)} 次首次作答</p>`:'<p class="muted analytics-option-empty">首次作答选项分布暂无数据。</p>'}</article>`;
    }).join('')}</div>`:'<p class="muted analytics-assessment-none">当前知识点暂无结构化自测题。</p>';
  }
  function renderAssessmentStudents(result) {
    const host=node('analytics-assessment-students');if(!host)return;
    const all=Array.isArray(result?.items)?result.items:[];
    const rows=assessmentStudents(result,{filter:assessment.filter,search:assessment.search,sort:assessment.sort,knowledgePoint:assessment.knowledgePoint});
    const filtering=assessment.filter!=='all'||assessment.search.trim()||assessment.knowledgePoint;
    const count=node('analytics-assessment-count');
    if(count)count.textContent=filtering?`筛选出 ${rows.length} / ${all.length} 位学生`:`${all.length} 位班级成员中，${Number(result?.summary?.participants)||0} 位参与自测`;
    if(!rows.length){host.innerHTML=`<p class="muted analytics-table-empty">${all.length?'没有符合当前条件的学生，请调整筛选、排序条件或搜索。':'当前班级尚无在籍学生成员。'}</p>`;return;}
    host.innerHTML=`<div class="analytics-assessment-table-wrap"><table class="data-table analytics-assessment-table"><caption class="sr-only">自测学生明细，按当前筛选和排序显示</caption><thead><tr><th scope="col">学生</th><th scope="col">已答 / 应答题数</th><th scope="col">首次正确率</th><th scope="col">订正后最新正确率</th><th scope="col">薄弱知识点</th><th scope="col">最近提交</th><th scope="col">操作</th></tr></thead><tbody>${rows.map(member=>{
      const answered=Number(member.answered_questions)||0,first=assessmentPercent(member.first_try_accuracy),latest=assessmentPercent(member.latest_accuracy);
      const weak=(Array.isArray(member.weak_points)?member.weak_points:[]).map(point=>escapeHtml(point)).join('、')||'—';
      const name=escapeHtml(member.display_name||'未命名学生'),number=escapeHtml(member.student_number||'学生账号'),last=escapeHtml(relativeTime(member.last_submitted_at));
      return `<tr><td data-label="学生"><strong class="analytics-student-name">${name}</strong><small class="muted analytics-student-number">${number}</small></td><td data-label="已答 / 应答题数">${answered} / ${Number(member.total_questions)||0} 题</td><td data-label="首次正确率">${answered>0?first:'—'}</td><td data-label="订正后最新正确率">${answered>0?latest:'—'}</td><td data-label="薄弱知识点">${weak}</td><td data-label="最近提交">${last}</td><td data-label="操作"><button type="button" class="text-button analytics-detail" data-member="${escapeHtml(member.member_id)}" aria-label="${escapeHtml(`查看 ${member.display_name||'该学生'} 的阅读与自测明细`)}">明细</button></td></tr>`;
    }).join('')}</tbody></table></div>`;
  }
  function classroomOptions() {
    let list=[];
    try{list=typeof classrooms==='function'?classrooms():[];if(!Array.isArray(list))list=[];}catch{}
    return list.filter(item=>item&&item.id!==undefined&&item.id!==null&&String(item.id)!==String(classroom?.id??''));
  }
  function compareOptions() {
    return classroomOptions().map((item,index)=>({id:String(item.id),name:String(item.name||'未命名班级'),color:ACCURACY_COMPARE_COLORS[index%ACCURACY_COMPARE_COLORS.length]}));
  }
  function compareKey(classId) {return [String(classId),courseId,sectionId].join('|');}
  function accuracyCardHtml(result) {
    const courses=Array.isArray(result?.course_accuracy)?result.course_accuracy:[];
    if(!courses.length)return '';
    const options=compareOptions();
    const pills=options.length?options.map(option=>`<button type="button" class="tg-class-pill" data-compare-class="${escapeHtml(option.id)}" aria-pressed="${accuracy.compare.has(option.id)}" title="${escapeHtml('对比 '+option.name)}"><i aria-hidden="true" style="--tg-c:${option.color}"></i><span>${escapeHtml(option.name)}</span></button>`).join(''):'<span class="tg-curve-note">暂无其他班级可对比</span>';
    const switchButton=(mode,label)=>`<button type="button" class="tg-metric-btn${accuracy.mode===mode?' is-active':''}" data-accuracy-mode="${mode}" aria-pressed="${accuracy.mode===mode}">${label}</button>`;
    return `<section class="panel tg-curve-card" id="analytics-course-curve" aria-labelledby="analytics-course-curve-title">
      <div class="tg-curve-head">
        <div class="tg-curve-heading"><h3 class="tg-curve-title" id="analytics-course-curve-title">教学网页配套习题正确率</h3><p class="tg-curve-sub">按教学网页对比各班级配套习题的加权正确率（题次加权，首次作答 / 订正后最新）。</p></div>
        <div class="tg-curve-controls">
          <div class="tg-metric-switch" role="group" aria-label="正确率口径">${switchButton('first','首次作答正确率')}${switchButton('latest','订正后最新正确率')}</div>
          <div class="tg-class-checks" role="group" aria-label="对比其他班级">${pills}</div>
        </div>
      </div>
      <div class="tg-curve-toolbar"><div class="tg-curve-legend" id="analytics-course-legend" aria-label="曲线图例"></div><p class="tg-curve-note" id="analytics-course-note"></p></div>
      <div class="tg-chart-stage" id="analytics-course-stage"></div>
      <p class="tg-curve-empty" id="analytics-course-empty" hidden>已接入自测，暂无作答记录</p>
    </section>`;
  }
  function detachAccuracyChart() {
    if(accuracy.observer){try{accuracy.observer.disconnect();}catch{}accuracy.observer=null;}
    if(accuracy.raf){cancelPaintFrame(accuracy.raf);accuracy.raf=0;}
    accuracy.layout=null;accuracy.lastSize='';accuracy.activePoint=null;accuracy.pinnedPoint=null;accuracy.series=[];accuracy.courses=[];accuracy.hasAny=false;
  }
  function resetAccuracyState() {
    accuracy.ticket++;
    accuracy.mode='first';accuracy.compare.clear();accuracy.cache.clear();accuracy.pending.clear();accuracy.errors.clear();
    detachAccuracyChart();
  }
  function buildAccuracyChart(size, courses, series) {
    const W=Math.max(1,Math.round(size.w)), H=Math.max(1,Math.round(size.h));
    const padL=W<360?36:46, padR=W<360?16:28, padT=20, padB=46;
    const plotW=Math.max(1,W-padL-padR), plotH=Math.max(1,H-padT-padB);
    const n=courses.length;
    const xOf=index=>padL+(n===1?plotW/2:plotW*index/(n-1));
    const yOf=value=>padT+plotH*(1-Math.max(0,Math.min(100,Number(value)||0))/100);
    const grid=[0,25,50,75,100].map(value=>{
      const y=yOf(value).toFixed(1);
      return `<line class="tg-grid-line" x1="${padL}" y1="${y}" x2="${(W-padR).toFixed(1)}" y2="${y}"></line><text class="tg-axis-text" x="${padL-8}" y="${(Number(y)+4).toFixed(1)}" text-anchor="end">${value}%</text>`;
    }).join('');
    const single=n===1;
    // 首尾课程标签分别向绘图区内侧展开（start/end），字符上限同时受槽宽与 14/8 字号上限约束，避免在舞台边缘被裁切或与相邻刻度相撞。
    const maxChars=Math.min(W<420?8:14,Math.max(3,Math.floor((plotW/n-6)/16.5)));
    const xLabels=courses.map((course,index)=>{
      const anchor=single?'middle':(index===0?'start':(index===n-1?'end':'middle'));
      return `<text class="tg-axis-text" x="${xOf(index).toFixed(1)}" y="${H-14}" text-anchor="${anchor}">${escapeHtml(shortChartLabel(course.title||'未命名课程',maxChars))}</text>`;
    }).join('');
    let hasAny=false;
    const seriesMarkup=series.map(entry=>{
      const values=courses.map(course=>accuracyValue(entry.byCourse.get(String(course.course_id)),accuracy.mode));
      if(values.some(value=>value!==null))hasAny=true;
      const runs=[];let run=[];
      values.forEach((value,index)=>{
        if(value===null){if(run.length)runs.push(run);run=[];return;}
        run.push({index,x:xOf(index),y:yOf(value),value});
      });
      if(run.length)runs.push(run);
      const lines=runs.filter(items=>items.length>=2).map(items=>{
        const line=smoothPath(items,padT,padT+plotH);
        const baseline=yOf(0);
        const area=`${line} L ${items[items.length-1].x.toFixed(1)} ${baseline.toFixed(1)} L ${items[0].x.toFixed(1)} ${baseline.toFixed(1)} Z`;
        return `<path class="tg-curve-area" d="${area}" fill="${entry.color}" fill-opacity=".12" style="fill:${entry.color}"></path><path class="tg-curve-line" d="${line}" fill="none" stroke="${entry.color}" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round" style="stroke:${entry.color}"></path>`;
      }).join('');
      const dots=runs.flat().map(point=>`<circle class="tg-curve-dot${single?' tg-curve-single-dot':''}" data-series="${escapeHtml(entry.id)}" data-point="${point.index}" cx="${point.x.toFixed(1)}" cy="${point.y.toFixed(1)}" r="${single?6.5:4.5}" fill="${entry.color}" stroke="#ffffff" stroke-width="2.2" style="fill:${entry.color}"></circle>`).join('');
      return lines+dots;
    }).join('');
    const bandW=plotW/n;
    const hits=courses.map((course,index)=>{
      const cx=xOf(index);
      const label=`查看《${course.title||'未命名课程'}》各班级正确率`;
      return `<rect class="tg-curve-hit" data-point="${index}" tabindex="0" role="button" aria-label="${escapeHtml(label)}" x="${Math.max(padL-bandW/2,cx-bandW/2).toFixed(1)}" y="${padT}" width="${bandW.toFixed(1)}" height="${plotH}" fill="transparent" pointer-events="all"></rect>`;
    }).join('');
    const markup=`<svg class="tg-chart-svg" viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" aria-label="各班级教学网页配套习题正确率曲线">
      ${grid}
      <line class="tg-crosshair" id="analytics-course-crosshair" x1="${padL}" y1="${padT}" x2="${padL}" y2="${(padT+plotH).toFixed(1)}" style="opacity:0"></line>
      ${seriesMarkup}
      ${xLabels}
      ${hits}
    </svg><div class="tg-chart-tip" id="analytics-course-tip" role="status" aria-live="polite"></div>`;
    return {markup,layout:{W,H,padL,padR,padT,padB,plotW,plotH,xOf,yOf},hasAny};
  }
  function accuracyTipHtml(index) {
    const course=accuracy.courses?.[index]||{};
    const modeLabel=accuracy.mode==='first'?'首次作答正确率':'订正后最新正确率';
    const rows=(accuracy.series||[]).map(series=>{
      const entry=series.byCourse?.get(String(course.course_id));
      const value=accuracyValue(entry,accuracy.mode);
      const answered=Number(entry?.answered_learners)||0, questions=Number(entry?.question_count)||0;
      const meta=entry?`${answered} 人作答 · ${questions} 题`:'未覆盖该课程';
      const display=value===null?'暂无作答':formatAccuracy(value);
      return `<div class="tg-tip-row"><span class="tg-tip-left"><i class="tg-tip-dot" style="background:${series.color}"></i>${escapeHtml(series.name)}</span><span class="tg-tip-val">${display}<span class="tg-tip-meta">${meta}</span></span></div>`;
    }).join('');
    return `<div class="tg-tip-title">《${escapeHtml(course.title||'未命名课程')}》</div><div class="tg-tip-sub">${modeLabel} · 题次加权 · 共 ${Number(course.question_count)||0} 道结构化题</div><div class="tg-tip-rows">${rows}</div>`;
  }
  function renderAccuracyLegend(options) {
    const legend=node('analytics-course-legend'), note=node('analytics-course-note'), empty=node('analytics-course-empty');
    if(!legend)return;
    const items=[`<span class="tg-legend-item"><i class="tg-legend-dot" style="background:${ACCURACY_PRIMARY_COLOR}"></i>${escapeHtml(String(classroom?.name||'当前班级'))}<small>（当前班级）</small></span>`];
    const loading=[], errors=[];
    for(const option of options){
      if(!accuracy.compare.has(option.id))continue;
      const key=compareKey(option.id);
      const failed=accuracy.errors.has(key), cached=accuracy.cache.has(key), pending=accuracy.pending.has(key);
      let tag='';
      if(failed){tag='<small>（读取失败）</small>';errors.push(option.name);}
      else if(cached){tag='';}
      else if(pending){tag='<small>（读取中…）</small>';loading.push(option.name);}
      else tag='<small>（等待读取）</small>';
      items.push(`<span class="tg-legend-item"><i class="tg-legend-dot" style="background:${option.color}"></i>${escapeHtml(option.name)}${tag}</span>`);
    }
    legend.innerHTML=items.join('');
    if(note){
      let text='悬停、聚焦或点击节点查看各班正确率；无作答的课程不绘制节点，也不按 0% 计。';
      if(loading.length)text=`正在读取对比班级数据：${loading.join('、')}…`;
      if(errors.length)text=`${errors.join('、')} 的对比数据暂时无法读取，已保留当前班级曲线；可取消后重试。`;
      note.textContent=text;
    }
    if(empty)empty.hidden=Boolean(accuracy.hasAny);
  }
  function syncAccuracyControls() {
    const card=node('analytics-course-curve');
    if(!card||typeof card.querySelectorAll!=='function')return;
    for(const button of Array.from(card.querySelectorAll('[data-accuracy-mode]'))){
      const active=button.dataset?.accuracyMode===accuracy.mode;
      button.classList?.toggle?.('is-active',active);
      button.setAttribute?.('aria-pressed',String(active));
    }
    for(const button of Array.from(card.querySelectorAll('[data-compare-class]'))){
      button.setAttribute?.('aria-pressed',String(accuracy.compare.has(String(button.dataset?.compareClass))));
    }
  }
  function bindAccuracyStage(stage) {
    if(!stage)return;
    const pointIndex=event=>{
      const hit=event.target?.closest?.('.tg-curve-hit');if(!hit)return null;
      const index=Number(hit.dataset?.point);return Number.isInteger(index)?index:null;
    };
    const hover=event=>{const index=pointIndex(event);if(index!==null)showAccuracyPoint(index);};
    stage.onmousemove=hover;stage.onmouseover=hover;
    stage.onmouseleave=()=>{if(accuracy.pinnedPoint!==null)showAccuracyPoint(accuracy.pinnedPoint);else hideAccuracyPoint();};
    stage.onclick=event=>{
      const index=pointIndex(event);
      if(index===null){accuracy.pinnedPoint=null;hideAccuracyPoint();return;}
      if(accuracy.pinnedPoint===index){accuracy.pinnedPoint=null;hideAccuracyPoint();return;}
      accuracy.pinnedPoint=index;showAccuracyPoint(index);
    };
    const focus=event=>{const index=pointIndex(event);if(index!==null)showAccuracyPoint(index);};
    bindFocusWithin(stage, focus, event=>{
      const next=event.relatedTarget;
      if(next&&typeof stage.contains==='function'&&stage.contains(next))return;
      if(accuracy.pinnedPoint!==null)showAccuracyPoint(accuracy.pinnedPoint);else hideAccuracyPoint();
    });
    stage.onkeydown=event=>{
      if(event.key==='Escape'){if(accuracy.pinnedPoint!==null||accuracy.activePoint!==null){event.preventDefault?.();accuracy.pinnedPoint=null;hideAccuracyPoint();}return;}
      const index=pointIndex(event);if(index===null)return;
      if(event.key==='Enter'||event.key===' '||event.key==='Spacebar'){
        event.preventDefault?.();
        if(accuracy.pinnedPoint===index){accuracy.pinnedPoint=null;hideAccuracyPoint();}else{accuracy.pinnedPoint=index;showAccuracyPoint(index);}
        return;
      }
      const total=accuracy.courses?.length||0;let next=null;
      if(event.key==='ArrowRight'||event.key==='ArrowDown')next=(index+1)%total;
      else if(event.key==='ArrowLeft'||event.key==='ArrowUp')next=(index-1+total)%total;
      else if(event.key==='Home')next=0;else if(event.key==='End')next=total-1;
      if(next===null)return;event.preventDefault?.();
      const hits=typeof stage.querySelectorAll==='function'?Array.from(stage.querySelectorAll('.tg-curve-hit')):[];
      hits[next]?.focus?.({preventScroll:true});showAccuracyPoint(next);
    };
  }
  function showAccuracyPoint(index) {
    const layout=accuracy.layout, course=accuracy.courses?.[index];
    if(!layout||!course)return;
    const stage=node('analytics-course-stage');if(!stage)return;
    const x=layout.xOf(index);
    const cross=node('analytics-course-crosshair');
    if(cross){const value=x.toFixed(1);cross.setAttribute('x1',value);cross.setAttribute('x2',value);cross.classList?.add?.('is-visible');if(cross.style)cross.style.opacity='1';}
    const dots=typeof stage.querySelectorAll==='function'?Array.from(stage.querySelectorAll('.tg-curve-dot')):[];
    for(const dot of dots)dot.classList?.toggle?.('is-active',Number(dot.dataset?.point)===index);
    let y=layout.padT+layout.plotH/2, found=false;
    for(const series of accuracy.series||[]){
      const value=accuracyValue(series.byCourse.get(String(course.course_id)),accuracy.mode);
      if(value===null)continue;
      const pointY=layout.yOf(value);
      if(!found||pointY<y){y=pointY;found=true;}
    }
    const tip=node('analytics-course-tip');if(!tip)return;
    tip.innerHTML=accuracyTipHtml(index);
    positionChartTip(tip,stage,x,y,layout.W,layout.H);
    tip.classList?.add?.('is-visible');
    accuracy.activePoint=index;
  }
  function hideAccuracyPoint() {
    accuracy.activePoint=null;
    const cross=node('analytics-course-crosshair');
    if(cross){cross.classList?.remove?.('is-visible');if(cross.style)cross.style.opacity='0';}
    const stage=node('analytics-course-stage');
    const dots=stage&&typeof stage.querySelectorAll==='function'?Array.from(stage.querySelectorAll('.tg-curve-dot')):[];
    for(const dot of dots)dot.classList?.remove?.('is-active');
    node('analytics-course-tip')?.classList?.remove?.('is-visible');
  }
  function renderAccuracyChart({local=false}={}) {
    if(!active)return;
    const result=assessment.data;
    const courses=Array.isArray(result?.course_accuracy)?result.course_accuracy:[];
    const stage=node('analytics-course-stage');
    if(!stage||!courses.length)return;
    const size=measureChartStage(stage);if(!size)return;
    const primary={id:'primary',name:String(classroom?.name||'当前班级'),color:ACCURACY_PRIMARY_COLOR,primary:true,byCourse:new Map(courses.map(entry=>[String(entry.course_id),entry]))};
    const options=compareOptions();
    const compareSeries=options.filter(option=>accuracy.compare.has(option.id)).map(option=>{
      const cached=accuracy.cache.get(compareKey(option.id));
      const entries=Array.isArray(cached?.course_accuracy)?cached.course_accuracy:[];
      return {id:option.id,name:option.name,color:option.color,primary:false,byCourse:new Map(entries.map(entry=>[String(entry.course_id),entry]))};
    });
    accuracy.courses=courses;accuracy.series=[primary,...compareSeries];
    const built=buildAccuracyChart(size,courses,accuracy.series);
    accuracy.hasAny=built.hasAny;
    stage.innerHTML=built.markup;
    accuracy.layout=built.layout;accuracy.lastSize=size.w+'x'+size.h;
    if(local&&stage.classList){
      stage.classList.remove('is-updating');void stage.offsetWidth;stage.classList.add('is-updating');
    }
    bindAccuracyStage(stage);
    syncAccuracyControls();
    renderAccuracyLegend(options);
    if(accuracy.activePoint!==null&&accuracy.activePoint<courses.length)showAccuracyPoint(accuracy.activePoint);
    else hideAccuracyPoint();
  }
  function ensureCompareClass(classId) {
    if(!active||!classroom)return Promise.resolve(null);
    const id=String(classId), key=compareKey(id);
    if(accuracy.cache.has(key))return Promise.resolve(accuracy.cache.get(key));
    if(accuracy.pending.has(key))return accuracy.pending.get(key);
    const ticket=accuracy.ticket, scope=assessmentScope();
    const query=new URLSearchParams();if(courseId)query.set('course_id',courseId);if(sectionId)query.set('section_id',sectionId);
    const request=(async()=>{
      try{
        const result=await api('/classrooms/'+encodeURIComponent(id)+'/learning-analytics/assessments'+(query.size?'?'+query:''));
        if(!active||ticket!==accuracy.ticket||scope!==assessmentScope())return null;
        accuracy.cache.set(key,result);accuracy.errors.delete(key);
        return result;
      }catch(error){
        if(active&&ticket===accuracy.ticket&&scope===assessmentScope())accuracy.errors.set(key,String(error?.message||'网络错误'));
        return null;
      }finally{
        accuracy.pending.delete(key);
        if(active&&ticket===accuracy.ticket&&scope===assessmentScope()&&accuracy.compare.has(id)&&ui.tab==='assessment')renderAccuracyChart();
      }
    })();
    accuracy.pending.set(key,request);
    return request;
  }
  function setupAccuracyChart(result) {
    detachAccuracyChart();
    const courses=Array.isArray(result?.course_accuracy)?result.course_accuracy:[];
    if(!courses.length)return;
    const stage=node('analytics-course-stage');
    if(!stage)return;
    const size=measureChartStage(stage);
    if(size)renderAccuracyChart();
    if(typeof ResizeObserver==='undefined')return;
    try{
      accuracy.observer=new ResizeObserver(()=>{
        if(!active)return;
        cancelPaintFrame(accuracy.raf);
        accuracy.raf=nextPaintFrame(()=>{
          accuracy.raf=0;
          if(!active)return;
          const target=node('analytics-course-stage');if(!target)return;
          const next=measureChartStage(target);
          if(!next){accuracy.lastSize='';return;}
          if(accuracy.lastSize&&accuracy.lastSize===next.w+'x'+next.h)return;
          renderAccuracyChart();
        });
      });
      accuracy.observer.observe(stage);
    }catch{accuracy.observer=null;}
  }
  function renderAssessment(result) {
    const host=node('analytics-assessment-body');if(!host)return;
    if(result?.capabilities?.assessments===false){detachAccuracyChart();renderAssessmentUnavailable(result);return;}
    const points=assessmentKnowledgePoints(result),summary=result?.summary||{};
    const filterOptions=[['all','全部'],['unparticipated','未参与'],['low','首次正确率低于 60%'],['complete','全部已答']]
      .map(([value,label])=>`<option value="${value}"${assessment.filter===value?' selected':''}>${label}</option>`).join('');
    const sortOptions=[['first','首次正确率从低到高'],['latest','订正后正确率从低到高'],['recent','最近提交优先'],['name','姓名排序']]
      .map(([value,label])=>`<option value="${value}"${assessment.sort===value?' selected':''}>${label}</option>`).join('');
    if(host.setAttribute)host.setAttribute('aria-busy','false');
    const covered=(Array.isArray(result?.covered_courses)?result.covered_courses:[]).map(course=>`《${escapeHtml(course.title||'未命名课程')}》`).join('、');
    const uncovered=(Array.isArray(result?.uncovered_courses)?result.uncovered_courses:[]).map(course=>`《${escapeHtml(course.title||'未命名课程')}》`).join('、');
    const coverage=uncovered?`<p class="analytics-assessment-coverage"><strong>统计覆盖：</strong>已接入 ${covered||'—'}；尚未接入 ${uncovered}，下方自测结果仅覆盖已接入课程。</p>`:'';
    host.innerHTML=`<div class="analytics-assessment-summary">
        <div class="analytics-assessment-heading"><div><span class="analytics-evidence-eyebrow">独立证据 · 首次作答与订正</span><h2>自测结果</h2><p class="muted">仅统计当前班级、当前发布版本的已发布结构化自测题；不混入阅读进度或练习反馈。</p></div><p class="muted analytics-assessment-updated">数据校验时间：${escapeHtml(activityTime(result?.checked_at))}</p></div>
        ${coverage}
        <div class="analytics-assessment-metrics">
          ${assessmentMetric('analytics-assess-participation','参与自测人数（参与率）',`${Number(summary.participants)||0} 人`,`参与率 ${assessmentPercent(summary.participation_rate)} · 班级 ${Number(summary.members)||0} 人`,'users')}
          ${assessmentMetric('analytics-assess-first','本平台首次作答正确率',assessmentPercent(summary.first_try_accuracy),'只看每题首次作答，不混入订正','check')}
          ${assessmentMetric('analytics-assess-latest','订正后最新正确率',assessmentPercent(summary.latest_accuracy),'采用当前版本最新作答；无作答时显示 —','clock')}
          ${assessmentMetric('analytics-assess-completed','全部题目已答人数',`${Number(summary.completed_all_learners)||0} 人`,`共 ${Number(summary.total_questions)||0} 道结构化题 · ${Number(summary.total_submissions)||0} 次提交`,'book')}
        </div>
        ${accuracyCardHtml(result)}
        <p class="muted analytics-assessment-evidence-note">首次正确率的分母是已产生的首次作答，参与率的分母是班级在籍成员。未参与不按 0 分计入首次正确率。“—”表示暂无数据，不代表 0%。</p>
        <section class="analytics-assessment-section" aria-labelledby="analytics-assessment-points-heading"><div class="analytics-assessment-section-heading"><div><h3 id="analytics-assessment-points-heading">薄弱知识点</h3><p class="muted">按首次正确率从低到高排列；少于 3 人作答会标注“样本较小”。点击知识点可下钻题目与学生。</p></div><p class="muted analytics-section-caveat">“薄弱知识点”指首次作答出错的知识点，不等于长期未掌握。</p></div><div id="analytics-assessment-points" class="analytics-assessment-points"></div></section>
        <section class="analytics-assessment-section" aria-labelledby="analytics-assessment-questions-heading"><div class="analytics-assessment-section-heading"><div><h3 id="analytics-assessment-questions-heading">首次作答 · 题目与选项分布</h3><p class="muted">展示题目数量与选项人数；按首次作答统计正确率，不把订正后的结果混入首次正确率。</p></div></div><div id="analytics-assessment-active-point"></div><div id="analytics-assessment-questions" class="analytics-assessment-questions"></div></section>
        <section class="analytics-assessment-section" aria-labelledby="analytics-assessment-students-heading"><div class="analytics-assessment-section-heading"><div><h3 id="analytics-assessment-students-heading">学生自测明细</h3><p class="muted">低于 60% 指首次正确率；未参与是尚未产生自测作答记录，不直接判定为未掌握。</p></div><p class="muted" id="analytics-assessment-count" role="status" aria-live="polite"></p></div>
          <div class="analytics-assessment-filters"><label>自测参与<select id="analytics-assess-filter">${filterOptions}</select></label><label>排序<select id="analytics-assess-sort">${sortOptions}</select></label><label class="analytics-assessment-search">搜索学生<input id="analytics-assess-search" type="search" placeholder="姓名或学号" value="${escapeHtml(assessment.search)}"></label><button type="button" class="btn small" id="analytics-assess-reset">清除自测筛选</button></div>
          <div id="analytics-assessment-students" class="analytics-assessment-students"></div>
        </section><p class="muted analytics-assessment-disclaimer">自测正确率按题目独立统计，不等同于课程综合成绩、考试成绩或长期掌握程度；旧发布版本与其它班级记录不计入当前结果。</p></div>`;
    setupAccuracyChart(result);
    renderAssessmentPoints(result);renderAssessmentQuestions(result);renderAssessmentStudents(result);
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
    const memberHint=node('analytics-member-count-hint');if(memberHint)memberHint.textContent=`${summary.members-summary.active_learners} 人暂无记录`;
    const completionHint=node('analytics-completion-hint');if(completionHint)completionHint.textContent=summary.content_completion_rate==null?(summary.members?'尚未发布课程':'尚无班级成员'):`${summary.completed_sections}/${summary.total_sections} 人次已标记`;
    const startedHint=node('analytics-started-hint');if(startedHint)startedHint.textContent=summary.members?`占班级 ${Math.round(summary.active_learners/summary.members*100)}%`:'暂无数据';
    const finishedHint=node('analytics-finished-hint');if(finishedHint)finishedHint.textContent=summary.members?`占班级 ${Math.round(summary.finished_learners/summary.members*100)}%`:'暂无数据';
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
      if(ui.tab==='assessment')ensureAssessment({force:true,background});
      if(ui.tab==='experiment')ensureExperiment({force:true,background});
      status((manual?'刷新完成 · ':'')+`${result.summary.active_learners} 人有阅读记录 · 每 15 秒自动刷新`);
    } catch(error) {
      if(!active||ticket!==generation)return;
      // A republished course can remove a selected section; recover the catalog.
      if(['ANALYTICS_COURSE_NOT_FOUND','ANALYTICS_SECTION_NOT_FOUND'].includes(error.code)){
        if(error.code==='ANALYTICS_COURSE_NOT_FOUND' && courseId){await changeFilter('','');return;}
        if(sectionId){await changeFilter(courseId,'');return;}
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
    resetAssessment(true);
    resetExperiment(true);
    resetTrendState();
    if(ui.tab==='assessment')renderAssessmentWaiting('课程或小节范围已改变，正在读取所选范围的主学情。');
    if(ui.tab==='experiment')renderExperimentWaiting('课程范围已改变，正在读取所选范围的实验结果。');
    ui.state='';node('analytics-state').value='';
    for(const id of ['analytics-chart-donut','analytics-chart-first-record','analytics-chart-bars'])node(id).innerHTML='';
    for(const id of ['analytics-chart-donut-note','analytics-trend-note','analytics-chart-bars-note','analytics-completion-hint','analytics-started-hint','analytics-finished-hint'])node(id).textContent='';
    node('analytics-comparison').hidden=true;
    node('analytics-course-filter').value=course;
    node('analytics-section-filter').value=section;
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
    async showStudent(id){
      const member=data?.items.find(item=>item.member_id===id);if(!member)return;
      const title=member.display_name+' · 学习明细',startedScope=assessmentScope();
      const detailFor=result=>result?.items?.find(item=>item.member_id===id)||null;
      if(data?.capabilities?.assessments!==true){
        openDialog(title,studentAnalyticsDetail(member,{notice:'当前课程尚未接入结构化自测题库，仅展示阅读记录。'}));return;
      }
      let result=assessment.data&&assessment.scopeKey===startedScope?assessment.data:null;
      if(result){
        const detail=detailFor(result);
        openDialog(title,studentAnalyticsDetail(member,{assessment:detail,questions:result.questions||[],notice:detail?'':'该学生暂未出现在当前自测结果中。'}));return;
      }
      openDialog(title,studentAnalyticsDetail(member,{notice:'正在读取自测结果与作答明细…'}));
      await loadAssessments();
      if(!active||startedScope!==assessmentScope())return;
      if(!assessment.data||assessment.scopeKey!==startedScope){
        openDialog(title,studentAnalyticsDetail(member,{notice:'自测结果暂时无法读取，先展示阅读明细；可稍后重试。'}));return;
      }
      result=assessment.data;const detail=detailFor(result);
      openDialog(title,studentAnalyticsDetail(member,{assessment:detail,questions:result.questions||[],notice:detail?'':'该学生暂未出现在当前自测结果中。'}));
    }};
}
