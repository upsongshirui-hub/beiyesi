import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
const source=await readFile(new URL('../../web/learning-analytics.js',import.meta.url),'utf8');
const {createLearningAnalytics,studentReadingDetail,readingProgress,readingDistributionGroups}=await import('data:text/javascript;base64,'+Buffer.from(source).toString('base64'));

const result=(percent=40)=>({
  courses:[{id:'one',title:'课程一',sections:[{id:'s1',title:'小节一'}]},{id:'two',title:'课程二',sections:[{id:'s2',title:'小节二'}]}],
  summary:{members:1,active_learners:1,finished_learners:0,content_completion_rate:percent,completed_sections:2,total_sections:5},
  items:[{member_id:'student',display_name:'宋同学',student_number:'001',completed:2,total:5,percent,updated_at:'2026-09-26T08:00:00Z',current_section:'小节一',current_course:'课程一',courses:[{title:'课程一',completed:2,total:5,percent,sections:[{id:'s1',title:'小节一',completed:true}]}]}],
  sections:[{section_id:'s1',course_title:'课程一',title:'小节一',completed:1,total:1,percent:100}],checked_at:'2026-09-26T08:01:00Z'});
function deferred(){let resolve,reject;const promise=new Promise((yes,no)=>{resolve=yes;reject=no;});return {promise,resolve,reject};}
function harness(){
  const nodes=new Map(),calls=[],timers=new Map(),dialogs=[];let timerId=0,visible=true;
  const content={innerHTML:'',contains:()=>true,querySelectorAll:()=>[],querySelector(selector){if(!nodes.has(selector))nodes.set(selector,{
    innerHTML:'',textContent:'',disabled:false,value:'',dataset:{},contains:()=>true,querySelectorAll:()=>[],querySelector:()=>null,
    classList:{add(){},remove(){},toggle(){}},focus(){},setSelectionRange(){},setAttribute(){},getAttribute(){return null;},
  });return nodes.get(selector);}};
  const view=createLearningAnalytics({content,api(path){const task=deferred();calls.push({path,...task});return task.promise;},
    openDialog:(...args)=>dialogs.push(args),icon:()=>'',pageHead:()=>'',button:()=>'',empty:()=>'',
    schedule(fn){timers.set(++timerId,fn);return timerId;},cancel(id){timers.delete(id);},visible:()=>visible});
  return {view,content,calls,timers,dialogs,node:id=>content.querySelector('#'+id),setVisible:value=>visible=value};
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
  const watched=['analytics-completion','analytics-started','analytics-finished','student-rows','analytics-chart-donut','analytics-chart-bars','analytics-chart-line'];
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
