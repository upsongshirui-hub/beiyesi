// Python cells run on demand in a dedicated, terminable worker. This file can
// also be inlined into a standalone lesson after removing its export keywords.
const notebookEscape=value=>String(value??'').replace(/[&<>"']/g,char=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));
const notebookMounts=new WeakMap();
let notebookEmbeddedFont=null;

// Standalone exports provide the OFL font bytes here before mounting cells.
export function setNotebookFontData(base64){
  if(typeof base64!=='string'||base64.length>12000000||!/^[A-Za-z0-9+/]+={0,2}$/.test(base64))throw new Error('教材内嵌字体数据无效。');
  notebookEmbeddedFont=base64;
}

export function renderPythonNotebook(spec={},id='python'){
  const language=String(spec.language||'python').toLowerCase();
  const supported=language==='python'||language==='py'||language==='python3';
  const code=String(spec.code??spec.source??'print("开始你的 Python 实验")');
  const session=typeof spec.session==='string'?spec.session.slice(0,200):'';
  const packages=Array.isArray(spec.packages)?spec.packages.filter(item=>typeof item==='string').slice(0,16):[];
  const runnable=spec.runnable!==false;
  if(!runnable){
    // 教师把这段代码锁定为"仅展示"：不渲染任何运行入口，也不挂载执行逻辑。
    return `<section class="lesson-resource lesson-notebook lesson-notebook-static" data-notebook="${notebookEscape(id)}" data-python-notebook data-notebook-runnable="false"><div class="lesson-resource-heading"><div><div class="lesson-kicker">PYTHON · 仅展示</div><h3>${notebookEscape(spec.title||'Python 代码')}</h3></div><span class="lesson-demo-badge">${notebookEscape(language.toUpperCase())}</span></div>${spec.description?`<p>${notebookEscape(spec.description).replace(/\n/g,'<br>')}</p>`:''}<pre class="notebook-code notebook-code-static" data-notebook-code-readonly aria-label="${notebookEscape(spec.title||'Python 代码')}代码">${notebookEscape(code)}</pre><small class="notebook-note">教师已把这段代码设为<strong>仅展示</strong>：可以阅读，但不能修改或运行。</small></section>`;
  }
  return `<section class="lesson-resource lesson-notebook" data-notebook="${notebookEscape(id)}" data-python-notebook data-notebook-runnable="true" data-notebook-session="${notebookEscape(session)}" data-notebook-language="${notebookEscape(language)}" data-notebook-packages="${notebookEscape(JSON.stringify(packages))}"><div class="lesson-resource-heading"><div><div class="lesson-kicker">PYTHON LAB</div><h3>${notebookEscape(spec.title||'Python 代码实验')}</h3></div><span class="lesson-demo-badge">${notebookEscape(language.toUpperCase())}</span></div>${spec.description?`<p>${notebookEscape(spec.description).replace(/\n/g,'<br>')}</p>`:''}<div class="notebook-toolbar"><span class="notebook-kernel" data-notebook-kernel role="status">内核：尚未启动</span><button type="button" class="btn small primary" data-notebook-run${supported?'':' disabled'}>▶ 运行</button><button type="button" class="btn small" data-notebook-stop disabled>■ 停止</button><button type="button" class="btn small" data-notebook-reset>${session?'重置本单元与共享内核':'重置代码与内核'}</button></div><textarea class="notebook-code" data-notebook-code spellcheck="false" autocapitalize="off" autocomplete="off" aria-label="${notebookEscape(spec.title||'Python 实验')}代码编辑器">${notebookEscape(code)}</textarea><pre class="notebook-output" data-notebook-output aria-live="polite">${supported?'修改 Python 代码后点击“运行”，或按 Ctrl / ⌘ + Enter。':'当前运行区支持 Python；此代码语言暂不支持执行。'}</pre><div class="notebook-plots" data-notebook-plots aria-label="Python 图表输出"></div><small class="notebook-note">首次运行需联网加载 Python 和计算库。代码在浏览器工作线程内执行，运行期间禁用网络；最长运行 30 秒，可随时停止。${session?'本章原文代码共用内核，请按顺序运行。停止或重置会清空所有原文单元的变量，需从前面重新运行。':'同一实验的变量保留到重置内核。'}</small></section>`;
}

// Deliberately self-contained: a Blob worker makes exported HTML independent of
// a server-side worker route and keeps Python execution off the UI thread.
function pythonNotebookWorker(){
  // 运行时**优先用站内同源**（`tools/vendor_pyodide.py` 把 Pyodide 拉到 web/vendor/pyodide/，
  // 由 /portal-assets 静态挂载）：不依赖外网速度、可离线运行 —— 这才是"保证运行可行"。
  // 运维可用 __JINKE_PYODIDE_URL 覆盖（白名单里 CDN 仍允许，作为兜底）。
  const runtimeUrl=self.__JINKE_PYODIDE_URL
    ||`${self.location.origin}/portal-assets/vendor/pyodide/v0.27.7/full/`;
  const nativeFetch=self.fetch.bind(self);
  const nativeImportScripts=self.importScripts.bind(self);
  const send=self.postMessage.bind(self);
  const allowedPackages=new Set(['numpy','scipy','pandas','matplotlib','networkx','scikit-learn','statsmodels','sympy','seaborn','pillow']);
  const packageAliases={sklearn:'scikit-learn',PIL:'pillow'};
  let loadingAllowed=true;
  let pyodide=null;
  let pythonGlobals=null;
  let fontInstalled=false;
  let pendingFont=null;
  let busy=false;
  let runId=0;
  let outputLength=0;
  let truncated=false;
  const outputLimit=64000;
  const blocked=()=>{throw new Error('实验运行期间不支持网络请求或创建其他工作线程。');};
  // **运行时可换成本地同源**：原先只允许 cdn.jsdelivr.net 一个源，一旦 CDN 慢或被挡，
  // 代码运行就永远起不来（用户反馈"内置代码运行要能够运行"）。现在允许两种来源：
  //   ① 同源（运维把 pyodide 放到站内，例如 /pyodide/v0.27.7/full/）② jsdelivr 默认源。
  // OpenBLAS 是锁文件中的固定版本共享库 zip，SciPy / scikit-learn 依赖它。
  // 只允许这一已知 zip；计算期间仍关闭所有下载。
  const RUNTIME_FILE=/^(pyodide\.js|pyodide\.asm\.js|pyodide\.asm\.wasm|python_stdlib\.zip|pyodide-lock\.json|openblas-0\.3\.26\.zip|[^/]+\.whl)$/;
  const allowedRuntimeUrl=url=>{
    const local=url.origin===self.location.origin;
    const cdn=url.origin==='https://cdn.jsdelivr.net';
    if(!(local||cdn))return false;
    if(!url.pathname.includes('/pyodide/'))return false;
    return RUNTIME_FILE.test(url.pathname.split('/').at(-1)||'');
  };
  self.fetch=async(input,options={})=>{
    // Pyodide passes URL objects here as well as strings and Request objects.
    const source=typeof input==='string'?input:typeof input?.href==='string'?input.href:input?.url;
    if(typeof source!=='string')throw new Error('Python 内核发出了无法识别的下载请求。');
    const url=new URL(source,runtimeUrl);
    if(!loadingAllowed||!allowedRuntimeUrl(url))throw new Error('实验运行期间只允许内核初始化加载固定版本的计算库。');
    const filename=url.pathname.split('/').at(-1);
    const abort=new AbortController();
    // 大包（matplotlib/scikit-learn 等）在慢网络上要几分钟，90 秒会必然失败 —— 放宽到 300 秒，
    // 期间一直有进度提示，教师知道它没卡死。
    const downloadTimeout=300000;
    const timeout=setTimeout(()=>abort.abort(),downloadTimeout);
    send({type:'status',runId,text:`正在下载 ${filename}…`});
    try{
      const response=await nativeFetch(url.href,{...options,credentials:'omit',redirect:'error',signal:abort.signal});
      if(!response.ok)throw new Error(`${filename} 下载失败（HTTP ${response.status}）。`);
      if(!response.body){clearTimeout(timeout);return response;}
      const reader=response.body.getReader(),total=Number(response.headers.get('content-length'))||0;
      let received=0,lastUpdate=0;
      const stream=new ReadableStream({
        async pull(controller){
          try{
            const {done,value}=await reader.read();
            if(done){clearTimeout(timeout);send({type:'status',runId,text:`${filename} 已下载，正在初始化…`});controller.close();return;}
            received+=value.byteLength;
            if(Date.now()-lastUpdate>250){lastUpdate=Date.now();send({type:'status',runId,text:`正在下载 ${filename} · ${(received/1048576).toFixed(1)}${total?` / ${(total/1048576).toFixed(1)}`:''} MB`});}
            controller.enqueue(value);
          }catch(error){clearTimeout(timeout);controller.error(new Error(abort.signal.aborted?`${filename} 下载超过 300 秒，请检查网络后重试。`:`${filename} 下载中断：${error.message}`));}
        },
        cancel(reason){clearTimeout(timeout);abort.abort();return reader.cancel(reason);}
      });
      return new Response(stream,{status:response.status,statusText:response.statusText,headers:response.headers});
    }catch(error){clearTimeout(timeout);throw new Error(abort.signal.aborted?`${filename} 下载超过 300 秒，请检查网络后重试。`:`${filename}：${error.message}`);}
  };
  self.importScripts=(...urls)=>{
    // 与 fetch 用同一套白名单：同源或 jsdelivr 上的 Pyodide 运行时文件。
    if(!loadingAllowed||urls.some(value=>!allowedRuntimeUrl(new URL(String(value),runtimeUrl))))blocked();
    send({type:'status',runId,text:`正在加载 ${urls.map(url=>String(url).split('/').at(-1)).join('、')}…`});
    const result=nativeImportScripts(...urls);
    send({type:'status',runId,text:'Python 脚本已加载，正在初始化内核…'});
    return result;
  };
  // Workers have no DOM or document.cookie. Also remove direct browser network
  // paths; Python package downloads happen through the limited loader above.
  for(const name of ['XMLHttpRequest','WebSocket','EventSource','Worker','SharedWorker','WebTransport']){
    try{Object.defineProperty(self,name,{value:blocked,writable:false,configurable:false});}catch{self[name]=blocked;}
  }
  const emitOutput=(text,stream='stdout')=>{
    if(outputLength>=outputLimit){if(!truncated){truncated=true;send({type:'output',runId,stream:'stderr',text:'\n[输出已达到 64,000 字符上限，后续内容已省略。]\n'});}return;}
    const value=String(text).slice(0,outputLimit-outputLength);
    outputLength+=value.length;
    send({type:'output',runId,stream,text:value});
  };
  const initialize=async()=>{
    if(pyodide)return;
    send({type:'status',runId,text:'首次启动：正在下载 Python 内核…'});
    self.importScripts(`${runtimeUrl}pyodide.js`);
    pyodide=await self.loadPyodide({indexURL:runtimeUrl,stdout:text=>emitOutput(`${text}\n`),stderr:text=>emitOutput(`${text}\n`,'stderr')});
    // Keep the runtime in this closure, rather than expose it on the worker.
    delete self.loadPyodide;
    pythonGlobals=pyodide.toPy({__name__:'__main__'});
    pyodide.setStdout({batched:text=>emitOutput(`${text}\n`)});
    pyodide.setStderr({batched:text=>emitOutput(`${text}\n`,'stderr')});
  };
  const installPlotFont=async font=>{
    if(fontInstalled||!pyodide.loadedPackages?.matplotlib||!font)return;
    send({type:'status',runId,text:'正在准备教材内置中文绘图字体…'});
    let bytes;
    if(typeof font.base64==='string'&&font.base64.length<=12000000){
      const binary=atob(font.base64);
      bytes=Uint8Array.from(binary,char=>char.charCodeAt(0));
    }else if(typeof font.url==='string'){
      const url=new URL(font.url);
      if(!['http:','https:'].includes(url.protocol)||url.origin!==self.location.origin||url.pathname!=='/portal-assets/fonts/JinkeCJK-Regular.otf'||url.search||url.hash)throw new Error('教材字体资源地址无效。');
      const abort=new AbortController(),timeout=setTimeout(()=>abort.abort(),30000);
      try{
        const response=await nativeFetch(url.href,{credentials:'omit',redirect:'error',signal:abort.signal});
        if(!response.ok)throw new Error(`字体资源 HTTP ${response.status}`);
        const buffer=await response.arrayBuffer();
        if(buffer.byteLength>9000000)throw new Error('字体资源超出大小限制');
        bytes=new Uint8Array(buffer);
      }finally{clearTimeout(timeout);}
    }else return;
    pyodide.FS.writeFile('/tmp/JinkeCJK-Regular.otf',bytes);
    await pyodide.runPythonAsync(`
from matplotlib import font_manager as _lab_font_manager, rcParams as _lab_rc
_lab_font_path = '/tmp/JinkeCJK-Regular.otf'
_lab_font_manager.fontManager.addfont(_lab_font_path)
_lab_font_name = _lab_font_manager.FontProperties(fname=_lab_font_path).get_name()
_lab_rc['font.family'] = [_lab_font_name, 'DejaVu Sans']
_lab_rc['font.sans-serif'] = [_lab_font_name, 'DejaVu Sans']
_lab_rc['axes.unicode_minus'] = False
for _lab_alias in ('SimHei', 'SimSun', 'Microsoft YaHei', 'Microsoft YaHei UI'):
    _lab_font_manager.fontManager.ttflist.append(_lab_font_manager.FontEntry(fname=_lab_font_path, name=_lab_alias))
`);
    fontInstalled=true;
    pendingFont=null;
  };
  self.onmessage=async event=>{
    const message=event.data;
    if(message?.type!=='run'||busy||typeof message.code!=='string')return;
    busy=true;
    runId=message.runId;
    if(message.font&&!fontInstalled)pendingFont=message.font;
    outputLength=0;
    truncated=false;
    let ok=false,plotsReady=false;
    try{
      if(message.code.length>100000)throw new Error('单个实验的代码不能超过 100,000 字符。');
      loadingAllowed=true;
      await initialize();
      send({type:'status',runId,text:'正在准备代码所需的计算库…'});
      const packages=(Array.isArray(message.packages)?message.packages:[]).map(name=>packageAliases[name]||name);
      const unsupported=packages.filter(name=>!allowedPackages.has(name));
      if(unsupported.length)throw new Error(`此实验暂不支持这些依赖：${unsupported.join('、')}。可使用 NumPy、Pandas、Matplotlib、SciPy、NetworkX 等浏览器计算库。`);
      if(packages.length)await pyodide.loadPackage(packages,{messageCallback:()=>{},errorCallback:text=>emitOutput(`${text}\n`,'stderr')});
      await pyodide.loadPackagesFromImports(message.code,{messageCallback:()=>{},errorCallback:text=>emitOutput(`${text}\n`,'stderr')});
      loadingAllowed=false;
      // Matplotlib uses a non-DOM backend; collect figures after execution.
      await pyodide.runPythonAsync('import os\nos.environ["MPLBACKEND"] = "Agg"\nimport warnings\nwarnings.filterwarnings("ignore", message="FigureCanvasAgg is non-interactive, and thus cannot be shown", category=UserWarning)');
      await installPlotFont(pendingFont);
      // Saved/closed figures are common in textbook scripts. Capture at the
      // display/save/close boundaries, not only the figures still open at EOF.
      await pyodide.runPythonAsync(`
def _lab_prepare_figures(enabled):
    global _lab_plot_state
    if not enabled:
        _lab_plot_state = None
        return
    import matplotlib.pyplot as plt
    from matplotlib.figure import Figure
    import io, base64
    state = getattr(Figure, '_lesson_capture_state', None)
    if state is None:
        state = {'images': [], 'capturing': False}
        original_save = Figure.savefig
        original_close = plt.close
        original_show = plt.show
        def capture(fig):
            if state['capturing'] or len(state['images']) >= 4:
                return
            state['capturing'] = True
            try:
                buffer = io.BytesIO()
                original_save(fig, buffer, format='png', dpi=90, bbox_inches='tight')
                if buffer.tell() <= 1500000:
                    png = base64.b64encode(buffer.getvalue()).decode('ascii')
                    if png not in state['images']:
                        state['images'].append(png)
            except Exception:
                pass  # Display capture must not change the user's save/close semantics.
            finally:
                state['capturing'] = False
        def save(fig, *args, **kwargs):
            result = original_save(fig, *args, **kwargs)
            capture(fig)
            return result
        def close(fig=None):
            if fig == 'all':
                figures = [plt.figure(n) for n in plt.get_fignums()]
            elif isinstance(fig, Figure):
                figures = [fig]
            elif fig is None:
                figures = [plt.gcf()] if plt.get_fignums() else []
            else:
                from matplotlib._pylab_helpers import Gcf
                managers = Gcf.get_all_fig_managers()
                figures = [m.canvas.figure for m in managers
                           if m.num == fig or m.canvas.figure.get_label() == fig]
            for figure in figures:
                capture(figure)
            return original_close(fig)
        def show(*args, **kwargs):
            for number in plt.get_fignums():
                capture(plt.figure(number))
            return original_show(*args, **kwargs)
        state.update(capture=capture, close=original_close)
        Figure.savefig = save
        plt.close = close
        plt.show = show
        Figure._lesson_capture_state = state
    state['images'].clear()
    _lab_plot_state = state

def _lab_collect_figures():
    if not _lab_plot_state:
        return []
    import matplotlib.pyplot as plt
    for number in plt.get_fignums():
        _lab_plot_state['capture'](plt.figure(number))
    _lab_plot_state['close']('all')
    images = list(_lab_plot_state['images'])
    _lab_plot_state['images'].clear()
    return images

_lab_prepare_figures(${pyodide.loadedPackages?.matplotlib?'True':'False'})
`);
      plotsReady=true;
      send({type:'started',runId});
      const result=await pyodide.runPythonAsync(message.code,{globals:pythonGlobals});
      if(result!==undefined&&result!==null){emitOutput(`${String(result)}\n`);result?.destroy?.();}
      ok=true;
    }catch(error){emitOutput(`${String(error?.message||error)}\n`,'stderr');}
    finally{
      if(plotsReady){
        try{
          const plots=await pyodide.runPythonAsync('_lab_collect_figures()');
          try{for(const png of plots.toJs())send({type:'plot',runId,png});}finally{plots.destroy();}
        }catch(error){ok=false;emitOutput(`图表输出失败：${String(error?.message||error)}\n`,'stderr');}
      }
      loadingAllowed=false;busy=false;send({type:'done',runId,ok});
    }
  };
}

export function mountPythonNotebooks(root){
  notebookMounts.get(root)?.();
  const dispose=[];
  // Sessions are scoped to this preview mount. They never leak into another
  // open lesson, and ordinary experiment cells still get a worker of their own.
  const sessions=new Map();
  let disposed=false;
  const showStatus=(cell,value)=>{cell.status.textContent=`内核：${value}`;};
  const append=(cell,value)=>{
    const remaining=66000-cell.output.textContent.length;
    if(remaining>0)cell.output.textContent+=String(value).slice(0,remaining);
  };
  const controls=(session,active)=>{
    session.active=active;
    for(const cell of session.cells){
      cell.run.disabled=Boolean(active)||!cell.supported;
      cell.stop.disabled=active!==cell;
      cell.box.setAttribute('aria-busy',String(active===cell));
    }
  };
  const terminate=session=>{
    if(session.worker){session.worker.terminate();session.worker=null;}
    clearTimeout(session.timeout);session.timeout=null;
  };
  const interrupt=(session,message)=>{
    const active=session.active;
    terminate(session);controls(session,null);
    for(const cell of session.cells)showStatus(cell,session.shared?`${message}，共享变量已清空`:message);
    if(active)append(active,`\n${message}。${session.shared?'本章共享内核已清空，请从前面的代码单元重新运行。':'再次运行将启动新内核。'}\n`);
  };
  const setDeadline=(session,milliseconds,message)=>{
    clearTimeout(session.timeout);
    session.timeout=setTimeout(()=>interrupt(session,message),milliseconds);
  };
  const createWorker=session=>{
    const blob=new Blob([`(${pythonNotebookWorker.toString()})();`],{type:'text/javascript'});
    const url=URL.createObjectURL(blob);
    let worker;
    try{worker=new Worker(url,{name:'lesson-python'});}finally{URL.revokeObjectURL(url);}
    session.worker=worker;
    session.fontSent=false;
    worker.onmessage=event=>{
      const data=event.data,cell=session.active;
      if(disposed||session.worker!==worker||!cell||data?.runId!==session.currentRun)return;
      if(data.type==='status')showStatus(cell,String(data.text).slice(0,200));
      else if(data.type==='started'){showStatus(cell,'运行中（最多 30 秒）');setDeadline(session,30000,'运行超过 30 秒，已停止');}
      // Warnings also use stderr. The final execution result determines failure.
      else if(data.type==='output'){append(cell,data.text);}
      else if(data.type==='plot'&&cell.plots.children.length<4&&typeof data.png==='string'&&data.png.length<=2000000&&/^[A-Za-z0-9+/]+={0,2}$/.test(data.png)){
        const image=document.createElement('img');
        image.src=`data:image/png;base64,${data.png}`;
        image.alt=`Python 输出图表 ${cell.plots.children.length+1}`;
        image.style.maxWidth='100%';image.style.height='auto';
        cell.plots.append(image);
      }else if(data.type==='done'){
        clearTimeout(session.timeout);session.timeout=null;controls(session,null);
        for(const member of session.cells)if(member!==cell)showStatus(member,'共享内核空闲，可继续运行');
        showStatus(cell,data.ok?'运行完成':'运行出错，可修改后重试');
        cell.output.classList.toggle('error',!data.ok);
        if(!cell.output.textContent)cell.output.textContent=data.ok?'代码运行完成。':'代码运行失败。';
      }
    };
    worker.onerror=event=>{
      if(disposed||session.worker!==worker)return;
      event.preventDefault();
      const cell=session.active;
      if(cell){append(cell,`Python 内核无法启动或意外终止：${event.message||'请检查网络后重试。'}\n`);cell.output.classList.add('error');}
      interrupt(session,'内核意外终止');
    };
    return worker;
  };
  root.querySelectorAll('[data-python-notebook]').forEach(box=>{
    // 仅展示的代码块没有运行入口，也不应挂载执行逻辑（纵深防御：即使 DOM 被改写，
    // 下面 start() 也会再次拒绝）。
    if(box.dataset.notebookRunnable==='false')return;
    const editor=box.querySelector('[data-notebook-code]');
    const run=box.querySelector('[data-notebook-run]');
    const stop=box.querySelector('[data-notebook-stop]');
    const reset=box.querySelector('[data-notebook-reset]');
    const output=box.querySelector('[data-notebook-output]');
    const plots=box.querySelector('[data-notebook-plots]');
    const status=box.querySelector('[data-notebook-kernel]');
    const initialCode=editor.value;
    const supported=['python','py','python3'].includes(box.dataset.notebookLanguage);
    const sessionId=box.dataset.notebookSession||Symbol('independent-cell');
    if(!sessions.has(sessionId))sessions.set(sessionId,{shared:typeof sessionId==='string',cells:[],worker:null,timeout:null,active:null,currentRun:0});
    const session=sessions.get(sessionId);
    const cell={box,editor,run,stop,reset,output,plots,status,supported};
    session.cells.push(cell);
    if(session.shared)showStatus(cell,'本章共享内核尚未启动');
    const start=()=>{
      if(disposed||!supported)return;
      if(session.active){if(session.active!==cell)showStatus(cell,'共享内核正在运行其他单元，请等待完成');return;}
      if(editor.value.length>100000){output.textContent='单个实验的代码不能超过 100,000 字符。';return;}
      if(!('Worker' in window)){output.textContent='当前浏览器不支持工作线程，请使用新版 Chrome、Edge 或 Firefox。';return;}
      session.currentRun++;
      output.textContent='';
      output.classList.remove('error');
      plots.replaceChildren();
      controls(session,cell);
      for(const member of session.cells)showStatus(member,member===cell?'启动中…':'共享内核正在运行其他单元，请等待完成');
      setDeadline(session,180000,'内核或计算库加载超时，请检查网络');
      try{
        const worker=session.worker||createWorker(session);
        let packages=[];
        try{packages=JSON.parse(box.dataset.notebookPackages||'[]');}catch{}
        const font=session.fontSent?null:notebookEmbeddedFont?{base64:notebookEmbeddedFont}:['http:','https:'].includes(window.location?.protocol)?{url:`${window.location.origin}/portal-assets/fonts/JinkeCJK-Regular.otf`}:null;
        worker.postMessage({type:'run',runId:session.currentRun,code:editor.value,packages,font});
        session.fontSent=true;
      }catch(error){append(cell,String(error?.message||error));output.classList.add('error');interrupt(session,'启动失败');}
    };
    const stopRun=()=>{if(session.active===cell)interrupt(session,'已停止运行');};
    const resetRun=()=>{
      interrupt(session,'内核已重置');
      editor.value=initialCode;
      output.textContent=session.shared?'本单元代码已恢复，本章共享内核已重置。请从前面的原文代码单元按顺序重新运行。':'代码与内核已重置，点击“运行”重新开始。';
      output.classList.remove('error');plots.replaceChildren();
      for(const member of session.cells)showStatus(member,session.shared?'共享内核已重置，变量已清空':'尚未启动');
    };
    const keyboard=event=>{
      if(event.key==='Enter'&&(event.ctrlKey||event.metaKey)){event.preventDefault();start();}
      if(event.key==='Tab'){event.preventDefault();editor.setRangeText('    ',editor.selectionStart,editor.selectionEnd,'end');}
    };
    run.addEventListener('click',start);
    stop.addEventListener('click',stopRun);
    reset.addEventListener('click',resetRun);
    editor.addEventListener('keydown',keyboard);
    dispose.push(()=>{run.removeEventListener('click',start);stop.removeEventListener('click',stopRun);reset.removeEventListener('click',resetRun);editor.removeEventListener('keydown',keyboard);});
  });
  const cleanup=()=>{disposed=true;for(const session of sessions.values())terminate(session);sessions.clear();dispose.splice(0).forEach(fn=>fn());window.removeEventListener('pagehide',cleanup);notebookMounts.delete(root);};
  window.addEventListener('pagehide',cleanup,{once:true});
  notebookMounts.set(root,cleanup);
  return cleanup;
}
