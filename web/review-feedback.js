const list=value=>Array.isArray(value)?value:[];
const key=block=>String(block.id||block.block_id||'');
const bodyText=body=>typeof body==='string'?body:String(body?.text||body?.caption||'');
const shortTitle=value=>{const text=String(value||'课程资源').replace(/\s+/g,' ').trim();return text.length>36?text.slice(0,36)+'...':text;};
const WORD_CHECK_LABELS={source_coverage:'教材内容覆盖',formulas:'公式保真与一致性',word_render:'Word 排版与可编辑性',web_runtime:'网页交互与运行',labs_runtime:'Python 实验运行'};
const CHECK_STATUS_LABELS={passed:'已通过',failed:'未通过',not_verified:'未验证',skipped:'未执行'};
const reviewIssue=value=>typeof value==='string'?{message:value}:value&&typeof value==='object'?value:{};
const issueMessage=issue=>issue.problem||issue.message||issue.description||issue.detail||issue.summary||'';
const evidenceText=value=>{
  if(typeof value==='string')return value;
  if(Array.isArray(value))return value.map(evidenceText).filter(Boolean).join('；');
  if(value&&typeof value==='object'){
    const parts=[value.summary||value.message||value.detail,evidenceText(value.paths||value.path)].filter(Boolean);
    return parts.length?parts.join('；'):JSON.stringify(value);
  }
  return '';
};

export function reviewFindings(evidence){
  const review=evidence?.final_review_report||evidence?.review_report||{};
  return {gaps:list(evidence?.design_blueprint?.capability_gaps),issues:list(review.issues),review};
}

export function improvementSuggestion(gap,evidence){
  const index=list(evidence?.design_blueprint?.capability_gaps).indexOf(gap);
  const action=list(evidence?.gap_resolution?.actions).find(row=>row.gap_index===index);
  if(action)return {text:action.action,limitation:action.limitation,implemented:action.resource_ids?.length>0};
  if(/蒙特卡洛|违约|资产组合/.test(gap.requested_mechanism||''))return {text:'先补齐独立资产与资产重叠的机制说明、固定资本与固定个体违约概率两种规则的对照，以及条件违约的计算练习。有原文概率时制作标明来源的对照图；没有数据时不编造概率。',limitation:'可复现抽样、随机种子与违约统计需要平台增加模拟组件，不能由教师填写说明来完成。当前优化不会把静态对照说成已运行的蒙特卡洛实验。'};
  return {text:'根据现有教材补齐这项机制的解释、对照案例与练习；能够由现有实验实现的部分直接制作，并在结果中说明实际完成范围。',limitation:'缺少的计算组件由平台负责扩展，教师只需按需说明教学目标，无须补写算法。'};
}

export function visibleGenerationWarnings(warnings,evidence){
  const {review}=reviewFindings(evidence);
  const formulaChecks=list(review.checks).filter(check=>check?.id==='formulas');
  const formulaVerified=Boolean(evidence?.word_authoring_job_id)&&formulaChecks.length>0&&formulaChecks.every(check=>check.status==='passed');
  return list(warnings).filter(warning=>{
    if(!formulaVerified||typeof warning!=='string')return true;
    // These are source-import diagnostics; a verified Word formula check replaces them.
    return !(/^有 \d+ 个公式未能转成 LaTeX，课件里会显示为线性文本；OMML 原文已保留，请教师逐条核对$/.test(warning)
      ||warning==='未配置本机 OMML2MML.XSL：MathML 交叉校验不可用（不影响 LaTeX 主路径）');
  }).map(warning=>{
    if(typeof warning!=='string')return warning;
    if(/任务书列出.*尚未支持.*请教师确认/.test(warning))return '部分交互需要平台扩展，已提供可执行的优化建议，无需教师补写算法。';
    if(warning.startsWith('审核未通过：'))return '自动复核仍有待改进项，可让制作助手按建议继续修订；当前保留为可编辑草稿。';
    return warning;
  });
}

export function renderWordReviewAcceptance(evidence,{esc}){
  if(!evidence?.word_authoring_job_id)return '';
  const {review}=reviewFindings(evidence),checks=list(review.checks).filter(check=>check&&typeof check==='object');
  const expected=Object.keys(WORD_CHECK_LABELS),byId=new Map(checks.map(check=>[check.id,check]));
  const passed=expected.filter(id=>byId.get(id)?.status==='passed').length;
  const changed=Boolean(evidence.teacher_changes?.requires_review);
  const verdict=changed?'教师修改后待复核':({pass:'审核通过',revise:'仍需修订',not_run:'尚未审核'}[review.verdict]||'尚无审核结论');
  const rows=expected.map(id=>{
    const check=byId.get(id)||{},detail=check.summary||check.message||'',proof=evidenceText(check.evidence);
    return `<li><strong>${esc(WORD_CHECK_LABELS[id])}</strong>：${esc(CHECK_STATUS_LABELS[check.status]||'尚未记录')}${detail?`<p>${esc(detail)}</p>`:''}${proof?`<p class="muted">核验依据：${esc(proof)}</p>`:''}${check.evidence_path?`<p class="muted">记录文件：<code>${esc(check.evidence_path)}</code></p>`:''}</li>`;
  }).join('');
  return `<details class="panel interaction-acceptance word-review-acceptance"><summary>Word 制作与验收 <span class="tag">${passed} / ${expected.length} 项检查通过</span></summary><div class="panel-body"><p class="muted">${changed?'教师已修改，以下为生成时的历史审核记录；请对修改后的成果重新复核。':'以下记录对应 DSH 本次生成的 Word 教案、完整网页与 Python 实验；后续修改需要重新复核。'}</p><p><strong>质量审核</strong> ${esc(verdict)}</p>${review.summary||review.message?`<p>${esc(review.summary||review.message)}</p>`:''}<ul class="word-review-checks">${rows}</ul><p class="muted">制作记录：<code>${esc(evidence.word_authoring_job_id)}</code></p></div></details>`;
}

export function renderReviewFeedback(evidence,{blocks=[],resources=[],esc}){
  const {gaps,issues,review}=reviewFindings(evidence);
  if(!gaps.length&&!issues.length&&review.verdict!=='revise')return '';
  const sourceInfo=refs=>{
    const index=blocks.findIndex(block=>list(refs).some(ref=>key(block)===ref||list(block.source_refs||block.source_anchor).includes(ref)));
    let heading='';
    for(let i=0;i<=index;i++)if((blocks[i].type||blocks[i].block_type)==='heading')heading=bodyText(blocks[i].content);
    return {index,title:heading||'教材正文',ref:list(refs)[0]||''};
  };
  const sourceAction=refs=>{
    const source=sourceInfo(refs);
    return `<span class="muted">${esc(source.title)}</span>${source.ref?`<button type="button" class="text-button" data-course-action="review-source~${esc(encodeURIComponent(source.ref))}">查看对应正文</button>`:''}`;
  };
  const related=refs=>resources.map((resource,index)=>({resource,index})).filter(({resource})=>
    list(refs).some(ref=>ref===resource.source_block_id||list(resource.source_block_ids||resource.design?.source_block_ids).includes(ref)));
  const gapRows=gaps.map((gap,index)=>{
    const replacements=related(gap.source_block_ids);
    const suggestion=improvementSuggestion(gap,evidence);
    return `<li><details class="review-finding" data-disclosure-key="${esc(JSON.stringify(['gap',gap.topic,gap.source_block_ids]))}"><summary><span>${index+1}. ${esc(gap.topic||'交互改进建议')}</span></summary><div class="review-finding-body"><p><strong>${suggestion.implemented?'本轮优化方案':'助手建议'}</strong></p><p>${esc(suggestion.text)}</p><p class="muted">${esc(suggestion.limitation||'')}</p><div class="review-finding-actions"><button type="button" class="btn primary" data-course-action="improve-gap~${index}">按建议优化这一项</button><button type="button" class="btn" data-course-action="discuss-gap~${index}">补充要求</button></div><details class="review-technical-detail"><summary>查看原始需求与能力限制</summary><dl><dt>交互目标</dt><dd>${esc(gap.requested_mechanism||'尚未记录')}</dd><dt>平台限制</dt><dd>${esc(gap.reason||'尚未记录原因')}</dd></dl></details><div class="review-finding-actions">${sourceAction(gap.source_block_ids)}</div>${replacements.length?`<div class="review-replacements"><span>相关已生成资源</span>${replacements.map(({resource,index})=>`<button type="button" class="text-button" data-review-resource="${index}" title="${esc(resource.title||'课程资源')}">${esc(shortTitle(resource.title))}</button>`).join('')}</div>`:''}</div></details></li>`;
  }).join('');
  const issueRows=issues.map((value,index)=>{
    const issue=reviewIssue(value);
    const item=list(evidence?.design_blueprint?.items).find(item=>item.item_id===issue.item_id);
    const message=issueMessage(issue);
    const label=item?.title||issue.title||({'test':'运行结果检查','content':'教学内容检查','pedagogy':'教学设计检查','contract':'资源格式检查'}[issue.category])||message||'待检查项目';
    const severity=({error:'待解决',failed:'待解决',blocking:'待解决',critical:'待解决',warning:'提醒',warn:'提醒',info:'提示',note:'提示'})[String(issue.severity||'').toLowerCase()]||issue.severity||'';
    const paths=[...new Set(list(Array.isArray(issue.paths)?issue.paths:issue.paths?[issue.paths]:issue.path?[issue.path]:[]).filter(path=>typeof path==='string'&&path))];
    const source=list(issue.source_block_ids).length||!evidence?.word_authoring_job_id?`<div class="review-finding-actions">${sourceAction(issue.source_block_ids)}</div>`:'';
    return `<li><details class="review-finding" data-disclosure-key="${esc(JSON.stringify(['issue',issue.id||index,label,issue.source_block_ids]))}"><summary><span>${index+1}. ${esc(shortTitle(label))}</span>${severity?` <span class="tag">${esc(severity)}</span>`:''}</summary><div class="review-finding-body"><p>${esc(message||'待检查项目')}</p>${issue.requested_fix?`<p><strong>建议处理：</strong>${esc(issue.requested_fix)}</p>`:''}${paths.length?`<p class="muted">涉及文件：${paths.map(path=>`<code>${esc(path)}</code>`).join('、')}</p>`:''}${source}</div></details></li>`;
  }).join('');
  return `<section class="review-feedback" id="review-findings" aria-label="课件优化建议"><div class="review-feedback-heading"><h2>${gaps.length?`${gaps.length} 项交互改进建议`:'课件改进建议'}</h2><p>助手根据建议修订课件，完成后你可以预览并继续提出修改。</p><div class="row"><button type="button" class="btn primary" data-course-action="improve-course">按建议优化课件</button><button type="button" class="btn" data-course-action="discuss-course">告诉助手怎么改</button></div></div>${gaps.length?`<div id="review-gaps"><ol class="review-finding-list">${gapRows}</ol></div>`:''}${issues.length||review.verdict==='revise'?`<details id="review-issues" class="review-issues-disclosure"><summary>自动复核记录（${issues.length}）</summary>${issues.length?`<ol class="review-finding-list">${issueRows}</ol>`:'<p>没有逐条问题记录，助手会重新检查当前课件并修订。</p>'}</details>`:''}</section>`;
}
