import assert from 'node:assert/strict';
import {readFileSync,writeFileSync} from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';
import path from 'node:path';

const source=readFileSync(new URL('../../web/lesson-python.js',import.meta.url),'utf8').replaceAll('export function','function');
const apiContext=vm.createContext({WeakMap});
vm.runInContext(source+';globalThis.api={renderPythonNotebook,pythonNotebookWorker};',apiContext);

test('notebook escapes content, labels shared state and disables unsupported languages',()=>{
  const html=apiContext.api.renderPythonNotebook({title:'<script>alert(1)</script>',code:'</textarea><img src=x onerror=alert(1)>',session:'chapter-source'},'" onclick="bad');
  assert(!html.includes('<script>'));
  assert(!html.includes('<img src=x'));
  assert(html.includes('&lt;/textarea&gt;'));
  assert(html.includes('data-notebook-session="chapter-source"'));
  assert(html.includes('本章原文代码共用内核'));
  assert(!source.includes('</script'));
  assert(apiContext.api.renderPythonNotebook({language:'javascript',code:'alert(1)'}).includes('data-notebook-run disabled'));
});

test('loader handles URL, Request and string inputs; streams progress and limits execution network',async()=>{
  const messages=[],requests=[];
  let stdout,stderr,globalsSeen,userCalls=0;
  const runtime={
    toPy:value=>value,
    setStdout:options=>stdout=options.batched,
    setStderr:options=>stderr=options.batched,
    loadPackage:async()=>{},loadPackagesFromImports:async()=>{},
    runPythonAsync:async(code,options)=>{
      if(code.startsWith('import os'))return;
      if(code.includes('def _lab_prepare_figures'))return;
      if(code.includes('_lab_collect_figures'))return {toJs:()=>['iVBORw0KGgo='],destroy(){}};
      userCalls++;
      globalsSeen??=options.globals;assert.equal(options.globals,globalsSeen);
      if(code==='error')throw new Error('intentional python failure');
      if(code==='large'){stdout('x'.repeat(70000));stdout('overflow');return;}
      stdout('hello 42');stderr('warning');return 42;
    }
  };
  const prefix='https://cdn.jsdelivr.net/pyodide/v0.27.7/full/';
  const self={
    location: new URL('https://platform.test'), __JINKE_PYODIDE_URL: prefix,
    fetch:async(url,options)=>{requests.push({url,options});return new Response('fixture',{headers:{'content-length':'7'}});},
    postMessage:value=>messages.push(value),
    importScripts:()=>{self.loadPyodide=async()=>{
      for(const input of [new URL(prefix+'python_stdlib.zip'),new Request(prefix+'pyodide.asm.wasm'),prefix+'pyodide-lock.json',prefix+'openblas-0.3.26.zip']){
        const response=await self.fetch(input);assert.equal(await response.text(),'fixture');
      }
      await assert.rejects(()=>self.fetch(prefix+'arbitrary.zip'));
      await assert.rejects(()=>self.fetch(prefix+'openblas-unknown.zip'));
      return runtime;
    };}
  };
  const workerContext=vm.createContext({self,URL,Request,Response,ReadableStream,AbortController,setTimeout,clearTimeout});
  vm.runInContext('('+apiContext.api.pythonNotebookWorker.toString()+')()',workerContext);
  await self.onmessage({data:{type:'run',runId:1,code:'print(42)',packages:[]}});
  assert.deepEqual(requests.map(request=>request.url),['python_stdlib.zip','pyodide.asm.wasm','pyodide-lock.json','openblas-0.3.26.zip'].map(name=>prefix+name));
  assert(requests.every(request=>request.options.credentials==='omit'&&request.options.redirect==='error'));
  assert(messages.some(message=>message.type==='status'&&message.text.includes('python_stdlib.zip')));
  assert(messages.some(message=>message.type==='output'&&message.text==='hello 42\n'));
  assert(messages.some(message=>message.type==='output'&&message.stream==='stderr'));
  assert(messages.some(message=>message.type==='plot'));
  assert(messages.some(message=>message.type==='done'&&message.ok));
  await assert.rejects(()=>self.fetch('https://api.example.com/data'));
  await assert.rejects(()=>self.fetch(new URL(prefix+'numpy.whl')));
  await assert.rejects(()=>self.fetch(prefix+'openblas-0.3.26.zip'));
  assert.throws(()=>self.importScripts(prefix+'pyodide.js'));
  assert.equal(requests.length,4);
  messages.length=0;
  await self.onmessage({data:{type:'run',runId:2,code:'error',packages:[]}});
  assert(messages.some(message=>message.type==='done'&&!message.ok));
  assert(messages.some(message=>message.text?.includes('intentional python failure')));
  messages.length=0;
  await self.onmessage({data:{type:'run',runId:3,code:'large',packages:[]}});
  assert(messages.filter(message=>message.type==='output').reduce((count,message)=>count+message.text.length,0)<64200);
  messages.length=0;
  await self.onmessage({data:{type:'run',runId:4,code:'print(42)',packages:['https://untrusted.com/wheel.whl']}});
  assert(messages.some(message=>message.type==='done'&&!message.ok));
  assert.equal(userCalls,3);
});

class Element {
  constructor(value=''){this.value=value;this.textContent='';this.disabled=false;this.handlers=new Map();this.attrs={};this.children=[];this.style={};const classes=new Set();this.classList={add:c=>classes.add(c),remove:c=>classes.delete(c),contains:c=>classes.has(c),toggle:(c,on)=>on?classes.add(c):classes.delete(c)};}
  addEventListener(name,fn){this.handlers.set(name,fn);}
  removeEventListener(name,fn){if(this.handlers.get(name)===fn)this.handlers.delete(name);}
  setAttribute(name,value){this.attrs[name]=value;}
  replaceChildren(){this.children=[];}
  append(child){this.children.push(child);}
  click(){if(!this.disabled)this.handlers.get('click')?.({});}
}
function makeBox(session,code){
  const box=new Element();box.dataset={notebookSession:session,notebookLanguage:'python',notebookPackages:'[]'};box.fields={};
  for(const name of ['code','run','stop','reset','output','plots','kernel'])box.fields[name]=new Element(name==='code'?code:'');
  box.querySelector=selector=>box.fields[selector.match(/notebook-(\w+)/)[1]];
  return box;
}

test('shared cells reuse kernel, route results, stop and timeout together; demos stay independent',()=>{
  const cells=[makeBox('chapter-source','x=42'),makeBox('chapter-source','print(x)'),makeBox('','print(3)')];
  const root={querySelectorAll:()=>cells},workers=[];
  class Worker {
    constructor(){this.posts=[];this.terminated=false;workers.push(this);}
    postMessage(data){this.posts.push(data);}
    terminate(){this.terminated=true;}
    emit(data){this.onmessage({data});}
  }
  let timerId=0;const timers=new Map(),window=new Element();window.Worker=Worker;
  const context=vm.createContext({
    WeakMap,Map,Symbol,Worker,window,Blob:class{},URL:{createObjectURL:()=> 'blob:mock',revokeObjectURL(){}},document:{createElement:()=>new Element()},
    setTimeout:(fn,delay)=>{timers.set(++timerId,{fn,delay});return timerId;},clearTimeout:id=>timers.delete(id)
  });
  vm.runInContext(source+';globalThis.mount=mountPythonNotebooks;',context);
  const cleanup=context.mount(root);
  assert.equal(workers.length,0);
  cells[0].fields.run.click();assert.equal(workers.length,1);assert(cells[1].fields.run.disabled);assert(!cells[2].fields.run.disabled);
  workers[0].emit({type:'output',runId:1,text:'cell0',stream:'stderr'});
  assert(!cells[0].fields.output.classList.contains('error'), 'stderr warning is not an execution failure');
  workers[0].emit({type:'done',runId:1,ok:true});
  assert.equal(cells[0].fields.output.textContent,'cell0');assert(!cells[1].fields.run.disabled);
  cells[1].fields.run.click();assert.equal(workers.length,1);assert.equal(workers[0].posts[1].code,'print(x)');
  workers[0].emit({type:'output',runId:1,text:'stale'});assert.equal(cells[1].fields.output.textContent,'');
  workers[0].emit({type:'output',runId:2,text:'42'});assert.equal(cells[1].fields.output.textContent,'42');assert.equal(cells[0].fields.output.textContent,'cell0');
  cells[2].fields.run.click();assert.equal(workers.length,2);
  cells[1].fields.stop.click();assert(workers[0].terminated);assert(!workers[1].terminated);assert(!cells[0].fields.run.disabled);assert(cells[0].fields.kernel.textContent.includes('共享变量已清空'));
  cells[0].fields.run.click();assert.equal(workers.length,3);
  cells[1].fields.code.value='changed';cells[1].fields.reset.click();assert(workers[2].terminated);assert.equal(cells[1].fields.code.value,'print(x)');assert(cells[0].fields.kernel.textContent.includes('变量已清空'));
  cells[0].fields.run.click();workers[3].emit({type:'started',runId:4});
  const runTimer=[...timers.values()].find(timer=>timer.delay===30000);assert(runTimer);runTimer.fn();assert(workers[3].terminated);assert(!cells[1].fields.run.disabled);
  cleanup();assert(workers.every(worker=>worker.terminated));assert.equal(timers.size,0);assert.equal(cells[0].fields.run.handlers.size,0);
});

// Optional integration check against unmodified official Pyodide artifacts.
// Point PYODIDE_TEST_DIR at a cached v0.27.7/full directory containing
// pyodide.js, pyodide.asm.js, pyodide.asm.wasm, python_stdlib.zip and lock JSON.
// Default tests stay offline and do not download runtime packages.
test('real Pyodide executes code and preserves variables without collector scope errors',{
  skip:!process.env.PYODIDE_TEST_DIR,
  timeout:30000
},async()=>{
  const requests=[],messages=[];
  const context=vm.createContext({
    console,URL,Response,Request,Headers,structuredClone,ReadableStream,AbortController,AbortSignal,
    MessageChannel,EventTarget,TextDecoder,TextEncoder,atob,btoa,Blob,setTimeout,clearTimeout,setInterval,clearInterval,
    performance,crypto:globalThis.crypto,location:new URL('https://cdn.jsdelivr.net/pyodide/v0.27.7/full/'),navigator:{userAgent:'Chrome'}
  });
  context.self=context;
  context.fetch=async input=>{
    const filename=new URL(typeof input==='string'?input:input.href||input.url).pathname.split('/').at(-1);
    requests.push(filename);
    return new Response(readFileSync(path.join(process.env.PYODIDE_TEST_DIR,filename)),{headers:{'content-type':filename.endsWith('.wasm')?'application/wasm':'application/octet-stream'}});
  };
  context.importScripts=(...urls)=>{
    for(const url of urls){
      const filename=new URL(url).pathname.split('/').at(-1);
      vm.runInContext(readFileSync(path.join(process.env.PYODIDE_TEST_DIR,filename),'utf8'),context,{filename:url});
    }
  };
  context.postMessage=message=>messages.push(message);
  vm.runInContext('('+apiContext.api.pythonNotebookWorker.toString()+')()',context);
  await context.onmessage({data:{type:'run',runId:1,code:'x = 6 * 7\nprint("REAL_PYTHON", x)',packages:[]}});
  await context.onmessage({data:{type:'run',runId:2,code:'print("SHARED", x + 1)',packages:[]}});
  assert(messages.some(message=>message.type==='output'&&message.text==='REAL_PYTHON 42\n'));
  assert(messages.some(message=>message.type==='output'&&message.text==='SHARED 43\n'));
  const completed=messages.filter(message=>message.type==='done');
  assert.equal(completed.length,2);
  assert(completed.every(message=>message.ok),messages.filter(message=>message.type==='output').map(message=>message.text).join('\n'));
  assert(requests.includes('python_stdlib.zip'));
  assert(!requests.includes('undefined'));
  if(process.env.PYODIDE_TEST_PACKAGES==='1'){
    const font={base64:readFileSync(new URL('../../web/fonts/JinkeCJK-Regular.otf',import.meta.url)).toString('base64')};
    await context.onmessage({data:{type:'run',runId:3,packages:[],font,code:'import pandas as pd\nimport matplotlib.pyplot as plt\nplt.rcParams["font.sans-serif"] = ["SimHei"]\ndf = pd.DataFrame({"y": [1, 2, 3]})\nplt.plot(df.y)\nplt.title("需求预测：实际值与预测值 β γ R₀")\nplt.xlabel("周次")\nplt.ylabel("销售量")\nplt.show()\nprint("PANDAS", df.y.mean())'}});
    assert(messages.some(message=>message.type==='output'&&message.text==='PANDAS 2.0\n'));
    assert(messages.some(message=>message.type==='plot'&&message.png.startsWith('iVBORw0KGgo')));
    assert(messages.some(message=>message.type==='done'&&message.runId===3&&message.ok));
    assert(!messages.some(message=>message.type==='output'&&/Glyph .*missing from/.test(message.text)),'bundled font must cover Chinese labels');
    if(process.env.PYODIDE_TEST_SAVE_PLOT)writeFileSync(process.env.PYODIDE_TEST_SAVE_PLOT,Buffer.from(messages.find(message=>message.type==='plot').png,'base64'));
    await context.onmessage({data:{type:'run',runId:4,packages:[],code:'fig, ax = plt.subplots()\nax.plot([1, 2, 3], [3, 1, 4])\nfig.savefig("/tmp/saved.png")\nplt.close(fig)'}});
    assert.equal(messages.filter(m=>m.type==='plot'&&m.runId===4).length,1,'saved then closed plot is captured once');
    assert(messages.some(m=>m.type==='done'&&m.runId===4&&m.ok));
    await context.onmessage({data:{type:'run',runId:5,packages:[],code:'plt.plot([1, 3, 2])\nraise ValueError("after plotting")'}});
    assert.equal(messages.filter(m=>m.type==='plot'&&m.runId===5).length,1,'plots survive subsequent code errors');
    assert(messages.some(m=>m.type==='done'&&m.runId===5&&!m.ok));
    await context.onmessage({data:{type:'run',runId:6,packages:[],code:'print("clean next run")'}});
    assert.equal(messages.filter(m=>m.type==='plot'&&m.runId===6).length,0,'old plots do not leak into another cell');
    await context.onmessage({data:{type:'run',runId:7,packages:[],code:'for n in range(6):\n    fig, ax = plt.subplots()\n    ax.plot([0,n])\n    plt.close(fig)'}});
    assert.equal(messages.filter(m=>m.type==='plot'&&m.runId===7).length,4,'capture stays bounded');
    await context.onmessage({data:{type:'run',runId:8,packages:[],code:'from sklearn.linear_model import LinearRegression\nmodel = LinearRegression().fit([[1], [2], [3]], [2, 4, 6])\nprint("SKLEARN", float(model.predict([[4]])[0]))'}});
    assert(messages.some(m=>m.type==='done'&&m.runId===8&&m.ok),messages.filter(m=>m.runId===8&&m.type==='output').map(m=>m.text).join(''));
    const prediction=messages.find(m=>m.type==='output'&&m.runId===8&&m.text.startsWith('SKLEARN '));
    assert(prediction && Math.abs(Number(prediction.text.slice('SKLEARN '.length))-8)<1e-10);
    assert(requests.includes('openblas-0.3.26.zip'));
  }
});
