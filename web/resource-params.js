/** 资源参数表单（T3.3）。
 *
 * schema 来自后端 `/generation-capabilities` 的 `interaction_templates`，与流水线
 * REGISTRY 同源。这里只有纯函数，便于直接测试；DOM 读写交给调用方，通过一个
 * `read` 适配器传进来：
 *   - buildResourceForm(resource, schema)      按 schema 渲染表单 HTML
 *   - collectResource(read, resource, schema)  把表单值收回成 {params, root}
 *   - validateResource(params, root, schema)   范围校验，返回人类可读的错误
 *
 * `root` 是挂在资源对象顶层的参数（如 quiz 的 questions），其余都进 `params`。
 * collectResource 以现有 params 为起点，因此 schema 之外的键不会被抹掉。
 */
const escapeHtml=value=>String(value??'').replace(/[&<>"']/g,char=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));
const esc=escapeHtml;
const ROW_KINDS=new Set(['presets','series','questions']);

export function parseNumberList(value){
  const text=String(value??'').trim();
  if(!text)return [];
  const items=text.split(/[,，、\s]+/).filter(Boolean).map(Number);
  return items.some(item=>!Number.isFinite(item))?null:items;
}
export const parseStringList=value=>String(value??'').split(/\r?\n/).map(item=>item.trim()).filter(Boolean);
export function parseWordMap(value){
  const result={};
  for(const line of String(value??'').split(/\r?\n/)){
    const trimmed=line.trim();
    if(!trimmed)continue;
    const match=/^(\S+)\s+(\d+)$/.exec(trimmed);
    if(!match)return null;
    result[match[1]]=Number(match[2]);
  }
  return result;
}
export const numberListText=value=>Array.isArray(value)?value.join(', '):'';
export const stringListText=value=>Array.isArray(value)?value.join('\n'):'';
export const wordMapText=value=>value&&typeof value==='object'&&!Array.isArray(value)
  ?Object.entries(value).map(([word,count])=>`${word} ${count}`).join('\n'):'';
const scopeOf=spec=>spec&&spec.scope==='resource'?'resource':'params';
const valueOf=(resource,spec,key)=>scopeOf(spec)==='resource'?resource?.[key]:resource?.params?.[key];

function scalarField(key,spec,value){
  const at=`data-param="${esc(key)}" data-param-scope="${scopeOf(spec)}"`;
  const label=esc(spec.label||key);
  if(spec.kind==='edge_list')return '<label>'+label+'<textarea '+at+' rows="5" maxlength="10000" placeholder="0, 1&#10;1, 2">'+esc((Array.isArray(value)?value:[]).map(pair=>pair.join(', ')).join('\n'))+'</textarea><small class="muted">节点从 0 编号；每行一条边，不允许自环或重复边。空白表示无边。</small></label>';
  if(spec.kind==='number_list')return `<label>${label}<textarea ${at} rows="3" maxlength="5000" placeholder="用逗号或空格分隔">${esc(numberListText(value))}</textarea><small class="muted">需要 ${spec.min_items??1}–${spec.max_items??'不限'} 个数字</small></label>`;
  if(spec.kind==='string_list')return `<label>${label}<textarea ${at} rows="3" maxlength="8000" placeholder="每行一项">${esc(stringListText(value))}</textarea><small class="muted">每行一项，最多 ${spec.max_items??'不限'} 项</small></label>`;
  if(spec.kind==='word_map')return `<label>${label}<textarea ${at} rows="5" maxlength="20000" placeholder="每行：词 频次">${esc(wordMapText(value))}</textarea><small class="muted">每行「词 频次」，词不超过 ${spec.word_max_length??30} 字，最多 ${spec.max_items??'不限'} 个</small></label>`;
  if(spec.kind==='text')return `<label>${label}<textarea ${at} rows="3" maxlength="${spec.max_length??2000}">${esc(value??'')}</textarea></label>`;
  if(spec.kind==='select'){
    const options=(spec.options||[]).map(([id,name])=>
      `<option value="${esc(id)}"${String(value??spec.default??'')===id?' selected':''}>${esc(name||id)}</option>`).join('');
    return `<label>${label}<select ${at}>${options}</select></label>`;
  }
  if(spec.kind==='boolean')return `<label class="course-check"><input type="checkbox" ${at}${(value??spec.default)===true?' checked':''}>${label}</label>`;
  const step=spec.kind==='integer'?1:(spec.step??'any');
  const range=spec.max_ref?'':`${spec.min!==undefined?` min="${spec.min}"`:''}${spec.max!==undefined?` max="${spec.max}"`:''}`;
  const hint=spec.max_ref?`<small class="muted">${esc(spec.max_ref==='values'||spec.max_ref==='x'?'不超过数据个数':`必须小于「${esc(spec.max_ref)}」`)}</small>`:'';
  return `<label>${label}<input type="number" ${at} value="${esc(value??spec.default??'')}" ${range} step="${step}">${hint}</label>`;
}
function rowFields(key,spec,row,index){
  const field=name=>`data-param-row="${esc(key)}" data-param-index="${index}" data-param-field="${name}"`;
  if(spec.kind==='questions')return `<label>题目<input ${field('question')} value="${esc(row.question??'')}" maxlength="500"></label><label>选项（每行一个）<textarea ${field('options')} rows="3">${esc((row.options||[]).join('\n'))}</textarea></label><label>答案<input ${field('answer')} value="${esc(row.answer??'')}" maxlength="200"></label><label>解析<textarea ${field('explanation')} rows="2">${esc(row.explanation??'')}</textarea></label>`;
  if(spec.kind==='series')return `<label>系列名称<input ${field('name')} value="${esc(row.name??'')}" maxlength="120"></label><label>数值<textarea ${field('values')} rows="2">${esc(numberListText(row.values))}</textarea></label>`;
  const data=spec.item_kind==='xy'
    ?`<label>X 数据<textarea ${field('x')} rows="2">${esc(numberListText(row.x))}</textarea></label><label>Y 数据<textarea ${field('y')} rows="2">${esc(numberListText(row.y))}</textarea></label>`
    :spec.item_kind==='text'
      ?`<label>文本<textarea ${field('text')} rows="2">${esc(row.text??'')}</textarea></label>`
      :`<label>数值<textarea ${field('values')} rows="2">${esc(numberListText(row.values))}</textarea></label>`;
  return `<label>标签<input ${field('label')} value="${esc(row.label??'')}" maxlength="120"></label>${data}`;
}
function rowGroup(key,spec,value){
  const rows=Array.isArray(value)?value:[];
  const body=rows.map((row,index)=>
    `<div class="param-row">${rowFields(key,spec,row,index)}<button type="button" class="btn small" data-course-action="param-row-remove~${esc(key)}~${index}">移除</button></div>`).join('');
  return `<fieldset class="param-group" data-param-group="${esc(key)}"><legend>${esc(spec.label||key)}</legend>${body}<button type="button" class="btn small" data-course-action="param-row-add~${esc(key)}">增加一项</button><small class="muted">最多 ${spec.max_items??'不限'} 项</small></fieldset>`;
}
export function buildResourceForm(resource,schema){
  return Object.entries(schema||{}).map(([key,spec])=>
    ROW_KINDS.has(spec.kind)
      ?rowGroup(key,spec,valueOf(resource,spec,key))
      :scalarField(key,spec,valueOf(resource,spec,key))).join('');
}
function scalarValue(raw,spec){
  if(spec.kind==='edge_list')return String(raw??'').trim()?String(raw).trim().split(/\r?\n/).map(line=>parseNumberList(line)||[]):[];
  if(spec.kind==='number_list')return parseNumberList(raw)??undefined;
  if(spec.kind==='string_list')return parseStringList(raw);
  if(spec.kind==='word_map')return parseWordMap(raw)??undefined;
  if(spec.kind==='boolean')return raw===true||raw==='true';
  if(spec.kind==='integer'||spec.kind==='number'){
    if(raw===''||raw===undefined||raw===null)return undefined;
    const number=Number(raw);
    return Number.isFinite(number)?(spec.kind==='integer'?Math.trunc(number):number):undefined;
  }
  return String(raw??'');
}
function rowValue(rows,spec){
  const list=Array.isArray(rows)?rows:[];
  return list.map(row=>{
    if(spec.kind==='questions')return {question:String(row.question??'').trim(),options:parseStringList(row.options),
      answer:String(row.answer??'').trim(),explanation:String(row.explanation??'').trim()};
    if(spec.kind==='series')return {name:String(row.name??'').trim(),values:parseNumberList(row.values)||[]};
    if(spec.item_kind==='xy')return {label:String(row.label??'').trim(),x:parseNumberList(row.x)||[],y:parseNumberList(row.y)||[]};
    if(spec.item_kind==='text')return {label:String(row.label??'').trim(),text:String(row.text??'')};
    return {label:String(row.label??'').trim(),values:parseNumberList(row.values)||[]};
  }).filter(row=>Object.values(row).some(value=>Array.isArray(value)?value.length>0:value!==''));
}
export function collectResource(read,resource,schema){
  const params={...((resource&&resource.params)||{})},root={};
  for(const [key,spec] of Object.entries(schema||{})){
    const value=ROW_KINDS.has(spec.kind)?rowValue(read.rows(key),spec):scalarValue(read.scalar(key),spec);
    const target=scopeOf(spec)==='resource'?root:params;
    if(value===undefined)delete target[key];
    else target[key]=value;
  }
  return {params,root};
}
export function validateResource(params,root,schema){
  const errors=[];
  const bucketFor=spec=>scopeOf(spec)==='resource'?root:params;
  const resolveRef=(spec,bucket)=>{
    const referenced=bucket[spec.max_ref]!==undefined?bucket[spec.max_ref]:params[spec.max_ref];
    if(Array.isArray(referenced))return referenced.length;
    if(Number.isFinite(referenced))return referenced+(spec.max_ref_offset||0);
    return undefined;
  };
  for(const [key,spec] of Object.entries(schema||{})){
    const value=bucketFor(spec)?.[key],label=spec.label||key;
    const empty=value===undefined||value===null||value===''||(Array.isArray(value)&&value.length===0);
    if(spec.required&&empty){errors.push(`「${label}」不能为空`);continue;}
    if(empty)continue;
    if(spec.kind==='edge_list'){
      if(!Array.isArray(value)||value.length>(spec.max_items??780)){errors.push('连边列表过长或格式不正确');continue;}
      const seen=new Set();
      for(const pair of value){
        if(!Array.isArray(pair)||pair.length!==2||pair.some(v=>!Number.isInteger(v)||v<0||v>=params.n)||pair[0]===pair[1]){errors.push('每条边需要两个不同的有效节点编号');break;}
        const edge=[...pair].sort((a,b)=>a-b).join(',');
        if(seen.has(edge)){errors.push('无向连边不能重复');break;}seen.add(edge);
      }
    }
    else if(spec.kind==='number_list'){
      if(!Array.isArray(value)){errors.push(`「${label}」需要一串数字`);continue;}
      if(spec.min_items&&value.length<spec.min_items)errors.push(`「${label}」至少 ${spec.min_items} 个数字（当前 ${value.length}）`);
      if(spec.max_items&&value.length>spec.max_items)errors.push(`「${label}」最多 ${spec.max_items} 个数字（当前 ${value.length}）`);
      if(value.some(item=>!Number.isFinite(item)||Math.abs(item)>1e9))errors.push(`「${label}」含无效或过大的数值`);
    }
    else if(spec.kind==='integer'||spec.kind==='number'){
      if(!Number.isFinite(value)){errors.push(`「${label}」必须是数字`);continue;}
      if(spec.min!==undefined&&value<spec.min)errors.push(`「${label}」不能小于 ${spec.min}`);
      const max=spec.max!==undefined?spec.max:resolveRef(spec,bucketFor(spec));
      if(max!==undefined&&value>max)errors.push(`「${label}」不能大于 ${max}`);
    }
    else if(spec.kind==='text'){
      if(spec.min_length&&String(value).length<spec.min_length)errors.push(`「${label}」至少 ${spec.min_length} 个字符`);
      if(spec.max_length&&String(value).length>spec.max_length)errors.push(`「${label}」不能超过 ${spec.max_length} 个字符`);
    }
    else if(spec.kind==='select'){
      if(!(spec.options||[]).some(([id])=>id===value))errors.push(`「${label}」取值不在允许范围内`);
    }
    else if(spec.kind==='word_map'){
      if(!value||typeof value!=='object'||Array.isArray(value)){errors.push(`「${label}」格式应为每行「词 频次」`);continue;}
      const words=Object.entries(value);
      if(spec.max_items&&words.length>spec.max_items)errors.push(`「${label}」最多 ${spec.max_items} 个词（当前 ${words.length}）`);
      if(words.some(([word,count])=>!word||word.length>(spec.word_max_length??30)||!Number.isInteger(count)||count<1))errors.push(`「${label}」存在无效词或频次`);
    }
    else if(spec.kind==='string_list'){
      if(spec.max_items&&Array.isArray(value)&&value.length>spec.max_items)errors.push(`「${label}」最多 ${spec.max_items} 项（当前 ${value.length}）`);
    }
    else if(ROW_KINDS.has(spec.kind)){
      if(!Array.isArray(value)){errors.push(`「${label}」格式不正确`);continue;}
      if(spec.max_items&&value.length>spec.max_items)errors.push(`「${label}」最多 ${spec.max_items} 项（当前 ${value.length}）`);
      if(spec.kind==='questions')value.forEach((item,index)=>{
        if(!item.question)errors.push(`第 ${index+1} 题缺少题干`);
        if(!Array.isArray(item.options)||item.options.length<2||item.options.length>8)errors.push(`第 ${index+1} 题的选项需要 2–8 个`);
        if(!item.answer)errors.push(`第 ${index+1} 题缺少答案`);
      });
      if(spec.kind==='presets'&&spec.item_kind==='xy')value.forEach((item,index)=>{
        if((item.x||[]).length!==(item.y||[]).length)errors.push(`预设「${item.label||index+1}」的 X 与 Y 长度不一致`);
      });
    }
  }
  // 散点实验要求 X 与 Y 等长——schema 里是两个独立参数，只能在这里配对校验。
  const x=params.x,y=params.y;
  if(Array.isArray(x)&&Array.isArray(y)&&x.length!==y.length)errors.push(`X 与 Y 的个数必须相同（当前 ${x.length} 与 ${y.length}）`);
  return errors;
}
