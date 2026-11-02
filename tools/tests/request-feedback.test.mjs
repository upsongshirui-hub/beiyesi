import test from 'node:test';
import assert from 'node:assert/strict';
import {createSharedReads,renderTaskProgress,requestLabel,setButtonPending} from '../../web/request-feedback.js';
const esc=value=>String(value??'').replace(/[&<>"']/g,char=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));

test('concurrent reads share one request, while a later read fetches fresh data',async()=>{
  const read=createSharedReads();let calls=0,finish;
  const operation=()=>{calls++;return new Promise(resolve=>{finish=resolve;});};
  const a=read('/sources',operation),b=read('/sources',operation);
  assert.equal(a,b);await Promise.resolve();assert.equal(calls,1);
  finish({revision:1});assert.deepEqual(await b,{revision:1});
  assert.deepEqual(await read('/sources',async()=>{calls++;return {revision:2};}),{revision:2});
  assert.equal(calls,2);
});

test('failed shared reads release their slot so manual retry makes a new request',async()=>{
  const read=createSharedReads();
  await assert.rejects(read('status',async()=>{throw new Error('offline');}),/offline/);
  assert.equal(await read('status',async()=>true),true);
});

test('progress uses only the server stage counts and stays indeterminate when counts are absent',()=>{
  const queued=renderTaskProgress(null,esc,'正在排队');
  assert.match(queued,/正在排队/);assert.match(queued,/<progress[^>]*><\/progress>/);assert.doesNotMatch(queued,/(?:value=|0 \/ 1|100%)/);
  const known=renderTaskProgress({stage:'合成配音',done:2,total:5,message:'完成第二段'},esc);
  assert.match(known,/本步骤 2 \/ 5/);assert.match(known,/max="5" value="2"/);assert.match(known,/完成第二段/);
  const next=renderTaskProgress({stage:'渲染画面',done:0,total:10},esc);
  assert.match(next,/本步骤 0 \/ 10/);assert.doesNotMatch(next,/2 \/ 5/);
  assert.doesNotMatch(renderTaskProgress({stage:'未知',done:-1,total:0},esc),/value=/);
  assert.doesNotMatch(renderTaskProgress({stage:'<img src=x>',message:'<script>'},esc),/<img|<script/);
});

test('buttons show busy state and restore their prior state on completion or error',()=>{
  const attrs=new Map(),button={innerHTML:'保存',disabled:false,setAttribute:(key,value)=>attrs.set(key,value),removeAttribute:key=>attrs.delete(key)};
  const finish=setButtonPending(button,'正在保存',esc);
  assert.equal(button.disabled,true);assert.equal(attrs.get('aria-busy'),'true');assert.match(button.innerHTML,/wait-spinner/);
  finish();assert.equal(button.disabled,false);assert.equal(button.innerHTML,'保存');assert.equal(attrs.has('aria-busy'),false);
  button.disabled=true;setButtonPending(button,'处理',esc)();assert.equal(button.disabled,true);
});

test('request labels explain the teacher action using product language',()=>{
  assert.match(requestLabel('/teaching-video-jobs','POST'),/视频需求/);
  assert.match(requestLabel('/resource-revisions/course','POST'),/保存课件/);
  assert.match(requestLabel('/narration-jobs/id','GET'),/最新任务进度/);
});
