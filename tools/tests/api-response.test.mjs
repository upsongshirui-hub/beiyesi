import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {createRequire} from 'node:module';
import {requestJson,portalHeaders} from '../../web/api-response.js';

test('fixed portal pages select their own session without changing caller headers',()=>{
  const source=new Headers({'X-Jinke-Portal':'admin','X-CSRF-Token':'csrf','Idempotency-Key':'once','Content-Type':'application/json'});
  for(const [path,portal] of [
    ['/admin/','admin'],['/admin/login','admin'],['/teacher/courses','teacher'],
    ['/student/lesson/1','student'],['/portal-assets/published-lesson.html','student'],
  ]){
    const headers=portalHeaders(source,new URL('https://bayes.example'+path));
    assert.equal(headers.get('X-Jinke-Portal'),portal,path);
    for(const name of ['X-CSRF-Token','Idempotency-Key','Content-Type'])assert.equal(headers.get(name),source.get(name));
  }
  assert.equal(source.get('X-Jinke-Portal'),'admin');
});

test('login role tabs can change independently of their original portal query',()=>{
  assert.equal(portalHeaders({'X-Jinke-Portal':'student'},new URL('https://bayes.example/login?portal=teacher')).get('X-Jinke-Portal'),'student');
  assert.equal(portalHeaders({'X-Jinke-Portal':'teacher'},new URL('https://bayes.example/login')).get('X-Jinke-Portal'),'teacher');
  assert.equal(portalHeaders(undefined,new URL('https://bayes.example/login?portal=teacher')).get('X-Jinke-Portal'),'teacher');
  assert.equal(portalHeaders(undefined,new URL('https://bayes.example/login')).get('X-Jinke-Portal'),'student');
  assert.equal(portalHeaders({'X-Jinke-Portal':'admin'},new URL('https://bayes.example/login')).get('X-Jinke-Portal'),'student');
});

test('JSON transport preserves the selected session, cancellation and request options',async t=>{
  const controller=new AbortController();
  const options={method:'POST',credentials:'same-origin',signal:controller.signal,body:'{}',headers:{'X-Jinke-Portal':'teacher','X-CSRF-Token':'csrf','Idempotency-Key':'once','Content-Type':'application/json'}};
  t.mock.method(globalThis,'fetch',async(url,actual)=>{
    assert.equal(url,'/api/v1/auth/logout');
    for(const name of ['method','credentials','signal','body'])assert.equal(actual[name],options[name]);
    assert.equal(actual.headers.get('X-Jinke-Portal'),'teacher');
    assert.equal(actual.headers.get('X-CSRF-Token'),'csrf');
    assert.equal(actual.headers.get('Idempotency-Key'),'once');
    return Response.json({ok:true});
  });
  assert.deepEqual(await requestJson('/api/v1/auth/logout',options),{ok:true});
  assert.equal(portalHeaders(undefined,null).has('X-Jinke-Portal'),false);
});

test('student transport selects the student session for JSON and streaming requests',async t=>{
  const require=createRequire(new URL('../../student/qianduan/package.json',import.meta.url));
  const ts=require('typescript');
  const source=readFileSync(new URL('../../student/qianduan/yuanma/gongxiang/jiekou/qingqiu.ts',import.meta.url),'utf8');
  const code=ts.transpileModule(source,{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText;
  const module={exports:{}};
  new Function('module','exports',code)(module,module.exports);
  const {apiResponse,setCsrfToken}=module.exports;
  setCsrfToken('student-csrf');
  const controller=new AbortController();
  t.mock.method(globalThis,'fetch',async(url,options)=>{
    assert.equal(url,'/api/v1/ai/speech');
    assert.equal(options.headers.get('X-Jinke-Portal'),'student');
    assert.equal(options.headers.get('X-CSRF-Token'),'student-csrf');
    assert.equal(options.headers.get('Idempotency-Key'),'student-once');
    assert.equal(options.signal,controller.signal);
    assert.equal(options.credentials,'same-origin');
    return new Response('synthetic-audio');
  });
  const response=await apiResponse('/ai/speech',{method:'POST',body:'{}',signal:controller.signal,headers:{'X-Jinke-Portal':'admin','Idempotency-Key':'student-once'}});
  assert.equal(await response.text(),'synthetic-audio');
});

test('server errors retain status and request identity without echoing HTML',async t=>{
  t.mock.method(globalThis,'fetch',async()=>new Response('<html>private exception</html>',{status:500,headers:{'X-Request-ID':'failure-1'}}));
  await assert.rejects(requestJson('/api/v1/classrooms'),error=>error.status===500&&error.code==='SERVICE_ERROR'&&error.requestId==='failure-1'&&/服务/.test(error.message)&&!error.message.includes('private'));
});

test('non-JSON expired sessions retain 401 for the teacher login redirect',async t=>{
  t.mock.method(globalThis,'fetch',async()=>new Response('Unauthorized',{status:401}));
  await assert.rejects(requestJson('/api/v1/auth/me'),{status:401,code:'AUTH_REQUIRED'});
});

test('structured validation errors retain useful details and are not retried',async t=>{
  let calls=0;
  t.mock.method(globalThis,'fetch',async()=>{calls++;return Response.json({code:'VIDEO_SCRIPT_INVALID',message:'脚本未通过审核',details:{errors:['公式符号不一致']}},{status:422});});
  await assert.rejects(requestJson('/api/v1/teaching-video-jobs',{method:'POST'}),error=>error.status===422&&error.details.errors[0]==='公式符号不一致');
  assert.equal(calls,1);
});

test('network errors and cancelled reads stay distinguishable',async t=>{
  t.mock.method(globalThis,'fetch',async()=>{throw new TypeError('Failed to fetch');});
  await assert.rejects(requestJson('/api/v1/auth/me'),{status:0,code:'NETWORK_ERROR'});
  const controller=new AbortController();controller.abort();
  await assert.rejects(requestJson('/api/v1/auth/me',{signal:controller.signal}),{name:'TypeError'});
});

test('valid data passes through and invalid successful responses are identified',async t=>{
  t.mock.method(globalThis,'fetch',async()=>Response.json({items:[]}));
  assert.deepEqual(await requestJson('/api/v1/source-documents'),{items:[]});
  globalThis.fetch=async()=>new Response('not JSON');
  await assert.rejects(requestJson('/api/v1/source-documents'),{status:200,code:'INVALID_RESPONSE'});
});
