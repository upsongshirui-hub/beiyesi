/** Word authoring tools. Credentials/configuration are never part of this server. */
import {realpathSync, readFileSync, writeFileSync, existsSync, mkdirSync, readdirSync, statSync, openSync, writeSync, closeSync, renameSync, unlinkSync, copyFileSync} from 'node:fs';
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
import {createEvidenceReuse, hashInspectionQuestion, hashSiteRequest, stableHash} from './word_authoring/evidence_reuse.mjs';
import {createSharedCache} from './word_authoring/shared_cache.mjs';
import {createPackageInstaller} from './word_authoring/package_cache.mjs';
import {wordPython, helperRuntimeEnvironment} from './word_authoring/platform_runtime.mjs';
import {killProcessTree as killTree} from './word_authoring/process_tree.mjs';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '../..');
const helper = join(ROOT, 'tools/dsh/word_authoring');
const ws = createWorkspace(process.env.JINKE_WORD_WORKSPACE);
const stage = process.env.JINKE_WORD_STAGE || 'making';
const reuse = createEvidenceReuse({ws, stage});
const python = wordPython(ROOT);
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
// ECS mounts its private data through this deployment-owned link. Resolve only that
// base; shared_cache still rejects links at/below the cache and in explicit paths.
const dataDir = join(ROOT, 'backend/data');
const cacheRoot = process.env.JINKE_WORD_CACHE_DIR
  ? resolve(process.env.JINKE_WORD_CACHE_DIR)
  : join(existsSync(dataDir) ? realpathSync(dataDir) : dataDir, 'word-authoring-cache');
const sharedCache = createSharedCache(cacheRoot);
const packageInstaller = createPackageInstaller({ws, cache: sharedCache, cacheRoot, python, execute});
async function execute(command, args, timeoutMs = 120000, trustedUserPaths = false, trustedNetwork = false, runtimeHelper = false) {
  const started = Date.now();
  return await new Promise((done, reject) => {
    const launchEnv = {...env, ...(trustedUserPaths ? Object.fromEntries(['USERPROFILE', 'LOCALAPPDATA', 'APPDATA', 'HOMEDRIVE', 'HOMEPATH'].filter(name => process.env[name]).map(name => [name, process.env[name]])) : {}), ...(runtimeHelper ? helperRuntimeEnvironment() : {})};
    if (trustedNetwork) Object.assign(launchEnv, networkEnv);
    const child = spawn(command, args, {cwd: ws.root, env: launchEnv, windowsHide: true, detached: process.platform !== 'win32', stdio: ['ignore', 'pipe', 'pipe']});
    active.add(child);
    let stdout = '', stderr = '', timedOut = false, truncated = false;
    const stdoutLimit = runtimeHelper ? 262144 : 80000;
    const collect = (current, chunk, limit = 80000) => { const next = current + chunk.toString('utf8'); if (next.length > limit) truncated = true; return next.slice(-limit); };
    child.stdout.on('data', chunk => {stdout = collect(stdout, chunk, stdoutLimit);});
    child.stderr.on('data', chunk => {stderr = collect(stderr, chunk, 80000);});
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
// Timing diagnostics only: the target path (never file content or questions) and
// elapsed time let exported ledgers separate repeated reads and slow tools.
function ledgerTarget(args) {
  const path = args && typeof args === 'object' ? (args.path ?? args.entry) : undefined;
  return typeof path === 'string' && path.length <= 300 ? {target: path} : {};
}
async function invokeTool(name, fn, args) {
  const start = new Date().toISOString(), began = Date.now();
  try {
    const value = await fn(args);
    appendEvidence(ledger, {tool: name, start, ok: true, evidence_path: value?.evidence_path || null, reused: value?.reused === true, duration_ms: Date.now() - began, ...ledgerTarget(args)});
    return value;
  } catch (error) {
    appendEvidence(ledger, {tool: name, start, ok: false, error: redact(error.message), duration_ms: Date.now() - began, ...ledgerTarget(args)});
    throw error;
  }
}
function register(name, description, inputSchema, fn) {
  server.registerTool(name, {description, inputSchema}, async args => {
    try {
      const value = await invokeTool(name, fn, args);
      if (value?.content) return value;
      return {content: [{type: 'text', text: JSON.stringify(value)}], structuredContent: value};
    } catch (error) {return {isError: true, content: [{type: 'text', text: redact(error.message)}]};}
  });
}
function hashesUnder(directory) {
  const hashes = {};
  function visit(folder) {
    for (const item of readdirSync(folder, {withFileTypes: true})) {
      const path = ws.pathFor(ws.relative(join(folder, item.name)));
      if (item.isDirectory()) visit(path);
      else if (item.isFile()) hashes[ws.relative(path)] = createHash('sha256').update(readFileSync(path)).digest('hex');
    }
  }
  visit(directory); return hashes;
}
function pythonView(result) {
  const max = 10000, {stdout = '', stderr = '', ...rest} = result;
  return {...rest, stdout: stdout.slice(-max), stderr: stderr.slice(-max),
    output_excerpted: stdout.length > max || stderr.length > max,
    ...(stdout.length > max || stderr.length > max ? {note: '这里只返回末尾输出摘录；完整stdout/stderr保存在evidence_path，用read_text分段读取。'} : {})};
}
function inspectionView(result, max = 6000) {
  return {...result, observation: result.observation.slice(0, max), more: result.observation.length > max};
}
function renderView(result) {
  const {page_hashes, layout, ...rest} = result;
  return {...rest, ...(result.page_render ? {page_render: {...result.page_render, pages: (result.page_render.pages || []).map(({page, image}) => ({page, image}))}} : {}),
    ...(layout ? {layout: {...layout, text_area: undefined, findings: (layout.findings || []).slice(0, 20)}} : {}),
    page_hash_count: Object.keys(page_hashes || {}).length};
}
function siteView(result) {
  const {site_hashes, body_text, ...rest} = result;
  return {...rest, site_file_count: Object.keys(site_hashes || {}).length,
    ...(typeof body_text === 'string' ? {body_text_chars: body_text.length} : {}),
    note: '运行结果的完整正文、依赖哈希及步骤详情保存在evidence_path；按需read_text分段读取。'};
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
    const path = join(ws.root, 'work-plan.json');
    if (existsSync(path)) return {reused: true, plan: JSON.parse(readFileSync(path, 'utf8'))};
    const ids = new Set();
    for (const task of tasks) {
      if (ids.has(task.id) || !planUnits[task.group].includes(task.unit)) throw Error('工作清单存在重复ID或不匹配的检查类型');
      ids.add(task.id);
      if (task.path) {
        if (task.path.includes('\\') || ws.relative(ws.pathFor(task.path)) !== task.path) throw Error('工作清单路径必须使用规范的相对路径');
        if (task.unit === 'source_extract' && task.path !== 'input/source.docx') throw Error('教材检查路径必须为 input/source.docx');
        if (task.group !== 'source' && !task.path.startsWith('output/')) throw Error('成果路径必须在output内');
        if (task.group === 'lesson' && !task.path.toLowerCase().endsWith('.docx')) throw Error('教案路径必须是DOCX');
        if (task.group === 'site' && !task.path.startsWith('output/site/')) throw Error('网页路径必须在output/site内');
        if (task.group === 'labs' && !/^output\/labs\/.+\.(?:py|ipynb)$/i.test(task.path)) throw Error('实验路径必须在output/labs内');
      }
      if (task.group === 'review' && !task.check_id) throw Error('审核检查点需要check_id');
    }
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
register('read_selection_blocks', '按block_id读取教师已选范围中必要的完整原始块（含公式和富文本结构）。默认任务内联精简内容，只有核对原始结构时才读取；不得读取未选章节。',
  {block_ids: z.array(z.string().min(1).max(200)).min(1).max(12)}, ({block_ids}) => {
    if (new Set(block_ids).size !== block_ids.length) throw Error('block_id不能重复');
    const context = JSON.parse(readFileSync(ws.pathFor('input/context.json'), 'utf8'));
    const selected = Array.isArray(context.selected_blocks) ? context.selected_blocks : [];
    const blocks = block_ids.map(id => {
      const block = selected.find(row => String(row.block_id ?? row.id ?? '') === id);
      if (!block) throw Error('block_id不属于教师所选范围：' + id);
      return block;
    });
    const result = {blocks, note: '仅返回已确认范围的原始块，块号不等于页码。'};
    if (JSON.stringify(result).length > 160000) throw Error('原始结构超过160000字符，请减少block_ids分批读取；不会截断公式或XML');
    return result;
  });
function performWriteText({path, content, append = false}) {
  const target = ws.pathFor(path, true);
  writeFileSync(target, content, {encoding: 'utf8', flag: append ? 'a' : 'w'});
  const record = {tool: 'write_text', path: ws.relative(target), bytes: statSync(target).size, sha256: createHash('sha256').update(readFileSync(target)).digest('hex')};
  return {...record, evidence_path: evidence('file-written', record)};
}
register('write_text', '将代码或教学文件写入 output/**。input和evidence只读。不要只写生成脚本，须调用run_python实际生成成品。',
  {path: z.string(), content: z.string(), append: z.boolean().default(false)}, performWriteText);
register('read_docx', '提取实际DOCX的完整段落/表格OOXML、原生OMML公式及原始图片。文本预览不是公式还原，也不是逐式核验。可用于source.docx或成品教案。',
  {path: z.string().default('input/source.docx')}, async ({path}) => {
    if (extname(path).toLowerCase() !== '.docx') throw Error('只支持 DOCX；旧 DOC 需平台先转换');
    ws.pathFor(path);
    const prior = reuse.findReadDocx(path); if (prior) return prior;
    const source_sha256 = createHash('sha256').update(readFileSync(ws.pathFor(path))).digest('hex');
    const destination = ws.pathFor(`output/analysis/docx_extract-${randomUUID()}`, true);
    const result = await execute(python, [join(helper, 'docx_extract.py'), ws.pathFor(path), destination]);
    const output = result.exit_code === 0 ? JSON.parse(result.stdout) : {};
    if (createHash('sha256').update(readFileSync(ws.pathFor(path))).digest('hex') !== source_sha256) throw Error('DOCX提取期间源文件发生变化，请对当前文件重新提取');
    const extraction_hashes = result.exit_code === 0 ? hashesUnder(destination) : {};
    const evidence_path = evidence('docx-extraction', {tool: 'read_docx', source: path, source_sha256, ...result, extraction: output, extraction_hashes});
    if (result.exit_code !== 0) throw Error(result.stderr || 'DOCX提取失败');
    const image_map = Array.isArray(output.image_map)
      ? output.image_map.map(row => ({...row, path: row.path ? ws.relative(row.path) : row.path}))
      : undefined;
    return {...output, ...(image_map ? {image_map} : {}), path: ws.relative(output.path), evidence_path, note: '按需用read_text分段读取提取JSON/原始XML；image_map给出各原图（含学者照片与教材配图）的提取路径和上下文，可将选区原图复制到output/site/assets/img供网页真实展示；段号不是页码。'};
  });
register('view_image', '实际查看教材原图、网页截图或Word渲染页；返回图像，不把文件存在当视觉通过。',
  {path: z.string()}, ({path}) => {
    const type = {'.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.webp': 'image/webp', '.gif': 'image/gif'}[extname(path).toLowerCase()];
    if (!type) throw Error('图片格式不可直接查看，请用Python转换为PNG');
    const data = readFileSync(ws.pathFor(path));
    if (data.length > 16000000) throw Error('图片过大，请先裁片/缩小');
    return {content: [{type: 'image', mimeType: type, data: data.toString('base64')}]};
  });
const defaultInspectionQuestion = '检查本页文字/表格/公式是否裁切、重叠、越界、缺字或异常空白；只报告实际观察，无法确认处说明。';
export async function performInspection({path, question = defaultInspectionQuestion}, {timeoutMs = 180000} = {}) {
    const image = ws.pathFor(path);
    if (!['.png', '.jpg', '.jpeg', '.webp'].includes(extname(image).toLowerCase())) throw Error('视觉工具仅支持PNG/JPEG/WEBP');
    const model = process.env.OCR_MODEL || 'qwen3-vl-plus';
    const prior = reuse.findInspection(path, question, model);
    if (prior?.same_path === false) {
      // Same PNG bytes under a new render folder: bind the real earlier observation
      // to this page path, recording where it came from. No new vision call.
      const {evidence_path: reused_from, at: observed_at, same_path, reused, ...observed} = prior;
      const result = {...observed, path, usage: null, reused_from, observed_at};
      return {...result, evidence_path: evidence('visual-inspection', result), reused: true};
    }
    if (prior) return prior;
    const image_sha256 = createHash('sha256').update(readFileSync(image)).digest('hex');
    const blArgs = ['vision', 'describe', '--image', image, '--prompt', '这是一页待验收的教学资料。仅报告你在图中实际看见的内容，具体指出裁切、重叠、缺字、公式符号/结构、表格或层级问题；看不清或无原件无法比较时明确说明。不要因为文件可打开就宣布全部通过。检查任务：' + question, '--model', model];
    let payload;
    for (let attempt = 0; attempt < 3; attempt++) {
      try {
        payload = await runBl(blArgs, timeoutMs);
        break;
      } catch (err) {
        const msg = String(err?.message || err);
        if (attempt < 2 && /ECONNRESET|ETIMEDOUT|EAI_AGAIN|timeout|socket|没有返回 JSON/i.test(msg)) {
          await new Promise(done => setTimeout(done, 1500 * (attempt + 1)));
          continue;
        }
        throw err;
      }
    }
    if (createHash('sha256').update(readFileSync(image)).digest('hex') !== image_sha256) throw Error('视觉检查期间图片发生变化，旧观察不能绑定新图片，请重检当前图片');
    const result = {tool: 'inspect_image', path, image_sha256, question_sha256: hashInspectionQuestion(question), transport: 'existing-bailian-cli', model, observation: extractText(payload), usage: payload.usage || null};
    if (!result.observation) throw Error('百炼视觉工具未返回观察');
    return {...result, evidence_path: evidence('visual-inspection', result)};
}
register('inspect_image', 'DeepSeek文本模型无法接收view_image时，复用平台已登录的百炼CLI视觉模型实际读取当前工作区图片并返回观察。相同图片、问题及模型复用真实观察，观察只辅助核验。可能产生已有百炼模型用量。',
  {path: z.string(), question: z.string().min(1).max(4000).default(defaultInspectionQuestion)}, async args => inspectionView(await performInspection(args)));
const visionConcurrency = Math.max(1, Math.min(6, Number.parseInt(process.env.JINKE_WORD_VISION_CONCURRENCY || '4', 10) || 4));
register('inspect_images', `批量逐页视觉检查，最多30页、实际并行${visionConcurrency}页。每页固定使用同一基础排版检查问题（裁切、重叠、越界、缺字、异常空白），因此制作、审核、修订、复核之间对同一页面字节可复用真实观察；重新渲染后内容未变的页面也会复用。需要额外核对某页公式、复杂表格或上一轮问题时，在该页填写focus，会另做一次针对性观察；不要给每页都写focus。每页单独保存inspect_image证据，返回精简观察，完整内容可read_text(evidence_path)。逐页错误不代表通过；仍须独立判断内容质量。`,
  {images: z.array(z.object({path: z.string(), question: z.string().min(1).max(4000).optional(), focus: z.string().min(1).max(4000).optional()})).min(1).max(30)}, async ({images}) => {
    // A duplicate request cannot race itself into two paid calls.
    const keys = images.map(item => item.path);
    if (new Set(keys).size !== keys.length) throw Error('批量视觉检查包含重复图片');
    for (const item of images) ws.pathFor(item.path);
    const jobs = images.flatMap((item, index) => [{index, kind: 'base', args: {path: item.path, question: item.question ?? defaultInspectionQuestion}},
      ...(item.focus && item.focus !== (item.question ?? defaultInspectionQuestion) ? [{index, kind: 'focus', args: {path: item.path, question: item.focus}}] : [])]);
    const results = images.map(item => ({path: item.path})), maxObservation = Math.min(1600, Math.floor(18000 / jobs.length));
    let next = 0;
    async function worker() {
      while (next < jobs.length) {
        const {index, kind, args} = jobs[next++];
        try {
          const result = await invokeTool('inspect_image', item => performInspection(item, {timeoutMs: 120000}), args);
          const view = {evidence_path: result.evidence_path, reused: result.reused === true,
            observation: result.observation.slice(0, maxObservation), more: result.observation.length > maxObservation};
          if (kind === 'base') Object.assign(results[index], view);
          else results[index].focus = view;
        } catch (error) {
          if (kind === 'base') results[index].error = redact(error.message);
          else results[index].focus = {error: redact(error.message)};
        }
      }
    }
    await Promise.all(Array.from({length: Math.min(visionConcurrency, jobs.length)}, worker));
    return {results, observed: results.filter(row => row.evidence_path).length, failed: results.filter(row => row.error || row.focus?.error).length,
      reused: results.filter(row => row.reused).length,
      note: '这是逐页真实观察记录，不是内容审核通过结论。reused表示同一页面字节、同一问题和同一视觉模型已有真实观察。被截断的完整观察保存在对应evidence_path。'};
  });
async function performRunPython({path, args = [], timeout_ms = 120000}) {
  const target = ws.pathFor(path, true);
  if (extname(target).toLowerCase() !== '.py') throw Error('只能运行 output 内的 .py');
  const result = await execute(python, ['-B', join(helper, 'python_runner.py'), ws.root, target, ...args], timeout_ms);
  recordOutputs();
  return {...result, evidence_path: evidence('python-execution', {tool: 'run_python', script: path, script_sha256: createHash('sha256').update(readFileSync(target)).digest('hex'), ...result})};
}
const runPythonSchema = {path: z.string(), args: z.array(z.string()).max(30).default([]), timeout_ms: z.number().int().min(1000).max(300000).default(120000)};
register('run_python', '实际执行 output 内Python脚本，使用平台Python＋该作业专属依赖；cwd为工作区。只允许写output，禁止读取工作区外文档/凭据、任意子进程和网络。运行证据自动保存。',
  runPythonSchema, async args => pythonView(await performRunPython(args)));
register('write_files_and_run', '一次写入1至30个output文本文件，再按需真实运行一个output Python脚本。用于批量创建资源并执行生成脚本，减少模型往返。input与evidence仍只读；每个文件和Python执行均有独立真实证据，不把写脚本当成成品。',
  {files: z.array(z.object({path: z.string(), content: z.string(), append: z.boolean().default(false)})).min(1).max(30), run: z.object(runPythonSchema).optional()}, async ({files, run}) => {
    const targets = files.map(file => ws.relative(ws.pathFor(file.path, true)));
    if (new Set(targets).size !== targets.length) throw Error('批量写入不能重复目标文件');
    if (files.reduce((sum, file) => sum + Buffer.byteLength(file.content, 'utf8'), 0) > 4 * 1024 * 1024) throw Error('批量文本超过4MiB，请分批写入');
    if (run) {
      const target = ws.pathFor(run.path, true);
      if (extname(target).toLowerCase() !== '.py') throw Error('只能运行 output 内的 .py');
    }
    const written = [];
    for (const file of files) written.push(await invokeTool('write_text', performWriteText, file));
    const execution = run ? pythonView(await invokeTool('run_python', performRunPython, run)) : null;
    return {files: written, execution, note: 'execution.exit_code和成品真实文件决定是否执行成功，不能仅以工具返回成功宣称制作通过。'};
  });
register('install_python_packages', '按实际需要将可信PyPI依赖安装到本作业 output/.python-packages，不修改平台环境。只传包名或精确版本，不允许URL/路径。',
  {packages: z.array(z.string().regex(/^[A-Za-z][A-Za-z0-9_.-]*(?:==[A-Za-z0-9_.+-]+)?$/)).min(1).max(15)}, async ({packages}) => {
    const result = await packageInstaller.install(packages);
    return pythonView({...result, evidence_path: evidence('dependency-install', {tool: 'install_python_packages', packages, ...result})});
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
    const cached = sharedCache.asset(finalUrl, sha256 || null);
    if (cached) {
      checkUrl(cached.final_url);
      if (cached.bytes > 256 * 1024 * 1024 || downloaded + cached.bytes > 1024 * 1024 * 1024) throw Error('下载超过作业资源大小限制');
      const temporary = ws.pathFor(path + '.cache-' + randomUUID(), true);
      try {
        copyFileSync(cached.path, temporary);
        const actual = createHash('sha256').update(readFileSync(temporary)).digest('hex');
        if (actual !== cached.sha256) throw Error('共享资源复制校验失败');
        renameSync(temporary, target);
      } finally {if (existsSync(temporary)) unlinkSync(temporary);}
      const result = {path, url, final_url: cached.final_url, bytes: cached.bytes, sha256: cached.sha256, content_type: cached.content_type, cache_hit: true};
      return {...result, evidence_path: evidence('asset-download', result)};
    }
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
      const result = {path, url, final_url: finalUrl, bytes, sha256: hash, content_type: response.headers.get('content-type'), cache_hit: false};
      try {sharedCache.saveAsset(checkUrl(url).href, {...result, path: target});} catch { /* A cache failure must not discard a verified downloaded resource. */ }
      return {...result, evidence_path: evidence('asset-download', result)};
    } finally {
      clearTimeout(timer); if (fd !== undefined) closeSync(fd); if (temporary && existsSync(temporary)) unlinkSync(temporary);
    }
  });
const activityKit = join(helper, 'site_kit');
register('install_activity_kit', '把平台的教学活动与本地GSAP/ECharts动效图表小组件复制到output/site/assets（activity-kit.{js,css}、motion-kit.{js,css}、vendor/gsap.min.js、vendor/echarts.min.js）。ActivityKit管活动状态（predictReveal/stepper/explore/reset/rng）；MotionKit v3 提供智商博学浅色清爽风离线 ECharts 图表(MotionKit.chart，自带60fps补间与悬停Tooltip)、通用SVG悬停标注(MotionKit.tooltip / ctx.bindTip)、从左至右缓出知识图谱(MotionKit.knowledgeGraph)、持久化坐标系与丝滑滑块(MotionKit.frame/slider/seg)、场景与公式动图(.mk-scene/.mk-formula)、[data-reveal]与prefers-reduced-motion降级及三行教学读数(MotionKit.readout)。计算、图形与反馈仍按教材自己写。check_site会按契约自动核对活动、390px手机布局与reduced-motion降级。with_python_rng=true时另返回与ActivityKit.rng/gauss逐位一致的Python函数源码。',
  {with_python_rng: z.boolean().default(false), with_motion: z.boolean().default(true)}, ({with_python_rng, with_motion}) => {
    const copies = [['activity-kit.js', 'output/site/assets/js/activity-kit.js'], ['activity-kit.css', 'output/site/assets/css/activity-kit.css']];
    if (with_motion) {
      copies.push(
        ['gsap.min.js', 'output/site/assets/vendor/gsap.min.js'],
        ['echarts.min.js', 'output/site/assets/vendor/echarts.min.js'],
        ['motion-kit.js', 'output/site/assets/js/motion-kit.js'],
        ['motion-kit.css', 'output/site/assets/css/motion-kit.css'],
      );
    }
    const files = copies.map(([name, target]) => {
      const destination = ws.pathFor(target, true);
      mkdirSync(dirname(destination), {recursive: true});
      copyFileSync(join(activityKit, name), destination);
      return {path: target, sha256: createHash('sha256').update(readFileSync(destination)).digest('hex')};
    });
    const header = readFileSync(join(activityKit, 'activity-kit.js'), 'utf8').match(/^\/\*[\s\S]*?\*\//)[0];
    const motion_contract = with_motion ? readFileSync(join(activityKit, 'motion-kit.js'), 'utf8').match(/^\/\*[\s\S]*?\*\//)[0] : undefined;
    recordOutputs();
    return {files, contract: header, ...(motion_contract ? {motion_contract} : {}), ...(with_python_rng ? {python_rng_source: readFileSync(join(activityKit, 'rng_reference.py'), 'utf8')} : {}), usage: '页面依次引入 assets/css/activity-kit.css、assets/css/motion-kit.css、assets/vendor/gsap.min.js、assets/vendor/echarts.min.js、assets/js/activity-kit.js、assets/js/motion-kit.js，再写各活动与场景脚本。统计/曲线/散点/柱图交互优先用 MotionKit.chart(host, option) 并在滑块拖动时调 .update(patch) 实现60fps丝滑过渡与自动悬停Tooltip；GSAP场景/公式动图内用 ctx.bindTip(el, htmlFn) 绑定点/线悬停标注；知识图谱用 MotionKit.knowledgeGraph(host, {nodes, edges}) 实现从左至右缓出描边动效。'};
  });
register('check_site', '用服务配置的全新Chromium/Edge浏览器真实打开output/site；本地HTTP与外网隔离。可点击、填值、执行页面断言、截图。自动保存执行证据。只有实际执行的场景可声明通过。每次还会在新页面按data-activity契约自动走查各活动（提交前证据隐藏、判断后才能提交、提交后锁定、单步/探索有变化、重置回基准）、检查390px手机宽度与prefers-reduced-motion降级，结果在activity_audit，errors会使检查不通过。同一未变动网页若已通过同版本activity_audit，将仅复跑本次steps并复用已验证的activity_audit；网页或静态资源改动后自动完整重走查。',
  {entry: z.string().default('index.html'), steps: z.array(z.object({action: z.enum(['click', 'fill', 'wait_for', 'evaluate', 'wait', 'screenshot']), selector: z.string().optional(), value: z.string().optional(), expect: z.unknown().optional(), milliseconds: z.number().int().optional(), timeout_ms: z.number().int().optional()})).max(80).default([]), width: z.number().int().min(320).max(2560).default(1440), height: z.number().int().min(480).max(2560).default(1000)}, async args => {
    ws.pathFor('output/site/' + args.entry);
    const prior = reuse.findSite(args); if (prior) return siteView(prior);
    function captureSite() {
      const visible = {}, all = {};
      let hidden = false;
      function visit(directory, hiddenParent = false) {
        if (!existsSync(directory)) return;
        for (const item of readdirSync(directory, {withFileTypes: true})) {
          const hiddenItem = hiddenParent || item.name.startsWith('.');
          hidden ||= hiddenItem;
          const path = ws.pathFor(ws.relative(join(directory, item.name)));
          if (item.isDirectory()) visit(path, hiddenItem);
          else if (item.isFile()) {
            const relative = ws.relative(path).slice('output/site/'.length), sha256 = createHash('sha256').update(readFileSync(path)).digest('hex');
            all[relative] = sha256; if (!hiddenItem) visible[relative] = sha256;
          } else throw Error('网页包含不支持的文件类型');
        }
      }
      visit(join(ws.root, 'output/site')); return {visible, all, hidden};
    }
    const before = captureSite();
    const reusableAudit = !before.hidden ? reuse.findSiteActivityAudit(args.entry, before.visible) : null;
    const browserArgs = reusableAudit ? {...args, skip_activity_audit: true} : args;
    const execution = await execute(python, [join(helper, 'browser_check.py'), ws.root, JSON.stringify(browserArgs)], 300000, true, false, true);
    const result = execution.exit_code === 0 ? JSON.parse(execution.stdout) : {passed: false, ...execution};
    if (reusableAudit && result.activity_audit?.skipped_for_reuse === true) {
      result.activity_audit = {...reusableAudit.audit, reused: true, reused_from: reusableAudit.evidence_path};
    }
    const after = captureSite();
    if (stableHash(before.all) !== stableHash(after.all)) throw Error('浏览器检查期间网页或资源发生变化，旧运行结果不能绑定新文件，请重新检查');
    const screenshot_hashes = Object.fromEntries((result.screenshots || []).map(image => {
      const path = ws.pathFor(image); return [image, createHash('sha256').update(readFileSync(path)).digest('hex')];
    }));
    const record = {tool: 'check_site', ...result, site_hashes: after.visible, request: args, request_sha256: hashSiteRequest(args), screenshot_hashes,
      reuse_disabled: before.hidden || after.hidden};
    return siteView({...record, evidence_path: evidence('browser-check', record)});
  });
register('render_docx', '使用服务配置的Microsoft Word或LibreOffice Writer实际只读导出PDF，再用pypdfium2+Pillow或PyMuPDF渲染全部页面。缺少时install_python_packages安装前两项。返回实际结果；须inspect_image逐页查看，导出成功不等于排版审核通过。同时返回layout：页面墨迹相对版心、表格（含Word会按单元格宽度撑开的表）和图片宽度的客观测量，findings非空时应先修正再重新渲染。',
  {path: z.string()}, async ({path}) => {
    const source = ws.pathFor(path);
    if (extname(source).toLowerCase() !== '.docx') throw Error('只支持 DOCX');
    const prior = reuse.findRender(path); if (prior) return renderView(prior);
    const sourceSha256 = createHash('sha256').update(readFileSync(source)).digest('hex');
    const preparation = await packageInstaller.ensureRenderer();
    if (!preparation.ready) {
      const record = {tool: 'render_docx', source: path, source_sha256: sourceSha256,
        exported: false, preparation, error: '页面渲染依赖未准备成功，保留实际错误；不能以浏览器PDF截图替代完整渲染验收。'};
      return {...record, evidence_path: evidence('word-render', record)};
    }
    const destination = ws.pathFor('output/analysis/word_render/' + randomUUID(), true);
    mkdirSync(destination, {recursive: true});
    const pdf = join(destination, 'document.pdf');
    const rendered = await execute(python, [join(helper, 'export_docx.py'), source, pdf], 180000, true, false, true);
    let result;
    try {result = JSON.parse(rendered.stdout.trim());} catch {result = {exported: false, error: rendered.stderr || rendered.stdout};}
    if (result.exported && existsSync(pdf)) {
      const pages = await execute(python, [join(helper, 'render_pages.py'), ws.root, pdf, join(destination, 'pages')], 180000);
      try {
        result.page_render = JSON.parse(pages.stdout);
        for (const page of result.page_render.pages || []) page.image = ws.relative(page.image);
      } catch {result.page_render = {rendered: false, error: pages.stderr};}
      result.pdf = ws.relative(pdf);
      if (result.page_render?.rendered === true && result.page_render.pages?.length) {
        // Deterministic geometry catches tables/images that leave the text area
        // before a paid review round discovers them visually.
        const list = join(destination, 'pages.json');
        writeFileSync(list, JSON.stringify(result.page_render.pages.map(page => ws.pathFor(page.image))));
        const measured = await execute(python, [join(helper, 'layout_check.py'), ws.root, source, pdf, list], 120000);
        try {result.layout = JSON.parse(measured.stdout.trim());}
        catch {result.layout = {checked: false, error: String(measured.stderr || measured.stdout || 'layout check failed').slice(-600)};}
      }
    }
    if (createHash('sha256').update(readFileSync(source)).digest('hex') !== sourceSha256) throw Error('Word 渲染期间原文件发生变化，旧页面不能绑定新文件，请重新渲染');
    const page_hashes = Object.fromEntries((result.page_render?.pages || []).map(page => [page.image,
      createHash('sha256').update(readFileSync(ws.pathFor(page.image))).digest('hex')]));
    const record = {tool: 'render_docx', source: path, source_sha256: sourceSha256, ...result, page_hashes, preparation,
      ...(result.pdf ? {pdf_sha256: createHash('sha256').update(readFileSync(ws.pathFor(result.pdf))).digest('hex')} : {})};
    return renderView({...record, evidence_path: evidence('word-render', record)});
  });
register('get_verification_summary', '只读汇总当前文件和依赖哈希仍有效的真实提取、渲染、视觉观察和网页检查证据。已有事实可以复用，不能当成内容审核通过；检查范围、问题或文件变化时需重检。',
  {}, () => reuse.verificationSummary());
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

for (const signal of ['SIGTERM', 'SIGINT']) process.on(signal, async () => {await Promise.allSettled([...active].map(child => killTree(child))); process.exit(2);});
process.stdin.on('end', () => {void Promise.allSettled([...active].map(child => killTree(child)));});
await server.connect(new StdioServerTransport());
