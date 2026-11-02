import test from 'node:test';
import assert from 'node:assert/strict';
import {READ_TIMEOUT_MS,withReadTimeout} from '../../web/request-timeout.js';

function clock(t){
  let now=0,nextId=0;
  const pending=new Map();
  t.mock.method(globalThis,'setTimeout',(callback,delay)=>{
    const id=++nextId;pending.set(id,{callback,at:now+delay});return id;
  });
  t.mock.method(globalThis,'clearTimeout',id=>pending.delete(id));
  return {
    get pending(){return pending.size;},
    advance(ms){
      now+=ms;
      for(const [id,timer] of pending){if(timer.at<=now){pending.delete(id);timer.callback();}}
    },
  };
}

test('read deadline aborts a hanging request and releases it after twenty seconds',async t=>{
  const timer=clock(t);let signal,settled=false;
  const request=withReadTimeout(value=>{signal=value;return new Promise(()=>{});});
  request.finally(()=>{settled=true;}).catch(()=>{});
  await Promise.resolve();
  assert.equal(READ_TIMEOUT_MS,20000);assert.equal(signal.aborted,false);
  timer.advance(19999);await Promise.resolve();assert.equal(settled,false);
  timer.advance(1);
  await assert.rejects(request,error=>{
    assert.equal(error.code,'REQUEST_TIMEOUT');assert.match(error.message,/超时/);
    assert.match(error.message,/刷新重试/);assert.match(error.message,/后台已提交的任务不会因此停止/);
    assert.equal(signal.reason,error);return true;
  });
  assert.equal(signal.aborted,true);assert.equal(timer.pending,0);
});

test('successful read returns its result and clears its timer without aborting',async t=>{
  const timer=clock(t);let signal;
  const output=await withReadTimeout(value=>{signal=value;return {status:'running'};});
  assert.deepEqual(output,{status:'running'});assert.equal(timer.pending,0);
  timer.advance(20000);assert.equal(signal.aborted,false);
});

test('read errors and synchronous exceptions preserve the original error and clear timers',async t=>{
  const timer=clock(t),networkError=new Error('connection failed'),parseError=new Error('invalid JSON');
  await assert.rejects(withReadTimeout(()=>Promise.reject(networkError)),error=>error===networkError);
  assert.equal(timer.pending,0);
  await assert.rejects(withReadTimeout(()=>{throw parseError;}),error=>error===parseError);
  assert.equal(timer.pending,0);
});

test('deadline also bounds a stalled response body after fetch has returned',async t=>{
  const timer=clock(t);let bodyStarted=false,signal;
  const response={json:()=>{bodyStarted=true;return new Promise(()=>{});}};
  const request=withReadTimeout(async value=>{signal=value;const received=await Promise.resolve(response);return received.json();});
  await Promise.resolve();await Promise.resolve();assert.equal(bodyStarted,true);
  timer.advance(20000);await assert.rejects(request,{code:'REQUEST_TIMEOUT'});
  assert.equal(signal.aborted,true);assert.equal(timer.pending,0);
});

test('late transport rejection after timeout is handled and a following read can succeed',async t=>{
  const timer=clock(t);let rejectTransport;
  const request=withReadTimeout(()=>new Promise((resolve,reject)=>{rejectTransport=reject;}));
  await Promise.resolve();timer.advance(20000);
  await assert.rejects(request,{code:'REQUEST_TIMEOUT'});
  rejectTransport(new Error('late transport failure'));await Promise.resolve();
  assert.deepEqual(await withReadTimeout(()=>({status:'failed'})),{status:'failed'});
  assert.equal(timer.pending,0);
});
