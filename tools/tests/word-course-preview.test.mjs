import test from 'node:test';
import assert from 'node:assert/strict';
import {hasWordCoursePreview,renderWordCoursePreview,mountWordCoursePreview} from '../../web/word-course-preview.js';
import {mountWordCoursePreview as mountStudentWordCoursePreview} from '../../web/student-word-course-preview.js';
import {readFileSync} from 'node:fs';

const url=`/api/v1/word-course-assets/${'a'.repeat(43)}/site/index.html`;
const preview={wordSite:{url,sectionAnchors:{section:'generated-section'}},chapterTitle:'完整课件',blocks:[],resources:[]};

test('Word preview accepts only the platform scoped asset capability',()=>{
  assert(hasWordCoursePreview(preview));
  for(const value of ['https://untrusted.example/lesson.html','//untrusted.example/lesson.html','javascript:alert(1)','/api/v1/source-documents/id/secret.html',url+'?other=true',url.replace('a'.repeat(43),'short')]){
    assert(!hasWordCoursePreview({wordSite:{url:value}}),value);
    assert(!renderWordCoursePreview({wordSite:{url:value}}).includes('<iframe'));
  }
});

test('Word courses preserve the complete runnable webpage in an opaque sandbox',()=>{
  const html=renderWordCoursePreview({...preview,blocks:[{block_id:'section',block_type:'heading',content:'模型生成的小节'}, {block_type:'code',content:'print(42)'}]});
  assert(html.includes(`src="${url}"`));
  assert(html.includes('sandbox="allow-scripts allow-downloads"'));
  assert(!html.includes('allow-same-origin'));
  assert(!html.includes('print(42)'));
  assert(!html.includes('data-word-extras'));
});

test('Optional section video and narration remain available without replacing the webpage',()=>{
  const html=renderWordCoursePreview({...preview,blocks:[{block_id:'section',block_type:'heading',content:'<script>标题</script>'},{block_type:'video',content:{media_digest:'b'.repeat(64)}}],narrations:[{section_block_id:'another',section_title:'另一节讲解',scenes:[{id:'scene',title:'示例',sentences:[]}]}]});
  assert(html.includes('data-word-extras'));
  assert(html.includes('2 个小节'));
  assert(html.includes('&lt;script&gt;标题&lt;/script&gt;'));
  assert(html.includes('另一节讲解'));
  assert(html.includes(`src="${url}"`));
  assert(!html.includes('<script>标题'));
});

test('A section video stays attached to its chosen section after internal subheadings',()=>{
  const html=renderWordCoursePreview({...preview,blocks:[{block_id:'section',block_type:'heading',content:'8.1.1 选择的小节'},{block_id:'detail',block_type:'heading',content:'内部讲解标题'},{block_type:'video',content:{section_block_id:'section',media_digest:'b'.repeat(64)}}],narrations:[{section_block_id:'section',section_title:'8.1.1 选择的小节',scenes:[{id:'scene',title:'示例',sentences:[]}]}]});
  assert(html.includes('1 个小节'));
  assert(html.includes('8.1.1 选择的小节'));
  assert(!html.includes('内部讲解标题'));
});

test('A confirmed slide-and-audio explanation has a floating player without requiring an MP4',()=>{
  const html=renderWordCoursePreview({...preview,narrations:[{section_block_id:'section',section_title:'8.1.2 风险讲解',scenes:[{id:'scene',title:'风险',sentences:[{audio_hash:'c'.repeat(64),caption:'风险的区别',duration_ms:1000}]}]}]});
  assert.match(html,/data-word-explanation-dialog/);
  assert.match(html,/role="dialog" aria-modal="true"/);
  assert.match(html,/aria-label="关闭小节讲解"/);
  assert.match(html,/data-word-open-explanation/);
  assert.doesNotMatch(html,/<video/);
  const draft=renderWordCoursePreview({...preview,narrations:[{status:'draft',section_block_id:'section',scenes:[{id:'draft'}]}]});
  assert.doesNotMatch(draft,/data-word-explanation-dialog/);
});

function previewHarness(t,extra={}){
  const previous={window:globalThis.window,document:globalThis.document};
  const listeners=()=>({events:new Map(),addEventListener(type,callback){if(!this.events.has(type))this.events.set(type,new Set());this.events.get(type).add(callback);},removeEventListener(type,callback){this.events.get(type)?.delete(callback);},emit(type,event={}){for(const callback of this.events.get(type)||[])callback(event);}});
  const doc={...listeners(),activeElement:null};
  const win={...listeners()};globalThis.window=win;globalThis.document=doc;
  const element=(properties={})=>({ ...listeners(),hidden:false,inert:false,isConnected:true,innerHTML:'',closest:()=>null,getClientRects:()=>[{}],focus(){doc.activeElement=this;},...properties });
  const messages=[];
  const frame=element({contentWindow:{postMessage:(data,origin)=>messages.push({data,origin})}});
  const classes=new Set();const wrapper=element({classList:{add:value=>classes.add(value),remove:value=>classes.delete(value),contains:value=>classes.has(value)}});
  const video=element({paused:0,pause(){this.paused++;}});
  const content=()=>element({querySelector:()=>null,querySelectorAll(selector){return selector==='video'&&this.innerHTML.includes('<video')?[video]:[];}});
  const host=content(),modalContent=content(),overlay=element({hidden:true}),title=element(),close=element(),select=element({value:'0'}),locate=element(),open=element(),details=element({open:false});
  const modal=element({querySelectorAll:()=>[close,video],contains:node=>[close,video,modal].includes(node)});
  const nodes={'[data-word-course-frame]':frame,'[data-word-course-preview]':wrapper,'[data-word-section]':select,'[data-word-extra-content]':host,'[data-word-explanation]':overlay,'[data-word-explanation-dialog]':modal,'[data-word-explanation-title]':title,'[data-word-explanation-content]':modalContent,'[data-word-explanation-close]':close,'[data-word-locate]':locate,'[data-word-open-explanation]':open,'[data-word-extras]':details};
  const state={...preview,sourceDocumentId:'source-one',blocks:[{block_id:'section',block_type:'heading',content:'8.1.2 风险'},{block_id:'video',block_type:'video',content:{section_block_id:'section',media_digest:'b'.repeat(64)}}],...extra};
  doc.activeElement=frame;
  const cleanup=mountWordCoursePreview({querySelector:selector=>nodes[selector]||null},state);
  t.after(()=>{cleanup();globalThis.window=previous.window;globalThis.document=previous.document;});
  const receive=(data,other={})=>win.emit('message',{source:frame.contentWindow,origin:'null',data:{source:'jinke-word-course',...data},...other});
  return {state,win,doc,frame,wrapper,video,host,modalContent,overlay,title,close,select,open,modal,messages,receive,cleanup};
}

test('Only section anchor and title reach the opaque generated page, including load/ready retries',t=>{
  const h=previewHarness(t,{narrationAudioBase:'/api/private/audio/',mediaQuery:'?version=secret'});
  assert.deepEqual(h.messages[0],{data:{type:'jinke-word-course-explanations',sections:[{anchor:'generated-section',title:'8.1.2 风险'}]},origin:'*'});
  assert.deepEqual(h.messages[1],{data:{type:'jinke-word-course-reading-sections',sections:['generated-section']},origin:'*'});
  assert.doesNotMatch(JSON.stringify(h.messages),/private|secret|media|source-one|bbbbbbbb/);
  h.receive({type:'ready'});h.frame.emit('load');
  assert.equal(h.messages.filter(message=>message.data.type==='jinke-word-course-explanations').length,3);
  assert.equal(h.messages.filter(message=>message.data.type==='jinke-word-course-reading-sections').length,3);
  h.cleanup.jump('section');assert.deepEqual(h.messages.at(-1).data,{type:'jinke-word-course-jump',anchor:'generated-section'});
});

test('Forged origins, other windows and unknown sections cannot open an explanation',t=>{
  const h=previewHarness(t);
  h.receive({type:'explain',anchor:'generated-section'},{origin:'https://untrusted.example'});
  h.receive({type:'explain',anchor:'generated-section'},{source:{}});
  h.receive({type:'explain',anchor:'unknown'});
  h.receive({type:'explain',anchor:{toString:()=> 'generated-section'}});
  assert.equal(h.overlay.hidden,true);
  h.receive({type:'explain',anchor:'generated-section'});
  assert.equal(h.overlay.hidden,false);assert.equal(h.frame.inert,true);
  assert(h.wrapper.classList.contains('is-word-explaining'));
  assert.equal(h.title.textContent,'8.1.2 风险');
  assert.match(h.modalContent.innerHTML,/source-documents\/source-one\/media\/b{64}/);
  assert.equal(h.doc.activeElement,h.close);
});

test('Escape stops playback, removes blur and restores focus to the section lightbulb',t=>{
  const h=previewHarness(t);h.receive({type:'explain',anchor:'generated-section'});
  const event={key:'Escape',preventDefault(){this.prevented=true;},stopPropagation(){this.stopped=true;}};
  h.doc.emit('keydown',event);
  assert(event.prevented&&event.stopped);assert.equal(h.overlay.hidden,true);
  assert.equal(h.frame.inert,false);assert(!h.wrapper.classList.contains('is-word-explaining'));
  assert(h.video.paused>0);assert.equal(h.modalContent.innerHTML,'');assert.equal(h.doc.activeElement,h.frame);
  assert.deepEqual(h.messages.at(-1).data,{type:'jinke-word-course-explanation-closed',anchor:'generated-section'});
});

test('Explanation keeps keyboard focus inside; close button and backdrop dismiss it',t=>{
  const h=previewHarness(t);h.receive({type:'explain',anchor:'generated-section'});
  const back={key:'Tab',shiftKey:true,preventDefault(){this.prevented=true;}};h.doc.emit('keydown',back);
  assert(back.prevented);assert.equal(h.doc.activeElement,h.video);
  const next={key:'Tab',preventDefault(){this.prevented=true;}};h.doc.emit('keydown',next);
  assert(next.prevented);assert.equal(h.doc.activeElement,h.close);
  h.close.emit('click');assert.equal(h.overlay.hidden,true);
  h.receive({type:'explain',anchor:'generated-section'});
  h.overlay.emit('click',{target:h.modal});assert.equal(h.overlay.hidden,false);
  h.overlay.emit('click',{target:h.overlay});assert.equal(h.overlay.hidden,true);
});

test('Cleanup stops media, clears listeners and leaves no active overlay on the next course',t=>{
  const h=previewHarness(t);h.receive({type:'explain',anchor:'generated-section'});h.cleanup();
  assert.equal(h.overlay.hidden,true);assert.equal(h.frame.inert,false);assert(h.video.paused>0);
  assert.equal(h.win.events.get('message').size,0);assert.equal(h.doc.events.get('keydown').size,0);
  assert.equal(h.close.events.get('click').size,0);assert.equal(h.frame.events.get('load').size,0);
});

for(const field of ['block','content'])test(`Student video playback replaces a saved teacher ${field} URL with the published media route`,t=>{
  const digest='b'.repeat(64),teacherUrl=`/api/v1/source-documents/source-one/media/${digest}`;
  const block={block_id:'video',block_type:'video',content:{section_block_id:'section',media_digest:digest}};
  if(field==='block')block.url=teacherUrl;else block.content.url=teacherUrl;
  const h=previewHarness(t,{published:true,mediaBase:'/api/v1/courses/course-one/media/',mediaQuery:'?scene=banji%3Aone&version=pub-version',blocks:[{block_id:'section',block_type:'heading',content:'8.1.2 风险'},block]});
  h.receive({type:'explain',anchor:'generated-section'});
  assert.match(h.modalContent.innerHTML,new RegExp(`/api/v1/courses/course-one/media/${digest}\\?scene=banji%3Aone&amp;version=pub-version`));
  assert.doesNotMatch(h.modalContent.innerHTML,/source-documents/);
});

test('An explicit external video remains available when it also carries a platform digest',t=>{
  const h=previewHarness(t,{published:true,mediaBase:'/api/v1/courses/course-one/media/',mediaQuery:'?scene=gongkai&version=pub-version',blocks:[{block_id:'section',block_type:'heading',content:'8.1.2 风险'},{block_id:'video',block_type:'video',content:{section_block_id:'section',media_digest:'b'.repeat(64),url:'https://cdn.example/lecture.mp4'}}]});
  h.receive({type:'explain',anchor:'generated-section'});
  assert.match(h.modalContent.innerHTML,/src="https:\/\/cdn\.example\/lecture\.mp4"/);
});

test('Explanation appearance takes one second and blurs the complete webpage with reduced-motion support',()=>{
  const css=readFileSync(new URL('../../web/word-course-preview.css',import.meta.url),'utf8');
  assert.match(css,/word-explanation-appear 1s/);assert.match(css,/word-explanation-shade 1s/);
  assert.match(css,/is-word-explaining>iframe/);assert.match(css,/filter:blur\(6px\)/);
  assert.match(css,/prefers-reduced-motion:reduce/);
});

test('Videos placed after an unanchored subheading or before the first heading bind to their enclosing anchored section',t=>{
  const h=previewHarness(t,{
    wordSite:{url,sectionAnchors:{section_a:'sec-a',section_b:'sec-b'}},
    blocks:[
      {block_id:'video_top',block_type:'video',content:{media_digest:'1'.repeat(64),caption:'开篇视频'}},
      {block_id:'section_a',block_type:'heading',heading_level:2,content:'一 序贯违约'},
      {block_id:'sub_a',block_type:'heading',heading_level:4,content:'一个 6 银行网络'},
      {block_id:'video_sub',block_type:'video',content:{media_digest:'2'.repeat(64),caption:'节内视频'}},
      {block_id:'section_b',block_type:'heading',heading_level:2,content:'二 实体经济'},
    ],
  });
  const sent=h.messages.find(item=>item.data.type==='jinke-word-course-explanations');
  assert.deepEqual(sent.data.sections,[{anchor:'sec-a',title:'一 序贯违约'}]);
  h.receive({type:'explain',anchor:'sec-a'});
  assert.match(h.modalContent.innerHTML,/开篇视频/);
  assert.match(h.modalContent.innerHTML,/节内视频/);
});

test('Both preview runtimes resolve sidebar explanation badges when headings carry separate IDs inside a section wrapper',()=>{
  for(const file of ['../../web/word-preview-runtime.js','../../web/student-word-preview-runtime.js']){
    const runtime=readFileSync(new URL(file,import.meta.url),'utf8');
    assert.match(runtime,/explanationHeadings/,`${file} should track heading elements for sidebar matching`);
    assert.match(runtime,/headingFor\(document\.getElementById\(rawAnchor\)\)/,`${file} should match section-wrapper nav links to inner heading lightbulbs`);
    assert.match(runtime,/#sidebar a\[href\]/,`${file} should cover #sidebar links`);
  }
});

test('Student preview bridges knowledge graph state/actions and hides only student inner topbar',t=>{
  const teacherRuntime=readFileSync(new URL('../../web/word-preview-runtime.js',import.meta.url),'utf8');
  const studentRuntime=readFileSync(new URL('../../web/student-word-preview-runtime.js',import.meta.url),'utf8');
  assert.doesNotMatch(teacherRuntime,/data-jinke-student-topbar-hidden/);
  assert.match(studentRuntime,/data-jinke-student-topbar-hidden="1".*--top: 0px !important/s);
  assert.match(studentRuntime,/jinke-word-course-open-graph/);
  assert.match(studentRuntime,/jinke-word-course-query-graph/);

  const previous={window:globalThis.window,document:globalThis.document};
  const listeners=()=>({events:new Map(),addEventListener(type,callback){if(!this.events.has(type))this.events.set(type,new Set());this.events.get(type).add(callback);},removeEventListener(type,callback){this.events.get(type)?.delete(callback);},emit(type,event={}){for(const callback of this.events.get(type)||[])callback(event);}});
  const doc={...listeners(),activeElement:null};
  const win={...listeners()};globalThis.window=win;globalThis.document=doc;
  const messages=[],graphStates=[];
  const frame={...listeners(),inert:false,contentWindow:{postMessage:(data,origin)=>messages.push({data,origin})}};
  const cleanup=mountStudentWordCoursePreview({querySelector:selector=>selector==='[data-word-course-frame]'?frame:null},{...preview,published:true,onKnowledgeGraph:detail=>graphStates.push(detail)});
  t.after(()=>{cleanup();globalThis.window=previous.window;globalThis.document=previous.document;});
  assert(messages.some(item=>item.data.type==='jinke-word-course-query-graph'));
  win.emit('message',{source:frame.contentWindow,origin:'null',data:{source:'jinke-word-course',type:'knowledge-graph',available:true}});
  win.emit('message',{source:frame.contentWindow,origin:'https://untrusted.example',data:{source:'jinke-word-course',type:'knowledge-graph',available:false}});
  assert.deepEqual(graphStates,[{available:true}]);
  cleanup.openKnowledgeGraph();
  assert.deepEqual(messages.at(-1),{data:{type:'jinke-word-course-open-graph'},origin:'*'});
});

test('Both runtimes inject layout-adapted Open Lab buttons for chapters 1-8 and bridge open-experiment-lab safely',t=>{
  for(const file of ['../../web/word-preview-runtime.js','../../web/student-word-preview-runtime.js']){
    const runtime=readFileSync(new URL(file,import.meta.url),'utf8');
    assert.match(runtime,/data-jinke-open-lab/,`${file} must inject data-jinke-open-lab button`);
    assert.match(runtime,/jinke-lab-head-editorial/,`${file} must adapt ch1/2/3/4/6/7 editorial section-head`);
    assert.match(runtime,/jinke-lab-head-dark/,`${file} must adapt ch5 dark v2-head`);
    assert.match(runtime,/jinke-lab-head-ch8/,`${file} must adapt ch8 sec-head`);
    assert.match(runtime,/'lab',\s*'slab',\s*'mlab'/,`${file} must detect #lab, #slab and #mlab`);
    assert.match(runtime,/readerSkip[\s\S]*\[data-jinke-open-lab\]/,`${file} must exclude Open Lab button from TTS reading`);
  }
  const events=[];
  const h=previewHarness(t,{onOpenExperimentLab:detail=>events.push(detail)});
  h.receive({type:'open-experiment-lab',anchor:'lab'},{origin:'https://evil.example'});
  h.receive({type:'open-experiment-lab',anchor:'mlab'});
  assert.deepEqual(events,[{anchor:'mlab'}]);
});
