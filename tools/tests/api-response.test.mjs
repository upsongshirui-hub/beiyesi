import test from 'node:test';
import assert from 'node:assert/strict';
import {requestJson} from '../../web/api-response.js';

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
