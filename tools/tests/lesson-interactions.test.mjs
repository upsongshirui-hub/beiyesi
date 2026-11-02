import assert from 'node:assert/strict';
import test from 'node:test';
import {existsSync} from 'node:fs';
import {spawnSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';
import {computeForecastLab,computeRegressionLab,computeTextLab,computeSirLab,renderComputedLab,mountComputedLabs} from '../../web/lesson-interactions.js';

function near(actual,expected,tolerance=1e-10){
  assert(Number.isFinite(actual),`expected a finite value, got ${actual}`);
  assert(Math.abs(actual-expected)<=tolerance,`${actual} != ${expected} within ${tolerance}`);
}

test('SMA one-step evaluation uses past observations and future predictions are recursive',()=>{
  const result=computeForecastLab({values:[2,4,6,8],window:2,horizon:3,method:'sma'});
  assert.deepEqual(result.fitted,[null,null,3,5]);
  assert.deepEqual(result.residuals,[null,null,3,3]);
  assert.deepEqual(result.forecast,[7,7.5,7.25]);
  assert.equal(result.count,2);near(result.mae,3);near(result.rmse,3);
  const changed=computeForecastLab({values:[2,4,600,800],window:2,horizon:3,method:'sma'});
  assert.equal(changed.fitted[2],result.fitted[2]);
  assert.notEqual(changed.fitted[3],result.fitted[3]);
});

test('forecast no-leakage property holds for every method at every prediction index',()=>{
  const original=[11,-4,17,23,-2,5];
  for(const method of ['naive','sma','ses']){
    const before=computeForecastLab({values:original,window:2,alpha:.4,horizon:2,method});
    for(let t=1;t<original.length;t++){
      const changed=original.map((value,index)=>index>=t?value+10000:value);
      const after=computeForecastLab({values:changed,window:2,alpha:.4,horizon:2,method});
      assert.equal(after.fitted[t],before.fitted[t],`${method} must not use y[t] or later`);
    }
  }
});

test('SES handles alpha endpoints and reports nonzero historical error',()=>{
  const config={values:[10,20,40],window:2,horizon:3};
  const zero=computeForecastLab({...config,method:'ses',alpha:0});
  assert.deepEqual(zero.fitted,[null,10,10]);assert.deepEqual(zero.forecast,[10,10,10]);
  near(zero.mae,20);near(zero.rmse,Math.sqrt(500));
  const one=computeForecastLab({...config,method:'ses',alpha:1});
  const naive=computeForecastLab({...config,method:'naive'});
  assert.deepEqual(one,naive);
  const middle=computeForecastLab({...config,method:'ses',alpha:.5});
  assert.deepEqual(middle.fitted,[null,10,15]);assert.deepEqual(middle.forecast,[27.5,27.5,27.5]);
});

test('full-length SMA distinguishes unavailable validation from zero error',()=>{
  const result=computeForecastLab({values:[2,4],window:2,horizon:1,method:'sma'});
  assert.deepEqual(result.fitted,[null,null]);assert.deepEqual(result.forecast,[3]);
  assert.equal(result.count,0);assert.equal(result.mae,null);assert.equal(result.rmse,null);
  for(const patch of [{values:[1,NaN]},{values:[1]},{window:0},{window:1.5},{alpha:-.1},{alpha:1.1},{horizon:31},{horizon:0},{method:'arbitrary'}]){
    assert.throws(()=>computeForecastLab({values:[1,2,3],window:2,horizon:2,...patch}));
  }
});

function mountForecast(t,params){
  const handlers=new Map(),nodes=new Map(),make=(selector,properties={})=>{const node={textContent:'',innerHTML:'',...properties};nodes.set(selector,node);return node;};
  make('[data-lab-payload]',{textContent:JSON.stringify(params)});
  make('[data-lab-values]',{value:params.values.join(', ')});make('[data-lab-method]',{value:params.method||'sma'});
  const controls=['window','alpha','horizon'].map(key=>make(`[data-lab-control="${key}"]`,{dataset:{labControl:key},value:params[key]??{window:Math.min(3,params.values.length),alpha:.3,horizon:6}[key],previousElementSibling:{textContent:''}}));
  for(const selector of ['.lab-error','[data-lab-metrics]','[data-lab-chart]','[data-lab-feedback]','[data-lab-steps]'])make(selector);
  const box={dataset:{labTemplate:'forecast-lab-v1'},querySelector:selector=>nodes.get(selector),querySelectorAll:selector=>selector==='[data-lab-control]'?controls:[],addEventListener:(type,callback)=>handlers.set(type,callback)};
  const cleanup=mountComputedLabs({querySelectorAll:()=>[box]});t.after(cleanup);
  return {get feedback(){return nodes.get('[data-lab-feedback]').textContent;},get steps(){return nodes.get('[data-lab-steps]').innerHTML;},get metrics(){return nodes.get('[data-lab-metrics]').innerHTML;},
    set(values){for(const [key,value] of Object.entries(values)){const selector=key==='values'?'[data-lab-values]':key==='method'?'[data-lab-method]':`[data-lab-control="${key}"]`;nodes.get(selector).value=key==='values'?value.join(', '):String(value);}handlers.get('input')({target:{matches:()=>true}});assert.equal(nodes.get('.lab-error').textContent,'');},
    reset(){const button={dataset:{},hasAttribute:name=>name==='data-lab-reset'};handlers.get('click')({target:{closest:()=>button}});assert.equal(nodes.get('.lab-error').textContent,'');},
  };
}

test('mounted forecast feedback distinguishes unavailable, zero, equal and unequal historical errors',t=>{
  const h=mountForecast(t,{values:[2,4],window:2,method:'sma',alpha:.3,horizon:2});
  assert(h.feedback.includes('简单移动平均 SMA（窗口 2）'));
  assert(h.feedback.includes('可评估期数 0，MAE = —，RMSE = —'));
  assert(h.feedback.includes('历史不足'));
  assert(!h.feedback.includes('残差均为 0'));
  h.set({values:[7,7,7],method:'naive'});
  assert(h.feedback.includes('朴素预测（沿用上一期）'));
  assert(h.feedback.includes('可评估期数 2，MAE = 0，RMSE = 0'));
  assert(h.feedback.includes('当前有效残差均为 0'));
  assert(h.feedback.includes('不能据此判断现实中没有事件'));
  h.set({values:[2,4,2]});
  assert(h.feedback.includes('可评估期数 2，MAE = 2，RMSE = 2'));
  assert(h.feedback.includes('绝对值近似相同'));
  assert(h.feedback.includes('这不表示误差服从均匀分布'));
  h.set({values:[0,1,3,6]});
  assert(h.feedback.includes('可评估期数 3，MAE = 2，RMSE = 2.1602'));
  assert(h.feedback.includes('有效残差的绝对值有差异'));
  assert(h.feedback.includes('检查逐期残差和平方误差'));
  assert(h.feedback.includes('不能断定是少数大误差'));
});

test('mounted forecast exposes squared residuals and causal recursive future rows, and reset restores them',t=>{
  const params={values:[2,4,6,8],window:2,alpha:.3,horizon:3,method:'sma'},h=mountForecast(t,params),initial=h.feedback;
  assert(h.steps.includes('<th>平方误差</th>'));
  assert(h.steps.includes('<tr><td>3</td><td>6</td><td>3</td><td>3</td><td>3</td><td>9</td></tr>'));
  assert(h.steps.includes('<tr><td>1</td><td>2</td><td>—</td><td>—</td><td>—</td><td>—</td></tr>'));
  assert(h.steps.includes('<tr><td>1</td><td>5</td><td>7</td><td>最近 2 项：观测 6，观测 8；取平均</td></tr>'));
  assert(h.steps.includes('<tr><td>2</td><td>6</td><td>7.5</td><td>最近 2 项：观测 8，预测 7；取平均</td></tr>'));
  assert(h.steps.includes('<tr><td>3</td><td>7</td><td>7.25</td><td>最近 2 项：预测 7，预测 7.5；取平均</td></tr>'));
  assert(h.steps.includes('这些预测不参与 MAE、RMSE 计算'));
  h.set({values:[10,20,40],method:'ses',alpha:.5,horizon:2});
  assert(h.feedback.includes('简单指数平滑 SES（α=0.5）'));
  assert(h.feedback.includes('MAE = 17.5'));
  assert(h.feedback.includes('未来各期预测均为最后水平 27.5'));
  assert(h.steps.includes('<tr><td>2</td><td>5</td><td>27.5</td><td>保持最后更新水平 27.5</td></tr>'));
  assert(!h.steps.includes('最近 2 项：'));
  h.reset();assert.equal(h.feedback,initial);
  assert(h.steps.includes('<td>7.25</td>'));
});

test('small nonzero forecast errors are not displayed or described as zero',t=>{
  const h=mountForecast(t,{values:[0,1e-8,3e-8],method:'naive',window:1,horizon:1});
  assert(h.feedback.includes('MAE = 1.500e-8'));
  assert(h.feedback.includes('有效残差的绝对值有差异'));
  assert(!h.feedback.includes('残差均为 0'));
  assert(h.metrics.includes('<strong>1.500e-8</strong>'));
  assert(h.steps.includes('<td>1.000e-16</td>'),'squared errors retain their nonzero scale');
});

test('OLS returns known coefficients and residual orthogonality on imperfect data',()=>{
  const line=computeRegressionLab({x:[1,2,3],y:[3,5,7]});
  near(line.slope,2);near(line.intercept,1);near(line.sse,0);near(line.r2,1);
  const x=[0,1,2],r=computeRegressionLab({x,y:[1,2,4]});
  near(r.slope,1.5);near(r.intercept,5/6);near(r.sse,1/6);near(r.r2,27/28);
  near(r.residuals.reduce((a,e)=>a+e,0),0);
  near(r.residuals.reduce((a,e,i)=>a+e*x[i],0),0);
  const outlier=computeRegressionLab({x:[0,1,2,3],y:[1,2,3,20]});
  assert(outlier.slope>1);assert(outlier.r2<1);
});

test('OLS constant Y has undefined R², while constant X cannot identify slope',()=>{
  const constant=computeRegressionLab({x:[1,2,3],y:[7,7,7]});
  near(constant.slope,0);near(constant.intercept,7);near(constant.sse,0);assert.equal(constant.r2,null);
  assert.equal(computeRegressionLab({x:[1,2,3],y:[.1,.1,.1]}).r2,null,'a constant decimal response still has undefined R²');
  assert.throws(()=>computeRegressionLab({x:[3,3,3],y:[1,2,3]}));
  assert.throws(()=>computeRegressionLab({x:[.1,.1,.1],y:[1,2,3]}),'floating point mean error does not create X variation');
  for(const config of [{x:[1,2],y:[3,4]},{x:[1,2,3],y:[3,4]},{x:[1,2,Infinity],y:[3,4,5]}])assert.throws(()=>computeRegressionLab(config));
});

test('OLS results do not misclassify varying small-scale X as constant',()=>{
  const result=computeRegressionLab({x:[1e-8,2e-8,3e-8],y:[3,5,7]});
  near(result.slope,2e8,1e-6);near(result.intercept,1);near(result.r2,1);
});

test('DAG globally optimizes ambiguous paths instead of greedily taking the longest word',()=>{
  const result=computeTextLab({text:'研究生命',dictionary:{研究:1000,生命:1000,研究生:1}});
  assert.deepEqual(result.tokens,['研究','生命']);
  assert.deepEqual(result.path.map(({start,end})=>[start,end]),[[0,2],[2,4]]);
  assert.equal(result.dag[0].length,2);
  near(result.score,2*Math.log(1000/2001));
});

test('text modes expose full candidates and search subwords; custom dictionaries alter segmentation',()=>{
  const config={text:'南京市',dictionary:{南京市:1000,南京:10,京市:10}};
  assert.deepEqual(computeTextLab(config).tokens,['南京市']);
  const full=computeTextLab({...config,method:'full'});
  assert(full.tokens.includes('南京'));assert(full.tokens.includes('南京市'));assert(full.tokens.includes('京市'));
  assert.deepEqual(computeTextLab({...config,method:'search'}).tokens,['南京','京市','南京市']);
  const custom={text:'人工智能',dictionary:{人工:10,智能:10},custom_dictionary:{人工智能:100}};
  assert.deepEqual(computeTextLab(custom).tokens,['人工','智能']);
  assert.deepEqual(computeTextLab({...custom,use_custom:true}).tokens,['人工智能']);
});

test('unknown Unicode words fall back to characters and stopwords affect sentiment counts',()=>{
  const unknown=computeTextLab({text:'新词𠀀',dictionary:{}});
  assert.deepEqual(unknown.tokens,['新','词','𠀀']);assert.deepEqual(unknown.unknown,unknown.tokens);
  const sentiment=computeTextLab({text:'好 好 坏 的',dictionary:{好:10,坏:10,的:10},positive_words:['好'],negative_words:['坏'],stopwords:['的']});
  assert.equal(sentiment.positive,2);assert.equal(sentiment.negative,1);near(sentiment.tone,1/3);
  assert(!sentiment.terms.some(term=>term.word==='的'));
  const unmatched=computeTextLab({text:'未知',positive_words:['好'],negative_words:['坏']});
  assert.equal(unmatched.positive+unmatched.negative,0);assert.equal(unmatched.tone,0);
  assert.throws(()=>computeTextLab({text:' '}));assert.throws(()=>computeTextLab({text:'甲'.repeat(301)}));
  assert.throws(()=>computeTextLab({text:'有效文本',method:'unknown'}));
});

test('SIR conserves population, non-negativity and monotonic susceptible/recovered totals',()=>{
  for(const params of [{beta:.35,gamma:.1,population:1000,initial_infected:1,days:120},{beta:1.2,gamma:.01,population:1000,initial_infected:999,days:365},{beta:.01,gamma:1,population:2,initial_infected:1,days:30}]){
    const r=computeSirLab(params);
    near(r.r0,params.beta/params.gamma);near(r.threshold,params.gamma/params.beta);
    for(let index=0;index<r.series.length;index++){
      const point=r.series[index];near(point.s+point.i+point.r,1,1e-10);
      assert([point.s,point.i,point.r].every(value=>value>=-1e-12&&value<=1+1e-12));
      if(index){assert(point.s<=r.series[index-1].s+1e-12);assert(point.r>=r.series[index-1].r-1e-12);}
    }
    near(r.final_reach,1-r.series.at(-1).s);
  }
});

test('SIR identifies interior threshold peak separately from window and initial boundaries',()=>{
  const interior=computeSirLab({beta:.35,gamma:.1,days:120});
  assert(!interior.peak_at_boundary);assert(interior.peak_time>0&&interior.peak_time<120);
  near(interior.s_at_peak,interior.threshold,.001);
  const short=computeSirLab({beta:.35,gamma:.1,days:1});
  assert(short.peak_at_boundary);near(short.peak_time,1);
  const declining=computeSirLab({beta:.05,gamma:.2,initial_infected:1,days:60});
  assert(declining.peak_at_boundary);near(declining.peak_time,0);near(declining.peak_infected,.001);
  // R0 > 1 alone is insufficient when the initial susceptible fraction is low.
  const depleted=computeSirLab({beta:.2,gamma:.1,population:100,initial_infected:60,days:20});
  assert(depleted.r0>1);assert(depleted.r0*depleted.series[0].s<1);near(depleted.peak_time,0);
  for(const patch of [{beta:0},{gamma:0},{initial_infected:1000},{population:1},{days:366},{beta:NaN}])assert.throws(()=>computeSirLab(patch));
});

test('resource prose, textarea and embedded JSON remain data when containing HTML payloads',()=>{
  const attack='</textarea></script><img src=x onerror="alert(1)"> & <svg onload=alert(2)>';
  const html=renderComputedLab({template_id:'text-analysis-lab-v1',title:attack,description:attack,learning_question:attack,params:{text:attack,dictionary:{[attack]:10},presets:[{label:attack}]}},0);
  assert(!html.includes('<img'));assert(!html.includes('<svg onload'));
  assert(html.includes('&lt;/textarea&gt;'));
  assert.equal((html.match(/<script\b/g)||[]).length,1);
  assert.equal((html.match(/<\/script>/g)||[]).length,1);
  const payload=html.match(/data-lab-payload>([\s\S]*?)<\/script>/)[1];
  assert.equal(JSON.parse(payload).text,attack);assert(!payload.includes('<'));
});

test('numeric control values cannot introduce executable HTML attributes',()=>{
  const html=renderComputedLab({template_id:'forecast-lab-v1',params:{values:[1,2,3],window:'3" autofocus onfocus="alert(1)'}},0);
  assert(!html.includes(' onfocus="alert(1)'));
  assert.equal(renderComputedLab({template_id:'unknown'},0),null);
});

test('saved text mode, custom dictionary and source-bound learning question survive rendering',()=>{
  const html=renderComputedLab({template_id:'text-analysis-lab-v1',design:{learning_question:'词典改变后，最优路径为什么变化？'},params:{text:'人工智能',method:'search',use_custom:true,custom_dictionary:{人工智能:100}}},0);
  assert(html.includes('<option value="search" selected>'));
  assert(html.includes('data-lab-custom checked'));
  assert(html.includes('人工智能 100'));
  assert(html.includes('探索问题：词典改变后，最优路径为什么变化？'));
});

test('interaction mount with no registered labs is disposable without side effects',()=>{
  let scans=0;
  const cleanup=mountComputedLabs({querySelectorAll(selector){assert(['[data-computed-lab]','[data-network-lab]'].includes(selector));scans++;return [];}});
  assert.equal(scans,2);assert.equal(typeof cleanup,'function');cleanup();cleanup();
});

const python=fileURLToPath(new URL(process.platform==='win32'?'../../.venv/Scripts/python.exe':'../../.venv/bin/python',import.meta.url));
test('browser calculations match Python acceptance executor on shared inputs and boundary cases',{
  skip:!existsSync(python)
},()=>{
  const fixtures=[
    ...['naive','sma','ses'].flatMap(method=>[0,.3,1].map(alpha=>({template:'forecast-lab-v1',params:{values:[10,-4,3,20,17],window:2,alpha,horizon:4,method}}))),
    {template:'forecast-lab-v1',params:{values:[2,4],window:2}},
    {template:'regression-lab-v1',params:{x:[0,1,2],y:[1,2,4]}},
    {template:'regression-lab-v1',params:{x:[1,2,3],y:[7,7,7]}},
    {template:'regression-lab-v1',params:{x:[1,2,3],y:[.1,.1,.1]}},
    {template:'regression-lab-v1',params:{x:[1e-8,2e-8,3e-8],y:[3,5,7]}},
    ...['dag','full','search'].map(method=>({template:'text-analysis-lab-v1',params:{text:' 南京市好好坏的! ',dictionary:{南京市:1000,南京:10,京市:10,好:100,坏:100,的:100},positive_words:['好'],negative_words:['坏'],stopwords:['的'],method}})),
    ...[false,true].map(use_custom=>({template:'text-analysis-lab-v1',params:{text:'人工智能',dictionary:{人工:10,智能:10},custom_dictionary:{人工智能:100},use_custom}})),
    {template:'text-analysis-lab-v1',params:{text:'ab',dictionary:{a:2,b:3,ab:1}}},
    {template:'text-analysis-lab-v1',params:{text:'未知𠀀'}},
    {template:'sir-v1',params:{beta:.35,gamma:.1,days:120}},
    {template:'sir-v1',params:{beta:.05,gamma:.2,initial_infected:1,days:60}},
    {template:'sir-v1',params:{beta:.35,gamma:.1,days:1}},
    {template:'sir-v1',params:{population:2,initial_infected:1,beta:.01,gamma:1,days:2}}
  ];
  const script='import sys,json\nfrom app.lesson_pipeline import EXECUTORS,validate_interaction_params\nrows=json.load(sys.stdin)\nresult=[]\nfor row in rows:\n errors=validate_interaction_params(row["template"],row["params"])\n result.append({"errors":errors,"result":EXECUTORS[row["template"]](row["params"]) if not errors else None})\nprint(json.dumps(result,ensure_ascii=True,allow_nan=False))';
  const response=spawnSync(python,['-c',script],{cwd:fileURLToPath(new URL('../../backend/',import.meta.url)),env:{...process.env,PYTHONIOENCODING:'utf-8'},input:JSON.stringify(fixtures),encoding:'utf8',maxBuffer:5*1024*1024,timeout:30000});
  assert.equal(response.status,0,response.stderr||String(response.error));
  const backends=JSON.parse(response.stdout);
  const executors={'forecast-lab-v1':computeForecastLab,'regression-lab-v1':computeRegressionLab,'text-analysis-lab-v1':computeTextLab,'sir-v1':computeSirLab};
  function compare(actual,expected,label){
    if(typeof actual==='number'){assert.equal(typeof expected,'number',`${label} numeric/null contract mismatch`);near(actual,expected,Math.max(1e-10,Math.abs(actual)*1e-12));}
    else if(Array.isArray(actual)){assert.equal(actual.length,expected.length,label);actual.forEach((value,index)=>compare(value,expected[index],`${label}[${index}]`));}
    else if(actual&&typeof actual==='object')for(const [key,value] of Object.entries(actual)){assert(Object.hasOwn(expected,key),`${label}.${key} missing in Python`);compare(value,expected[key],`${label}.${key}`);}
    else assert.equal(actual,expected,label);
  }
  fixtures.forEach((fixture,index)=>{
    assert.deepEqual(backends[index].errors,[],`${fixture.template} fixture ${index} must pass backend validation`);
    compare(executors[fixture.template](fixture.params),backends[index].result,`${fixture.template} fixture ${index}`);
  });
});
