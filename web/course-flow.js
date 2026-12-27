import {renderLessonPreview,mountLessonPreview} from './lesson-preview.js?v=20261224-video-opt2';
import {renderReviewFeedback,renderWordReviewAcceptance,reviewFindings,improvementSuggestion,visibleGenerationWarnings} from './review-feedback.js?v=20261222-agent-label';
import {buildResourceForm,collectResource,validateResource} from './resource-params.js';
import {createDisclosureState} from './disclosure-state.js';
import {setButtonPending,renderWaiting} from './request-feedback.js';
import {generationIsComplete} from './course-status.js';
import {createWordAuthoring} from './word-authoring.js?v=20261222-narration-agent';
function formatMinuteTime(value){
  if(!value)return '—';
  const raw=String(value).trim();
  const date=new Date(/(?:Z|[+-]\d\d:\d\d)$/i.test(raw)?raw:raw.replace(' ','T')+'Z');
  if(Number.isNaN(date.getTime()))return '—';
  const pad=n=>String(n).padStart(2,'0');
  return `${date.getFullYear()}-${pad(date.getMonth()+1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`;
}
import {renderWordCoursePreview,mountWordCoursePreview} from './word-course-preview.js?v=20261224-video-opt2';

// 正文保存后的影响面提示（T5.4）：改了几个小节的讲解、是自动重做了还是被关掉了。
// 纯函数导出，便于直接测。
export function narrationImpactNotice(impact){
  const affected=Array.isArray(impact?.affected)?impact.affected:[];
  if(!affected.length)return '';
  const where=affected.length===1?`“${affected[0].title||'1 个小节'}”`:`${affected.length} 个小节`;
  if(impact.auto_redo===false)return `本次修改影响 ${where}的讲解；自动重做已关闭，需要手动重新生成。`;
  if(impact.auto_redo===true)return `本次修改影响 ${where}的讲解，已自动重新生成讲稿与配音，请重新试听确认。`;
  return `本次修改影响 ${where}的讲解。${impact.reason||''}`.trim();
}

export function wordImprovementRequest(evidence,request=''){
  const review=evidence?.final_review_report||{},issues=Array.isArray(review.issues)?review.issues:[];
  const details=issues.map((issue,index)=>{
    const message=typeof issue==='string'?issue:issue?.problem||issue?.message||issue?.description||'';
    const paths=Array.isArray(issue?.paths)?issue.paths.join('、'):'';
    return message?`${index+1}. ${message}${issue?.requested_fix?`\n建议：${issue.requested_fix}`:''}${paths?`\n相关文件：${paths}`:''}`:'';
  }).filter(Boolean).join('\n');
  const introduction='请基于当前已经生成的 Word 教案、完整网页和 Python 实验进行定向修订，保留其他教学内容与可运行功能。';
  const teacher=request.trim()?`\n教师补充要求：\n${request.trim()}`:'';
  const ending='\n完成后重新运行相关检查并进行质量复核，报告实际修改内容和仍需教师核对的事项。';
  const budget=Math.max(0,5000-introduction.length-teacher.length-ending.length-12);
  return introduction+'\n审核意见：\n'+(details||review.summary||'重新检查当前成果，修正发现的问题。').slice(0,budget)+teacher+ending;
}

export function createCourseFlow({api,identity,classrooms,content,notify,openDialog,dialog,dialogBody,icon,esc}){
  const disclosures=createDisclosureState(content);
  const pendingActions=new Map();
  const pipelineVersion='design-review-v1';
  const initial=()=>({stage:'upload',wordAuthoringActive:false,wordAuthoringJob:null,wordRevisionRequest:'',materials:undefined,materialsLoaded:false,file:null,fileName:'',courseTitle:'经济数据分析',chapterTitle:'',audience:'本科生 · 入门',presetId:'',sourceDocumentId:'',sourceVersionId:'',headRevisionId:'',resourceRevisionId:'',chapterId:'',outline:[],includeFullText:true,learningObjectives:[],qmd:'',blocks:[],prerequisiteBlocks:[],resources:[],warnings:[],ocrPages:[],providers:{},generationEvidence:null,jobId:'',jobStatus:'',jobStartedAt:0,jobOperation:'',jobStage:'',jobStageLabel:'',jobError:'',jobErrorCode:'',jobErrorDetails:null,jobPollError:'',jobScope:null,candidateAvailable:false,reviewDraft:null,reviewDraftJobId:'',reviewIssues:[],jobProgress:null,jobCompletedItems:null,jobTotalItems:null,jobUsage:[],jobUsageSummary:null,dirty:false,dryRun:false,releasePublic:false,releaseClassroomIds:[],publication:null,outlineSource:[],outlineCollapsed:{},importing:false,importPhase:'',importPercent:null,importError:'',importStartedAt:0,importFileName:'',directoryEdit:{renames:{},levels:{},removed:[],added:[]},dirAddParent:null,dirAddTitle:'',draftSelection:{},narrationImpact:null,reviewBlockers:[],reviewAcknowledged:false,versions:[]});
  const JOB_POLL_INTERVAL_MS=2000,JOB_POLL_SLOW_MS=5000,JOB_POLL_SLOW_AFTER=60,JOB_POLL_MAX_ATTEMPTS=900;
let visibilityBound=false;
let lastJobRenderKey='';
let state=initial(),activePage='',timer=null,pollRequest=null,contextEpoch=0,refreshRequest=null,sources=[],sourcePublications=new Map(),restoring=false,previewCleanup=null,capabilities=null,capabilityError='',ensuringCapabilities=false,resourceEditIndex=-1,wordCourseRequest=null,wordImprovementPending=false;
  const isWordSource=()=>/\.docx?$/i.test(state.fileName||state.file?.name||'');
  const wordAuthoring=createWordAuthoring({api,content,esc,notify,openDialog,dialog,getContext:()=>state,
    onPreview:()=>openStudentPreview('教学资源 · 网页预览'),
    update(patch,redraw=true){Object.assign(state,patch);remember();if(redraw)render();},
    onScope(){state.wordAuthoringActive=false;state.stage='outline';activePage='upload';location.hash='upload';remember();render();}});
  const storageKey=()=>`jinke-source-${identity()?.member_id||identity()?.id||identity()?.login_name||''}`;
  const encode=encodeURIComponent;
  const text=value=>typeof value==='string'?value:JSON.stringify(value??'',null,2);
  const headingText=content=>{let value=content;if(typeof value==='string'){try{value=JSON.parse(value);}catch{return value;}}if(value&&typeof value==='object')return typeof value.text==='string'?value.text:Array.isArray(value.inline)?value.inline.map(part=>part.text||'').join(''):'未命名章节';return String(value??'');};
  const selectionRoots=()=>state.outline.filter(item=>item.selected&&!item.indeterminate&&!hasSelectedAncestor(item)).map(item=>item.id);
  const selected=()=>state.includeFullText?state.outline.map(item=>item.id):selectionRoots();
  const stopped=()=>['failed','cancelled','canceled','interrupted'].includes(state.jobStatus);
  function hasSelectedAncestor(item){for(let index=item.parentIndex;index>=0;index=state.outline[index].parentIndex)if(state.outline[index].selected)return true;return false;}
  function selectOutlineNode(index,checked){
    const item=state.outline[index];if(!item)return;
    for(let child=index;child<item.endIndex;child++){state.outline[child].selected=checked;state.outline[child].indeterminate=false;}
    for(let parent=item.parentIndex;parent>=0;parent=state.outline[parent].parentIndex){
      const children=state.outline.filter(node=>node.parentIndex===parent);
      // A parent also contains its own introduction. Selecting all children
      // must not silently include that additional source content.
      state.outline[parent].selected=false;
      state.outline[parent].indeterminate=children.some(node=>node.selected||node.indeterminate);
    }
  }
  function restoreScope(ids){
    const selectedIds=new Set(ids);state.outline.forEach(item=>{item.selected=false;item.indeterminate=false;});
    state.outline.forEach((item,index)=>{if(selectedIds.has(item.id))for(let child=index;child<item.endIndex;child++)state.outline[child].selected=true;});
    for(let index=state.outline.length-1;index>=0;index--){const item=state.outline[index];if(item.selected||item.indeterminate){for(let parent=item.parentIndex;parent>=0;parent=state.outline[parent].parentIndex)if(!state.outline[parent].selected)state.outline[parent].indeterminate=true;}}
  }
  const btn=(label,id,primary=false)=>`<button type="button" class="btn${primary?' primary':''}" data-course-action="${id}">${label}</button>`;
  const head=(title,description,actions='')=>`<div class="page-head"><div><div class="eyebrow">CREATE · EXPLORE · TEACH</div><h1>${esc(title)}</h1><p>${esc(description)}</p></div><div class="row">${actions}</div></div>`;
  // 智慧讲解是可选步骤：老师可以直接从“生成与编辑”跳到“预览与发布”。
  // 顶部流程指示 = 用户拍板的五页 IA（除主页外）。
  // 旧文案是"上传教材/确认目录/生成与编辑/智慧讲解/预览与发布"——把"确认目录"当独立一步，
  // 但用户要的是"①导入素材（含转换与目录确认）②素材管理 ③课程编辑 ④讲解演示 ⑤预览与发布"。
  const steps=step=>`<div class="course-stepper">${['导入素材','素材管理','课程编辑','智慧讲解agent','预览与发布'].map((name,index)=>`${index?'<span class="course-step-line"></span>':''}<div class="course-step ${index===step?'active':index<step?'done':''}"><span>${index<step?'✓':index+1}</span>${name}${index===3?'<small class="course-step-optional">可选</small>':''}</div>`).join('')}</div>`;
  const moreMenu=items=>`<details class="course-more"><summary class="btn">更多操作</summary><div class="course-more-menu">${items}${activePage==='editor'?btn('学生视角预览','preview')+[['paragraph','段落'],['heading','标题'],['formula','公式'],['table','表格'],['code','代码']].map(([type,label])=>btn('插入'+label,'block-insert~'+type)).join('')+'<button type="button" class="btn" id="video-open">已有讲解导出 / Wan 素材</button>':''}</div></details>`;
  const warningView=(wordImport=false)=>{
    const warnings=visibleGenerationWarnings(state.warnings,state.generationEvidence).filter(w=>!wordImport||!(typeof w==='string'&&(/^(有 \d+ 个公式未能转成 LaTeX，|未配置本机 OMML2MML\.XSL：)/.test(w))));
    if(!warnings.length)return '';
    const {gaps,issues}=reviewFindings(state.generationEvidence);
    return `<details class="course-warnings"><summary>生成状态与提示</summary><ul>${warnings.map(warning=>`<li>${esc(typeof warning==='string'?warning:text(warning))}</li>`).join('')}</ul><div class="row">${gaps.length?btn(`查看 ${gaps.length} 项改进建议`,'review-gaps'):''}${issues.length?btn(`查看 ${issues.length} 条复核记录`,'review-issues'):''}${gaps.length||issues.length?btn('按建议优化课件','improve-course',true):''}</div></details>`;
  };
  function remember(){try{if(state.sourceDocumentId)sessionStorage.setItem(storageKey(),JSON.stringify({sourceId:state.sourceDocumentId,wordAuthoringActive:state.wordAuthoringActive,wordAuthoringJobId:state.wordAuthoringJob?.job_id||'',jobId:state.jobId,jobOperation:state.jobOperation,dryRun:state.dryRun,presetId:state.presetId,authoringRequirements:state.authoringRequirements||'',providers:state.providers,includeFullText:state.includeFullText,jobStartedAt:state.jobStartedAt,selectedNodeIds:selectionRoots(),reviewDraftJobId:state.reviewDraftJobId,completionNoticeJobId:state.completionNoticeJobId||''}));}catch{}}
  function invalidateJobRead(){wordAuthoring.stop();contextEpoch++;clearTimeout(timer);timer=null;pollRequest=null;refreshRequest=null;wordCourseRequest=null;}
  function showCompletion(){
    if(state.completedResultJobId!==state.jobId||state.jobStatus!=='succeeded'||state.jobOperation!=='qmd_to_resources'||state.completionNoticeJobId===state.jobId||!['upload','editor','review'].includes(activePage)||dialog.open)return;
    const local=state.dryRun||state.providers.qmd_to_resources==='local-deterministic',suggestions=state.generationEvidence?.delivery?.status==='editable_with_suggestions',title=local?'本地结构验证完成':suggestions?'草稿已保存，仍需修订':'课程已成功生成';
    const supplements=state.resources.filter(resource=>resource.type!=='interactive_content'||resource.template_id);
    dialog.classList.remove('course-dialog','course-preview-dialog');
    openDialog(title,`<div class="generation-success"><span class="generation-success-icon${suggestions?' generation-review-icon':''}" aria-hidden="true">${suggestions?'!':icon('check')}</span><h3>${esc(state.chapterTitle||state.fileName||'当前课程')}</h3><p>${local?'已完成本地流程检查，未调用模型生成或审核。':suggestions?'草稿已保存，但尚未通过内容复核。请处理复核意见后再作为成品使用。':state.dirty?'课程生成已完成，你正在编辑的未保存修改已保留。':'课程内容已生成并保存，可以开始检查与编辑。'}</p><div class="generation-success-facts"><span><strong>${state.blocks.length}</strong>正文内容块</span><span><strong>${supplements.length}</strong>项课程资源</span></div><p class="muted">${local?'请配置模型后再验证真实生成效果。':'当前为教师草稿；检查内容与交互后，可在“预览与发布”中发布到学生端。'}</p><div class="generation-success-actions"><button type="button" class="btn" data-completion-action="editor">继续编辑</button><button type="button" class="btn primary" data-completion-action="preview" autofocus>预览课程 →</button></div></div>`);
    dialog.classList.add('generation-success-dialog');
    dialogBody.querySelectorAll('[data-completion-action]').forEach(button=>button.onclick=async()=>{if(button.dataset.completionAction==='preview'){dialog.classList.remove('generation-success-dialog');await openStudentPreview('学生视角 · 当前草稿');}else{dialog.close();state.stage='editor';activePage='editor';location.hash='editor';render();}});
    state.completionNoticeJobId=state.jobId;remember();
  }
  function markDirty(){state.dirty=true;const label=content.querySelector('#qmd-save-state');if(label)label.textContent='有未保存修改';}
  function capture(){
    const field=(id,key)=>{const node=content.querySelector('#'+id);if(node)state[key]=node.value;};
    field('flow-course-title','courseTitle');field('flow-chapter-title','chapterTitle');field('editor-chapter-title','chapterTitle');field('flow-audience','audience');
    field('dir-new-title','dirAddTitle');
    field('authoring-requirements','authoringRequirements');
    const goals=content.querySelector('#flow-objectives,#outline-objectives,#editor-goals');if(goals)state.learningObjectives=goals.value.split(/\r?\n/).map(x=>x.trim()).filter(Boolean);
    content.querySelectorAll('[data-qmd-index]').forEach(input=>{const block=state.blocks[Number(input.dataset.qmdIndex)];if(block&&text(block.content)!==input.value){block.content=input.value;markDirty();}});
    const scope=content.querySelector('[name="course-scope"]:checked');if(scope)state.includeFullText=scope.value==='all';
    const dry=content.querySelector('#dry-run');if(dry)state.dryRun=dry.checked;
    const preset=content.querySelector('#generation-preset');if(preset)state.presetId=preset.value;
    const releasePublic=content.querySelector('#publish-public');if(releasePublic)state.releasePublic=releasePublic.checked;
    const releaseClasses=content.querySelectorAll('[data-publish-classroom]');if(releaseClasses.length)state.releaseClassroomIds=[...releaseClasses].filter(input=>input.checked).map(input=>input.value);
    content.querySelectorAll('[data-outline-index]').forEach(input=>{const node=state.outline[Number(input.dataset.outlineIndex)];if(node&&!input.disabled)node.selected=input.checked;});
  }
  function normalizeOutline(data){
    const result=[];const add=(items)=>items.forEach((item,index)=>{result.push({id:item.id||item.node_id||item.chapter_id||`chapter-${index}`,title:item.title||item.name||'未命名章节',level:Number(item.level??item.depth??0),selected:item.selected!==false,source_anchor:item.source_anchor||'',block_ids:item.block_ids||item.source_block_ids||[]});if(item.children?.length)add(item.children);});
    add(data?.chapters||data?.outline||data?.directory||data?.items||[]);
    const parents=[];result.forEach((item,index)=>{while(parents.length&&result[parents.at(-1)].level>=item.level)result[parents.pop()].endIndex=index;item.parentIndex=parents.at(-1)??-1;item.endIndex=result.length;item.indeterminate=false;parents.push(index);});return result;
  }
  function outlineSourceLabel(item){
    if(item.added)return '教师新增';
    const anchor=String(item.source_anchor||'');
    const paragraph=/:p(\d+)(?::heading)?$/.exec(anchor);
    if(paragraph)return `原文第 ${paragraph[1]} 段`;
    const line=/:line(\d+)$/.exec(anchor);
    if(line)return `原文第 ${line[1]} 行`;
    return '教材原文';
  }
  // ── 目录编辑（T2.5）───────────────────────────────────────────────
  // 编辑先在本地算出结果让教师立即看到，只有点「应用目录修改」才写回服务器；
  // 因此勾选与编辑过程中不产生任何自动请求。outlineSource 始终是服务器给的最新目录。
  const emptyDirectoryEdit=()=>({renames:{},levels:{},removed:[],added:[]});
  function directoryEditPending(){
    const edit=state.directoryEdit||emptyDirectoryEdit();
    return Boolean(Object.keys(edit.renames).length||Object.keys(edit.levels).length
      ||edit.removed.length||edit.added.length);
  }
  function directoryEditCount(){
    const edit=state.directoryEdit||emptyDirectoryEdit();
    return Object.keys(edit.renames).length+Object.keys(edit.levels).length+edit.removed.length+edit.added.length;
  }
  function applyDirectoryEditLocally(source,edit){
    const renames=edit.renames||{},levels=edit.levels||{},removed=new Set(edit.removed||[]);
    const gone=index=>{for(let cursor=index;cursor>=0;cursor=source[cursor].parentIndex)if(removed.has(source[cursor].id))return true;return false;};
    const items=[];
    source.forEach((item,index)=>{if(removed.has(item.id)||gone(index))return;
      items.push({...item,title:renames[item.id]??item.title,level:levels[item.id]??item.level});});
    (edit.added||[]).forEach(addition=>{
      const parentIndex=addition.parent_id?items.findIndex(item=>item.id===addition.parent_id):-1;
      const node={id:addition.id||`local:${addition.title}`,title:addition.title,
        level:parentIndex>=0?items[parentIndex].level+1:0,selected:true,indeterminate:false,
        source_anchor:'teacher',added:true};
      if(parentIndex<0){items.push(node);return;}
      // 插到父级子树内容的末尾，而不是整份目录的末尾。
      let end=parentIndex+1;while(end<items.length&&items[end].level>items[parentIndex].level)end++;
      items.splice(end,0,node);
    });
    const parents=[];
    items.forEach((item,index)=>{
      while(parents.length&&items[parents.at(-1)].level>=item.level)items[parents.pop()].endIndex=index;
      item.parentIndex=parents.at(-1)??-1;item.endIndex=items.length;parents.push(index);
    });
    return items;
  }
  function rebuildOutline(){
    const previous=new Map(state.outline.map(item=>[item.id,item]));
    state.outline=applyDirectoryEditLocally(state.outlineSource,state.directoryEdit||emptyDirectoryEdit())
      .map(item=>{const old=previous.get(item.id);return old?{...item,selected:old.selected,indeterminate:old.indeterminate}:item;});
  }
  function mutateDirectoryEdit(mutator){
    capture();
    const edit=state.directoryEdit||emptyDirectoryEdit();
    const draft={renames:{...edit.renames},levels:{...edit.levels},removed:[...edit.removed],added:[...(edit.added||[])]};
    mutator(draft);invalidateEstimate();state.directoryEdit=draft;rebuildOutline();remember();render();
  }
  function applyRename(id,value){
    const title=String(value??'').trim();if(!title)return;
    mutateDirectoryEdit(edit=>{edit.renames[id]=title;});
  }
  function promptAddNode(parentId){
    // 新增走内联输入：先在行上点「＋」选定父级，再填标题点「新增小节」。
    capture();state.dirAddParent=parentId||null;remember();render();
    notify(parentId?'已选定父级，填写标题后点「新增小节」。':'已切换为新增根级小节，填写标题后点「新增小节」。');
  }
  function confirmAddNode(){
    capture();
    const title=String(state.dirAddTitle||'').trim();
    if(!title){notify('请先填写新小节标题。',true);return;}
    mutateDirectoryEdit(edit=>{edit.added.push({title,parent_id:state.dirAddParent||null});});
    state.dirAddTitle='';render();
    notify('已加入待应用的目录修改，点「应用目录修改」后生效。');
  }
  async function applyDirectoryEdit(){
    if(!directoryEditPending()){notify('没有待应用的目录修改。');return;}
    if(!state.sourceDocumentId)throw new Error('缺少教材版本。');
    const edit=state.directoryEdit||emptyDirectoryEdit();
    invalidateEstimate();
    const output=await api('/source-documents/'+encode(state.sourceDocumentId)+'/directory-edit',
      {method:'PUT',body:{renames:edit.renames,levels:edit.levels,removed:edit.removed,
        added:edit.added.map(item=>({title:item.title,parent_id:item.parent_id}))}});
    state.outlineSource=output.outline||[];
    state.directoryEdit=emptyDirectoryEdit();
    rebuildOutline();remember();render();
    notify('目录修改已应用；确认目录时会按修改后的结构生成。');
  }
  async function directoryAction(action){
  if(action==='dir-expand-all'){state.outlineCollapsed={};render();return;}
  if(action==='dir-collapse-all'){state.outline.forEach((item,index)=>{if(outlineHasChildren(index))state.outlineCollapsed[item.id]=true;});render();return;}
  const dirCollapse=/^dir-collapse~(.+)$/.exec(action);
  if(dirCollapse){state.outlineCollapsed[dirCollapse[1]]=!state.outlineCollapsed[dirCollapse[1]];render();return;}
    const level=/^dir-level~(.+)~(-?\d+)$/.exec(action);
    if(level){
      const item=state.outline.find(entry=>entry.id===level[1]);if(!item)return;
      const next=Math.max(0,Math.min(8,item.level+Number(level[2])));
      mutateDirectoryEdit(edit=>{edit.levels[level[1]]=next;});
      return;
    }
    const remove=/^dir-delete~(.+)$/.exec(action);
    if(remove){
      const index=state.outline.findIndex(entry=>entry.id===remove[1]);const item=state.outline[index];
      if(!item)return;
      const descendants=Math.max(0,item.endIndex-index-1);
      openDialog('删除小节',`<p>将删除「${esc(item.title)}」${descendants?`及其下属 ${descendants} 个标题`:''}。<strong>下属正文不会丢失</strong>，会并入上一级小节。</p><div class="form-actions"><button type="button" class="btn" data-dialog-close>取消</button><button type="button" class="btn primary" id="dir-delete-confirm">确认删除</button></div>`);
      document.querySelector('#dir-delete-confirm').onclick=()=>{dialog.close();
        mutateDirectoryEdit(edit=>{if(!edit.removed.includes(remove[1]))edit.removed.push(remove[1]);});};
      return;
    }
    const add=/^dir-add~(.+)$/.exec(action);
    if(add){promptAddNode(add[1]);return;}
    if(action==='dir-add-root'){promptAddNode(null);return;}
    if(action==='dir-add-confirm'){confirmAddNode();return;}
    if(action==='dir-reset'){mutateDirectoryEdit(edit=>{edit.renames={};edit.levels={};edit.removed=[];edit.added=[];});state.dirAddParent=null;state.dirAddTitle='';render();return;}
    if(action==='dir-apply'){await applyDirectoryEdit();return;}
  }
  function directoryEditBanner(){
    const parent=state.dirAddParent?state.outline.find(item=>item.id===state.dirAddParent):null;
    const label=parent?`新小节将作为「${esc(parent.title)}」的子小节`:'新小节将作为根级小节追加';
    return `<div class="directory-add"><input id="dir-new-title" maxlength="200" placeholder="新小节标题" value="${esc(state.dirAddTitle||'')}"><button type="button" class="btn" data-course-action="dir-add-confirm">新增小节</button><button type="button" class="btn" data-course-action="dir-add-root">改为根级</button><span class="muted">${label}；在任意行点「＋」可切换父级</span></div>`;
  }
  function directoryEditNotice(){
    if(!directoryEditPending())return '';
    return `<div class="course-warnings directory-edit-notice"><strong>有 ${directoryEditCount()} 处目录修改尚未应用</strong><p>应用后才会写回服务器，并进入确认快照。未应用前不会影响已保存的目录。</p><div class="row">${btn('应用目录修改','dir-apply',true)}${btn('撤销全部修改','dir-reset')}</div></div>`;
  }
  function normalizeOutput(data,{preserveDirty=false}={}){
    const output=data.result||data.output||data,qmd=typeof output.qmd==='object'?output.qmd:null;
    if(Object.hasOwn(output,'word_site'))state.wordSite=output.word_site;
    if(Array.isArray(output.prerequisite_blocks))state.prerequisiteBlocks=output.prerequisite_blocks;
    if(output.review_draft_job_id)state.reviewDraftJobId=output.review_draft_job_id;
    if(!preserveDirty||!state.dirty){
      if(output.qmd_text)state.qmd=output.qmd_text;
      else if(typeof output.qmd==='string')state.qmd=output.qmd;
      const blocks=qmd?.blocks||output.blocks;
      if(Array.isArray(blocks))state.blocks=blocks.map(block=>({...block,id:block.id||block.block_id,type:block.type||block.block_type,source_refs:block.source_refs||block.source_anchor||[],structured:typeof block.content==='object',content:block.content}));
      if(qmd){state.courseTitle=qmd.course_title||state.courseTitle;state.chapterTitle=qmd.chapter_title||state.chapterTitle;state.audience=qmd.audience||state.audience;state.learningObjectives=qmd.learning_objectives||state.learningObjectives;}
    }
    const resources=Array.isArray(output.resources)?output.resources:output.resources?.resources;
    if(resources)state.resources=resources;
    const evidence=output.generation_evidence||output.resources?.generation_evidence;
    if(evidence&&typeof evidence==='object'){state.generationEvidence={...evidence};if(evidence.review_draft?.job_id)state.reviewDraftJobId=evidence.review_draft.job_id;}
    const evidenceKeys=['pipeline_version','design_blueprint','execution_report','review_report','final_review_report','revision_report'];
    for(const key of evidenceKeys)if(Object.hasOwn(output,key))state.generationEvidence={...(state.generationEvidence||{}),[key]:output[key]};
    state.headRevisionId=output.head_revision_id||output.qmd_revision_id||output.revision_id||state.headRevisionId;
    state.resourceRevisionId=output.resource_revision_id||state.resourceRevisionId;
    if(output.providers)state.providers={...state.providers,...output.providers};
    if(typeof output.dry_run==='boolean')state.dryRun=output.dry_run;
    const warnings=[...(output.warnings||[]),...(output.resource_warnings||[]),...(output.resources?.warnings||[]),...(qmd?.warnings||[])];
    if(resources||Object.hasOwn(output,'warnings')||Object.hasOwn(output,'resource_warnings'))state.warnings=[...new Set(warnings.map(text))];
    else if(warnings.length)state.warnings=[...new Set([...state.warnings,...warnings.map(text)])];
  }
  function shortRevision(value){
    const text=String(value||'');
    if(!text)return '—';
    return text.length>16?text.slice(0,10)+'…'+text.slice(-4):text;
  }
  function sourceStatusText(source){
    const labels={parsed:'待确认目录',directory_confirmed:'目录已确认',qmd_ready:'正文已生成',resources_ready:'课程资源已就绪',resources_review_draft:'审核草稿待处理'};
    return labels[source.status]||'已保存';
  }
  function sourceList(){return `<section class="panel recent-sources"><div class="panel-heading"><div><h2>最近导入</h2><p class="panel-heading-note">选择教材后继续编辑，或进入发布检查更新学生端版本。</p></div>${btn('刷新列表','sources-refresh')}</div><div class="panel-body">${sources.length?sources.map(source=>{const id=source.source_document_id||source.id,pub=sourcePublications.get(id)||source.publication,old=pub?.status==='published'&&pub.interactive_ready===false,action=pub?.status==='published'?(old?'更新发布版本':'打开发布检查'):(source.status==='resources_review_draft'?'查看审核草稿':'继续编辑');return `<button type="button" class="source-resume${pub?.status==='published'?' has-publication':''}" data-source-id="${esc(id)}"><span class="source-resume-copy"><strong>${esc(source.filename||source.source_document?.filename||'教材')}</strong><small>${esc(sourceStatusText(source))}${pub?.status==='published'?' · '+(old?'学生端为旧版本':'已发布到学生端'):''}</small></span><span class="source-resume-action${old?' needs-update':''}">${action} →</span></button>`;}).join(''):'<p class="muted">导入的教材会在这里保留，可以继续编辑。</p>'}</div></section>`;}
  const generationReady=()=>Boolean(capabilities&&(capabilities.default_pipeline_version||capabilities.pipeline_version)===pipelineVersion&&(capabilities.resource_generation_ready??capabilities.ready)&&(capabilities.qmd_generation_ready??capabilities.ready));
  // 交互资源概览（编辑页顶部）：教师最常问"交互件在哪、有几个、怎么来的"。
  // 生成完要在一页很长的内容里翻，等于看不见 —— 这里给一行摘要 + 模板分布。
  function resourceSummaryPanel(){
    if(activePage!=='editor')return '';
    const resources=Array.isArray(state.resources)?state.resources:[];
    if(!resources.length)return '';
    const byTemplate={};
    resources.forEach(resource=>{const key=resource.template_id||resource.type||'其他';byTemplate[key]=(byTemplate[key]||0)+1;});
    const names={'forecast-lab-v1':'预测实验','regression-lab-v1':'回归实验','text-analysis-lab-v1':'文本分析实验',
                 'sir-v1':'传染病模型实验','chart-v1':'图表','quiz':'测验','interactive_content':'正文内容'};
    const parts=Object.entries(byTemplate).map(([key,count])=>`${names[key]||key}×${count}`).join(' · ');
    const pending=resources.filter(resource=>resource.needs_review).length;
    return `<section class="panel resource-summary" aria-label="课程资源概览"><div class="panel-body"><strong>课程资源</strong><p class="muted">${esc(parts)}${pending?` · ${pending} 项待确认`:''}</p></div></section>`;
  }
  function capabilityPanel(){
    if(isWordSource()&&(state.stage==='outline'||state.wordAuthoringActive)){wordAuthoring.ensureCapabilities();return wordAuthoring.capabilityPanel();}
    const ready=generationReady();
    const body=`<div class="panel-body"><div class="between"><strong>${ready?'模型服务已就绪':'模型服务待配置'}</strong>${btn('刷新服务状态','capabilities-refresh')}</div><p class="muted">${capabilityError?esc(capabilityError):capabilities?`模型由 <strong>教学智能体统一调度</strong> · ${ready?'已就绪':'待运维配置'}`:'正在检查生成服务。'}${!ready?' 完成服务器模型配置后可生成；已有课程仍可编辑、预览和导出。':' 配置检查不代表模型网络连通性验证。'}</p>${activePage==='editor'?authoringField():''}</div>`;
    return activePage==='editor'?`<details class="panel generation-readiness generation-settings"${!ready?' open':''}><summary>制作设置<span class="muted">${ready?'服务已就绪':'服务待配置'}</span></summary>${body}</details>`:`<section class="panel generation-readiness">${body}</section>`;
  }
  async function checkCapabilities(){try{capabilities=await api('/generation-capabilities');capabilityError='';if(!state.presetId)state.presetId=(capabilities&&capabilities.default_preset_id)||'';}catch{capabilities=null;capabilityError='暂时无法检查生成服务，请刷新状态后重试。';}}
  async function requireGenerationReady(){if(state.dryRun)return;await checkCapabilities();if(!generationReady()){render();throw new Error(capabilityError||'模型服务尚未就绪，请完成服务器模型配置并刷新服务状态。');}}
  function scopeSummary(useJob=false){
    const scope=useJob?state.jobScope:null,full=scope?.include_full_text??state.includeFullText,roots=selectionRoots();
    const titles=Array.isArray(scope?.selected_titles)?scope.selected_titles:state.outline.filter(item=>roots.includes(item.id)).map(item=>item.title);
    const allChapter=!full&&state.outline.some((item,index)=>item.parentIndex===-1&&item.level===0&&item.endIndex>index+1&&roots.includes(item.id));
    const count=Number.isInteger(scope?.selected_block_count)?`${scope.selected_block_count} 个正文内容块${Number.isInteger(scope.total_source_block_count)?` / 原文共 ${scope.total_source_block_count} 块`:''}`:'';
    const isQmd=useJob&&state.jobOperation==='word_to_qmd',hasTextPlan=Number.isInteger(scope?.text_block_count)&&Number.isInteger(scope?.preserved_block_count);
    const plan=isQmd&&Number.isInteger(scope?.total_batches)?`<p>QMD 转换计划：${scope.total_batches} 批${Number.isInteger(scope.model_batches)?` · 其中 ${scope.model_batches} 批含需整理正文`:''}${Number.isInteger(scope.input_chars)?` · ${hasTextPlan?'正文输入':'输入结构'}约 ${scope.input_chars.toLocaleString('zh-CN')} 字符（非 token 数）`:''}</p>`:'';
    const handling=isQmd&&hasTextPlan?`<p>${state.dryRun?`正文 ${scope.text_block_count} 块仅作本地验证`:`智能整理正文 ${scope.text_block_count} 块`}；结构内容 ${scope.preserved_block_count} 块在本地保留，不交给模型改写。</p>`:'';
    return `<div class="hint" id="generation-scope"><strong>${useJob?'本任务已确认范围':'本次生成范围'}：</strong>${full?'完整教材':titles.length?titles.map(esc).join('；'):'尚未选择小节'}${count?`<p>${esc(count)}</p>`:''}${plan}${handling}${allChapter?'<p role="alert"><strong>整章标题已勾选，包含全部子小节。</strong>如只需部分小节，请清空勾选后重新选择目标小节。</p>':''}${!full&&titles.length?'<p>包含所选标题下的全部子小节；半选父标题表示仅选择其中的小节，不会额外包含父级正文。</p>':''}</div>`;
  }
  // 确认目录之前就能看到的代价估算。精确的部分（块数/批数/字符数）来自后端本地计算，
  // 不确定的部分（调用次数、token、费用）只给区间，并把假设一并列出。
  // 由教师显式点击触发：目录页不做任何自动请求，也不排定时器。
  let estimateToken=0;
  function scopeSignature(){return JSON.stringify({full:state.includeFullText,ids:state.includeFullText?[]:selected()});}
  function currentEstimate(){const estimate=state.estimate;return estimate&&estimate.signature===scopeSignature()?estimate:null;}
  function invalidateEstimate(){estimateToken++;state.estimate=null;}
  function wordScopePreview(){
    const estimate=currentEstimate(),title='<strong>核对实际范围：</strong>';
    if(estimate?.loading)return `<div class="hint" id="word-scope-preview">${title}正在读取教材范围…</div>`;
    if(estimate?.error)return `<div class="hint" id="word-scope-preview" role="alert">${title}<p>${esc(estimate.error)}</p><p>请先处理范围问题，再重新核对并开始制作。</p>${btn('重新核对实际范围','estimate')}</div>`;
    const scope=estimate?.scope;
    if(scope){
      const titles=Array.isArray(scope.selected_titles)?scope.selected_titles:[],ranges=Array.isArray(scope.ranges)?scope.ranges:[];
      const boundaries=ranges.map(range=>range.next_heading_title?`<p>结束于 ${esc(range.next_heading_title)} 之前（不包含该小节）</p>`:'<p>范围延续至教材末尾。</p>').join('');
      return `<div class="hint" id="word-scope-preview">${title}<p>${scope.include_full_text?'完整教材':titles.length?titles.map(esc).join('；'):'未返回所选小节标题'}</p>${Number.isInteger(scope.selected_block_count)?`<p>${scope.selected_block_count.toLocaleString('zh-CN')} 个正文内容块</p>`:''}${boundaries}${btn('重新核对实际范围','estimate')}</div>`;
    }
    return state.includeFullText||!selected().length?'':btn('核对实际范围','estimate');
  }
  function estimateView(){
    const estimate=currentEstimate();
    if(estimate&&estimate.loading)return '<div class="hint" id="scope-estimate"><strong>本次生成的代价：</strong>正在估算…</div>';
    if(estimate&&estimate.error)return `<div class="hint" id="scope-estimate"><strong>本次生成的代价：</strong>暂时无法估算（${esc(estimate.error)}）；这不影响确认与生成。${btn('重新估算','estimate')}</div>`;
    if(estimate){
      const scope=estimate.scope||{},plan=estimate.estimate||{},calls=plan.model_calls||{},cost=plan.cost||{},tokens=plan.tokens||{};
      const num=value=>Number(value||0).toLocaleString('zh-CN');
      const costText=cost.configured?`${esc(cost.currency||'CNY')} ${num(cost.min)} – ${num(cost.max)} 元`:'未配置单价表（服务端可设 MODEL_PRICE_TABLE_PATH）';
      const tokenText=Array.isArray(tokens.input)?` · 输入 ${num(tokens.input[0])}–${num(tokens.input[1])} / 输出 ${num(tokens.output[0])}–${num(tokens.output[1])} tokens`:'';
      return `<div class="hint" id="scope-estimate"><strong>本次生成的代价：</strong><p>${num(scope.selected_block_count)} 个内容块 · ${num(scope.total_batches)} 批（其中 ${num(scope.model_batches)} 批需调用模型）· 输入结构约 ${num(scope.input_chars)} 字符</p><p>预计模型调用 <strong>${num(calls.min)}–${num(calls.max)} 次</strong>${tokenText}</p><p>费用区间：<strong>${costText}</strong></p><details><summary>估算依据（${(plan.assumptions||[]).length} 条）</summary><ul>${(plan.assumptions||[]).map(item=>`<li>${esc(item)}</li>`).join('')}</ul></details></div>`;
    }
    if(!state.includeFullText&&!selected().length)return '<div class="hint" id="scope-estimate"><strong>本次生成的代价：</strong>尚未选择小节，暂不估算。</div>';
    return `<div class="hint" id="scope-estimate"><strong>本次生成的代价：</strong><p>生成前可以先估算范围与费用——只做本地计算，不调用模型，也不冻结目录范围。</p>${btn('估算本次生成代价','estimate')}</div>`;
  }
  async function refreshEstimate(){
    if(activePage!=='upload'||state.stage!=='outline'||!state.sourceDocumentId)return;
    capture();
    if(directoryEditPending())throw new Error('还有未应用的目录修改，请先点「应用目录修改」再核对范围。');
    if(!state.includeFullText&&!selected().length)throw new Error('请至少选择一个小节，或选择完整教材。');
    const signature=scopeSignature(),token=++estimateToken,epoch=contextEpoch,sourceId=state.sourceDocumentId,version=state.sourceVersionId;
    const current=()=>token===estimateToken&&epoch===contextEpoch&&sourceId===state.sourceDocumentId&&version===state.sourceVersionId&&signature===scopeSignature();
    state.estimate={loading:true,signature};render();
    try{
      const output=await api('/source-documents/'+encode(sourceId)+'/generation-estimate',{method:'POST',body:{chapter_ids:selected(),include_full_text:state.includeFullText}});
      if(!current())return;
      state.estimate={...output,signature};
    }catch(error){
      if(!current())return;
      state.estimate={error:error.message,signature};
    }
    capture();render();
  }
  function onboardingStrip(){
  const steps=[['01','导入教材','上传 Word / PDF'],['02','确认目录','勾选生成范围'],['03','制作教学网页','检查内容与实验'],['04','智慧讲解agent','可选制作讲解或视频'],['05','预览与发布','发布到班级']];
  return `<div class="jinke-onboarding" aria-label="使用流程"><span class="jinke-onboarding-lead">第一次使用？按这五步完成第一门课</span><div class="jinke-onboarding-steps">${steps.map(([num,title,desc],index)=>`<span class="jinke-onboarding-step${index===0?' current':''}"><b>${num}</b><span><strong>${title}</strong><small>${desc}</small></span></span>${index<steps.length-1?'<i aria-hidden="true">→</i>':''}`).join('')}</div></div>`;
}
function uploadPage(){
    return head('从一份教材，开始一堂新的课。','上传 Word 或 PDF，核对章节范围和教学对象，制作课程资源。')+onboardingStrip()+importProgressView()+`<div class="import-grid"><section class="panel"><div class="panel-heading"><h2>上传你的教材</h2><span class="tag">.docx · .doc · PDF</span></div><div class="panel-body"><div class="upload-dropzone" id="source-dropzone"><span class="upload-large-icon">${icon('upload')}</span><h3>${esc(state.file?.name||'把教材放在这里')}</h3><p>拖放教材文件，或从电脑中选择</p><label class="btn primary" for="source-file-input">${icon('plus')}选择教材文件</label><input type="file" id="source-file-input" accept=".docx,.doc,.pdf" hidden></div><p class="muted import-note">支持可提取文字的 PDF；<strong>纯扫描页要在平台上排队识别</strong>（确认目录页有「排进识别队列」）—— 识别文本可用于整理，<strong>公式仍需你复核</strong>。旧版 .doc 由服务器用 LibreOffice 转换后解析（服务器需装 LibreOffice）。</p><div class="import-capabilities"><span>${icon('book')}清晰目录</span><span>${icon('flask')}参数实验</span><span>${icon('check')}随堂测验</span></div></div></section><aside class="panel"><div class="panel-heading"><h2>设定这堂课</h2></div><div class="panel-body import-form"><label>课程名称<input id="flow-course-title" value="${esc(state.courseTitle)}" maxlength="200"></label><label>章标题<input id="flow-chapter-title" value="${esc(state.chapterTitle)}" maxlength="200" placeholder="上传后按教材标题填写"></label><label>教学对象<select id="flow-audience">${['本科生 · 入门','本科生 · 进阶','研究生'].map(value=>`<option${state.audience===value?' selected':''}>${value}</option>`).join('')}</select></label><label>本章学习目标<textarea id="flow-objectives" rows="5">${esc(state.learningObjectives.join('\n'))}</textarea></label><p class="muted">按确认范围生成互动教材、实验和测验。讲解功能由教师在内容完成后按需添加。</p></div></aside></div><div class="actions-bottom"><span class="note-inline">${icon('shield')}确认目录后，才开始调用模型。</span><button type="button" class="btn primary" data-course-action="upload" ${state.file?'':'disabled'}>上传并解析目录 →</button></div>${sourceList()}`;
  }
  // T1.4 问题页清单：此前只有一句自由文本警告，而且接口连 summary 都没返回，
  // 教师看不到"哪几页没进来、后果是什么"。
  function ocrPagesView(){
    const pages=Array.isArray(state.ocrPages)?state.ocrPages:[];if(!pages.length)return '';
    const info=state.ocrQueue,busy=Boolean(state.ocrQueueBusy),note=(info&&info.formula_note)||'识别文本可用于整理；公式仍需教师复核。';
    const status=info&&info.completed
      ? `已出识别结果：第 ${(info.recognized_pages||[]).join('、')||'—'} 页。${esc(note)}核对后再并入课件。`
      : info&&info.queued
        ? `已排队。在服务器上运行 <code>${esc(info.worker_command||'python tools/ocr_worker.py')}</code> 开始识别；完成后回到本页刷新状态。`
        : '这些页目前<strong>不会出现在课件里</strong>。可以排进识别队列，识别完由你复核后再并入。';
    return `<section class="panel ocr-pages" id="ocr-panel" role="status"><div class="panel-body"><strong>${pages.length} 页没有可提取文字</strong><p class="muted">第 ${pages.join('、')} 页是扫描页。${status}</p><p class="row">${info&&info.completed?`<button class="btn" id="ocr-apply" ${busy?'disabled':''}>并入课件</button>`:`<button class="btn" id="ocr-enqueue" ${busy?'disabled':''}>${busy?'正在排队…':'排进识别队列'}</button>`}<span class="muted">识别由你在服务器上执行；平台不自动扫描、也不自动改写正文。</span></p></section>`;
  }
  // 把识别结果**并回教材**（只追加、不覆盖、幂等）——由教师确认后触发。
  async function applyOcr(){
    if(state.ocrQueueBusy||!state.sourceDocumentId)return;
    state.ocrQueueBusy=true;render();
    try{
      const output=await api('/source-documents/'+encode(state.sourceDocumentId)+'/ocr-queue/apply',{method:'POST'});
      const added=Number(output?.added_blocks)||0;
      notify(added?`已并入 ${added} 个识别块（第 ${(output.pages||[]).join('、')} 页）。重新生成课件即可包含这些页；公式请在编辑页复核。`:'没有新的识别块可并入（可能是重复操作）。');
      await loadOcrQueue(true);
    }catch(error){
      notify(error&&error.message?error.message:'并入失败，请稍后重试。',true);
    }
    state.ocrQueueBusy=false;render();
  }
  // ②页原先从不请求能力目录，所以"生成预设"选择器在真实界面里不会出现。
  // 这里在渲染②页时补一次（失败也不循环重试）。
  function ensurePresetCapabilities(){
    if(isWordSource()){wordAuthoring.ensureCapabilities();return;}
    if(capabilities||capabilityError||ensuringCapabilities)return;
    ensuringCapabilities=true;
    checkCapabilities().then(()=>{ensuringCapabilities=false;if(activePage==='upload'&&state.stage==='outline')render();}).catch(()=>{ensuringCapabilities=false;});
  }
  // 生成预设（T2.6 / §2.9 F4）：教学对象 / 资源数量 / 难度。
  // 刻意**不进**冻结快照（DirectoryConfirmation）——它只影响 ③ 的规划；放进冻结快照
  // 会让"换个预设"变成一次教材版本变更，从而触发版本冲突与重新确认。
  function presetField(){
    if(isWordSource())return authoringField();
    const presets=Array.isArray(capabilities?.generation_presets)?capabilities.generation_presets:[];
    if(!presets.length)return authoringField();
    const chosen=presets.find(item=>item.id===state.presetId)||presets[0];
    const target=chosen.resource_target||{};
    return `<label>生成预设<select id="generation-preset">${presets.map(item=>`<option value="${esc(item.id)}"${item.id===chosen.id?' selected':''}>${esc(item.label)}</option>`).join('')}</select></label><p class="muted">目标 ${Number(target.min)||0}–${Number(target.max)||0} 项互动 · 教学对象「${esc(chosen.audience||'')}」 · 难度 ${esc(chosen.difficulty||'')}${chosen.notes?` · ${esc(chosen.notes)}`:''}</p>`+authoringField();
  }
  function authoringField(){return `<label class="authoring-brief">课件制作要求（可选）<textarea id="authoring-requirements" rows="3" maxlength="2000" placeholder="例如：面向本科生，用企业经营案例引入；每节先解释概念，再做参数对照，突出计算步骤和易错点。">${esc(state.authoringRequirements||'')}</textarea></label>`;}
  function outlineHasChildren(index){
  const item=state.outline[index],next=state.outline[index+1];
  return Boolean(item&&next&&Number(next.level)>Number(item.level));
}
function outlineHidden(index){
  let level=Number(state.outline[index]?.level)||0;
  for(let cursor=index-1;cursor>=0;cursor--){
    const node=state.outline[cursor];
    if(Number(node.level)<level){
      if(state.outlineCollapsed[node.id])return true;
      level=Number(node.level);
    }
  }
  return false;
}
function outlinePage(){
    ensurePresetCapabilities();
    return head('确认章节与教学结构',state.fileName,btn('导入另一份教材','new'))+steps(0)+warningView(isWordSource())+ocrPagesView()+`<div class="outline-grid"><section class="panel"><div class="panel-heading"><h2>解析出的目录</h2><span class="tag">${state.outline.length} 个节点</span><span class="grow"></span><button type="button" class="btn small" data-course-action="dir-expand-all">全部展开</button><button type="button" class="btn small" data-course-action="dir-collapse-all">全部收起</button></div><div class="panel-body"><fieldset class="course-scope"><legend>本次生成范围</legend><label class="course-check"><input type="radio" name="course-scope" value="all"${state.includeFullText?' checked':''}>完整教材</label><label class="course-check"><input type="radio" name="course-scope" value="selected"${!state.includeFullText?' checked':''}${!state.outline.length?' disabled':''}>只生成勾选的小节</label></fieldset>${isWordSource()?wordScopePreview():scopeSummary()+estimateView()}${directoryEditNotice()}${!state.includeFullText?btn('清空勾选','scope-clear'):''}${directoryEditBanner()}<div class="source-outline">${state.outline.length?state.outline.map((item,index)=>`<div class="outline-row${state.includeFullText||item.selected||item.indeterminate?' selected':''}${item.added?' teacher-added':''}${outlineHidden(index)?' outline-hidden':''}" style="padding-left:${Math.min(40,Number(item.level)*14)}px">${outlineHasChildren(index)?`<button type="button" class="outline-toggle" data-course-action="dir-collapse~${esc(item.id)}" aria-label="${state.outlineCollapsed[item.id]?'展开子小节':'收起子小节'}" aria-expanded="${!state.outlineCollapsed[item.id]}">${state.outlineCollapsed[item.id]?'▸':'▾'}</button>`:'<span class="outline-toggle placeholder" aria-hidden="true"></span>'}<span class="course-check"><input type="checkbox" data-outline-index="${index}" aria-label="选择 ${esc(item.title)}" aria-checked="${state.includeFullText||item.selected?'true':item.indeterminate?'mixed':'false'}"${state.includeFullText||item.selected?' checked':''}${state.includeFullText?' disabled':''}></span><input class="outline-rename" data-dir-rename="${esc(item.id)}" value="${esc(item.title)}" maxlength="200" aria-label="小节标题 ${index+1}"><span class="muted outline-meta">${esc(outlineSourceLabel(item))}</span><span class="outline-tools"><button type="button" class="btn small" data-course-action="dir-level~${esc(item.id)}~-1" title="提升一级" aria-label="提升一级">↑</button><button type="button" class="btn small" data-course-action="dir-level~${esc(item.id)}~1" title="降低一级" aria-label="降低一级">↓</button>${item.added?'':`<button type="button" class="btn small" data-course-action="dir-add~${esc(item.id)}" title="新增子小节" aria-label="新增子小节">＋</button>`}<button type="button" class="btn small" data-course-action="dir-delete~${esc(item.id)}" title="删除小节" aria-label="删除小节">✕</button></span></div>`).join(''):'<p class="muted">未识别到标题，将按全文段落生成。</p>'}</div></div></section><aside class="panel"><div class="panel-heading"><h2>课程信息</h2></div><div class="panel-body import-form"><label>课程名称<input id="flow-course-title" value="${esc(state.courseTitle)}" maxlength="200"></label><label>章标题<input id="flow-chapter-title" value="${esc(state.chapterTitle)}" maxlength="200"></label>${isWordSource()?`<label>教学对象<select id="flow-audience">${['本科生 · 入门','本科生 · 进阶','研究生'].map(value=>`<option${state.audience===value?' selected':''}>${value}</option>`).join('')}</select></label>`:''}${presetField()}<label>学习目标<textarea id="outline-objectives" rows="6">${esc(state.learningObjectives.join('\n'))}</textarea></label>${isWordSource()?'':`<details><summary>开发验收选项</summary><label class="course-check"><input id="dry-run" type="checkbox" ${state.dryRun?'checked':''}>本地结构验证（不调用模型）</label><p class="muted">此选项只检查流程与格式，产物不代表模型生成效果。</p></details>`}</div></aside></div><div class="actions-bottom"><span class="note-inline">${isWordSource()?'确认后固定范围，由教学智能体制作并审核。':'确认后固定范围；先转换教材格式，再自动生成交互与测验。'}</span>${btn(isWordSource()?(state.includeFullText?'确认全文并制作教案':'确认所选小节并制作教案'):(state.includeFullText?'确认全文并转换、生成':'确认所选小节并转换、生成'),'confirm',true)}</div>`;
  }
  // 只讲**产品语言**：教师不需要看到底层模型名（那是运维配置，落在任务证据里）。
  // 用户明确问过"怎么还有 gpt？" —— 界面就不该出现模型名。
  function providerDescription(){const rows=Object.entries(state.providers);return rows.length?rows.map(([operation,provider])=>`${operation==='word_to_qmd'?'结构化转换':'课程资源'}：${provider==='local-deterministic'?'本地验证（未调用模型）':'已完成'}`).join('；'):'尚未调用模型';}
  function jobRenderKey(){
    return [state.stage,state.jobStatus,state.jobStage,state.jobStageLabel,state.jobProgress,state.jobTotalItems,
      state.jobCompletedItems,state.jobError,state.jobErrorCode,state.jobPollError,state.jobCancelRequested?1:0,
      state.candidateAvailable?1:0,state.jobRefreshMessage,state.jobPollFailures,state.jobProviderRetry?1:0,
      state.reviewDraftJobId,state.jobRestoredJobId].join('|');
  }
  function receiveJobProgress(job){
    if(!state.jobStartedAt){const raw=job.created_at||job.started_at;const parsed=raw?Date.parse(raw):NaN;state.jobStartedAt=Number.isFinite(parsed)?parsed:Date.now();}

    state.candidateAvailable=job.candidate_available===true;
    state.jobCancelRequested=job.cancel_requested===true;
    state.jobErrorCode=job.error_code||'';
    state.jobErrorDetails=job.error_details&&typeof job.error_details==='object'?job.error_details:null;
    state.jobPollError='';
    state.jobProviderRetry=job.provider_retry&&typeof job.provider_retry==='object'?job.provider_retry:null;
    if(job.generation_scope&&typeof job.generation_scope==='object')state.jobScope=job.generation_scope;
    if(typeof job.stage==='string'&&job.stage!==state.jobStage){
      state.jobStage=job.stage;state.jobStageLabel='';state.jobProgress=null;state.jobCompletedItems=null;state.jobTotalItems=null;
    }
    if(typeof job.stage_label==='string')state.jobStageLabel=job.stage_label;
    if(Number.isFinite(job.progress))state.jobProgress=Math.max(0,Math.min(100,job.progress));
    if(Object.hasOwn(job,'completed_items'))state.jobCompletedItems=Number.isInteger(job.completed_items)&&job.completed_items>=0?job.completed_items:null;
    if(Object.hasOwn(job,'total_items'))state.jobTotalItems=Number.isInteger(job.total_items)&&job.total_items>0?job.total_items:null;
    if(Array.isArray(job.usage))state.jobUsage=job.usage;
    if(job.usage_summary&&typeof job.usage_summary==='object')state.jobUsageSummary=job.usage_summary;
  }
  function acceptancePanel(evidence=state.generationEvidence){
    if(!evidence)return '';
    if(evidence.word_authoring_job_id)return renderReviewFeedback(evidence,{blocks:state.blocks,resources:state.resources,esc})+renderWordReviewAcceptance(evidence,{esc});
    const array=value=>Array.isArray(value)?value:[],blueprint=evidence.design_blueprint||{},items=array(blueprint.items),gaps=array(blueprint.capability_gaps),execution=evidence.execution_report||{},runs=array(execution.items),review=evidence.final_review_report||evidence.review_report||{},revision=evidence.revision_report||{};
    const count=status=>runs.filter(item=>item.status===status).length;
    const verdict={pass:'审核通过',revise:'仍有改进建议',not_run:'未运行模型审核'}[review.verdict]||'尚无审核结论';
    const runtimes=[...new Set(runs.map(item=>item.tested_runtime).filter(runtime=>runtime&&runtime!=='none'))];
    const runtimeLabel=runtime=>runtime==='registered-python-reference'||runtime==='registered-python-reference-v1'?'固定 Python 参考算法':runtime==='registered-supporting-checks'?'图表与测验检查':String(runtime);
    const issueList=report=>array(report?.issues).map(issue=>`<li><strong>${esc(issue.severity==='blocking'?'待解决':issue.severity==='warning'?'提醒':'审核意见')} · ${esc(issue.item_id||'全章')}</strong><p>${esc(issue.problem||'')}</p>${issue.requested_fix?`<p>建议：${esc(issue.requested_fix)}</p>`:''}</li>`).join('');
    const firstIssues=revision.performed&&evidence.review_report&&array(evidence.review_report.issues).length?`<details><summary>查看初次审核的 ${array(evidence.review_report.issues).length} 条意见</summary><ul>${issueList(evidence.review_report)}</ul></details>`:'';
    return renderReviewFeedback(evidence,{blocks:state.blocks,resources:state.resources,esc})+`<details class="panel interaction-acceptance"><summary>交互设计与验收 <span class="tag">${items.filter(item=>item.kind==='rich').length} 项核心实验</span></summary><div class="panel-body"><p class="muted">${evidence.teacher_changes?.requires_review?'教师已修改，历史审核不代表当前版本；请重新检查相关实验。':evidence.dry_run?'本地结构验证：任务书与资源来自平台模板，未调用模型审核。':'以下记录对应生成时的资源；教师后续修改需要重新检查。'}</p><div class="acceptance-facts"><p><strong>算法执行</strong> ${runs.length?`${count('passed')} 项通过，${count('failed')} 项失败，${count('supporting_resource')} 项辅助资源`:'尚无执行记录'}</p><p><strong>运行环境</strong> ${esc(runtimes.length?runtimes.map(runtimeLabel).join('、'):execution.engine?runtimeLabel(execution.engine):'尚未记录')}</p><p><strong>浏览器界面</strong> ${execution.browser_ui_tested===true?'已记录浏览器验收':'尚未验收；需在预览中检查控件、图表和操作反馈'}</p><p><strong>模型审核</strong> ${esc(verdict)}</p><p><strong>定向修订</strong> ${revision.performed===true?'已修订一次，并重新执行与复核':revision.performed===false?'本次未进行修订':'尚无记录'}</p></div>${review.summary?`<p>${esc(review.summary)}</p>`:''}${items.length?`<details><summary>学习问题与教材来源（${items.length} 项）</summary><ol>${items.map(item=>`<li><strong>${esc(item.title||item.item_id||'教学项目')}</strong><span class="tag">${item.kind==='rich'?'核心实验':'辅助资源'}</span><p>${esc(item.learning_question||'')}</p><small>来源：${esc(array(item.source_block_ids).join('、'))}</small></li>`).join('')}</ol></details>`:''}${firstIssues}<p class="muted">流程版本：${esc(evidence.pipeline_version||'未记录')}</p></div></details>`;
  }
  // ── 可视化块编辑（T3.1 表格 / T3.2 公式）────────────────────────────
  // 目标：教师改表格与公式**不用写 JSON**。表格渲染成可编辑网格；公式用 LaTeX 输入，
  // 配 KaTeX 实时预览与语法校验（KaTeX 已随 teacher.html 内置）。
  const cellText=cell=>{
    if(cell===null||cell===undefined)return '';
    if(typeof cell==='string')return cell;
    if(Array.isArray(cell.paragraphs))return cell.paragraphs.map(part=>String(part?.text??'')).join('\n');
    return String(cell.text??cell.content??'');
  };
  function setCellText(cell,value){
    const lines=String(value??'').split(/\r?\n/);
    if(typeof cell==='string')return value;
    if(cell&&Array.isArray(cell.paragraphs)){
      const paragraphs=cell.paragraphs.map(part=>({...part}));
      lines.forEach((line,position)=>{
        if(position<paragraphs.length)paragraphs[position].text=line;
        else paragraphs.push({text:line,payload:{}});
      });
      // 行数变少时清空多余段落，而不是留下旧文字。
      for(let position=lines.length;position<paragraphs.length;position++)paragraphs[position].text='';
      return {...cell,paragraphs};
    }
    if(cell&&typeof cell==='object')return {...cell,text:value};
    return {text:value};
  }
  const tableRowsOf=block=>{
    const content=block.content;
    if(Array.isArray(content))return content;
    if(content&&Array.isArray(content.rows))return content.rows;
    return null;
  };
  function writeTableRows(block,rows){
    block.content=Array.isArray(block.content)?rows:{...block.content,rows};
    markDirty();
  }
  const tableColumns=rows=>rows.reduce((max,row)=>Math.max(max,Array.isArray(row)?row.length:0),0);
  const formulaMathOf=block=>{
    const content=block.content;
    return content&&!Array.isArray(content)&&Array.isArray(content.native_math)?content.native_math:null;
  };
  const latexOf=entry=>String(entry?.latex??entry?.linear_text_not_rendering??'').trim();
  function runnableToggle(block,index){
    return `<label class="course-check"><input type="checkbox" data-block-runnable="${index}"${block.runnable!==false?' checked':''}>允许学生运行这段代码</label><small class="muted">取消勾选后学生只能阅读，不能修改或运行；导出 HTML 与学生端同步生效。</small>`;
  }
  function blockEditor(block,index){
    if(block.type==='video')return videoBlockEditor(block,index);
    if(block.type==='table')return tableBlockEditor(block,index);
    if(block.type==='formula')return formulaBlockEditor(block,index);
    const code=['pylab','code','notebook'].includes(block.type);
    return (code?runnableToggle(block,index):'')+`<textarea class="qmd-block-content" data-qmd-index="${index}" aria-label="内容块 ${index+1}" rows="${Math.min(12,Math.max(3,text(block.content).split('\n').length+1))}">${esc(text(block.content))}</textarea>`;
  }
  const defaultBlockContent=kind=>kind==='table'
    ?{rows:[[{paragraphs:[{text:'表头',payload:{}}]},{paragraphs:[{text:'表头',payload:{}}]}],[{paragraphs:[{text:'',payload:{}}]},{paragraphs:[{text:'',payload:{}}]}]]}
    :kind==='formula'?{native_math:[{latex:'',linear_text_not_rendering:''}]}
      :kind==='video'?{media_digest:'',caption:''}
      :kind==='code'?{code:'print("开始你的 Python 实验")',language:'python'}
        :{image_refs:[],caption:''};
  function insertBlock(kind){
    capture();
    const raw=(typeof crypto!=='undefined'&&crypto.randomUUID)?crypto.randomUUID():String(Date.now());
    const id=`teacher:${raw.replace(/[^A-Za-z0-9]/g,'').slice(0,12)||'block'}`;
    const content=defaultBlockContent(kind);
    state.blocks=[...state.blocks,{id,block_id:id,type:kind,block_type:kind,content,origin:'teacher',
      source_refs:[id],source_anchor:[id],structured:typeof content==='object',runnable:true,needs_review:false}];
    markDirty();render();
    notify(`已插入新的${({figure:'图',table:'表',formula:'公式',code:'代码'})[kind]||kind}块，保存后写入课程版本。`);
  }
  // 把刚生成的视频**插进课件**（T5.7 收尾）：块里存的是媒体 digest，
  // 发布时由服务端拼成学生侧同源地址（学生端已能播）。
  // 先前只能生成、不能入课 —— 教师看不到"这一步之后呢"。
  function enclosingSectionId(blocks,index){
    const anchors=state.wordSite?.sectionAnchors||null;
    const hasAnchors=Boolean(anchors&&Object.keys(anchors).length);
    let fallback='';
    for(let cursor=Math.min(index-1,blocks.length-1);cursor>=0;cursor--){
      const block=blocks[cursor];
      if((block.block_type||block.type)!=='heading')continue;
      const id=String(block.block_id||block.id||'');
      if(!id)continue;
      if(!fallback)fallback=id;
      if(!hasAnchors||anchors[id])return id;
    }
    const first=blocks.find(block=>(block.block_type||block.type)==='heading'&&(!hasAnchors||anchors[String(block.block_id||block.id||'')]));
    return first?String(first.block_id||first.id||''):fallback;
  }
  function insertVideoBlock(){
    const result=state.videoResult;
    if(!result||!result.digest){notify('请先生成视频。',true);return;}
    capture();
    const existing=state.blocks.findIndex(block=>block.type==='video'&&videoBody(block).media_digest===result.digest);
    if(existing>=0){render();locateVideo(existing);notify('此视频已在课件中，可直接调整位置。');return;}
    const position=state.videoInsertPosition;
    if(!position){notify('请先选择视频插入位置。',true);return;}
    let index=position==='start'?0:position==='end'?state.blocks.length:
      state.blocks.findIndex(block=>String(block.id||block.block_id)===position.slice(6))+1;
    if(position!=='start'&&position!=='end'&&(!position.startsWith('after:')||index===0)){
      state.videoInsertPosition='';render();notify('所选位置已变化，请重新选择插入位置。',true);return;
    }
    const raw=(typeof crypto!=='undefined'&&crypto.randomUUID)?crypto.randomUUID():String(Date.now());
    const id=`teacher:video${raw.replace(/[^A-Za-z0-9]/g,'').slice(0,10)||'block'}`;
    const sectionBlockId=enclosingSectionId(state.blocks,index);
    const videoContent={media_digest:result.digest,caption:state.videoPrompt||'教学视频',...(sectionBlockId?{section_block_id:sectionBlockId}:{})};
    state.blocks=[...state.blocks.slice(0,index),{id,block_id:id,type:'video',block_type:'video',content:videoContent,origin:'teacher',
      source_refs:[id],source_anchor:[id],structured:true,runnable:false,needs_review:false},...state.blocks.slice(index)];
    state.videoUndo={kind:'insert',id};
    state.videoInsertPosition='';
    markDirty();render();
    locateVideo(index);
    notify('已把视频插入所选位置，保存后写入课程版本；发布后学生即可播放。');
  }
  const blockKey=block=>String(block.id||block.block_id);
  function videoBody(block){
    if(typeof block.content==='string'){try{return JSON.parse(block.content)||{};}catch{return {};}}
    return block.content||{};
  }
  function locateVideo(index){
    const node=content.querySelector('#edit-block-'+index);
    for(let parent=node?.parentElement;parent&&parent!==content;parent=parent.parentElement)if(parent.tagName==='DETAILS')parent.open=true;
    node?.scrollIntoView({behavior:'smooth',block:'center'});
  }
  function videoPositionOptions(selected='',excludeId=''){
    const option=(value,label)=>`<option value="${esc(value)}"${selected===value?' selected':''}>${esc(label)}</option>`;
    const names={heading:'标题',paragraph:'段落',formula:'公式',table:'表格',figure:'图片',video:'视频',code:'代码',pylab:'实验',notebook:'实验'};
    return `${option('',excludeId?'移动到…':'请选择插入位置')}${option('start','课件开头（所有内容之前）')}${state.blocks.map((block,index)=>{
      if(blockKey(block)===excludeId)return '';
      const body=block.content;
      const preview=String(typeof body==='string'?body:body?.text||body?.caption||body?.code||'').replace(/\s+/g,' ').trim().slice(0,48);
      return option('after:'+String(block.id||block.block_id),`第 ${index+1} 项 · ${names[block.type]||'内容'}${preview?'「'+preview+'」':''}之后`);
    }).join('')}${option('end','课件末尾')}`;
  }
  function videoPositionPicker(){
    return `<label class="stack">视频插入位置<select id="video-insert-position">${videoPositionOptions(state.videoInsertPosition||'')}</select></label>`;
  }
  function videoBlockEditor(block,index){
    const body=videoBody(block),id=blockKey(block);
    return `<div class="video-block-editor"><strong>${esc(body.caption||'教学视频')}</strong><label>视频标题<input data-video-caption="${esc(id)}" value="${esc(body.caption||'')}" maxlength="500"></label><div class="video-block-actions"><label>调整位置<select data-video-move="${esc(id)}" aria-label="移动第 ${index+1} 项视频">${videoPositionOptions('',id)}</select></label><button type="button" class="btn small" data-course-action="video-delete~${esc(id)}">删除视频</button></div></div>`;
  }
  function changeVideo(id,position){
    capture();
    const index=state.blocks.findIndex(block=>blockKey(block)===id&&block.type==='video');
    if(index<0)return;
    const block=state.blocks[index],remaining=state.blocks.filter((_,i)=>i!==index);
    let target=position==='start'?0:position==='end'?remaining.length:
      position?.startsWith('after:')?remaining.findIndex(item=>blockKey(item)===position.slice(6))+1:-1;
    if(position!==null&&(target<0||(position.startsWith('after:')&&target===0))){notify('所选位置已变化，请重新选择。',true);return;}
    if(position!==null&&target===index)return;
    state.videoUndo={kind:position===null?'delete':'move',id,block,index,previousId:index?blockKey(state.blocks[index-1]):null};
    if(position===null){state.blocks=remaining;}
    else{
      const sectionBlockId=enclosingSectionId(remaining,target);
      const body=videoBody(block);
      const moved=sectionBlockId?{...block,content:{...body,section_block_id:sectionBlockId}}:block;
      state.blocks=[...remaining.slice(0,target),moved,...remaining.slice(target)];
    }
    markDirty();render();if(position!==null)locateVideo(target);
    notify(position===null?'已从课件移除视频，可撤销；视频成品仍保留。':'已移动视频，保存后生效。');
  }
  function undoVideo(){
    capture();const undo=state.videoUndo;if(!undo)return;
    const index=state.blocks.findIndex(block=>blockKey(block)===undo.id);
    const block=index>=0?state.blocks[index]:undo.block;
    const remaining=state.blocks.filter(item=>blockKey(item)!==undo.id);
    if(undo.kind==='insert')state.blocks=remaining;
    else{
      const previous=remaining.findIndex(item=>blockKey(item)===undo.previousId);
      const target=undo.previousId===null?0:previous>=0?previous+1:Math.min(undo.index,remaining.length);
      state.blocks=[...remaining.slice(0,target),block,...remaining.slice(target)];
    }
    state.videoUndo=null;markDirty();render();notify('已撤销上次视频操作，保存后生效。');
  }
  function blockAction(action){
    const insert=/^block-insert~(.+)$/.exec(action);
    if(insert)insertBlock(insert[1]);
  }
  function tableBlockEditor(block,index){
    const rows=tableRowsOf(block);
    if(!rows)return `<p class="muted">这张表的结构无法识别；为避免破坏原文，仍以源码形式保留。</p><textarea class="qmd-block-content" data-qmd-index="${index}" aria-label="内容块 ${index+1}" rows="6">${esc(text(block.content))}</textarea>`;
    const columns=tableColumns(rows);
    const head=columns?`<tr><th></th>${Array.from({length:columns},(_,column)=>`<th><button type="button" class="btn small" data-course-action="table-column-remove~${index}~${column}" title="删除第 ${column+1} 列" aria-label="删除第 ${column+1} 列">✕</button></th>`).join('')}<th>${btn('＋列',`table-column-add~${index}`)}</th></tr>`:'';
    const body=rows.map((row,rowIndex)=>`<tr>${Array.from({length:columns},(_,column)=>`<td><textarea class="table-cell" data-table-cell="${index}:${rowIndex}:${column}" rows="1" aria-label="第 ${rowIndex+1} 行第 ${column+1} 列">${esc(cellText((Array.isArray(row)?row:[])[column]))}</textarea></td>`).join('')}<td><button type="button" class="btn small" data-course-action="table-row-remove~${index}~${rowIndex}" title="删除第 ${rowIndex+1} 行" aria-label="删除第 ${rowIndex+1} 行">✕行</button></td></tr>`).join('');
    return `<div class="table-editor-scroll"><table class="table-editor"><tbody>${head}${body}</tbody></table></div><div class="row">${btn('增加一行',`table-row-add~${index}`)}<span class="muted">单元格内换行即另起一段；表头是第一行。</span></div>`;
  }
  function formulaBlockEditor(block,index){
    const math=formulaMathOf(block);
    if(!math)return `<p class="muted">这条公式的结构无法识别；为避免破坏原文，仍以源码形式保留。</p><textarea class="qmd-block-content" data-qmd-index="${index}" aria-label="内容块 ${index+1}" rows="4">${esc(text(block.content))}</textarea>`;
    return math.map((entry,mathIndex)=>{
      const latex=latexOf(entry);
      return `<div class="formula-editor"><label>公式 LaTeX<textarea class="formula-latex" data-formula-latex="${index}:${mathIndex}" rows="2" spellcheck="false" aria-label="公式 LaTeX ${mathIndex+1}">${esc(latex)}</textarea></label><div class="formula-preview"><span class="formula-render" data-formula-preview="${index}:${mathIndex}" data-latex="${esc(latex)}"></span><span class="error-text formula-error" role="alert"></span></div>${entry.linear_text_not_rendering?`<p class="muted">教材原始写法：${esc(entry.linear_text_not_rendering)}</p>`:''}${entry.latex?'':'<p class="muted">此公式尚未转写为 LaTeX；填写后会优先按 LaTeX 渲染。</p>'}</div>`;
    }).join('');
  }
  function renderFormulaPreview(node){
    const latex=node.dataset.latex||'';
    const error=node.closest('.formula-preview')?.querySelector('.formula-error');
    node.textContent=latex;
    if(error)error.textContent='';
    if(typeof window==='undefined'||!window.katex)return;
    try{window.katex.render(latex,node,{throwOnError:true,displayMode:false,output:'html'});}
    catch(problem){node.textContent=latex;if(error)error.textContent='LaTeX 语法错误：'+String((problem&&problem.message)||problem);}
  }
  function mountFormulaPreviews(){content.querySelectorAll('[data-formula-preview]').forEach(renderFormulaPreview);}
  function applyTableCell(key,value){
    const [index,row,column]=String(key).split(':').map(Number);
    const block=state.blocks[index];if(!block)return;
    const rows=tableRowsOf(block);if(!rows||!Array.isArray(rows[row]))return;
    const next=rows.map(item=>Array.isArray(item)?[...item]:item);
    next[row][column]=setCellText(next[row][column],value);
    writeTableRows(block,next);
  }
  function applyFormulaLatex(key,value){
    const [index,mathIndex]=String(key).split(':').map(Number);
    const block=state.blocks[index];if(!block)return;
    const math=formulaMathOf(block);if(!math)return;
    block.content={...block.content,native_math:math.map((entry,position)=>
      position===mathIndex?{...entry,latex:String(value??'')}:entry)};
    markDirty();
    // 预览与校验就地更新，不排定时器。
    const node=content.querySelector(`[data-formula-preview="${key}"]`);
    if(node){node.dataset.latex=String(value??'');renderFormulaPreview(node);}
  }
  async function tableAction(action){
    capture();
    const addRow=/^table-row-add~(\d+)$/.exec(action);
    const removeRow=/^table-row-remove~(\d+)~(\d+)$/.exec(action);
    const addColumn=/^table-column-add~(\d+)$/.exec(action);
    const removeColumn=/^table-column-remove~(\d+)~(\d+)$/.exec(action);
    const block=state.blocks[Number((addRow||removeRow||addColumn||removeColumn)?.[1])];
    if(!block)return;
    const rows=tableRowsOf(block);if(!rows)return;
    if(addRow){writeTableRows(block,[...rows,Array.from({length:tableColumns(rows)},()=>({text:'',payload:{}}))]);}
    else if(removeRow){
      const row=Number(removeRow[2]);
      if(rows.length<=1)return;
      writeTableRows(block,rows.filter((_,position)=>position!==row));
    }
    else if(addColumn){writeTableRows(block,rows.map(row=>[...(Array.isArray(row)?row:[]),{text:'',payload:{}}]));}
    else if(removeColumn){
      const column=Number(removeColumn[2]);
      const next=rows.map(row=>Array.isArray(row)?row.filter((_,position)=>position!==column):row);
      if(!next.some(row=>Array.isArray(row)&&row.length))return;
      writeTableRows(block,next);
    }
    else return;
    render();
  }
  function editorPage(){
    const supplements=state.resources.map((resource,index)=>({resource,index})).filter(({resource})=>resource.type!=='interactive_content'||resource.template_id);
    const reviewWarning=state.reviewDraftJobId&&state.reviewIssues&&state.reviewIssues.length?`<div class="course-warnings review-warning"><div class="warning-icon">${icon('alert')}</div><div><strong>当前草稿有 ${state.reviewIssues.length} 项自动复核建议</strong><p>可让助手按建议继续优化，或补充教学要求后修订。</p><details class="review-issues"><summary>查看待确认项</summary><ul>${state.reviewIssues.map(i=>`<li><strong>${esc(i.category||'其他')}</strong>：${esc(i.message||'').slice(0,150)}</li>`).join('')}</ul></details></div></div>`:'';
    if(!state.blocks.length)return head('让知识可以探索','先上传教材并确认目录。')+`<section class="panel empty-state"><h3>尚未生成课程内容</h3><p>完成教材导入，即可在这里编辑完整章节。</p>${btn('前往教材导入','import')}</section>`+sourceList();
    return head(state.chapterTitle||'课程编辑',state.fileName,'<span class="page-head-role">编辑草稿 · 不改变学生端</span>'+btn('保存','save')+btn('进入智慧讲解agent','go-narration')+btn('直接预览与发布','go-review',true)+moreMenu(btn('回到上一个保存版本','draft-previous')+btn('草稿保存历史','draft-history')+btn('删除当前课件','delete-source~'+state.sourceDocumentId)+btn('重新生成课程资源','regenerate')))+steps(2)+`<div class="workflow-note editor-note"><strong>这里负责修改内容</strong><span>编辑正文、公式、教学目标和课程资源。保存后可直接预览与发布，也可以进入「智慧讲解agent」为难点小节制作讲解与视频后再发布。</span></div>${narrationImpactNotice(state.narrationImpact)?`<p class="narration-impact" role="status">${esc(narrationImpactNotice(state.narrationImpact))}</p>`:''}<div class="provider-status">${esc(providerDescription())}</div>`+warningView()+acceptancePanel()+reviewWarning+`<div class="editor-workspace"><aside class="panel editor-outline"><div class="panel-heading"><h2>章节目录</h2></div><div class="editor-tree">${state.blocks.map((block,index)=>(block.type==='heading'?`<button type="button" class="tree-item" data-editor-jump="${index}">${esc(headingText(block.content))}</button>`:'')).join('')}</div><div class="source-box">来源教材<br><strong>${esc(state.fileName)}</strong><br>${btn('查看原文对照','source')}</div></aside><section class="panel qmd-editor"><div class="editor-toolbar"><span>结构化内容编辑</span><span class="grow"></span><span id="qmd-save-state">${state.dirty?'有未保存修改':'已保存'}</span></div><div class="qmd-meta"><label>章节标题<input id="editor-chapter-title" value="${esc(state.chapterTitle)}" maxlength="200"></label><label>教学目标<textarea id="editor-goals" rows="3">${esc(state.learningObjectives.join('\n'))}</textarea></label></div><div class="row editor-actions">${btn('保存编辑版本','save')}<div id="qmd-block-list">${state.blocks.map((block,index)=>`<article class="qmd-block" id="edit-block-${index}"><div class="between"><span class="qmd-block-label">${esc(block.type)} · ${block.origin==='teacher'?'教师修改':block.origin==='ai'?'AI 补充':'教材内容'}</span>${block.needs_review?'<span class="tag">待复核</span>':''}</div>${blockEditor(block,index)}<div class="block-footer"><span>来源：${esc(block.source_refs.join(', '))}</span></div></article>`).join('')}</div><div class="row editor-actions">${btn('保存编辑版本','save')}<details class="course-advanced"><summary>高级工具</summary><div class="row">${btn('导出已保存 QMD','download')}${btn('查看 QMD 源码','qmd')}</div></details></div><div class="editor-next-paths"><div class="editor-next-path primary-path"><div><strong>直接预览与发布</strong><p>不需要讲解可直接预览学生看到的成品，并发布到公开课程或班级。</p></div>${btn('直接预览与发布','go-review',true)}</div><div class="editor-next-path"><div><strong>制作智慧讲解与视频（可选）</strong><p>前往「智慧讲解agent」为需要的小节生成带语音、画面和思考题的讲解与视频，完成后再发布。</p></div>${btn('进入智慧讲解agent','go-narration')}</div></div></section><aside class="editor-resources"><section class="panel"><div class="panel-heading"><h2>课程资源</h2><span class="tag">${supplements.length} 项</span></div><div class="panel-body resource-list">${supplements.map(({resource,index})=>`<div class="resource-card"><span class="resource-icon">${icon(resource.type==='experiment'?'flask':resource.type==='quiz'?'check':'book')}</span><div><strong>${esc(resource.title||resource.name||'课程资源')}</strong><small>${esc(resource.type)} · ${resource.origin==='template'?'平台模板，待确认':'候选'}</small></div><button type="button" class="text-button" data-edit-resource="${index}">编辑</button></div>`).join('')||'<p class="muted">资源尚未生成，可重试资源生成。</p>'}</div></section><section class="panel source-note"><div class="panel-heading"><h2>版本与来源</h2></div><div class="panel-body"><p>教师修改保存为新版本；模型产物仍需审查。</p><div class="version-row"><span>当前编辑版本</span><strong>${esc(shortRevision(state.headRevisionId||'初始草稿'))}</strong></div><div class="version-row"><span>教材版本</span><strong>${esc(shortRevision(state.sourceVersionId))}</strong></div></div></section></aside></div>`;
  }
  function generationPage(){
    const failed=state.jobStatus==='failed',cancelled=['cancelled','canceled'].includes(state.jobStatus),interrupted=state.jobStatus==='interrupted',terminal=stopped(),isQmd=state.jobOperation==='word_to_qmd',total=state.jobTotalItems,completed=Math.min(total||0,state.jobCompletedItems||0);
    // 教师不需要知道模型名与厂商：这里只用**产品语言**描述步骤（具体模型放在"模型与计费"里给运维看）。
    const stageLabels={planning:'规划交互活动',drafting:'生成初稿',executing:'运行算法并检查结果',reviewing:'质量审核（教学与计算）',revising:'按审核意见修订',reexecuting:'重新运行修订后的算法',final_review:'最终复核','final-review':'最终复核',complete:'交互设计与验收完成'};
    const pipeline=!isQmd&&Boolean(state.jobStage),phase=isQmd?'教材格式转换（结构化转换）':state.jobStageLabel||stageLabels[state.jobStage]||'设计与生成课程资源';
    const status=state.jobPollError||state.jobError||(state.jobCancelRequested&&!terminal?'已请求停止，正在等待当前批次结束…':interrupted?'任务被中断，已完成的批次已保留':failed?'生成失败':cancelled?'生成任务已取消':state.jobStatus==='submitting'?'正在提交任务…':state.jobStatus==='queued'?'任务已提交，等待开始…':pipeline?phase:total?(completed===total&&state.jobProgress>=90?'批次已完成，正在校验与保存…':'正在处理教材批次…'):'任务已开始，正在准备批次…');
    const unit=pipeline?'项':'批';
    const batchProgress=total>1?`已完成 ${completed} / ${total} ${unit}`:'';
    const progressText=state.candidateAvailable?'自动复核已完成，可让助手继续优化':(batchProgress?`${pipeline?'当前步骤：':''}${batchProgress}`:'当前步骤：正在处理…');
    let percentShown=Number.isFinite(state.jobProgress)?Math.max(0,Math.min(100,Math.round(state.jobProgress))):(total?Math.round(100*completed/total):null);
    const progressKey=String(state.jobId||'');
    if(state.progressKey!==progressKey){state.progressKey=progressKey;state.progressShown=0;}
    if(percentShown!=null){state.progressShown=Math.max(state.progressShown||0,percentShown);percentShown=state.progressShown;}
    const progressTextFull=progressText+(percentShown!=null?` · ${percentShown}%`:'');
    
    // 进度条用显式轨道 + 内联宽度渲染：原生 <progress> 在不同浏览器/主题下伪元素样式不一致，
    // 曾出现"文字 65%、进度条全空"。这里只认 percentShown（服务端 jobProgress 优先）。
    const progressTrack=percentShown!=null?`<div class="generation-progress-track" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${percentShown}" aria-valuetext="${esc(progressTextFull)}" style="display:block;width:min(550px,100%);height:12px;margin:22px auto;background:#eef1ea;border-radius:99px;overflow:hidden"><i style="display:block;height:100%;width:${percentShown}%;border-radius:99px;background:linear-gradient(90deg,var(--green),#73b39c);transition:width .3s ease"></i></div>`:'';
    const progress=state.candidateAvailable?`<p id="generation-batches" role="status">${progressTextFull}</p>`:progressTrack+`<p id="generation-batches" role="status">${progressTextFull}</p>`;
    const stageIndex={planning:0,drafting:1,executing:2,reviewing:3,revising:4,reexecuting:4,final_review:4,'final-review':4,complete:5}[state.jobStage]??-1;
    const pipelineSteps=!isQmd?`<ol class="generation-stages" aria-label="交互生成的五个步骤">${['规划交互活动','生成初稿','运行算法','质量审核','按需修订与复核'].map((label,index)=>`<li class="${index===stageIndex?'active':index<stageIndex?'done':''}"${index===stageIndex?' aria-current="step"':''}><span>${index+1}</span>${label}</li>`).join('')}</ol>`:'';
    const errorDetails=state.jobErrorDetails,errors=Array.isArray(errorDetails?.errors)?errorDetails.errors.filter(item=>typeof item==='string').slice(0,5):[];
    const detailView=terminal&&(state.jobErrorCode||Number.isInteger(errorDetails?.chunk)||errors.length)?`<details class="generation-error-details"><summary>查看失败详情</summary>${state.jobErrorCode?`<p>错误代码：${esc(state.jobErrorCode)}</p>`:''}${Number.isInteger(errorDetails?.chunk)?`<p>失败批次：第 ${errorDetails.chunk} 批</p>`:''}${errors.length?`<ul>${errors.map(error=>`<li>${esc(error)}</li>`).join('')}</ul>`:''}</details>`:'';
    // 批次明细：让教师看到哪一批失败、哪些是复用检查点，并可只重跑失败的那一批（T4.2）。
    const failedChunk=Number.isInteger(errorDetails?.chunk)?errorDetails.chunk:null;
    const usageRows=Array.isArray(state.jobUsage)?state.jobUsage:[];
    const usageByChunk=new Map(usageRows.map(row=>[Number(row.chunk)||0,row]));
    const batchTotal=state.jobTotalItems||Math.max(usageRows.reduce((max,row)=>Math.max(max,Number(row.chunk)||0),0),failedChunk||0);
    const batchLedger=isQmd&&batchTotal?`<details class="generation-batch-ledger"${failedChunk?' open':''}><summary>批次明细（共 ${batchTotal} 批${failedChunk?` · 第 ${failedChunk} 批失败`:''}）</summary><ol class="batch-list">${Array.from({length:batchTotal},(_,index)=>{const chunk=index+1,record=usageByChunk.get(chunk),failed=chunk===failedChunk;const label=failed?'失败':record?(record.reused_checkpoint?'复用检查点':record.local_preservation?'本地保留':'已完成'):'未处理';return `<li class="batch-row${failed?' failed':record?' done':' pending'}"><span class="batch-index">第 ${chunk} 批</span><span class="batch-state">${label}</span></li>`;}).join('')}</ol><p class="muted">「复用检查点」与「本地保留」不消耗模型 token。</p></details>`:'';
    const batchRetryButton=terminal&&isQmd&&failedChunk?btn(`只重试第 ${failedChunk} 批`,`retry-batch~${failedChunk}~${batchTotal}`):'';
    const activity=terminal?(state.candidateAvailable?'课件草稿已保留。助手可根据复核意见继续修订；缺少的计算组件由平台处理，无需教师补写算法。':(interrupted?'任务被服务重启中断，尚未成功生成。已完成的阶段与检查点已保留，点“继续生成”可从断点续跑。':'任务已停止，尚未成功生成。已完成的阶段已保留，可重试继续。')):state.jobPollError?'暂时无法获取任务状态，后台任务可能仍在运行。请刷新任务查看最新状态。':state.dryRun?'本次为本地结构验证，不调用外部模型；模型审核未运行。':state.jobStatus==='submitting'||state.jobStatus==='queued'?'任务正在等待处理，开始后会更新进度。':['final_review','final-review'].includes(state.jobStage)?'正在等待最后一次模型复核，尚未完成。0 / 1 表示本次复核还未返回；成功后会弹窗提示。':isQmd?'正在按确认范围做结构化转换。':'按教材规划活动，自动处理改进建议、制作资源、运行检查并修订复核。';
    const retry=state.jobProviderRetry,retryNote=!terminal&&!state.jobPollError&&retry&&Number.isInteger(retry.attempt)&&Number.isInteger(retry.max_attempts)?`<p class="generation-refresh-feedback" role="status">模型连接中断，正在自动重试当前步骤（第 ${retry.attempt} / ${retry.max_attempts} 次）；已完成阶段会复用。</p>`:'';
    const refreshButton=`<button type="button" class="btn" data-course-action="job-refresh"${refreshRequest?' disabled aria-busy="true"':''}>${refreshRequest?'正在刷新…':'刷新任务'}</button>`;
    const refreshFeedback=`<p id="generation-refresh-feedback" class="generation-refresh-feedback" role="status" aria-live="polite">${esc(state.jobRefreshMessage||'页面会自动更新；“刷新任务”只查询状态，不会重新生成。')}${state.jobLastCheckedAt?`<span id="job-last-checked">最近检查：${esc(state.jobLastCheckedAt)}</span>`:''}</p>`;
    // 实时用量与费用（T4.3）：数字来自服务端的 usage_summary，与事后报表同一口径。
    const usageSummary=state.jobUsageSummary;
    const num=value=>Number(value||0).toLocaleString('zh-CN');
    const liveUsage=usageSummary&&Number.isFinite(usageSummary.calls)?`<p class="generation-usage" role="status">本次已用：<strong>${num(usageSummary.calls)} 次模型调用</strong> · 输入 ${num(usageSummary.input_tokens)} / 输出 ${num(usageSummary.output_tokens)} tokens${usageSummary.cached_tokens?` · 缓存命中 ${num(usageSummary.cached_tokens)}`:''}${usageSummary.cost&&usageSummary.cost.configured?` · 约 ${esc(String(usageSummary.cost.currency||'CNY'))} ${num(usageSummary.cost.amount)}`:' · 未配置单价表，无法折算金额'}</p>`:'';
    const batchNote=isQmd?'<p class="muted">批次是已确认内容按长度拆分后的处理单元，不是章节数量，也不等于收费次数。纯结构批次在本地处理，已校验的相同输入可复用缓存；只有实际调用模型时才消耗模型 token。上传后的 Word 目录解析在服务器本地完成，不调用模型。</p>':'';
    return head(terminal?(interrupted?'生成任务被中断':'本次生成已停止'):state.jobPollError?'任务状态暂时不可用':'正在生成课程内容',state.fileName)+steps(2)+`<section class="panel generation-panel"><div class="generation-orbit">${icon(terminal?'refresh':'layers')}</div><h2>${isQmd?'阶段 1 / 2 · ':'阶段 2 / 2 · '}${esc(state.dryRun?(isQmd?'本地 QMD 结构验证':'本地课程资源验证'):phase)}</h2>${pipelineSteps}${scopeSummary(true)}<p id="generation-status" role="${terminal?'alert':'status'}">${esc(status)}</p><p class="muted" role="status">${terminal?activity:renderWaiting(activity,esc,state.jobStartedAt)}</p>${retryNote}${progress}${liveUsage}${batchNote}${detailView}${batchLedger}${terminal&&!state.candidateAvailable?'<p class="muted">重试会复用相同输入下已校验的阶段检查点。修改教材或生成配置后，相关步骤可能需要重新处理。</p>':''}<div class="row generation-actions">${refreshButton}${!terminal?btn('停止生成','cancel-job'):''}${terminal?btn('返回目录调整范围','back-outline'):''}${batchRetryButton}${terminal&&state.candidateAvailable?btn('按建议继续优化','improve-course',true)+btn('查看已有草稿','review-draft'):terminal?btn(interrupted?'继续生成':'重试当前步骤','retry',true):''}${state.blocks.length?btn('查看已有内容','editor'):''}</div>${refreshFeedback}</section>`;
  }
  function draftResources(){const draft=state.reviewDraft;return Array.isArray(draft?.resources)?draft.resources:draft?.resources?.resources||[];}
  function draftSelectedIds(){
    const selection=state.draftSelection||{};
    return draftResources().filter(resource=>selection[String(resource.id)]!==false).map(resource=>String(resource.id));
  }
  function reviewDraftPanel(){
    if(!state.candidateAvailable||state.reviewDraftJobId===state.jobId)return '';
    if(!state.reviewDraft)return `<section class="panel"><div class="panel-body"><h2>草稿已保留，可继续优化</h2><p>助手可以直接按复核建议修订，无需先载入草稿。也可以查看已有内容。</p><div class="row">${btn('按建议继续优化','improve-course',true)}${btn('查看已有草稿','review-draft')}</div></div></section>`;
    const draft=state.reviewDraft,resources=draftResources();
    const selection=state.draftSelection||{},isSelected=resource=>selection[String(resource.id)]!==false;
    const selectedCount=resources.filter(isSelected).length;
    const itemList=resources.length?`<ul class="draft-items">${resources.map((resource,index)=>`<li class="draft-item"><label class="course-check"><input type="checkbox" data-draft-item="${index}"${isSelected(resource)?' checked':''}><span><strong>${esc(resource.title||resource.id||'资源')}</strong><small class="muted">${esc(String(resource.type||''))}${resource.template_id?` · ${esc(String(resource.template_id))}`:''}${resource.design&&resource.design.kind==='rich'?' · 核心实验':''}</small></span></label></li>`).join('')}</ul>`:'<p class="muted">这份草稿没有可单独采纳的资源。</p>';
    return `<section class="panel review-draft-panel"><div class="panel-body"><h2>已保留的课件草稿</h2><p>${resources.length} 项资源已保留。助手可直接根据建议修订并保存；需要手动处理时，也可选择内容载入编辑。</p><div class="row">${btn('按建议继续优化','improve-course',true)}${btn('告诉助手怎么改','discuss-course')}${btn('预览已有草稿','preview-review-draft')}</div><details class="draft-picker"><summary>手动选择内容（已选 ${selectedCount} / ${resources.length}）</summary>${itemList}<div class="row">${btn('全选','draft-select-all')}${btn('全不选','draft-select-none')}${btn(selectedCount===resources.length?'载入草稿继续修订':`载入选中的 ${selectedCount} 项`,'install-review-draft')}</div></details>${acceptancePanel(draft.generation_evidence||draft.resources?.generation_evidence)}</div></section>`;
  }
  // 发布前检查项的可执行阻断（T6.2）：不再是"提示一句就放行"，而是必须逐项确认。
  // 刻意不是无解锁的硬阻断——教师编辑过内容后 `requires_review` 永不清除，
  // 硬阻断会让他永久发不出去。所以是"默认拒绝 + 确认后放行 + 记入审计"。
  // 发布历史与回滚（T6.3）。回滚产出**新版本**而不是复活旧版本号：学生进度按版本
  // 隔离，复活旧版本号会把学生在该旧版本上的阅读进度重新翻出来。
  // 这里不做二次确认对话框——回滚是**可逆**的（历史只追加，随时能再回滚回去）。
  function versionsPanel(){
    const versions=state.versions;
    if(!versions.length)return '';
    return `<section class="panel version-history"><div class="panel-heading"><h2>发布历史</h2><span class="tag">${versions.length} 个版本</span></div><div class="panel-body">
      <ol class="version-list">${versions.map(item=>`<li class="version-row${item.current?' current':''}"><div><strong>${esc(String(item.version||'').slice(0,12))}</strong><small>${esc(formatMinuteTime(item.created_at))} · ${Number(item.sections)||0} 个章节${item.restored_from?` · 回滚自 ${esc(String(item.restored_from).slice(0,12))}`:''}</small></div>${item.current?'<span class="tag">当前</span>':btn('回滚到此版本',`rollback~${item.version}`)}</li>`).join('')}</ol>
      <p class="muted">回滚会生成一个<strong>新的</strong>发布版本，内容等于所选历史版本；历史记录不会被删除，随时可以再回滚回去。</p>
    </div></section>`;
  }
  async function rollbackVersion(version){
    const output=await api('/source-documents/'+encode(state.sourceDocumentId)+'/publication/rollback',{method:'POST',body:{version}});
    state.publication=output;
    await loadVersions();
    render();
    notify('已回滚：学生端现在的版本内容等于所选历史版本。');
  }
  async function loadVersions(){
    try{
      const data=await api('/source-documents/'+encode(state.sourceDocumentId)+'/publication/versions');
      state.versions=Array.isArray(data.items)?data.items:[];
    }catch(error){state.versions=[];}
  }
  function reviewBlockersPanel(){
    const blockers=state.reviewBlockers;
    if(!blockers.length)return '';
    return `<section class="panel review-gate" role="alert"><div class="panel-heading"><h2>发布前还有 ${blockers.length} 项需要你确认</h2></div><div class="panel-body">
      <ul class="review-gate-list">${blockers.map(item=>`<li><strong>${esc(String(item.label||item.id||''))}</strong><p>${esc(String(item.detail||''))}</p></li>`).join('')}</ul>
      <label class="course-check"><input type="checkbox" data-review-acknowledge="1"${state.reviewAcknowledged?' checked':''}><span>我已逐项确认上述内容，继续发布</span></label>
      <p class="muted">确认不会抹掉"待复核"状态：学生端仍会标注该课件带待复核内容，确认动作也会记入审计。</p>
    </div></section>`;
  }
  function reviewPage(){
    if(state.wordAuthoringActive&&(!state.wordSite||!state.blocks.length))return head('预览与发布',state.chapterTitle||state.fileName)+`<section class="panel empty-state"><h3>${state.wordAuthoringJob?.status==='succeeded'?'正在准备课程成果':'教案尚未制作完成'}</h3><p>${state.wordAuthoringJob?.status==='succeeded'?'正在载入完整网页、小节和配套资源，可稍后重试。':'制作和质量审核完成后，可直接发布，或前往「智慧讲解agent」制作讲解与视频后再发布。'}</p>${btn('返回课程编辑','editor')}${state.wordAuthoringJob?.status==='succeeded'?btn('重新载入课程成果','go-review',true):''}</section>`;
    if(!state.blocks.length)return head('预览与发布','先导入教材并生成课程草稿。')+`<section class="panel empty-state"><h3>尚无可预览的课程草稿</h3>${btn('前往教材导入','import')}</section>`+sourceList();
    const available=typeof classrooms==='function'?classrooms():[],publication=state.publication;
    const classOptions=available.length?available.map(item=>`<label class="course-check publish-class"><input type="checkbox" data-publish-classroom value="${esc(item.id)}"${state.releaseClassroomIds.includes(item.id)?' checked':''}><span><strong>${esc(item.name)}</strong><small>${esc(item.term||'未设置学期')} · ${item.members} 名学生</small></span></label>`).join(''):'<p class="muted">尚未创建班级。可先发布为公开课程，或到班级管理创建班级。</p>';
    const publicationView=publication?`<div class="publication-result"><span class="tag">${publication.status==='published'?'已发布':'已撤回'}</span><div><strong>${esc(publication.title||state.chapterTitle)}</strong><p>${publication.sections} 个学生端章节 · 版本 ${esc(shortRevision(publication.version))}${publication.updated_at?` · 发布时间 ${esc(formatMinuteTime(publication.updated_at))}`:''}</p></div></div>${publication.status==='published'&&publication.interactive_ready===false?'<p class="course-warnings">当前学生课件是旧发布版本。请点击“更新发布版本”，将完整公式、习题和互动内容同步给学生。</p>':''}`:'<p class="muted">尚未发布。发布后，符合公开或班级授权的学生会在课程列表中看到。</p>';
    const publicationAction=publication?.status==='published'?'更新发布版本':'发布课程';
    return head('预览与发布',state.chapterTitle||state.fileName,'<span class="page-head-role">学生端验收 · 生成发布版本</span>'+btn('前往智慧讲解agent','go-narration')+btn('返回课程编辑','editor')+btn('打开学生视角','preview')+moreMenu(btn('导出学生版 HTML（含讲解）','export-student')+btn('导出教师存档版 HTML','export-archive')))+steps(4)+`<div class="workflow-note review-note"><strong>这里负责决定学生看到什么</strong><span>先检查学生视角预览，再选择公开或班级范围。每次发布都会生成不可变版本；已有发布课程要同步最新修改时，点击下方“更新发布版本”。</span></div>${narrationSummary()}`+warningView()+acceptancePanel()+reviewBlockersPanel()+versionsPanel()+`<section class="panel review-summary"><div class="panel-body"><div class="review-summary-heading"><div><span class="eyebrow">READY TO RELEASE</span><h2>${esc(state.chapterTitle||'当前课程草稿')}</h2></div><span class="review-summary-status">${publication?.status==='published'?'已有学生端版本':'尚未发布'}</span></div><div class="review-summary-facts"><span><strong>${state.blocks.length}</strong>正文内容块</span><span><strong>${state.resources.length}</strong>课程资源</span><span><strong>${publication?.sections||'—'}</strong>已发布章节</span></div><div class="version-row"><span>当前编辑版本</span><strong>${esc(shortRevision(state.headRevisionId||'初始草稿'))}</strong></div><p>${state.dirty?'有未保存修改，点击发布时会先保存。':'当前显示服务器已保存版本。'}</p><p class="muted">${state.reviewDraftJobId?'本草稿尚未通过模型审核，请按审核意见继续修订。 ':''}习题会统一放在学生端正文最后，并按小节顺序排列。</p><div class="row review-secondary-actions">${state.wordSite?btn('查看制作成果','editor'):btn('导出已保存 QMD','download')}${publication||state.wordSite?'':btn('继续编辑','editor')}</div></div></section><section class="panel publication-panel"><div class="panel-heading"><div><h2>${publication?.status==='published'?'发布版本管理':'发布到学生端'}</h2><p>${publication?.status==='published'?'当前已有学生端版本；更新后学生需从课程列表重新进入。':'选择学生可见范围，发布后符合授权的学生会在课程列表中看到。'}</p></div></div><div class="panel-body"><fieldset class="publish-audiences"><legend>发布范围</legend><label class="course-check publish-class"><input id="publish-public" type="checkbox"${state.releasePublic?' checked':''}><span><strong>公开课程</strong><small>所有已登录学生都可以在课程广场看到</small></span></label>${classOptions}</fieldset>${publicationView}<div class="row publication-actions"><span class="publication-action-hint">${publication?.status==='published'?'这就是你要找的更新入口：点击右侧按钮生成新学生端版本。':'发布后，按钮会变为“更新发布版本”。'}</span>${btn(publicationAction,'publish',true)}</div></div></section>`;
  }
  // 长课件可用性（用户反馈："课件拉的太长已经不方便使用和页面美观"）：
  // 编辑区按**小节标题**折叠显示，默认展开第一组。只动显示、不动数据：
  // 块元素本身只是换到 <details> 里面，索引与保存逻辑照旧（保存按 data-qmd-index / 数组下标走）。
  function collapseEditorSections(){
    if(activePage!=='editor')return;
    const list=content.querySelector('#qmd-block-list');
    if(!list||list.dataset.grouped==='1')return;
    try{
      const items=[...list.children].filter(node=>node.tagName==='ARTICLE');
      if(items.length<12)return;                 // 短课件不折叠（折叠反而更麻烦）
      const groups=[];let group=null;
      for(const item of items){
        const label=item.querySelector('.qmd-block-label');
        const heading=label&&/heading/.test(label.textContent||'');
        const titleInput=item.querySelector('[data-qmd-index]');
        if(heading||!group){
          group=document.createElement('details');
          group.className='block-group';
          group.dataset.disclosureKey='section:'+String(state.blocks[Number(item.id.replace('edit-block-',''))]?.id||item.id);
          group.open=groups.length===0;
          const summary=document.createElement('summary');
          const text=(titleInput&&(titleInput.value||titleInput.textContent))||item.textContent||'小节';
          summary.textContent=String(text).trim().replace(/\s+/g,' ').slice(0,70)||'小节';
          group.appendChild(summary);
          groups.push(group);
          list.appendChild(group);
        }
        group.appendChild(item);
      }
      if(groups.length>1)list.dataset.grouped='1';
      else groups.forEach(node=>{while(node.firstChild)list.appendChild(node.firstChild);node.remove();});
    }catch(error){/* 折叠只是显示优化：出问题就让页面保持原样，绝不因此坏掉编辑 */}
  }
  function syncGlobalJobProgress(){
  try{
    if(state.stage==='generating'&&!stopped()){
      const percent=Number.isFinite(state.jobProgress)?Math.round(state.jobProgress):(state.jobTotalItems?Math.round(100*(state.jobCompletedItems||0)/state.jobTotalItems):0);
      const label=state.jobOperation==='word_to_qmd'?'正在转换教材格式':(state.jobStageLabel||'正在生成课程资源');
      window.jinkeProgress?.show(percent,label);
    }else{
      window.jinkeProgress?.hide();
    }
  }catch(error){}
}
function render(){
    if(!['upload','editor','review','materials'].includes(activePage))return;
    disclosures.remember();
    if(activePage==='editor'&&state.wordAuthoringActive){
      content.innerHTML=head('课程编辑','根据已确认的 Word 范围，制作、审核并按需修订教学资源。')+steps(2)+capabilityPanel()+wordAuthoring.render();
      bind();wordAuthoring.bind();disclosures.restore(JSON.stringify([activePage,state.sourceDocumentId,'word-authoring']));window.jinkeProgress?.hide();return;
    }
    // **状态块按归属收敛**（用户反馈"页面布局有点乱"）：过去这几块在每一页都堆一遍，
    // 现在各自只出现在真正需要它的页面。
    //  · 能力就绪：只在课程编辑的「制作设置」折叠区出现 —— 制作页首屏与素材管理/预览页不再展示模型横幅（模型状态移到账号设置）
    //  · 审核草稿：只在课程编辑与预览与发布出现 —— 导入/素材管理阶段根本没有草稿
    const top=activePage==='editor'?capabilityPanel():'';
    const bottom=(activePage==='editor'||activePage==='review')?reviewDraftPanel():'';
    // 用户明确要求："预览与发布直接展示学生视角就行……不需要单独一项一项测试"。
    // 原先这里被我加过一个"交互测试"面板 —— 撤掉，进这一页就直接给能点的学生视角。
    const videoUndo=activePage==='editor'&&state.videoUndo?`<div class="workflow-note"><span>视频${({insert:'插入',move:'移动',delete:'删除'})[state.videoUndo.kind]}已修改</span>${btn('撤销上次视频操作','video-undo')}</div>`:'';
    content.innerHTML=top+videoUndo+resourceSummaryPanel()+(activePage==='materials'?materialsPage():activePage==='review'?reviewPage():state.stage==='generating'?generationPage():activePage==='editor'?editorPage():state.stage==='outline'?outlinePage():uploadPage())+bottom+videoPanel();bind();collapseEditorSections();if(activePage==='materials')loadMaterials();
    disclosures.restore(JSON.stringify([activePage,state.sourceDocumentId||'new',state.stage]));syncGlobalJobProgress();
  }
  function chooseFile(file){if(!file)return;capture();if(!/\.(docx?|pdf)$/i.test(file.name)){notify('请选择 .docx、.doc 或 PDF 文件。',true);return;}const meta={courseTitle:state.courseTitle,audience:state.audience,learningObjectives:state.learningObjectives};invalidateJobRead();state={...initial(),...meta,file,fileName:file.name,chapterTitle:file.name.replace(/\.[^.]+$/,'')};render();}
  function uploadSource(form,onProgress){
    return new Promise((resolve,reject)=>{
      const xhr=new XMLHttpRequest();
      xhr.open('POST','/api/v1/source-documents/uploads',true);
      xhr.withCredentials=true;
      xhr.setRequestHeader('X-CSRF-Token',identity()?.csrf_token||'');
      xhr.setRequestHeader('Idempotency-Key',crypto.randomUUID());
      xhr.timeout=300000;
      xhr.upload.onprogress=(event)=>{if(event.lengthComputable&&event.total>0)onProgress(Math.min(99,Math.round(100*event.loaded/event.total)));};
      xhr.onload=()=>{
        let data={};
        try{data=JSON.parse(xhr.responseText||'{}');}catch(error){reject(new Error(xhr.status===200?'上传响应解析失败，请重试。':('上传失败（HTTP '+xhr.status+'），请重试。')));return;}
        if(xhr.status<200||xhr.status>=300){reject(new Error(data.message||'教材上传失败'));return;}
        resolve(data);
      };
      xhr.onerror=()=>reject(new Error('教材上传中断，请检查网络后重试。'));
      xhr.ontimeout=()=>reject(Object.assign(new Error('上传超时（300 秒），请重试；已上传的临时文件不会被计入课件。'),{code:'REQUEST_TIMEOUT'}));
      xhr.send(form);
    });
  }
  function importProgressView(){
    if(!state.importing&&!state.importError)return '';
    if(state.importError)return `<section class="panel import-progress import-progress-error" role="alert"><div class="panel-body"><h3>教材导入没有完成</h3><p>${esc(state.importError)}</p><p class="muted">文件没有丢失，可以重新上传；已上传的临时文件不会被计入课件。</p><div class="row"><button type="button" class="btn primary" data-course-action="upload">重新上传</button></div></div></section>`;
    const percent=state.importPercent;
    const phaseText=state.importPhase==='uploading'?`正在上传教材${percent!=null?` · ${percent}%`:''}…`:state.importPhase==='preparing'?'正在准备目录…':'正在解析教材结构…';
    return `<section class="panel import-progress" role="status" aria-live="polite"><div class="panel-body">
      <div class="import-progress-head"><span class="import-spinner" aria-hidden="true"></span><div><strong>${esc(state.importFileName||'教材')}</strong><p id="import-phase-text">${phaseText}</p></div></div>
      <div class="import-bar" role="progressbar" aria-valuemin="0" aria-valuemax="100" ${percent!=null?`aria-valuenow="${percent}"`:'aria-valuetext="正在解析"'}> <i id="import-bar-fill" style="width:${percent!=null?percent:100}%"></i></div>
      <p class="import-hint">通常需要 10–30 秒；页数多或扫描件会更久，请保持页面打开。<span class="job-timing" data-job-timer data-start="${state.importStartedAt}"></span></p>
    </div></section>`;
  }
  function paintImportProgress(){
    const fill=document.getElementById('import-bar-fill');
    const text=document.getElementById('import-phase-text');
    if(fill&&state.importPercent!=null)fill.style.width=state.importPercent+'%';
    if(text&&state.importPhase==='uploading'&&state.importPercent!=null)text.textContent=`正在上传教材 · ${state.importPercent}%…`;
  }
  async function upload(){
    capture();
    if(!state.file)throw new Error('请先选择教材文件。');
    if(state.importing)throw new Error('教材正在处理中，请稍候。');
    state.importing=true;state.importPhase='uploading';state.importPercent=0;state.importError='';
    state.importStartedAt=Date.now();state.importFileName=state.file.name;
    render();
    window.jinkeProgress?.show(0,'正在上传教材');
    try{
      const form=new FormData();form.append('file',state.file,state.file.name);
      const data=await uploadSource(form,percent=>{
        state.importPercent=percent;state.importPhase='uploading';
        window.jinkeProgress?.show(percent,'正在上传教材');
        paintImportProgress();
      });
      state.importPhase='parsing';state.importPercent=null;
      window.jinkeProgress?.show(null,'正在解析教材结构');
      paintImportProgress();
      state.sourceDocumentId=data.source_document_id||data.id;
      state.sourceVersionId=data.source_document_version_id||data.version_id||state.sourceDocumentId;
      if(!state.sourceDocumentId)throw new Error('上传响应缺少教材版本。');
      const parsed=data.parse_result||await api('/source-document-versions/'+encode(state.sourceVersionId)+'/parse-result');
      state.importPhase='preparing';
      window.jinkeProgress?.show(null,'正在准备目录');
      paintImportProgress();
      const outlineSource=normalizeOutline(parsed);
      state.outlineSource=outlineSource;
      state.outline=outlineSource.map(x=>({...x,selected:false}));
      state.directoryEdit={renames:{},levels:{},removed:[],added:[]};
      state.warnings=parsed.warnings||[];
      state.ocrPages=(parsed.summary&&parsed.summary.ocr_required_pages)||[];
      state.stage='outline';
      state.importing=false;state.importPhase='';state.importStartedAt=0;state.importPercent=null;state.importError='';
      remember();render();window.jinkeProgress?.hide();
      notify('教材已解析，请核对目录并选择生成范围。');
    }catch(error){
      state.importing=false;state.importPhase='';state.importStartedAt=0;
      state.importError=error&&error.message?error.message:'教材导入失败，请重试。';
      render();window.jinkeProgress?.hide();
      notify(state.importError,true);
    }
  }
  async function confirm(){
    capture();if(!state.sourceVersionId)throw new Error('教材版本缺失，请重新导入。');if(directoryEditPending())throw new Error('还有未应用的目录修改，请先点「应用目录修改」。');if(!state.includeFullText&&!selected().length)throw new Error('请至少选择一个小节，或选择完整教材。');
    const epoch=contextEpoch,sourceId=state.sourceDocumentId,version=state.sourceVersionId;
    const current=()=>epoch===contextEpoch&&sourceId===state.sourceDocumentId&&version===state.sourceVersionId;
    const body={chapter_ids:selected(),include_full_text:state.includeFullText,course_title:state.courseTitle,chapter_title:state.chapterTitle,audience:state.audience,learning_objectives:state.learningObjectives};
    if(isWordSource())await wordAuthoring.requireReady();else await requireGenerationReady();if(!current())return;
    const output=await api('/source-document-versions/'+encode(version)+'/confirm-outline',{method:'POST',body});if(!current())return;
    state.chapterId=output.chapter_id||'';
    if(isWordSource()){
      state.dryRun=false;state.dirty=false;state.wordAuthoringActive=true;state.stage='word-authoring';activePage='editor';
      state.wordAuthoringJob={status:'submitting',stage:'making',detail:'正在提交 Word 教案制作任务。',artifacts:[]};
      location.hash='editor';remember();render();
      try{await wordAuthoring.start();}catch(error){state.wordAuthoringJob={...state.wordAuthoringJob,status:'failed',error_message:error.message};remember();render();throw error;}
      return;
    }
    normalizeOutput(output);state.dirty=false;remember();await generate('word_to_qmd');
  }
  async function generate(operation,retry=null,refinement=null){
    capture();if(refinement)state.dryRun=false;const entryEpoch=contextEpoch,entrySource=state.sourceDocumentId;
    const entryCurrent=()=>entryEpoch===contextEpoch&&entrySource===state.sourceDocumentId;
    if(state.dirty){await save();if(!entryCurrent())return;}if(!state.sourceDocumentId)throw new Error('请先导入教材并确认目录。');await requireGenerationReady();if(!entryCurrent())return;
    invalidateJobRead();const epoch=contextEpoch;state.jobRefreshMessage='';state.jobLastCheckedAt='';state.jobProviderRetry=null;state.completedResultJobId='';state.restoredJobId='';
    state.stage='generating';state.jobOperation=operation;state.jobStartedAt=Date.now();lastJobRenderKey='';state.jobId='';state.jobStage='';state.jobStageLabel='';state.jobError='';state.jobErrorCode='';state.jobErrorDetails=null;state.jobPollError='';state.jobPollFailures=0;state.jobPollAttempts=0;state.jobScope=null;state.candidateAvailable=false;state.reviewDraft=null;state.reviewDraftJobId='';state.jobStatus='submitting';state.jobProgress=null;state.jobCompletedItems=null;state.jobTotalItems=null;render();
    try{const output=await api('/generation-jobs',{method:'POST',body:{source_document_id:state.sourceDocumentId,source_version_id:state.sourceVersionId,operation,pipeline_version:pipelineVersion,chapter_ids:selected(),learning_objectives:state.learningObjectives,requested_outputs:['interactive_content','experiment','quiz'],dry_run:state.dryRun,preset_id:state.presetId||undefined,authoring_requirements:state.authoringRequirements||'',...(refinement?{...refinement,expected_head_revision_id:state.headRevisionId}:{}),...(retry&&Array.isArray(retry.chunks)&&retry.chunks.length?{retry_chunks:retry.chunks,expected_total_batches:retry.total||undefined}:{})}});if(epoch!==contextEpoch)return;state.jobId=output.job_id||output.id;if(!state.jobId)throw new Error('生成响应缺少任务编号。');state.jobStatus=output.status||'queued';receiveJobProgress(output);remember();
      // 目录确认后任务已进入“课程编辑”阶段：URL 同步到 editor，侧栏高亮/面包屑随之一致；
      // 教材导入页在离开后回归初始状态（见 mount）。
      if(typeof location!=='undefined'&&location.hash!=='#editor'){try{location.hash='#editor';}catch(error){}}}catch(error){if(epoch!==contextEpoch)return;state.jobStatus='failed';state.jobError=error.message;state.jobErrorCode=error.code||'';state.jobErrorDetails=error.details||null;render();throw error;}
    await readJob();
  }
  function scheduleJobPoll(){
    if(stopped())return;
    // 轮询上限：极长任务不无限请求（问题清单 P1-27），把控制权交回教师。
    if((state.jobPollAttempts||0)>=JOB_POLL_MAX_ATTEMPTS){state.jobPollError='任务状态刷新次数已达上限，请点“刷新状态”继续查看。';render();return;}
    // 页面在后台时不轮询，切回来立刻补一次（问题清单 P1-27）。
    if(typeof document!=='undefined'&&document.hidden)return;
    const interval=(state.jobPollAttempts||0)>=JOB_POLL_SLOW_AFTER?JOB_POLL_SLOW_MS:JOB_POLL_INTERVAL_MS;
    clearTimeout(timer);
    timer=setTimeout(()=>{state.jobPollAttempts=(state.jobPollAttempts||0)+1;readJob().catch(error=>notify(error.message,true));},interval);
  }
  function readJob(){
    if(!state.jobId)return Promise.resolve();
    if(pollRequest?.epoch===contextEpoch&&pollRequest.jobId===state.jobId)return pollRequest.promise;
    clearTimeout(timer);timer=null;
    const request={jobId:state.jobId,sourceId:state.sourceDocumentId,epoch:contextEpoch,headRevisionId:state.headRevisionId};
    const current=()=>request.epoch===contextEpoch&&request.jobId===state.jobId&&request.sourceId===state.sourceDocumentId;
    pollRequest=request;
    request.promise=(async()=>{
      try{
        const job=await api('/generation-jobs/'+encode(request.jobId));if(!current())return;
        state.jobStatus=job.status==='succeeded'&&!generationIsComplete(job)?'running':job.status;state.jobOperation=job.operation||state.jobOperation;state.jobError=job.error_message||'';receiveJobProgress(job);
        if(job.status==='succeeded'&&!generationIsComplete(job)){state.jobStage='finalizing';state.jobStageLabel='等待关联活动任务完成';state.jobProgress=Math.min(state.jobProgress||99,99);}
        if(state.restoredJobId===request.jobId&&['running','queued'].includes(job.status))state.restoredJobId='';
        state.jobPollFailures=0;state.jobPollAttempts=0;state.jobLastCheckedAt=new Date().toLocaleTimeString('zh-CN',{hour12:false});
        if(job.provider)state.providers[job.operation||state.jobOperation]=job.provider;
        if(generationIsComplete(job)){
          const output=await api('/generation-jobs/'+encode(request.jobId)+'/result');if(!current())return;
          const outputRevision=output.head_revision_id||output.qmd_revision_id||output.revision_id;
          // A historical successful job must not replace a newer saved teacher
          // revision when the source is reopened from recent imports.
          const headChanged=state.headRevisionId!==request.headRevisionId;
          const newerSaved=(headChanged||state.restoredJobId===request.jobId)&&state.headRevisionId&&outputRevision&&state.headRevisionId!==outputRevision&&(headChanged||state.headRevisionId!==job.input_revision_id);
          if(!newerSaved)normalizeOutput(output,{preserveDirty:true});
          else state.completionNoticeJobId=request.jobId;
          remember();
          if(state.jobOperation==='word_to_qmd'){
            if(newerSaved){state.stage='editor';render();return job;}
            await generate('qmd_to_resources');return;
          }
          state.completedResultJobId=request.jobId;state.stage='editor';remember();
          if(['upload','editor'].includes(activePage)){history.replaceState(null,'','#editor');activePage='editor';render();window.dispatchEvent(new HashChangeEvent('hashchange'));}else if(activePage==='review')render();
          showCompletion();
        }else{
          if(stopped())state.stage=state.reviewDraftJobId===state.jobId?'editor':'generating';
          const key=jobRenderKey();
          if(key!==lastJobRenderKey){lastJobRenderKey=key;render();}
          else{const stamp=document.getElementById('job-last-checked');if(stamp&&state.jobLastCheckedAt)stamp.textContent='最近检查：'+state.jobLastCheckedAt;}
          scheduleJobPoll();
        }
        return job;
      }catch(error){
        if(!current())return;
        state.jobPollError=error.code==='REQUEST_TIMEOUT'?error.message:'任务状态更新失败，请刷新任务。';state.jobPollFailures=(state.jobPollFailures||0)+1;state.jobPollAttempts=(state.jobPollAttempts||0)+1;render();if(!stopped()&&!(typeof document!=='undefined'&&document.hidden)){const delay=Math.min(30000,2000*Math.pow(1.6,state.jobPollFailures-1));clearTimeout(timer);timer=setTimeout(()=>readJob().catch(()=>{}),delay);}throw error;
      }finally{if(pollRequest===request)pollRequest=null;}
    })();
    return request.promise;
  }
  async function refreshJob(){
    if(refreshRequest)return refreshRequest.promise;
    if(!state.jobId){notify('当前没有可刷新的生成任务。',true);return;}
    const request={epoch:contextEpoch,jobId:state.jobId};refreshRequest=request;
    state.jobRefreshMessage='正在获取服务器最新状态…';render();
    request.promise=(async()=>{
      try{
        const job=await readJob();if(request.epoch!==contextEpoch||state.jobId!==request.jobId)return;
        state.jobRefreshMessage=stopped()?`已刷新：任务已停止。${state.jobError||'可查看详情或重试。'}`:state.jobStatus==='succeeded'?'已刷新：课程已生成完成。':`已刷新：${state.jobStageLabel||'任务仍在处理中'}，暂无完成结果。`;
        if(job&&state.jobStatus==='succeeded')showCompletion();
      }catch(error){if(request.epoch===contextEpoch)state.jobRefreshMessage=error.message;throw error;}
      finally{if(refreshRequest===request){refreshRequest=null;render();}}
    })();
    return request.promise;
  }
  async function cancelJob(){
    if(!state.jobId)throw new Error('当前没有可停止的生成任务。');
    const output=await api('/generation-jobs/'+encode(state.jobId)+'/cancel',{method:'POST',body:{}});
    state.jobStatus=output.status||'cancelled';
    if(state.jobStatus==='cancelled'){
      state.jobCancelRequested=false;
      state.jobRefreshMessage='';
      if(typeof invalidateJobRead==='function')invalidateJobRead();
      if(typeof render==='function')render();
      window.jinkeProgress?.hide();
      notify('已停止生成。已完成的阶段已保留。');
    }else{
      // 理论上服务端会立即落 cancelled；兜底仍显示正在停止，但不再长时间等待。
      state.jobRefreshMessage='正在停止…';
      render();
      notify('已请求停止生成。');
    }
  }
  function downloadDraftCopy(){
    const payload={source_document_id:state.sourceDocumentId,saved_from:'local-unsaved',
      base_revision_id:state.headRevisionId,course_title:state.courseTitle,
      chapter_title:state.chapterTitle,audience:state.audience,
      learning_objectives:state.learningObjectives,
      blocks:state.blocks.map(block=>{const {structured,...rest}=block;return {...rest,content:block.content};})};
    const blob=new Blob([JSON.stringify(payload,null,2)],{type:'application/json;charset=utf-8'});
    const url=URL.createObjectURL(blob),link=document.createElement('a');
    link.href=url;
    link.download=(state.chapterTitle||'课程').replace(/[\\/:*?"<>|]/g,'_')+'-未保存副本.json';
    link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
  }
  function openConflictDialog(){
    const sourceId=state.sourceDocumentId;
    openDialog('课程已被更新，你的修改还没保存',`<p>服务器上已有更新的版本。为避免覆盖别人的改动，这次保存没有写入。</p><p class="muted">你的修改仍保留在当前页面：可以先下载一份副本，再决定是否载入最新版本。</p><div class="stack"><button type="button" class="btn" data-conflict-action="download">下载我的修改副本</button><button type="button" class="btn primary" data-conflict-action="reload">放弃我的修改，载入最新版本</button><button type="button" class="btn" data-dialog-close>先不处理</button></div>`);
    dialog.classList.add('course-dialog');
    dialogBody.querySelectorAll('[data-conflict-action]').forEach(button=>{button.onclick=async()=>{
      if(button.dataset.conflictAction==='download'){
        try{downloadDraftCopy();notify('副本已下载，包含当前未保存的修改。');}
        catch(error){notify(error.message,true);}
        return;
      }
      button.disabled=true;
      try{
        dialog.close();
        state.dirty=false;
        await resume(sourceId);
        notify('已载入服务器上的最新版本；你之前的修改没有保存。');
      }catch(error){button.disabled=false;notify(error.message,true);}
    };});
  }
  async function save(){
    capture();if(!state.sourceDocumentId||!state.blocks.length)throw new Error('当前没有可保存的教材内容。');
    const epoch=contextEpoch,sourceId=state.sourceDocumentId;
    const blocks=state.blocks.map((block,index)=>{let value=block.content;if(block.structured&&typeof value==='string'){try{value=JSON.parse(value);}catch{throw new Error(`内容块 ${index+1} 的表格 / 公式 JSON 格式有误，请修正后保存。`);}}const {structured,...rest}=block;return {...rest,content:value};});
    let output;
    try{
      output=await api('/resource-revisions/'+encode(state.sourceDocumentId),{method:'POST',body:{blocks,course_title:state.courseTitle,chapter_title:state.chapterTitle,audience:state.audience,learning_objectives:state.learningObjectives,expected_head_revision_id:state.headRevisionId||undefined}});
    }catch(error){
      // 冲突不再是"只弹一句提示"：给出下载副本 / 载入最新版本两条真实出路。
      if(error.code==='REVISION_CONFLICT'){openConflictDialog();throw new Error('课程已被更新，请在弹出窗口中选择处理方式。');}
      throw error;
    }
    if(epoch!==contextEpoch||sourceId!==state.sourceDocumentId)return;
    if(!output.revision_id&&!output.head_revision_id)throw new Error('服务器未返回已保存版本。');normalizeOutput(output);state.dirty=false;
    // 影响面如实带回：教师要知道这次改动动了哪些讲解（T5.4）。
    state.narrationImpact=output.narration_impact||null;
    state.reviewAcknowledged=false;remember();
    try{
      const published=await api('/source-documents/'+encode(sourceId)+'/publication');
      if(epoch!==contextEpoch||sourceId!==state.sourceDocumentId)return;
      state.reviewBlockers=Array.isArray(published.review_blockers)?published.review_blockers:[];
    }catch(error){
      if(epoch!==contextEpoch||sourceId!==state.sourceDocumentId)return;
      notify('内容已保存，但发布检查暂时无法刷新，请重新进入课件后检查。',true);
    }
    return output;
  }
  async function download(){capture();if(state.dirty)await save();if(!state.qmd)throw new Error('当前没有可导出的已保存 QMD。');const blob=new Blob([state.qmd],{type:'text/markdown;charset=utf-8'}),url=URL.createObjectURL(blob),a=document.createElement('a');a.href=url;a.download=(state.chapterTitle||'jinke-course').replace(/[\\/:*?"<>|]/g,'_')+'.qmd';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);render();}
  // 两种导出**各自可用、不互相迁就**（T6.4 / §2.9 F3）。
  async function exportHtml(profile='archive'){
    capture();if(state.dirty)await save();if(!state.sourceDocumentId)throw new Error('请先导入并生成课程内容。');
    const student=profile==='student';
    const response=await fetch('/api/v1/source-documents/'+encode(state.sourceDocumentId)+'/export-html?profile='+profile,{credentials:'same-origin',headers:{'X-Jinke-Portal':'teacher'}});
    if(!response.ok){let error;try{error=await response.json();}catch{}throw new Error(error?.message||(response.status===401?'登录已失效，请重新登录。':'HTML 导出失败，请重试。'));}
    const blob=await response.blob(),url=URL.createObjectURL(blob),link=document.createElement('a');
    link.href=url;link.download=(state.chapterTitle||'jinke-course').replace(/[\\/:*?"<>|]/g,'_')+(student?'_学生版.html':'_教师存档版.html');document.body.append(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);
    render();
    notify(student?'学生版已导出：含讲解与互动，讲解音频需要联网播放。':'教师存档版已导出：轻量、不含音频，讲稿文本附在文末。');
  }
  async function publish(confirmed=false){
    capture();if(state.dirty)await save();if(!state.sourceDocumentId)throw new Error('请先导入并生成课程内容。');
    if(!state.releasePublic&&!state.releaseClassroomIds.length)throw new Error('请至少选择公开课程或一个班级。');
    if(state.reviewBlockers.length&&!state.reviewAcknowledged)throw new Error('发布前还有未复核的检查项，请先勾选确认。');
    const wasPublished=state.publication?.status==='published';
    if(wasPublished&&!confirmed){
      const available=typeof classrooms==='function'?classrooms():[];
      const scopes=[state.releasePublic?'公开课程':null,...available.filter(item=>state.releaseClassroomIds.includes(item.id)).map(item=>item.name)].filter(Boolean).join('、')||'已选择的班级';
      openDialog('更新学生端版本？',`<p>这门课已有学生端版本${state.publication.version?`（${esc(state.publication.version)}）`:''}。继续发布会把当前内容作为<strong>新版本</strong>推送给学生，旧版本记录仍会保留。</p><p class="muted">发布范围：${esc(scopes)}</p><div class="form-actions"><button type="button" class="btn" data-dialog-close>取消</button><button type="button" class="btn primary" id="publish-update-confirm">确认更新发布</button></div>`);
      dialogBody.querySelector('#publish-update-confirm').onclick=async event=>{event.currentTarget.disabled=true;dialog.close();try{await publish(true);}catch(error){notify(error.message,true);}};
      return;
    }
    let output;
    try{
      output=await api('/source-documents/'+encode(state.sourceDocumentId)+'/publish',{method:'POST',body:{public:state.releasePublic,classroom_ids:state.releaseClassroomIds,
        // 逐项确认（T6.2）：确认是显式动作，服务端会记入审计。
        acknowledged_review_items:state.reviewAcknowledged?state.reviewBlockers.map(item=>item.id):[]}});
    }catch(error){
      if(error.code==='REVIEW_REQUIRED'){
        // 服务端才是权威：以它返回的阻断项为准刷新界面，而不是相信本地那份。
        const blockers=Array.isArray(error.details?.blockers)?error.details.blockers:[];
        if(blockers.length)state.reviewBlockers=blockers;
        state.reviewAcknowledged=false;render();
        notify(error.message,true);return;
      }
      if(error.code==='CONTENT_REVIEW_FAILED'){
        const details=error.details||{},findings=(Array.isArray(details.findings)?details.findings:[]).map(item=>`<li><strong>${esc(item.where||'课件内容')}</strong><p>${esc(item.message||'')}</p></li>`).join('');
        openDialog('公开发布未通过内容快检',`<p>公开课程会进入所有已登录学生的课程广场，因此发布前会先做一次内容快检。请修改后再试，或改为只发布到班级。</p>${findings?`<ul>${findings}</ul>`:''}${details.configured===false?'<p class="muted">当前未配置运营方快检规则，本次只做了机械检查（控制字符）。</p>':''}<div class="form-actions"><button type="button" class="btn" data-dialog-close>知道了</button></div>`);
        dialog.classList.add('course-dialog');
        return;
      }
      throw error;
    }
    state.publication=output;state.reviewAcknowledged=false;render();notify(wasPublished?'学生端已更新为新版本。已授权学生刷新课程列表即可看到。':'课程已发布到学生端。符合授权的学生刷新课程列表即可看到。');
  }
  // Shows which confirmed narrations will ship with the next published version.
  function narrationSummary(){
    const info=state.narrationInfo;
    if(!info||info.sourceId!==state.sourceDocumentId)return '';
    const ready=info.items.filter(item=>item.narration?.status==='ready'),pending=info.items.filter(item=>item.narration&&item.narration.status!=='ready');
    if(!ready.length&&!pending.length)return `<div class="workflow-note narration-note"><strong>智慧讲解</strong><span>本课程还没有制作讲解（智慧讲解＝给每个小节自动写讲解词并配音），发布不受影响。需要时可点击上方“返回智慧讲解”。</span></div>`;
    return `<div class="workflow-note narration-note"><strong>智慧讲解</strong><span>${ready.length?`${ready.length} 个小节的讲解已确认，会随本次发布给学生：${ready.map(item=>esc(item.title)).join('、')}。`:'还没有确认的讲解。'}${pending.length?` 另有 ${pending.length} 个小节尚未确认，不会发布。`:''}</span></div>`;
  }
  // 视频是**可选出口**（§2.9 F1）：放在讲解之后，由教师按需触发。
  // 先前只有引擎没有入口 —— 能力真跑通过，但教师在界面上点不到（这就是"能跑不能用"）。
  // OCR 队列（T1.1 的界面半边）：状态查询 + 排队。只在确认目录页出现（那里才谈得上"要不要识别"）。
  async function loadOcrQueue(force){
    if(!state.sourceDocumentId||(state.ocrQueueLoaded&&!force))return;
    state.ocrQueueLoaded=true;
    try{state.ocrQueue=await api('/source-documents/'+encode(state.sourceDocumentId)+'/ocr-queue');}
    catch{state.ocrQueue=null;}
    if(activePage==='upload'&&state.stage==='outline')render();
  }
  async function enqueueOcr(){
    if(state.ocrQueueBusy||!state.sourceDocumentId)return;
    state.ocrQueueBusy=true;render();
    try{
      state.ocrQueue=await api('/source-documents/'+encode(state.sourceDocumentId)+'/ocr-queue',{method:'POST'});
      const count=Number(state.ocrQueue?.queued)||0;
      notify(count?`已把 ${count} 页排进识别队列。服务器上运行 ${state.ocrQueue.worker_command} 即可开始。`:'这份教材没有需要识别的扫描页。');
    }catch(error){
      notify(error&&error.message?error.message:'排队失败，请稍后重试。',true);
    }
    state.ocrQueueBusy=false;render();
  }
  // ②素材管理（用户拍板的五页 IA 的第二页）。
  // 之前**完全没有这一页**：上传过的素材只在别处露个名字，解析状态、扫描页、
  // 是否已生成课件、能不能打开继续编辑 —— 全都看不到，教师只能靠记忆。
  async function loadMaterials(force){
    if(state.materialsLoaded&&!force)return;
    state.materialsLoaded=true;
    try{const data=await api('/source-documents');state.materials=Array.isArray(data&&data.items)?data.items.filter(item=>!item.generation_evidence?.class_html_import):[];}
    catch{state.materials=null;}
    if(activePage==='materials')render();
  }
  async function draftHistory(){
    capture();
    const sourceId=state.sourceDocumentId,epoch=contextEpoch;
    const data=await api('/source-documents/'+encode(sourceId)+'/revisions');
    if(epoch!==contextEpoch)return;
    const names={directory_confirmed:'确认目录',qmd_generated:'整理正文',resources_generated:'生成课程资源',teacher_edit:'教师编辑',draft_restored:'恢复历史草稿'};
    openDialog('草稿保存历史',`<p>恢复正文、教学目标、资源、审核记录和视频顺序。已发布的学生版本需重新发布才会更新。</p><ol class="version-list">${(data.items||[]).map(item=>`<li class="version-row"><div><strong>${esc(names[item.kind]||'保存编辑版本')}</strong><small>${esc(String(item.created_at||'').replace('T',' ').slice(0,19))} · ${item.blocks} 个正文块 · ${item.resources} 项资源</small></div>${item.current?'<span class="tag">当前草稿</span>':`<button type="button" class="btn" data-draft-restore="${esc(item.revision_id)}">恢复此草稿</button>`}</li>`).join('')}</ol>${(data.items||[]).length<2?'<p>还没有更早的保存版本。</p>':''}`);
    dialogBody.querySelectorAll('[data-draft-restore]').forEach(button=>button.onclick=()=>{dialog.close();confirmDraftRollback(button.dataset.draftRestore,data.head_revision_id);});
  }
  function confirmDraftRollback(revisionId=null,expected=state.headRevisionId){
    capture();const sourceId=state.sourceDocumentId,epoch=contextEpoch;
    openDialog('恢复课件草稿',`<p>将恢复${revisionId?'所选历史草稿':'上一个保存版本'}，保留当前已保存版本，可再从历史中恢复。</p>${state.dirty?'<p role="alert">当前未保存的修改会被放弃；如需保留，请取消并先保存。</p>':''}<p class="muted">学生端已发布内容需重新发布才会更新。</p><div class="form-actions"><button type="button" class="btn" data-dialog-close>取消</button><button type="button" class="btn primary" id="draft-rollback-confirm">确认恢复</button></div>`);
    dialogBody.querySelector('#draft-rollback-confirm').onclick=async event=>{
      const button=event.currentTarget;button.disabled=true;
      try{
        if(epoch!==contextEpoch)throw new Error('已切换课件，请重新操作。');
        await api('/source-documents/'+encode(sourceId)+'/rollback',{method:'POST',body:{expected_head_revision_id:expected,...(revisionId?{revision_id:revisionId}:{})}});
        dialog.close();await resume(sourceId,{suppressCompletion:true});notify('已恢复草稿；可从保存历史恢复其他版本。');
      }catch(error){button.disabled=false;notify(error.message,true);}
    };
  }
  async function confirmDeleteSource(sourceId){
    const item=state.materials?.find(row=>row.source_document_id===sourceId);
    const expected=item?.head_revision_id||(sourceId===state.sourceDocumentId?state.headRevisionId:null);
    const title=item?.chapter_title||item?.filename||state.chapterTitle||'当前课件';
    let publication=null;
    try{
      const data=await api('/source-documents/'+encode(sourceId)+'/publication');
      publication=data.publication||null;
    }catch(error){
      if(error.status!==404){notify('暂时无法确认发布状态：'+error.message,true);return;}
    }
    const published=publication?.status==='published';
    const titleText=published?'删除已发布课件？':'删除这份课件？';
    const body=published
      ? `<p>“${esc(title)}”<strong>已经发布到学生端</strong>${publication.version?`（版本 ${esc(shortRevision(publication.version))}）`:''}。</p><p>删除后会立即从学生端撤回，学生将无法继续访问这门课。</p><p class="muted">教材、视频和历史版本都会保留。误删后可以在「已删除课件」恢复；恢复后需要重新发布，学生才会再看到。</p>`
      : publication
        ? `<p>“${esc(title)}”当前已从学生端撤回。</p><p>删除只会移除这份教师草稿，<strong>不会影响学生端</strong>。</p><p class="muted">教材和历史版本会保留，误删后可以在「已删除课件」恢复。</p>`
        : `<p>“${esc(title)}”<strong>还没有发布到学生端</strong>。</p><p>删除只会移除这份草稿，学生端不会有任何变化。</p><p class="muted">教材和历史版本会保留，误删后可以在「已删除课件」恢复。</p>`;
    openDialog(titleText, body+`<div class="form-actions"><button type="button" class="btn" data-dialog-close>取消</button><button type="button" class="btn ${published?'':'primary'}" id="source-delete-confirm">${published?'删除并撤回学生端':'删除课件'}</button></div>`);
    dialogBody.querySelector('#source-delete-confirm').onclick=async event=>{
      const button=event.currentTarget;button.disabled=true;
      try{
        await api('/source-documents/'+encode(sourceId)+(expected?'?expected_head_revision_id='+encode(expected):''),{method:'DELETE'});
        dialog.close();if(state.sourceDocumentId===sourceId){invalidateJobRead();state=initial();sessionStorage.removeItem(storageKey());}
        sources=sources.filter(row=>row.source_document_id!==sourceId);sourcePublications.delete(sourceId);
        activePage='materials';location.hash='materials';await loadMaterials(true);render();
        notify(published?'已删除并撤回学生端课程，可在「已删除课件」恢复。':'课件已删除，学生端没有变化；可在「已删除课件」恢复。');
      }catch(error){button.disabled=false;notify(error.message,true);}
    };
  }
  async function deletedSources(){
    const data=await api('/source-documents?deleted=true');
    const items=data.items||[];
    openDialog('已删除课件',`<p>这里保存已删除的课件。恢复后回到教案管理，<strong>学生端需要重新发布后才会出现</strong>。</p>${items.length?items.map(item=>`<div class="deleted-row"><div class="deleted-row-main"><strong>${esc(item.chapter_title||item.filename||'未命名课件')}</strong><span class="muted">${esc(item.filename||'')}${item.parsed_at?' · 删除前更新于 '+esc(String(item.parsed_at).replace('T',' ').slice(0,16)):''}</span></div><button type="button" class="btn small" data-source-restore="${esc(item.source_document_id)}">恢复课件</button></div>`).join(''):'<div class="deleted-empty">还没有删除过课件。</div>'}`);
    dialogBody.querySelectorAll('[data-source-restore]').forEach(button=>button.onclick=async()=>{
      button.disabled=true;
      try{
        await api('/source-documents/'+encode(button.dataset.sourceRestore)+'/restore',{method:'POST',body:{}});
        dialog.close();
        await loadMaterials(true);
        notify('课件已恢复，请检查后重新发布学生端。');
        render();
      }catch(error){button.disabled=false;notify(error.message,true);}
    });
  }
  function materialsPage(){
    const items=state.materials;
    const head0=head('素材管理','已上传的教材与各自的处理状态',btn('导入新素材','import'))+steps(1);
    if(items===null)return head0+`<section class="panel error-state" role="alert"><div class="panel-body"><h3>暂时读不到素材列表</h3><p>读取失败可能是网络或服务繁忙；可以直接重试，不会丢失已上传的教材。</p><button type="button" class="btn primary" id="materials-retry">重新加载</button></div></section>`;
  if(!Array.isArray(items))return head0+`<section class="panel" aria-busy="true"><div class="panel-body"><div class="skeleton-line" style="width:32%"></div><div class="skeleton-line"></div><div class="skeleton-line"></div></div></section><section class="panel"><div class="panel-body"><div class="skeleton-line" style="width:26%"></div><div class="skeleton-line"></div></div></section>`;
    if(!items.length)return head0+`<section class="panel empty-state"><h3>还没有任何素材</h3><p>先导入一份 Word 或 PDF 教材，平台会解析结构并等你确认范围。</p>${btn('前往导入素材','import',true)}</section>`;
    const rows=items.map(item=>{
      const id=esc(item.source_document_id||'');
      const warnings=Array.isArray(item.warnings)?item.warnings.length:0;
      const generated=Boolean(item.head_revision_id);
      const status=generated?'已生成课件':(item.status==='parsed'?'已解析，待确认范围':'处理中');
      const when=formatMinuteTime(item.created_at||item.parsed_at);
      const title=item.chapter_title||item.filename||'未命名素材';
      return `<article class="material-row" data-material="${id}">
        <div class="between"><strong>${esc(title)}</strong><span class="badge">${esc(status)}</span></div>
        <p class="muted">文件：${esc(item.filename||'—')} · 制作时间 ${esc(when)} · 解析提示 ${warnings} 条${item.resource_warnings&&item.resource_warnings.length?` · 资源提示 ${item.resource_warnings.length} 条`:''}</p>
        <p class="row"><button class="btn" data-source-id="${id}">打开继续编辑</button>${btn('删除课件','delete-source~'+(item.source_document_id||''))}</p>
      </article>`;
    }).join('');
    return head0+`<section class="panel materials-panel"><div class="panel-body"><div class="between"><strong>共 ${items.length} 份素材</strong><span class="muted">同一份教材按不同范围生成时会出现多条</span></div></section>${rows}</section>`;
  }
  function videoPanel(){
    if(!state.showVideoPanel&&!state.videoResult)return '';
    if(activePage!=='editor'&&activePage!=='review'&&!state.showVideoPanel)return '';
    const info=state.videoCapability;
    if(!state.sourceDocumentId)return '';
    const model=info&&info.model?esc(info.model):'未配置';
    const result=state.videoResult;
    const insertedIndex=result?state.blocks.findIndex(block=>block.type==='video'&&videoBody(block).media_digest===result.digest):-1;
    // ⚠️ busy 必须在 player **之前**声明：player 里用了 busy，而 const 有暂时性死区 ——
    // 原先写在后面，导致"生成完视频后再渲染面板"会抛 ReferenceError（真 bug，顺手修掉）。
    const busy=state.videoBusy;
    const creating=activePage==='editor';
    const player=result&&result.url
      ?`<video class="video-result" controls preload="metadata" src="${esc(result.url)}"></video>
        <div class="workflow-note"><span>已生成：${(result.bytes/1024/1024).toFixed(1)} MB${result.duration_seconds?` · 时长 ${Math.round(result.duration_seconds)} 秒`:''}${result.has_audio?' · 含语音讲解':''}${result.has_subtitles?' · 含同步字幕':''}。${result.reused?'（内容相同，直接复用了已有文件）':''}</span><a class="btn" href="${esc(result.url)}" download="教学视频.mp4">下载 MP4</a>${state.videoJob?.job_id&&['lesson_video','on-demand','on_demand'].includes(state.videoJob.kind)&&state.videoJob.status==='succeeded'?`<button type="button" class="btn" data-course-action="video-export~pptx">导出 PPTX</button><button type="button" class="btn" data-course-action="video-export~bundle">导出离线包</button>`:''}</div>
        ${creating?insertedIndex>=0?`<div class="video-attach"><span>此视频已在课件第 ${insertedIndex+1} 项</span>${btn('定位课件中的视频','video-locate')}</div>`:`<div class="video-attach">${videoPositionPicker()}<button type="button" class="btn" id="video-insert" ${busy||!state.videoInsertPosition?'disabled':''}>插入到所选位置</button></div>`:''}`
      :'';
    const error=state.videoError?`<div class="workflow-note video-error"><span>${esc(state.videoError)}</span></div>`:'';
    const mode=state.videoMode==='direction'?'direction':'knowledge';
    const teaching=state.videoKind!=='clip';
    const sections=state.narrationInfo?.items||[];
    const sectionId=state.videoSectionId||sections.find(item=>item.narration?.status==='ready')?.section_block_id||sections[0]?.section_block_id;
    const selected=sections.find(item=>item.section_block_id===sectionId);
    const progress=state.videoJob?.progress;
    const progressText=progress?`${esc(progress.stage||'制作中')} ${Number(progress.done)||0} / ${Number(progress.total)||1}`:'';
    return `<section class="panel video-panel" id="video-panel" aria-label="教学视频">
      <div class="panel-body">
        <strong>${creating?'视频（可选）':'视频测试'}</strong>
        <p class="row"><a class="btn primary" href="#studio-video">按需求制作教学视频</a></p>
        <details ${state.videoToolsOpen?'open':''}><summary>已有讲解导出或 Wan 短片素材（可选）</summary>
        <div class="workflow-note"><span>${creating?(teaching?'完整教学视频包含语音讲解、分镜画面与同步字幕，复用已确认配音。实际时长以讲稿音频为准。':'生成 Wan 概念短片素材，通常只有数秒；可用于片头或补充示意，会产生模型费用。模型：'+model):'播放已生成的视频，检查声音、字幕和画面；插入课件并保存后，随课程发布到学生端。'}</span></div>
        <div ${creating?'':'hidden'} class="video-create">
        <label class="field"><span>视频类型</span><select id="video-kind" ${busy?'disabled':''}><option value="teaching" ${teaching?'selected':''}>完整教学视频（含讲解和字幕）</option><option value="clip" ${teaching?'':'selected'}>Wan 短片素材</option></select></label>
        <label class="field"><span>制作小节</span><select id="video-section" ${busy?'disabled':''}>${sections.map(item=>`<option value="${esc(item.section_block_id)}" ${item.section_block_id===sectionId?'selected':''}>${esc(item.title)}${item.narration?.status==='ready'?' · 讲解已确认':''}</option>`).join('')}</select></label>
        ${teaching?`<div class="workflow-note"><span>${selected?.narration?.status==='ready'?'本节配音已确认，可以直接导出 MP4。':'请先在「智慧讲解agent」中选择约 1／2 分钟，完成配音、预览并确认，再返回这里导出。'}</span><button class="btn" data-course-action="go-narration" ${busy?'disabled':''}>打开智慧讲解agent</button></div>`:''}
        <div ${teaching?'hidden':''}>
        <div class="video-modes" role="radiogroup" aria-label="视频制作方式">
          <label><input type="radio" name="video-mode" value="knowledge" ${mode==='knowledge'?'checked':''} ${busy?'disabled':''}> 按课件知识点</label>
          <label><input type="radio" name="video-mode" value="direction" ${mode==='direction'?'checked':''} ${busy?'disabled':''}> 补充制作方向</label>
        </div>
        ${mode==='direction'
          ?`<label class="field"><span>你希望突出的方向（例如：结合零售门店的真实经营数据讲趋势）</span>
              <textarea id="video-direction" rows="2" ${busy?'disabled':''}>${esc(state.videoDirection||'')}</textarea></label>
            <div class="workflow-note"><span>⚠️ 目前是“<b>结合本课件 + 模型已有知识</b>”；<b>联网资料搜集尚未接入</b> —— 接入后会先检索分析、再结合课件写描述。</span></div>`
          :`<div class="workflow-note"><span>按所选小节的标题与正文自动拟描述，<b>不改写教材内容</b>。</span></div>`}
        </div>
        <button class="btn primary" id="video-generate" ${busy||(teaching&&selected?.narration?.status!=='ready')?'disabled':''}>${busy?'正在制作…':teaching?'制作带讲解的教学视频':'生成 Wan 短片'}</button>
        </div>
        ${progressText?`<p role="status">${progressText}</p>`:''}
        ${state.videoJob?.job_id?'<button class="btn" id="video-refresh">刷新任务状态</button>':''}
        ${creating?'':(state.videoResult?'':'<p class="row"><button class="btn" data-course-action="editor">去课程编辑制作</button></p>')}
        </details>${error}${player}
      </div>
    </section>`;
  }
  async function loadVideoCapability(){
    if(!state.sourceDocumentId)return;
    const sourceId=state.sourceDocumentId;
    try{
      const [capability,narrations,jobs]=await Promise.all([
        api('/source-documents/'+encode(sourceId)+'/video-capability'),
        api('/source-documents/'+encode(sourceId)+'/narration-sections'),
        api('/source-documents/'+encode(sourceId)+'/teaching-video-jobs')]);
      if(state.sourceDocumentId!==sourceId)return;
      state.videoCapability=capability;state.narrationInfo={sourceId,items:narrations.items||[]};
      const latest=(jobs.items||[]).at(-1);
      if(latest&&!state.videoBusy){state.videoJob=latest;if(latest.status==='succeeded')state.videoResult=latest.result;
        else if(latest.status==='failed')state.videoError=latest.error||'制作失败，可以重试并复用已完成的配音和画面';
        else if(['queued','running'].includes(latest.status)){state.videoBusy=true;pollTeachingVideo(latest.job_id,sourceId);}}
    }
    catch{state.videoCapability=null;}
    // 视频面板在**编辑页与预览页**都能看到（教师常在编辑页；只放预览页会"看不见"）
    if(activePage==='review'||activePage==='editor')render();
  }
  async function exportVideo(kind){
    const jobId=state.videoJob?.job_id;
    if(!jobId){notify('请先生成教学视频。',true);return;}
    try{
      const output=await api('/teaching-video-jobs/'+encode(jobId)+'/export',{method:'POST',body:{kind}});
      notify(output.kind==='pptx'?'PPTX 已生成，正在下载。':'离线包已生成，正在下载。');
      window.location.href=output.download_url;
    }catch(error){notify(error.message,true);}
  }
  async function generateVideo(){
    if(state.videoBusy)return;
    capture();if(state.dirty)await save();
    const sourceId=state.sourceDocumentId;
    const sectionSelect=content.querySelector('#video-section');
    state.videoSectionId=sectionSelect?.value||state.videoSectionId;
    if(state.videoKind!=='clip'){
      const entry=(state.narrationInfo?.items||[]).find(item=>item.section_block_id===state.videoSectionId);
      if(!entry?.narration||entry.narration.status!=='ready'){notify('请先制作并确认本小节的讲解配音。',true);return;}
      state.videoBusy=true;state.videoError='';state.videoResult=null;render();
      try{
        const job=await api('/source-documents/'+encode(sourceId)+'/teaching-video-jobs',{method:'POST',body:{narration_id:entry.narration.narration_id}});
        if(state.sourceDocumentId!==sourceId)return;
        state.videoJob=job;await pollTeachingVideo(job.job_id,sourceId);
      }catch(error){if(state.sourceDocumentId===sourceId){state.videoBusy=false;state.videoError=error.message;render();}}
      return;
    }
    // 两种制作方式：①按课件知识点（留空 prompt，由服务器按所选小节拟）②教师补充方向。
    const directionInput=document.getElementById('video-direction');
    if(state.videoMode!=='direction')state.videoMode='knowledge';
    if(state.videoMode==='direction'){
      state.videoDirection=directionInput?directionInput.value.trim():'';
      if(!state.videoDirection){notify('请先写一句你希望突出的方向。',true);return;}
    }
    state.videoPrompt=state.videoMode==='direction'?state.videoDirection:'';
    state.videoBusy=true;state.videoError='';state.videoResult=null;
    if(activePage==='review'||activePage==='editor')render();
    try{
      const payload={mode:state.videoMode,section_block_id:state.videoSectionId||null,
        ...(state.videoMode==='direction'?{direction:state.videoDirection}:{})};
      const result=await api('/source-documents/'+encode(sourceId)+'/videos',{method:'POST',body:payload});
      if(state.sourceDocumentId!==sourceId)return;state.videoResult=result;
    }catch(error){state.videoError=error&&error.message?error.message:'视频生成失败，请稍后重试。';}
    state.videoBusy=false;
    if(activePage==='review'||activePage==='editor')render();
  }
  async function pollTeachingVideo(jobId,sourceId){
    const epoch=contextEpoch;
    try{
      const job=await api('/teaching-video-jobs/'+encode(jobId));
      if(state.sourceDocumentId!==sourceId||contextEpoch!==epoch)return;
      state.videoJob=job;state.videoBusy=['queued','running'].includes(job.status);state.videoError=job.error||'';
      if(job.status==='succeeded'){state.videoResult=job.result;state.videoPrompt='带语音讲解的教学视频';}
      if(activePage==='editor'||activePage==='review')render();
      if(state.videoBusy)setTimeout(()=>{if(state.sourceDocumentId===sourceId&&contextEpoch===epoch)pollTeachingVideo(jobId,sourceId);},2000);
    }catch(error){if(state.sourceDocumentId===sourceId&&contextEpoch===epoch){state.videoError='状态暂时读不到，点击刷新任务状态继续查看：'+error.message;render();}}
  }
  async function loadNarrationInfo(){
    if(!state.sourceDocumentId)return;
    const sourceId=state.sourceDocumentId;
    try{const data=await api('/source-documents/'+encode(sourceId)+'/narration-sections');state.narrationInfo={sourceId,items:data.items||[]};}
    catch{state.narrationInfo=null;}
    if(activePage==='review')render();
  }
  async function loadPublication(){
    const sourceId=state.sourceDocumentId,epoch=contextEpoch;
    try{
      const output=await api('/source-documents/'+encode(sourceId)+'/publication');
      if(epoch!==contextEpoch||sourceId!==state.sourceDocumentId)return;
      state.publication=output.publication||null;
      state.reviewBlockers=Array.isArray(output.review_blockers)?output.review_blockers:[];
      state.reviewAcknowledged=false;
      if(state.publication){
        const scenes=state.publication.scenes||[];
        state.releasePublic=scenes.includes('gongkai');
        state.releaseClassroomIds=scenes.filter(scene=>scene.startsWith('banji:')).map(scene=>scene.slice(6));
      }
    }catch(error){if(epoch!==contextEpoch)return;if(error.status!==404)throw error;}
  }
  async function prepareWordCourse(){
    if(!state.wordAuthoringActive)return;
    const job=state.wordAuthoringJob;
    if(job?.status!=='succeeded')throw new Error('请先等待教案制作和质量审核完成，再进入智慧讲解agent或发布。');
    if(state.wordCourseJobId===job.job_id&&state.wordSite&&state.blocks.length)return;
    if(wordCourseRequest?.jobId===job.job_id)return wordCourseRequest.promise;
    const sourceId=state.sourceDocumentId,epoch=contextEpoch;
    const promise=(async()=>{
      const output=await api('/word-authoring/jobs/'+encode(job.job_id)+'/prepare-course',{method:'POST',body:{}});
      if(epoch!==contextEpoch||sourceId!==state.sourceDocumentId||job.job_id!==state.wordAuthoringJob?.job_id)throw new Error('已切换课程，请在当前课程重新进入。');
      normalizeOutput(output);
      if(!state.wordSite||!state.blocks.length)throw new Error('课程成果尚未准备完整，请刷新任务后重试。');
      state.wordCourseJobId=job.job_id;
      remember();
    })();
    wordCourseRequest={jobId:job.job_id,promise};
    try{await promise;}finally{if(wordCourseRequest?.promise===promise)wordCourseRequest=null;}
  }
  async function goToNarration(){
    capture();if(state.dirty)await save();
    if(!state.sourceDocumentId)throw new Error('请先完成教材生成与保存。');
    await prepareWordCourse();
    location.hash='studio';
  }
  async function goToReview(){
    capture();if(state.dirty)await save();await prepareWordCourse();
    await Promise.all([loadPublication(),loadVersions(),loadNarrationInfo()]);
    activePage='review';location.hash='review';render();
  }
  async function listSources(){try{const result=await api('/source-documents');sources=result.items||result.sources||[];sourcePublications=new Map();const entries=await Promise.all(sources.map(async source=>{const id=source.source_document_id||source.id;if(!id)return [id,null];try{const result=await api('/source-documents/'+encode(id)+'/publication');return [id,result.publication||null];}catch(error){if(error.status!==404)return [id,null];return [id,null];}}));sourcePublications=new Map(entries);}catch(error){if(error.status!==404)throw error;}render();}
  async function resume(sourceId,record={}){
    invalidateJobRead();const epoch=contextEpoch;
    const source=await api('/source-documents/'+encode(sourceId));if(epoch!==contextEpoch)return;const parsed=source.source_document||source;
    const outlineSource=normalizeOutline(parsed);
    state={...initial(),fileName:parsed.filename||'',sourceDocumentId:sourceId,sourceVersionId:source.source_document_version_id||source.version_id||sourceId,headRevisionId:source.head_revision_id||'',resourceRevisionId:source.resource_revision_id||'',chapterId:source.chapter_id||'',outlineSource,outline:outlineSource.map(item=>({...item})),warnings:parsed.warnings||[],ocrPages:(parsed.summary&&parsed.summary.ocr_required_pages)||[],dryRun:record.dryRun||false,presetId:record.presetId||'',providers:record.providers||{},jobStartedAt:Number(record.jobStartedAt)||0,reviewDraftJobId:source.review_draft_job_id||record.reviewDraftJobId||''};
    state.completionNoticeJobId=record.completionNoticeJobId||'';
    const scope=source.confirmation||{include_full_text:record.includeFullText??true,selected_node_ids:record.selectedNodeIds||[]};
    state.includeFullText=scope.include_full_text!==false;restoreScope(state.includeFullText?[]:scope.selected_node_ids||scope.chapter_ids||[]);
    if(source.confirmation){const c=source.confirmation;state.courseTitle=c.course_title;state.chapterTitle=c.chapter_title;state.audience=c.audience;state.learningObjectives=c.learning_objectives||[];}
    if(isWordSource()){
      try{const result=await api('/source-documents/'+encode(sourceId)+'/word-authoring');if(epoch!==contextEpoch)return;
        if(result.job){
          normalizeOutput(source);
          state.authoringRequirements=record.authoringRequirements||result.job.authoring_requirements||'';
          activePage=['review','studio'].includes(record.page)&&result.job.status==='succeeded'?record.page:'editor';
          if(location.hash!=='#'+activePage)location.hash=activePage;
          await wordAuthoring.resume(result.job);
          if(record.page==='review'&&result.job.status==='succeeded')await prepareWordCourse();
          await Promise.all([loadPublication(),loadVersions()]);
          render();return;
        }
      }catch(error){if(epoch!==contextEpoch)return;if(error.status!==404)throw error;}
    }
    normalizeOutput(source);if(!state.blocks.length&&source.confirmation&&source.status!=='directory_confirmed'){try{const result=await api('/source-documents/'+encode(sourceId)+'/qmd');if(epoch!==contextEpoch)return;normalizeOutput(result);}catch(error){if(epoch!==contextEpoch)return;if(error.status!==409)throw error;}}
    try{const published=await api('/source-documents/'+encode(sourceId)+'/publication');if(epoch!==contextEpoch)return;state.publication=published.publication;state.reviewBlockers=Array.isArray(published.review_blockers)?published.review_blockers:[];state.reviewAcknowledged=false;if(state.publication){state.releasePublic=state.publication.scenes.includes('gongkai');state.releaseClassroomIds=state.publication.scenes.filter(scene=>scene.startsWith('banji:')).map(scene=>scene.slice(6));}}catch(error){if(epoch!==contextEpoch)return;if(error.status!==404)throw error;}
    await loadVersions();
    const latestJob=source.latest_generation_job;
    if(record.suppressCompletion&&latestJob?.status==='succeeded')state.completionNoticeJobId=latestJob.job_id;
    state.authoringRequirements=record.authoringRequirements??state.generationEvidence?.authoring_requirements??'';
    state.stage=state.blocks.length?'editor':'outline';state.jobId=latestJob?.job_id||record.jobId||'';state.jobOperation=latestJob?.operation||record.jobOperation||'';
  if(latestJob&&['queued','running'].includes(latestJob.status)&&!state.jobStartedAt){const raw=latestJob.created_at||latestJob.started_at;const parsed=raw?Date.parse(raw):NaN;state.jobStartedAt=Number.isFinite(parsed)?parsed:Date.now();}
  remember();render();
    if(state.jobId){state.restoredJobId=state.jobId;state.stage='generating';try{await readJob();}catch(error){if(epoch!==contextEpoch)return;
      if(error.status===404){state.jobId='';state.jobOperation='';state.jobPollError='';state.stage=state.blocks.length?'editor':'outline';remember();}
      else{state.stage='generating';state.jobStatus='unknown';state.jobPollError='任务状态更新失败，请刷新任务。';}
      render();
    }}
  }
  async function readReviewDraft(){
    capture();if(!state.candidateAvailable||state.jobStatus!=='failed')throw new Error('当前没有可查看的审核草稿。');
    const jobId=state.jobId,draft=await api('/generation-jobs/'+encode(jobId)+'/review-draft');if(state.jobId!==jobId)return;
    state.reviewDraft=draft;state.draftSelection={};render();
  }
  async function improveCourse(index=null,request=''){
    if(state.wordSite||state.generationEvidence?.word_authoring_job_id)return improveWordCourse(request);
    if(['submitting','queued','running','unknown'].includes(state.jobStatus))throw new Error('助手正在制作，请等待当前任务完成。');
    capture();
    const reviewJob=state.candidateAvailable&&!state.reviewDraftJobId?state.jobId:null;
    if(reviewJob&&state.dirty)throw new Error('当前有教材修改，请先保存并基于当前版本重新生成，避免旧草稿覆盖修改。');
    state.dryRun=false;
    await generate('qmd_to_resources',null,{refine_existing:true,refinement_request:request.trim(),
      ...(index!==null?{focus_gap_index:index}:{}),...(reviewJob?{review_job_id:reviewJob}:{})});
  }
  async function improveWordCourse(request=''){
    if(wordImprovementPending||wordAuthoring.isActive())throw new Error('教学智能体正在制作或修订，请等待当前任务完成。');
    capture();
    if(state.dirty)throw new Error('当前有未保存修改，请先保存，再基于当前成果修订。');
    const previousJobId=state.generationEvidence?.word_authoring_job_id;
    if(!previousJobId)throw new Error('当前成果的教学智能体任务关联暂不可用，请刷新课件后重试。');
    const sourceId=state.sourceDocumentId,epoch=contextEpoch;
    const current=()=>epoch===contextEpoch&&sourceId===state.sourceDocumentId;
    wordImprovementPending=true;
    try{
      const saved=await api('/source-documents/'+encode(sourceId));if(!current())return;
      if(saved.head_revision_id!==state.headRevisionId)throw new Error('课件版本已更新，请刷新后基于最新成果修订。');
      const previous=await api('/word-authoring/jobs/'+encode(previousJobId));if(!current())return;
      const job=previous.job||previous;
      if(job.source_document_id!==sourceId||job.status!=='succeeded')throw new Error('当前成果的教学智能体任务尚未完成，请返回课程编辑核对。');
      await wordAuthoring.start({previousJobId,revisionRequest:wordImprovementRequest(state.generationEvidence,request)});
      if(!current())return;
      activePage='editor';location.hash='editor';remember();render();
      notify('已提交教学智能体定向修订，将基于已有成果修改并重新复核；已有讲解和视频请在修订后核对。');
    }finally{wordImprovementPending=false;}
  }
  async function discussImprovement(index=null){
    if(state.candidateAvailable&&!state.reviewDraftJobId&&!state.reviewDraft)await readReviewDraft();
    const evidence=state.reviewDraft?.generation_evidence||state.generationEvidence;
    const gap=index!==null?reviewFindings(evidence).gaps[index]:null;
    if(index!==null&&!gap)throw new Error('这项建议已变化，请刷新课件。');
    const suggestion=gap?improvementSuggestion(gap,evidence):null;
    const epoch=contextEpoch,sourceId=state.sourceDocumentId;
    const word=Boolean(state.wordSite||evidence?.word_authoring_job_id);
    openDialog(gap?'修改这项教学设计':word?'告诉教学智能体怎么改':'告诉助手怎么改',`<form id="course-improvement-form" class="stack">${gap?`<strong>${esc(gap.topic)}</strong><p>${esc(suggestion.text)}</p><p class="muted">${esc(suggestion.limitation||'')}</p>`:word?'<p>教学智能体会基于当前生成的 Word 教案、完整网页和 Python 实验，结合审核意见与补充要求修订，再进行质量复核。修订后请核对已有讲解和视频，确认后再更新发布。</p>':'<p>助手会结合当前课件、改进建议和自动复核记录进行修订，重新检查后保存为新草稿。</p>'}<label for="improvement-message">补充要求（可选）</label><textarea id="improvement-message" name="message" rows="4" maxlength="2000" placeholder="例如：面向本科生，先解释独立资产与重叠资产的区别，再加一道条件概率练习。"></textarea><p class="muted">${word?'提交后调用教学智能体修订与复核，会产生正常模型用量。':'无需填写算法或服务配置；暂不支持的模拟会如实说明。提交后调用制作模型，会产生正常用量。'}</p><p class="error-text" role="alert"></p><div class="form-actions"><button type="button" class="btn" data-dialog-close>取消</button><button type="submit" class="btn primary">发送并优化课件</button></div></form>`);
    dialog.classList.add('course-dialog');
    const form=dialogBody.querySelector('form');
    form.onsubmit=async event=>{
      event.preventDefault();
      if(epoch!==contextEpoch||sourceId!==state.sourceDocumentId){form.querySelector('.error-text').textContent='已切换课件，请关闭后重新打开。';return;}
      const submit=form.querySelector('[type=submit]');submit.disabled=true;
      try{const message=form.elements.message.value;dialog.close();await improveCourse(index,message);}
      catch(error){notify(error.message,true);submit.disabled=false;}
    };
  }
  function openPreview(previewState,title){previewCleanup?.();previewCleanup=null;openDialog(title,renderLessonPreview(previewState));dialog.classList.add('course-preview-dialog');previewCleanup=mountLessonPreview(dialogBody,previewState.resources);}
  // 发布前的学生视角预览要带上已确认讲解（T5.6）：否则教师听不到自己要发出去的东西。
  // 清单来自后端与发布同一个取数函数，所以"预览所见 = 发布所得"是构造保证。
  async function openStudentPreview(title){
    capture();
    await prepareWordCourse();
    const sourceId=state.sourceDocumentId,epoch=contextEpoch;
    const preview={...state};
    if(state.wordSite){
      const output=await api('/source-documents/'+encode(state.sourceDocumentId)+'/word-course-preview');
      if(!output.wordSite?.url)throw new Error('完整网页预览暂时不可用，请刷新后重试。');
      preview.wordSite=output.wordSite;
      if(Array.isArray(output.blocks))preview.blocks=output.blocks;
    }
    if(sourceId!==state.sourceDocumentId||epoch!==contextEpoch)return;
    try{
      const playback=await api('/source-documents/'+encode(state.sourceDocumentId)+'/narration-playback');
      preview.narrations=playback.narrations||[];
      preview.narrationAudioBase=playback.audio_base||'';
      if(playback.stale_count)notify(`有 ${playback.stale_count} 个已确认讲解的正文已修改，播放内容与页面对不上。`,true);
    }catch(error){
      preview.narrations=[];
      notify('讲解清单暂时读不到，预览只显示正文：'+error.message,true);
    }
    if(sourceId!==state.sourceDocumentId||epoch!==contextEpoch)return;
    if(preview.wordSite){
      previewCleanup?.();previewCleanup=null;
      preview.onOpenExperimentLab=()=>{
        const match=/第\s*([1-8一二三四五六七八])\s*章/.exec(String(preview.chapterTitle||preview.courseTitle||''));
        const zhMap={'一':1,'二':2,'三':3,'四':4,'五':5,'六':6,'七':7,'八':8};
        const chNo=match?(zhMap[match[1]]||Number(match[1])||0):0;
        const query=new URLSearchParams({scene:'teacher-preview',portal:'teacher',return:'/teacher/#review'});
        if(chNo)query.set('chapter_no',String(chNo));
        const url=`/lab/?${query.toString()}`;
        const opened=window.open(url,'_blank');
        if(opened){try{opened.opener=null;}catch(_){}}
        else window.location.assign(url);
      };
      openDialog(title,renderWordCoursePreview(preview));
      dialog.classList.add('course-preview-dialog');
      previewCleanup=mountWordCoursePreview(dialogBody,preview);
    }else openPreview(preview,title);
  }
  function previewReviewDraft(){
    const draft=state.reviewDraft;if(!draft)throw new Error('请先查看审核草稿。');const qmd=draft.qmd||{};
    openPreview({...state,blocks:qmd.blocks||draft.blocks||[],prerequisiteBlocks:draft.prerequisite_blocks||[],chapterTitle:qmd.chapter_title||state.chapterTitle,courseTitle:qmd.course_title||state.courseTitle,learningObjectives:qmd.learning_objectives||[],resources:Array.isArray(draft.resources)?draft.resources:draft.resources?.resources||[]},'审核草稿预览 · 未通过审核');
  }
  async function installReviewDraft(){
    capture();const draft=state.reviewDraft;if(!draft||!state.candidateAvailable)throw new Error('请先查看审核草稿。');
    if(state.dirty)await save();
    if(!draft.input_revision_id||state.headRevisionId!==draft.input_revision_id){render();throw new Error('当前教材已修改，审核草稿依据旧版本。已保存的修改会保留；可预览草稿，并在当前版本重新生成资源。');}
    const jobId=state.jobId;
    const resources=draftResources(),selected=draftSelectedIds();
    if(resources.length&&!selected.length)throw new Error('请至少保留一项资源再载入；不需要任何资源时直接关闭草稿即可。');
    const requestBody={expected_head_revision_id:state.headRevisionId};
    // 只采纳部分资源时显式告诉服务端，其余留在草稿里不进入课程（T4.4）。
    if(selected.length<resources.length)requestBody.accepted_resource_ids=selected;
    const output=await api('/generation-jobs/'+encode(jobId)+'/review-draft',{method:'POST',body:requestBody});
    if(state.jobId!==jobId)return;
    // 保留审核问题列表，用于在编辑器顶部显示待确认项提示
    const evidence=draft.generation_evidence||draft.resources?.generation_evidence||{};
    const issues=(evidence.final_review_report||evidence.review_report||{}).issues||[];
    const reviewIssues=issues.filter(i=>i.severity==='blocking'||i.severity==='major').map(i=>({category:i.category,message:i.problem||i.message,severity:i.severity}));
    normalizeOutput(output,{preserveDirty:true});state.reviewDraftJobId=jobId;state.reviewDraft=null;state.reviewIssues=reviewIssues;state.stage='editor';activePage='editor';location.hash='editor';remember();render();notify('审核草稿已载入，可继续修订。原任务仍未通过审核，当前内容为教师草稿。');
  }
  async function showSource(){const result=await api('/source-documents/'+encode(state.sourceDocumentId));const source=result.source_document||{};openDialog('教材原文对照',`<p>${esc(source.filename||state.fileName)}</p><div class="source-comparison">${(source.blocks||[]).map(block=>`<section><small>${esc(block.source_anchor)}</small><p>${esc(block.text)}</p></section>`).join('')}</div>`);dialog.classList.add('course-dialog');}
  // ── 资源参数表单（T3.3）───────────────────────────────────────────
  // schema 来自 /generation-capabilities 的 interaction_templates，与流水线 REGISTRY 同源；
  // 读值/校验逻辑在 resource-params.js（纯函数），这里只做 DOM 适配。
  const templateSchema=templateId=>((capabilities&&capabilities.interaction_templates)||{})[templateId]?.param_schema||null;
  const scalarFromDom=(form,key)=>{const node=form.querySelector(`[data-param="${key}"]`);if(!node)return undefined;return node.type==='checkbox'?node.checked:node.value;};
  const rowsFromDom=(form,key)=>[...form.querySelectorAll(`[data-param-row="${key}"]`)].map(row=>{
    const values={};
    row.querySelectorAll('[data-param-field]').forEach(field=>{values[field.dataset.paramField]=field.value;});
    return values;
  });
  const domRead=form=>({scalar:key=>scalarFromDom(form,key),rows:key=>rowsFromDom(form,key)});
  function showResourceDialog(index,resource){
    resourceEditIndex=index;
    const schema=templateSchema(resource.template_id);
    const body=schema
      ?`<div class="param-form">${buildResourceForm(resource,schema)}</div>`
      :`<label>资源内容 / 参数<textarea name="payload" class="code-input" rows="12">${esc(JSON.stringify(resource,null,2))}</textarea></label><p class="muted">这类资源还没有表单 schema（例如纯教材内容），仍以 JSON 编辑。</p>`;
    openDialog('编辑课程资源',`<form id="resource-edit-form" class="stack"><label>资源标题<input name="title" value="${esc(resource.title||resource.name||'')}" maxlength="200" required></label><label>说明<textarea name="description" rows="4">${esc(resource.description||'')}</textarea></label>${body}<p class="muted">参数会在本地先校验一次，保存时服务端还会再校验。</p><p class="error-text" role="alert"></p><div class="form-actions"><button type="button" class="btn" data-dialog-close>取消</button><button type="submit" class="btn primary">保存资源版本</button></div></form>`);
    dialogBody.querySelector('form').onsubmit=async event=>{
      event.preventDefault();const form=event.currentTarget,submit=form.querySelector('[type=submit]');submit.disabled=true;
      try{
        let edited;
        if(schema){
          const {params,root}=collectResource(domRead(form),resource,schema);
          const errors=validateResource(params,root,schema);
          if(errors.length)throw new Error(errors.slice(0,3).join('；')+(errors.length>3?`（共 ${errors.length} 项需修正）`:''));
          edited={...resource,...root,params};
        }else{
          edited=JSON.parse(form.elements.payload.value);
        }
        edited.title=form.elements.title.value;edited.description=form.elements.description.value;
        const output=await api('/resource-revisions/'+encode(state.sourceDocumentId),{method:'POST',body:{resource:{...edited,id:resource.id},expected_head_revision_id:state.headRevisionId||undefined,expected_resource_revision_id:state.resourceRevisionId||undefined}});
        if(!output.resource&&!output.resources)throw new Error('服务器未返回保存后的资源。');
        normalizeOutput(output,{preserveDirty:true});if(output.resource&&!output.resources)state.resources[index]=output.resource;
        dialog.close();render();notify('课程资源已保存。');
      }catch(error){form.querySelector('.error-text').textContent=error.message;}
      finally{submit.disabled=false;}
    };
  }
  function editResource(index){const resource=state.resources[index];if(!resource)return;showResourceDialog(index,resource);}
  function paramAction(action){
    const add=/^param-row-add~(.+)$/.exec(action);
    const drop=/^param-row-remove~(.+)~(\d+)$/.exec(action);
    if(!add&&!drop)return;
    const resource=state.resources[resourceEditIndex];if(!resource)return;
    const schema=templateSchema(resource.template_id);if(!schema)return;
    const form=dialogBody.querySelector('#resource-edit-form');if(!form)return;
    const key=add?add[1]:drop[1],spec=schema[key];
    if(!spec)return;
    // 先把教师已经填的内容收回来，再改行数后重绘对话框，避免丢输入。
    const {params,root}=collectResource(domRead(form),resource,schema);
    const bucket=spec.scope==='resource'?root:params;
    const rows=Array.isArray(bucket[key])?[...bucket[key]]:[];
    if(add){
      if(spec.max_items&&rows.length>=spec.max_items){notify(`「${spec.label||key}」最多 ${spec.max_items} 项。`,true);return;}
      rows.push({});
    }else{
      rows.splice(Number(drop[2]),1);
    }
    bucket[key]=rows;
    showResourceDialog(resourceEditIndex,{...resource,...root,params});
  }
  async function perform(action){
    if(action==='upload')await upload();
    else if(action==='confirm')await confirm();
    else if(action==='save'){await save();render();notify('教师修改已保存为新版本。');}
    else if(action==='download')await download();
    else if(action==='export-html'||action==='export-archive')await exportHtml('archive');
    else if(action==='export-student')await exportHtml('student');
    else if(action==='publish')await publish();
    else if(action.startsWith('rollback~'))await rollbackVersion(action.slice('rollback~'.length));
    else if(action==='draft-history')await draftHistory();
    else if(action==='draft-previous')confirmDraftRollback();
    else if(action==='deleted-sources')await deletedSources();
    else if(action.startsWith('delete-source~'))confirmDeleteSource(action.slice('delete-source~'.length));
    else if(action==='go-review')await goToReview();
    else if(action==='go-narration')await goToNarration();
    else if(action==='scope-clear'){capture();restoreScope([]);invalidateEstimate();remember();render();}
    else if(action.startsWith('dir-'))await directoryAction(action);
    else if(action.startsWith('table-'))await tableAction(action);
    else if(action.startsWith('param-row-'))paramAction(action);
    else if(action.startsWith('block-'))blockAction(action);
    else if(action.startsWith('video-delete~'))changeVideo(action.slice('video-delete~'.length),null);
    else if(action==='video-undo')undoVideo();
    else if(action.startsWith('video-export~'))await exportVideo(action.slice('video-export~'.length));
    else if(action==='video-locate')locateVideo(state.blocks.findIndex(block=>block.type==='video'&&videoBody(block).media_digest===state.videoResult?.digest));
    else if(action==='back-outline'){if(!stopped())throw new Error('请等待当前任务结束后再调整范围。');capture();if(state.dirty)await save();clearTimeout(timer);state.stage='outline';activePage='upload';history.replaceState(null,'','#upload');remember();render();window.dispatchEvent(new HashChangeEvent('hashchange'));}
    else if(action==='retry')await generate(state.jobOperation||'word_to_qmd');
    else if(action.startsWith('retry-batch~')){
      const [,chunk,total]=action.split('~');
      await generate(state.jobOperation||'word_to_qmd',{chunks:[Number(chunk)],total:Number(total)||undefined});
    }
    else if(action==='regenerate')await generate('qmd_to_resources');
    else if(action==='improve-course')await improveCourse();
    else if(action.startsWith('improve-gap~'))await improveCourse(Number(action.split('~')[1]));
    else if(action==='discuss-course')await discussImprovement();
    else if(action.startsWith('discuss-gap~'))await discussImprovement(Number(action.split('~')[1]));
    else if(action==='job-refresh')await refreshJob();
    else if(action==='estimate')await refreshEstimate();
    else if(action==='cancel-job')await cancelJob();
    else if(action==='capabilities-refresh'){capture();await checkCapabilities();render();}
    else if(action==='draft-select-all'){state.draftSelection={};render();}
    else if(action==='draft-select-none'){state.draftSelection=Object.fromEntries(draftResources().map(resource=>[String(resource.id),false]));render();}
    else if(action==='review-draft')await readReviewDraft();
    else if(action==='preview-review-draft')previewReviewDraft();
    else if(action==='install-review-draft')await installReviewDraft();
    else if(action==='sources-refresh'){capture();await listSources();}
    else if(action==='new'){capture();if(state.dirty)await save();invalidateJobRead();state=initial();try{sessionStorage.removeItem(storageKey());}catch{}render();}
    else if(action==='import'){
      // 从素材管理进入"导入新素材"必须是全新的导入页：清掉旧课程阶段与已恢复任务，
      // 否则 state.stage 仍是 editor/outline，渲染分支会跳到旧课件页面。
      capture();if(state.dirty)await save();
      invalidateJobRead();state=initial();
      try{sessionStorage.removeItem(storageKey());}catch{}
      activePage='upload';location.hash='upload';render();
    }
    
    else if(action==='editor'){state.stage='editor';location.hash='editor';activePage='editor';render();}
    else if(action==='source'){capture();await showSource();}
    else if(action==='qmd'){openDialog('已保存的 QMD 源码',`<p class="muted">${state.dirty?'当前有未保存修改，下方为服务器上次保存的版本。':'此版本由服务器按统一格式生成。'}</p><pre class="qmd-source">${esc(state.qmd)}</pre>`);dialog.classList.add('course-dialog');}
    else if(action==='preview'){await openStudentPreview('学生视角 · 当前草稿');}
    else if(action==='review-gaps'||action==='review-issues'){
      const target=content.querySelector('#'+action);if(target?.tagName==='DETAILS')target.open=true;
      target?.scrollIntoView({behavior:'smooth',block:'start'});
    }
    else if(action.startsWith('review-source~')){
      const ref=decodeURIComponent(action.slice('review-source~'.length));
      const index=state.blocks.findIndex(block=>blockKey(block)===ref||(block.source_refs||block.source_anchor||[]).includes(ref));
      if(index>=0){capture();state.stage='editor';activePage='editor';location.hash='editor';render();locateVideo(index);}
      else await showSource();
    }
  }
  function bind(){
    wordAuthoring.bind();
    const brief=content.querySelector('#authoring-requirements');if(brief)brief.oninput=()=>{state.authoringRequirements=brief.value;remember();};
    content.querySelectorAll('[data-review-resource]').forEach(button=>button.onclick=()=>{try{editResource(Number(button.dataset.reviewResource));}catch(error){notify(error.message,true);}});
    content.querySelectorAll('[data-video-move]').forEach(select=>select.onchange=()=>{if(select.value)changeVideo(select.dataset.videoMove,select.value);});
    content.querySelectorAll('[data-video-caption]').forEach(input=>input.oninput=()=>{
      const block=state.blocks.find(item=>blockKey(item)===input.dataset.videoCaption);
      if(block){block.content={...videoBody(block),caption:input.value};markDirty();}
    });
    const videoDetails=content.querySelector('#video-panel details');
    if(videoDetails)videoDetails.ontoggle=()=>{state.videoToolsOpen=videoDetails.open;};
    // 视频（T5.7 落地）：按钮是教师唯一的入口，绑定必须在这里做（render 之后统一 bind）。
    const videoButton=content.querySelector('#video-generate');
    if(videoButton)videoButton.onclick=()=>generateVideo().catch(error=>notify(error.message,true));
    const videoKind=content.querySelector('#video-kind');
    if(videoKind)videoKind.onchange=()=>{capture();state.videoKind=videoKind.value;render();};
    const videoSection=content.querySelector('#video-section');
    if(videoSection){state.videoSectionId=videoSection.value;videoSection.onchange=()=>{capture();state.videoSectionId=videoSection.value;render();};}
    const videoRefresh=content.querySelector('#video-refresh');
    if(videoRefresh)videoRefresh.onclick=()=>pollTeachingVideo(state.videoJob.job_id,state.sourceDocumentId);
    // 制作方式切换：切到"补充制作方向"要立刻把方向输入框显示出来
    content.querySelectorAll('input[name="video-mode"]').forEach(input=>{
      input.onchange=()=>{state.videoMode=input.value;render();};
    });
    const videoInsert=content.querySelector('#video-insert');
    if(videoInsert)videoInsert.onclick=()=>insertVideoBlock();
    const videoPosition=content.querySelector('#video-insert-position');
    if(videoPosition)videoPosition.onchange=()=>{state.videoInsertPosition=videoPosition.value;if(videoInsert)videoInsert.disabled=Boolean(state.videoBusy)||!videoPosition.value;};
    // 编辑页工具栏的「插入视频」：点开才把面板渲染出来，然后滚到它（页面很长，不常驻）。
    const videoOpen=content.querySelector('#video-open');
    if(videoOpen)videoOpen.onclick=async()=>{state.showVideoPanel=true;render();await loadVideoCapability();
      const panel=content.querySelector('#video-panel');if(panel&&panel.scrollIntoView)panel.scrollIntoView({behavior:'smooth',block:'center'});};
    const ocrButton=content.querySelector('#ocr-enqueue');
    if(ocrButton)ocrButton.onclick=()=>enqueueOcr();
    const ocrApply=content.querySelector('#ocr-apply');
    if(ocrApply)ocrApply.onclick=()=>applyOcr();
    if(state.stage==='outline')loadOcrQueue();
    const materialsRetry=content.querySelector('#materials-retry');
  if(materialsRetry)materialsRetry.onclick=()=>{state.materialsLoaded=false;state.materials=null;loadMaterials(true);};
  content.querySelectorAll('[data-course-action]').forEach(button=>{
      const action=button.dataset.courseAction;
      if(pendingActions.has(action))pendingActions.get(action).push(setButtonPending(button,'正在处理…',esc));
      button.onclick=async()=>{
        if(pendingActions.has(action))return;
        const resets=[setButtonPending(button,'正在处理…',esc)];pendingActions.set(action,resets);
        try{await perform(action);}catch(error){notify(error.message,true);}
        finally{pendingActions.delete(action);resets.forEach(reset=>reset());}
      };
    });
    const input=content.querySelector('#source-file-input');if(input)input.onchange=()=>chooseFile(input.files[0]);
    const drop=content.querySelector('#source-dropzone');if(drop){drop.ondragover=event=>{event.preventDefault();drop.classList.add('dragover');};drop.ondragleave=()=>drop.classList.remove('dragover');drop.ondrop=event=>{event.preventDefault();chooseFile(event.dataTransfer.files[0]);};}
    // 生成预设（T2.6）：换预设要立刻更新"目标 N–M 项"的说明，所以就地重渲染。
    const presetSelect=content.querySelector('#generation-preset');if(presetSelect)presetSelect.onchange=()=>{capture();remember();render();};
    content.querySelectorAll('[data-qmd-index],#editor-goals,#editor-chapter-title').forEach(input=>input.addEventListener('input',()=>{markDirty();capture();}));
    content.querySelectorAll('[name="course-scope"],[data-outline-index],#dry-run').forEach(input=>{
      if(input.dataset.outlineIndex!==undefined)input.indeterminate=!state.includeFullText&&Boolean(state.outline[Number(input.dataset.outlineIndex)]?.indeterminate);
      input.addEventListener('change',()=>{capture();if(input.dataset.outlineIndex!==undefined)selectOutlineNode(Number(input.dataset.outlineIndex),input.checked);invalidateEstimate();remember();render();});
    });
    content.querySelectorAll('[data-dir-rename]').forEach(input=>input.addEventListener('change',()=>applyRename(input.dataset.dirRename,input.value)));
    content.querySelectorAll('[data-table-cell]').forEach(input=>input.addEventListener('change',()=>applyTableCell(input.dataset.tableCell,input.value)));
    content.querySelectorAll('[data-block-runnable]').forEach(input=>input.addEventListener('change',()=>{
      const block=state.blocks[Number(input.dataset.blockRunnable)];
      if(block){block.runnable=input.checked;markDirty();}
    }));
    content.querySelectorAll('[data-review-acknowledge]').forEach(input=>input.addEventListener('change',()=>{capture();state.reviewAcknowledged=input.checked;render();}));
    const draftItems=draftResources();
    content.querySelectorAll('[data-draft-item]').forEach(input=>input.addEventListener('change',()=>{
      const resource=draftItems[Number(input.dataset.draftItem)];
      if(!resource)return;
      state.draftSelection={...(state.draftSelection||{}),[String(resource.id)]:input.checked};
      render();
    }));
    content.querySelectorAll('[data-formula-latex]').forEach(input=>input.addEventListener('change',()=>applyFormulaLatex(input.dataset.formulaLatex,input.value)));
    mountFormulaPreviews();
    content.querySelectorAll('[data-editor-jump]').forEach(button=>button.onclick=()=>content.querySelector('#edit-block-'+button.dataset.editorJump)?.scrollIntoView({block:'start'}));
    content.querySelectorAll('[data-edit-resource]').forEach(button=>button.onclick=()=>editResource(Number(button.dataset.editResource)));
    content.querySelectorAll('[data-source-id]').forEach(button=>button.onclick=async()=>{
      button.disabled=true;
      try{
        capture();if(state.dirty)await save();
        const sourceId=button.dataset.sourceId;
        await resume(sourceId);
        if(state.sourceDocumentId!==sourceId||!activePage)return;
        activePage=state.wordAuthoringActive||state.blocks.length?'editor':'upload';
        location.hash=activePage;render();
      }catch(error){notify(error.message,true);}finally{button.disabled=false;}
    });
  }
  window.addEventListener('beforeunload',event=>{capture();if(state.dirty||directoryEditPending()){event.preventDefault();event.returnValue='';}});
  dialog.addEventListener('close',()=>{previewCleanup?.();previewCleanup=null;dialog.classList.remove('course-dialog','course-preview-dialog','generation-success-dialog');queueMicrotask(showCompletion);});
  return {
    async openPublished(courseId,version){
      const params=new URLSearchParams({version});
      const preview=await api('/teacher/published-courses/'+encode(courseId)+'/preview?'+params);
      const title=preview.chapterTitle||preview.courseTitle||'已发布教学网页';
      previewCleanup?.();previewCleanup=null;
      preview.published=true;
      if(preview.wordSite){
        preview.onOpenExperimentLab=()=>{
          const query=new URLSearchParams({course_id:courseId,scene:'teacher-preview',version,portal:'teacher',return:'/teacher/#lessons'});
          const url=`/lab/?${query.toString()}`;
          const opened=window.open(url,'_blank');
          if(opened){try{opened.opener=null;}catch(_){}}
          else window.location.assign(url);
        };
        openDialog('学生端网页 · '+title,renderWordCoursePreview(preview));
        dialog.classList.add('course-preview-dialog');
        previewCleanup=mountWordCoursePreview(dialogBody,preview);
      }else{
        openDialog('学生端网页 · '+title,renderLessonPreview(preview));
        dialog.classList.add('course-preview-dialog');
        previewCleanup=mountLessonPreview(dialogBody,preview.resources||[]);
      }
    },
    async openDeletedSources(){ await deletedSources(); },
    async autoSaveIfDirty(){
      if(!state.dirty)return false;
      if(!state.sourceDocumentId||!state.blocks.length)return false;
      await save();
      notify('已自动保存当前教材，可以继续制作讲解。');
      return true;
    },
    hasUnsavedChanges(){return Boolean(state.dirty);},
    mount(page){capture();
    // 已经确认过目录、正在生成或已生成后，再回到“教材导入”应是一张干净的初始页，
    // 而不是残留上一次的解析结果（用户反馈：导入页不该和课程编辑页混淆）。
    const staleImport=state.stage&&!['outline','parsing','uploading','importing'].includes(state.stage)&&!(state.stage==='generating'&&!stopped());
    if(page==='upload'&&activePage&&activePage!=='upload'&&staleImport){
      state={...initial()};
    }
    activePage=page;render();showCompletion();if(page==='editor'&&state.wordAuthoringActive)wordAuthoring.refresh();
    if(page==='review'&&state.wordAuthoringActive&&state.wordAuthoringJob?.status==='succeeded'){
      const sourceId=state.sourceDocumentId,epoch=contextEpoch;
      prepareWordCourse().then(()=>Promise.all([loadPublication(),loadVersions(),loadNarrationInfo()])).then(()=>{if(epoch===contextEpoch&&sourceId===state.sourceDocumentId&&activePage==='review')render();}).catch(error=>{if(epoch===contextEpoch&&sourceId===state.sourceDocumentId)notify('课程成果载入失败：'+error.message,true);});
    }
      // 切回前台时立即补一次轮询，不必等下一个定时器（问题清单 P1-27）。
      if(!visibilityBound&&typeof document!=='undefined'&&typeof document.addEventListener==='function'){
        visibilityBound=true;
        document.addEventListener('visibilitychange',()=>{if(document.hidden||!state.jobId||stopped())return;if(!timer)readJob().catch(()=>{});});
      }if((page==='review'||page==='editor')&&state.showVideoPanel)loadVideoCapability();},
    async useVideo(sourceId,result){capture();if(state.dirty)await save();if(sourceId!==state.sourceDocumentId)await resume(sourceId,{suppressCompletion:true});state.stage='editor';activePage='editor';state.videoResult=result;state.videoPrompt=result.caption||'教学视频';state.videoInsertPosition='';state.showVideoPanel=true;render();location.hash='editor';const index=state.blocks.findIndex(block=>block.type==='video'&&videoBody(block).media_digest===result.digest);if(index>=0){locateVideo(index);notify('此视频已在课件中，可直接调整位置。');}else{content.querySelector('#video-insert-position')?.scrollIntoView({behavior:'smooth',block:'center'});notify('请选择视频插入位置，再确认插入。');}},
    currentSource(){return state.sourceDocumentId||'';},
    isGenerating(){return state.wordAuthoringActive?wordAuthoring.isActive():state.stage==='generating'&&!stopped();}, leave(){capture();wordAuthoring.stop();disclosures.leave();activePage='';},
    // 供教案台账、讲解工作室等入口直接打开某份教材：先保存当前修改，再载入目标教材并进入指定页面。
    async open(sourceId,page='editor',{reload=false}={}){
      capture();if(reload||sourceId!==state.sourceDocumentId){if(state.dirty)await save();await resume(sourceId,{page});}
      if(state.wordAuthoringActive){
        if(page==='review'&&state.wordAuthoringJob?.status==='succeeded'){
          await prepareWordCourse();await Promise.all([loadPublication(),loadVersions(),loadNarrationInfo()]);activePage='review';location.hash='review';render();return;
        }
        activePage='editor';location.hash='editor';render();wordAuthoring.refresh();return;
      }
      if(state.sourceDocumentId!==sourceId)return;
      activePage=state.blocks.length?page:'upload';
      if(location.hash!=='#'+activePage)location.hash=activePage;
      render();if(activePage==='review')loadNarrationInfo();
    },
    async restore(){if(restoring)return;restoring=true;try{await Promise.all([checkCapabilities(),listSources()]);let record;try{record=JSON.parse(sessionStorage.getItem(storageKey())||'null');}catch{}if(record?.sourceId)await resume(record.sourceId,{...record,page:['#review','#studio'].includes(location.hash)?location.hash.slice(1):record.page});}catch(error){if(error.status!==404)notify('先前教材未恢复：'+error.message,true);}finally{restoring=false;}}
  };
}
