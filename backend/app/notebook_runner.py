"""Run a rendered Jupyter notebook in the visitor's browser.

The notebook page is shown in a sandboxed, opaque-origin document. Pressing "run" loads Pyodide (CPython compiled to
WebAssembly) from a public CDN and executes the code cells in the visitor's own browser tab: nothing is sent to the
platform and no server-side kernel exists. Packages such as numpy, pandas, matplotlib, seaborn and scikit-learn are
fetched on first import. Shell lines (`!pip ...`) and IPython magics (`%matplotlib ...`) are skipped.
"""

PYODIDE_URL = 'https://cdn.jsdelivr.net/pyodide/v0.28.3/full/'
# The notebook page fetches Pyodide's WebAssembly and packages from the CDN, and pure-Python packages that Pyodide
# does not ship (seaborn, imbalanced-learn, ...) from PyPI through micropip. Nothing else is reachable.
RUNNER_CONNECT = 'https://cdn.jsdelivr.net https://pypi.org https://files.pythonhosted.org'

RUNNER_STYLE = """
.nb-bar{position:sticky;top:0;z-index:5;display:flex;align-items:center;flex-wrap:wrap;gap:10px 14px;max-width:980px;margin:-28px auto 22px;padding:12px 0;background:#fbfaf5ee;backdrop-filter:blur(6px);border-bottom:1px solid #dde4d8}
.nb-bar button{height:34px;padding:0 15px;border:1px solid #1d493b;border-radius:999px;background:#1d493b;color:#f7f4e6;font:600 13.5px system-ui,"Microsoft YaHei",sans-serif;cursor:pointer}
.nb-bar button.ghost{background:transparent;color:#1d493b}
.nb-bar button:disabled{opacity:.5;cursor:default}
.nb-status{font-size:13px;color:#4e6757}
.nb-status.bad{color:#9c3326}
.nb-note{flex-basis:100%;margin:0;font-size:12px;color:#7a8a7f}
.code{padding-right:44px}
.code pre.src{outline:none;min-height:1.6em}
.code pre.src:focus{background:#fff;border-radius:8px;box-shadow:inset 0 0 0 1px #9fb3a3}
.run{position:absolute;top:8px;right:8px;display:grid;place-items:center;width:28px;height:28px;padding:0;border:1px solid #c9d4c5;border-radius:50%;background:#fff;color:#1d493b;font-size:11px;cursor:pointer}
.run:hover{border-color:#1d493b;background:#1d493b;color:#fff}
.cell.running .code{box-shadow:0 0 0 2px #b69976}
.cell.running .run{animation:nbspin 1s linear infinite}
.outs.fresh{border-left:3px solid #b69976;padding-left:10px}
@keyframes nbspin{to{transform:rotate(360deg)}}
"""

RUNNER_BAR = """<div class="nb-bar" id="nb-bar">
<button type="button" id="nb-all">▶ 全部运行</button>
<button type="button" class="ghost" id="nb-reset" disabled>重启 Python</button>
<span class="nb-status" id="nb-status" aria-live="polite">代码可以修改，点单元格右上角 ▶ 运行</span>
<p class="nb-note">在你的浏览器里运行（Pyodide），不连接服务器、不上传数据。首次运行需下载约 30 MB 运行环境；依赖本地文件的单元格会报错，图中中文可能显示为方框。</p>
</div>"""

RUNNER_PY = r'''
import ast, sys, io, json, base64, types, traceback, warnings, logging, re, os
warnings.filterwarnings('ignore')
logging.getLogger('matplotlib').setLevel(logging.ERROR)
os.environ['MPLBACKEND'] = 'Agg'
_bayes_out = []
def _bayes_rich(o):
    for attr, kind in (('_repr_html_', 'html'), ('_repr_svg_', 'html')):
        try:
            v = getattr(o, attr, None)
            v = v() if callable(v) else None
            if v: return [kind, v]
        except Exception:
            pass
    return ['text', repr(o)]
def display(*objs, **kw):
    for o in objs: _bayes_out.append(_bayes_rich(o))
class _BayesHTML:
    def __init__(self, data='', **kw): self.data = data
    def _repr_html_(self): return self.data
_ipy = types.ModuleType('IPython'); _ipyd = types.ModuleType('IPython.display')
_ipyd.display = display; _ipyd.HTML = _BayesHTML; _ipyd.Markdown = _BayesHTML; _ipyd.Image = _BayesHTML
_ipy.display = _ipyd; _ipy.get_ipython = lambda: None
sys.modules.setdefault('IPython', _ipy); sys.modules.setdefault('IPython.display', _ipyd)
def _bayes_clean(src):
    lines = []
    for line in src.split('\n'):
        s = line.lstrip()
        if s.startswith(('!', '%')):
            line = line[:len(line) - len(s)] + 'pass  # 网页中跳过：' + s
        lines.append(line)
    return '\n'.join(lines)
def _bayes_figs():
    plt = sys.modules.get('matplotlib.pyplot')
    if not plt: return
    for n in plt.get_fignums():
        b = io.BytesIO(); plt.figure(n).savefig(b, format='png', bbox_inches='tight', dpi=96)
        _bayes_out.append(['png', base64.b64encode(b.getvalue()).decode()])
    plt.close('all')
_BAYES_PYPI = {'sklearn': 'scikit-learn', 'imblearn': 'imbalanced-learn', 'cv2': 'opencv-python', 'PIL': 'pillow',
               'yaml': 'pyyaml', 'bs4': 'beautifulsoup4', 'statsmodels': 'statsmodels'}
async def _bayes_ensure(src):
    import importlib.util, micropip
    from pyodide.code import find_imports
    try:
        names = find_imports(_bayes_clean(src))
    except Exception:
        return []
    missing = []
    for name in names:
        try:
            if importlib.util.find_spec(name) is not None: continue
        except Exception:
            continue
        try:
            await micropip.install(_BAYES_PYPI.get(name, name))
        except Exception:
            missing.append(name)
    importlib.invalidate_caches()
    return missing
def _bayes_run(src):
    _bayes_out.clear()
    buf = io.StringIO(); keep = sys.stdout, sys.stderr; sys.stdout = sys.stderr = buf; ok = True
    try:
        if 'matplotlib' in sys.modules:
            import matplotlib; matplotlib.use('Agg')
        tree = ast.parse(_bayes_clean(src), '<cell>')
        last = tree.body.pop() if tree.body and isinstance(tree.body[-1], ast.Expr) else None
        exec(compile(tree, '<cell>', 'exec'), globals())
        if last is not None:
            v = eval(compile(ast.Expression(last.value), '<cell>', 'eval'), globals())
            if v is not None: display(v)
    except BaseException:
        ok = False
        etype, value, tb = sys.exc_info()
        buf.write(''.join(traceback.format_exception_only(etype, value)))
    finally:
        sys.stdout, sys.stderr = keep
    _bayes_figs()
    text = buf.getvalue()
    return json.dumps(([['stream' if ok else 'err', text]] if text else []) + list(_bayes_out), ensure_ascii=False)
'''

RUNNER_JS = r'''
(() => {
  const PY = '__PYODIDE__';
  const $ = id => document.getElementById(id);
  const status = (text, bad = false) => { $('nb-status').textContent = text; $('nb-status').classList.toggle('bad', bad); };
  let booting = null, queue = Promise.resolve(), count = 0, stopAll = false;
  function boot() {
    if (booting) return booting;
    status('正在加载 Python 运行环境（首次约需 10–40 秒）…');
    booting = new Promise((ok, fail) => {
      if (window.loadPyodide) return ok();
      const s = document.createElement('script'); s.src = PY + 'pyodide.js'; s.onload = ok;
      s.onerror = () => fail(new Error('下载 Pyodide 失败')); document.head.append(s);
    }).then(() => loadPyodide({indexURL: PY})).then(py => {
      return py.loadPackage('micropip').then(() => { py.runPython($('nb-helper').textContent); $('nb-reset').disabled = false; return py; });
    }).then(py => { status('Python 已就绪'); return py;
    }).catch(e => { booting = null; status(`运行环境加载失败：${e.message}。请确认网络能访问 cdn.jsdelivr.net 后重试。`, true); throw e; });
    return booting;
  }
  const esc = s => s.replace(/[&<>]/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;'}[c]));
  function paint(box, outs) {
    box.innerHTML = outs.map(([kind, data]) => kind === 'png' ? `<div class="out"><img alt="" src="data:image/png;base64,${data}"></div>`
      : kind === 'html' ? `<div class="out">${data}</div>`
      : `<div class="out${kind === 'err' ? ' err' : ''}"><pre>${esc(data)}</pre></div>`).join('');
    box.classList.add('fresh');
  }
  async function run(cell) {
    const py = await boot(), code = cell.querySelector('.code'), src = cell.querySelector('pre.src').textContent;
    cell.classList.add('running'); code.dataset.n = '[*]';
    status('运行中…（装载依赖包时会稍慢）');
    await new Promise(r => requestAnimationFrame(() => setTimeout(r, 20)));
    try { await py.loadPackagesFromImports(src); } catch (e) { /* packages Pyodide does not ship are tried from PyPI next */ }
    try { await py.globals.get('_bayes_ensure')(src); } catch (e) { /* still missing: the cell shows ModuleNotFoundError */ }
    const outs = JSON.parse(py.globals.get('_bayes_run')(src));
    paint(cell.querySelector('.outs'), outs);
    cell.classList.remove('running'); code.dataset.n = `[${++count}]`;
    const failed = outs.some(o => o[0] === 'err');
    status(failed ? '这个单元格报错了，错误信息显示在它下方' : 'Python 已就绪', failed);
    return !failed;
  }
  const enqueue = job => (queue = queue.then(job).catch(() => {}));
  document.addEventListener('click', e => {
    const b = e.target.closest('.run'); if (b) enqueue(() => run(b.closest('.cell')));
  });
  document.addEventListener('keydown', e => {
    if (e.key === 'Enter' && (e.shiftKey || e.ctrlKey) && e.target.matches('pre.src')) { e.preventDefault(); enqueue(() => run(e.target.closest('.cell'))); }
  });
  $('nb-all').addEventListener('click', () => {
    const cells = [...document.querySelectorAll('.cell.py')];
    $('nb-all').disabled = true; stopAll = false;
    enqueue(async () => {
      for (const [i, cell] of cells.entries()) {
        if (stopAll) break;
        cell.scrollIntoView({block: 'nearest'});
        if (!(await run(cell))) { status(`第 ${i + 1} 个代码单元格报错，已停止。可修改后从该单元格继续运行。`, true); break; }
      }
    }).finally(() => { $('nb-all').disabled = false; });
  });
  $('nb-reset').addEventListener('click', () => { stopAll = true; location.reload(); });
})();
'''


def runner_html() -> str:
    return (f'<script type="text/x-python" id="nb-helper">{RUNNER_PY}</script>'
            f'<script>{RUNNER_JS.replace("__PYODIDE__", PYODIDE_URL)}</script>')
