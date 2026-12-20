import {renderPythonNotebook, mountPythonNotebooks} from './lesson-python.js';
import {renderComputedLab, mountComputedLabs} from './lesson-interactions.js';
import {renderNarrationPlayer, mountNarrationPlayer, formatClock} from './narration-player.js?v=20261031-bayes-phase1';
// Student preview renderer. The QMD payload is data only: every value is escaped
// before insertion and interactive behaviour is supplied by this component registry.
const escape=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
// Parse only these display markers. Raw HTML, URLs and code never become DOM
// instructions; every source fragment is escaped before adding fixed tags.
function inlineMarkdown(value,depth=0){
  const source=String(value??'');let html='',plain='',index=0;
  const flush=()=>{html+=escape(plain);plain='';};
  const word=character=>/[\p{L}\p{N}_]/u.test(character||'');
  while(index<source.length){
    const character=source[index];
    if(character==='\\'&&/[\\`*_]/.test(source[index+1]||'')){plain+=source[index+1];index+=2;continue;}
    if(character==='`'||character==='*'||character==='_'){
      let end=index+1;while(source[end]===character)end++;
      const marker=source.slice(index,end),isCode=character==='`';
      if((isCode||marker.length<=3)&&source[end]&&!/\s/.test(source[end])&&!(character==='_'&&word(source[index-1]))){
        let close=source.indexOf(marker,end);
        while(close!==-1){
          if(close>end&&source[close-1]!=='\\'&&source[close-1]!==character&&source[close+marker.length]!==character&&!/\s/.test(source[close-1])&&!(character==='_'&&word(source[close+marker.length]))&&!source.slice(end,close).includes('\n'))break;
          close=source.indexOf(marker,close+marker.length);
        }
        if(close!==-1){
          flush();const raw=source.slice(end,close),inside=isCode||depth>=3?escape(raw):inlineMarkdown(raw,depth+1);
          html+=isCode?`<code>${inside}</code>`:marker.length===3?`<strong><em>${inside}</em></strong>`:marker.length===2?`<strong>${inside}</strong>`:`<em>${inside}</em>`;
          index=close+marker.length;continue;
        }
      }
      plain+=marker;index=end;continue;
    }
    plain+=character;index++;
  }
  flush();return html;
}
const lines=value=>inlineMarkdown(value).replace(/\r?\n/g,'<br>');
function markdownBlocks(value){
  const rows=String(value??'').split(/\r?\n/),output=[];let plain=[],index=0;
  const flush=()=>{if(plain.length){
    const source=plain.join('\n');let parts=[source];
    // Presentation-only breaks: preserve every character and avoid cutting markup/code.
    if(source.length>240&&!/[\x60*_]/.test(source)){
      parts=[];let start=0;
      for(let i=0;i<source.length;i++)if(/[。！？]/.test(source[i])&&i-start>=100){
        let end=i+1;if(/[”’」』]/.test(source[end]||''))end++;
        parts.push(source.slice(start,end));start=end;i=end-1;
      }
      if(start<source.length)parts.push(source.slice(start));
    }
    output.push(...parts.map(part=>'<p>'+lines(part)+'</p>'));plain=[];
  }};
  const item=line=>line.match(/^ {0,3}(?:([-+*])|(\d{1,6})[.)])\s+(\S.*)$/);
  while(index<rows.length){
    const fence=rows[index].match(/^ {0,3}(`{3,}|~{3,})[\w+-]*\s*$/);
    if(fence){
      let end=index+1;while(end<rows.length&&!new RegExp(`^ {0,3}${fence[1][0]}{${fence[1].length},}\\s*$`).test(rows[end]))end++;
      if(end<rows.length){flush();output.push(`<pre class="lesson-source-output"><code>${escape(rows.slice(index+1,end).join('\n'))}</code></pre>`);index=end+1;continue;}
    }
    const first=item(rows[index]);
    if(first){
      flush();const ordered=Boolean(first[2]),items=[];
      while(index<rows.length){const next=item(rows[index]);if(!next||Boolean(next[2])!==ordered)break;items.push(`<li>${inlineMarkdown(next[3])}</li>`);index++;}
      output.push(ordered?`<ol start="${Number(first[2])}">${items.join('')}</ol>`:`<ul>${items.join('')}</ul>`);continue;
    }
    if(!rows[index].trim()){flush();index++;continue;}
    plain.push(rows[index]);index++;
  }
  flush();return output.join('');
}
const structured=value=>{if(typeof value!=='string')return value;try{return JSON.parse(value);}catch{return value;}};
const text=value=>typeof value==='string'?value:JSON.stringify(value??'',null,2);
const jsonText=value=>JSON.stringify(value).replace(/</g,'\\u003c').replace(/>/g,'\\u003e').replace(/&/g,'\\u0026');
const finite=value=>Number.isFinite(Number(value));
const number=value=>finite(value)?Number(value):0;
const headingText=content=>{const value=structured(content);if(typeof value==='string')return value;if(value&&typeof value==='object')return typeof value.text==='string'?value.text:Array.isArray(value.inline)?value.inline.map(part=>part.text||'').join(''):'未命名章节';return '';};
const configOf=resource=>resource?.params||resource?.config||{};
const templateOf=resource=>String(resource?.template_id||resource?.template||resource?.config?.template_id||'').toLowerCase();
const networkPairs=edges=>edges.map(edge=>[String(Array.isArray(edge)?edge[0]:edge.source),String(Array.isArray(edge)?edge[1]:edge.target)]);
function inlineContent(value,blockContent=false){
  const format=blockContent?markdownBlocks:lines;
  if(value&&typeof value==='object'){
    if(Array.isArray(value.inline))return value.inline.map(part=>part.type==='math'?(part.latex?`<span class="lesson-inline-math" data-latex="${escape(part.latex)}">${escape(part.latex)}</span>`:`<span class="lesson-inline-math" data-mathml="${escape(part.mathml||'')}" data-math-fallback="${escape(part.text||'公式待复核')}">${escape(part.text||'公式')}</span>`):lines(part.text||'')).join('');
    if(value.text)return format(value.text);
  }
  return format(text(value));
}
function imageRefs(value,sourceId,mediaBase='',mediaQuery=''){
  const base=mediaBase||`/api/v1/source-documents/${encodeURIComponent(sourceId)}/media/`;
  return Array.isArray(value?.image_refs)?value.image_refs.filter(ref=>!ref.external&&(ref.asset_path||ref.relationship_id)&&sourceId).map(ref=>`<figure class="lesson-figure"><img loading="lazy" src="${escape(base+(ref.asset_path||ref.relationship_id).split('/').map(encodeURIComponent).join('/')+mediaQuery)}" alt="教材原图"><figcaption>${escape(value.caption||'原教材图片')}</figcaption></figure>`).join(''):'';
}

function renderBlock(block,index,sourceId,mediaBase='',mediaQuery=''){
  const value=structured(block.content),type=block.block_type||block.type,content=text(block.content),id=`lesson-block-${index}`;
  if(value?.code_role==='output'||value?.code_role==='unclassified')return `<details class="lesson-source-result" id="${id}"><summary>${value.code_role==='output'?'教材参考输出':'教材代码（待确认语言）'}</summary><pre class="lesson-source-output">${escape(value.text||'')}</pre></details>`;
  if(value?.code_role==='source'&&value?.language==='python')return `<div id="${id}">${renderNotebook({title:'教材 Python 实验',session:'chapter-source',code:value.text,description:'原教材代码共享本章 Python 内核，请按顺序运行；教材外部数据和自定义模块需另行准备。',runnable:block.runnable!==false},`source-${index}`)}</div>`;
  if(type==='heading'){const level=Math.min(4,Math.max(2,Number(block.heading_level??1)+1));return `<h${level} id="${id}" data-lesson-heading="${index}">${inlineContent(value)}</h${level}>`;}
  if(type==='table'){
    const rows=Array.isArray(value)?value:value?.rows;
    if(Array.isArray(rows))return `<div class="lesson-table" id="${id}"><table><tbody>${rows.map((row,i)=>`<tr>${(Array.isArray(row)?row:[]).map(cell=>`<${i===0?'th':'td'} colspan="${Math.max(1,Math.min(100,Number(cell?.grid_span)||1))}">${Array.isArray(cell?.paragraphs)?cell.paragraphs.map(part=>{const val={text:part.text,...part.payload};return inlineContent(val)+imageRefs(val,sourceId,mediaBase,mediaQuery);}).join('<br>'):inlineContent(typeof cell==='object'?cell.text??cell.content??'':cell)}</${i===0?'th':'td'}>`).join('')}</tr>`).join('')}</tbody></table></div>`;
  }
  if(type==='formula'&&value?.inline&&value.inline.filter(part=>part.type!=='math').map(part=>part.text||'').join('').trim().length>50)return `<div id="${id}" class="lesson-paragraph">${inlineContent(value)}</div>`;
  if(type==='formula')return `<figure class="lesson-formula" id="${id}"><div>${value?.inline?inlineContent(value):Array.isArray(value?.native_math)?value.native_math.map(math=>math.latex?`<span class="lesson-latex" data-latex="${escape(math.latex)}">${escape(math.latex)}</span>`:`<span data-mathml="${escape(math.mathml||'')}" data-math-fallback="${escape(math.linear_text_not_rendering||'公式待复核')}">${escape(math.linear_text_not_rendering||'公式')}</span>`).join(' '):inlineContent(value)}</div><figcaption>公式 · 请结合教材核对数学符号</figcaption></figure>`;
  if(type==='figure')return imageRefs(value,sourceId,mediaBase,mediaQuery)||`<figure class="lesson-figure" id="${id}"><div>图示 / 图片来源待核对</div><figcaption>${lines(typeof value==='object'?value?.caption||value?.alt||'原文图片':content)}</figcaption></figure>`;
  if(type==='video'){
    // 视频块（T6.5 / §11.1 A7）：协议与后端都定义了它，但渲染器此前**没有这个分支**，
    // 于是视频块被当成普通段落丢掉——教师预览与发布课件 iframe 都看不到。
    const config=value&&typeof value==='object'?value:{};
    const digest=String(config.media_digest||'');
    const local=/^[a-f0-9]{64}$/.test(digest)?`${mediaBase||`/api/v1/source-documents/${encodeURIComponent(sourceId)}/media/`}${digest}${mediaQuery||''}`:'';
    const raw=String((typeof block.url==='string'&&block.url)||config.url||local).trim();
    const external=/^https?:\/\//i.test(raw);
    // 只接受 http(s) 或平台内路径：块内容来自课件数据，不能把任意协议塞进 src。
    if(!raw||(!external&&!raw.startsWith('/'))){
      return `<figure class="lesson-video lesson-video-missing" id="${id}"><div class="lesson-video-placeholder"><strong>视频暂不可播放</strong><p>${escape(raw?'视频地址的协议不受支持，只接受 http(s) 或平台内路径。':'这一块没有填写视频地址。')}</p><p>请生成视频并插入课件，或补充可用的视频地址。</p></div><figcaption>${lines(config.caption||content||'教学视频')}</figcaption></figure>`;
    }
    let host='';
    if(external){try{host=new URL(raw).host}catch{host='外部站点'}}
    return `<figure class="lesson-video" id="${id}"><video controls preload="metadata" playsinline src="${escape(raw)}"></video><figcaption>${lines(config.caption||content||'教学视频')} · ${external?`外部来源 ${escape(host||'外部站点')}（需要联网）`:'平台视频'}</figcaption></figure>`;
  }
  if(type==='callout'||type==='term')return `<aside class="lesson-callout" id="${id}"><strong>${type==='term'?'术语解释':'理解与思考'}</strong><p>${lines(typeof value==='object'?value?.definition||value?.text||content:content)}</p></aside>`;
  if(type==='pylab'||type==='code'||type==='notebook')return renderNotebook({title:'代码实验',description:'在浏览器内运行示例，修改代码后可再次运行。',code:typeof value==='object'?value?.code||value?.source||'':content,language:typeof value==='object'?value?.language||value?.lang||'python':'python',packages:typeof value==='object'?value?.packages||value?.requirements||[]:[],runnable:block.runnable!==false},`block-${index}`);
  return `<div id="${id}" class="lesson-paragraph">${inlineContent(value,true)}</div>${imageRefs(value,sourceId,mediaBase,mediaQuery)}`;
}

function normalizeSeries(config){
  const source=config.series||config.data||config.values||[];
  if(Array.isArray(source)&&source.length&&typeof source[0]==='object'&&!Array.isArray(source[0])){
    if(source[0].name||source[0].label||source[0].values||source[0].data)return source.map((entry,i)=>({name:String(entry.name||entry.label||`系列 ${i+1}`),values:(entry.values||entry.data||[]).map(number),color:entry.color}));
    return [{name:'系列 1',values:source.map(entry=>number(entry.value??entry.y))}];
  }
  if(source&&typeof source==='object'&&!Array.isArray(source))return Object.entries(source).map(([name,values])=>({name,values:Array.isArray(values)?values.map(number):[]}));
  return [{name:String(config.series_name||'系列 1'),values:Array.isArray(source)?source.map(number):[]}];
}
function renderChartResource(resource,index){
  const config=configOf(resource),series=normalizeSeries(config).filter(item=>item.values.length>1).slice(0,12),labels=(config.labels||config.x||config.categories||[]).map(String);
  if(!series.length)return `<section class="lesson-resource lesson-interactive"><div class="lesson-kicker">INTERACTIVE DEMO</div><h3>${escape(resource.title||resource.name||'交互演示')}</h3><p>此交互演示缺少可绘制的数据，请教师在资源编辑器补充 series / values。</p></section>`;
  return `<section class="lesson-resource lesson-interactive lesson-chart-resource" data-interactive-resource="${index}" data-interactive-template="chart"><div class="lesson-kicker">INTERACTIVE DEMO</div><div class="lesson-resource-heading"><h3>${escape(resource.title||resource.name||'交互数据浏览器')}</h3><span class="lesson-demo-badge">交互演示</span></div><p>${lines(resource.description||'点击系列按钮，观察数据变化。')}</p><div class="lesson-segmented" role="group" aria-label="选择数据系列">${series.map((item,i)=>`<button type="button" class="${i===0?'active':''}" data-chart-series="${i}">${escape(item.name)}</button>`).join('')}<button type="button" data-chart-series="all">全部叠加</button></div><div class="lesson-chart lesson-chart-large" data-chart-output aria-live="polite"></div><div class="lesson-insight">${escape(config.insight||'图表用于观察变量的相对变化，结论请结合教材上下文解释。')}</div><script type="application/json" data-chart-payload>${jsonText({series,labels,chartType:config.chart_type})}</script></section>`;
}

function renderSirResource(resource,index){
  const config=configOf(resource),beta=Math.min(1.2,Math.max(.01,number(config.beta)||.35)),gamma=Math.min(1,Math.max(.01,number(config.gamma)||.1));
  return `<section class="lesson-resource lesson-interactive lesson-sir" data-interactive-resource="${index}" data-interactive-template="sir" data-sir-config="${escape(JSON.stringify(config))}"><div class="lesson-kicker">INTERACTIVE DEMO</div><div class="lesson-resource-heading"><h3>${escape(resource.title||resource.name||'SIR 叙事传播模拟器')}</h3><span class="lesson-demo-badge">可调参数</span></div><p>${lines(resource.description||'调整传播率 β 与恢复率 γ，观察叙事传播曲线。')}</p><div class="lesson-controls-grid"><label>传播率 β <output>${beta}</output><input type="range" data-sir-param="beta" min="0.01" max="1.2" step="any" value="${beta}"></label><label>恢复率 γ <output>${gamma}</output><input type="range" data-sir-param="gamma" min="0.01" max="1" step="any" value="${gamma}"></label><button type="button" class="btn small" data-sir-preset="media">媒体放大（β↑）</button><button type="button" class="btn small" data-sir-preset="rumour">官方辟谣（β↓）</button></div><div class="lesson-chart lesson-chart-large" data-sir-output></div><p class="lesson-result" data-sir-result aria-live="polite"></p></section>`;
}

function renderNetworkResource(resource,index){
  const config=configOf(resource),nodes=Array.isArray(config.nodes)?config.nodes:[],edges=Array.isArray(config.edges)?config.edges:[];
  if(nodes.length<2||nodes.length>60)return `<section class="lesson-resource lesson-interactive"><h3>${escape(resource.title||resource.name||'网络实验')}</h3><p>网络实验需要 2–60 个节点及边数据，请教师补充。</p></section>`;
  const items=nodes.map((node,i)=>({id:String(typeof node==='object'?node.id??i:node),label:String(typeof node==='object'?node.label||node.name||node.id||i:node),x:260+190*Math.cos(2*Math.PI*i/nodes.length-Math.PI/2),y:190+150*Math.sin(2*Math.PI*i/nodes.length-Math.PI/2)}));
  const pairs=networkPairs(edges),known=new Map(items.map(node=>[node.id,node]));
  const links=pairs.filter(([s,t])=>known.has(s)&&known.has(t));
  return `<section class="lesson-resource lesson-interactive lesson-network" data-interactive-resource="${index}" data-interactive-template="network"><div class="lesson-kicker">EXPLORE THE NETWORK</div><div class="lesson-resource-heading"><h3>${escape(resource.title||resource.name||'经济网络节点实验')}</h3><span class="lesson-demo-badge">点击节点</span></div><p>${lines(resource.description||'点击节点查看直接连接，观察网络中的中心节点。')}</p><svg class="network-preview" viewBox="0 0 520 390" role="img" aria-label="经济网络节点与连边">${links.map(([s,t])=>`<line data-edge="${escape(s)}|${escape(t)}" x1="${known.get(s).x}" y1="${known.get(s).y}" x2="${known.get(t).x}" y2="${known.get(t).y}" stroke="#b8c7c0" stroke-width="2"/>`).join('')}${items.map(node=>`<g tabindex="0" role="button" aria-label="${escape(node.label)}" data-network-node="${escape(node.id)}"><circle cx="${node.x}" cy="${node.y}" r="18" fill="#35516c"/><text x="${node.x}" y="${node.y+4}" text-anchor="middle" fill="white" font-size="9">${escape(node.label.slice(0,6))}</text></g>`).join('')}</svg><div class="network-degrees">${items.map(node=>`<span data-network-degree="${escape(node.id)}">${escape(node.label)}<strong>度：${pairs.filter(([s,t])=>s===node.id||t===node.id).length}</strong></span>`).join('')}</div><p class="lesson-network-status" aria-live="polite">节点的度表示与其直接相连的边数。</p><script type="application/json" data-network-payload>${jsonText({links})}</script></section>`;
}

function renderNotebook(spec,id){
  return renderPythonNotebook(spec,id);
}
// Exports drop every line that starts with "import ", so Python imports in the
// templates below are written through this prefix.
const pyLabImport='import';
// Companion Python for each lab. It is generated from the same validated params
// and mirrors the in-page algorithm, so students can check the numbers line by
// line. Teacher/model text only ever lands in single-line comments.
const pyLabComment=value=>String(value??'').replace(/[\u0000-\u001f\u007f\u0085\u2028\u2029]+/g,' ').trim().slice(0,240);
const pyLabList=(value,fallback=[])=>JSON.stringify((Array.isArray(value)?value:fallback).map(x=>finite(typeof x==='object'&&x?x.value:x)?Number(typeof x==='object'&&x?x.value:x):0));
const pyLabNum=(value,fallback,lo,hi)=>{const n=finite(value)?Number(value):fallback;return String(Math.max(lo,Math.min(hi,n)));};
const pyLabInt=(value,fallback,lo,hi)=>String(Math.round(Number(pyLabNum(value,fallback,lo,hi))));
const pyLabStr=value=>JSON.stringify(String(value??''));
function pyLabHeader(resource,summary){
  const design=resource.design||{},question=resource.learning_question||design.learning_question;
  const origin=resource.data_origin==='source'?'教材原始数据':resource.data_origin==='teaching-simulation'?'教学模拟数据（非真实观测）':'请核对数据来源';
  return [`# ===== 实验：${pyLabComment(resource.title||'参数探索')} =====`,
    question?`# 探索问题：${pyLabComment(question)}`:null,
    `# 数据性质：${origin}`,
    `# 本代码与上方交互实验使用同一组初始参数和同一算法：${summary}`,
    '# 修改“第 0 步”的参数后点“运行”（Ctrl/⌘+Enter），把结果与上方实验逐项核对。'].filter(Boolean).join('\n');
}
// Turn the reviewed blueprint test cases into concrete "change X, expect Y" tasks.
function pyLabExercises(resource,fallback){
  const cases=Array.isArray(resource.design?.test_cases)?resource.design.test_cases:[];
  const tasks=cases.map(item=>{
    let changes={};try{changes=JSON.parse(item.parameter_changes_json||'{}')||{};}catch{}
    const edits=Object.entries(changes).filter(([key])=>/^[a-z_]{1,40}$/.test(key)&&key!=='presets').map(([key,value])=>Array.isArray(value)||value&&typeof value==='object'?`${key} 换成新的数据（共 ${Array.isArray(value)?value.length:Object.keys(value).length} 项，可参考上方实验的预设）`:`${key} = ${pyLabComment(JSON.stringify(value)).slice(0,60)}`);
    if(!edits.length)return null;
    return `# 练习：${pyLabComment(item.name)}——把 ${edits.join('，')} 后重新运行。\n#       预期：${pyLabComment(item.expected_behavior).slice(0,180)}`;
  }).filter(Boolean).slice(0,4);
  return `\n# ===== 动手练习 =====\n${(tasks.length?tasks:fallback).map((task,i)=>task.replace(/^# 练习：/,`# 练习 ${i+1}：`)).join('\n')}`;
}
function pyLabForecast(resource,params,method){
  const values=pyLabList(params.values||params.data||params.series),n=Math.max(2,JSON.parse(values).length);
  return `${pyLabHeader(resource,'朴素法 / 尾随移动平均 / 简单指数平滑的一步预测、残差、MAE、RMSE 与递推未来预测。')}
${pyLabImport} numpy as np
${pyLabImport} pandas as pd
${pyLabImport} matplotlib.pyplot as plt

# ---- 第 0 步：参数（改这里）----
values = ${values}
method = ${pyLabStr(method)}   # "naive" 朴素法 | "sma" 尾随移动平均 | "ses" 简单指数平滑
window = ${pyLabInt(params.window,Math.min(3,n),1,n)}          # 仅 sma 使用：用最近 window 期的平均作为下一期预测
alpha = ${pyLabNum(params.alpha,.3,0,1)}         # 仅 ses 使用：越大越重视最新观测，越小越平滑
horizon = ${pyLabInt(params.horizon,6,1,30)}         # 样本末端之后要预测的期数

assert len(values) >= 2, "至少需要两期观测"
assert method in ("naive", "sma", "ses"), "method 只能是 naive / sma / ses"
assert 1 <= window <= len(values), "window 必须在 1 到序列长度之间"
assert 0 <= alpha <= 1, "alpha 必须在 0 到 1 之间"

# ---- 第 1 步：逐期一步预测 ----
# 关键约束：预测第 t 期时只能用第 t 期之前的数据，否则就是“偷看未来”。
def one_step(values, method, window, alpha):
    fitted = [None] * len(values)
    level = values[0]                       # ses 的初始水平取第一期观测
    for t in range(1, len(values)):
        if method == "naive":
            fitted[t] = values[t - 1]           # 沿用上一期
        elif method == "sma":
            # 窗口内样本不足 window 期时无法预测，记为缺失
            fitted[t] = float(np.mean(values[t - window:t])) if t >= window else None
        else:
            fitted[t] = level                   # 先用旧水平预测 t 期……
            level = alpha * values[t] + (1 - alpha) * level   # ……再用 t 期实际值更新水平
    return fitted, level

fitted, level = one_step(values, method, window, alpha)

# ---- 第 2 步：残差逐期表 ----
table = pd.DataFrame({"期数": range(1, len(values) + 1), "实际值": values,
                      "一步预测": [np.nan if f is None else f for f in fitted]})
table["残差"] = table["实际值"] - table["一步预测"]
print("【逐期一步预测与残差】（NaN 表示信息不足、无法预测的起始期）")
print(table.round(3).to_string(index=False, max_rows=24))

# ---- 第 3 步：误差指标 ----
errors = table["残差"].dropna()
print(f"\\n纳入误差计算的期数 count = {len(errors)}，起始 {len(values) - len(errors)} 期被排除")
if len(errors):
    mae = errors.abs().mean()
    rmse = float(np.sqrt((errors ** 2).mean()))
    print(f"MAE = {mae:.3f}    RMSE = {rmse:.3f}")
    if mae > 0:
        print(f"RMSE / MAE = {rmse / mae:.2f}  （明显大于 1 说明少数大误差主导了平方误差）")
else:
    print("没有可计算的残差：window 太大，样本内没有一期能被预测。")

# ---- 第 4 步：样本末端之后的递推预测 ----
# 多步预测时，把前一步的预测值当作“新观测”继续往前推。
history = list(values)
forecast = []
for h in range(horizon):
    if method == "naive":
        nxt = history[-1]
    elif method == "sma":
        nxt = float(np.mean(history[-window:]))
    else:
        nxt = level                             # ses 的多步预测是一条水平线
    forecast.append(nxt)
    history.append(nxt)
print("\\n【未来预测】", [round(v, 3) for v in forecast])
print("注意：未来预测期没有实际值，不参与上面的 MAE / RMSE。")

# ---- 第 5 步：同一序列上三种方法对照 ----
print("\\n【方法对照】（同一数据、相同 window 与 alpha）")
for name in ("naive", "sma", "ses"):
    f, _ = one_step(values, name, window, alpha)
    e = np.array([y - p for y, p in zip(values, f) if p is not None])
    if len(e):
        print(f"  {name:5s}  count={len(e):3d}  MAE={np.abs(e).mean():8.3f}  RMSE={np.sqrt((e ** 2).mean()):8.3f}")
print("样本内误差最低，并不保证未来误差最低。")

# ---- 第 6 步：可视化 ----
fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(8, 6), sharex=True, gridspec_kw={"height_ratios": [2, 1]})
t_hist = np.arange(1, len(values) + 1)
t_future = np.arange(len(values) + 1, len(values) + horizon + 1)
ax1.plot(t_hist, values, "o-", color="#235885", label="实际值")
ax1.plot(t_hist, table["一步预测"], "s--", color="#c35420", label=f"一步预测（{method}）")
ax1.plot(t_future, forecast, "^:", color="#168375", label=f"未来 {horizon} 期预测")
ax1.axvline(len(values) + 0.5, color="#999999", lw=1)
ax1.text(len(values) + 0.6, ax1.get_ylim()[1], " 样本末端", va="top", fontsize=9, color="#666666")
ax1.set_ylabel("数值"); ax1.legend(fontsize=9); ax1.grid(alpha=.25)
ax2.bar(t_hist, table["残差"].fillna(0), color=np.where(table["残差"].fillna(0) >= 0, "#235885", "#ae3155"))
ax2.axhline(0, color="#333333", lw=.8)
ax2.set_xlabel("期数"); ax2.set_ylabel("残差"); ax2.grid(alpha=.25)
plt.tight_layout(); plt.show()
${pyLabExercises(resource,[
  '# 练习：把 method 依次改为 "naive"、"sma"、"ses"，记录第 5 步中误差最低的方法，并思考它是否一定最适合未来。',
  '# 练习：保持 method = "sma"，把 window 从 2 增大到 8，观察一步预测曲线是否更平滑、对水平变化是否更滞后。',
  '# 练习：只修改 horizon，确认第 3 步的 MAE / RMSE 不变，说明原因。'])}`;
}
function pyLabRegression(resource,params){
  return `${pyLabHeader(resource,'带截距的普通最小二乘（OLS），手算系数、逐点残差、SSE 与 R²，并与 numpy.polyfit 对照。')}
${pyLabImport} numpy as np
${pyLabImport} pandas as pd
${pyLabImport} matplotlib.pyplot as plt

# ---- 第 0 步：数据（改这里，x 与 y 必须等长）----
x = ${pyLabList(params.x)}
y = ${pyLabList(params.y)}
assert len(x) == len(y) and len(x) >= 3, "x、y 需等长且至少 3 个点"
x, y = np.array(x, dtype=float), np.array(y, dtype=float)
assert np.ptp(x) > 0, "所有 x 相同，斜率无法估计"

# ---- 第 1 步：手算 OLS 系数 ----
# 斜率 b = Sxy / Sxx，截距 a = ȳ - b·x̄
mx, my = x.mean(), y.mean()
sxx = ((x - mx) ** 2).sum()
sxy = ((x - mx) * (y - my)).sum()
slope = sxy / sxx
intercept = my - slope * mx
print(f"x̄ = {mx:.4f}   ȳ = {my:.4f}   Sxx = {sxx:.4f}   Sxy = {sxy:.4f}")
print(f"斜率 b = Sxy / Sxx = {slope:.4f}")
print(f"截距 a = ȳ - b·x̄ = {intercept:.4f}")

# ---- 第 2 步：逐点拟合值与残差 ----
fitted = intercept + slope * x
residuals = y - fitted
table = pd.DataFrame({"x": x, "y": y, "拟合值": fitted, "残差": residuals, "残差²": residuals ** 2})
print("\\n【逐点残差】")
print(table.round(4).to_string(index=False, max_rows=24))

# ---- 第 3 步：拟合优度 ----
sse = (residuals ** 2).sum()
sst = ((y - my) ** 2).sum()
print(f"\\nSSE = {sse:.4f}   SST = {sst:.4f}")
print("R² = 1 - SSE / SST =", f"{1 - sse / sst:.4f}" if sst > 0 else "无定义（y 全部相同）")
print(f"残差之和 = {residuals.sum():.2e}  （带截距的 OLS 残差之和应约等于 0）")

# ---- 第 4 步：与库函数对照，确认手算无误 ----
b_np, a_np = np.polyfit(x, y, 1)
print(f"\\nnumpy.polyfit：斜率 {b_np:.4f}，截距 {a_np:.4f}  →  与手算差异 {abs(b_np - slope):.1e}")
print("R² 衡量的是线性拟合程度，不说明因果，也不代表样本外预测表现。")

# ---- 第 5 步：可视化 ----
fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10, 4))
order = np.argsort(x)
ax1.scatter(x, y, color="#235885", zorder=3, label="观测点")
ax1.plot(x[order], fitted[order], color="#c35420", label=f"y = {intercept:.2f} + {slope:.2f}x")
ax1.vlines(x, fitted, y, colors="#ae3155", linestyles=":", label="残差")
ax1.set_xlabel("x"); ax1.set_ylabel("y"); ax1.legend(fontsize=9); ax1.grid(alpha=.25)
ax2.scatter(fitted, residuals, color="#168375")
ax2.axhline(0, color="#333333", lw=.8)
ax2.set_xlabel("拟合值"); ax2.set_ylabel("残差"); ax2.set_title("残差图：应无明显规律"); ax2.grid(alpha=.25)
plt.tight_layout(); plt.show()
${pyLabExercises(resource,[
  '# 练习：把 y 中某一个值改成明显偏离的异常值，观察斜率、SSE 与 R² 的变化，体会 OLS 对异常值的敏感性。',
  '# 练习：把所有 x 改成同一个数再运行，理解为什么斜率无法估计。'])}`;
}
function pyLabSir(resource,params){
  const population=Number(pyLabInt(params.population,1000,2,10000000));
  return `${pyLabHeader(resource,'按比例的 SIR 方程，用步长 0.1 的四阶 Runge–Kutta 数值求解，报告峰值、阈值与守恒误差。')}
${pyLabImport} numpy as np
${pyLabImport} matplotlib.pyplot as plt

# ---- 第 0 步：参数（改这里）----
population = ${population}        # 总人数 N
initial_infected = ${pyLabInt(params.initial_infected,Math.min(40,population-1),1,population-1)}   # 初始传播者人数 I₀
beta = ${pyLabNum(params.beta,.35,.01,1.2)}             # 传播率 β
gamma = ${pyLabNum(params.gamma,.1,.01,1)}            # 恢复/退出率 γ
days = ${pyLabInt(params.days,60,1,365)}              # 模拟时长
dt = 0.1                 # RK4 步长

# ---- 第 1 步：方程与初值 ----
# dS/dt = -β S I,  dI/dt = β S I - γ I,  dR/dt = γ I  （S、I、R 为人口比例）
def f(state):
    s, i, r = state
    return np.array([-beta * s * i, beta * s * i - gamma * i, gamma * i])

state = np.array([1 - initial_infected / population, initial_infected / population, 0.0])
s0, i0 = state[0], state[1]
print(f"R₀ = β / γ = {beta / gamma:.3f}")
print(f"初期增长条件 β·S₀ > γ：{beta * s0:.4f} > {gamma:.4f} → {'I 会先上升' if beta * s0 > gamma else 'I 从一开始就下降'}")

# ---- 第 2 步：四阶 Runge–Kutta 逐步推进 ----
steps = round(days / dt)
rows = [(0.0, *state)]
for k in range(1, steps + 1):
    k1 = f(state)
    k2 = f(state + dt * k1 / 2)
    k3 = f(state + dt * k2 / 2)
    k4 = f(state + dt * k3)
    state = state + dt * (k1 + 2 * k2 + 2 * k3 + k4) / 6
    rows.append((k * dt, *state))
t, S, I, R = map(np.array, zip(*rows))

print("\\n【部分迭代记录】")
print(" 时间      S        I        R")
for idx in np.linspace(0, steps, 7).astype(int):
    print(f"{t[idx]:5.1f}  {S[idx]:.4f}  {I[idx]:.4f}  {R[idx]:.4f}")

# ---- 第 3 步：关键指标 ----
p = int(I.argmax())
print(f"\\n峰值时刻 t* = {t[p]:.1f}，峰值传播者比例 I_max = {I[p]:.4f}（约 {I[p] * population:.0f} 人）")
print(f"峰值时 S(t*) = {S[p]:.4f}，阈值 1/R₀ = {gamma / beta:.4f}（I 达峰时 S 应约等于 1/R₀）")
if p == 0 or p == steps:
    print("峰值出现在模拟边界：要么 I 一开始就下降，要么时长不够，请延长 days 再看。")
print(f"第 {days} 天累计触达比例 1 - S = {1 - S[-1]:.4f}（有限时长内的值，不一定是最终规模）")
print(f"守恒误差 max|S+I+R-1| = {np.abs(S + I + R - 1).max():.1e}")

# ---- 第 4 步：可视化 ----
fig, ax = plt.subplots(figsize=(8, 4.5))
ax.plot(t, S, color="#235885", label="S 易感者")
ax.plot(t, I, color="#ae3155", label="I 传播者")
ax.plot(t, R, color="#168375", label="R 退出者")
ax.axhline(gamma / beta, color="#999999", ls="--", lw=1, label="1/R₀ 阈值")
ax.axvline(t[p], color="#c35420", ls=":", lw=1)
ax.set_xlabel("时间"); ax.set_ylabel("人口比例"); ax.set_ylim(0, 1.02)
ax.set_title(f"SIR 数值解（β={beta}, γ={gamma}, R₀={beta / gamma:.2f}）")
ax.legend(fontsize=9); ax.grid(alpha=.25)
plt.tight_layout(); plt.show()
${pyLabExercises(resource,[
  '# 练习：把 beta 调到小于 gamma（R₀ < 1），观察 I 曲线是否还会起飞。',
  '# 练习：把 beta 乘以 1.5，比较峰值时刻与峰值高度的变化。',
  '# 练习：把 days 缩短到峰值之前，理解“时域末累计比例”为什么不等于最终规模。'])}`;
}
function pyLabText(resource,params){
  const dict=Object.assign({},params.dictionary||{},params.use_custom?params.custom_dictionary||{}:{});
  const clean=Object.fromEntries(Object.entries(dict).filter(([w,n])=>w&&finite(n)&&Number(n)>0).slice(0,500).map(([w,n])=>[w,Number(n)]));
  const words=list=>JSON.stringify((Array.isArray(list)?list:[]).filter(w=>typeof w==='string').slice(0,200));
  return `${pyLabHeader(resource,'小型频率词典构建候选 DAG，后向动态规划求最大对数概率路径，再做词频统计与词典情感贡献。')}
${pyLabImport} math
from collections import Counter

# ---- 第 0 步：输入（改这里）----
text = ${pyLabStr(String(params.text||'').slice(0,300))}
method = ${pyLabStr(['dag','full','search'].includes(params.method)?params.method:'dag')}   # "dag" 精确 | "full" 全模式 | "search" 搜索模式
dictionary = ${JSON.stringify(clean)}   # 词 → 频次（已合并自定义词典）
positive_words = ${words(params.positive_words)}
negative_words = ${words(params.negative_words)}
stopwords = ${words(params.stopwords)}

# ---- 第 1 步：构建候选 DAG ----
# 从每个位置 i 出发，向后查找所有在词典中的词；找不到时退回单字（频次记为 1）。
chars = list(text.strip())
assert 1 <= len(chars) <= 300, "请输入 1–300 个字符"
total = max(1, sum(dictionary.values()))
dag = []
for i in range(len(chars)):
    edges, word = [], ""
    for j in range(i, min(len(chars), i + 30)):
        word += chars[j]
        if word in dictionary:
            edges.append((i, j + 1, word, dictionary[word]))
    dag.append(edges or [(i, i + 1, chars[i], 1)])
print("【候选边】位置: 候选词(频次)")
for i, edges in enumerate(dag[:40]):
    print(f"  {i:2d} {chars[i] if chars[i].strip() else '␣'}: " + "  ".join(f"{w}({n})" for _, _, w, n in edges))

# ---- 第 2 步：后向动态规划 ----
# score[i] = 从位置 i 切到句末的最大 Σ log(频次 / 总频次)
score = [-math.inf] * len(chars) + [0.0]
route = [None] * len(chars)
for i in range(len(chars) - 1, -1, -1):
    for edge in dag[i]:
        cand = math.log(edge[3] / total) + score[edge[1]]
        if cand > score[i]:
            score[i], route[i] = cand, edge
path, i = [], 0
while i < len(chars):
    path.append(route[i]); i = route[i][1]
print(f"\\n【最优路径】总对数概率 = {score[0]:.3f}")
print(" / ".join(w if w.strip() else "␣" for _, _, w, _ in path))

# ---- 第 3 步：按模式得到词序列 ----
if method == "full":
    tokens = [w for edges in dag for _, _, w, _ in edges if w.strip()]
elif method == "search":
    tokens = []
    for _, _, w, _ in path:
        for size in (2, 3):
            if len(w) > size:
                tokens += [w[k:k + size] for k in range(len(w) - size + 1) if w[k:k + size] in dictionary]
        tokens.append(w)
    tokens = [w for w in tokens if w.strip()]
else:
    tokens = [w for _, _, w, _ in path if w.strip()]
print(f"\\n【{method} 模式切分】", " | ".join(tokens))
print("词典外的词：", [w for w in tokens if w not in dictionary] or "无")

# ---- 第 4 步：词频与情感贡献 ----
counts = Counter(w for w in tokens if w not in stopwords and any(c.isalnum() for c in w))
pos = sum(n for w, n in counts.items() if w in positive_words)
neg = sum(n for w, n in counts.items() if w in negative_words)
print("\\n 词语      次数  贡献")
for w, n in counts.most_common(15):
    contrib = n * ((w in positive_words) - (w in negative_words))
    print(f" {w:8s} {n:4d}  {contrib:+d}")
tone = (pos - neg) / (pos + neg) if pos + neg else 0
print(f"\\n正面词 {pos} 次，负面词 {neg} 次 → 净语调 (pos-neg)/(pos+neg) = {tone:+.3f}")
print("这是小词典规则演示，不是 jieba / HMM 或大模型的分词与情感判断。")
${pyLabExercises(resource,[
  '# 练习：往 dictionary 中加入一个新词（如专有名词）及其频次，观察最优路径如何改变。',
  '# 练习：把 method 依次改为 "full" 与 "search"，比较三种模式的切分结果。'])}`;
}
function pyLabNetwork(resource,params){
  return `${pyLabHeader(resource,'由节点与连边计算每个节点的度，并按度排序。')}
from collections import Counter

# ---- 第 0 步：网络结构（改这里）----
nodes = ${JSON.stringify((params.nodes||[]).map((n,i)=>String(typeof n==='object'?n.id??i:n)))}
edges = ${JSON.stringify(networkPairs(params.edges||[]))}

# ---- 第 1 步：逐边累加度数（无向图：一条边让两端各 +1）----
degree = Counter({node: 0 for node in nodes})
for a, b in edges:
    degree[a] += 1
    degree[b] += 1

# ---- 第 2 步：排序与解读 ----
print(f"节点 {len(nodes)} 个，边 {len(edges)} 条，度之和 = {sum(degree.values())}（应等于 2 × 边数）")
for node, d in degree.most_common():
    print(f"  {node:10s} 度 = {d}  " + "■" * d)
print("度只反映直接连接数量，不等于介数中心性或 PageRank。")

# ===== 动手练习 =====
# 练习 1：删除度最大的节点相关的边后重新运行，观察其余节点的度如何变化。`;
}
function experimentPython(resource){
  const params=configOf(resource),template=templateOf(resource);
  if(template==='network-degree-v1')return pyLabNetwork(resource,params);
  if(template==='regression-lab-v1')return pyLabRegression(resource,params);
  if(template==='sir-v1')return pyLabSir(resource,params);
  if(template==='text-analysis-lab-v1')return pyLabText(resource,params);
  if(template==='forecast-lab-v1')return pyLabForecast(resource,params,['naive','sma','ses'].includes(params.method)?params.method:'sma');
  return pyLabForecast(resource,{...params,horizon:params.horizon??1},/(^|[.-])ses(-v1)?$/.test(template)?'ses':'sma');
}
function experimentNotebook(resource,index){
  const template=templateOf(resource);
  const packages=template==='text-analysis-lab-v1'||template==='network-degree-v1'?[]:template==='sir-v1'?['numpy','matplotlib']:['numpy','pandas','matplotlib'];
  return renderNotebook({title:'Python 实验 · '+(resource.title||'参数探索'),code:experimentPython(resource),packages,description:'下方代码与上方交互实验使用同一组初始参数和同一算法，分步骤打印中间结果并绘图。修改“第 0 步”的参数后运行，与上方实验核对；末尾的练习给出可直接尝试的改动。'},`experiment-${index}`);
}

function chartSvg(series,labels,active,chartType){
  const chosen=active==='all'?series:series.filter((_,i)=>i===Number(active));
  const all=chosen.flatMap(item=>item.values),lo=Math.min(...all,...(chartType==='bar'?[0]:[])),hi=Math.max(...all,...(chartType==='bar'?[0]:[])),range=hi-lo||1,maxLen=Math.max(2,...series.map(item=>item.values.length));
  const colors=['#b13b56','#315d86','#bd5d22','#188071','#7655a8','#7d8b48'];
  const path=values=>values.map((value,i)=>`${30+i/(maxLen-1)*510},${175-(number(value)-lo)/range*140}`).join(' ');
  const grid=[0,1,2,3,4].map(i=>{const y=35+i*35;return `<path d="M30 ${y}H540" stroke="#e5e7dc"/><text x="24" y="${y+4}" text-anchor="end" fill="#8b968d" font-size="9">${(hi-(hi-lo)*i/4).toFixed(1)}</text>`;}).join('');
  const graphics=chosen.map((item,group)=>{const idx=series.indexOf(item),color=colors[idx%colors.length];
    if(chartType==='bar'){const slot=510/maxLen,w=slot*.7/Math.max(1,chosen.length),base=175-(0-lo)/range*140;return item.values.map((v,i)=>{const y=175-(v-lo)/range*140;return `<rect x="${30+i*slot+slot*.15+group*w}" y="${Math.min(y,base)}" width="${w}" height="${Math.abs(base-y)}" fill="${color}" opacity=".85"><title>${escape(item.name)} · ${escape(labels[i]||i+1)}: ${v}</title></rect>`;}).join('');}
    return `<polyline points="${path(item.values)}" fill="none" stroke="${color}" stroke-width="3" stroke-linejoin="round" stroke-linecap="round"/>${item.values.map((v,i)=>`<circle cx="${30+i/(maxLen-1)*510}" cy="${175-(number(v)-lo)/range*140}" r="3.5" fill="white" stroke="${color}" stroke-width="2"><title>${escape(item.name)} · ${escape(labels[i]||i+1)}: ${number(v)}</title></circle>`).join('')}`;
  }).join('');
  const legend=chosen.map(item=>`<span><i style="background:${colors[series.indexOf(item)%colors.length]}"></i>${escape(item.name)}</span>`).join('');
  return `<svg viewBox="0 0 560 220" role="img" aria-label="交互${chartType==='bar'?'柱状':'折线'}图"><rect width="560" height="220" fill="#fffdf8"/>${grid}${graphics}${labels.slice(0,maxLen).map((label,i)=>`<text x="${chartType==='bar'?30+(i+.5)*510/maxLen:30+i/(maxLen-1)*510}" y="199" text-anchor="middle" fill="#8b968d" font-size="9">${escape(label)}</text>`).join('')}</svg><div class="lesson-chart-legend">${legend}</div>`;
}

function sirSvg(beta,gamma,config={}){
  const population=Number(config.population)||1000,infected=Number(config.initial_infected)||40,days=Math.min(365,Math.max(1,Number(config.days)||60));
  let i=infected/population,s=1-i,r=0;const series={s:[],i:[],r:[]};
  for(let day=0;day<=days;day++){series.s.push(s);series.i.push(i);series.r.push(r);const spread=Math.min(s,beta*s*i),recovery=Math.min(i,gamma*i);s-=spread;i+=spread-recovery;r+=recovery;}
  const points=values=>values.map((v,x)=>`${30+x/days*510},${180-v*145}`).join(' ');
  return `<svg viewBox="0 0 560 220" role="img" aria-label="SIR 传播曲线"><rect width="560" height="220" fill="#fffdf8"/><path d="M30 35V180H540" stroke="#d9ddd4" fill="none"/><polyline points="${points(series.s)}" fill="none" stroke="#315d86" stroke-width="3"/><polyline points="${points(series.i)}" fill="none" stroke="#bd5d22" stroke-width="3"/><polyline points="${points(series.r)}" fill="none" stroke="#188071" stroke-width="3"/><text x="38" y="20" fill="#315d86" font-size="10">易感 S</text><text x="100" y="20" fill="#bd5d22" font-size="10">传播 I</text><text x="160" y="20" fill="#188071" font-size="10">恢复 R</text><text x="520" y="199" fill="#8b968d" font-size="9">天数</text></svg>`;
}

function assessmentFeedbackText(state,{echo=false}={}){
  const verdict=state.isCorrect?'回答正确。':'再思考一下。';
  const attempts=Number.isInteger(state.attemptCount)&&state.attemptCount>0?`（已作答 ${state.attemptCount} 次）`:'';
  const explanation=typeof state.explanation==='string'&&state.explanation.trim()?` 解析：${state.explanation}`:'';
  return `${echo?'上次作答：':''}${verdict}${attempts}${explanation}`;
}

function newAssessmentEventId(){
  if(typeof crypto!=='undefined'&&typeof crypto.randomUUID==='function')return crypto.randomUUID();
  return `assessment-${Date.now().toString(36)}-${Math.random().toString(36).slice(2,12)}`;
}

function renderResource(resource,index,assessmentOptions){
  const title=escape(resource.title||resource.name||'探索与练习'),template=templateOf(resource),config=configOf(resource);
  const computed=renderComputedLab(resource,index);if(computed)return resource.template_id?.startsWith('network-')?computed:computed+'<details class="lesson-code-details"><summary>查看 Python 实现与运行代码</summary>'+experimentNotebook(resource,index)+'</details>';
  if(resource.type==='quiz'||resource.type==='assessment'){
    const questions=resource.questions||config.questions||[];
    if(!assessmentOptions)return `<section class="lesson-resource lesson-quiz"><div class="lesson-kicker">CHECK YOUR UNDERSTANDING</div><h3>${title}</h3>${questions.length?questions.map((question,qi)=>{const options=question.options||question.choices||[];return `<fieldset><legend>${qi+1}. ${escape(question.question||question.prompt||question.stem||'')}</legend>${options.map((option,oi)=>`<label><input type="radio" name="lesson-q-${index}-${qi}" value="${oi}">${escape(typeof option==='string'?option:option.text||option.label||'')}</label>`).join('')}<button class="btn small" type="button" data-lesson-answer="${index}:${qi}">查看反馈</button><p class="lesson-feedback" aria-live="polite"></p></fieldset>`;}).join(''):'<p>测验题目等待教师补充。</p>'}</section>`;
    const echoes=assessmentOptions.initialAssessments||{};
    return `<section class="lesson-resource lesson-quiz"><div class="lesson-kicker">CHECK YOUR UNDERSTANDING</div><h3>${title}</h3>${questions.length?questions.map((question,qi)=>{
      const options=question.options||question.choices||[],graded=question.server_graded===true&&typeof question.assessment_question_id==='string'&&question.assessment_question_id.length>0;
      const echo=graded&&echoes[question.assessment_question_id]&&typeof echoes[question.assessment_question_id]==='object'?echoes[question.assessment_question_id]:null;
      const selected=echo&&Number.isInteger(echo.selectedIndex)?echo.selectedIndex:-1;
      const radios=options.map((option,oi)=>`<label><input type="radio" name="lesson-q-${index}-${qi}" value="${oi}"${oi===selected?' checked':''}>${escape(typeof option==='string'?option:option.text||option.label||'')}</label>`).join('');
      if(!graded)return `<fieldset data-lesson-assessment-state="unavailable"><legend>${qi+1}. ${escape(question.question||question.prompt||question.stem||'')}</legend>${radios}<button class="btn small" type="button" data-lesson-answer="${index}:${qi}" disabled>暂不支持自动判分</button><p class="lesson-feedback" aria-live="polite">本题暂不支持自动判分。</p></fieldset>`;
      return `<fieldset data-lesson-assessment="${escape(question.assessment_question_id)}" data-lesson-assessment-state="${echo?(echo.isCorrect===true?'correct':'incorrect'):'ready'}"><legend>${qi+1}. ${escape(question.question||question.prompt||question.stem||'')}</legend>${radios}<button class="btn small" type="button" data-lesson-answer="${index}:${qi}">提交作答</button><p class="lesson-feedback" aria-live="polite">${echo?escape(assessmentFeedbackText(echo,{echo:true})):''}</p></fieldset>`;
    }).join(''):'<p>测验题目等待教师补充。</p>'}</section>`;
  }
  if(resource.type==='interactive_content'||resource.type==='interactive'||resource.type==='visualization'){
    if(!template)return '';
    if(template==='chart-v1')return renderChartResource(resource,index);
    if(template.includes('sir')||template.includes('epidemic'))return renderSirResource(resource,index);
    if(template.includes('network')||template.includes('graph'))return renderNetworkResource(resource,index);
    return renderChartResource(resource,index);
  }
  if(resource.type==='experiment'){
    if(template.includes('network')||template.includes('graph'))return renderNetworkResource(resource,index)+experimentNotebook(resource,index);
    if(template.includes('sir')||template.includes('epidemic'))return renderSirResource(resource,index);
    const supported=['sma-v1','ses-v1','timeseries.sma','timeseries.ses','time-series.sma','time-series.ses'];
    if(!supported.includes(template)){
      if(config.code||config.source)return renderNotebook({title:resource.title||'代码实验',description:resource.description,code:config.code||config.source,language:config.language||'python',packages:config.packages||[]},`resource-${index}`);
      return `<section class="lesson-resource lesson-interactive"><div class="lesson-kicker">EXPERIMENT</div><h3>${title}</h3><p>此实验模板尚未安装，请教师在编辑器选择一个受支持的交互模板。</p></section>`;
    }
    const raw=config.values||config.data||config.series||[],values=Array.isArray(raw)?raw.map(x=>number(typeof x==='object'?x.value:x)):[];
    if(values.length<2)return `<section class="lesson-resource"><h3>${title}</h3><p>实验缺少有效数据，请教师补充。</p></section>`;
    const ses=template.endsWith('.ses')||template==='ses-v1',value=ses?Math.max(.01,Math.min(.99,number(config.alpha)||.3)):Math.max(1,Math.min(values.length,number(config.window)||3));
    return `<section class="lesson-resource lesson-experiment" data-experiment="${index}"><div class="lesson-kicker">EXPLORE THE PARAMETERS</div><div class="lesson-resource-heading"><h3>${title}</h3><span class="lesson-demo-badge">可调参数</span></div><p>${lines(resource.description||'调整参数，观察预测值如何变化。')}</p><label>${ses?'平滑系数 α':'移动窗口'}<output>${value}</output><input type="range" data-lesson-parameter="${index}" min="${ses?.01:1}" max="${ses?.99:values.length}" step="${ses?.01:1}" value="${value}"></label><div class="lesson-chart" data-experiment-chart></div><p class="lesson-result" aria-live="polite"></p><small>根据当前数据即时计算的教学演示。</small></section>`+experimentNotebook(resource,index);
  }
  if(resource.type==='pylab'||resource.type==='code'||resource.type==='notebook')return renderNotebook({title:resource.title||'代码实验',description:resource.description,code:config.code||config.source||resource.content||'',language:config.language||resource.language||'python',packages:config.packages||[],runnable:resource.runnable!==false},`resource-${index}`);
  return `<section class="lesson-resource"><div class="lesson-kicker">EXPLORE</div><h3>${title}</h3><p>${lines(text(resource.content||resource.description||''))}</p></section>`;
}

function sourceCodeGroup(blocks,index){
  let block=blocks[index],value=structured(block.content),last=index;
  if(value?.code_role==='source'&&value.language==='python'&&value.code_group){
    const parts=[value.text];
    while(last+1<blocks.length){const next=structured(blocks[last+1].content);if(next?.code_group!==value.code_group||next.code_role!=='source'||next.language!=='python')break;parts.push(next.text);last++;}
    block={...block,content:{...value,text:parts.join('\n')}};
  }
  return {block,last};
}

function narrationEntry(narration,index){
  const total=(narration.scenes||[]).reduce((sum,scene)=>sum+(scene.sentences||[]).reduce((sentence,item)=>sentence+(Number(item.duration_ms)||0),0),0);
  return `<button type="button" class="lesson-narration-entry" data-narration-open="${index}">▷ 听讲解 · ${formatClock(total)}</button>`;
}

export function renderLessonPreview({chapterTitle,courseTitle,blocks=[],prerequisiteBlocks=[],resources=[],learningObjectives=[],sourceDocumentId,mediaBase='',mediaQuery='',published=false,reviewRequired=false,narrations=[],narrationAudioBase='',narrationAudioQuery='',allowAssessmentSubmit=false,initialAssessments}){
  const assessmentRenderOptions=allowAssessmentSubmit===true?{initialAssessments:initialAssessments&&typeof initialAssessments==='object'?initialAssessments:{}}:null;
  const headings=blocks.map((block,index)=>({block,index})).filter(x=>(x.block.block_type||x.block.type)==='heading');
  const visible=resources.map((resource,index)=>({resource,index})).filter(({resource})=>resource.type!=='interactive_content'||templateOf(resource));
  const attached=new Map(),badges=new Map(),quizGroups=new Map();let currentHeading=null;
  const ownerByBlock=new Map();blocks.forEach((block,index)=>{if((block.block_type||block.type)==='heading')currentHeading=index;ownerByBlock.set(block.block_id||block.id,{index,heading:currentHeading});});
  for(const entry of visible){
    const owner=ownerByBlock.get(entry.resource.source_block_id);
    if(entry.resource.type==='quiz'||entry.resource.type==='assessment'){
      const heading=owner?.heading??null;
      if(!quizGroups.has(heading))quizGroups.set(heading,[]);
      quizGroups.get(heading).push(entry);
      continue;
    }
    let at=owner?.index??blocks.length-1;
    if((blocks[at]?.block_type||blocks[at]?.type)==='heading'&&at+1<blocks.length&&(blocks[at+1].block_type||blocks[at+1].type)!=='heading')at++;
    if(!attached.has(at))attached.set(at,[]);attached.get(at).push(entry);
    if(owner?.heading!=null){if(!badges.has(owner.heading))badges.set(owner.heading,new Set());badges.get(owner.heading).add('交互');}
  }
  const narrationBySection=new Map();
  const narrationPanels=[];
  (Array.isArray(narrations)?narrations:[]).forEach((narration,index)=>{
    narrationBySection.set(narration.section_block_id,index);
    const firstScene=(narration.scenes||[])[0]||{};
    const quiz=(narration.scenes||[]).find(scene=>scene.pause)||null;
    narrationPanels.push({index,narration,assets:new Set((narration.scenes||[]).flatMap(scene=>(scene.elements||[]).filter(element=>element.kind==='image'&&element.asset_path).map(element=>element.asset_path))),quiz:quiz?quiz.id:firstScene.id});
  });
  const resourceHtml=entries=>(entries||[]).map(({resource,index})=>`<div id="lesson-resource-${index}" class="lesson-resource-anchor">${renderResource(resource,index,assessmentRenderOptions)}</div>`).join('');
  const prerequisites=(Array.isArray(prerequisiteBlocks)?prerequisiteBlocks:[]).filter(block=>{const value=structured(block.content);return value?.code_role==='source'&&value.language==='python';});
  const prerequisiteCells=[];
  for(let index=0;index<prerequisites.length;index++){
    const {block,last}=sourceCodeGroup(prerequisites,index),sourceIds=prerequisites.slice(index,last+1).map(item=>item.block_id||item.id).filter(Boolean);
    prerequisiteCells.push(`<div data-source-block-ids="${escape(JSON.stringify(sourceIds))}">${renderBlock(block,`prerequisite-${index}`,sourceDocumentId,mediaBase,mediaQuery)}</div>`);
    index=last;
  }
  const prerequisiteHtml=prerequisiteCells.length?`<details class="lesson-prerequisites lesson-source-result"><summary>实验前置代码（来自前文，请先运行）</summary><p class="lesson-paragraph">这些代码来自所选小节之前的教材。请按顺序运行以准备共享变量；展开不会自动执行。</p>${prerequisiteCells.join('')}</details>`:'';
  const rendered=[];
  for(let index=0;index<blocks.length;index++){
    const {block,last}=sourceCodeGroup(blocks,index);
    const slot=narrationBySection.get(block.block_id);
    let markup=renderBlock(block,index,sourceDocumentId,mediaBase,mediaQuery);
    if(slot!==undefined){
      markup+=`<div class="lesson-narration-entry-row">${narrationEntry(narrationPanels[slot].narration,slot)}</div>`;
      if(block.heading_level!=null){if(!badges.has(index))badges.set(index,new Set());badges.get(index).add('讲解');}
    }
    rendered.push(markup);
    for(let n=index;n<=last;n++)rendered.push(resourceHtml(attached.get(n)));
    index=last;
  }
  const exercises=[...quizGroups].sort(([a],[b])=>(a??Infinity)-(b??Infinity)).map(([heading,entries])=>({
    id:'lesson-exercises-'+(heading??'unassigned'),
    title:heading==null?'未标注小节的习题':headingText(blocks[heading].content),entries,
  }));
  const exerciseCount=exercises.reduce((total,group)=>total+group.entries.length,0);
  const exerciseHtml=exercises.length?`<section id="lesson-exercises" class="lesson-exercises" aria-labelledby="lesson-exercises-title"><h2 id="lesson-exercises-title">章末习题</h2><p class="lesson-paragraph">完成正文与实验后，按小节顺序练习与复习。</p>${exercises.map(group=>`<section id="${group.id}" class="lesson-exercise-group" aria-labelledby="${group.id}-title"><h3 id="${group.id}-title">${escape(group.title)}</h3>${resourceHtml(group.entries)}</section>`).join('')}</section>`:'';
  const body=prerequisiteHtml+rendered.join('')+(!blocks.length?resourceHtml(visible.filter(({resource})=>resource.type!=='quiz'&&resource.type!=='assessment')):'')+exerciseHtml;
  const demos=visible.filter(({resource})=>resource.type==='experiment'||resource.type==='interactive_content');
  const demoLinks=entries=>entries.map(({resource,index})=>`<button type="button" data-lesson-jump="lesson-resource-${index}">${escape(resource.title||'交互演示')} ↗</button>`).join('');
  const quickLinks=demos.length?`<div class="lesson-quick-links" role="group" aria-label="交互演示快捷入口">${demoLinks(demos.slice(0,6))}</div>${demos.length>6?`<details class="lesson-more-demos"><summary>展开其余 ${demos.length-6} 个交互演示</summary><div class="lesson-quick-links" role="group" aria-label="其余交互演示入口">${demoLinks(demos.slice(6))}</div></details>`:''}`:'';
  const exerciseNav=exercises.length?`<a href="#lesson-exercises" data-lesson-nav="exercises" data-level="2">章末习题<span class="lesson-nav-badge">${exerciseCount} 组</span></a>${exercises.map(group=>`<a href="#${group.id}" data-lesson-nav="${group.id}" data-level="3">${escape(group.title)}</a>`).join('')}`:'';
  const exerciseLinks=exercises.length?`<details class="lesson-more-demos lesson-more-exercises"><summary>章末习题 · ${exercises.length} 个小节题组</summary><div class="lesson-quick-links" role="group" aria-label="章末习题快捷入口">${exercises.map(group=>`<button type="button" data-lesson-jump="${group.id}">${escape(group.title)} · 习题 ↗</button>`).join('')}</div></details>`:'';
  const narrationData=jsonText(narrationPanels.map(record=>({index:record.index,id:record.narration.section_block_id,section_title:record.narration.section_title,scenes:record.narration.scenes})));
  return `<div class="lesson-preview" data-lesson-preview data-narration-base="${escape(narrationAudioBase)}" data-narration-query="${escape(narrationAudioQuery)}" data-media-base="${escape(mediaBase||`/api/v1/source-documents/${encodeURIComponent(sourceDocumentId||'')}/media/`)}" data-media-query="${escape(mediaQuery)}"><script type="application/json" data-narration-data>${narrationData}</script><button type="button" class="lesson-nav-toggle" aria-expanded="true" aria-label="收起目录" title="收起目录">‹</button><nav class="lesson-nav" aria-label="课程目录"><div class="lesson-sidebar-head"><div class="lesson-brand">贝叶斯<span>INTERACTIVE TEXTBOOK</span></div><p>${escape(chapterTitle||'互动教材')}</p></div><div class="lesson-nav-scroll">${headings.map(({block,index},i)=>`<a href="#lesson-block-${index}" data-lesson-nav="${index}" data-level="${Math.min(4,block.heading_level||1)}" class="${i===0?'is-active':''}">${escape(headingText(block.content))}${[...(badges.get(index)||[])].map(b=>`<span class="lesson-nav-badge">${b}</span>`).join('')}</a>`).join('')}${exerciseNav}</div></nav><main class="lesson-main-scroll" data-lesson-content>${published&&reviewRequired?'<aside class="lesson-review-note">教师已发布待复核内容；请结合教材核对公式与实验结果。</aside>':''}<header><div class="lesson-kicker">${escape(courseTitle||'互动教材')}</div><h1>${escape(chapterTitle||'探索知识，发现规律')}</h1><p>阅读 · 实验 · 思考</p><div class="lesson-stats"><span><strong>${headings.length}</strong>章节节点</span><span><strong>${demos.length}</strong>交互演示</span><span><strong>${exerciseCount}</strong>章末习题</span></div>${quickLinks}${exerciseLinks}</header><div class="lesson-narration-layer" data-narration-layer hidden><div class="lesson-narration-layer-inner" data-narration-layer-inner></div></div>${learningObjectives.length?`<section class="lesson-goals"><h2>本章学习目标</h2><ul>${learningObjectives.map(goal=>`<li>${escape(goal)}</li>`).join('')}</ul></section>`:''}<article>${body}</article><footer>${published?'教师已发布 · 互动教材':'教师预览 · 当前草稿尚未发布'}</footer></main></div>`;
}
const previewCleanups=new WeakMap();

export function mountLessonPreview(root,resources=[],options={}){
  const assessmentMode=options.allowAssessmentSubmit===true;
  const initialAssessments=assessmentMode&&options.initialAssessments&&typeof options.initialAssessments==='object'?options.initialAssessments:{};
  const assessmentEvents=new Map();
  const mathTags=new Set(['math','mrow','mi','mn','mo','mtext','mspace','ms','msqrt','mroot','mfrac','msup','msub','msubsup','mover','munder','munderover','mtable','mtr','mtd','mfenced','menclose','mstyle','mpadded','mphantom','mmultiscripts','mprescripts','none','semantics']),mathAttrs=new Set(['display','mathvariant','stretchy','fence','separator','form','lspace','rspace','accent','accentunder','rowspacing','columnspacing','rowalign','columnalign','notation','open','close','separators','displaystyle','scriptlevel','linethickness','width','height','depth']);
  function safeMath(node){if(node.nodeType===3)return document.createTextNode(node.textContent);if(node.nodeType!==1||!mathTags.has(node.localName)||node.namespaceURI!=='http://www.w3.org/1998/Math/MathML')return null;const next=document.createElementNS('http://www.w3.org/1998/Math/MathML',node.localName);for(const attr of node.attributes)if(mathAttrs.has(attr.name)&&!/url\(|[<>]/i.test(attr.value))next.setAttribute(attr.name,attr.value);for(const child of node.childNodes){const clean=safeMath(child);if(clean)next.append(clean);}return next;}
  root.querySelectorAll('[data-mathml]').forEach(target=>{try{const xml=new DOMParser().parseFromString(target.dataset.mathml,'application/xml');if(xml.querySelector('parsererror'))return;const clean=safeMath(xml.documentElement);if(clean)target.replaceChildren(clean);}catch{target.textContent=target.dataset.mathFallback||'公式待复核';}});
  // 教师填过 LaTeX 的公式优先用 KaTeX 渲染；没填则沿用上面的 MathML 路径。
  root.querySelectorAll('[data-latex]').forEach(target=>{try{if(typeof window!=='undefined'&&window.katex)window.katex.render(target.dataset.latex||'',target,{throwOnError:false,displayMode:false,output:'html'});else target.textContent=target.dataset.latex||'';}catch{target.textContent=target.dataset.latex||'';}});
  root.querySelectorAll('.lesson-figure img').forEach(img=>img.addEventListener('error',()=>{const note=document.createElement('div');note.textContent='原教材图片暂未加载，请教师核对。';img.replaceWith(note);}));
  previewCleanups.get(root)?.();
  const preview=root.matches?.('[data-lesson-preview]')?root:root.querySelector('[data-lesson-preview]');
  const main=preview?.querySelector('.lesson-main-scroll'),nav=preview?.querySelector('.lesson-nav'),navScroll=preview?.querySelector('.lesson-nav-scroll');
  const links=[...root.querySelectorAll('[data-lesson-nav]')],headings=links.map(link=>root.querySelector(link.getAttribute('href')));
  const controller=new AbortController(),{signal}=controller;let active=-1,frame=0;
  const activate=index=>{if(index===active||index<0)return;active=index;links.forEach((link,i)=>{link.classList.toggle('is-active',i===index);if(i===index)link.setAttribute('aria-current','location');else link.removeAttribute('aria-current');});
    const link=links[index];if(navScroll&&link){const r=link.getBoundingClientRect(),n=navScroll.getBoundingClientRect();if(r.top<n.top)navScroll.scrollTop+=r.top-n.top-12;else if(r.bottom>n.bottom)navScroll.scrollTop+=r.bottom-n.bottom+12;}};
  const track=()=>{frame=0;if(!main)return;const top=main.getBoundingClientRect().top+80;let index=0;for(let i=0;i<headings.length;i++){if(headings[i].getBoundingClientRect().top<=top)index=i;else break;}activate(index);};
  const queueTrack=()=>{if(!frame)frame=requestAnimationFrame(track);};
  const toggle=preview?.querySelector('.lesson-nav-toggle');
  const collapse=value=>{preview.classList.toggle('nav-collapsed',value);nav.inert=value;toggle.setAttribute('aria-expanded',String(!value));toggle.setAttribute('aria-label',value?'展开目录':'收起目录');toggle.title=value?'展开目录':'收起目录';toggle.textContent=value?'›':'‹';};
  toggle?.addEventListener('click',()=>collapse(!preview.classList.contains('nav-collapsed')),{signal});
  if(preview&&window.matchMedia('(max-width:850px)').matches)collapse(true);
  const jump=id=>{const target=root.querySelector('#'+id);if(target&&main){main.scrollTo({top:main.scrollTop+target.getBoundingClientRect().top-main.getBoundingClientRect().top-22,behavior:'auto'});queueTrack();}};
  links.forEach(link=>link.addEventListener('click',event=>{event.preventDefault();if(window.matchMedia('(max-width:850px)').matches)collapse(true);jump(link.getAttribute('href').slice(1));},{signal}));
  root.querySelectorAll('[data-lesson-jump]').forEach(button=>button.addEventListener('click',()=>jump(button.dataset.lessonJump),{signal}));
  main?.addEventListener('scroll',queueTrack,{passive:true,signal});
  window.addEventListener('resize',queueTrack,{passive:true,signal});track();
  if(assessmentMode)root.querySelectorAll('[data-lesson-answer]').forEach(button=>button.addEventListener('click',async()=>{
    const [ri,qi]=button.dataset.lessonAnswer.split(':').map(Number),resource=resources[ri],question=(resource?.questions||resource?.config?.questions||[])[qi],fieldset=button.closest('fieldset'),chosen=fieldset?.querySelector('input:checked'),output=fieldset?.querySelector('.lesson-feedback');
    if(!fieldset||!output)return;
    if(!question||question.server_graded!==true||typeof question.assessment_question_id!=='string'||!question.assessment_question_id){output.textContent='本题暂不支持自动判分。';return;}
    if(!chosen){output.textContent='先选择一个答案，再提交作答。';return;}
    if(button.dataset.assessmentPending==='1')return;
    const selectedIndex=Number(chosen.value),questionId=question.assessment_question_id;
    if(!Number.isInteger(selectedIndex)||selectedIndex<0){output.textContent='所选选项无效，请重新选择。';return;}
    if(typeof options.onAssessmentSubmit!=='function'){output.textContent='当前暂时无法提交作答，请刷新页面后重试。';return;}
    const attemptKey=`${questionId}|${selectedIndex}`;
    let clientEventId=assessmentEvents.get(attemptKey);
    if(!clientEventId){clientEventId=newAssessmentEventId();assessmentEvents.set(attemptKey,clientEventId);}
    const label=button.textContent;
    button.dataset.assessmentPending='1';button.disabled=true;button.textContent='正在提交…';fieldset.dataset.lessonAssessmentState='pending';output.textContent='正在提交作答…';
    try{
      const result=await options.onAssessmentSubmit({questionId,sectionId:typeof question.assessment_section_id==='string'?question.assessment_section_id:'',selectedIndex,clientEventId});
      assessmentEvents.delete(attemptKey);
      if(!result||typeof result.isCorrect!=='boolean')throw new Error('作答结果格式异常，请稍后重试。');
      const state={selectedIndex:Number.isInteger(result.selectedIndex)?result.selectedIndex:selectedIndex,isCorrect:result.isCorrect,explanation:typeof result.explanation==='string'?result.explanation:'',attemptCount:Number.isInteger(result.attemptNo)&&result.attemptNo>0?result.attemptNo:1};
      output.textContent=assessmentFeedbackText(state);fieldset.dataset.lessonAssessmentState=state.isCorrect?'correct':'incorrect';
    }catch(error){
      output.textContent='提交失败：'+(error instanceof Error&&error.message?error.message:'请稍后重试。');fieldset.dataset.lessonAssessmentState='failed';
    }finally{
      delete button.dataset.assessmentPending;button.disabled=false;button.textContent=label;
    }
  },{signal}));
  root.querySelectorAll('[data-lesson-answer]').forEach(button=>button.addEventListener('click',()=>{if(assessmentMode)return;const [ri,qi]=button.dataset.lessonAnswer.split(':').map(Number),resource=resources[ri],question=(resource?.questions||resource?.config?.questions||[])[qi],fieldset=button.closest('fieldset'),chosen=fieldset.querySelector('input:checked'),output=fieldset.querySelector('.lesson-feedback');if(!chosen){output.textContent='先选择一个答案，再查看反馈。';return;}let correct=question?.correct_index??question?.answer_index??question?.answer;if(typeof correct==='string'){const options=question.options||question.choices||[];const same=options.findIndex(option=>(typeof option==='string'?option:option.text||option.label)===correct);correct=same>=0?same:/^[A-Z]$/.test(correct)?correct.charCodeAt(0)-65:/^\d+$/.test(correct)?Number(correct):undefined;}output.textContent=(Number.isInteger(correct)?(Number(chosen.value)===correct?'回答正确。':'再思考一下。'):'参考解析：')+' '+(question?.explanation||question?.analysis||'本题需要教师补充答案解析。');}));
  const updateExperiment=input=>{const resource=resources[Number(input.dataset.lessonParameter)],config=configOf(resource),values=(config.values||config.data||config.series||[]).map(x=>number(typeof x==='object'?x.value:x)),parameter=Number(input.value),ses=templateOf(resource).endsWith('.ses')||templateOf(resource)==='ses-v1',predicted=[];if(ses){let current=values[0];for(const value of values){predicted.push(current);current=parameter*value+(1-parameter)*current;}predicted.push(current);}else for(let i=0;i<=values.length;i++)predicted.push(i<parameter?null:values.slice(i-parameter,i).reduce((sum,x)=>sum+x,0)/parameter);const box=input.closest('.lesson-experiment'),all=[...values,...predicted.filter(x=>x!==null)],lo=Math.min(...all),hi=Math.max(...all),range=hi-lo||1,points=items=>items.map((y,x)=>y===null?'':`${15+x/values.length*530},${160-(y-lo)/range*140}`).filter(Boolean).join(' ');box.querySelector('output').textContent=String(parameter);box.querySelector('[data-experiment-chart]').innerHTML=`<svg viewBox="0 0 560 185" role="img" aria-label="实际值和预测值折线图"><path d="M15 10V165H550" fill="none" stroke="#d7d9d7"/><polyline points="${points(values)}" fill="none" stroke="#213859" stroke-width="2.5"/><polyline points="${points(predicted)}" fill="none" stroke="#bd8846" stroke-width="2.5"/></svg><small>深蓝：实际值 · 赭石：预测值</small>`;box.querySelector('.lesson-result').textContent='下一期预测值：'+predicted.at(-1).toFixed(3);};
  root.querySelectorAll('[data-lesson-parameter]').forEach(input=>{input.addEventListener('input',()=>updateExperiment(input));updateExperiment(input);});
  root.querySelectorAll('[data-interactive-template="chart"]').forEach(section=>{let payload;try{payload=JSON.parse(section.querySelector('[data-chart-payload]').textContent);}catch{payload={series:[],labels:[]};}const output=section.querySelector('[data-chart-output]'),draw=active=>{output.innerHTML=chartSvg(payload.series||[],payload.labels||[],active,payload.chartType);section.querySelectorAll('[data-chart-series]').forEach(button=>button.classList.toggle('active',button.dataset.chartSeries===String(active)));};section.querySelectorAll('[data-chart-series]').forEach(button=>button.addEventListener('click',()=>draw(button.dataset.chartSeries)));draw(0);});
  root.querySelectorAll('[data-interactive-template="sir"]').forEach(section=>{const betaInput=section.querySelector('[data-sir-param="beta"]'),gammaInput=section.querySelector('[data-sir-param="gamma"]'),draw=()=>{const beta=number(betaInput.value),gamma=number(gammaInput.value);section.querySelector('[data-sir-param="beta"]')?.previousElementSibling&&(section.querySelector('[data-sir-param="beta"]').previousElementSibling.textContent=String(Number(beta.toPrecision(4))));section.querySelector('[data-sir-param="gamma"]')?.previousElementSibling&&(section.querySelector('[data-sir-param="gamma"]').previousElementSibling.textContent=String(Number(gamma.toPrecision(4))));section.querySelector('[data-sir-output]').innerHTML=sirSvg(beta,gamma,JSON.parse(section.dataset.sirConfig||'{}'));section.querySelector('[data-sir-result]').textContent=`调整参数后可观察传播峰值变化。`;};section.querySelectorAll('[data-sir-param]').forEach(input=>input.addEventListener('input',draw));section.querySelectorAll('[data-sir-preset]').forEach(button=>button.addEventListener('click',()=>{if(button.dataset.sirPreset==='media')betaInput.value=Math.min(1.2,number(betaInput.value)+.15);else betaInput.value=Math.max(.01,number(betaInput.value)-.15);draw();}));draw();});
  root.querySelectorAll('[data-interactive-template="network"]').forEach(section=>{let payload;try{payload=JSON.parse(section.querySelector('[data-network-payload]').textContent);}catch{payload={links:[]};}const select=id=>{const connected=new Set([String(id)]);(payload.links||[]).forEach(([s,t])=>{if(String(s)===String(id))connected.add(String(t));if(String(t)===String(id))connected.add(String(s));});section.querySelectorAll('[data-network-node]').forEach(node=>{const on=connected.has(String(node.dataset.networkNode));node.classList.toggle('selected',on);node.querySelector('circle')?.setAttribute('fill',String(node.dataset.networkNode)===String(id)?'#bd5d22':on?'#527e77':'#9aabb0');});section.querySelector('.lesson-network-status').textContent=`已选择节点“${section.querySelector(`[data-network-node="${CSS.escape(String(id))}"]`)?.getAttribute('aria-label')||id}”，它与 ${Math.max(0,connected.size-1)} 个节点直接相连。`;};section.querySelectorAll('[data-network-node]').forEach(node=>{node.addEventListener('click',()=>select(node.dataset.networkNode));node.addEventListener('keydown',event=>{if(event.key==='Enter'||event.key===' '){event.preventDefault();select(node.dataset.networkNode);}});});});
  // Narration: one player at a time in an in-lesson layer. Closing it returns to
  // the reading position and releases audio so it never plays in the background.
  let narrationList=[];
  try{narrationList=JSON.parse(preview?.querySelector('[data-narration-data]')?.textContent||'[]');}catch{}
  const layer=preview?.querySelector('[data-narration-layer]'),layerInner=preview?.querySelector('[data-narration-layer-inner]');
  const audioBase=preview?.dataset.narrationBase||'',audioQuery=preview?.dataset.narrationQuery||'',imageBase=preview?.dataset.mediaBase||'';
  let narrationCleanup=()=>{},returnTop=0;
  const closeNarration=()=>{narrationCleanup();narrationCleanup=()=>{};if(layer){layer.hidden=true;layerInner.innerHTML='';}if(main)main.scrollTop=returnTop;};
  const openNarration=index=>{
    const narration=narrationList.find(item=>item.index===index);
    if(!narration||!layer)return;
    narrationCleanup();
    returnTop=main?.scrollTop||0;
    layerInner.innerHTML=`<div class="lesson-narration-bar"><strong>智慧讲解</strong><button type="button" class="btn small" data-narration-close>关闭讲解</button></div>${renderNarrationPlayer({narration,audioBase})}`;
    layer.hidden=false;
    narrationCleanup=mountNarrationPlayer(layerInner,{scenes:narration.scenes,audioBase,audioQuery,mediaBase:imageBase,mediaQuery:preview?.dataset.mediaQuery||''});
    layerInner.querySelector('[data-narration-close]')?.addEventListener('click',closeNarration);
    layer.scrollIntoView({block:'start'});
  };
  root.querySelectorAll('[data-narration-open]').forEach(button=>button.addEventListener('click',()=>openNarration(Number(button.dataset.narrationOpen)),{signal}));
  layer?.addEventListener('keydown',event=>{if(event.key==='Escape')closeNarration();},{signal});
  const cleanupPython=mountPythonNotebooks(root);
  const cleanupLabs=mountComputedLabs(root);
  const applyAssessmentState=state=>{
    if(!assessmentMode||!state||typeof state!=='object')return;
    root.querySelectorAll('[data-lesson-assessment]').forEach(fieldset=>{
      const entry=state[fieldset.dataset.lessonAssessment];
      if(!entry||typeof entry!=='object')return;
      const radios=[...fieldset.querySelectorAll('input[type="radio"]')];
      if(!Number.isInteger(entry.selectedIndex)||!radios[entry.selectedIndex])return;
      radios.forEach((radio,i)=>{radio.checked=i===entry.selectedIndex;});
      const output=fieldset.querySelector('.lesson-feedback');
      if(output)output.textContent=assessmentFeedbackText({isCorrect:entry.isCorrect===true,explanation:typeof entry.explanation==='string'?entry.explanation:'',attemptCount:Number.isInteger(entry.attemptCount)?entry.attemptCount:1},{echo:true});
      fieldset.dataset.lessonAssessmentState=entry.isCorrect===true?'correct':'incorrect';
    });
  };
  applyAssessmentState(initialAssessments);
  const cleanup=()=>{controller.abort();cancelAnimationFrame(frame);narrationCleanup();cleanupPython();cleanupLabs();previewCleanups.delete(root);assessmentEvents.clear();};
  previewCleanups.set(root,cleanup);
  cleanup.applyAssessmentState=applyAssessmentState;
  return cleanup;
}
