// Deterministic teaching algorithms. Model output supplies data, never executable code.
const labEscape=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const labJson=value=>JSON.stringify(value).replace(/</g,'\\u003c').replace(/>/g,'\\u003e').replace(/&/g,'\\u0026');
const labNum=value=>Number.isFinite(value)?Number(value.toFixed(4)).toString():'—';
const labMean=values=>values.reduce((a,b)=>a+b,0)/values.length;
const labClamp=(x,lo,hi)=>Math.max(lo,Math.min(hi,x));
const labColors=['#235885','#c35420','#168375','#ae3155'];
const labRange=(label,key,value,min,max,step='any')=>`<label class="lab-control">${labEscape(label)}<output>${labNum(value)}</output><input type="range" data-lab-control="${labEscape(key)}" aria-label="${labEscape(label)}" min="${labEscape(min)}" max="${labEscape(max)}" step="${labEscape(step)}" value="${labEscape(value)}"></label>`;
const labMetric=(label,value)=>`<div class="lab-metric"><span>${labEscape(label)}</span><strong>${labEscape(value)}</strong></div>`;
const labTable=(headers,rows)=>`<div class="lab-table"><table><thead><tr>${headers.map(h=>`<th>${labEscape(h)}</th>`).join('')}</tr></thead><tbody>${rows.map(row=>`<tr>${row.map(v=>`<td>${labEscape(v)}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;
function labNumbers(text,min=2,max=200){
  const tokens=String(text).trim().split(/[\s,，;；]+/).filter(Boolean),values=tokens.map(Number);
  if(values.length<min||values.length>max||values.some(x=>!Number.isFinite(x)||Math.abs(x)>1e9))throw Error(`请输入 ${min}–${max} 个有限数字（绝对值不超过十亿），用逗号或空格分隔。`);
  return values;
}

export function computeForecastLab({values,window=Math.min(3,values?.length||3),alpha=.3,horizon=6,method='sma'}){
  if(!Array.isArray(values)||values.length<2||values.length>200||values.some(x=>!Number.isFinite(x)))throw Error('预测至少需要两个有效观测值。');
  if(!Number.isInteger(window)||window<1||window>values.length||!Number.isFinite(alpha)||alpha<0||alpha>1||!Number.isInteger(horizon)||horizon<1||horizon>30||!['naive','sma','ses'].includes(method))throw Error('预测参数超出范围。');
  const fitted=Array(values.length).fill(null);let level=values[0];
  for(let t=1;t<values.length;t++){
    fitted[t]=method==='naive'?values[t-1]:method==='sma'?(t>=window?labMean(values.slice(t-window,t)):null):level;
    if(method==='ses')level=alpha*values[t]+(1-alpha)*level;
  }
  const history=values.slice(),forecast=[];
  for(let h=0;h<horizon;h++){const next=method==='naive'?history.at(-1):method==='sma'?labMean(history.slice(-window)):level;forecast.push(next);history.push(next);}
  const residuals=fitted.map((p,t)=>p===null?null:values[t]-p),errors=residuals.filter(x=>x!==null);
  return {fitted,forecast,residuals,mae:errors.length?labMean(errors.map(Math.abs)):null,rmse:errors.length?Math.sqrt(labMean(errors.map(e=>e*e))):null,count:errors.length};
}

export function computeRegressionLab({x,y}){
  if(!Array.isArray(x)||!Array.isArray(y)||x.length!==y.length||x.length<3||x.length>80||[...x,...y].some(v=>!Number.isFinite(v)))throw Error('请输入等长的 X、Y 数组，每组 3–80 个数字。');
  const mx=labMean(x),my=labMean(y),sxx=x.reduce((a,v)=>a+(v-mx)**2,0);
  if(x.every(v=>v===x[0])||!Number.isFinite(sxx)||sxx===0)throw Error('所有 X 相同，斜率无法估计。请移动一个点或修改 X。');
  const sxy=x.reduce((a,v,i)=>a+(v-mx)*(y[i]-my),0),slope=sxy/sxx,intercept=my-slope*mx;
  const fitted=x.map(v=>intercept+slope*v),residuals=y.map((v,i)=>v-fitted[i]),sse=residuals.reduce((a,e)=>a+e*e,0),sst=y.reduce((a,v)=>a+(v-my)**2,0);
  return {slope,intercept,sse,r2:y.every(v=>v===y[0])?null:sst>0?1-sse/sst:null,fitted,residuals,mx,my,sxx,sxy};
}

export function computeSirLab({beta=.35,gamma=.1,population=1000,initial_infected=Math.min(40,population-1),days=60}){
  if(![beta,gamma,population,initial_infected,days].every(Number.isFinite)||beta<.01||beta>1.2||gamma<.01||gamma>1||population<2||initial_infected<1||initial_infected>=population||days<1||days>365)throw Error('SIR 参数超出范围。');
  let state=[1-initial_infected/population,initial_infected/population,0];const dt=.1,series=[{t:0,s:state[0],i:state[1],r:0}];
  const f=([s,i])=>[-beta*s*i,beta*s*i-gamma*i,gamma*i];
  for(let step=1;step<=Math.round(days/dt);step++){
    const k1=f(state),k2=f(state.map((v,j)=>v+dt*k1[j]/2)),k3=f(state.map((v,j)=>v+dt*k2[j]/2)),k4=f(state.map((v,j)=>v+dt*k3[j]));
    state=state.map((v,j)=>v+dt*(k1[j]+2*k2[j]+2*k3[j]+k4[j])/6);
    series.push({t:step*dt,s:state[0],i:state[1],r:state[2]});
  }
  const peak=series.reduce((a,b)=>a.i>b.i?a:b),last=series.at(-1);
  return {series,r0:beta/gamma,threshold:gamma/beta,peak_time:peak.t,peak_infected:peak.i,s_at_peak:peak.s,final_reach:1-last.s,peak_at_boundary:peak.t===0||peak===last};
}

export function computeTextLab({text,dictionary={},custom_dictionary={},use_custom=false,method='dag',positive_words=[],negative_words=[],stopwords=[]}){
  if(!['dag','full','search'].includes(method))throw Error('不支持的切分模式。');
  const chars=Array.from(String(text||'').trim());if(!chars.length||chars.length>300)throw Error('请输入 1–300 个字符。');
  const dict=Object.assign(Object.create(null),dictionary,use_custom?custom_dictionary:{}),entries=Object.entries(dict).filter(([w,n])=>w.length&&Number.isFinite(n)&&n>0);
  const total=Math.max(1,entries.reduce((a,[,n])=>a+n,0)),known=new Map(entries),dag=chars.map((_,i)=>{
    const edges=[];let word='';for(let j=i;j<Math.min(chars.length,i+30);j++){word+=chars[j];if(known.has(word))edges.push({start:i,end:j+1,word,frequency:known.get(word)});}
    if(!edges.length)edges.push({start:i,end:i+1,word:chars[i],frequency:1});return edges;
  });
  const score=Array(chars.length+1).fill(-Infinity),route=Array(chars.length);score[chars.length]=0;
  for(let i=chars.length-1;i>=0;i--)for(const edge of dag[i]){const next=Math.log(edge.frequency/total)+score[edge.end];if(next>score[i]){score[i]=next;route[i]=edge;}}
  const path=[];for(let i=0;i<chars.length;){path.push(route[i]);i=route[i].end;}
  let tokens=method==='full'?dag.flat().filter(edge=>edge.word.trim()).map(e=>e.word):path.filter(e=>e.word.trim()).map(e=>e.word);
  if(method==='search'){tokens=path.flatMap(edge=>{const subs=[];const wordChars=Array.from(edge.word);for(const size of [2,3])if(wordChars.length>size)for(let i=0;i<=wordChars.length-size;i++){const sub=wordChars.slice(i,i+size).join('');if(known.has(sub))subs.push(sub);}return [...subs,edge.word];}).filter(w=>w.trim());}
  const stops=new Set(stopwords),pos=new Set(positive_words),neg=new Set(negative_words),counts=new Map();
  tokens.filter(w=>!stops.has(w)&&/[\p{L}\p{N}]/u.test(w)).forEach(w=>counts.set(w,(counts.get(w)||0)+1));
  const terms=[...counts].map(([word,count])=>({word,count,contribution:count*((pos.has(word)?1:0)-(neg.has(word)?1:0))}));
  const positive=terms.reduce((a,t)=>a+(pos.has(t.word)?t.count:0),0),negative=terms.reduce((a,t)=>a+(neg.has(t.word)?t.count:0),0),tone=(positive+negative)?(positive-negative)/(positive+negative):0;
  return {chars,dag,path,tokens,terms,positive,negative,tone,score:score[0],unknown:tokens.filter(w=>!known.has(w))};
}

function labPlot(series,{xLabel='期数',yLabel='数值',points=[],residuals=[],threshold=null,marker=null,bounds=null}={}){
  const all=series.flatMap(s=>s.values.filter(v=>v!==null).map((v,i)=>v)),xs=points.map(p=>p.x),ys=points.map(p=>p.y);
  let xmin=bounds?.xmin??Math.min(0,...xs),xmax=bounds?.xmax??Math.max(1,...xs,...series.map(s=>s.values.length-1)),ymin=bounds?.ymin??Math.min(...all,...ys),ymax=bounds?.ymax??Math.max(...all,...ys);
  if(!Number.isFinite(ymin))ymin=0;if(!Number.isFinite(ymax))ymax=1;const pad=(ymax-ymin||1)*.1;if(!bounds){ymin-=pad;ymax+=pad;}
  const px=x=>58+(x-xmin)/(xmax-xmin||1)*674,py=y=>266-(y-ymin)/(ymax-ymin||1)*234;
  const grid=Array.from({length:5},(_,i)=>{const v=ymin+(ymax-ymin)*i/4,y=py(v);return `<line x1="58" y1="${y}" x2="732" y2="${y}" stroke="#e8e3d8"/><text x="48" y="${y+4}" text-anchor="end">${labNum(v)}</text>`;}).join('');
  const curves=series.map((s,j)=>`<polyline points="${s.values.map((v,i)=>v===null?'':`${px(i)},${py(v)}`).filter(Boolean).join(' ')}" fill="none" stroke="${s.color||labColors[j%4]}" stroke-width="2.7"${s.dashed?' stroke-dasharray="6 4"':''}/>`).join('');
  const marks=points.map((p,i)=>`${residuals[i]!==undefined?`<line x1="${px(p.x)}" x2="${px(p.x)}" y1="${py(p.y)}" y2="${py(p.y-residuals[i])}" stroke="#c35420" stroke-dasharray="4 3"/>`:''}<circle data-lab-point="${i}" tabindex="0" role="button" aria-label="数据点 ${i+1}，X ${labNum(p.x)}，Y ${labNum(p.y)}；方向键移动" cx="${px(p.x)}" cy="${py(p.y)}" r="7" fill="#235885" stroke="white" stroke-width="2"/>`).join('');
  const guide=threshold!==null&&threshold>=ymin&&threshold<=ymax?`<line x1="58" x2="732" y1="${py(threshold)}" y2="${py(threshold)}" stroke="#898da6" stroke-dasharray="7 5"/><text x="725" y="${py(threshold)-7}" text-anchor="end">阈值 1/R₀=${labNum(threshold)}</text>`:'';
  const pin=marker?`<circle cx="${px(marker.x)}" cy="${py(marker.y)}" r="5" fill="#c35420"/><text x="${Math.min(620,px(marker.x))}" y="${Math.max(22,py(marker.y)-14)}">${labEscape(marker.label)}</text>`:'';
  return `<svg viewBox="0 0 780 315" role="img" aria-label="${labEscape(yLabel)}随${labEscape(xLabel)}变化的交互图" data-lab-plot data-xmin="${xmin}" data-xmax="${xmax}" data-ymin="${ymin}" data-ymax="${ymax}"><rect width="780" height="315" fill="#fffdf8"/>${grid}<path d="M58 25V266H732" fill="none" stroke="#cacfc9"/>${guide}${curves}${marks}${pin}<text x="395" y="307" text-anchor="middle">${labEscape(xLabel)}</text><text x="60" y="17">${labEscape(yLabel)}</text><text x="58" y="285">${labNum(xmin)}</text><text x="732" y="285" text-anchor="end">${labNum(xmax)}</text></svg><div class="lab-legend">${series.map((s,i)=>`<span><i style="background:${s.color||labColors[i%4]}"></i>${labEscape(s.name)}</span>`).join('')}</div>`;
}

// The authoring rules ask for 背景 / 动手实验 / 观察要点 / 局限 lines; show each
// as its own paragraph with the label emphasised. Unlabelled text stays plain.
function labDescription(text){
  const visible=[],background=[];
  for(const line of String(text).split(/\n+/).map(line=>line.trim()).filter(Boolean)){
    const match=line.match(/^(背景|动手实验|观察要点|局限)[：:]\s*/);
    const label=match?match[1]:'';
    const content=match?line.slice(match[0].length):line;
    const steps=label==='动手实验'?content.split(/(?=[①②③④⑤⑥⑦⑧⑨⑩])/).map(value=>value.trim()).filter(Boolean):[];
    const html=steps.length>1?'<div class="lab-note lab-instructions"><strong>动手实验：</strong><ol>'+steps.map(value=>'<li>'+labEscape(value.replace(/^[①②③④⑤⑥⑦⑧⑨⑩]\s*/,''))+'</li>').join('')+'</ol></div>':'<p class="lab-note">'+(label?'<strong>'+label+'：</strong>':'')+labEscape(content)+'</p>';
    (label==='背景'||(!label&&line.length>180)?background:visible).push(html);
  }
  return visible.join('')+(background.length?'<details class="lab-background"><summary>阅读实验背景与详细说明</summary>'+background.join('')+'</details>':'');
}

export function renderComputedLab(resource,index){
  if(['network-structure-lab-v1','network-models-lab-v1'].includes(resource.template_id))return renderNetworkLab(resource,index);
  const type=resource.template_id;if(!['forecast-lab-v1','regression-lab-v1','text-analysis-lab-v1','sir-v1'].includes(type))return null;
  const p=resource.params||{},presets=(p.presets||[]).slice(0,8),question=resource.learning_question||resource.design?.learning_question;let controls='';
  if(type==='forecast-lab-v1')controls=`<label class="lab-data-label">输入自己的序列（逗号分隔）<textarea data-lab-values rows="3" maxlength="5000">${labEscape((p.values||[]).join(', '))}</textarea></label><div class="lab-controls"><label>预测方法<select data-lab-method><option value="naive">朴素预测：沿用上一期</option><option value="sma"${(p.method||'sma')==='sma'?' selected':''}>简单移动平均 SMA</option><option value="ses"${p.method==='ses'?' selected':''}>简单指数平滑 SES</option></select></label>${labRange('移动窗口','window',p.window||Math.min(3,(p.values||[]).length||3),1,(p.values||[]).length||200,1)}${labRange('平滑系数 α','alpha',p.alpha??.3,0,1)}${labRange('未来预测期数','horizon',p.horizon||6,1,30,1)}</div>`;
  if(type==='regression-lab-v1')controls=`<div class="lab-controls"><label>X 数据<textarea data-lab-x rows="3" maxlength="3000">${labEscape((p.x||[]).join(', '))}</textarea></label><label>Y 数据<textarea data-lab-y rows="3" maxlength="3000">${labEscape((p.y||[]).join(', '))}</textarea></label></div><p class="lab-hint">拖动图中的数据点，或聚焦数据点后用方向键调整；也可以直接修改上方坐标。每次修改都会重新拟合。</p>`;
  if(type==='text-analysis-lab-v1')controls=`<label class="lab-data-label">输入要分析的文本<textarea data-lab-text rows="3" maxlength="600">${labEscape(p.text||'')}</textarea></label><div class="lab-controls"><label>切分方式<select data-lab-method><option value="dag"${(p.method||'dag')==='dag'?' selected':''}>精确模式：DAG 最优路径</option><option value="full"${p.method==='full'?' selected':''}>全模式：枚举词典匹配</option><option value="search"${p.method==='search'?' selected':''}>搜索模式：补充短词</option></select></label><label class="lab-check"><input type="checkbox" data-lab-custom${p.use_custom?' checked':''}> 加载自定义词典</label></div><details class="lab-process"><summary>编辑自定义词典</summary><label class="lab-data-label">每行一个词及其频次，用空格分隔；勾选上方开关后生效<textarea data-lab-dictionary rows="5" maxlength="20000">${labEscape(Object.entries(p.custom_dictionary||{}).map(([word,freq])=>`${word} ${freq}`).join('\n'))}</textarea></label></details><p class="lab-hint">这是可解释的本地分词与词典分析。任意输入都会重新计算；它不是大模型问答，词典外的新词可能被拆成单字。</p>`;
  if(type==='sir-v1')controls=`<div class="lab-controls">${labRange('传播率 β','beta',p.beta??.35,.01,1.2)}${labRange('恢复率 γ','gamma',p.gamma??.1,.01,1)}${labRange('初始传播者比例','initial_fraction',(p.initial_infected??Math.min(40,(p.population??1000)-1))/(p.population??1000),1/(p.population??1000),1-1/(p.population??1000))}${labRange('模拟时长（天）','days',p.days??60,1,365,1)}</div><div class="lab-presets"><button type="button" data-lab-scenario="media">媒体放大（β↑）</button><button type="button" data-lab-scenario="rumour">官方辟谣（β↓）</button><button type="button" data-lab-scenario="shift">新热点转移（γ↑）</button></div>`;
  return `<section class="lesson-resource lesson-computed-lab" data-computed-lab="${index}" data-lab-template="${type}"><div class="lesson-kicker">EXPLORE · COMPUTE · EXPLAIN</div><div class="lesson-resource-heading"><h3>${labEscape(resource.title||'交互实验室')}</h3><span class="lesson-demo-badge">实时计算</span></div>${question?`<div class="lab-question">探索问题：${labEscape(question)}</div>`:''}${labDescription(resource.description||'改变输入，观察计算过程与结果。')}${controls}<div class="lab-presets">${presets.map((v,i)=>`<button type="button" data-lab-preset="${i}">${labEscape(v.label||`情景 ${i+1}`)}</button>`).join('')}<button type="button" data-lab-reset>↺ 恢复默认</button></div><p class="lab-error" role="alert"></p><div data-lab-metrics class="lab-metrics" aria-live="polite"></div><div data-lab-chart class="lab-chart"></div><div data-lab-feedback class="lesson-insight" aria-live="polite"></div><details class="lab-process"><summary>查看计算过程与中间结果</summary><div data-lab-steps></div></details><script type="application/json" data-lab-payload>${labJson(p)}</script></section>`;
}

function labTextDag(result){
  const maxChars=Math.min(result.chars.length,60),width=Math.max(760,maxChars*38+36),chosen=new Set(result.path.map(e=>`${e.start}:${e.end}`));
  const arcs=result.dag.slice(0,maxChars).flat().filter(e=>e.end<=maxChars).map(e=>{const x1=26+e.start*38,x2=26+e.end*38,y=150,h=Math.min(110,(e.end-e.start)*23),on=chosen.has(`${e.start}:${e.end}`);return `<path d="M${x1} ${y}Q${(x1+x2)/2} ${y-h*2} ${x2} ${y}" fill="none" stroke="${on?'#c35420':'#d8d4c8'}" stroke-width="${on?3:1}"/><text x="${(x1+x2)/2}" y="${y-h-5}" text-anchor="middle" fill="${on?'#c35420':'#8b91a5'}">${labEscape(e.word)}</text>`;}).join('');
  return `<div class="lab-token-output">${result.tokens.map(w=>`<span>${labEscape(w)}</span>`).join('')}</div><p class="lab-hint">灰色为候选路径，橙色为精确模式的最优路径${result.chars.length>60?'；图中展示前 60 字，统计使用全文':''}。</p><div class="lab-dag-scroll"><svg viewBox="0 0 ${width} 213" style="min-width:${width}px" role="img" aria-label="分词候选 DAG 与动态规划最优路径">${arcs}${result.chars.slice(0,maxChars).map((c,i)=>`<rect x="${12+i*38}" y="157" width="30" height="30" rx="5" fill="#eeeae0"/><text x="${27+i*38}" y="179" text-anchor="middle">${labEscape(c)}</text><text x="${27+i*38}" y="206" text-anchor="middle" fill="#8b91a5">${i}</text>`).join('')}</svg></div>`;
}

export function mountComputedLabs(root){
  const cleanupNetworks=mountNetworkLabs(root);
  const controller=new AbortController(),{signal}=controller;
  root.querySelectorAll('[data-computed-lab]').forEach(box=>{
    const type=box.dataset.labTemplate;let defaults;try{defaults=JSON.parse(box.querySelector('[data-lab-payload]').textContent);}catch{return;}
    const state=JSON.parse(JSON.stringify(defaults)),q=s=>box.querySelector(s),controls=()=>Object.fromEntries([...box.querySelectorAll('[data-lab-control]')].map(e=>[e.dataset.labControl,Number(e.value)]));
    let drag=null,plotBounds=null;
    const setControls=values=>Object.entries(values).forEach(([key,value])=>{const e=q(`[data-lab-control="${key}"]`);if(e)e.value=String(value);});
    const draw=()=>{try{
      q('.lab-error').textContent='';box.querySelectorAll('[data-lab-control]').forEach(e=>e.previousElementSibling.textContent=labNum(Number(e.value)));
      let metrics='',chart='',feedback='',steps='';
      if(type==='forecast-lab-v1'){
        const values=labNumbers(q('[data-lab-values]').value),c=controls();q('[data-lab-control="window"]').max=String(values.length);c.window=Math.min(c.window,values.length);q('[data-lab-control="window"]').value=c.window;q('[data-lab-control="window"]').previousElementSibling.textContent=labNum(c.window);
        const method=q('[data-lab-method]').value,r=computeForecastLab({values,...c,method});
        q('[data-lab-control="alpha"]').disabled=method!=='ses';q('[data-lab-control="window"]').disabled=method!=='sma';
        const format=value=>Number.isFinite(value)&&value!==0&&Math.abs(value)<.0001?value.toExponential(3):labNum(value);
        metrics=labMetric('下一期预测',format(r.forecast[0]))+labMetric('一步预测 MAE',format(r.mae))+labMetric('一步预测 RMSE',format(r.rmse))+labMetric('可评估期数',r.count);
        chart=labPlot([{name:'实际值',values},{name:'历史一步预测',values:r.fitted},{name:'递归未来预测',values:Array(values.length).fill(null).concat(r.forecast),dashed:true}]);
        const methodLabel=method==='sma'?`简单移动平均 SMA（窗口 ${c.window}）`:method==='ses'?`简单指数平滑 SES（α=${format(c.alpha)}）`:'朴素预测（沿用上一期）';
        let diagnosis;
        if(!r.count)diagnosis='历史不足，没有可评估的一步预测残差；MAE、RMSE 暂不可计算，不能记为 0。可缩小移动窗口或增加观测后再比较。';
        else if(r.residuals.every(value=>value===null||value===0))diagnosis='当前有效残差均为 0，只说明这些可评估历史期的预测与观测一致，不能据此判断现实中没有事件或未来不会出错。';
        else if(Math.abs(r.rmse-r.mae)<=32*Number.EPSILON*Math.max(Math.abs(r.mae),Math.abs(r.rmse)))diagnosis='MAE 与 RMSE 在计算精度内相等，当前有效残差的绝对值近似相同；残差的正负仍需逐期查看。这不表示误差服从均匀分布。';
        else diagnosis='RMSE 大于 MAE，当前有效残差的绝对值有差异。请检查逐期残差和平方误差，比较各期对误差的贡献；仅凭这两个指标不能断定是少数大误差，也不能判定事件类型。';
        const rule=method==='sma'?`下一期 = 最近 ${c.window} 期的平均值 = (${values.slice(-c.window).map(format).join(' + ')}) / ${c.window} = ${format(r.forecast[0])}。后续预测将已算出的预测值加入窗口，递归计算。`:method==='ses'?`水平更新：Lₜ = ${format(c.alpha)} × yₜ + ${format(1-c.alpha)} × Lₜ₋₁；本次未来各期预测均为最后水平 ${format(r.forecast[0])}。`:`本次未来各期预测沿用最后一期观测 ${format(r.forecast[0])}。`;
        feedback=`当前方法：${methodLabel}。可评估期数 ${r.count}，MAE = ${format(r.mae)}，RMSE = ${format(r.rmse)}。${diagnosis} ${rule} 历史一步预测只使用该期之前的观测。${method==='sma'?'增大窗口通常更平滑，但也更滞后。':method==='ses'?'α 越大越重视最新观测；α=0 时保持初值，α=1 时等价于朴素预测。':''} 可切换方法或修改参数，比较同一组数据的残差。这里展示历史一步预测误差和未来外推，尚不能作为独立测试集的泛化结论。`;
        const history=values.slice(),futureRows=r.forecast.map((prediction,index)=>{
          const basis=method==='sma'?`最近 ${c.window} 项：${history.slice(-c.window).map((value,j)=>`${history.length-c.window+j<values.length?'观测':'预测'} ${format(value)}`).join('，')}；取平均`:method==='ses'?`保持最后更新水平 ${format(prediction)}`:`沿用最后观测 ${format(values.at(-1))}`;
          history.push(prediction);return [index+1,values.length+index+1,format(prediction),basis];
        });
        steps='<h4>历史一步预测与误差</h4>'+labTable(['期数','实际 y','预测 ŷ','残差 y−ŷ','绝对误差','平方误差'],values.map((v,i)=>[i+1,format(v),format(r.fitted[i]),format(r.residuals[i]),r.residuals[i]===null?'—':format(Math.abs(r.residuals[i])),r.residuals[i]===null?'—':format(r.residuals[i]**2)]))+'<h4>未来逐期预测</h4><p>'+labEscape(rule)+' 未来观测尚未提供，因此这些预测不参与 MAE、RMSE 计算。</p>'+labTable(['向前期数 h','序列期数','预测 ŷ','本期计算依据'],futureRows);
      }else if(type==='regression-lab-v1'){
        const x=labNumbers(q('[data-lab-x]').value,3,80),y=labNumbers(q('[data-lab-y]').value,3,80),r=computeRegressionLab({x,y});state.x=x;state.y=y;
        const marginX=(Math.max(...x)-Math.min(...x)||1)*.2,marginY=(Math.max(...y)-Math.min(...y)||1)*.2;
        const bounds=plotBounds||{xmin:Math.min(...x)-marginX,xmax:Math.max(...x)+marginX,ymin:Math.min(...y)-marginY,ymax:Math.max(...y)+marginY};
        metrics=labMetric('斜率 b',labNum(r.slope))+labMetric('截距 a',labNum(r.intercept))+labMetric('R²',labNum(r.r2))+labMetric('残差平方和 SSE',labNum(r.sse));
        chart=labPlot([],{points:x.map((v,i)=>({x:v,y:y[i]})),residuals:r.residuals,bounds,xLabel:'X',yLabel:'Y'});
        const px=v=>58+(v-bounds.xmin)/(bounds.xmax-bounds.xmin)*674,py=v=>266-(v-bounds.ymin)/(bounds.ymax-bounds.ymin)*234;
        chart=chart.replace('</svg>',`<line x1="${px(bounds.xmin)}" x2="${px(bounds.xmax)}" y1="${py(r.intercept+r.slope*bounds.xmin)}" y2="${py(r.intercept+r.slope*bounds.xmax)}" stroke="#c35420" stroke-width="2" pointer-events="none"/></svg>`);
        feedback=`拟合方程：ŷ = ${labNum(r.intercept)} ${r.slope<0?'−':'+'} ${labNum(Math.abs(r.slope))} × x。橙色虚线是每个观测的残差。拖动极端点观察斜率与 R² 的变化；相关关系并不证明因果关系。${r.r2===null?' Y 没有变化，R² 不定义。':''}`;
        steps=`<p>b = Σ(x−x̄)(y−ȳ) / Σ(x−x̄)² = ${labNum(r.sxy)} / ${labNum(r.sxx)}；a = ȳ − b x̄。</p>`+labTable(['点','X','Y','拟合 ŷ','残差'],x.map((v,i)=>[i+1,labNum(v),labNum(y[i]),labNum(r.fitted[i]),labNum(r.residuals[i])]));
      }else if(type==='text-analysis-lab-v1'){
        const custom_dictionary=Object.create(null);
        for(const line of q('[data-lab-dictionary]').value.split(/\r?\n/).filter(v=>v.trim())){const match=line.trim().match(/^(\S+)\s+(\d+)$/u);if(!match||Array.from(match[1]).length>30||!Number.isSafeInteger(Number(match[2]))||Number(match[2])<1||Number(match[2])>1e9)throw Error('词典每行须为：词语 正整数频次；词语不超过 30 字，频次为 1–十亿。');custom_dictionary[match[1]]=Number(match[2]);}
        if(Object.keys(custom_dictionary).length+Object.keys(defaults.dictionary||{}).length>500)throw Error('基础词典与自定义词典合计不能超过 500 个词。');
        const r=computeTextLab({...defaults,custom_dictionary,text:q('[data-lab-text]').value,use_custom:q('[data-lab-custom]').checked,method:q('[data-lab-method]').value});
        metrics=labMetric('切分词元',r.tokens.length)+labMetric('正向命中',r.positive)+labMetric('负向命中',r.negative)+labMetric('词典语调',labNum(r.tone));chart=labTextDag(r);
        feedback=`语调 = (正向词数 − 负向词数) / (正向词数 + 负向词数) = ${labNum(r.tone)}。${r.positive+r.negative===0?'没有命中情绪词，不能据此判断文本中性。':r.tone>0?'按当前词典偏正向。':r.tone<0?'按当前词典偏负向。':'正负命中相同。'} 词典法不理解否定、反讽和上下文；切分方式也会影响词频。可切换词典和模式比较。`;
        steps=`<p>自后向前计算 best[i] = max(log(freq / 总词频) + best[j])，再从首字沿最优边回溯。词典缺失时使用单字兜底。路径对数分数：${labNum(r.score)}。</p>`+labTable(['词','次数','情绪贡献'],r.terms.map(v=>[v.word,v.count,v.contribution]))+labTable(['起点','选词','终点','词频'],r.path.map(e=>[e.start,e.word,e.end,e.frequency]));
      }else{
        const c=controls(),population=defaults.population??1000,initial_infected=Math.max(1,Math.min(population-1,c.initial_fraction*population)),r=computeSirLab({...defaults,...c,population,initial_infected});
        metrics=labMetric('R₀ = β/γ',labNum(r.r0))+labMetric('观测窗内峰值时刻',`${labNum(r.peak_time)} 天`)+labMetric('峰值传播者',`${labNum(r.peak_infected*100)}%`)+labMetric('峰值时 S',labNum(r.s_at_peak))+labMetric('窗口结束累计触达',`${labNum(r.final_reach*100)}%`);
        const sampled=r.series.filter((v,i)=>i%10===0);chart=labPlot([{name:'S 易感者',values:sampled.map(v=>v.s)},{name:'I 传播者',values:sampled.map(v=>v.i)},{name:'R 已恢复',values:sampled.map(v=>v.r)}],{xLabel:'时间（天）',yLabel:'人群比例',bounds:{xmin:0,xmax:c.days,ymin:0,ymax:1},threshold:r.threshold,marker:{x:r.peak_time,y:r.peak_infected,label:`峰值 ${labNum(r.peak_infected*100)}%`}});
        feedback=`当前 βS₀/γ = ${labNum(r.r0*(1-initial_infected/population))}，${r.r0*(1-initial_infected/population)>1?'初期传播人数增长。':'初期传播人数下降。'}${r.peak_at_boundary?' 峰值位于窗口边界，不能把它当作内部峰值，也不能声称 S(t*)≈1/R₀。':' 内部峰值满足 dI/dt≈0，因此 S(t*)≈γ/β。'} 累计触达为窗口结束时 1−S(T)，不等于无限长时间的最终规模。`;
        steps='<p>dS/dt = −βSI；dI/dt = βSI−γI；dR/dt = γI。以 0.1 天步长作四阶 Runge–Kutta 积分；S+I+R 应始终为 1。</p>'+labTable(['天','S','I','R','合计'],sampled.filter((_,i)=>i%Math.max(1,Math.floor(sampled.length/20))===0).map(v=>[labNum(v.t),labNum(v.s),labNum(v.i),labNum(v.r),labNum(v.s+v.i+v.r)]));
      }
      q('[data-lab-metrics]').innerHTML=metrics;q('[data-lab-chart]').innerHTML=chart;q('[data-lab-feedback]').textContent=feedback;q('[data-lab-steps]').innerHTML=steps;
    }catch(error){q('.lab-error').textContent=error.message;q('[data-lab-metrics]').innerHTML='';q('[data-lab-chart]').innerHTML='';q('[data-lab-steps]').innerHTML='';q('[data-lab-feedback]').textContent='修改输入后将重新计算。';}};
    const restore=(p=defaults)=>{plotBounds=null;if(type==='forecast-lab-v1'){q('[data-lab-values]').value=(p.values||defaults.values||[]).join(', ');q('[data-lab-method]').value=p.method||defaults.method||'sma';setControls({...defaults,...p});}
      if(type==='regression-lab-v1'){q('[data-lab-x]').value=(p.x||defaults.x||[]).join(', ');q('[data-lab-y]').value=(p.y||defaults.y||[]).join(', ');}
      if(type==='text-analysis-lab-v1'){q('[data-lab-text]').value=p.text??defaults.text??'';q('[data-lab-custom]').checked=p.use_custom??defaults.use_custom??false;q('[data-lab-method]').value=p.method||defaults.method||'dag';q('[data-lab-dictionary]').value=Object.entries(p.custom_dictionary??defaults.custom_dictionary??{}).map(([word,freq])=>`${word} ${freq}`).join('\n');}
      if(type==='sir-v1')setControls({...defaults,initial_fraction:(defaults.initial_infected??Math.min(40,(defaults.population??1000)-1))/(defaults.population??1000)});draw();};
    box.addEventListener('input',e=>{if(e.target.matches('textarea,input')){plotBounds=null;draw();}},{signal});
    box.addEventListener('change',e=>{if(e.target.matches('select,input[type=checkbox]'))draw();},{signal});
    box.addEventListener('click',e=>{const button=e.target.closest('button');if(!button)return;if(button.hasAttribute('data-lab-reset'))restore();if(button.hasAttribute('data-lab-preset'))restore((defaults.presets||[])[Number(button.dataset.labPreset)]);if(button.dataset.labScenario){const c=controls();setControls(button.dataset.labScenario==='media'?{beta:Math.min(1.2,c.beta+.15)}:button.dataset.labScenario==='rumour'?{beta:Math.max(.01,c.beta-.15)}:{gamma:Math.min(1,c.gamma+.15)});draw();}},{signal});
    const movePoint=(i,x,y)=>{state.x[i]=labClamp(x,plotBounds.xmin,plotBounds.xmax);state.y[i]=labClamp(y,plotBounds.ymin,plotBounds.ymax);q('[data-lab-x]').value=state.x.map(v=>Number(v.toFixed(4))).join(', ');q('[data-lab-y]').value=state.y.map(v=>Number(v.toFixed(4))).join(', ');draw();};
    const boundsFrom=svg=>Object.fromEntries(['xmin','xmax','ymin','ymax'].map(k=>[k,Number(svg.dataset[k])]));
    box.addEventListener('pointerdown',e=>{const point=e.target.closest('[data-lab-point]');if(!point)return;const svg=point.closest('svg');plotBounds=boundsFrom(svg);drag={index:Number(point.dataset.labPoint),rect:svg.getBoundingClientRect()};box.setPointerCapture(e.pointerId);e.preventDefault();},{signal});
    box.addEventListener('pointermove',e=>{if(!drag)return;const {rect,index}=drag,vx=(e.clientX-rect.left)/rect.width*780,vy=(e.clientY-rect.top)/rect.height*315;movePoint(index,plotBounds.xmin+(vx-58)/674*(plotBounds.xmax-plotBounds.xmin),plotBounds.ymin+(266-vy)/234*(plotBounds.ymax-plotBounds.ymin));},{signal});
    box.addEventListener('pointerup',()=>{drag=null;},{signal});box.addEventListener('pointercancel',()=>{drag=null;},{signal});
    box.addEventListener('keydown',e=>{const point=e.target.closest('[data-lab-point]');if(!point||!['ArrowLeft','ArrowRight','ArrowUp','ArrowDown'].includes(e.key))return;e.preventDefault();plotBounds=boundsFrom(point.closest('svg'));const i=Number(point.dataset.labPoint),dx=(plotBounds.xmax-plotBounds.xmin)/50,dy=(plotBounds.ymax-plotBounds.ymin)/50;movePoint(i,state.x[i]+(e.key==='ArrowLeft'?-dx:e.key==='ArrowRight'?dx:0),state.y[i]+(e.key==='ArrowDown'?-dy:e.key==='ArrowUp'?dy:0));q(`[data-lab-point="${i}"]`)?.focus();},{signal});
    draw();
  });
  return ()=>{controller.abort();cleanupNetworks();};
}

export function computeNetworkLab(params={}){
  const n=params.n??12,model=params.model??'manual',p=params.probability??.15,k=params.neighbors??2,m=params.attachment??2,removed=params.removed_node??-1;
  if(!Number.isInteger(n)||n<3||n>40||!['manual','er','ws','ba'].includes(model)||!Number.isFinite(p)||p<0||p>1||!Number.isInteger(k)||k<2||k>=n||k%2||!Number.isInteger(m)||m<1||m>=n||!Number.isInteger(removed)||removed< -1||removed>=n)throw new Error('请检查节点数、概率和连接参数。');
  let seed=params.seed??42;if(!Number.isInteger(seed)||seed<0||seed>4294967295)throw new Error('随机种子须为 0–4294967295 的整数。');
  const random=()=>{seed=(Math.imul(1664525,seed)+1013904223)>>>0;return seed/4294967296;};
  const key=(a,b)=>a<b?a+','+b:b+','+a,edges=new Set(),add=(a,b)=>edges.add(key(a,b));
  if(model==='manual'){
    if(!Array.isArray(params.edges??[])||(params.edges??[]).length>780)throw new Error('连边数据无效。');
    for(const edge of params.edges??[]){if(!Array.isArray(edge)||edge.length!==2||edge.some(v=>!Number.isInteger(v)||v<0||v>=n)||edge[0]===edge[1]||edges.has(key(...edge)))throw new Error('连边须为不同有效节点组成的不重复数对。');add(...edge);}
  }else if(model==='er'){
    for(let a=0;a<n;a++)for(let b=a+1;b<n;b++)if(random()<p)add(a,b);
  }else if(model==='ws'){
    for(let d=1;d<=k/2;d++)for(let a=0;a<n;a++)add(a,(a+d)%n);
    for(let d=1;d<=k/2;d++)for(let a=0;a<n;a++)if(random()<p){const b=(a+d)%n,choices=Array.from({length:n},(_,v)=>v).filter(v=>v!==a&&!edges.has(key(a,v)));if(choices.length){const target=choices[Math.floor(random()*choices.length)];edges.delete(key(a,b));add(a,target);}}
  }else{
    for(let b=1;b<=m;b++)add(0,b);
    for(let node=m+1;node<n;node++){
      const degrees=Array.from({length:node},(_,v)=>[...edges].filter(e=>e.split(',').map(Number).includes(v)).length),selected=new Set();
      while(selected.size<m){const target=random()*degrees.reduce((a,b)=>a+b,0);let cumulative=0;for(let v=0;v<node;v++){cumulative+=degrees[v];if(target<cumulative){selected.add(v);break;}}}
      [...selected].sort((a,b)=>a-b).forEach(v=>add(node,v));
    }
  }
  const sortPairs=list=>list.sort((a,b)=>a[0]-b[0]||a[1]-b[1]),original_edges=sortPairs([...edges].map(e=>e.split(',').map(Number))),pairs=original_edges.filter(e=>!e.includes(removed));
  const nodes=Array.from({length:n},(_,i)=>i).filter(i=>i!==removed),adj=Array.from({length:n},()=>new Set());pairs.forEach(([a,b])=>{adj[a].add(b);adj[b].add(a);});
  const unseen=new Set(nodes),components=[];
  while(unseen.size){const queue=[Math.min(...unseen)],part=[];unseen.delete(queue[0]);for(let i=0;i<queue.length;i++){const a=queue[i];part.push(a);for(const b of [...adj[a]].sort((a,b)=>a-b))if(unseen.delete(b))queue.push(b);}components.push(part.sort((a,b)=>a-b));}
  components.sort((a,b)=>b.length-a.length||a[0]-b[0]);const largest=components[0];let totalDistance=0;
  for(const start of largest){const distances=new Map([[start,0]]),queue=[start];for(let i=0;i<queue.length;i++)for(const b of adj[queue[i]])if(!distances.has(b)){distances.set(b,distances.get(queue[i])+1);queue.push(b);}totalDistance+=[...distances.values()].reduce((a,b)=>a+b,0);}
  const clustering=nodes.map(v=>{const ns=[...adj[v]],degree=ns.length;let links=0;for(let i=0;i<degree;i++)for(let j=i+1;j<degree;j++)if(adj[ns[i]].has(ns[j]))links++;return degree>1?2*links/(degree*(degree-1)):0;});
  const count=nodes.length;return {n,active_nodes:count,model,edges:pairs,original_edges,edge_count:pairs.length,degrees:adj.map((a,i)=>i===removed?null:a.size),average_degree:2*pairs.length/count,density:2*pairs.length/(count*(count-1)),clustering:clustering.reduce((a,b)=>a+b,0)/count,components:components.length,largest_component:largest.length,path_length_largest:largest.length>1?totalDistance/(largest.length*(largest.length-1)):0,removed_node:removed,matrix:adj.map(a=>Array.from({length:n},(_,b)=>Number(a.has(b))))};
}

function renderNetworkLab(resource,index){
  const params=resource.params||{},models=resource.template_id==='network-models-lab-v1';
  return '<section class="lesson-resource lesson-computed-lab lesson-network-lab" data-network-lab="'+index+'"><div class="lesson-kicker">EXPLORE · COMPUTE · EXPLAIN</div><h3>'+labEscape(resource.title||'经济网络实验')+'</h3><p class="lab-question">'+labEscape(resource.learning_question||resource.design?.learning_question||'改变连接会怎样影响网络？')+'</p>'+labDescription(resource.description||'先预测，再改变一个参数观察结果。')+'<div class="lab-controls">'+(models?'<label>网络模型<select data-net-field="model"><option value="er">ER 随机连接</option><option value="ws">WS 小世界重连</option><option value="ba">BA 增长与优先连接</option></select></label><label>节点数<input data-net-field="n" type="number" min="3" max="40"></label><label data-net-probability>连接/重连概率<input data-net-field="probability" type="range" min="0" max="1" step=".01"><output data-net-probability-value></output></label><label data-net-neighbors>环中近邻数（偶数）<input data-net-field="neighbors" type="number" min="2" step="2"></label><label data-net-attachment>新节点连边数<input data-net-field="attachment" type="number" min="1"></label><label>随机种子<input data-net-field="seed" type="number" min="0" max="4294967295"></label>':'<p>点击邻接矩阵非对角格添加/删除一条无向边；对应的对称格、网络图与指标同时变化。</p>')+'<label>移除一个节点<select data-net-field="removed_node"></select></label></div><div class="lab-presets"><button type="button" data-net-reset>↺ 恢复默认</button>'+(models?'<button type="button" data-net-resample>换一组随机样本</button>':'')+'</div><p class="lab-error" role="alert"></p><div data-net-metrics class="lab-metrics" aria-live="polite"></div><div data-net-graph></div><p data-net-selected aria-live="polite">点击图中节点查看邻居和度。</p><div class="network-matrix-wrap"><table data-net-matrix aria-label="邻接矩阵"></table></div><div data-net-degrees></div><p data-net-feedback class="lesson-insight" aria-live="polite"></p><p class="lab-hint">教学模拟：无向、无权、无自环网络。节点移除仅观察结构，不代表银行违约损失或传播算法。路径长度仅在最大连通分量计算；不同模型单次样本不能证明普遍规律。BA 从星形初始图开始，与其他初始图的数值可能不同。</p><script type="application/json" data-net-payload>'+labJson(params)+'</script></section>';
}

function mountNetworkLabs(root){
  const controller=new AbortController(),signal=controller.signal;
  root.querySelectorAll('[data-network-lab]').forEach(box=>{
    const q=s=>box.querySelector(s);let defaults;try{defaults=JSON.parse(q('[data-net-payload]').textContent);}catch{return;}
    let state={n:12,model:'manual',probability:.15,neighbors:2,attachment:2,seed:42,removed_node:-1,edges:[],...defaults},result;
    const initial=JSON.parse(JSON.stringify(state)),models=!!q('[data-net-field="model"]');
    function controls(){box.querySelectorAll('[data-net-field]').forEach(el=>{const field=el.dataset.netField;if(field==='removed_node')el.innerHTML='<option value="-1">不移除</option>'+Array.from({length:state.n},(_,i)=>'<option value="'+i+'">节点 '+i+'</option>').join('');el.value=String(state[field]);});if(models){q('[data-net-probability]').hidden=state.model==='ba';q('[data-net-neighbors]').hidden=state.model!=='ws';q('[data-net-attachment]').hidden=state.model!=='ba';q('[data-net-probability-value]').textContent=Number(state.probability).toFixed(2);}}
    function draw(){try{
      result=computeNetworkLab(state);q('.lab-error').textContent='';
      q('[data-net-metrics]').innerHTML=[['剩余节点',result.active_nodes],['边',result.edge_count],['平均度',result.average_degree.toFixed(2)],['密度',result.density.toFixed(3)],['平均聚类',result.clustering.toFixed(3)],['连通分量',result.components],['最大分量路径',result.path_length_largest.toFixed(2)]].map(([label,value])=>'<span><small>'+label+'</small><strong>'+value+'</strong></span>').join('');
      const position=i=>[320+235*Math.cos(2*Math.PI*i/state.n-Math.PI/2),220+178*Math.sin(2*Math.PI*i/state.n-Math.PI/2)];
      const lines=result.edges.map(([a,b])=>{const u=position(a),v=position(b);return '<line x1="'+u[0]+'" y1="'+u[1]+'" x2="'+v[0]+'" y2="'+v[1]+'" stroke="#aebec9" stroke-width="1.6"/>';}).join('');
      const circles=Array.from({length:state.n},(_,i)=>{const [x,y]=position(i);return '<g role="button" tabindex="0" data-net-node="'+i+'" aria-label="节点 '+i+'"><circle cx="'+x+'" cy="'+y+'" r="14" fill="'+(i===state.removed_node?'#a7a7a7':'#315d86')+'"/><text x="'+x+'" y="'+(y+4)+'" text-anchor="middle" fill="white" font-size="11">'+i+'</text></g>';}).join('');
      q('[data-net-graph]').innerHTML='<svg viewBox="0 0 640 440" role="img" aria-label="网络连接图">'+lines+circles+'</svg>';
      const matrix=q('[data-net-matrix]');matrix.innerHTML='<thead><tr><th scope="col">节点</th>'+Array.from({length:state.n},(_,i)=>'<th scope="col">'+i+'</th>').join('')+'</tr></thead><tbody>'+result.matrix.map((row,a)=>'<tr><th scope="row">'+a+'</th>'+row.map((value,b)=>'<td>'+(models?String(value):'<button type="button" data-net-edge="'+a+','+b+'" aria-label="节点 '+a+' 与 '+b+' 的连接" aria-pressed="'+Boolean(value)+'"'+(a===b||a===state.removed_node||b===state.removed_node?' disabled':'')+'>'+value+'</button>')+'</td>').join('')+'</tr>').join('')+'</tbody>';
      q('[data-net-degrees]').innerHTML='<p>各节点的度：'+result.degrees.map((v,i)=>i+': '+(v??'已移除')).join(' · ')+'</p>';
      q('[data-net-feedback]').textContent='平均度 = 2 × '+result.edge_count+' / '+result.active_nodes+' = '+result.average_degree.toFixed(2)+'。最大连通分量包含 '+result.largest_component+' 个节点。'+(result.components>1?'网络不连通，不能把分量内路径长度称为全网平均路径。':'当前网络连通。');
      q('[data-net-selected]').textContent='点击图中节点查看邻居和度。';
    }catch(error){q('.lab-error').textContent=error.message;}}
    const select=i=>{q('[data-net-selected]').textContent=i===state.removed_node?'节点 '+i+' 已移除。':'节点 '+i+' 的度为 '+result.degrees[i]+'；邻居：'+(result.matrix[i].flatMap((v,j)=>v?[j]:[]).join('、')||'无');};
    box.addEventListener('input',event=>{const field=event.target.dataset.netField;if(!field)return;state[field]=field==='model'?event.target.value:Number(event.target.value);if(field==='n'&&Number.isInteger(state.n)&&state.n>=3&&state.n<=40){state.neighbors=Math.min(state.neighbors,2*Math.floor((state.n-1)/2));state.attachment=Math.min(state.attachment,state.n-1);state.removed_node=-1;controls();}if(models&&field!=='n')controls();draw();},{signal});
    box.addEventListener('click',event=>{const cell=event.target.closest('[data-net-edge]'),node=event.target.closest('[data-net-node]');if(cell&&!cell.disabled){const [a,b]=cell.dataset.netEdge.split(',').map(Number),key=([u,v])=>Math.min(u,v)+','+Math.max(u,v),wanted=key([a,b]),existing=state.edges.findIndex(e=>key(e)===wanted);if(existing<0)state.edges.push([Math.min(a,b),Math.max(a,b)]);else state.edges.splice(existing,1);draw();}else if(node)select(Number(node.dataset.netNode));else if(event.target.closest('[data-net-reset]')){state=JSON.parse(JSON.stringify(initial));controls();draw();}else if(event.target.closest('[data-net-resample]')){state.seed=(state.seed+1)>>>0;controls();draw();}},{signal});
    box.addEventListener('keydown',event=>{const node=event.target.closest('[data-net-node]');if(node&&['Enter',' '].includes(event.key)){event.preventDefault();select(Number(node.dataset.netNode));}},{signal});
    controls();draw();
  });return ()=>controller.abort();
}
