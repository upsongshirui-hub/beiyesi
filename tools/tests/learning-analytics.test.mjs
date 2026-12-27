import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
const source=await readFile(new URL('../../web/learning-analytics.js',import.meta.url),'utf8');
const {createLearningAnalytics,studentReadingDetail,readingProgress,readingDistributionGroups,
  assessmentPercent,assessmentKnowledgePoints,assessmentQuestions,assessmentStudents,
  studentAssessmentDetail,studentAnalyticsDetail,
  experimentTierLabel,experimentStatusLabel,experimentStudents,studentExperimentDetailModal}=await import('data:text/javascript;base64,'+Buffer.from(source).toString('base64'));

const result=(percent=40)=>({
  courses:[{id:'one',title:'课程一',sections:[{id:'s1',title:'小节一'}]},{id:'two',title:'课程二',sections:[{id:'s2',title:'小节二'}]}],
  summary:{members:1,active_learners:1,finished_learners:0,content_completion_rate:percent,completed_sections:2,total_sections:5},
  items:[{member_id:'student',display_name:'宋同学',student_number:'001',completed:2,total:5,percent,updated_at:'2026-09-26T08:00:00Z',current_section:'小节一',current_course:'课程一',courses:[{title:'课程一',completed:2,total:5,percent,sections:[{id:'s1',title:'小节一',completed:true}]}]}],
  sections:[{section_id:'s1',course_title:'课程一',title:'小节一',completed:1,total:1,percent:100}],checked_at:'2026-09-26T08:01:00Z'});
function deferred(){let resolve,reject;const promise=new Promise((yes,no)=>{resolve=yes;reject=no;});return {promise,resolve,reject};}
let rafSequence=0;
const rafCallbacks=new Map();
const resizeObservers=[];
if(typeof globalThis.requestAnimationFrame!=='function'){
  globalThis.requestAnimationFrame=callback=>{const id=++rafSequence;rafCallbacks.set(id,callback);return id;};
  globalThis.cancelAnimationFrame=id=>{rafCallbacks.delete(id);};
}
if(typeof globalThis.ResizeObserver==='undefined'){
  globalThis.ResizeObserver=class {
    constructor(callback){this.callback=callback;this.targets=[];this.disconnected=false;resizeObservers.push(this);}
    observe(target){if(!this.targets.includes(target))this.targets.push(target);}
    unobserve(target){this.targets=this.targets.filter(item=>item!==target);}
    disconnect(){this.disconnected=true;this.targets=[];}
  };
}
function flushPaintFrames(){const pending=[...rafCallbacks.values()];rafCallbacks.clear();for(const callback of pending)callback(Date.now());}
function resizeStage(h,id,width,height){
  const target=h.node(id);target.clientWidth=width;target.clientHeight=height;
  for(const observer of [...resizeObservers])if(!observer.disconnected&&observer.targets.includes(target))observer.callback([{target}]);
  flushPaintFrames();
}
function makeNode(){
  const attributes={},classes=new Set(),listeners=new Map();let html='';
  const withAttrTag=(attr,value,mutate)=>{
    const pattern=new RegExp('<button\\b[^>]*'+attr+'="'+String(value).replace(/[.*+?^${}()|[\]\\]/g,'\\$&')+'"[^>]*>');
    const found=pattern.exec(html);if(!found)return;
    html=html.slice(0,found.index)+mutate(found[0])+html.slice(found.index+found[0].length);
  };
  const el={textContent:'',disabled:false,value:'',hidden:false,dataset:{},style:{},clientWidth:720,clientHeight:270,
    offsetWidth:280,offsetHeight:104,contains:()=>true,querySelector:()=>null,
    querySelectorAll(selector){
      const match=/^\[(data-accuracy-mode|data-compare-class)\]$/.exec(selector);
      if(!match)return [];
      const attr=match[1];
      return (html.match(/<button\b[^>]*>/g)||[]).filter(tag=>tag.includes(attr+'=')).map(tag=>{
        const value=(tag.match(new RegExp(attr+'="([^"]*)"'))||[])[1];
        const dataset=attr==='data-accuracy-mode'?{accuracyMode:value}:{compareClass:value};
        return {
          dataset,
          setAttribute(name,next){withAttrTag(attr,value,found=>found.replace(new RegExp(name+'="[^"]*"'),name+'="'+String(next)+'"'));},
          classList:{toggle(name,force){
            const on=force===undefined?!new RegExp('class="[^"]*\\b'+name+'\\b').test(tag):Boolean(force);
            withAttrTag(attr,value,found=>{
              const cls=(found.match(/class="([^"]*)"/)||[])[1]||'';
              const parts=new Set(cls.split(/\s+/).filter(Boolean));
              if(on)parts.add(name);else parts.delete(name);
              return found.replace(/class="[^"]*"/,'class="'+[...parts].join(' ')+'"');
            });
            return on;
          }},
        };
      });
    },
    focus(){this.focused=true;},setSelectionRange(){},
    addEventListener(type,listener){if(!listeners.has(type))listeners.set(type,[]);listeners.get(type).push(listener);},
    removeEventListener(type,listener){listeners.set(type,(listeners.get(type)||[]).filter(item=>item!==listener));},
    listeners(type){return listeners.get(type)||[];},
    setAttribute(name,value){attributes[name]=String(value);},getAttribute(name){return attributes[name]??null;},
    classList:{
      add(...names){for(const name of names)classes.add(name);},
      remove(...names){for(const name of names)classes.delete(name);},
      toggle(name,force){const on=force===undefined?!classes.has(name):Boolean(force);if(on)classes.add(name);else classes.delete(name);return on;},
      contains(name){return classes.has(name);},
    }};
  Object.defineProperty(el,'innerHTML',{enumerable:true,get(){return html;},set(value){html=String(value);el.innerHTMLWrites=(el.innerHTMLWrites||0)+1;}});
  el.innerHTMLWrites=0;
  return el;
}
function harness(options={}){
  const nodes=new Map(),calls=[],timers=new Map(),dialogs=[];let timerId=0,visible=true;
  const classes=options.classrooms||[];
  const observerStart=resizeObservers.length;
  const content={innerHTML:'',contains:()=>true,querySelectorAll:()=>[],querySelector(selector){if(!nodes.has(selector)){
    nodes.set(selector,makeNode());
  }return nodes.get(selector);}};
  const view=createLearningAnalytics({content,api(path){const task=deferred();calls.push({path,...task});return task.promise;},
    openDialog:(...args)=>dialogs.push(args),icon:()=>'',pageHead:()=>'',button:()=>'',empty:()=>'',
    classrooms:()=>classes,
    schedule(fn){timers.set(++timerId,fn);return timerId;},cancel(id){timers.delete(id);},visible:()=>visible});
  return {view,content,calls,timers,dialogs,observers:()=>resizeObservers.slice(observerStart),node:id=>content.querySelector('#'+id),setVisible:value=>visible=value};
}
async function mount(h,response=result()){const pending=h.view.mount({id:'class1',name:'数经2401'},'');h.calls[0].resolve(response);await pending;}

function distributionResult(count=26,version='v1'){
  const response=result();
  response.sections=Array.from({length:count},(_,index)=>({
    course_id:'one',course_title:'课程一',section_id:'s'+(index+1),title:'主题 小节 '+String(index+1).padStart(2,'0'),
    completed:0,total:10,percent:0,
  }));
  response.courses=[{id:'one',title:'课程一',version,sections:response.sections.map(section=>({id:section.section_id,title:section.title}))}];
  return response;
}
const groupKey=(course='one',version='v1')=>JSON.stringify([course,version]);
const attrEscape=value=>String(value).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
function groupExpanded(h,key){
  const button=(h.node('analytics-sections').innerHTML.match(/<button\b[^>]*>/g)||[])
    .find(tag=>tag.includes('data-dist-action="toggle"')&&tag.includes('data-dist-group="'+attrEscape(key)+'"'));
  assert.ok(button,'course group must expose a keyboard-accessible toggle button');
  return /aria-expanded="true"/.test(button);
}
function distributionAction(h,action,key=groupKey()){
  const target={dataset:{distAction:action,distGroup:key},closest:()=>target};
  h.node('analytics-sections').onclick({target,preventDefault(){}});
}
function distributionSearch(h,value){const input=h.node('analytics-dist-search');input.value=value;input.oninput();}
function distributionFilter(h,value){const input=h.node('analytics-dist-filter');input.value=value;input.onchange();}
async function update(h,response){const pending=h.view.refresh({background:true});h.calls.at(-1).resolve(response);await pending;}

test('renders 2/5 reading progress and manual refresh gives completion feedback',async()=>{
  const h=harness();await mount(h);
  assert.equal(h.node('analytics-completion').textContent,'40%');
  assert.ok(h.node('student-rows').innerHTML.includes('2/5 小节已读'));
  const pending=h.view.refresh({manual:true});
  assert.equal(h.content.querySelector('[data-action="refresh-members"]').disabled,true);
  h.calls[1].resolve(result());await pending;
  assert.match(h.node('analytics-sync-label').textContent,/刷新完成/);
  assert.equal(h.content.querySelector('[data-action="refresh-members"]').disabled,false);
  h.view.showStudent('student');assert.match(h.dialogs[0][1],/已读/);h.view.leave();
});

test('a slow old filter response cannot replace the newly selected course',async()=>{
  const h=harness();await mount(h);
  const old=h.view.selectCourse('one'),fresh=h.view.selectCourse('two');
  assert.match(h.calls[2].path,/course_id=two/);
  h.calls[2].resolve(result(80));await fresh;h.calls[1].resolve(result(20));await old;
  assert.equal(h.node('analytics-completion').textContent,'80%');
  assert.match(h.node('analytics-course-filter').innerHTML,/value="two" selected/);
  assert.match(h.node('analytics-course-filter').innerHTML,/value="one"/);
  assert.equal(h.timers.size,1);h.view.leave();
});

test('polling retries a failure, retains prior data and pauses while hidden',async()=>{
  const h=harness();await mount(h);
  const pending=h.view.refresh({manual:true});h.calls[1].reject(new Error('网络连接中断'));await pending;
  assert.equal(h.node('analytics-completion').textContent,'40%');
  assert.match(h.node('analytics-sync-label').textContent,/同步失败.*保留上次/);
  assert.equal(h.timers.size,1);
  h.setVisible(false);await [...h.timers.values()][0]();assert.equal(h.calls.length,2);
  h.setVisible(true);const retry=[...h.timers.values()][0]();h.calls[2].resolve(result(60));await retry;
  assert.equal(h.node('analytics-completion').textContent,'60%');h.view.leave();assert.equal(h.timers.size,0);
});

test('leaving page discards inflight responses and cancels timers',async()=>{
  const h=harness();await mount(h);const pending=h.view.refresh();h.view.leave();
  h.calls[1].resolve(result(100));await pending;assert.equal(h.timers.size,0);
  assert.equal(h.node('analytics-completion').textContent,'40%');
});

test('invalidated published section resets filter and fetches current catalog',async()=>{
  const h=harness();await mount(h);let pending=h.view.selectCourse('one');h.calls[1].resolve(result());await pending;
  pending=h.view.selectSection('s1');
  h.calls[2].reject(Object.assign(new Error('章节已变更'),{code:'ANALYTICS_SECTION_NOT_FOUND'}));
  await Promise.resolve();await Promise.resolve();
  assert.match(h.calls[3].path,/course_id=one$/);h.calls[3].resolve(result(0));await pending;
  assert.equal(h.node('analytics-completion').textContent,'0%');h.view.leave();
});

test('initial errors remain retryable and empty classes do not fetch analytics',async()=>{
  const h=harness();const pending=h.view.mount({id:'class1',name:'班级'},'');h.calls[0].reject(new Error('连接失败'));await pending;
  assert.match(h.node('student-rows').innerHTML,/连接失败/);assert.equal(h.timers.size,1);
  await h.view.mount(undefined,'');assert.equal(h.calls.length,1);assert.equal(h.timers.size,0);h.view.leave();
});

test('student details escape user-controlled content and explain reading scope',()=>{
  const member=result().items[0];member.courses[0].title='<script>alert(1)</script>';member.courses[0].sections[0].title='<img onerror=alert(1)>';
  const html=studentReadingDetail(member);assert.ok(!html.includes('<script>'));assert.ok(!html.includes('<img'));
  assert.match(html,/&lt;script&gt;/);assert.match(html,/不等同于测验通过/);
  assert.match(readingProgress({total:0}),/暂无已发布内容/);
});

test('distribution groups use course IDs and preserve order when course titles and section IDs repeat',()=>{
  const response=distributionResult(2);
  response.courses.push({id:'two',title:'课程一',version:'v2',sections:[{id:'s1',title:'第二门课的小节'}]});
  response.sections.splice(1,0,{course_id:'two',course_title:'课程一',section_id:'s1',title:'第二门课的小节',completed:2,total:3,percent:67});
  response.sections[0].completed=2;response.sections[0].percent=20;
  response.sections[2].completed=6;response.sections[2].percent=60;
  const original=structuredClone(response);
  const groups=readingDistributionGroups(response);
  assert.deepEqual(groups.map(group=>group.id),['one','two']);
  assert.deepEqual(groups.map(group=>group.key),[groupKey(),groupKey('two','v2')]);
  assert.equal(groups[0].title,'课程一');
  assert.deepEqual(groups[0].sections.map(section=>section.section_id),['s1','s2']);
  assert.equal(groups[0].totalSections,2);assert.equal(groups[0].matchedSections,2);
  assert.equal(groups[0].completed,8);assert.equal(groups[0].total,20);assert.equal(groups[0].percent,40);
  assert.equal(groups[1].completed,2);assert.equal(groups[1].total,3);assert.equal(groups[1].percent,67);
  assert.deepEqual(response,original,'grouping and aggregation must leave API records unchanged');
});

test('legacy distribution entries can resolve their course from the section catalog',()=>{
  const groups=readingDistributionGroups(result());
  assert.equal(groups.length,1);assert.equal(groups[0].id,'one');
  assert.equal(groups[0].key,groupKey('one',null));
  assert.equal(groups[0].sections[0].section_id,'s1');
});

test('distribution paging shows 12 records and clamps requested pages after data changes',()=>{
  const response=distributionResult();
  const pageTwo=readingDistributionGroups(response,{pages:new Map([[groupKey(),2]])})[0];
  assert.equal(pageTwo.page,2);assert.equal(pageTwo.pages,3);
  assert.deepEqual(pageTwo.sections.map(section=>section.section_id),Array.from({length:12},(_,index)=>'s'+(index+13)));
  const final=readingDistributionGroups(response,{pages:new Map([[groupKey(),99]])})[0];
  assert.equal(final.page,3);assert.deepEqual(final.sections.map(section=>section.section_id),['s25','s26']);
  const first=readingDistributionGroups(response,{pages:new Map([[groupKey(),-1]])})[0];
  assert.equal(first.page,1);assert.equal(first.sections.length,12);
  const reduced=readingDistributionGroups(distributionResult(12),{pages:new Map([[groupKey(),2]])})[0];
  assert.equal(reduced.page,1);assert.equal(reduced.pages,1);assert.equal(reduced.sections.length,12);
});

test('distribution search trims and ignores case without changing course aggregate statistics',()=>{
  const response=distributionResult(3);
  response.sections[0].title='Alpha 实验';response.sections[0].completed=10;response.sections[0].percent=100;
  response.sections[1].title='Beta 案例';response.sections[1].completed=2;response.sections[1].percent=20;
  response.sections[2].title='ALPHABET 练习';response.sections[2].completed=3;response.sections[2].percent=30;
  const groups=readingDistributionGroups(response,{search:'  alPHA '});
  assert.equal(groups[0].matchedSections,2);assert.equal(groups[0].totalSections,3);
  assert.deepEqual(groups[0].sections.map(section=>section.section_id),['s1','s3']);
  assert.equal(groups[0].completed,15);assert.equal(groups[0].total,30);assert.equal(groups[0].percent,50);
  const unmatched=readingDistributionGroups(response,{search:'课程一'});
  assert.equal(unmatched.length,1,'pure grouping retains unmatched groups for stable UI state');
  assert.equal(unmatched[0].matchedSections,0);assert.deepEqual(unmatched[0].sections,[]);
  assert.equal(unmatched[0].page,1);assert.equal(unmatched[0].pages,1);
});

test('completion filters distinguish threshold boundaries, unfinished records and empty classes',()=>{
  const response=distributionResult(6);
  const values=[[0,0,0],[0,10,0],[39,100,39],[4,10,40],[100,100,100],[999,1000,100]];
  response.sections.forEach((section,index)=>{
    [section.completed,section.total,section.percent]=values[index];
  });
  const ids=completion=>readingDistributionGroups(response,{completion})[0].sections.map(section=>section.section_id);
  assert.deepEqual(ids('all'),['s1','s2','s3','s4','s5','s6']);
  assert.deepEqual(ids('low'),['s2','s3'],'40 percent is not below the 40 percent threshold');
  assert.deepEqual(ids('incomplete'),['s2','s3','s4','s6'],'rounded 100 percent can still mean unfinished');
  assert.deepEqual(ids('complete'),['s5'],'zero students must not mean completed');
  const emptyClass=distributionResult(1);emptyClass.sections[0].total=0;
  assert.equal(readingDistributionGroups(emptyClass)[0].percent,null);
  assert.equal(readingDistributionGroups(emptyClass,{completion:'low'})[0].matchedSections,0);
});

test('local distribution controls leave API scope, upper metrics, charts and student rows unchanged',async()=>{
  const h=harness();await mount(h,distributionResult());
  const watched=['analytics-completion','analytics-started','analytics-finished','student-rows','analytics-chart-donut','analytics-chart-bars','analytics-chart-first-record'];
  const before=watched.map(id=>[h.node(id).textContent,h.node(id).innerHTML]);
  const requests=h.calls.length;
  distributionSearch(h,'小节 02');distributionFilter(h,'low');
  assert.match(h.node('analytics-sections').innerHTML,/主题 小节 02/);
  assert.doesNotMatch(h.node('analytics-sections').innerHTML,/主题 小节 01/);
  assert.equal(h.calls.length,requests,'display-only filters must not fetch a different analytics scope');
  assert.deepEqual(watched.map(id=>[h.node(id).textContent,h.node(id).innerHTML]),before);
  h.node('analytics-dist-reset').onclick({preventDefault(){}});
  assert.equal(h.node('analytics-dist-search').value,'');assert.equal(h.node('analytics-dist-filter').value,'all');
  assert.match(h.node('analytics-sections').innerHTML,/主题 小节 01/);h.view.leave();
});

test('distribution search, completion filter, page and fold survive automatic refresh',async()=>{
  const h=harness();await mount(h,distributionResult());
  distributionSearch(h,'主题');distributionFilter(h,'low');
  distributionAction(h,'next');
  assert.match(h.node('analytics-sections').innerHTML,/主题 小节 13/);
  assert.doesNotMatch(h.node('analytics-sections').innerHTML,/主题 小节 01/);
  assert.equal(groupExpanded(h,groupKey()),true);
  distributionAction(h,'toggle');assert.equal(groupExpanded(h,groupKey()),false);
  await update(h,distributionResult());
  assert.equal(h.node('analytics-dist-search').value,'主题');assert.equal(h.node('analytics-dist-filter').value,'low');
  assert.equal(groupExpanded(h,groupKey()),false);
  distributionAction(h,'toggle');assert.equal(groupExpanded(h,groupKey()),true);
  assert.match(h.node('analytics-sections').innerHTML,/主题 小节 13/);
  assert.doesNotMatch(h.node('analytics-sections').innerHTML,/主题 小节 01/);
  distributionAction(h,'previous');
  assert.match(h.node('analytics-sections').innerHTML,/主题 小节 01/);h.view.leave();
});

test('changing distribution search or completion filters resets the page and expands matching courses',async()=>{
  const h=harness();await mount(h,distributionResult());
  distributionAction(h,'next');distributionAction(h,'toggle');
  distributionSearch(h,'小节 26');
  assert.equal(groupExpanded(h,groupKey()),true);
  assert.match(h.node('analytics-sections').innerHTML,/主题 小节 26/);
  distributionSearch(h,'主题');distributionAction(h,'next');distributionAction(h,'toggle');
  distributionFilter(h,'low');
  assert.equal(groupExpanded(h,groupKey()),true);
  assert.match(h.node('analytics-sections').innerHTML,/主题 小节 01/);
  assert.doesNotMatch(h.node('analytics-sections').innerHTML,/主题 小节 13/);h.view.leave();
});

test('class and main course scope changes reset local distribution controls',async()=>{
  const h=harness();await mount(h,distributionResult());
  distributionSearch(h,'主题');distributionFilter(h,'low');distributionAction(h,'next');
  const selected=h.view.selectCourse('one');h.calls.at(-1).resolve(distributionResult());await selected;
  assert.equal(h.node('analytics-dist-search').value,'');assert.equal(h.node('analytics-dist-filter').value,'all');
  assert.match(h.node('analytics-sections').innerHTML,/主题 小节 01/);
  distributionSearch(h,'主题');distributionFilter(h,'low');distributionAction(h,'next');
  const changed=h.view.mount({id:'class2',name:'另一个班级'},'');
  assert.doesNotMatch(h.calls.at(-1).path,/course_id=/);
  h.calls.at(-1).resolve(distributionResult());await changed;
  assert.equal(h.node('analytics-dist-search').value,'');assert.equal(h.node('analytics-dist-filter').value,'all');
  assert.match(h.node('analytics-sections').innerHTML,/主题 小节 01/);h.view.leave();
});

test('republishing uses a new group identity instead of inheriting the previous version page and fold',async()=>{
  const h=harness();await mount(h,distributionResult());
  distributionAction(h,'next');distributionAction(h,'toggle');
  await update(h,distributionResult(26,'v2'));
  assert.equal(groupExpanded(h,groupKey('one','v2')),true);
  assert.match(h.node('analytics-sections').innerHTML,/主题 小节 01/);
  assert.doesNotMatch(h.node('analytics-sections').innerHTML,/主题 小节 13/);h.view.leave();
});

test('distribution rendering escapes course names, section titles and group identity attributes',async()=>{
  const response=distributionResult(1);
  const hostile='one" onclick="alert(1)';
  response.courses[0].id=hostile;response.courses[0].title='<img src=x onerror=alert(1)>';
  response.sections[0].course_id=hostile;response.sections[0].course_title=response.courses[0].title;
  response.sections[0].title='<script>alert(1)</script>';
  const h=harness();await mount(h,response);
  const html=h.node('analytics-sections').innerHTML;
  assert.doesNotMatch(html,/<img|<script|onclick="alert/);
  assert.match(html,/&lt;img/);assert.match(html,/&lt;script&gt;/);
  assert.equal(groupExpanded(h,groupKey(hostile)),true);h.view.leave();
});

test('7-day line chart counts first course records and labels the evidence boundary',async()=>{
  const h=harness();const response=result();
  response.items[0].first_record_at=response.checked_at;
  await mount(h,response);
  const chart=h.node('analytics-chart-first-record').innerHTML;
  assert.match(chart,/近七天首次保存阅读记录/);
  assert.match(chart,/不是每日活跃人数/);
  assert.equal((chart.match(/<circle /g)||[]).length,7);
  assert.match(chart,/1 位首次记录学生/);
  h.view.leave();
});


test('status legend filters the roster only, including partial records without a check mark',async()=>{
  const h=harness(), response=result();
  response.items[0].courses[0].course_id='one';
  response.items.push({...response.items[0],courses:[],member_id:'no-record',display_name:'无记录示例',completed:0,updated_at:'',percent:0});
  await mount(h,response);
  assert.match(h.node('analytics-chart-bars').innerHTML,/1\/2 人有记录/);
  const donut=h.node('analytics-chart-donut');
  const event={target:{closest:()=>({dataset:{readingState:'idle'}})}};
  donut.onclick(event);
  assert.match(h.node('student-rows').innerHTML,/无记录示例/);
  assert.doesNotMatch(h.node('student-rows').innerHTML,/宋同学/);
  donut.onclick(event);assert.match(h.node('student-rows').innerHTML,/宋同学/);
  assert.equal(h.calls.length,1);h.view.leave();
});

test('course and section charts use IDs, suppress stale results on errors and hide section trend',async()=>{
  const h=harness(), response=distributionResult(24);await mount(h,response);
  const click=id=>h.node('analytics-chart-bars').onclick({target:{closest:()=>({dataset:{readingTarget:id}})}});
  const pending=click('one');assert.match(h.calls[1].path,/course_id=one$/);
  h.calls[1].resolve(response);await pending;
  assert.match(h.node('analytics-chart-bars').innerHTML,/data-reading-target="s24"/);
  const section=click('s24');assert.match(h.calls[2].path,/course_id=one&section_id=s24/);
  h.calls[2].resolve({...response,selection:{section_id:'s24'}});await section;
  assert.equal(h.node('analytics-trend-card').hidden,true);
  const fail=h.view.selectCourse('two');h.calls[3].reject(new Error('超时'));await fail;
  h.node('analytics-search').oninput();
  assert.equal(h.node('analytics-chart-bars').innerHTML,'');
  assert.equal(h.node('analytics-chart-donut').innerHTML,'');
  assert.doesNotMatch(h.node('student-rows').innerHTML,/宋同学/);h.view.leave();
});

function assessmentMain(){
  const response=result();
  response.capabilities={reading:true,assessments:true,experiments:false};
  return response;
}
function assessmentResult(){
  const options=[{option_index:0,option_text:'A选项',count:1},{option_index:1,option_text:'B选项',count:1}];
  return {
    covered_courses:[{id:'one',title:'课程一',version:'v1'}],
    uncovered_courses:[{id:'two',title:'课程二',version:'v1'}],
    summary:{members:4,total_questions:3,participants:3,participation_rate:75,completed_all_learners:1,
      first_try_accuracy:50,latest_accuracy:75,total_submissions:5},
    knowledge_points:[
      {knowledge_point:'函数',question_count:2,answered_learners:2,first_try_accuracy:25,latest_accuracy:75,low_sample:false},
      {knowledge_point:'极限',question_count:1,answered_learners:2,first_try_accuracy:0,latest_accuracy:50,low_sample:true},
      {knowledge_point:'空点',question_count:1,answered_learners:0,first_try_accuracy:null,latest_accuracy:null,low_sample:true},
    ],
    questions:[
      {question_id:'q1',course_id:'one',section_id:'s1',knowledge_point:'函数',stem_summary:'函数题干一',options:['A选项','B选项'],
        answered_learners:2,first_try_accuracy:50,latest_accuracy:100,option_counts:options.map(option=>({...option}))},
      {question_id:'q2',course_id:'one',section_id:'s1',knowledge_point:'函数',stem_summary:'函数题干二',options:['A选项','B选项'],
        answered_learners:1,first_try_accuracy:0,latest_accuracy:100,option_counts:[{option_index:0,option_text:'A选项',count:1},{option_index:1,option_text:'B选项',count:0}]},
      {question_id:'q3',course_id:'one',section_id:'s1',knowledge_point:'极限',stem_summary:'极限题干',options:['A选项','B选项'],
        answered_learners:2,first_try_accuracy:100,latest_accuracy:100,option_counts:[{option_index:0,option_text:'A选项',count:0},{option_index:1,option_text:'B选项',count:2}]},
    ],
    items:[
      {member_id:'s-a',display_name:'安然',student_number:'s-01',answered_questions:3,total_questions:3,first_try_accuracy:67,latest_accuracy:100,
        weak_points:['极限'],last_submitted_at:'2026-12-18T08:00:00',has_previous_version:true,question_details:[
          {question_id:'q1',course_id:'one',section_id:'s1',knowledge_point:'函数',stem_summary:'函数题干一',answered:true,
            first_is_correct:false,latest_selected_index:1,latest_is_correct:true,attempt_count:2,last_submitted_at:'2026-12-18T07:50:00'},
          {question_id:'q2',course_id:'one',section_id:'s1',knowledge_point:'函数',stem_summary:'函数题干二',answered:true,
            first_is_correct:false,latest_selected_index:0,latest_is_correct:false,attempt_count:1,last_submitted_at:'2026-12-18T07:40:00'},
          {question_id:'q3',course_id:'one',section_id:'s1',knowledge_point:'极限',stem_summary:'极限题干',answered:true,
            first_is_correct:true,latest_selected_index:1,latest_is_correct:true,attempt_count:1,last_submitted_at:'2026-12-18T07:30:00'},
        ]},
      {member_id:'s-b',display_name:'白同学',student_number:'s-02',answered_questions:2,total_questions:3,first_try_accuracy:50,latest_accuracy:50,
        weak_points:['函数'],last_submitted_at:'2026-12-18T07:00:00',has_previous_version:false,question_details:[]},
      {member_id:'s-c',display_name:'陈同学',student_number:'s-03',answered_questions:1,total_questions:3,first_try_accuracy:0,latest_accuracy:100,
        weak_points:['极限','函数'],last_submitted_at:'',has_previous_version:false,question_details:[]},
      {member_id:'s-d',display_name:'丁同学',student_number:'s-04',answered_questions:0,total_questions:3,first_try_accuracy:null,latest_accuracy:null,
        weak_points:[],last_submitted_at:'',has_previous_version:false,question_details:[]},
    ],
    checked_at:'2026-12-18T08:05:00',
  };
}
const settle=()=>new Promise(resolve=>setImmediate(resolve));
function clickTab(h,tab){
  const target={dataset:{analyticsTab:tab},closest:()=>target};
  h.node('analytics-evidence-tabs').onclick({target});
}
function clickAssessment(h,dataset={},id=''){
  const target={id,dataset,closest:()=>target};
  h.node('analytics-assessment-body').onclick({target});
}
async function loadAssessment(h,response=assessmentResult()){
  clickTab(h,'assessment');h.calls.at(-1).resolve(response);await settle();
}
const assessmentHtml=h=>['analytics-assessment-body','analytics-assessment-points','analytics-assessment-questions',
  'analytics-assessment-students','analytics-assessment-active-point'].map(id=>h.node(id).innerHTML).join('\n');

test('assessment percentages and empty states never invent a zero score',()=>{
  assert.equal(assessmentPercent(0),'0%');
  assert.equal(assessmentPercent(100),'100%');
  assert.equal(assessmentPercent(59.4),'59%');
  assert.equal(assessmentPercent(null),'—');
  assert.equal(assessmentPercent(undefined),'—');
  assert.equal(assessmentPercent(''),'—');
  assert.equal(assessmentPercent('not-a-number'),'—');
});

test('assessment helpers sort and filter knowledge points, questions and students without changing the response',()=>{
  const response=assessmentResult(),before=structuredClone(response);
  assert.deepEqual(assessmentKnowledgePoints(response).map(item=>item.knowledge_point),['极限','函数','空点']);
  assert.deepEqual(assessmentQuestions(response,'函数').map(item=>item.question_id),['q2','q1']);
  assert.deepEqual(assessmentQuestions(response).map(item=>item.question_id),['q2','q1','q3']);
  const ids=options=>assessmentStudents(response,options).map(member=>member.member_id);
  assert.deepEqual(ids({}),['s-c','s-b','s-a','s-d']);
  assert.deepEqual(ids({filter:'low'}),['s-c','s-b']);
  assert.deepEqual(ids({filter:'unparticipated'}),['s-d']);
  assert.deepEqual(ids({filter:'complete'}),['s-a']);
  assert.deepEqual(ids({search:'  S-02 '}),['s-b']);
  assert.deepEqual(ids({knowledgePoint:'函数'}),['s-c','s-b']);
  assert.deepEqual(ids({sort:'latest'}),['s-b','s-a','s-c','s-d']);
  assert.deepEqual(ids({sort:'recent'}),['s-a','s-b','s-c','s-d']);
  const boundary=assessmentResult();
  boundary.items=[
    {...boundary.items[1],member_id:'sixty',first_try_accuracy:60,display_name:'边界六十'},
    {...boundary.items[1],member_id:'fifty-nine',first_try_accuracy:59,display_name:'边界五十九'},
  ];
  assert.deepEqual(assessmentStudents(boundary,{filter:'low'}).map(member=>member.member_id),['fifty-nine']);
  assert.deepEqual(response,before,'sorting and filtering must not mutate API data');
});

test('assessment tabs load on demand, retain reading content, and the experiment tab stays a network-free placeholder',async()=>{
  const h=harness();await mount(h,assessmentMain());
  const readingBefore=h.node('student-rows').innerHTML;
  assert.equal(h.calls.length,1,'mounting the reading tab must not load self-test data');
  assert.equal(h.node('analytics-reading-pane').hidden,false);
  assert.equal(h.node('analytics-assessment-pane').hidden,true);
  assert.equal(h.node('analytics-tab-reading').getAttribute('aria-selected'),'true');
  assert.equal(h.node('analytics-tab-assessment').getAttribute('aria-selected'),'false');

  clickTab(h,'assessment');
  assert.equal(h.calls.length,2);
  assert.match(h.calls[1].path,/\/learning-analytics\/assessments$/);
  assert.match(h.node('analytics-assessment-body').innerHTML,/正在读取自测结果/);
  assert.equal(h.node('analytics-reading-pane').hidden,true);
  assert.equal(h.node('analytics-assessment-pane').hidden,false);
  assert.equal(h.node('analytics-tab-assessment').getAttribute('aria-selected'),'true');

  h.calls[1].resolve(assessmentResult());await settle();
  const html=assessmentHtml(h);
  for(const text of ['参与自测人数（参与率）','参与率 75% · 班级 4 人','本平台首次作答正确率','订正后最新正确率',
    '全部题目已答人数','共 3 道结构化题 · 5 次提交','统计覆盖','尚未接入','课程二','样本较小','首次作答选择分布']) {
    assert.ok(html.includes(text),'expected assessment copy: '+text);
  }
  assert.match(html,/id="analytics-assess-participation">3 人</);
  assert.match(html,/id="analytics-assess-first">50%</);
  assert.match(html,/id="analytics-assess-latest">75%</);
  assert.match(html,/id="analytics-assess-completed">1 人</);
  assert.deepEqual((html.match(/class="analytics-kp-row[^"]*"/g)||[]).length,3);
  assert.ok(html.indexOf('极限')<html.indexOf('函数') && html.indexOf('函数')<html.indexOf('空点'));
  assert.match(html,/data-assessment-kp="极限"/);
  assert.match(html,/data-member="s-a"/);
  const questions=h.node('analytics-assessment-questions').innerHTML;
  assert.ok(questions.indexOf('函数题干二')<questions.indexOf('函数题干一') && questions.indexOf('函数题干一')<questions.indexOf('极限题干'));
  const students=h.node('analytics-assessment-students').innerHTML;
  assert.ok(students.indexOf('陈同学')<students.indexOf('白同学') && students.indexOf('白同学')<students.indexOf('安然'));
  assert.equal(h.node('student-rows').innerHTML,readingBefore,'opening the assessment tab must not rewrite reading rows');

  clickTab(h,'reading');
  assert.equal(h.node('analytics-reading-pane').hidden,false);
  assert.equal(h.node('analytics-assessment-pane').hidden,true);
  clickTab(h,'assessment');
  assert.equal(h.calls.length,2,'returning to a cached scope must not repeat the self-test request');
  clickTab(h,'experiment');
  assert.equal(h.calls.length,2,'the experiment placeholder must not call an API');
  assert.equal(h.node('analytics-experiment-pane').hidden,false);
  assert.match(h.content.innerHTML,/实验结果将在自测口径确认后的下一阶段接入/);
  const tabs=h.node('analytics-evidence-tabs');let prevented=false;
  tabs.onkeydown({key:'End',target:{closest:()=>({dataset:{analyticsTab:'assessment'}})},preventDefault(){prevented=true;}});
  assert.equal(prevented,true);
  assert.equal(h.node('analytics-tab-experiment').getAttribute('aria-selected'),'true');
  assert.equal(h.calls.length,2);
  h.view.leave();
});

test('assessment retry is explicit, failure preserves reading data and is never shown as zero results',async()=>{
  const h=harness();await mount(h,assessmentMain());const reading=h.node('student-rows').innerHTML;
  clickTab(h,'assessment');h.calls[1].reject(new Error('接口暂不可用'));await settle();
  let html=assessmentHtml(h);
  assert.match(html,/role="alert"/);assert.match(html,/自测结果暂时无法读取/);assert.match(html,/接口暂不可用/);
  assert.match(html,/不显示模拟的 0%/);assert.doesNotMatch(html,/analytics-assess-participation/);
  assert.equal(h.node('student-rows').innerHTML,reading);
  clickAssessment(h,{assessmentRetry:''});
  assert.equal(h.calls.length,3);
  assert.match(h.calls[2].path,/assessments$/);
  h.calls[2].resolve(assessmentResult());await settle();
  assert.match(h.node('analytics-assessment-body').innerHTML,/参与率 75%/);
  h.view.leave();
});

test('unsupported assessments never issue the request, while the combined student dialog explains the boundary',async()=>{
  const response=assessmentMain();response.capabilities.assessments=false;
  const h=harness();await mount(h,response);const reading=h.node('student-rows').innerHTML;
  clickTab(h,'assessment');assert.equal(h.calls.length,1);
  assert.match(h.node('analytics-assessment-body').innerHTML,/当前课程尚未接入结构化自测题库/);
  assert.doesNotMatch(h.node('analytics-assessment-body').innerHTML,/analytics-assess-participation/);
  clickTab(h,'experiment');assert.equal(h.calls.length,1);
  await h.view.showStudent('student');assert.equal(h.calls.length,1);
  assert.equal(h.dialogs.length,1);assert.equal(h.dialogs[0][0],'宋同学 · 学习明细');
  assert.match(h.dialogs[0][1],/阅读明细/);assert.match(h.dialogs[0][1],/自测明细/);
  assert.match(h.dialogs[0][1],/当前课程尚未接入结构化自测题库/);
  assert.match(h.dialogs[0][1],/阅读进度与自测结果分别统计，不合并为综合成绩/);
  assert.equal(h.node('student-rows').innerHTML,reading);
  h.view.leave();
});

test('assessment local controls filter in place, keep state on background refresh, and cross-filter questions and students',async()=>{
  const h=harness();await mount(h,assessmentMain());await loadAssessment(h);
  const body=h.node('analytics-assessment-body'),requests=h.calls.length;
  body.onchange({target:{id:'analytics-assess-filter',value:'low'}});
  let students=h.node('analytics-assessment-students').innerHTML;
  assert.match(students,/陈同学/);assert.match(students,/白同学/);assert.doesNotMatch(students,/安然|丁同学/);
  assert.equal(h.calls.length,requests);
  body.oninput({target:{id:'analytics-assess-search',value:'S-02'}});
  students=h.node('analytics-assessment-students').innerHTML;
  assert.match(students,/白同学/);assert.doesNotMatch(students,/陈同学|安然|丁同学/);
  assert.equal(h.calls.length,requests);

  const refreshing=h.view.refresh({background:true});h.calls.at(-1).resolve(assessmentMain());await refreshing;await settle();
  assert.match(h.calls.at(-1).path,/\/assessments$/);
  h.calls.at(-1).resolve(assessmentResult());await settle();
  assert.match(body.innerHTML,/value="low" selected/);
  assert.match(body.innerHTML,/id="analytics-assess-search"[^>]*value="S-02"/);
  assert.match(h.node('analytics-assessment-students').innerHTML,/白同学/);
  assert.doesNotMatch(h.node('analytics-assessment-students').innerHTML,/陈同学|安然|丁同学/);

  clickAssessment(h,{},'analytics-assess-reset');
  assert.equal(h.calls.length,requests+2);
  assert.match(h.node('analytics-assessment-students').innerHTML,/安然/);
  clickAssessment(h,{assessmentKp:'函数'});
  assert.match(assessmentHtml(h),/正在查看知识点「函数」/);
  assert.match(assessmentHtml(h),/data-assessment-kp="函数" aria-pressed="true"/);
  const filteredQuestions=h.node('analytics-assessment-questions').innerHTML;
  assert.match(filteredQuestions,/函数题干一/);assert.match(filteredQuestions,/函数题干二/);assert.doesNotMatch(filteredQuestions,/极限题干/);
  const filteredStudents=h.node('analytics-assessment-students').innerHTML;
  assert.match(filteredStudents,/白同学/);assert.match(filteredStudents,/陈同学/);assert.doesNotMatch(filteredStudents,/安然|丁同学/);
  assert.equal(h.calls.length,requests+2,'knowledge-point drill-down is local and must not request a narrower scope');
  clickAssessment(h,{assessmentKpClear:''});
  assert.match(h.node('analytics-assessment-questions').innerHTML,/极限题干/);
  assert.match(h.node('analytics-assessment-students').innerHTML,/安然/);
  h.view.leave();
});

test('changing scope discards an old self-test response so course and section evidence cannot leak into the new view',async()=>{
  const h=harness();await mount(h,assessmentMain());await loadAssessment(h);
  const firstChange=h.view.selectCourse('one');
  h.calls.at(-1).resolve(assessmentMain());await firstChange;await settle();
  const oldAssessment=h.calls.at(-1);
  assert.match(oldAssessment.path,/\/assessments\?course_id=one$/);
  const nextChange=h.view.selectCourse('two');
  h.calls.at(-1).resolve(assessmentMain());await nextChange;await settle();
  const freshAssessment=h.calls.at(-1);
  assert.match(freshAssessment.path,/\/assessments\?course_id=two$/);
  oldAssessment.resolve(assessmentResult());await settle();
  assert.doesNotMatch(assessmentHtml(h),/参与率 75%/);

  const fresh=assessmentResult();
  fresh.summary.participants=1;fresh.summary.participation_rate=25;
  fresh.summary.first_try_accuracy=100;fresh.summary.latest_accuracy=100;
  fresh.covered_courses=[{id:'two',title:'课程二',version:'v1'}];fresh.uncovered_courses=[];
  fresh.knowledge_points=[{knowledge_point:'新范围知识点',question_count:1,answered_learners:1,first_try_accuracy:100,latest_accuracy:100,low_sample:true}];
  fresh.questions=[];fresh.items=[];
  freshAssessment.resolve(fresh);await settle();
  const html=assessmentHtml(h);
  assert.match(html,/参与率 25%/);assert.match(html,/新范围知识点/);assert.doesNotMatch(html,/75%/);
  h.view.leave();
});

test('student details open both evidence sections, prefetch if needed, and escape topic, option and question labels',async()=>{
  const response=assessmentMain(),assessment=assessmentResult();
  const bad='<img src=x onerror=alert(1)>';
  assessment.items[0].weak_points=[bad];
  assessment.items[0].question_details[1].stem_summary='<script>alert(1)</script>';
  assessment.questions[0].options[1]=bad;
  const detail=studentAnalyticsDetail(assessment.items[0],{assessment:assessment.items[0],questions:assessment.questions});
  assert.doesNotMatch(detail,/<img|<script/);
  assert.match(detail,/&lt;img/);assert.match(detail,/&lt;script&gt;/);
  assert.match(detail,/阅读明细/);assert.match(detail,/自测明细/);
  assert.match(detail,/首次作答：错误/);assert.match(detail,/最新选择：B\. &lt;img/);
  assert.match(detail,/尝试 2 次/);assert.match(detail,/此学生有旧版自测记录/);
  assert.match(detail,/不合并为综合成绩/);

  response.items[0]={...response.items[0],member_id:'s-a',display_name:'安然',student_number:'s-01'};
  const dialogAssessment=assessmentResult();
  const h=harness();await mount(h,response);const requests=h.calls.length;
  const opening=h.view.showStudent('s-a');
  assert.equal(h.dialogs.length,1);assert.equal(h.dialogs[0][0],'安然 · 学习明细');
  assert.match(h.dialogs[0][1],/正在读取自测结果与作答明细/);
  assert.equal(h.calls.length,requests+1);assert.match(h.calls.at(-1).path,/assessments$/);
  h.calls.at(-1).resolve(dialogAssessment);await opening;
  assert.equal(h.dialogs.length,2);
  assert.match(h.dialogs[1][1],/阅读明细/);assert.match(h.dialogs[1][1],/自测明细/);
  assert.match(h.dialogs[1][1],/最新选择：B\. B选项/);
  assert.match(h.dialogs[1][1],/首次作答：错误.*最新作答：正确.*尝试 2 次/);
  assert.match(h.dialogs[1][1],/不合并为综合成绩/);
  await h.view.showStudent('s-a');
  assert.equal(h.calls.length,requests+1,'a cached self-test scope must not be requested again by the dialog');
  assert.equal(h.dialogs.length,3);
  h.view.leave();
});

test('assessment rendering escapes user-controlled knowledge points, questions, options and student names',async()=>{
  const bad='<img src=x onerror=alert(1)>';
  const response=assessmentMain(),assessment=assessmentResult();
  assessment.knowledge_points[0].knowledge_point=bad;
  assessment.questions[0].knowledge_point=bad;assessment.questions[0].stem_summary=bad;
  assessment.questions[0].option_counts[0].option_text='<script>alert(1)</script>';
  assessment.items[0].display_name=bad;assessment.items[0].weak_points=[bad];
  const h=harness();await mount(h,response);await loadAssessment(h,assessment);
  const html=assessmentHtml(h);
  assert.doesNotMatch(html,/<img|<script/);
  assert.match(html,/&lt;img/);assert.match(html,/&lt;script&gt;/);
  assert.match(html,/data-assessment-kp="&lt;img src=x onerror=alert\(1\)&gt;"/);
  h.view.leave();
});

const CLASSROOMS=[
  {id:'class1',name:'数经2401',members:32},
  {id:'class2',name:'数经2402',members:30},
  {id:'class3',name:'数经2403',members:28},
];
function accuracyFixture(){
  const response=assessmentResult();
  response.course_accuracy=[
    {course_id:'one',title:'课程一',question_count:3,answered_learners:3,first_try_correct:3,first_try_total:6,first_try_accuracy:50,latest_correct:3,latest_total:4,latest_accuracy:75},
    {course_id:'two',title:'课程二',question_count:2,answered_learners:0,first_try_correct:0,first_try_total:0,first_try_accuracy:null,latest_correct:2,latest_total:2,latest_accuracy:80},
    {course_id:'three',title:'课程三',question_count:4,answered_learners:2,first_try_correct:0,first_try_total:0,first_try_accuracy:null,latest_correct:4,latest_total:4,latest_accuracy:90},
  ];
  return response;
}
function compareAccuracyFixture(){
  const response=assessmentResult();
  response.course_accuracy=[
    {course_id:'one',title:'课程一',question_count:5,answered_learners:4,first_try_correct:3,first_try_total:5,first_try_accuracy:60.5,latest_correct:4,latest_total:5,latest_accuracy:80},
    {course_id:'two',title:'课程二',question_count:2,answered_learners:1,first_try_correct:1,first_try_total:2,first_try_accuracy:40,latest_correct:2,latest_total:2,latest_accuracy:85},
    {course_id:'other',title:'孤立课程',question_count:1,answered_learners:1,first_try_correct:1,first_try_total:1,first_try_accuracy:100,latest_correct:1,latest_total:1,latest_accuracy:100},
  ];
  return response;
}
const hitTarget=index=>({dataset:{point:String(index)},closest(selector){return selector==='.tg-curve-hit'?this:null;}});
// Chromium 不触发 onfocusin/onfocusout 属性处理器，聚焦浮窗由 addEventListener 注册；测试按真实事件分发。
const dispatchFocusEvent=(stage,type,event)=>{for(const listener of stage.listeners(type))listener(event);};
const hitDots=stage=>(stage.innerHTML.match(/class="tg-curve-dot[^"]*"/g)||[]).length;
const curveLines=stage=>(stage.innerHTML.match(/class="tg-curve-line"/g)||[]).length;
const seriesDots=(stage,series)=>(stage.innerHTML.match(new RegExp('class="tg-curve-dot[^"]*" data-series="'+series+'"','g'))||[]).length;
// The vm DOM stub stores innerHTML as a string, so child nodes do not exist automatically.
// Copy the rendered curve card into its own node so the delegated control sync can operate on it.
function syncCard(h){
  const markup=h.node('analytics-assessment-body').innerHTML;
  const card=(markup.match(/<section class="panel tg-curve-card" id="analytics-course-curve"[\s\S]*?<\/section>/)||[])[0]||'';
  if(card)h.node('analytics-course-curve').innerHTML=card;
  return card;
}

test('self-test accuracy chart uses 1:1 stage geometry and plots only answered courses, never null as zero',async()=>{
  const h=harness();await mount(h,assessmentMain());await loadAssessment(h,accuracyFixture());
  const card=syncCard(h);
  assert.match(card,/class="panel tg-curve-card" id="analytics-course-curve"/);
  assert.match(card,/教学网页配套习题正确率/);
  assert.match(card,/题次加权/);
  assert.match(card,/class="tg-metric-switch" role="group" aria-label="正确率口径"/);
  assert.match(card,/class="tg-metric-btn is-active" data-accuracy-mode="first" aria-pressed="true"/);
  assert.match(card,/class="tg-metric-btn" data-accuracy-mode="latest" aria-pressed="false"/);
  assert.match(card,/id="analytics-course-stage"/);
  const stage=h.node('analytics-course-stage');
  assert.match(stage.innerHTML,/viewBox="0 0 720 270"/);
  assert.match(stage.innerHTML,/width="720" height="270"/);
  assert.doesNotMatch(stage.innerHTML,/preserveAspectRatio/);
  assert.equal(stage.innerHTML.includes('preserveAspectRatio="none"'),false,'stretching the SVG is forbidden');
  assert.equal(hitDots(stage),1,'only 课程一 has a first-try accuracy; null rows must not become points');
  assert.equal(curveLines(stage),0);
  assert.doesNotMatch(stage.innerHTML,/class="tg-curve-area/);
  assert.doesNotMatch(stage.innerHTML,/class="tg-curve-dot[^>]*cy="224\.0"/,'a missing value must never be drawn at 0%');
  assert.match(stage.innerHTML,/class="tg-curve-dot" data-series="primary" data-point="0" cx="46\.0" cy="122\.0" r="4\.5"/);
  assert.equal((stage.innerHTML.match(/class="tg-curve-hit"/g)||[]).length,3);
  assert.match(stage.innerHTML,/aria-label="查看《课程一》各班级正确率"/);
  assert.match(stage.innerHTML,/x="46\.0" y="256" text-anchor="start">课程一<\/text>/, 'first course label opens toward the plot interior');
  assert.match(stage.innerHTML,/x="369\.0" y="256" text-anchor="middle">课程二<\/text>/);
  assert.match(stage.innerHTML,/x="692\.0" y="256" text-anchor="end">课程三<\/text>/, 'last course label closes toward the plot interior');
  assert.match(h.node('analytics-assessment-body').innerHTML,/参与率 75%/,'existing assessment content stays intact beside the chart');
  h.view.leave();

  const emptyH=harness();await mount(emptyH,assessmentMain());
  const none=accuracyFixture();none.course_accuracy.forEach(row=>{row.first_try_accuracy=null;row.latest_accuracy=null;});
  await loadAssessment(emptyH,none);
  const noneStage=emptyH.node('analytics-course-stage');
  assert.match(noneStage.innerHTML,/<svg class="tg-chart-svg"/);
  assert.match(noneStage.innerHTML,/100%/);
  assert.equal(hitDots(noneStage),0);
  assert.equal(curveLines(noneStage),0);
  assert.equal(emptyH.node('analytics-course-empty').hidden,false);
  assert.match(syncCard(emptyH),/id="analytics-course-empty"[^>]*>已接入自测，暂无作答记录</);
  emptyH.view.leave();
});

test('long course axis labels keep first/last anchors inside the plot and shrink to the narrow-screen cap',async()=>{
  const h=harness();await mount(h,assessmentMain());
  const fixture=accuracyFixture();
  fixture.course_accuracy=[fixture.course_accuracy[0],fixture.course_accuracy[1]];
  fixture.course_accuracy[0].title='面板数据与政策评估：从固定效应到双重差分';
  fixture.course_accuracy[1].title='双重差分与合成控制';
  await loadAssessment(h,fixture);
  const stage=h.node('analytics-course-stage');
  assert.match(stage.innerHTML,/x="46\.0" y="256" text-anchor="start">面板数据与政策评估：从固定…<\/text>/,'desktop first label is capped at 14 characters and starts at the left plot edge');
  assert.match(stage.innerHTML,/x="692\.0" y="256" text-anchor="end">双重差分与合成控制<\/text>/,'desktop last label ends at the right plot edge');
  const desktopLabels=[...stage.innerHTML.matchAll(/<text class="tg-axis-text" x="[^"]+" y="256" text-anchor="(?:start|middle|end)">([^<]+)<\/text>/g)].map(match=>match[1]);
  assert.equal(desktopLabels.length,2);
  assert.ok(desktopLabels.every(label=>Array.from(label).length<=14));

  resizeStage(h,'analytics-course-stage',350,224);
  assert.match(stage.innerHTML,/x="36\.0" y="210" text-anchor="start">面板数据与政策…<\/text>/,'narrow first label is capped at 8 characters inside the stage');
  assert.match(stage.innerHTML,/x="334\.0" y="210" text-anchor="end">双重差分与合成…<\/text>/,'narrow last label ends at the right plot edge');
  const narrowLabels=[...stage.innerHTML.matchAll(/<text class="tg-axis-text" x="[^"]+" y="210" text-anchor="(?:start|middle|end)">([^<]+)<\/text>/g)].map(match=>match[1]);
  assert.equal(narrowLabels.length,2);
  assert.ok(narrowLabels.every(label=>Array.from(label).length<=8));

  resizeStage(h,'analytics-course-stage',320,224);
  assert.match(stage.innerHTML,/x="304\.0" y="210" text-anchor="end">双重差分与合…<\/text>/,'narrow labels shrink further when slots get tighter');
  h.view.leave();
});

test('switching accuracy mode redraws only the chart region and the open tooltip follows the latest values',async()=>{
  const h=harness();await mount(h,assessmentMain());await loadAssessment(h,accuracyFixture());
  syncCard(h);
  const body=h.node('analytics-assessment-body'),points=h.node('analytics-assessment-points'),questions=h.node('analytics-assessment-questions');
  const stage=h.node('analytics-course-stage');
  assert.equal(stage.listeners('focusin').length,1,'focus opens the tooltip through a real focusin listener, not the Chromium-ignored onfocusin property');
  assert.equal(stage.onfocusin,undefined);
  dispatchFocusEvent(stage,'focusin',{target:hitTarget(0)});
  const tip=h.node('analytics-course-tip');
  assert.ok(tip.classList.contains('is-visible'));
  assert.match(tip.innerHTML,/首次作答正确率/);
  assert.match(tip.innerHTML,/50%/);
  const writes=body.innerHTMLWrites,pointWrites=points.innerHTMLWrites,questionWrites=questions.innerHTMLWrites;
  clickAssessment(h,{accuracyMode:'latest'});
  assert.equal(stage.listeners('focusin').length,1,'re-binding the stage must not stack focus listeners');
  assert.equal(stage.listeners('focusout').length,1);
  assert.equal(body.innerHTMLWrites,writes,'mode switch must not rebuild the assessment body');
  assert.equal(points.innerHTMLWrites,pointWrites);
  assert.equal(questions.innerHTMLWrites,questionWrites);
  const card=h.node('analytics-course-curve').innerHTML;
  assert.match(card,/class="tg-metric-btn" data-accuracy-mode="first" aria-pressed="false"/);
  assert.match(card,/class="tg-metric-btn is-active" data-accuracy-mode="latest" aria-pressed="true"/);
  assert.equal(hitDots(stage),3);
  assert.equal(curveLines(stage),1);
  assert.match(stage.innerHTML,/class="tg-curve-line" d="M [^"]*C [^"]*" [^>]*stroke="#287A61"/);
  assert.match(stage.innerHTML,/class="tg-curve-dot" data-series="primary" data-point="1" cx="369\.0" cy="60\.8"/);
  assert.ok(tip.classList.contains('is-visible'),'an open tooltip stays visible across a local redraw');
  assert.match(tip.innerHTML,/订正后最新正确率/);
  assert.match(tip.innerHTML,/75%/);
  assert.match(tip.innerHTML,/3 人作答 · 3 题/);
  assert.doesNotMatch(tip.innerHTML,/50%/);
  h.view.leave();
});

test('a single self-test course draws an enlarged node per series and no fabricated line',async()=>{
  const h=harness({classrooms:[CLASSROOMS[0],CLASSROOMS[1]]});
  await mount(h,assessmentMain());
  const single=accuracyFixture();single.course_accuracy=[single.course_accuracy[0]];
  await loadAssessment(h,single);
  const stage=h.node('analytics-course-stage');
  assert.equal(hitDots(stage),1);
  assert.match(stage.innerHTML,/class="tg-curve-dot tg-curve-single-dot"[^>]*cx="369\.0"[^>]*r="6\.5"/);
  assert.equal(curveLines(stage),0);
  assert.equal((stage.innerHTML.match(/class="tg-curve-hit"/g)||[]).length,1);
  assert.match(stage.innerHTML,/x="369\.0" y="256" text-anchor="middle">课程一<\/text>/,'a single course label stays centered');
  clickAssessment(h,{compareClass:'class2'});
  assert.equal(h.calls.length,3);
  const compare=assessmentResult();compare.course_accuracy=[
    {course_id:'one',title:'课程一',question_count:4,answered_learners:2,first_try_correct:1,first_try_total:2,first_try_accuracy:50,latest_correct:2,latest_total:2,latest_accuracy:100},
  ];
  h.calls.at(-1).resolve(compare);await settle();
  assert.equal(hitDots(stage),2);
  assert.equal(curveLines(stage),0);
  assert.match(stage.innerHTML,/class="tg-curve-dot tg-curve-single-dot" data-series="class2" data-point="0" cx="369\.0"[^>]*r="6\.5"/);
  h.view.leave();
});

test('comparing another class lazily fetches its assessments, overlays matched courses with its own colour, caches, and isolates failures',async()=>{
  const h=harness({classrooms:CLASSROOMS});await mount(h,assessmentMain());await loadAssessment(h,accuracyFixture());
  const base=h.calls.length,body=h.node('analytics-assessment-body'),bodyWrites=body.innerHTMLWrites;
  const card=syncCard(h);
  assert.match(card,/class="tg-class-pill" data-compare-class="class2" aria-pressed="false" title="对比 数经2402"/);
  assert.match(card,/style="--tg-c:#3374B5"/);
  assert.match(card,/class="tg-class-pill" data-compare-class="class3" aria-pressed="false" title="对比 数经2403"/);
  assert.match(card,/style="--tg-c:#D9822B"/);
  assert.doesNotMatch(card,/data-compare-class="class1"/,'the current class is not offered as a comparison toggle');
  assert.equal(h.calls.length,base,'comparison data must not be fetched before a class is selected');
  const stage=h.node('analytics-course-stage');

  clickAssessment(h,{compareClass:'class2'});
  assert.equal(h.calls.length,base+1);
  assert.ok(h.calls.at(-1).path.endsWith('/classrooms/class2/learning-analytics/assessments'),'comparison uses the same assessments endpoint for the other class');
  assert.equal(body.innerHTMLWrites,bodyWrites,'comparison waits via the legend and never rebuilds the page');
  assert.match(h.node('analytics-course-legend').innerHTML,/数经2402<small>（读取中…）<\/small>/);
  assert.match(h.node('analytics-course-curve').innerHTML,/data-compare-class="class2" aria-pressed="true"/);
  h.calls.at(-1).resolve(compareAccuracyFixture());await settle();
  assert.equal(body.innerHTMLWrites,bodyWrites);
  assert.equal(hitDots(stage),3,'one primary point plus two matched comparison points; the unmatched orphan course is dropped');
  assert.equal(seriesDots(stage,'primary'),1);
  assert.equal(seriesDots(stage,'class2'),2);
  assert.match(stage.innerHTML,/class="tg-curve-dot" data-series="class2" data-point="0" cx="46\.0" cy="100\.6"/);
  assert.match(stage.innerHTML,/class="tg-curve-dot" data-series="class2" data-point="1" cx="369\.0" cy="142\.4"/);
  assert.doesNotMatch(stage.innerHTML,/data-series="class2"[^>]*cx="692\.0"/);
  assert.equal(curveLines(stage),1);
  assert.match(stage.innerHTML,/class="tg-curve-line" d="M [^"]*C [^"]*" [^>]*stroke="#3374B5"/);
  assert.match(stage.innerHTML,/data-series="primary"[^>]*style="fill:#287A61"/);
  const legend=h.node('analytics-course-legend').innerHTML;
  assert.match(legend,/background:#3374B5/);
  assert.match(legend,/数经2402/);
  assert.match(h.node('analytics-course-note').textContent,/悬停、聚焦或点击节点/);

  clickAssessment(h,{compareClass:'class3'});
  assert.equal(h.calls.length,base+2);
  assert.ok(h.calls.at(-1).path.endsWith('/classrooms/class3/learning-analytics/assessments'));
  assert.match(h.node('analytics-course-legend').innerHTML,/数经2403<small>（读取中…）<\/small>/);
  assert.match(h.node('analytics-course-note').textContent,/正在读取对比班级数据：数经2403/);
  h.calls.at(-1).reject(new Error('网络中断'));await settle();
  assert.equal(body.innerHTMLWrites,bodyWrites);
  assert.match(h.node('analytics-course-note').textContent,/数经2403 的对比数据暂时无法读取，已保留当前班级曲线/);
  assert.match(h.node('analytics-course-legend').innerHTML,/数经2403<small>（读取失败）<\/small>/);
  assert.equal(seriesDots(stage,'class3'),0,'a failed class is never invented');
  assert.equal(seriesDots(stage,'class2'),2,'the successful comparison and primary curve stay intact');
  assert.equal(seriesDots(stage,'primary'),1);
  assert.match(stage.innerHTML,/stroke="#3374B5"/);
  assert.equal(body.innerHTMLWrites,bodyWrites);
  assert.match(body.innerHTML,/参与率 75%/);

  clickAssessment(h,{compareClass:'class2'});
  assert.equal(h.calls.length,base+2,'toggling a class off is local');
  assert.equal(seriesDots(stage,'primary'),1);
  assert.doesNotMatch(stage.innerHTML,/data-series="class2"/);
  clickAssessment(h,{compareClass:'class2'});
  assert.equal(h.calls.length,base+2,'a cached comparison result is reused');
  assert.equal(seriesDots(stage,'class2'),2);
  assert.match(stage.innerHTML,/stroke="#3374B5"/);
  assert.equal(body.innerHTMLWrites,bodyWrites);
  h.view.leave();
});

test('curve tooltips cover hover, focus, click-pin, Esc, blank clicks and null answers with class name, accuracy, learner count and question count',async()=>{
  const h=harness();await mount(h,assessmentMain());await loadAssessment(h,accuracyFixture());
  const stage=h.node('analytics-course-stage'),tip=h.node('analytics-course-tip'),cross=h.node('analytics-course-crosshair');
  assert.equal(tip.classList.contains('is-visible'),false);
  assert.equal(stage.listeners('focusin').length,1);
  assert.equal(stage.listeners('focusout').length,1);
  dispatchFocusEvent(stage,'focusin',{target:hitTarget(0)});
  assert.ok(tip.classList.contains('is-visible'));
  assert.ok(cross.classList.contains('is-visible'));
  assert.equal(cross.style.opacity,'1');
  assert.match(cross.getAttribute('x1'),/^46(\.0)?$/);
  assert.match(tip.innerHTML,/《课程一》/);
  assert.match(tip.innerHTML,/数经2401/);
  assert.match(tip.innerHTML,/50%/);
  assert.match(tip.innerHTML,/3 人作答 · 3 题/);
  assert.match(tip.innerHTML,/tg-tip-title/);
  assert.match(tip.innerHTML,/tg-tip-rows/);
  assert.match(tip.style.left,/^\d+px$/);
  assert.match(tip.style.top,/^\d+px$/);
  stage.onkeydown({key:'Escape',preventDefault(){}});
  assert.equal(tip.classList.contains('is-visible'),false);
  assert.equal(cross.classList.contains('is-visible'),false);
  assert.equal(cross.style.opacity,'0');

  stage.onclick({target:hitTarget(0)});
  assert.ok(tip.classList.contains('is-visible'));
  stage.onmouseleave();
  assert.ok(tip.classList.contains('is-visible'),'a pinned point survives the pointer leaving the stage');
  assert.match(tip.innerHTML,/50%/);
  stage.onclick({target:{closest:()=>null}});
  assert.equal(tip.classList.contains('is-visible'),false,'clicking blank chart space closes the pinned tooltip');

  stage.onclick({target:hitTarget(1)});
  assert.ok(tip.classList.contains('is-visible'));
  assert.match(tip.innerHTML,/《课程二》/);
  assert.match(tip.innerHTML,/数经2401/);
  assert.match(tip.innerHTML,/暂无作答/);
  assert.match(tip.innerHTML,/0 人作答 · 2 题/);
  assert.doesNotMatch(tip.innerHTML,/0%/,'an unanswered course is not reported as a zero score');
  stage.onclick({target:hitTarget(1)});
  assert.equal(tip.classList.contains('is-visible'),false,'clicking the pinned point again closes it');
  stage.onclick({target:hitTarget(2)});
  stage.onkeydown({target:hitTarget(2),key:'Escape',preventDefault(){}});
  assert.equal(tip.classList.contains('is-visible'),false);
  stage.onkeydown({target:hitTarget(0),key:'Enter',preventDefault(){}});
  assert.ok(tip.classList.contains('is-visible'),'Enter activates a focused hotspot');
  stage.onkeydown({target:hitTarget(0),key:'Escape',preventDefault(){}});
  h.view.leave();
});

test('legacy or empty course_accuracy renders no curve card while every other assessment block remains',async()=>{
  const h=harness();await mount(h,assessmentMain());await loadAssessment(h,assessmentResult());
  assert.equal(h.node('analytics-course-curve').innerHTML,'');
  assert.equal(h.node('analytics-course-stage').innerHTML,'');
  assert.equal(h.observers().some(observer=>!observer.disconnected&&observer.targets.includes(h.node('analytics-course-stage'))),false,'no chart observer is kept for a legacy payload');
  assert.match(assessmentHtml(h),/参与率 75%/);
  assert.match(assessmentHtml(h),/薄弱知识点/);
  h.view.leave();

  const emptyH=harness();await mount(emptyH,assessmentMain());
  const empty=accuracyFixture();empty.course_accuracy=[];
  await loadAssessment(emptyH,empty);
  assert.equal(emptyH.node('analytics-course-curve').innerHTML,'');
  assert.match(assessmentHtml(emptyH),/参与率 75%/);
  emptyH.view.leave();
});

test('the 7-day first-record chart keeps its evidence semantics and uses the glass tooltip with focus, click and Esc states',async()=>{
  const response=result();
  response.items[0].first_record_at='2026-09-26T08:00:00Z';
  const h=harness();await mount(h,response);
  const stage=h.node('analytics-trend-stage'),tip=h.node('analytics-trend-tip');
  const trendMarkup=h.node('analytics-chart-first-record').innerHTML;
  assert.match(trendMarkup,/class="record-plot tg-chart-stage tg-chart-stage--trend" id="analytics-trend-stage"/);
  assert.match(trendMarkup,/viewBox="0 0 720 270"/);
  assert.match(trendMarkup,/width="720" height="270"/);
  assert.doesNotMatch(trendMarkup,/<title|<preserveAspectRatio/);
  assert.equal(hitDots({innerHTML:trendMarkup}),7);
  assert.equal((trendMarkup.match(/class="tg-curve-hit"/g)||[]).length,7);
  assert.match(h.node('analytics-trend-note').textContent,/合计 1 人 · 每人只计一次/);
  assert.equal(stage.listeners('focusin').length,1,'trend chart focus also uses addEventListener');
  dispatchFocusEvent(stage,'focusin',{target:hitTarget(6)});
  assert.ok(tip.classList.contains('is-visible'));
  assert.match(tip.innerHTML,/tg-tip-title/);
  assert.match(tip.innerHTML,/9\/26 · 首次阅读记录/);
  assert.match(tip.innerHTML,/首次记录学生/);
  assert.match(tip.innerHTML,/1 人/);
  assert.match(tip.innerHTML,/每人只计一次/);
  assert.match(h.node('analytics-trend-crosshair').getAttribute('x1'),/^69[78](\.0)?$/);
  stage.onkeydown({key:'Escape',preventDefault(){}});
  assert.equal(tip.classList.contains('is-visible'),false);
  stage.onclick({target:hitTarget(6)});
  stage.onmouseleave();
  assert.ok(tip.classList.contains('is-visible'),'pinned trend point stays open');
  stage.onclick({target:{closest:()=>null}});
  assert.equal(tip.classList.contains('is-visible'),false);
  h.view.leave();
});

test('both chart stages redraw 1:1 on container resize and every ResizeObserver is released on re-render and leave',async()=>{
  const response=assessmentMain();
  response.items[0].first_record_at='2026-09-26T08:00:00Z';
  const h=harness();await mount(h,response);
  const trendObserver=h.observers().find(observer=>observer.targets.includes(h.node('analytics-trend-stage')));
  assert.ok(trendObserver);
  assert.match(h.node('analytics-chart-first-record').innerHTML,/viewBox="0 0 720 270"/);
  resizeStage(h,'analytics-trend-stage',360,220);
  const trendStage=h.node('analytics-trend-stage');
  assert.match(trendStage.innerHTML,/viewBox="0 0 360 220"/);
  assert.match(trendStage.innerHTML,/width="360" height="220"/);
  assert.equal(hitDots(trendStage),7);
  assert.match(trendStage.innerHTML,/aria-label="近 7 日首次阅读记录人数曲线"/);

  await loadAssessment(h,accuracyFixture());
  const stage=h.node('analytics-course-stage');
  assert.match(stage.innerHTML,/viewBox="0 0 720 270"/);
  const accuracyObserver=h.observers().find(observer=>!observer.disconnected&&observer.targets.includes(stage));
  assert.ok(accuracyObserver);
  resizeStage(h,'analytics-course-stage',480,240);
  assert.match(stage.innerHTML,/viewBox="0 0 480 240"/);
  assert.match(stage.innerHTML,/width="480" height="240"/);
  assert.equal(hitDots(stage),1,'the same data is redrawn at the new size');

  clickAssessment(h,{},'analytics-assess-reset');
  assert.equal(accuracyObserver.disconnected,true,'re-rendering the assessment must disconnect the old observer');
  const nextObserver=h.observers().find(observer=>!observer.disconnected&&observer.targets.includes(stage));
  assert.ok(nextObserver&&nextObserver!==accuracyObserver);
  assert.match(stage.innerHTML,/viewBox="0 0 480 240"/);

  h.view.leave();
  assert.equal(nextObserver.disconnected,true,'leaving the page disconnects the accuracy observer');
  assert.equal(trendObserver.disconnected,true,'leaving the page disconnects the trend observer');
});

test('hidden stages wait for ResizeObserver before drawing and missing observers never throw',async()=>{
  const h=harness();await mount(h,assessmentMain());
  const stage=h.node('analytics-course-stage');
  stage.clientWidth=0;stage.clientHeight=0;
  clickTab(h,'assessment');
  h.calls.at(-1).resolve(accuracyFixture());await settle();
  assert.equal(stage.innerHTML,'','a zero-width hidden stage is not drawn with a fake size');
  const observer=h.observers().find(item=>!item.disconnected&&item.targets.includes(stage));
  assert.ok(observer,'the observer is still registered while the stage is hidden');
  stage.clientWidth=720;stage.clientHeight=270;
  for(const item of [...h.observers()])if(!item.disconnected&&item.targets.includes(stage))item.callback([{target:stage}]);
  flushPaintFrames();
  assert.match(stage.innerHTML,/viewBox="0 0 720 270"/);
  assert.equal(hitDots(stage),1);
  h.view.leave();

  const saved=globalThis.ResizeObserver;
  try{
    globalThis.ResizeObserver=undefined;
    const h2=harness();
    const withTrend=assessmentMain();withTrend.items[0].first_record_at='2026-09-26T08:00:00Z';
    await assert.doesNotReject(async()=>{await mount(h2,withTrend);await loadAssessment(h2,accuracyFixture());});
    assert.match(h2.node('analytics-chart-first-record').innerHTML,/viewBox="0 0 720 270"/);
    assert.match(h2.node('analytics-course-stage').innerHTML,/viewBox="0 0 720 270"/);
    h2.view.leave();
  }finally{globalThis.ResizeObserver=saved;}
});

test('experiment tab lazily loads 8-chapter progress and quality analytics, supports filtering and detail inspection',async()=>{
  const mainResp=result();
  mainResp.capabilities={reading:true,assessments:false,experiments:true};
  const expFixture={
    summary:{members:2,total_experiments:2,participants:1,participation_rate:50,submitted_learners:1,
      completed_all_learners:0,avg_progress:75,avg_quality_score:88,
      quality_distribution:{excellent:1,good:0,needs_work:0,not_started:1},total_runs:6,total_submissions:1},
    chapters:[
      {course_id:'c4',course_title:'第4章 · 高维回归',chapter_no:4,chapter_label:'第4章',experiment_id:'ch4-city-housing-shap',
        experiment_title:'城市房价预测模型与 SHAP 预测归因分析',members:2,started_count:1,submitted_count:1,
        participation_rate:50,submission_rate:50,avg_progress:100,avg_quality_score:92,
        quality_distribution:{excellent:1,good:0,needs_work:0,not_started:1},total_runs:4,total_submissions:1,
        checkpoints_summary:[{id:'ch4-cp1',label:'构建34城市样本',passed_learners:1,pass_rate:100}]},
      {course_id:'c8',course_title:'第8章 · 经济网络',chapter_no:8,chapter_label:'第8章',experiment_id:'ch8-systemic-risk-network',
        experiment_title:'经济网络分析与系统性风险节点探测',members:2,started_count:1,submitted_count:0,
        participation_rate:50,submission_rate:0,avg_progress:50,avg_quality_score:84,
        quality_distribution:{excellent:0,good:1,needs_work:0,not_started:1},total_runs:2,total_submissions:0,
        checkpoints_summary:[]},
    ],
    items:[
      {member_id:'m1',display_name:'张同学',student_number:'202401',started_experiments:2,submitted_experiments:1,total_experiments:2,
        overall_progress:75,avg_quality_score:88,quality_tier:'excellent',total_runs:6,run_success_rate:100,last_activity_at:'2026-12-23T09:00:00Z',
        experiments:[
          {course_id:'c4',course_title:'第4章',chapter_no:4,chapter_label:'第4章',experiment_title:'城市房价',status:'submitted',progress_percent:100,completed_cells:4,required_cells:4,quality_score:92,quality_tier:'excellent',run_count:4,success_run_count:4},
          {course_id:'c8',course_title:'第8章',chapter_no:8,chapter_label:'第8章',experiment_title:'系统性风险',status:'in_progress',progress_percent:50,completed_cells:2,required_cells:4,quality_score:84,quality_tier:'good',run_count:2,success_run_count:2},
        ]},
      {member_id:'m2',display_name:'李同学',student_number:'202402',started_experiments:0,submitted_experiments:0,total_experiments:2,
        overall_progress:0,avg_quality_score:null,quality_tier:'not_started',total_runs:0,run_success_rate:null,last_activity_at:'',
        experiments:[
          {course_id:'c4',course_title:'第4章',chapter_no:4,chapter_label:'第4章',experiment_title:'城市房价',status:'not_started',progress_percent:0,completed_cells:0,required_cells:4,quality_score:null,quality_tier:'not_started',run_count:0,success_run_count:0},
          {course_id:'c8',course_title:'第8章',chapter_no:8,chapter_label:'第8章',experiment_title:'系统性风险',status:'not_started',progress_percent:0,completed_cells:0,required_cells:4,quality_score:null,quality_tier:'not_started',run_count:0,success_run_count:0},
        ]},
    ],
    checked_at:'2026-12-23T09:10:00Z',
  };
  assert.equal(experimentTierLabel('excellent'),'优秀');
  assert.equal(experimentStatusLabel('submitted'),'已提交');
  assert.deepEqual(experimentStudents(expFixture,{filter:'submitted'}).map(e=>e.member.member_id),['m1']);
  assert.deepEqual(experimentStudents(expFixture,{filter:'not_started'}).map(e=>e.member.member_id),['m2']);
  assert.equal(studentExperimentDetailModal({
    member:{member_id:'m1',display_name:'<script>x</script>',student_number:'01'},
    course:{id:'c4',title:'第4章'},experiment:{chapter_label:'第4章',title:'城市房价'},
    status:'submitted',progress_percent:100,completed_cells:4,required_cells:4,quality_score:92,quality_tier:'excellent',
    student_note:'<b>结论</b>',checkpoints:[{id:'cp1',label:'校验1',passed:true,detail:'ok'}],
    cells:[{cell_type:'code',title:'步骤1',execution_count:1,status:'ok',source:'print("<img src=x>")',stdout:'hi',stderr:'',plots_count:1}],
    submissions:[],
  }).includes('<script>'),false,'detail modal must escape all user content');

  const h=harness();await mount(h,mainResp);
  assert.equal(h.calls.length,1);
  clickTab(h,'experiment');
  assert.equal(h.calls.length,2);
  assert.match(h.calls[1].path,/\/learning-analytics\/experiments$/);
  h.calls[1].resolve(expFixture);await settle();
  const bodyHtml=h.node('analytics-experiment-body').innerHTML;
  assert.match(bodyHtml,/平均实验质量分/);
  assert.match(bodyHtml,/88 分/);
  assert.match(h.node('analytics-exp-chapters').innerHTML,/城市房价预测模型/);
  assert.match(h.node('analytics-exp-students').innerHTML,/张同学/);
  assert.match(h.node('analytics-exp-students').innerHTML,/data-exp-inspect="m1"/);
  h.view.leave();
});
