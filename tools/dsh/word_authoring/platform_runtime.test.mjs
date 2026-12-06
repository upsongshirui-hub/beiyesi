import test from 'node:test';
import assert from 'node:assert/strict';
import {resolve} from 'node:path';
import {wordPython,helperRuntimeEnvironment} from './platform_runtime.mjs';
import {killProcessTree} from './process_tree.mjs';
import {spawn} from 'node:child_process';
import {readFileSync} from 'node:fs';
import {setTimeout as sleep} from 'node:timers/promises';

test('Word helpers use an absolute configured interpreter, no cwd-dependent override',()=>{
  assert.equal(wordPython(resolve('fixture'),{},'linux'),resolve('fixture','.venv/bin/python'));
  const explicit=resolve('custom-python');
  assert.equal(wordPython(resolve('fixture'),{JINKE_WORD_PYTHON:explicit}),explicit);
  assert.throws(()=>wordPython(resolve('fixture'),{JINKE_WORD_PYTHON:'python'}),/absolute/);
});
test('trusted render settings exclude credentials and do not use generated code environment',()=>{
  assert.deepEqual(helperRuntimeEnvironment({JINKE_WORD_RENDERER:'libreoffice',PLAYWRIGHT_BROWSERS_PATH:'/fixture',
    DEEPSEEK_API_KEY:'synthetic',DATABASE_URL:'private',HOME:'/private',JINKE_WORD_PYTHON:'/private-python'}),
    {JINKE_WORD_RENDERER:'libreoffice',PLAYWRIGHT_BROWSERS_PATH:'/fixture'});
});
test('Linux browser cache remains the service cache when helper HOME is isolated',()=>{
  assert.equal(helperRuntimeEnvironment({XDG_CACHE_HOME:'/service/cache'},'linux').PLAYWRIGHT_BROWSERS_PATH.replaceAll('\\','/'),'/service/cache/ms-playwright');
  assert.equal(helperRuntimeEnvironment({PLAYWRIGHT_BROWSERS_PATH:'/fixed'},'linux').PLAYWRIGHT_BROWSERS_PATH,'/fixed');
});
test('termination removes descendants even after their group leader exits',{skip:process.platform!=='linux'},async t=>{
  const code="process.on('SIGTERM',()=>{});console.log('READY:'+process.pid);setInterval(()=>{},1000)";
  const parent=spawn(process.execPath,['-e',`require('node:child_process').spawn(process.execPath,['-e',${JSON.stringify(code)}],{stdio:'inherit'});setInterval(()=>{},1000)`],
    {detached:true,stdio:['ignore','pipe','pipe']});
  t.after(()=>killProcessTree(parent,50));
  const descendant=await new Promise((done,reject)=>{
    const timer=setTimeout(()=>reject(Error('synthetic child startup timed out')),5000);
    parent.stdout.on('data',data=>{const match=String(data).match(/READY:(\d+)/);if(match){clearTimeout(timer);done(Number(match[1]));}});
  });
  await killProcessTree(parent,100);
  const status=`/proc/${descendant}/status`;
  for (let attempt=0;attempt<20;attempt++) {
    try {
      if (/State:\s+Z/.test(readFileSync(status,'utf8'))) return;
    } catch (error) {
      if (error.code==='ENOENT') return;
      throw error;
    }
    await sleep(50);
  }
  assert.fail('descendant still running');
});
