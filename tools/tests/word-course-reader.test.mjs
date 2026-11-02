import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {wordReaderSections,mountWordCourseReader} from '../../web/word-course-reader.js';

const preview={wordSite:{sectionAnchors:{a:'sec-a',sub:'sec-a',b:'sec-b'}},blocks:[
  {block_id:'intro',block_type:'paragraph',content:'导入'},
  {block_id:'a',block_type:'heading',content:'小节A'},
  {block_id:'body',block_type:'paragraph',content:'第一段'},
  {block_id:'sub',block_type:'heading',content:'内部标题'},
  {block_id:'b',block_type:'heading',content:'小节B'},
]};

function harness(t){
  const globals=Object.fromEntries(['window','location','Element','HTMLMediaElement'].map(key=>[key,Object.getOwnPropertyDescriptor(globalThis,key)]));
  const listeners=()=>({events:new Map(),addEventListener(type,callback){if(!this.events.has(type))this.events.set(type,new Set());this.events.get(type).add(callback);},removeEventListener(type,callback){this.events.get(type)?.delete(callback);},emit(type,event){for(const callback of this.events.get(type)||[])callback(event);}});
  const outer=[],inner=[],parent={postMessage:(data,origin)=>outer.push({data,origin})};
  const win={...listeners(),parent};
  const frame={...listeners(),contentWindow:{postMessage:(data,origin)=>inner.push({data,origin})}};
  const root={...listeners(),querySelector:selector=>selector==='[data-word-course-frame]'?frame:null};
  class Element{closest(){return null;}}
  class Media extends Element{}
  Object.assign(globalThis,{window:win,location:{origin:'http://platform.local'},Element,HTMLMediaElement:Media});
  const cleanup=mountWordCourseReader(root,preview);
  t.after(()=>{cleanup();for(const [key,value] of Object.entries(globals)){if(value)Object.defineProperty(globalThis,key,value);else delete globalThis[key];}});
  const child=(data,override={})=>win.emit('message',{source:frame.contentWindow,origin:'null',data:{source:'jinke-word-course-reader',...data},...override});
  const command=(data,override={})=>win.emit('message',{source:parent,origin:'http://platform.local',data,...override});
  const measurements={type:'read-blocks',requestId:'manual',blocks:[{id:'lesson-block-1',paragraphs:[{id:'lesson-block-1#word-0',text:'小节A的可朗读自然段。'}]},{id:'lesson-block-4',paragraphs:[{id:'lesson-block-4#word-0',text:'小节B的可朗读自然段。'}]}]};
  return {win,frame,root,outer,inner,parent,Element,Media,child,command,measurements,cleanup};
}

test('reader identifiers map existing published block indices to unique generated section anchors',()=>{
  assert.deepEqual(wordReaderSections(preview),[{anchor:'sec-a',id:'lesson-block-1',index:1},{anchor:'sec-b',id:'lesson-block-4',index:4}]);
});

test('opaque reader setup shares only section identifiers, with load and ready handshakes',t=>{
  const h=harness(t);
  h.frame.emit('load');h.child({type:'ready'});
  assert.equal(h.inner.filter(item=>item.data.command==='configure').length,3);
  assert.deepEqual(h.inner[0],{data:{type:'jinke-word-reader-command',command:'configure',sections:wordReaderSections(preview)},origin:'*'});
  assert.doesNotMatch(JSON.stringify(h.inner),/cookie|audio|media|capability|source_document/);
});

test('natural paragraphs reach the existing student reader protocol without rendering a different lesson',t=>{
  const h=harness(t);h.child(h.measurements);
  assert.deepEqual(h.outer[0],{origin:'http://platform.local',data:{source:'jinke-lesson-reader',type:'read-blocks',requestId:'manual',blocks:[
    {id:'lesson-block-1',index:1,text:'小节A的可朗读自然段。',paragraphs:h.measurements.blocks[0].paragraphs},
    {id:'lesson-block-4',index:4,text:'小节B的可朗读自然段。',paragraphs:h.measurements.blocks[1].paragraphs},
  ]}});
  const published=readFileSync(new URL('../../web/published-lesson.js',import.meta.url),'utf8');
  assert.match(published,/cleanup\.jump=unmount\.jump/);
  assert.match(published,/mountWordCourseReader\(root,wordPreview\)/);
});

test('reader rejects forged window/origin, unknown sections and invalid paragraph identifiers',t=>{
  const h=harness(t);
  h.child(h.measurements,{origin:'http://attacker.local'});h.child(h.measurements,{source:{}});
  h.child({...h.measurements,blocks:[{id:'lesson-block-unknown',paragraphs:[]}]});
  h.child({...h.measurements,blocks:[{id:'lesson-block-1',paragraphs:[{id:'some-other-id',text:'不应接收'}]}]});
  assert.equal(h.outer.length,0);
  h.command({type:'read-request'},{source:{}});h.command({type:'read-request'},{origin:'null'});
  assert.equal(h.inner.length,2);
});

test('existing start, pause, mark and clear commands return to the exact opaque lesson',t=>{
  const h=harness(t);h.child(h.measurements);
  h.command({type:'read-request',requestId:'manual'});
  h.command({type:'read-state',playing:true});
  h.command({type:'read-mark',readerId:'lesson-block-4#word-0'});
  h.command({type:'read-mark',readerId:'unknown'});
  h.command({type:'read-clear'});
  assert.deepEqual(h.inner.slice(2).map(item=>item.data),[
    {type:'jinke-word-reader-command',command:'read-request',requestId:'manual'},
    {type:'jinke-word-reader-command',command:'read-state',playing:true},
    {type:'jinke-word-reader-command',command:'read-mark',readerId:'lesson-block-4#word-0'},
    {type:'jinke-word-reader-command',command:'read-clear'},
  ]);
});

test('paragraph clicks, scroll position and code actions use the existing student controls',t=>{
  const h=harness(t);h.child(h.measurements);h.outer.length=0;
  h.child({type:'read-pick',readerId:'lesson-block-4#word-0'});
  h.child({type:'read-position',readerId:'lesson-block-4#word-0'});
  h.child({type:'read-pick',readerId:'not-measured'});
  h.child({type:'read-activity',reason:'正在运行代码'});
  h.child({type:'lesson-click'});
  assert.deepEqual(h.outer.map(item=>item.data.type),['read-pick','read-position','read-activity','lesson-click']);
});

test('parent-hosted video and confirmed narration pause textbook reading',t=>{
  const h=harness(t);
  h.root.emit('play',{target:new h.Media()});
  h.root.emit('narration:state',{detail:{state:'playing'}});
  h.root.emit('narration:state',{detail:{state:'paused'}});
  assert.equal(h.outer.length,2);
  assert(h.outer.every(item=>item.data.type==='read-activity'));
});

test('reader cleanup removes listeners and clears active marks before switching courses',t=>{
  const h=harness(t);h.cleanup();
  const inner=h.inner.length;h.child(h.measurements);h.command({type:'read-request'});h.frame.emit('load');
  assert.equal(h.inner.length,inner);assert.equal(h.outer.length,0);
  assert.deepEqual(h.inner.slice(-2).map(item=>item.data.command),['read-clear','read-state']);
  for(const events of [h.win.events,h.frame.events,h.root.events])assert([...events.values()].every(set=>set.size===0));
});
