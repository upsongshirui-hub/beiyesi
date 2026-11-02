/** Word authoring tools. Credentials/configuration are never part of this server. */
import {readFileSync, writeFileSync, existsSync, mkdirSync, readdirSync, statSync, openSync, writeSync, closeSync, renameSync, unlinkSync} from 'node:fs';
import {join, dirname, extname, resolve} from 'node:path';
import {fileURLToPath} from 'node:url';
import {spawn} from 'node:child_process';
import {randomUUID, createHash} from 'node:crypto';
import {EnvHttpProxyAgent, fetch as fetchAsset} from 'undici';
import {z} from 'zod';
import {McpServer} from '@modelcontextprotocol/sdk/server/mcp.js';
import {StdioServerTransport} from '@modelcontextprotocol/sdk/server/stdio.js';
import {createWorkspace, cleanEnvironment, redact, appendEvidence} from './word_authoring/workspace.mjs';
import {runBl, extractText} from '../mcp/bl_runtime.mjs';
import {validateReviewEvidence} from './word_authoring/review_contract.mjs';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '../..');
const helper = join(ROOT, 'tools/dsh/word_authoring');
const ws = createWorkspace(process.env.JINKE_WORD_WORKSPACE);
const stage = process.env.JINKE_WORD_STAGE || 'making';
const python = join(ROOT, '.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python');
const runId = process.env.JINKE_WORD_RUN_ID || randomUUID();
const evidenceRoot = join(ws.root, 'evidence', runId);
mkdirSync(evidenceRoot, {recursive: true});
const ledger = join(evidenceRoot, 'tools.jsonl');
const work = ws.pathFor('output/.work', true);
mkdirSync(work, {recursive: true});
for (const part of ['temp', 'home', 'mpl']) mkdirSync(join(work, part), {recursive: true});
const env = cleanEnvironment({PYTHONIOENCODING: 'utf-8', PYTHONUTF8: '1', PYTHONDONTWRITEBYTECODE: '1',
  TEMP: join(work, 'temp'), TMP: join(work, 'temp'), TMPDIR: join(work, 'temp'),
  USERPROFILE: join(work, 'home'), HOME: join(work, 'home'), MPLCONFIGDIR: join(work, 'mpl'),
  PYTHONPATH: join(ws.root, 'output/.python-packages')});
const server = new McpServer({name: 'word-authoring', version: '1.0.0'});
const active = new Set();
const networkEnv = Object.fromEntries(['HTTP_PROXY', 'HTTPS_PROXY', 'NO_PROXY', 'http_proxy', 'https_proxy', 'no_proxy'].filter(name => process.env[name]).map(name => [name, process.env[name]]));
const assetDispatcher = new EnvHttpProxyAgent();
async function killTree(child) {
  if (!child || child.exitCode !== null) return;
  if (process.platform === 'win32') await new Promise(done => {
    const killer = spawn('taskkill', ['/PID', String(child.pid), '/T', '/F'], {windowsHide: true, stdio: 'ignore'});
    killer.once('error', done); killer.once('exit', done);
  }); else { try {process.kill(-child.pid, 'SIGKILL');} catch {try {child.kill('SIGKILL');} catch {}} }
}
async function execute(command, args, timeoutMs = 120000, trustedUserPaths = false, trustedNetwork = false) {
  const started = Date.now();
  return await new Promise((done, reject) => {
    const launchEnv = trustedUserPaths ? {...env, ...Object.fromEntries(['USERPROFILE', 'LOCALAPPDATA', 'APPDATA', 'HOMEDRIVE', 'HOMEPATH'].filter(name => process.env[name]).map(name => [name, process.env[name]]))} : env;
    if (trustedNetwork) Object.assign(launchEnv, networkEnv);
    const child = spawn(command, args, {cwd: ws.root, env: launchEnv, windowsHide: true, detached: process.platform !== 'win32', stdio: ['ignore', 'pipe', 'pipe']});
    active.add(child);
    let stdout = '', stderr = '', timedOut = false, truncated = false;
    const collect = (current, chunk) => { const next = current + chunk.toString('utf8'); if (next.length > 80000) truncated = true; return next.slice(-80000); };
    child.stdout.on('data', chunk => {stdout = collect(stdout, chunk);});
    child.stderr.on('data', chunk => {stderr = collect(stderr, chunk);});
    const timer = setTimeout(() => {timedOut = true; void killTree(child);}, Math.max(1000, Math.min(timeoutMs, 300000)));
    child.once('error', error => {clearTimeout(timer); active.delete(child); reject(error);});
    child.once('close', code => {clearTimeout(timer); active.delete(child); done({exit_code: code, timed_out: timedOut, duration_ms: Date.now() - started, stdout: redact(stdout), stderr: redact(stderr), output_truncated: truncated});});
  });
}
function evidence(name, value) {
  const path = join(evidenceRoot, `${name}-${randomUUID()}.json`);
  writeFileSync(path, JSON.stringify({...value, at: new Date().toISOString()}, null, 2));
  return ws.relative(path);
}
function recordOutputs() {
  const files = [];
  function visit(directory) {
    for (const item of readdirSync(directory, {withFileTypes: true})) {
      if (item.name.startsWith('.') || item.name === 'analysis' || files.length >= 300) continue;
      const path = ws.pathFor(ws.relative(join(directory, item.name)));
      if (item.isDirectory()) visit(path);
      else if (item.isFile()) {
        const relative = ws.relative(path), extension = extname(path).toLowerCase();
        if (!(extension === '.docx' || /\.(?:html|htm)$/.test(extension) && relative.startsWith('output/site/')
          || /\.(?:py|ipynb)$/.test(extension) && relative.startsWith('output/labs/'))) continue;
        if (!statSync(path).size) continue;
        files.push({path: relative, sha256: createHash('sha256').update(readFileSync(path)).digest('hex'), bytes: statSync(path).size});
      }
    }
  }
  visit(join(ws.root, 'output'));
  if (!files.length) return;
  const path = evidence('output-files', {tool: 'record_outputs', files});
  appendEvidence(ledger, {tool: 'record_outputs', ok: true, evidence_path: path});
}
function register(name, description, inputSchema, fn) {
  server.registerTool(name, {description, inputSchema}, async args => {
    const start = new Date().toISOString();
    try {
      const value = await fn(args);
      appendEvidence(ledger, {tool: name, start, ok: true, evidence_path: value?.evidence_path || null});
      if (value?.content) return value;
      return {content: [{type: 'text', text: JSON.stringify(value)}], structuredContent: value};
    } catch (error) {
      appendEvidence(ledger, {tool: name, start, ok: false, error: redact(error.message)});
      return {isError: true, content: [{type: 'text', text: redact(error.message)}]};
    }
  });
}

// A resumed run validates the current file hashes independently of old model claims.
recordOutputs();
const planUnits = {
  source: ['source_extract'], lesson: ['lesson_created', 'lesson_render', 'lesson_visual'],
  site: ['site_created', 'site_runtime'], labs: ['lab_created', 'lab_runtime'], review: ['review_check'],
};
register('set_work_plan', '固定本次制作的成果与检查点清单，进度由实际文件和工具证据计算。先读取确认范围与已有成果，按实际教案、网页和实验路径列清单；不能用调用次数或自报百分比代替。已有清单只读复用，不因失败重试改变分母。',
  {tasks: z.array(z.object({id: z.string().regex(/^[a-z][a-z0-9_-]{0,79}$/), group: z.enum(['source', 'lesson', 'site', 'labs', 'review']),
    unit: z.enum(Object.values(planUnits).flat()), path: z.string().optional(), check_id: z.enum(['source_coverage', 'formulas', 'word_render', 'web_runtime', 'labs_runtime']).optional()})).min(1).max(100)}, ({tasks}) => {
    const ids = new Set();
    for (const task of tasks) {
      if (ids.has(task.id) || !planUnits[task.group].includes(task.unit)) throw Error('工作清单存在重复ID或不匹配的检查类型');
      ids.add(task.id);
      if (task.path) {
        if (ws.relative(ws.pathFor(task.path)) !== task.path) throw Error('工作清单路径必须使用规范的相对路径');
        if (task.unit === 'source_extract' && task.path !== 'input/source.docx') throw Error('教材检查路径必须为 input/source.docx');
        if (task.group !== 'source' && !task.path.startsWith('output/')) throw Error('成果路径必须在output内');
        if (task.group === 'lesson' && !task.path.toLowerCase().endsWith('.docx')) throw Error('教案路径必须是DOCX');
        if (task.group === 'site' && !task.path.startsWith('output/site/')) throw Error('网页路径必须在output/site内');
        if (task.group === 'labs' && !/^output\/labs\/.+\.(?:py|ipynb)$/i.test(task.path)) throw Error('实验路径必须在output/labs内');
      }
      if (task.group === 'review' && !task.check_id) throw Error('审核检查点需要check_id');
    }
    const path = join(ws.root, 'work-plan.json');
    if (existsSync(path)) return {reused: true, plan: JSON.parse(readFileSync(path, 'utf8'))};
    const plan = {version: 1, tasks};
    writeFileSync(path, JSON.stringify(plan));
    return {plan, note: '清单只确定工作量，完成状态由程序根据实际证据核验；不代表内容已经通过审核。'};
  });

register('list_files', '列出 input、output 或 evidence 内文件。跳过依赖与缓存；返回真实相对路径。',
  {path: z.string().default('output'), recursive: z.boolean().default(false)}, ({path, recursive}) => {
    const target = ws.pathFor(path);
    const files = [];
    function visit(directory) {
      for (const item of readdirSync(directory, {withFileTypes: true})) {
        if (item.name.startsWith('.') || files.length >= 1500) continue;
        const full = ws.pathFor(ws.relative(join(directory, item.name)));
        files.push({path: ws.relative(full), type: item.isDirectory() ? 'directory' : 'file', size: item.isFile() ? statSync(full).size : null});
        if (recursive && item.isDirectory()) visit(full);
      }
    }
    visit(target); return {files, limit: 1500};
  });
register('read_text', '读取教材提取、代码、成品和工具证据；不能读取凭据或工作区外文件。大文件分段读。',
  {path: z.string(), offset: z.number().int().min(0).default(0), max_chars: z.number().int().min(1).max(80000).default(24000)}, ({path, offset, max_chars}) => {
    const content = readFileSync(ws.pathFor(path), 'utf8');
    return {path, total_chars: content.length, offset, text: content.slice(offset, offset + max_chars), more: offset + max_chars < content.length};
  });
register('write_text', '将代码或教学文件写入 output/**。input和evidence只读。不要只写生成脚本，须调用run_python实际生成成品。',
  {path: z.string(), content: z.string(), append: z.boolean().default(false)}, ({path, content, append}) => {
    const target = ws.pathFor(path, true);
    writeFileSync(target, content, {encoding: 'utf8', flag: append ? 'a' : 'w'});
    const record = {tool: 'write_text', path, bytes: statSync(target).size, sha256: createHash('sha256').update(readFileSync(target)).digest('hex')};
    return {...record, evidence_path: evidence('file-written', record)};
  });
register('read_docx', '提取实际DOCX的完整段落/表格OOXML、原生OMML公式及原始图片。文本预览不是公式还原，也不是逐式核验。可用于source.docx或成品教案。',
  {path: z.string().default('input/source.docx')}, async ({path}) => {
    if (extname(path).toLowerCase() !== '.docx') throw Error('只支持 DOCX；旧 DOC 需平台先转换');
    const destination = ws.pathFor(`output/analysis/docx_extract-${randomUUID()}`, true);
    const result = await execute(python, [join(helper, 'docx_extract.py'), ws.pathFor(path), destination]);
    const output = result.exit_code === 0 ? JSON.parse(result.stdout) : {};
    const evidence_path = evidence('docx-extraction', {tool: 'read_docx', source: path, source_sha256: createHash('sha256').update(readFileSync(ws.pathFor(path))).digest('hex'), ...result, extraction: output});
    if (result.exit_code !== 0) throw Error(result.stderr || 'DOCX提取失败');
    return {...output, path: ws.relative(output.path), evidence_path, note: '按需用read_text分段读取提取JSON/原始XML，用view_image检查原图；段号不是页码。'};
  });
register('view_image', '实际查看教材原图、网页截图或Word渲染页；返回图像，不把文件存在当视觉通过。',
  {path: z.string()}, ({path}) => {
    const type = {'.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.webp': 'image/webp', '.gif': 'image/gif'}[extname(path).toLowerCase()];
    if (!type) throw Error('图片格式不可直接查看，请用Python转换为PNG');
    const data = readFileSync(ws.pathFor(path));
    if (data.length > 16000000) throw Error('图片过大，请先裁片/缩小');
    return {content: [{type: 'image', mimeType: type, data: data.toString('base64')}]};
  });
register('inspect_image', 'DeepSeek文本模型无法接收view_image时，复用平台已登录的百炼CLI视觉模型实际读取当前工作区图片并返回观察。说明具体检查目标；观察仅辅助核验，不能冒充完整数学证明。可能产生已有百炼模型用量。',
  {path: z.string(), question: z.string().min(1).max(4000)}, async ({path, question}) => {
    const image = ws.pathFor(path);
    if (!['.png', '.jpg', '.jpeg', '.webp'].includes(extname(image).toLowerCase())) throw Error('视觉工具仅支持PNG/JPEG/WEBP');
    const model = process.env.OCR_MODEL || 'qwen3-vl-plus';
    const payload = await runBl(['vision', 'describe', '--image', image, '--prompt', '这是一页待验收的教学资料。仅报告你在图中实际看见的内容，具体指出裁切、重叠、缺字、公式符号/结构、表格或层级问题；看不清或无原件无法比较时明确说明。不要因为文件可打开就宣布全部通过。检查任务：' + question, '--model', model], 180000);
    const result = {tool: 'inspect_image', path, image_sha256: createHash('sha256').update(readFileSync(image)).digest('hex'), transport: 'existing-bailian-cli', model, observation: extractText(payload), usage: payload.usage || null};
    if (!result.observation) throw Error('百炼视觉工具未返回观察');
    return {...result, evidence_path: evidence('visual-inspection', result)};
  });
register('run_python', '实际执行 output 内Python脚本，使用平台Python＋该作业专属依赖；cwd为工作区。只允许写output，禁止读取工作区外文档/凭据、任意子进程和网络。运行证据自动保存。',
  {path: z.string(), args: z.array(z.string()).max(30).default([]), timeout_ms: z.number().int().min(1000).max(300000).default(120000)}, async ({path, args, timeout_ms}) => {
    const target = ws.pathFor(path, true);
    if (extname(target).toLowerCase() !== '.py') throw Error('只能运行 output 内的 .py');
    const result = await execute(python, ['-B', join(helper, 'python_runner.py'), ws.root, target, ...args], timeout_ms);
    recordOutputs();
    return {...result, evidence_path: evidence('python-execution', {tool: 'run_python', script: path, script_sha256: createHash('sha256').update(readFileSync(target)).digest('hex'), ...result})};
  });
register('install_python_packages', '按实际需要将可信PyPI依赖安装到本作业 output/.python-packages，不修改平台环境。只传包名或精确版本，不允许URL/路径。',
  {packages: z.array(z.string().regex(/^[A-Za-z][A-Za-z0-9_.-]*(?:==[A-Za-z0-9_.+-]+)?$/)).min(1).max(15)}, async ({packages}) => {
    const target = ws.pathFor('output/.python-packages', true);
    const result = await execute(python, ['-m', 'pip', '--isolated', 'install', '--index-url', 'https://pypi.org/simple', '--timeout', '20', '--retries', '1', '--disable-pip-version-check', '--no-input', '--target', target, ...packages], 300000, false, true);
    return {...result, evidence_path: evidence('dependency-install', {packages, ...result})};
  });
register('fetch_asset', '从可信HTTPS官方源/CDN下载静态资源或包到output（不执行）。支持Pyodide WASM与包、数学库、字体离线分发；记录URL、字节、SHA256。单文件≤256MiB，本作业累计≤1GiB。',
  {url: z.string().url(), path: z.string(), sha256: z.string().regex(/^[a-fA-F0-9]{64}$/).optional()}, async ({url, path, sha256}) => {
    const allowed = new Set(['cdn.jsdelivr.net', 'unpkg.com', 'cdnjs.cloudflare.com', 'registry.npmjs.org', 'files.pythonhosted.org', 'pypi.org', 'fonts.gstatic.com', 'fonts.googleapis.com', 'pyodide.org', 'raw.githubusercontent.com', 'github.com', 'release-assets.githubusercontent.com', 'objects.githubusercontent.com']);
    function checkUrl(value) {
      const parsed = new URL(value);
      if (parsed.protocol !== 'https:' || parsed.username || parsed.password || (parsed.port && parsed.port !== '443') || !allowed.has(parsed.hostname)) throw Error('下载仅支持列出的官方HTTPS源/CDN');
      if (parsed.hostname === 'github.com' && !parsed.pathname.startsWith('/pyodide/pyodide/releases/download/')) throw Error('GitHub仅允许Pyodide官方release资源');
      if (parsed.hostname === 'raw.githubusercontent.com' && !parsed.pathname.startsWith('/pyodide/')) throw Error('raw GitHub仅允许Pyodide官方资料');
      return parsed;
    }
    let downloaded = 0;
    for (const run of readdirSync(join(ws.root, 'evidence'), {withFileTypes: true})) if (run.isDirectory()) {
      for (const file of readdirSync(join(ws.root, 'evidence', run.name))) if (file.startsWith('asset-download-') && file.endsWith('.json')) {
        try {downloaded += JSON.parse(readFileSync(join(ws.root, 'evidence', run.name, file), 'utf8')).bytes || 0;} catch {}
      }
    }
    const target = ws.pathFor(path, true);
    if (/\.(?:exe|com|bat|cmd|ps1|msi)$/i.test(target)) throw Error('资源工具不下载系统执行文件');
    let finalUrl = checkUrl(url).href;
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 180000);
    let fd, temporary;
    try {
      let response;
      for (let redirects = 0; redirects <= 5; redirects++) {
        for (let attempt = 0; attempt < 3; attempt++) {
          try {
            response = await fetchAsset(finalUrl, {redirect: 'manual', signal: controller.signal, dispatcher: assetDispatcher});
            if (attempt < 2 && [408, 429, 500, 502, 503, 504].includes(response.status)) {await response.body?.cancel(); continue;}
            break;
          } catch (error) {
            if (attempt < 2 && !controller.signal.aborted) continue;
            const code = String(error.cause?.code || error.code || 'NETWORK_ERROR').replace(/[^A-Z0-9_]/g, '').slice(0, 60);
            throw Error(`资源下载连接失败（${code || 'NETWORK_ERROR'}），请重试官方允许的资源地址`);
          }
        }
        if (![301, 302, 303, 307, 308].includes(response.status)) break;
        const location = response.headers.get('location');
        await response.body?.cancel();
        if (!location || redirects === 5) throw Error('下载重定向过多或缺少地址');
        finalUrl = checkUrl(new URL(location, finalUrl).href).href;
      }
      if (!response.ok || !response.body) throw Error(`资源下载HTTP ${response.status}`);
      const declared = Number(response.headers.get('content-length') || 0);
      if (declared > 256 * 1024 * 1024 || downloaded + declared > 1024 * 1024 * 1024) throw Error('下载超过作业资源大小限制');
      temporary = ws.pathFor(path + '.download-' + randomUUID(), true);
      fd = openSync(temporary, 'wx');
      const digest = createHash('sha256');
      let bytes = 0;
      for await (const chunk of response.body) {
        bytes += chunk.length;
        if (bytes > 256 * 1024 * 1024 || downloaded + bytes > 1024 * 1024 * 1024) {controller.abort(); throw Error('下载超过作业资源大小限制');}
        writeSync(fd, chunk); digest.update(chunk);
      }
      closeSync(fd); fd = undefined;
      const hash = digest.digest('hex');
      if (sha256 && hash !== sha256.toLowerCase()) throw Error('资源SHA256不匹配');
      renameSync(temporary, target); temporary = undefined;
      const result = {path, url, final_url: finalUrl, bytes, sha256: hash, content_type: response.headers.get('content-type')};
      return {...result, evidence_path: evidence('asset-download', result)};
    } finally {
      clearTimeout(timer); if (fd !== undefined) closeSync(fd); if (temporary && existsSync(temporary)) unlinkSync(temporary);
    }
  });
register('check_site', '用全新Edge浏览器真实打开output/site；本地HTTP与外网隔离。可点击、填值、执行页面断言、截图。自动保存执行证据。只有实际执行的场景可声明通过。',
  {entry: z.string().default('index.html'), steps: z.array(z.object({action: z.enum(['click', 'fill', 'wait_for', 'evaluate', 'wait', 'screenshot']), selector: z.string().optional(), value: z.string().optional(), expect: z.unknown().optional(), milliseconds: z.number().int().optional(), timeout_ms: z.number().int().optional()})).max(80).default([]), width: z.number().int().min(320).max(2560).default(1440), height: z.number().int().min(480).max(2560).default(1000)}, async args => {
    ws.pathFor('output/site/' + args.entry);
    const execution = await execute(python, [join(helper, 'browser_check.py'), ws.root, JSON.stringify(args)], 300000, true);
    const result = execution.exit_code === 0 ? JSON.parse(execution.stdout) : {passed: false, ...execution};
    const siteHashes = {};
    function hashSite(directory) {
      if (!existsSync(directory)) return;
      for (const item of readdirSync(directory, {withFileTypes: true})) {
        if (item.name.startsWith('.')) continue;
        const path = ws.pathFor(ws.relative(join(directory, item.name)));
        if (item.isDirectory()) hashSite(path);
        else if (item.isFile()) siteHashes[ws.relative(path).slice('output/site/'.length)] = createHash('sha256').update(readFileSync(path)).digest('hex');
      }
    }
    hashSite(join(ws.root, 'output/site'));
    return {...result, evidence_path: evidence('browser-check', {tool: 'check_site', ...result, site_hashes: siteHashes})};
  });
register('render_docx', '调用本机Microsoft Word实际只读导出PDF，再用pypdfium2+Pillow或PyMuPDF渲染全部页面。缺少时install_python_packages安装前两项。返回实际结果；须inspect_image逐页查看，导出成功不等于排版审核通过。',
  {path: z.string()}, async ({path}) => {
    const source = ws.pathFor(path);
    if (extname(source).toLowerCase() !== '.docx') throw Error('只支持 DOCX');
    const destination = ws.pathFor('output/analysis/word_render/' + randomUUID(), true);
    mkdirSync(destination, {recursive: true});
    const pdf = join(destination, 'document.pdf');
    if (process.platform !== 'win32') return {exported: false, evidence_path: evidence('word-render', {source: path, exported: false, reason: 'Microsoft Word renderer requires Windows'})};
    const rendered = await execute('powershell.exe', ['-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-File', join(helper, 'render_word.ps1'), '-SourcePath', source, '-PdfPath', pdf], 180000, true);
    let result;
    try {result = JSON.parse(rendered.stdout.trim());} catch {result = {exported: false, error: rendered.stderr || rendered.stdout};}
    if (result.exported && existsSync(pdf)) {
      const pages = await execute(python, [join(helper, 'render_pages.py'), ws.root, pdf, join(destination, 'pages')], 180000);
      try {
        result.page_render = JSON.parse(pages.stdout);
        for (const page of result.page_render.pages || []) page.image = ws.relative(page.image);
      } catch {result.page_render = {rendered: false, error: pages.stderr};}
      result.pdf = ws.relative(pdf);
    }
    return {...result, evidence_path: evidence('word-render', {tool: 'render_docx', source: path, source_sha256: createHash('sha256').update(readFileSync(source)).digest('hex'), ...result})};
  });
register('report_progress', '更新当前阶段的真实进度说明，不伪造完成百分比。',
  {detail: z.string().min(1).max(1200)}, ({detail}) => {
    const value = {detail, updated_at: new Date().toISOString()};
    writeFileSync(join(ws.root, 'progress.json'), JSON.stringify(value)); return value;
  });

const artifacts = z.array(z.object({kind: z.enum(['lesson', 'site', 'labs', 'readme', 'report']), path: z.string().min(1)}));
const reviewResult = z.object({verdict: z.enum(['pass', 'revise']), summary: z.string(), issues: z.array(z.object({id: z.string(), severity: z.enum(['error', 'warning']), message: z.string(), paths: z.array(z.string()).default([])})),
  checks: z.array(z.object({id: z.string(), name: z.string().optional(), status: z.enum(['passed', 'failed', 'not_verified']), required: z.boolean(), evidence: z.string(), evidence_path: z.string().optional()})), limitations: z.array(z.string())});
const makingResult = z.object({summary: z.string(), artifacts, limitations: z.array(z.string())});
register('submit_result', '提交本阶段结果元数据。审核evidence_path严格映射：source_coverage/formulas=read_docx(input/source.docx)，word_render=render_docx(已提交Word教案)，web_runtime=check_site，labs_runtime=run_python(已提交实验)。inspect_image只作Word逐页旁证。路径错会给具体错误，请只纠正metadata后重新提交，不重做正确成品。未测不能pass。',
  {result: z.record(z.string(), z.unknown())}, ({result}) => {
    const parsed = (['reviewing', 'rechecking'].includes(stage) ? reviewResult : makingResult).parse(result);
    if ('artifacts' in parsed) {
      for (const artifact of parsed.artifacts) {
        if (artifact.path.startsWith('output/')) throw Error('artifact.path应相对output，不含output前缀');
        const path = ws.pathFor('output/' + artifact.path);
        if (!existsSync(path) || (statSync(path).isFile() && !statSync(path).size)) throw Error('实际成品不存在或为空：' + artifact.path);
      }
      for (const kind of ['lesson', 'site', 'labs']) if (!parsed.artifacts.some(row => row.kind === kind)) throw Error('缺少必交成果：' + kind);
    } else {
      const required = ['source_coverage', 'formulas', 'word_render', 'web_runtime', 'labs_runtime'];
      if (parsed.verdict === 'pass') {
        if (parsed.issues.some(row => row.severity === 'error')) throw Error('存在error问题不能通过');
        for (const id of required) {
          const check = parsed.checks.find(row => row.id === id);
          if (!check || !check.required || check.status !== 'passed' || !check.evidence_path) throw Error('必检项未实际通过：' + id);
          const target = ws.pathFor(check.evidence_path);
          if (!check.evidence_path.startsWith('evidence/') || !existsSync(target) || !statSync(target).size) throw Error('缺少工具证据：' + id);
        }
        validateReviewEvidence(ws, parsed);
      }
    }
    writeFileSync(process.env.JINKE_WORD_RESULT, JSON.stringify(parsed));
    return {accepted: true, evidence_path: evidence('submission', {tool: 'submit_result', stage, result: parsed})};
  });

for (const signal of ['SIGTERM', 'SIGINT']) process.on(signal, async () => {await Promise.allSettled([...active].map(killTree)); process.exit(2);});
process.stdin.on('end', () => {void Promise.allSettled([...active].map(killTree));});
await server.connect(new StdioServerTransport());
