/** 资源参数表单（T3.3）：纯函数，直接测，不需要 DOM。 */
import test from 'node:test';
import assert from 'node:assert/strict';

import {buildResourceForm,collectResource,parseNumberList,parseWordMap,validateResource} from '../../web/resource-params.js';

// 与后端 PARAM_SCHEMA 同形的精简样本：一个标量模板、一个顶层参数模板。
const forecastSchema={
  values:{kind:'number_list',label:'序列数值',min_items:2,max_items:200,required:true},
  method:{kind:'select',label:'预测方法',default:'sma',options:[['naive','朴素'],['sma','移动平均'],['ses','指数平滑']]},
  window:{kind:'integer',label:'移动窗口',min:1,default:3,max_ref:'values'},
  alpha:{kind:'number',label:'平滑系数 α',min:0,max:1,step:0.05,default:0.3},
  presets:{kind:'presets',label:'预设序列',item_kind:'number_list',max_items:6},
};
const quizSchema={questions:{kind:'questions',label:'题目',scope:'resource',max_items:50,required:true}};
const dictionarySchema={
  use_custom:{kind:'boolean',label:'加载自定义词典',default:false},
  custom_dictionary:{kind:'word_map',label:'自定义词典',max_items:500,word_max_length:30},
};

test('network edges roundtrip as node pairs and reject duplicate undirected edges',()=>{
  const schema={edges:{kind:'edge_list',label:'连边',max_items:780}};
  assert(buildResourceForm({params:{edges:[[0,1],[1,2]]}},schema).includes('0, 1\n1, 2'));
  const {params}=collectResource({scalar:()=> '0, 1\n1, 2'}, {params:{n:3}},schema);
  assert.deepEqual(params.edges,[[0,1],[1,2]]);
  assert.deepEqual(validateResource(params,{},schema),[]);
  assert(validateResource({n:3,edges:[[0,1],[1,0]]},{},schema).length);
  assert(validateResource({n:3,edges:[[0,3]]},{},schema).length);
  assert.deepEqual(validateResource({n:3,edges:[]},{},schema),[]);
});

test('the form renders typed controls and never a raw JSON blob',()=>{
  const html=buildResourceForm({params:{values:[1,2,3],method:'ses',alpha:0.5,presets:[{label:'甲',values:[1,2]}]}},forecastSchema);
  assert(html.includes('data-param="values"'),'number list is its own field');
  assert(html.includes('value="1, 2, 3"')||html.includes('>1, 2, 3<'),'list seeded as text');
  assert(html.includes('data-param="method"')&&html.includes('value="ses" selected'),'select honours the current value');
  assert(html.includes('data-param="alpha"')&&html.includes('step="0.05"'),'number keeps its step');
  assert(html.includes('data-param-row="presets"')&&html.includes('data-param-field="values"'),'presets are repeating rows');
  assert(!html.includes('&quot;params&quot;'),'no raw JSON for the teacher');
});

test('collectResource reads scalars and rows back into params and root',()=>{
  const values={values:'1, 2, 3',method:'naive',window:'2',alpha:'0.4'};
  const rows={presets:[{label:'甲',values:'1,2'},{label:'',values:''}]};
  const read={scalar:key=>values[key],rows:key=>rows[key]||[]};
  const {params,root}=collectResource(read,{params:{keep_me:'原样保留'}},forecastSchema);
  assert.deepEqual(params.values,[1,2,3]);
  assert.equal(params.method,'naive');
  assert.equal(params.window,2);
  assert.equal(params.alpha,0.4);
  assert.deepEqual(params.presets,[{label:'甲',values:[1,2]}],'empty rows are dropped');
  assert.equal(params.keep_me,'原样保留','keys outside the schema survive');
  assert.deepEqual(root,{});
});

test('quiz questions live on the resource root, not under params',()=>{
  const read={scalar:()=>undefined,rows:key=>key==='questions'?[{question:'1+1?',options:'1\n2',answer:'2',explanation:'常识'}]:[]};
  const {params,root}=collectResource(read,{params:{other:1}},quizSchema);
  assert.deepEqual(Object.keys(params),['other']);
  assert.deepEqual(root.questions,[{question:'1+1?',options:['1','2'],answer:'2',explanation:'常识'}]);
});

test('validation reports ranges in the teacher language and passes good input',()=>{
  assert.deepEqual(validateResource({values:[1,2,3],method:'sma',window:2,alpha:0.3},{},forecastSchema),[]);
  const tooShort=validateResource({values:[1],method:'sma'},{},forecastSchema);
  assert(tooShort.some(message=>message.includes('至少 2 个数字')),'list length is enforced');
  const badWindow=validateResource({values:[1,2,3],method:'sma',window:9},{},forecastSchema);
  assert(badWindow.some(message=>message.includes('不能大于 3')),'max_ref resolves against the data length');
  const badAlpha=validateResource({values:[1,2,3],method:'sma',alpha:2},{},forecastSchema);
  assert(badAlpha.some(message=>message.includes('不能大于 1')));
  const badMethod=validateResource({values:[1,2,3],method:'nope'},{},forecastSchema);
  assert(badMethod.some(message=>message.includes('不在允许范围内')));
  const missing=validateResource({method:'sma'},{},forecastSchema);
  assert(missing.some(message=>message.includes('不能为空')),'required fields are enforced');
});

test('validation enforces quiz structure and the scatter x/y pairing',()=>{
  const badQuiz=validateResource({},{questions:[{question:'',options:['a'],answer:''}]},quizSchema);
  assert(badQuiz.some(message=>message.includes('第 1 题缺少题干')));
  assert(badQuiz.some(message=>message.includes('2–8 个')));
  const paired=validateResource({x:[1,2,3],y:[1,2]},{},{x:{kind:'number_list',label:'X 数据'},y:{kind:'number_list',label:'Y 数据'}});
  assert(paired.some(message=>message.includes('X 与 Y 的个数必须相同')));
});

test('word maps parse line by line and reject malformed lines',()=>{
  assert.deepEqual(parseWordMap('数据 3\n分析 1'),{数据:3,分析:1});
  assert.equal(parseWordMap('数据'),null,'a line without a count is rejected');
  const errors=validateResource({use_custom:true,custom_dictionary:{数据:3}},{},dictionarySchema);
  assert.deepEqual(errors,[]);
  const bad=validateResource({custom_dictionary:null},{},dictionarySchema);
  assert.deepEqual(bad,[],'an unparsable map is dropped rather than invented');
  assert.equal(parseNumberList('1, 2, x'),null,'a non-numeric entry invalidates the list');
  assert.deepEqual(parseNumberList('1，2 3'),[1,2,3],'Chinese comma and spaces both separate');
});
