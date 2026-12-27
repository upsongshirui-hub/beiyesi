'use strict';
const XZ = window.__XZ_BASE__ ?? '/xiaozhen';
const $ = selector => document.querySelector(selector);
const desk = $('#desk');
let xh = new URLSearchParams(location.search).get('xh') || '';
const number = n => Number(n).toLocaleString('zh-CN', {maximumFractionDigits:2});
const pct = n => number(100*n)+'%';
const money = n => number(n)+' 万元';
const escapeText = s => String(s).replace(/[&<>"']/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
const metrics = pairs => '<div class="metrics">'+pairs.map(([label,value])=>'<div><small>'+label+'</small><b>'+value+'</b></div>').join('')+'</div>';
const objectiveName = {cash:'现金净收益',relationship:'含客户流失代价的决策收益'};
const cellName = {tn:'TN · 放行正常',fn:'FN · 漏放违约',fp:'FP · 误拒正常',tp:'TP · 拦下违约'};
let state, draft, pending = false;
let stage, ticket = '';
async function placement(track) {
  const res = await fetch(XZ+'/api/jingji/placement',{method:'POST',keepalive:!track,
    headers:{'Content-Type':'application/json','X-Town-Practice':ticket},body:JSON.stringify({track})});
  if(!res.ok) throw Error('未进入本岗位，请从银行客户页重新选择实训。');
  ticket=(await res.json()).ticket || '';
}
window.addEventListener('pagehide',()=>{if(ticket) placement(null).catch(()=>{});});
async function request(body) {
  const res = await fetch(XZ+'/api/yinhang/'+encodeURIComponent(xh), body ? {method:'POST',headers:{'Content-Type':'application/json','X-Town-Practice':ticket},body:JSON.stringify(body)} : {headers:{'X-Town-Practice':ticket}});
  if (!res.ok) throw Error((await res.json()).detail || '暂时无法读取进度');
  return res.json();
}
async function act(body) {
  if (pending) return;
  const oldId = state.applicant?.id;
  pending = true; desk.inert = true; $('#error').textContent = '';
  try {
    state = await request({...body, attempt:state.attempt});
    if (body.kind==='restart') draft=null;
    render(); desk.inert = false;
    if (body.kind==='ask') {
      const latest=desk.querySelector('.answer:last-of-type');
      if(latest){latest.focus({preventScroll:true});latest.scrollIntoView({block:'nearest'});}
    }
    else if (body.kind==='verify') $('#sign h3')?.focus();
    else if (body.kind==='restart' || oldId !== state.applicant?.id) { window.scrollTo(0,0); desk.querySelector('h2')?.focus({preventScroll:true}); }
  } catch(e) {
    const error=(body.kind==='verify' && $('#verifyError')) || (body.kind==='sign' && $('#signError')) || $('#error');
    error.textContent=e.message; error.scrollIntoView({block:'nearest'});
  }
  finally { pending=false; desk.inert=false; }
}
function lesson(title,content) {
  $('#lesson').innerHTML='<h2>'+title+'</h2>'+content;
  $('#mobileLesson').innerHTML=$('#lesson').innerHTML;
}
$('#mobileGuide').onclick=()=>$('#guideDialog').showModal();
function render() {
  stage = state.review ? 2 : state.threshold ? 1 : 0;
  $('#restart').hidden=stage===0;
  $('#saveRound').hidden=stage!==2;
  document.querySelectorAll('nav li').forEach((li,i)=>{li.classList.toggle('active',i===stage); if(i===stage)li.setAttribute('aria-current','step');else li.removeAttribute('aria-current');});
  $('#student').textContent='存档学号 · '+state.xh;
  $('#teaching').hidden=false; $('#mobileGuide').hidden=false;
  if(stage===0) historyDesk(); else if(stage===1) counter(); else review();
  if(state.attempt>0) {
    desk.insertAdjacentHTML('beforeend','<details><summary>导出历史柜台原件</summary><label>第几份<input type="number" min="1" max="'+state.attempt+'" value="'+state.attempt+'" id="archiveNo"></label><button id="archiveDownload">下载历史记录</button></details>');
    $('#archiveDownload').onclick=async()=>{
      const index=Number($('#archiveNo').value)-1;
      try {
        const res=await fetch(XZ+'/api/yinhang/'+encodeURIComponent(xh)+'?archive='+index,{headers:{'X-Town-Practice':ticket}});
        if(!res.ok)throw Error('未找到原件。早期版本重练前未保留的原件无法恢复。');
        const url=URL.createObjectURL(await res.blob()), link=document.createElement('a');
        link.href=url;link.download='小镇银行-历史柜台-'+(index+1)+'.json';link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
      } catch(err){$('#error').textContent=err.message;}
    };
  }
}
function matrix(r, choice) {
  const cell=(symbol,label)=>'<td class="cell-'+symbol+'"><b>'+r[symbol]+'</b><small>'+symbol.toUpperCase()+' · '+label+'</small></td>';
  return '<table class="matrix"><caption>正类为违约 · 样本 '+r.total+' 笔</caption><thead><tr><th>处置</th><th>实际违约</th><th>实际正常</th></tr></thead><tbody>'+
    '<tr class="'+(choice==='拒绝'?'selected':'')+'"><th scope="row">拒绝</th>'+cell('tp','拦下')+cell('fp','误拒')+'</tr>'+
    '<tr class="'+(choice==='放款'?'selected':'')+'"><th scope="row">放款</th>'+cell('fn','漏放')+cell('tn','放行')+'</tr></tbody></table>';
}
function plot(values, chosen) {
  const lo=Math.min(0,...values), hi=Math.max(0,...values);
  const x=t=>54+(t-1)*9.5, y=v=>108-(v-lo)/Math.max(hi-lo,1)*76;
  const axis=[...new Set([hi,0,lo])].map(v=>'<line x1="54" x2="425" y1="'+y(v)+'" y2="'+y(v)+'"/><text x="49" y="'+(y(v)+4)+'" text-anchor="end">'+number(v)+'</text>').join('');
  const ticks=[1,10,20,30,40].map(t=>'<text x="'+x(t)+'" y="134" text-anchor="middle">'+t+'%</text>').join('');
  return '<g id="profitAxes"><text x="7" y="14">收益（万元）</text>'+axis+ticks+'</g><path fill="none" stroke="#356b50" stroke-width="2.5" d="'+values.map((v,i)=>(i?'L':'M')+x(i+1)+' '+y(v)).join(' ')+'"/><line stroke="#9a6932" stroke-dasharray="3 3" x1="'+x(chosen)+'" x2="'+x(chosen)+'" y1="'+y(values[chosen-1])+'" y2="114"/><circle r="4" fill="#9a6932" cx="'+x(chosen)+'" cy="'+y(values[chosen-1])+'"/>';
}
function historyDesk() {
  let reference = 12;
  desk.innerHTML='<div class="eyebrow">第三周 · 周一 / 行长办公室</div><h2 tabindex="-1">本月该给多少人放款？</h2>'+
  '<p class="quote">宋行长把客户名单推到桌边：“上月有几个商户转投外镇。把门槛放宽一点，能多批几笔？”</p><p>你是今天的信贷员。何明远递来 300 笔已有还款结果的旧贷款，让你先试一条规则，下午再用它接待四位居民。</p><p><b>先动一下滑块。</b>向右移，银行愿意接更多风险。观察多批几笔后，赚到的利息能否盖过多出的坏账。选好后签发，柜台上仍由你逐笔判断。</p>'+
  '<div class="sheet"><label for="objective">会议采用哪种收益口径？</label><select id="objective"><option value="cash">现金净收益</option><option value="relationship">另计误拒正常客户的流失代价</option></select>'+
  '<label for="threshold">准入阈值　<output id="thresholdValue"></output></label><input type="range" min="1" max="40" value="12" id="threshold"><div class="scale"><span>1% · 审慎</span><span>40% · 宽松</span></div>'+
  '<div id="numbers" aria-live="polite"></div><h3>把两个门槛摆上会议桌</h3><p>何明远先提议用 12%。宋行长问：“要是放宽，新增的利息够补新增的坏账吗？”移动上面的门槛，用同样的 300 笔旧账核对。</p><p id="policyCompare" class="calc" aria-live="polite"></p><button type="button" id="pinPolicy">把当前门槛留作对照</button><h3>验证收益曲线</h3><svg id="profitChart" viewBox="0 0 440 146" role="img"></svg><p id="best" class="note"></p></div>'+
  '<p class="note">逻辑回归用前 1,000 笔合成档案训练，验证 AUC 为 '+state.auc+'。这个账本只含历史已放款客户，无法直接代表当时被拒的人。另有 300 笔留到贷后复盘。</p><button id="lock" class="primary">签发会议规则，前往柜台 →</button>';
  const update=()=>{
    const t=+$('#threshold').value, objective=$('#objective').value, r=state.curve[t];
    const field=objective==='cash'?'profit':'relationship';
    const values=Object.values(state.curve).map(item=>item[field]);
    const best=values.indexOf(Math.max(...values))+1;
    const ref=state.curve[reference];
    const change=(n,unit)=>n===0?'持平':(n>0?'增加 ':'减少 ')+number(Math.abs(n))+' '+unit;
    $('#pinPolicy').disabled=t===reference;
    const cashDelta=Math.round((r.profit-ref.profit)*100)/100;
    $('#policyCompare').textContent=t===reference
      ? '对照门槛和当前门槛都是 '+t+'%。移动滑块，查看哪些客户的处置会改变。'
      : '对照 '+reference+'% → 拟签 '+t+'%。获批的正常客户'+change(r.tn-ref.tn,'笔')+'，获批的违约客户'+change(r.fn-ref.fn,'笔')+'。利息收入'+change(Math.round((r.gain-ref.gain)*100)/100,'万元')+'，违约损失'+change(Math.round((r.loss-ref.loss)*100)/100,'万元')+'，现金净收益'+change(cashDelta,'万元')+'。'+(objective==='relationship'?'计入客户流失代价后，决策收益'+change(Math.round((r.relationship-ref.relationship)*100)/100,'万元')+'。':'');
    $('#thresholdValue').textContent=t+'%';
    $('#numbers').innerHTML=metrics([['通过率',pct(r.approved/r.total)],['获批内违约率',r.approved?pct(r.fn/r.approved):'无放款'],[objectiveName[objective],money(r[field])]]);
    $('#profitChart').setAttribute('aria-label','阈值 '+t+'%，'+objectiveName[objective]+money(r[field]));
    $('#profitChart').innerHTML=plot(values,t);
    $('#best').textContent='按此口径，验证账本上收益最高的门槛为 '+best+'%（并列时取最低），收益 '+money(values[best-1])+'。';
    lesson('这条线会放谁进来？','<p>现在选的是 '+t+'%。模型估计违约概率低于或等于这条线的人都会通过。对照旧账，银行会批 '+r.approved+' 笔，其中 '+r.fn+' 笔后来违约。</p>'+
      '<h3>每格都是一群人</h3>'+matrix(r)+'<p>向右移时，原本会正常还款的人可能得到机会，原本会违约的人也可能得到贷款。</p>'+
      '<details><summary>查看收益计算与教学假设</summary><p>正常放款按本金赚 8%，违约损失为本金 × (1 − 担保回收率)。</p><div class="calc">'+money(r.gain)+' 利息 − '+money(r.loss)+' 损失 = '+money(r.profit)+' 现金净收益</div><p>'+(
      objective==='cash'?'拒贷的现金收支为零。':'本次还对误拒的 '+r.fp+' 位正常客户扣 '+money(r.opportunity)+' 的流失代价，决策收益为 '+money(r.relationship)+'。')+'</p></details>');
  };
  $('#threshold').oninput=update; $('#objective').onchange=update; update();
  $('#pinPolicy').onclick=()=>{reference=+$('#threshold').value; update();};
  $('#profitChart').onclick=e=>{const pos=new DOMPoint(e.clientX,e.clientY).matrixTransform(e.currentTarget.getScreenCTM().inverse());$('#threshold').value=Math.max(1,Math.min(40,1+Math.round((pos.x-54)/9.5)));update();};
  $('#lock').onclick=()=>act({kind:'policy',threshold:+$('#threshold').value,objective:$('#objective').value});
}
function evidenceNote(a,i) {
  if(!a.evidence_questions.includes(i)) return '访谈背景 · 本项陈述未计入评分';
  if(!a.verified) return '申请人提供了补充材料，原件待核验';
  return a.analysis.evidence.source===i ? '原件已核验 · '+a.analysis.evidence.title : '同一份材料已核验，赔率仅更新一次';
}
const findingLabels={existing:'档案已含此项，维持评分',support:'新增还款支持，下调风险',risk:'新增负担，上调风险'};
function verificationForm(a) {
  const d=a.document;
  if(!d)return '<div class="waiting">完成一项面谈后，调出对应的原件与系统记录。</div>';
  return '<div class="document"><div><small>申请人提供的原件</small><h4>'+d.title+'</h4><p>'+d.original+'</p></div><div><small>银行系统 · 贷前摘要</small><p>'+d.archive+'</p></div></div>'+
    (a.verified?'<p class="verified">✓ 核验结论已归档 · '+findingLabels[a.analysis.evidence?(a.analysis.evidence.lr>1?'risk':'support'):'existing']+'</p>':
    '<form id="verify"><label for="finding">对照原件后，你怎样处理这项信息？</label><div class="toolbar"><select required id="finding"><option value="">选择核验结论</option>'+Object.entries(findingLabels).map(([v,label])=>'<option value="'+v+'">'+label+'</option>').join('')+'</select><button>登记核验结论</button></div><p id="verifyError" role="alert"></p></form>');
}
const mentors={
  aygul:'车队最怕淡季接不到活。问问她，淡季的订单是谁承诺的，能不能拿到纸面证据。',
  linxiao:'露台已经在营业。卖出多少杯我们可以查，可拿来还款的是扣完租金、工资和原料后的结余。',
  zhoubo:'周伯最担心别人只看年龄。请听他说说接班安排，再区分女儿的意向和已经生效的共同还款协议。',
  xiaotan:'小谭急着赶拍卖。问清保证金从哪来、哪天还，再核对征信报告是哪一天出的。'
};
function caseMatrix(decision){
  const action=!decision?'':decision==='拒绝'?'拒绝':'放款';
  return '<details><summary>看这笔选择在混淆矩阵中的位置</summary>'+matrix(state.curve[state.threshold],action)+
    '<p>表内是 300 笔验证贷款。'+(!action?'作出决定后会标出对应行。':action==='放款'?'你拟放款。按期还款落入 TN，发生违约落入 FN。':'你拟拒贷。如果原本会违约，落入 TP；如果原本能还，落入 FP。现实中通常观察不到拒贷后的结果。')+'</p></details>';
}
function oddsLesson(a) {
  const m=a.analysis, e=m.evidence, odds=m.prior/(1-m.prior), lr=e?e.lr:1;
  return '<details><summary>展开贝叶斯公式，代入本笔数字</summary><p>PD 是违约概率。逻辑回归根据档案先估算 '+pct(m.prior)+'。赔率表示“违约概率 ÷ 正常概率”。</p>'+
    (e?'<p>课堂设定：相似档案中，违约客户有 '+pct(e.bad)+' 出现这份证据，正常客户有 '+pct(e.good)+' 出现。因此似然比为 '+pct(e.bad)+' ÷ '+pct(e.good)+' = '+number(lr)+'。</p>':'<p>没有已核验的档案外新证据，似然比取 1。</p>')+
    '<div class="calc">先验赔率 = '+pct(m.prior)+' ÷ (1 − '+pct(m.prior)+') ≈ '+odds.toFixed(4)+'<br>后验赔率 ≈ '+odds.toFixed(4)+' × '+number(lr)+' ≈ '+(odds*lr).toFixed(4)+'<br>后验 PD = 后验赔率 ÷ (1 + 后验赔率) ≈ '+pct(m.posterior)+'</div><p class="note">证据频率是教学设定。同一材料只计一次。</p></details>';
}
function interviewLesson(a) {
  const m=a.analysis;
  const message=m.evidence?'已核验的'+m.evidence.title+'让本笔违约概率从 '+pct(m.prior)+' 调到 '+pct(m.posterior)+'。':
    a.verified?'两份材料记录的是同一项事实，银行维持原估计 '+pct(m.prior)+'。':
    a.document?'先对照原件和银行记录。只有核验出档案之外的新消息，才会改变目前的风险估计。':'先听申请人讲还款来源。银行从已有档案估计，这类申请的违约概率约为 '+pct(m.prior)+'。';
  lesson('苏晴陪你读档案','<p>'+message+'</p><p>'+mentors[a.id]+'</p>'+oddsLesson(a)+caseMatrix(''));
}
function cashWords(value){
  if(Math.abs(value)<0.000000001)return '预计收支相抵';
  return (value<0?'平均可能亏 ':'平均可能赚 ')+money(Math.abs(value));
}
function conflicts(m,choice){
  if(!choice)return [];
  const lend=choice!=='拒绝', reasons=[];
  if(lend!==m.suggested)reasons.push('与会议的准入门槛建议不同');
  if(lend!==m.economic)reasons.push('选了会议口径下期望收益较低的一项');
  if(lend && m.cash_per_unit<0)reasons.push('本笔放款的预期现金收益为负');
  return reasons;
}
function signLesson(a) {
  const m=a.analysis, trial=Number(draft.amount)>0?Number(draft.amount):m.cap;
  lesson('怎样比较批和拒？','<p>以 '+money(trial)+' 试算：放款'+cashWords(trial*m.cash_per_unit)+'。拒贷的现金收支为 0。这个估计是许多同类贷款的平均结果，单笔仍可能按时还款或逾期。</p>'+
    (m.penalty?'<p>本次会议还考虑客户流失。拒掉一个原本能还款的人也要承担代价，所以拒绝的决策收益为 '+money(trial*m.reject_per_unit)+'。</p>':'')+
    '<details><summary>展开收益公式与本笔盈亏比较</summary><div class="calc">放款期望收益 = '+trial+' × [(1 − '+pct(m.posterior)+') × 8% − '+pct(m.posterior)+' × '+pct(m.lgd)+'] = '+money(trial*m.cash_per_unit)+'<br>拒绝的决策收益 = −'+trial+' × (1 − '+pct(m.posterior)+') × '+pct(m.penalty)+' = '+money(trial*m.reject_per_unit)+'</div><p>按会议口径，两种行动期望收益相等的违约概率 = (8% + '+pct(m.penalty)+') ÷ (8% + '+pct(m.penalty)+' + '+pct(m.lgd)+') ≈ '+pct(m.break_even)+'。</p></details>'+oddsLesson(a)+caseMatrix(draft.decision));
}
function receipt(){
  const last=state.decisions.at(-1);
  if(!last)return '柜台开门了。何明远把第一份申请交给你：“刚签的门槛是全行参考线。请听完这个人的情况，再亲自签字。”';
  const name={aygul:'阿依古丽',linxiao:'林晓',zhoubo:'周伯'}[last.case];
  if(last.decision==='拒绝')return '上一笔，你向'+name+'说明了拒贷理由，柜员把告知书交给了本人。下一位申请人来到窗口。';
  if(last.decision==='有条件通过')return '上一笔，'+name+'拿走了补件清单。柜员会在条件落实后才发放 '+money(last.amount)+'。下一位申请人来到窗口。';
  return '上一笔，'+name+'签收了 '+money(last.amount)+' 的授信通知。柜员收好回执，请下一位申请人上前。';
}
function invoiceNote(v, practice=false){
  const calculation = v.total+' − '+v.paid+' − '+v.later+' = '+money(v.due);
  return '<div class="document"><div><small>车行来件 · '+escapeText(v.title)+'</small><p>本次申请 '+money(v.total)+'，商队自筹款已付 '+money(v.paid)+'，另有 '+money(v.later)+' 在下一阶段验车后才到期。</p></div><div><small>本期提款审核</small>'+
    (practice?'<form id="invoiceCheck"><label for="invoiceAmount">今天车行还应收几万元？</label><input id="invoiceAmount" type="number" min="0" step="1" required> <button>核对缺口</button><p role="status"></p></form>':'<p>本期付款缺口：'+calculation+'。复盘中的全额放款对照假设一次放足申请额，超过本期可付金额。</p>')+'</div></div>';
}
function approvalForm(a){
  const m=a.analysis;
  return '<form id="sign" class="sheet"><h3 tabindex="-1">签发这笔贷款</h3>'+
    '<p class="verified">✓ '+escapeText(a.document.title)+' 已核验</p><p>当前违约概率 <b>'+pct(m.posterior)+'</b>，全行门槛是 '+state.threshold+'%，按门槛建议<b>'+(m.suggested?'通过':'拒绝')+'</b>。</p>'+
    '<div class="comparison"><strong>若按可批上限 '+money(m.cap)+' 放款，'+cashWords(m.cap*m.cash_per_unit)+'。</strong><p>'+(
      m.cash_per_unit<0?'按时还款赚的利息，在同类贷款上平均抵不过违约损失。减少额度会减少可能亏损的金额，不能把每万元的预期亏损变成盈利。':'按时还款赚的利息，在同类贷款上平均能覆盖违约损失。仍需核对申请人的偿债能力。')+
    ' 拒绝时银行现金收支为 0。'+(m.penalty?'本次还计入误拒好客户的代价，拒绝的决策收益为 '+money(m.cap*m.reject_per_unit)+'。':'')+' 按本次会议的收益口径，'+(m.economic?'放款较合算或持平。':'拒绝较合算。')+'</p></div>'+
    '<details><summary>为什么最高只能批 '+money(m.cap)+'？</summary><p>以万元向下取整，取以下最小值：申请 '+a.amount+'，按风险折减 '+a.amount+' × (1 − '+pct(m.posterior)+') 得 '+m.risk_cap+'，'+a.guarantee+'上限 '+m.guarantee_cap+'，资产 '+a.aum+' × 80% 得 '+m.aum_cap+'，银行单笔上限 '+m.absolute_cap+(m.invoice?'，本期到期缺口 '+m.invoice.due:'')+'。</p></details>'+
    '<details><summary>风险定价建议 · 不改变会议统一收益口径</summary><label>期限（月）<select id="months"><option>3</option><option>6</option><option>12</option></select></label><label>全期利率 %<input type="number" id="rate" value="8" min="4" max="12" required></label><p id="pricing"></p></details>'+
    '<label for="decision">你的决定</label><select id="decision" required><option value="">请选择审批决定</option><option>通过</option><option>有条件通过</option><option>拒绝</option></select>'+
    '<div id="amountBox" hidden><label for="amount">实际额度（1 至 '+m.cap+' 万元）</label><input id="amount" type="number" min="1" max="'+m.cap+'" step="1" placeholder="万元"><p id="estimate" aria-live="polite"></p></div>'+
    '<div id="recordFields" hidden><label for="basis">这项决定主要依据什么？</label><select id="basis"><option value="">请选择本笔依据</option><option value="document">'+escapeText(a.document.title)+'</option>'+(m.invoice?'<option value="invoice">车行付款凭证与本期资金缺口</option>':'')+'<option value="policy">本笔风险与 '+state.threshold+'% 会议门槛</option><option value="economics">本笔放款与拒绝的预期收益</option></select>'+
    '<div id="exceptionBox" class="exception" hidden><strong id="conflict"></strong><p>可按本案实际情况人工签批。请在下面这一条说明中写明你愿承担的代价。</p></div><label for="reason" id="reasonLabel">写给申请人的解释</label><textarea id="reason" rows="2" maxlength="400" placeholder="引用上面所选材料或数字，说清它怎样影响你的决定。"></textarea>'+
    '<div id="conditionBox" hidden><label for="condition">放款前须落实什么条件？</label><textarea id="condition" rows="2" maxlength="200" placeholder="写明由谁提供什么凭证，银行怎样核验。"></textarea></div>'+
    '<button class="primary">签发审批单 →</button><p role="alert" id="signError"></p></div></form>';
}
function counter(){
  const a=state.applicant,m=a.analysis,asked=a.order;
  if(draft?.id!==a.id || draft.document!==a.document?.id || draft.verified!==a.verified)
    draft={id:a.id,document:a.document?.id,verified:a.verified,decision:'',amount:'',basis:'',reason:'',condition:'',months:'3',rate:'8'};
  desk.innerHTML='<div class="eyebrow">第三周 · 柜台 / 第 '+(state.decisions.length+1)+' 位，共 4 位</div><p class="handoff">'+receipt()+'</p><div class="person"><img class="portrait" alt="" src="'+XZ+'/static/assets/placeholder-portrait.svg"><div><h2 tabindex="-1">'+a.name+'</h2><span>'+a.use+' · 申请 '+money(a.amount)+' · '+a.guarantee+'</span></div></div><p class="quote">'+a.opening+'</p>'+
    (m.invoice?invoiceNote(m.invoice,true):'')+
    '<details class="archive"><summary>查看贷前档案 · 初估违约概率 '+pct(m.prior)+'</summary><div class="facts">'+[['月偿债收入比',pct(a.features[0])],['收入波动率',pct(a.features[1])],['资金储备',a.features[2]+' 个月'],['担保回收率',pct(a.features[3])]].map(([k,v])=>'<div><small>'+k+'</small><strong>'+v+'</strong></div>').join('')+'</div></details>'+
    '<div class="sheet"><h3 id="interviewTitle" tabindex="-1">先问申请人 · 已问 '+asked.length+' / 3</h3><p>'+mentors[a.id]+'</p><div class="toolbar">'+state.questions.map((q,i)=>'<button data-q="'+i+'" '+(i in a.answers||asked.length>=3?'disabled':'')+'>'+q+'</button>').join('')+'</div>'+
    asked.map(i=>'<div class="answer" tabindex="-1"><b>'+state.questions[i]+'</b><p>'+a.answers[i]+'</p><small>'+evidenceNote(a,i)+'</small></div>').join('')+
    (a.document && !a.verified?'<button type="button" id="toProof">查验这份材料 ↓</button>':'')+'</div>'+
    (a.document?'<div class="sheet"><h3 id="proofTitle" tabindex="-1">核验申请材料</h3><p>把原件和银行记录放在一起：这项事实之前记过吗？如果是新消息，会让还款更稳，还是更难？</p>'+verificationForm(a)+
      ledgerAttachment(a.document.ledger)+'</div>':'')+
    (a.verified?approvalForm(a):'');
  interviewLesson(a);
  if(m.invoice) $('#invoiceCheck').onsubmit=e=>{
    e.preventDefault();
    const v=m.invoice, correct=$('#invoiceAmount').valueAsNumber===v.due;
    $('#invoiceCheck p').textContent=correct?'对上了。今天最多向车行付 '+money(v.due)+'。接下来还要问清，商队淡季靠什么还款。':
      '请用申请额减去已付款和未到期的尾款：'+v.total+' − '+v.paid+' − '+v.later+'。';
  };
  desk.querySelectorAll('[data-q]').forEach(b=>b.onclick=()=>act({kind:'ask',case:a.id,question:+b.dataset.q}));
  if($('#toProof'))$('#toProof').onclick=()=>$('#proofTitle').focus();
  if($('#verify'))$('#verify').onsubmit=e=>{e.preventDefault();act({kind:'verify',case:a.id,document:a.document.id,finding:$('#finding').value});};
  if(!a.verified)return;
  const form=$('#sign'), decision=$('#decision'), amount=$('#amount'), reason=$('#reason'), basis=$('#basis'), condition=$('#condition');
  const rate=$('#rate'), months=$('#months');
  rate.value=draft.rate; months.value=draft.months;
  rate.oninvalid=()=>{rate.closest('details').open=true;};
  decision.value=draft.decision; amount.value=draft.amount; basis.value=draft.basis; reason.value=draft.reason; condition.value=draft.condition;
  function sync(){
    const selected=Boolean(decision.value), lend=selected && decision.value!=='拒绝', conditional=decision.value==='有条件通过', discrepancies=conflicts(m,decision.value);
    $('#recordFields').hidden=!selected; $('#amountBox').hidden=!lend; amount.required=lend; amount.disabled=!lend;
    rate.disabled=decision.value==='拒绝'; months.disabled=rate.disabled;
    const risk=1-(1-m.posterior)**(Number(months.value)/3);
    $('#pricing').textContent=rate.disabled?'拒贷无需定价。':'每季独立同风险假设，期内 PD '+pct(risk)+'；正常还款的利息期望 '+money((1-risk)*Number(amount.value)*Number($('#rate').value)/100)+'。签批后与预计损失对照。';
    basis.required=selected; reason.required=selected;
    $('#conditionBox').hidden=!conditional; condition.required=conditional; condition.disabled=!conditional;
    $('#exceptionBox').hidden=!discrepancies.length;
    $('#reasonLabel').textContent=discrepancies.length?'人工签批说明 · 哪项依据支持这个决定，你愿承担什么代价？':'写给申请人的解释';
    $('#conflict').textContent='主管复核：'+discrepancies.join('，')+'。';
    $('#estimate').textContent=lend && Number(amount.value)>0?'按你填写的 '+money(amount.value)+' 放款，'+cashWords(Number(amount.value)*m.cash_per_unit)+'。':'';
  }
  sync();
  form.oninput=()=>{
    Object.assign(draft,{rate:rate.value,months:months.value,decision:decision.value,amount:amount.value,basis:basis.value,reason:reason.value,condition:condition.value});
    const words=reason.value.toLowerCase().match(/[\p{L}\p{N}]/gu) || [];
    reason.setCustomValidity(reason.value && (!words.length || (words.length>1 && new Set(words).size===1))?'请结合所选依据写一个具体理由，例如“负债过高”。':'');
    sync(); if(document.activeElement===amount || document.activeElement===decision)signLesson(a);
  };
  form.onfocusin=e=>{if(!form.contains(e.relatedTarget))signLesson(a);};
  form.onsubmit=e=>{e.preventDefault();act({kind:'sign',case:a.id,rate:rate.disabled?8:Number(rate.value),months:months.disabled?3:Number(months.value),exception_reason:conflicts(m,draft.decision).length?draft.reason.trim():'',decision:draft.decision,amount:draft.decision==='拒绝'?0:Number(draft.amount),basis:draft.basis,reason:draft.reason.trim(),condition:draft.condition.trim()});};
  signLesson(a);
}
function ledgerAttachment(r) {
  if(!r)return '';
  return '<details id="ledger"><summary>查阅附件 · 林晓的分店销售账本</summary><div id="ledgerRows">'+
    '<p>独立教学副本 · '+escapeText(r.store)+' · '+escapeText(r.start)+' 至 '+escapeText(r.end)+'，'+number(r.trading_days)+' 个记账日累计 '+number(r.cups)+' 杯。近 '+number(r.recent_days)+' 个记账日日均 '+number(r.recent_daily)+' 杯。</p>'+
    '<table><caption>申请人销售记录 · 不取用你的门店账</caption><thead><tr><th>月份</th><th>记账日</th><th>销量（杯）</th></tr></thead><tbody>'+
    r.monthly.map(row=>'<tr><td>'+escapeText(row.month)+'</td><td>'+number(row.days)+'</td><td>'+number(row.cups)+'</td></tr>').join('')+
    '</tbody></table><p class="note">杯数只能佐证经营活动。偿债现金流还须扣除原料、租金、工资及其他债务。附件供核查，不另行叠加似然比。</p></div></details>';
}
function review() {
  const rows=state.review, hold=state.test, actual=rows.reduce((s,r)=>s+r.profit,0), diff=rows.reduce((s,r)=>s+r.difference,0);
  desk.innerHTML='<div class="eyebrow">三个月后 / 贷后管理室</div><h2 tabindex="-1">柜台的四个人，后来怎样了？</h2><p class="quote">何明远拆开四封回访信。宋行长翻回你的签批页：“如果当时都按申请额放款，我们今天的账会差多少？”</p>'+
    metrics([['实际放款',money(rows.reduce((s,r)=>s+r.amount,0))],['情景现金净收益',money(actual)],['较全部足额放款',money(diff)]])+
    rows.map(r=>'<article class="sheet deal"><h3>'+r.name+' · '+r.outcome+'</h3><p>'+r.story+'</p><b>你的决定 · '+r.decision+' / '+money(r.amount)+'</b><p>'+(r.exception?'人工例外签批说明 · ':'')+escapeText(r.reason)+'</p>'+(r.condition?'<p>本次回访按条件已经落实后放款计算。你当时要求：'+escapeText(r.condition)+'</p>':'')+
      '<p>尽调 '+r.process.interviews+'/3 问 · '+(r.process.original?'已核对新增原件':'只核对既有资料')+'。'+r.process.comment+'</p>'+
      (r.pricing?'<p>定价建议 '+r.pricing.months+' 个月、全期 '+r.pricing.rate+'% · 预计损失 '+money(r.pricing.loss)+'，风险调整收益 '+money(r.pricing.net)+'</p>':'')+
      (r.exception_reason?'<p>主管复核记录 · '+escapeText(r.exception_reason)+'</p>':'')+
      (r.analysis && r.amount?'<p>签发时，同类贷款'+cashWords(r.amount*r.analysis.cash_per_unit)+'；这位客户在本次情景中的现金结果为 '+money(r.profit)+'。</p>':'')+
      '<small>'+cellName[r.scenario_cell]+'。本行 '+money(r.profit)+'；若按申请额 '+money(r.request)+' 全批，课堂同情景收益 '+money(r.full_profit)+'；差额 '+money(r.difference)+'。</small>'+
      '<details><summary>复核面谈与签批记录</summary>'+(r.analysis?'<p>档案 PD '+pct(r.analysis.prior)+' → 签批 PD '+pct(r.analysis.posterior)+'；会议门槛 '+r.analysis.threshold+'%，本笔收益平衡点 '+pct(r.analysis.break_even)+'。</p>':'<p>此笔沿用历史签批记录，未保存面谈后 PD。</p>')+
      (r.analysis?.invoice?invoiceNote(r.analysis.invoice):'')+
      (r.verification?'<p>核验原件 · '+escapeText(r.verification.title)+'<br>'+findingLabels[r.verification.finding]+'</p>':'')+
      ledgerAttachment(r.verification?.ledger)+
      (r.basis?'<p>签批选用的依据 · '+escapeText(({document:r.verification?.title,invoice:'车行付款凭证与本期资金缺口',policy:'本笔风险与会议准入线',economics:'放款与拒绝的预期收益'})[r.basis] || r.basis)+'</p>':'')+
      r.interview.map(v=>'<p><b>'+escapeText(v.question)+'</b><br>'+escapeText(v.answer)+'</p>').join('')+'</details></article>').join('')+
    '<h3>打开独立账本</h3><p>同一条 '+state.threshold+'% 规则在另 300 笔历史贷款上放行 '+hold.approved+' 笔，其中 '+hold.fn+' 笔违约，现金净收益 '+money(hold.profit)+'。按签发的“'+objectiveName[state.objective]+'”口径计 '+money(hold[state.objective==='cash'?'profit':'relationship'])+'。</p>'+matrix(hold)+'<div class="toolbar"><button id="download" class="primary">导出审批记录</button><button id="replay">重新实验，试试别的审批决定</button></div>';
  const debt=rows.reduce((s,r)=>s+r.amount,0), bad=rows.filter(r=>r.scenario_cell==='fn').reduce((s,r)=>s+r.amount,0);
  const sectors=['消费','运输','收藏'].map(k=>[k,rows.filter(r=>r.sector===k).reduce((s,r)=>s+r.amount,0)]);
  const f=state.follow;
  $('#download').parentElement.insertAdjacentHTML('beforebegin','<section class="sheet"><h3>季度组合 · 行业敞口与贷后追踪</h3>'+metrics(sectors.map(([k,a])=>[k,money(a)]))+
    '<p>不良本金占比 '+(debt?pct(bad/debt):'无放款')+'。拒绝正常客户少收 '+money(rows.filter(r=>r.scenario_cell==='fp').reduce((s,r)=>s+r.full_profit,0))+'。若消费业同时损失三成，组合额外承压 '+money(sectors[0][1]*.3)+'。</p>'+
    '<details id="exposure"><summary>下季行业限额试算 · 不调整已发放贷款</summary><p>按当前组合本金为总预算，各行业最多使用同一比例，超额留作现金。假设本季各笔等比例压降，按期收益 8%，消费、运输与收藏在压力期分别损失本金的 30%、10%、20%。</p>'+
    '<label>单行业限额 %<input id="sectorCap" type="range" min="20" max="100" step="5" value="100"></label><p id="capEffect" aria-live="polite"></p></details>'+
    (f?'<p>已归档 · '+f.treatment+'：'+escapeText(f.reason)+'。处置成本 '+money(f.cost)+'，预计净挽回 '+money(f.benefit)+'，不是已回款。</p>':
    '<form id="follow"><p>'+(bad?'本季出现逾期。':'本季没有逾期放款，请记录应急预案。')+'对未回收损失的挽回率 / 成本率如下。</p><select aria-label="贷后措施"><option value="催收">催收 25% / 5%</option><option value="展期">展期 30% / 10%</option><option value="重组">重组 45% / 18%</option></select><textarea required minlength="4" maxlength="400" aria-label="处置理由" placeholder="结合面谈证据，解释风险和处置依据"></textarea><button class="primary">归档贷后记录</button></form>')+'</section>');
  if(!f)$('#follow').onsubmit=e=>{e.preventDefault();act({kind:'follow',treatment:$('#follow select').value,reason:$('#follow textarea').value});};
  const slider=$('#sectorCap');
  function simulateCap(){
    const cap=Number(slider.value), amounts=sectors.map(([,a])=>Math.min(a,debt*cap/100));
    const total=amounts.reduce((s,n)=>s+n,0), loss=amounts.reduce((s,n,i)=>s+n*[.3,.1,.2][i],0);
    $('#capEffect').textContent=debt?`上限 ${cap}% · 可贷 ${money(total)}，保留现金 ${money(debt-total)}。若正常偿还，少收利息 ${money((debt-total)*.08)}；压力损失 ${money(loss)}。`:'当前无放款，不计算行业敞口损失。';
    return {单行业限额百分比:cap,压降后本金:amounts,保留现金:debt-total,压力损失:loss,少收利息:(debt-total)*.08};
  }
  slider.oninput=simulateCap;
  simulateCap();
  const caseCounts={total:rows.length,tp:0,fp:0,fn:0,tn:0};
  rows.forEach(r=>caseCounts[r.scenario_cell]++);
  lesson('三个月后，怎样评判决策？','<p>四笔回访的情景现金净收益合计 <b>'+money(actual)+'</b>；若全部足额放款为 '+money(actual-diff)+'。差额 '+money(diff)+' 来自你选择的额度和拒贷决定。</p><h3>你的四笔签批 · 情景归格</h3>'+matrix(caseCounts)+'<p>条件通过按条件落实后放款演算。逾期按担保回收率估算损失；按期还款按约定周期计 8% 收益。逾期和损失均为教学情景。</p><p>拒贷的本行实际收益为零。“若全批”和拒贷格的真实标签来自同一课堂剧本，在现实里银行通常看不到这个反事实。</p><h3>回到会议规则</h3><p>验证集现金净收益 '+money(state.curve[state.threshold].profit)+'，独立集 '+money(hold.profit)+'。一次审批得失与整套策略在新数据上的表现，应分别核对。</p>');
  $('#replay').onclick=openRestart;
  $('#download').onclick=$('#saveRound').onclick=()=>{
    const report={学号:xh,准入阈值百分比:state.threshold,会议收益口径:objectiveName[state.objective],正类:'违约（预测违约即拒绝）',验证集:state.curve[state.threshold],独立检验:hold,审批记录:rows,行业敞口:sectors,贷后处置:f,下季限额试算:simulateCap()};
    const url=URL.createObjectURL(new Blob([JSON.stringify(report,null,2)],{type:'application/json'}));
    const a=document.createElement('a');a.href=url;a.download='小镇银行-'+xh+'-审批记录.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
  };
}
function openRestart(){
  if(!pending) $('#restartDialog').showModal();
}
$('#restart').onclick=openRestart;
$('#keepRound').onclick=()=>$('#restartDialog').close();
$('#newRound').onclick=()=>{
  $('#restartDialog').close();
  act({kind:'restart'});
};
$('#leave').onclick=()=>{if(parent===window)location.href=XZ+'/';else parent.postMessage({type:'bank-close'},location.origin);};
async function bootBank(){
  if(!/^[A-Za-z0-9_-]{1,32}$/.test(xh)){
    try{
      const me=await fetch(XZ+'/api/me',{credentials:'same-origin'}).then(r=>r.ok?r.json():{});
      if(me&&/^[A-Za-z0-9_-]{1,32}$/.test(me.xh||'')) xh=me.xh;
    }catch{}
  }
  if(/^[A-Za-z0-9_-]{1,32}$/.test(xh)){
    request().then(s=>{state=s;
      if(!s.placement_required){render();return;}
      desk.innerHTML='<h2>何明远 · 独立四人柜台</h2><p>临时身份：银行信贷经理。只调查独立教学客户，林晓申请的是案例分店，不是你经营的栖木咖啡。退出恢复原身份。</p><p>支行期初资产 100 万：贷款 70、可用现金 30；负债为存款 90，权益 10。存款并非利润。以下四人组合单独核算。</p><button class="primary" id="confirmPractice">确认进入银行实训</button>';
      $('#confirmPractice').onclick=async e=>{
        e.target.disabled=true;
        try{await placement('bank');state=await request();render();}catch(err){$('#error').textContent=err.message;e.target.disabled=false;}
      };}).catch(e=>{$('#error').textContent=e.message;desk.textContent='读取失败，请刷新重试。';});
  }else{
    desk.innerHTML='<h2>进入信贷审批台</h2><form><label for="xh">学号</label><input id="xh" name="xh" required pattern="[A-Za-z0-9_\\-]{1,32}" maxlength="32"> <button class="primary">读取实验存档</button></form>';
  }
}
bootBank();
