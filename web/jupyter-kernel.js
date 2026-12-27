// Shared-session Pyodide Web Worker kernel for the built-in Jupyter Notebook IDE.
// Runs 100% in the browser (offline same-origin /portal-assets/vendor/pyodide/) with
// shared globals across cells, DataFrame HTML display, Matplotlib CJK figure capture,
// and safe read-only checkpoint evaluation.

function jupyterWorkerBody() {
  const nativeFetch = self.fetch.bind(self);
  const nativeImportScripts = self.importScripts.bind(self);
  const send = self.postMessage.bind(self);
  const allowedPackages = new Set([
    'numpy', 'scipy', 'pandas', 'matplotlib', 'networkx',
    'scikit-learn', 'statsmodels', 'sympy', 'seaborn', 'pillow'
  ]);
  const packageAliases = { sklearn: 'scikit-learn', PIL: 'pillow' };
  const RUNTIME_FILE = /^(pyodide\.js|pyodide\.asm\.js|pyodide\.asm\.wasm|python_stdlib\.zip|pyodide-lock\.json|openblas-0\.3\.26\.zip|[^/]+\.whl)$/;

  let runtimeUrl = `${self.location.origin}/portal-assets/vendor/pyodide/v0.27.7/full/`;
  let fontUrl = `${self.location.origin}/portal-assets/fonts/JinkeCJK-Regular.otf`;
  let loadingAllowed = true;
  let pyodide = null;
  let pythonGlobals = null;
  let fontInstalled = false;
  let busy = false;
  let runId = 0;
  let outputLength = 0;
  let truncated = false;
  const outputLimit = 64000;

  const blocked = () => {
    throw new Error('实验运行期间禁用外部网络请求与子工作线程。');
  };
  const allowedRuntimeUrl = url => {
    const local = url.origin === self.location.origin;
    const cdn = url.origin === 'https://cdn.jsdelivr.net';
    if (!(local || cdn)) return false;
    if (!url.pathname.includes('/pyodide/')) return false;
    return RUNTIME_FILE.test(url.pathname.split('/').at(-1) || '');
  };

  self.fetch = async (input, options = {}) => {
    const source = typeof input === 'string' ? input : typeof input?.href === 'string' ? input.href : input?.url;
    if (typeof source !== 'string') throw new Error('Python 内核发出了无法识别的下载请求。');
    const url = new URL(source, runtimeUrl);
    if (!loadingAllowed || !allowedRuntimeUrl(url)) {
      throw new Error('仅允许内核初始化阶段加载站内计算库。');
    }
    const filename = url.pathname.split('/').at(-1);
    const abort = new AbortController();
    const timeout = setTimeout(() => abort.abort(), 300000);
    send({ type: 'status', runId, text: `正在加载 ${filename}…` });
    try {
      const response = await nativeFetch(url.href, { ...options, credentials: 'omit', redirect: 'error', signal: abort.signal });
      if (!response.ok) throw new Error(`${filename} 加载失败（HTTP ${response.status}）。`);
      clearTimeout(timeout);
      return response;
    } catch (error) {
      clearTimeout(timeout);
      throw new Error(abort.signal.aborted ? `${filename} 加载超时。` : `${filename}：${error.message}`);
    }
  };

  self.importScripts = (...urls) => {
    if (!loadingAllowed || urls.some(v => !allowedRuntimeUrl(new URL(String(v), runtimeUrl)))) blocked();
    send({ type: 'status', runId, text: '正在初始化 Python 内核…' });
    return nativeImportScripts(...urls);
  };

  for (const name of ['XMLHttpRequest', 'WebSocket', 'EventSource', 'Worker', 'SharedWorker', 'WebTransport']) {
    try { Object.defineProperty(self, name, { value: blocked, writable: false, configurable: false }); }
    catch { self[name] = blocked; }
  }

  const emitOutput = (text, stream = 'stdout') => {
    if (stream === 'stderr' && String(text).includes('Matplotlib is building the font cache')) return;
    if (outputLength >= outputLimit) {
      if (!truncated) {
        truncated = true;
        send({ type: 'output', runId, stream: 'stderr', text: '\n[输出已达到 64,000 字符上限，后续内容已省略]\n' });
      }
      return;
    }
    const value = String(text).slice(0, outputLimit - outputLength);
    outputLength += value.length;
    send({ type: 'output', runId, stream, text: value });
  };

  const initialize = async () => {
    if (pyodide) return;
    send({ type: 'status', runId, text: '首次启动：正在加载 Python 3 内核…' });
    self.importScripts(`${runtimeUrl}pyodide.js`);
    pyodide = await self.loadPyodide({
      indexURL: runtimeUrl,
      stdout: text => emitOutput(`${text}\n`, 'stdout'),
      stderr: text => emitOutput(`${text}\n`, 'stderr'),
    });
    delete self.loadPyodide;
    pythonGlobals = pyodide.toPy({ __name__: '__main__' });
    pyodide.setStdout({ batched: text => emitOutput(`${text}\n`, 'stdout') });
    pyodide.setStderr({ batched: text => emitOutput(`${text}\n`, 'stderr') });
    await pyodide.runPythonAsync(`
import ast, io, os, base64, logging, warnings, html as _jlab_html
os.environ['MPLBACKEND'] = 'Agg'
logging.getLogger('matplotlib.font_manager').setLevel(logging.ERROR)

def _jlab_exec_cell(source, ns):
    tree = ast.parse(source, filename='<notebook>', mode='exec')
    last_expr = None
    if tree.body and isinstance(tree.body[-1], ast.Expr):
        last_expr = ast.Expression(tree.body.pop().value)
    if tree.body:
        exec(compile(tree, '<notebook>', 'exec'), ns, ns)
    if last_expr is not None:
        val = eval(compile(last_expr, '<notebook>', 'eval'), ns, ns)
        if val is not None:
            if hasattr(val, 'to_html') and hasattr(val, 'columns'):
                try:
                    sub = val.iloc[:20, :16] if hasattr(val, 'iloc') else val
                    return {'kind': 'table', 'html': sub.to_html(border=0, classes='jlab-df', max_rows=20, max_cols=16)}
                except Exception:
                    return {'kind': 'text', 'text': repr(val)}
            return {'kind': 'text', 'text': repr(val)}
    return {'kind': 'none'}

def _jlab_eval_checkpoints(cps, ns):
    results = []
    for cp in cps:
        cid = str(cp.get('id', ''))
        expr = str(cp.get('check_expr', '')).strip()
        hint = str(cp.get('hint', ''))
        passed = False
        detail = hint or '待运行校验'
        if expr:
            try:
                ok = bool(eval(expr, ns, ns))
                passed = ok
                detail = '自动核验通过' if ok else (hint or '尚未满足该项校验条件')
            except Exception:
                passed = False
                detail = hint or '请先按顺序运行相关单元格'
        results.append({'id': cid, 'passed': passed, 'detail': detail})
    return results
`);
  };

  const installPlotFont = async () => {
    if (fontInstalled || !pyodide.loadedPackages?.matplotlib || !fontUrl) return;
    send({ type: 'status', runId, text: '正在加载中文绘图字体…' });
    const url = new URL(fontUrl, self.location.origin);
    if (url.origin !== self.location.origin || url.pathname !== '/portal-assets/fonts/JinkeCJK-Regular.otf') return;
    const response = await nativeFetch(url.href, { credentials: 'omit', redirect: 'error' });
    if (!response.ok) return;
    const bytes = new Uint8Array(await response.arrayBuffer());
    pyodide.FS.writeFile('/tmp/JinkeCJK-Regular.otf', bytes);
    await pyodide.runPythonAsync(`
import os, logging, matplotlib
os.environ['MPLBACKEND'] = 'Agg'
logging.getLogger('matplotlib.font_manager').setLevel(logging.ERROR)
matplotlib.use('Agg', force=True)
from matplotlib import font_manager as _jlab_fm, rcParams as _jlab_rc
_jlab_fp = '/tmp/JinkeCJK-Regular.otf'
_jlab_fm.fontManager.addfont(_jlab_fp)
_jlab_fn = _jlab_fm.FontProperties(fname=_jlab_fp).get_name()
_jlab_rc['font.family'] = [_jlab_fn, 'DejaVu Sans']
_jlab_rc['font.sans-serif'] = [_jlab_fn, 'DejaVu Sans']
_jlab_rc['axes.unicode_minus'] = False
for _alias in ('SimHei', 'SimSun', 'Microsoft YaHei'):
    _jlab_fm.fontManager.ttflist.append(_jlab_fm.FontEntry(fname=_jlab_fp, name=_alias))
`);
    fontInstalled = true;
  };

  const prepareFigures = async () => {
    const enabled = Boolean(pyodide.loadedPackages?.matplotlib);
    await pyodide.runPythonAsync(`
import os, warnings
os.environ['MPLBACKEND'] = 'Agg'
warnings.filterwarnings('ignore', message='FigureCanvasAgg is non-interactive', category=UserWarning)

def _jlab_prepare_figures(enabled):
    global _jlab_plot_state
    if not enabled:
        _jlab_plot_state = None
        return
    import matplotlib
    matplotlib.use('Agg', force=True)
    import matplotlib.pyplot as plt
    from matplotlib.figure import Figure
    import io, base64
    state = getattr(Figure, '_jlab_capture_state', None)
    if state is None:
        state = {'images': [], 'capturing': False}
        orig_save = Figure.savefig
        orig_close = plt.close
        orig_show = plt.show
        def capture(fig):
            if state['capturing'] or len(state['images']) >= 4:
                return
            state['capturing'] = True
            try:
                buf = io.BytesIO()
                orig_save(fig, buf, format='png', dpi=110, bbox_inches='tight')
                if buf.tell() <= 2000000:
                    png = base64.b64encode(buf.getvalue()).decode('ascii')
                    if png not in state['images']:
                        state['images'].append(png)
            except Exception:
                pass
            finally:
                state['capturing'] = False
        def save(fig, *a, **kw):
            res = orig_save(fig, *a, **kw)
            capture(fig)
            return res
        def close(fig=None):
            if fig == 'all':
                figs = [plt.figure(n) for n in plt.get_fignums()]
            elif isinstance(fig, Figure):
                figs = [fig]
            elif fig is None:
                figs = [plt.gcf()] if plt.get_fignums() else []
            else:
                figs = []
            for f in figs:
                capture(f)
            return orig_close(fig)
        def show(*a, **kw):
            for n in plt.get_fignums():
                capture(plt.figure(n))
            return orig_show(*a, **kw)
        state.update(capture=capture, close=orig_close)
        Figure.savefig = save
        plt.close = close
        plt.show = show
        Figure._jlab_capture_state = state
    state['images'].clear()
    _jlab_plot_state = state

def _jlab_collect_figures():
    if not _jlab_plot_state:
        return []
    import matplotlib.pyplot as plt
    for n in plt.get_fignums():
        _jlab_plot_state['capture'](plt.figure(n))
    _jlab_plot_state['close']('all')
    imgs = list(_jlab_plot_state['images'])
    _jlab_plot_state['images'].clear()
    return imgs

_jlab_prepare_figures(${enabled ? 'True' : 'False'})
`);
  };

  self.onmessage = async event => {
    const msg = event.data || {};
    if (msg.type === 'configure') {
      if (typeof msg.pyodideBaseUrl === 'string' && msg.pyodideBaseUrl) {
        runtimeUrl = new URL(msg.pyodideBaseUrl, self.location.origin).href;
      }
      if (typeof msg.fontUrl === 'string' && msg.fontUrl) {
        fontUrl = new URL(msg.fontUrl, self.location.origin).href;
      }
      return;
    }
    if (msg.type !== 'run' || busy || typeof msg.code !== 'string') return;
    busy = true;
    runId = msg.runId;
    outputLength = 0;
    truncated = false;
    let ok = false;
    let plotsReady = false;
    let tableHtml = '';
    let checkpoints = [];

    try {
      if (msg.code.length > 100000) throw new Error('单个单元格代码不能超过 100,000 字符。');
      loadingAllowed = true;
      await initialize();
      send({ type: 'status', runId, text: '正在准备计算库…' });
      const packages = (Array.isArray(msg.packages) ? msg.packages : []).map(n => packageAliases[n] || n).filter(n => allowedPackages.has(n));
      if (packages.length) {
        await pyodide.loadPackage(packages, { messageCallback: () => {}, errorCallback: text => emitOutput(`${text}\n`, 'stderr') });
      }
      await pyodide.loadPackagesFromImports(msg.code, { messageCallback: () => {}, errorCallback: text => emitOutput(`${text}\n`, 'stderr') });
      loadingAllowed = false;

      await installPlotFont();
      await prepareFigures();
      plotsReady = true;
      send({ type: 'started', runId });

      const execFn = pyodide.globals.get('_jlab_exec_cell');
      const resPy = execFn(msg.code, pythonGlobals);
      const res = resPy.toJs({ dict_converter: Object.fromEntries });
      resPy.destroy();
      execFn.destroy();
      if (res && res.kind === 'table' && typeof res.html === 'string') {
        tableHtml = res.html;
      } else if (res && res.kind === 'text' && typeof res.text === 'string') {
        emitOutput(`${res.text}\n`, 'stdout');
      }
      ok = true;
    } catch (error) {
      emitOutput(`${String(error?.message || error)}\n`, 'stderr');
    } finally {
      if (plotsReady) {
        try {
          const plotsPy = await pyodide.runPythonAsync('_jlab_collect_figures()');
          try {
            for (const png of plotsPy.toJs()) send({ type: 'plot', runId, png });
          } finally {
            plotsPy.destroy();
          }
        } catch (err) {
          emitOutput(`图表输出失败：${String(err?.message || err)}\n`, 'stderr');
        }
      }
      if (pyodide && Array.isArray(msg.checkpoints) && msg.checkpoints.length) {
        try {
          const evalFn = pyodide.globals.get('_jlab_eval_checkpoints');
          const pyCps = pyodide.toPy(msg.checkpoints);
          const outPy = evalFn(pyCps, pythonGlobals);
          checkpoints = outPy.toJs({ dict_converter: Object.fromEntries });
          outPy.destroy();
          pyCps.destroy();
          evalFn.destroy();
        } catch {
          checkpoints = [];
        }
      }
      loadingAllowed = false;
      busy = false;
      send({ type: 'done', runId, ok, tableHtml, checkpoints });
    }
  };
}

export function createJupyterKernel({ pyodideBaseUrl, fontUrl, onStatus } = {}) {
  let worker = null;
  let seq = 0;
  let active = null;

  const ensureWorker = () => {
    if (worker) return worker;
    const blob = new Blob([`(${jupyterWorkerBody.toString()})();`], { type: 'text/javascript' });
    const url = URL.createObjectURL(blob);
    worker = new Worker(url);
    URL.revokeObjectURL(url);
    worker.postMessage({ type: 'configure', pyodideBaseUrl, fontUrl });
    worker.onmessage = event => {
      const msg = event.data || {};
      if (!active || msg.runId !== active.runId) return;
      if (msg.type === 'status') {
        onStatus?.('busy', msg.text);
        active.onStatus?.(msg.text);
      } else if (msg.type === 'started') {
        onStatus?.('busy', '正在运行 Python 代码…');
        active.onStatus?.('正在运行…');
      } else if (msg.type === 'output') {
        active.onOutput?.(msg.stream, msg.text);
      } else if (msg.type === 'plot') {
        active.onPlot?.(msg.png);
      } else if (msg.type === 'done') {
        const done = active;
        clearTimeout(done.timer);
        active = null;
        onStatus?.('ready', '内核空闲 · Python 3 (Pyodide)');
        done.resolve({
          ok: Boolean(msg.ok),
          tableHtml: typeof msg.tableHtml === 'string' ? msg.tableHtml : '',
          checkpoints: Array.isArray(msg.checkpoints) ? msg.checkpoints : [],
        });
      }
    };
    worker.onerror = err => {
      const failed = active;
      active = null;
      terminate();
      onStatus?.('error', '内核异常中断');
      if (failed) {
        clearTimeout(failed.timer);
        failed.onOutput?.('stderr', `内核异常：${err?.message || 'Worker 执行出错'}\n`);
        failed.resolve({ ok: false, tableHtml: '', checkpoints: [] });
      }
    };
    return worker;
  };

  const terminate = () => {
    if (active) {
      clearTimeout(active.timer);
      const cancelled = active;
      active = null;
      cancelled.onOutput?.('stderr', '\n[已手动停止运行，内核已重置]\n');
      cancelled.resolve({ ok: false, cancelled: true, tableHtml: '', checkpoints: [] });
    }
    if (worker) {
      worker.terminate();
      worker = null;
    }
  };

  const runCell = ({ code, packages = [], checkpoints = [], timeoutMs = 120000, onOutput, onPlot, onStatus: cellStatus }) => {
    if (active) return Promise.reject(new Error('已有单元格正在运行，请等待完成或点击停止。'));
    const w = ensureWorker();
    const runId = ++seq;
    onStatus?.('busy', '准备运行…');
    return new Promise(resolve => {
      const timer = setTimeout(() => {
        if (!active || active.runId !== runId) return;
        const timedOut = active;
        active = null;
        if (worker) { worker.terminate(); worker = null; }
        onStatus?.('error', '运行超时，已终止内核');
        timedOut.onOutput?.('stderr', '\n[运行超过时间上限，已终止内核；请检查是否存在死循环]\n');
        timedOut.resolve({ ok: false, timedOut: true, tableHtml: '', checkpoints: [] });
      }, timeoutMs);
      active = { runId, resolve, timer, onOutput, onPlot, onStatus: cellStatus };
      w.postMessage({ type: 'run', runId, code, packages, checkpoints });
    });
  };

  return {
    runCell,
    stop() {
      terminate();
      onStatus?.('idle', '内核已停止（下次运行自动重启）');
    },
    restart() {
      terminate();
      onStatus?.('idle', '内核已重启（变量已清空）');
    },
    isBusy() { return Boolean(active); },
    dispose() { terminate(); },
  };
}
