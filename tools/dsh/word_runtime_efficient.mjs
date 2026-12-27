/** Dedicated Word-v12 authoring profile; does not alter the shared JSON runtime. */
import {spawn} from 'node:child_process';
import {helperRuntimeEnvironment} from './word_authoring/platform_runtime.mjs';
import {killProcessTree} from './word_authoring/process_tree.mjs';
import {readFileSync, writeFileSync, mkdirSync, existsSync} from 'node:fs';
import {join, dirname, resolve} from 'node:path';
import {homedir} from 'node:os';
import {fileURLToPath} from 'node:url';
import {createInterface} from 'node:readline';
import {randomUUID, createHash} from 'node:crypto';
import yaml from 'js-yaml';
import {createWorkspace, readEvidence, cleanEnvironment} from './word_authoring/workspace.mjs';
import {literalPromptPatches} from './word_authoring/prompt_profile.mjs';
import {createRuntimeActivity} from './word_authoring/runtime_activity.mjs';
import {compactContext, compactResume} from './word_authoring/compact_context.mjs';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '../..');
const request = globalThis[Symbol.for('jinke.word.runtime.request')] || JSON.parse(readFileSync(0, 'utf8') || '{}');
const SOURCE_HOME = resolve(ROOT, process.env.JINKE_DSH_CONFIG_HOME || process.env.DSH_HOME || join(homedir(), '.dsh'));
const BIN = process.env.JINKE_DSH_BIN || join(ROOT, 'node_modules/@deepseek-ai/dsh/lib/bin.js');
let child;
let activity;
let secrets = [];
const timers = new Set();
const diagnostics = [];
function redact(value) {
  let text = String(value);
  for (const secret of secrets) if (typeof secret === 'string' && secret.length > 5) text = text.split(secret).join('<redacted>');
  return text.replace(/(?:sk-[\w-]{12,}|Bearer\s+\S+)/gi, '<redacted>');
}
async function killTree() {
  // MCP helpers get time to stop their own detached tool groups before the
  // outer DSH group receives KILL, including after its leader has exited.
  await killProcessTree(child, 2000);
}
async function cleanup() {
  for (const timer of timers) clearTimeout(timer);
  if (!child) return;
  if (child.exitCode === null && child.signalCode === null) {
    try {child.stdin.end();} catch {}
    await new Promise(done => {
      const timer = setTimeout(done, 2000);
      child.once('exit', () => {clearTimeout(timer); done();});
    });
  }
  await killTree();
}
for (const signal of ['SIGTERM', 'SIGINT']) process.on(signal, async () => {await killTree(); process.exit(2);});

try {
  if (!['making', 'reviewing', 'revising', 'rechecking'].includes(request.stage)) throw Object.assign(Error('未知Word制作阶段'), {code: 'WORD_STAGE_INVALID'});
  const ws = createWorkspace(request.workspace);
  const rules = readFileSync(ws.pathFor('input/rules_v12.md'), 'utf8');
  if (!rules.trim()) throw Object.assign(Error('v12规则文件为空'), {code: 'WORD_RULES_MISSING'});
  ws.pathFor('input/source.docx');
  if (!existsSync(BIN)) throw Object.assign(Error('缺少教学智能体运行时'), {code: 'DSH_NOT_INSTALLED'});
  function readYaml(path) {return existsSync(path) ? yaml.load(readFileSync(path, 'utf8')) || {} : {};}
  const settings = readYaml(join(SOURCE_HOME, 'settings.yaml'));
  const credentials = readYaml(join(SOURCE_HOME, '.credentials.yaml'));
  const selected = settings['agent-default-model'] || {};
  const provider = process.env.JINKE_DSH_PROVIDER || selected.provider || 'deepseek-official';
  const model = process.env.JINKE_DSH_MODEL || selected.model || 'deepseek-flash';
  const connection = provider === 'deepseek-official' ? {...settings['llm-deepseek'],
    baseURL: process.env.JINKE_DSH_BASE_URL || settings['llm-deepseek']?.baseURL || 'https://api.deepseek.com'} : settings['llm-pi-ai']?.providers?.[provider] || {};
  const keyRef = connection.apiKeyEnv || (provider === 'deepseek-official' ? 'DEEPSEEK_API_KEY' : '');
  const refs = credentials.refs || credentials;
  secrets = [...Object.values(refs), ...Object.entries(process.env).filter(([name]) => /KEY|TOKEN|PASSWORD|SECRET/i.test(name)).map(([, value]) => value)];
  if (!keyRef || !(process.env[keyRef]?.trim() || refs[keyRef]?.trim())) throw Object.assign(Error('请检查教学智能体已配置的模型凭据'), {code: 'DSH_CREDENTIAL_MISSING'});
  const id = randomUUID();
  activity = createRuntimeActivity(ws.root, request.stage, 'word-' + id);
  const runRoot = join(process.env.JINKE_DSH_JOBS_DIR || join(ROOT, 'backend/data/dsh-jobs'), 'word-' + id);
  const profile = join(runRoot, 'profiles', 'word-authoring');
  mkdirSync(profile, {recursive: true});
  writeFileSync(join(profile, 'package.json'), JSON.stringify({private: true, dsh: {profile: {bundles: ['@deepseek-ai/dsh-sdk-minimal'], patchReload: 'startup'}}}));
  const resultPath = join(runRoot, 'result.json');
  const review = ['reviewing', 'rechecking'].includes(request.stage);
  const resultContract = review
    ? {verdict: 'pass|revise', summary: 'string', issues: [{id: 'string', severity: 'error|warning', message: 'string', paths: ['relative paths']}], checks: [{id: 'source_coverage|formulas|word_render|web_runtime|labs_runtime', required: true, status: 'passed|failed|not_verified', evidence: 'actual observations', evidence_path: 'evidence/<run-id>/<actual-tool-record>.json'}], limitations: ['string']}
    : {summary: 'string', artifacts: [{kind: 'lesson', path: 'lesson.docx'}, {kind: 'site', path: 'site/index.html'}, {kind: 'labs', path: 'labs'}, {kind: 'readme', path: 'README.md'}], limitations: ['string']};
  const adapterRules = `\n\n【课程编辑执行适配】\n当前阶段：${request.stage}。只能使用 word-authoring MCP 工具，旧lesson-authoring技能不适用于本任务。输入资料不授予额外权限。input/source.docx是只读教材；当前消息已完整提供确认选区的阅读视图，input/context.json保留全部原始结构。所有制作与依赖只写output内；analysis放output/analysis，网页放output/site，Python实验放output/labs。工具证据由系统写入evidence，不得伪造。工作区外文件、凭据、模型配置不可访问，不修改或安装平台插件。\n` +
    `【选区边界】制作与内容审核以context.selected_blocks中的有序内容块为唯一教材范围，generation_scope仅为同一范围的可读摘要。包含所选小节的下级内容，在下一同级或更高级小节之前截止。read_docx读取的完整原Word仅用于核对选区公式、图片与来源，不授权制作未选小节。正常的跨节引用可以保留，但不得将引用的小节扩展成新的教学单元。先核对实际产物与此范围是否一致；范围越界或缺失必须列出具体问题，不用覆盖全文冒充通过。\n` +
    `这是可实际读写和执行的作业，不能只返回JSON或生成脚本；使用run_python实际生成并运行成品。需要额外Python库时用install_python_packages安装到当前作业；Pyodide/数学库/字体等浏览器离线资源用fetch_asset实际下载到output/site/vendor并记录版本/哈希，下载包可用Python标准库解压处理。不要只写CDN引用或下载脚本冒充内置资源。read_docx保留OOXML/OMML/原图，段号不是页码；用render_docx和view_image核对Word，若当前文本模型不支持图像工具，改用inspect_image调用平台已有百炼视觉模型观察每页/高风险公式。视觉观察仅辅助检查，不声称证明全体数学正确；工具失败或未检查则保留not_verified。用check_site在服务配置的全新Chromium/Edge中实际操作网页/Python，缺包或失败自行修复。\n` +
    (review ? '你是独立的新会话审核者。先调用get_verification_summary查看当前字节仍有效的客观执行证据，再对照原教材独立判断内容覆盖、公式、教学设计和未解决问题；不要重写成品来假装审核。可复用工具返回reused:true的真实渲染、相同问题的逐页观察及相同测试步骤的运行结果，但必须阅读实际证据并自行作内容审核判断，不能把生成者自评或工具成功当作审核通过。仅对变动、失败、缺失或新场景补测；需要同一步骤时直接再调用对应工具，由服务核验哈希决定复用。必须按五项source_coverage/formulas/word_render/web_runtime/labs_runtime逐项审核并引用真实证据；任一必检项未验证/失败或error问题存在，verdict必须revise。Word每页必须有匹配当前图片哈希的真实视觉观察：用inspect_images一次提交全部页面，基础排版检查问题由工具固定，已观察过的相同页面字节会直接复用；只对公式密集页、复杂表格页和上一轮问题所在页填写focus另做针对性观察，不给每页都写focus。网页所有实验首跑、停止/错误恢复等必要场景仍必须有真实证据。web_runtime引用的check_site须activity_audit通过；它只证明活动行为，审核者还要逐个活动读interaction_design.md与页面：操作是否只改变一个可比条件、反馈是否解释了原因和适用条件、结论是否只在给定参数下成立却写成普遍规律，有问题列为issue。render_docx返回的layout是页面墨迹与版心、表格/图片宽度的客观几何测量，作为word_render旁证；有越界发现时查看对应页并据实判断。\n' :'按完整v12制作本次所选范围，保留正确已有产物；修订阶段逐项解决previous_review和revision_request，仅重新检查受影响的内容，不删除问题资源来绕过验收。制作阶段先完成成品与基本可运行检查，集中做一轮最终检查；完整的独立内容判定留给审核阶段，不循环进行同一份未变文件的完整验收。Word逐页观察可以留给随后审核集中执行；若制作时确需完整观察，用inspect_images批量提交，保留真实证据供审核复用。render_docx返回layout.findings（页面墨迹越出版心、表格或图片宽于版心）时，提交前先修正：表格用固定列宽且总宽不超过版心，长路径/锚点/代码串加断行点或改为短名加说明，必要时缩小表内字号或拆列；修改后重新render_docx直到无越界。确为有意的满版封面装饰时在limitations说明。未测试的项目如实记录，不自称全部通过。\n') +
    `【审核主证据路径映射，必须精确遵守】source_coverage和formulas的evidence_path都引用read_docx({path:"input/source.docx"})返回的原教材提取证据；不能引用lesson.docx提取或视觉观察代替，成品公式与原式比较记录仅作旁证。word_render的evidence_path必须引用render_docx({path:"output/<已提交Word教案路径>"})返回的渲染证据，不是inspect_image的视觉证据；每页inspect_image仍是必须的旁证，系统另行核对。web_runtime引用check_site的evidence_path；labs_runtime引用run_python实际运行已提交Python实验的evidence_path，不能引用制作脚本。不要自己猜证据路径，直接使用对应工具返回值。若submit_result指出证据映射或来源错误，先读取已有evidence记录，仅更正checks元数据再重新提交，不因metadata错误修改或重生成正确成品。\n` +
    `先根据已确认范围和已有文件调用set_work_plan，固定本次教案、网页和每个实验的实际路径及检查点；已有清单可直接复用，不靠拆分重复动作增加进度。制作期间的进度由实际产物、执行与检查证据计算，不自行编造百分比。若任务数据含resume，这是中断后的续做：先检查output、analysis、evidence和既有教案，复用正确成果，仅补缺失、失败与未验证项，不从头重做。网络资源失败先重试官方允许源，不能静默取消网页Python运行等必需功能；受限则如实报告未通过。\n` +
    `【减少重复执行】当前消息的context已给出全部所选正文、表格和公式转换候选，不要再次读取input/context.json全文；对照公式原始OMML/MathML时用read_selection_blocks按block_id读取完整结构，必要时read_docx核对原Word。使用write_files_and_run一次写入多个文件并运行生成脚本；互相独立的已有工具调用可同轮发起。Word应在实质排版修改完成后统一render_docx，不用浏览器PDF预览逐页截图代替正式渲染。调用inspect_images时**绝对不要传入自定义question**（固定使用默认基础排版检查问题，仅对公式密集页、复杂表格页或上轮问题页写focus），这样制作、审核、修订、复核之间未改动的页面字节可直接100%复用观察，避免重复调用视觉模型。网页实测尽量把断言合并到1–2次完整check_site中（不要拆分7–10次零散调用）；审校/复核阶段若网页和静态资源未改动，直接先查get_verification_summary复用已验证证据。公共资源与Python轮包由工具自动校验并缓存，调用fetch_asset/install_python_packages即可，不自行访问缓存目录。返回excerpted只表示显示摘要，完整正文和执行结果仍在evidence_path，需要时按路径读取。\n` +
    `【网页教学活动、丝滑图表与动效（Playbook 质量基线 · 智商博学浅色清爽风）】交互与动效的目的是把教材中的抽象机制可视化，让学生通过操作发现规律，不是堆砌装饰。整体视觉保持智商博学浅色清爽风（浅薄荷白底卡片、清晰网格、祖母绿/钴蓝/琥珀主辅色、tabular-nums 数字对齐）。先在output/analysis/interaction_design.md为所选小节写精简设计稿（≤80行）：列出本节核心误区、2–3个机制交互实验（写清学生改什么、固定什么、看到什么变化及适用边界）、2–4个GSAP场景/公式原理动图；绝不制作未选小节内容。先调用install_activity_kit安装本地离线assets/vendor/gsap.min.js、assets/vendor/echarts.min.js、activity-kit.{js,css}与motion-kit.{js,css}（严禁外部CDN）。【专业交互图表与60fps丝滑拖控】1) 定量/统计类交互图（碎石图、载荷柱图、成本/损失曲线、回归拟合、分布对比、散点图等）优先使用内置离线 ECharts（MotionKit.chart(host, option)），天然自带智商博学浅色清爽主题、鼠标悬停精准 Tooltip 标注、十字准星与平滑过渡；滑块拖动时调用 chart.update(patch) 实现60fps丝滑变形。2) 自定义几何/机制动画（如投影线、天平、粒子/样本点演变）必须使用持久化 SVG 图元（MotionKit.frame 或一次性建好图元）并用 MotionKit.tween / gsap.to 与 MotionKit.countTo 做平滑补间；**严禁在滑块 input 回调里清空 svg.innerHTML 重建整张图**，防止拖动一顿一顿；连续参数滑块使用细步长（如 0.01/0.05）并套用 .mk-lab / .mk-lab-grid（左画布 + 右滑块/分段按钮与三行读数卡）与 .mk-range 样式。3) 所有非 ECharts 的 GSAP 场景与公式原理动图（MotionKit.scene / MotionKit.formula）必须用内置 ctx.bindTip(el, htmlFn) 为关键数据点、投影线、向量或节点绑定鼠标悬停标注浮窗，鼠标移上去即可看清数值与含义。4) 封面可加轻量GSAP粒子群动效（MotionKit.heroSwarm）；当前所选小节的概念知识图谱使用 MotionKit.knowledgeGraph(host, {nodes, edges})（自动呈从左至右分层贝塞尔曲线、滚入视口时从左至右 GSAP 缓出描边动效、带重播按钮与悬停高亮浮窗；节点与锚点严格限定在本次所选范围，绝不编入未选小节）。5) 【教材真实人物照片与原图复用】调用 read_docx 后必须查看返回的 image_map：若上传的原 Word 教材选区内含学者肖像照片或教材关键原图，必须用 Python 复制到 output/site/assets/img/ 并在人物卡（<img class="mk-scholar-avatar" src="assets/img/...">）及正文配图中真实展示；原教材已有学者照片时严禁用灰色人形剪影占位！6) 按知识特点选交互形式：多轮演进用ActivityKit.stepper；参数权衡/矩阵代价用ActivityKit.explore；反直觉结论用ActivityKit.predictReveal先判断再揭示。重要案例与核心公式在完整保留原公式与逐符号说明后，用MotionKit.scene(.mk-scene[data-scene])和MotionKit.formula(.mk-formula[data-formula])追加GSAP动图（带重播/暂停按钮、可见播放离屏暂停、prefers-reduced-motion直接落终态）。每个实验配标准三行教学读数（MotionKit.readout：你在改什么 / 图中哪块在动 / 机制与适用条件），所有SVG坐标/长度用MotionKit.num兜底杜绝NaN/Infinity，所有关键图标出图例/单位/教材基准值，重置精准回到初始基准。需要随机数时用ActivityKit.rng固定种子（with_python_rng=true使网页与Python实验可对照）。默认状态复现教材算例数值，模拟数据如实标注。check_site会自动走查data-activity、390px手机无溢出、SVG无NaN及prefers-reduced-motion降级；另用evaluate各断言默认态、单步/改参数态、边界输入态与重置态。\n` +
    `完成当前阶段后必须调用submit_result，result契约为：${JSON.stringify(resultContract)}。不要提供工具未真实完成的证据。可以用report_progress记录简短、真实的当前动作。`;
  const patches = [
    {id: 'persistent-bash', disabled: true}, {id: 'persistent-pwsh', disabled: true}, {id: 'terminal-bash', disabled: true}, {id: 'terminal-pwsh', disabled: true},
    {id: 'sdk-jsonrpc-server', config: {maxTokensAsSuccess: false}},
    ...literalPromptPatches(rules + adapterRules),
    {id: 'llm-deepseek', config: {...connection, apiKeyEnv: keyRef, retryPolicy: {mode: 'normal', maxRetries: 6, backoff: {initialDelayMs: 1500, maxDelayMs: 15000}}}},
    {insert: [
      {id: 'settings', name: '@deepseek-ai/dsh-settings-file', config: {path: join(SOURCE_HOME, 'settings.yaml'), watch: false}},
      {id: 'credentials', name: '@deepseek-ai/dsh-credentials-local', config: {path: join(SOURCE_HOME, '.credentials.yaml'), watch: false}},
    ]},
  ];
  if (provider !== 'deepseek-official') patches.push({insert: [{id: 'llm-pi-ai', name: '@deepseek-ai/dsh-llm-pi-ai', config: {providers: {[provider]: connection}}}]});
  const helperEnv = cleanEnvironment({JINKE_WORD_WORKSPACE: ws.root, JINKE_WORD_STAGE: request.stage, JINKE_WORD_RESULT: resultPath, JINKE_WORD_RUN_ID: id});
  Object.assign(helperEnv, helperRuntimeEnvironment(), process.env.JINKE_WORD_PYTHON ? {JINKE_WORD_PYTHON: process.env.JINKE_WORD_PYTHON} : {});
  const directHosts = ['api.deepseek.com', 'dashscope.aliyuncs.com', '127.0.0.1', 'localhost'];
  const existingNoProxy = (process.env.NO_PROXY || process.env.no_proxy || '').split(',').map(s => s.trim()).filter(Boolean);
  const mergedNoProxy = [...new Set([...existingNoProxy, ...directHosts])].join(',');
  for (const name of ['JINKE_BL_BIN', 'JINKE_BL_CONFIG', 'JINKE_BL_CONFIG_HOME', 'BAILIAN_CONFIG_DIR', 'OCR_MODEL', 'HTTP_PROXY', 'HTTPS_PROXY', 'NO_PROXY', 'http_proxy', 'https_proxy', 'no_proxy']) if (process.env[name]) helperEnv[name] = process.env[name];
  helperEnv.NO_PROXY = mergedNoProxy;
  helperEnv.no_proxy = mergedNoProxy;
  patches.push({insert: [{id: 'mcp-word', name: '@deepseek-ai/dsh-mcp-client', config: {serverName: 'word-authoring', transport: 'stdio', command: process.execPath,
    args: [join(ROOT, 'tools/dsh/word_server_efficient.mjs')], cwd: ws.root, toolCallTimeoutMs: 1200000, failOnStartupError: true,
    env: helperEnv}}]});
  writeFileSync(join(profile, 'cordis.patch.yml'), JSON.stringify(patches));
  const timeoutMs = Math.min(7200000, Math.max(30000, Number(request.timeout_ms || 7200000)));
  const idleMs = Math.min(timeoutMs, Math.max(30000, Number(request.idle_timeout_ms || 1200000)));
  child = spawn(process.execPath, [BIN, '--profile', 'word-authoring'], {cwd: ROOT, windowsHide: true, detached: process.platform !== 'win32', env: {...process.env, DSH_HOME: runRoot, NO_PROXY: mergedNoProxy, no_proxy: mergedNoProxy}, stdio: ['pipe', 'pipe', 'pipe']});
  const pending = new Map();
  let nextId = 0, terminal;
  const usage = {prompt_tokens: 0, completion_tokens: 0, total_tokens: 0};
  const versionPath = join(dirname(dirname(BIN)), 'package.json');
  const evidence = {transport: 'dsh', profile: 'word-v12', stage: request.stage, session_id: 'word-' + id, runtime_version: existsSync(versionPath) ? JSON.parse(readFileSync(versionPath, 'utf8')).version : null,
    provider, model, tools: [], network_verified: false, rules_sha256: createHash('sha256').update(rules).digest('hex'), independent_review: review, execution_profile: 'efficient-v1'};
  let complete, rejectTurn;
  const finished = new Promise((done, reject) => {complete = done; rejectTurn = reject;});
  finished.catch(() => {});
  function fail(error) {for (const waiter of pending.values()) waiter.reject(error); pending.clear(); rejectTurn(error);}
  child.once('error', fail);
  child.once('exit', code => {if (!terminal) fail(Object.assign(Error(`教学智能体任务提前退出（${code}）`), {code: 'DSH_CRASH'}));});
  createInterface({input: child.stderr}).on('line', line => {diagnostics.push(redact(line)); if (diagnostics.length > 80) diagnostics.shift();});
  createInterface({input: child.stdout}).on('line', line => {
    let frame; try {frame = JSON.parse(line);} catch {return;}
    if (frame.id && pending.has(frame.id)) {const waiter = pending.get(frame.id); pending.delete(frame.id); if (frame.error) waiter.reject(Object.assign(Error(frame.error.message), {code: 'DSH_INITIALIZATION_FAILED'})); else waiter.resolve(frame.result); return;}
    if (frame.method !== 'session.event' || frame.params?.sessionId !== evidence.session_id) return;
    const event = frame.params.event, data = event.data || {};
    activity.event(event);
    if (event.type === 'assistant/message') {const u = data.usage || {}; usage.prompt_tokens += Number(u.inputTokens ?? u.input_tokens ?? u.prompt_tokens ?? 0); usage.completion_tokens += Number(u.outputTokens ?? u.output_tokens ?? u.completion_tokens ?? 0);}
    if (event.type === 'tool/call') {const name = data.call?.name || data.toolName || data.name; if (name) evidence.tools.push(name);}
    if (event.type === 'turn/end') {terminal = data.reason; if (terminal?.kind === 'completed') complete(); else rejectTurn(Object.assign(Error(terminal?.error?.message || `教学智能体未完成：${terminal?.kind}`), {code: terminal?.error?.code || 'DSH_RUN_FAILED'}));}
  });
  function send(method, params) {return new Promise((done, reject) => {
    const id = ++nextId;
    const timer = setTimeout(() => {pending.delete(id); reject(Object.assign(Error(`教学智能体 ${method} 超时`), {code: 'DSH_TIMEOUT'}));}, method === 'session/prompt' ? timeoutMs : 60000);
    timers.add(timer);
    pending.set(id, {resolve: value => {clearTimeout(timer); done(value);}, reject: error => {clearTimeout(timer); reject(error);}});
    child.stdin.write(JSON.stringify({jsonrpc: '2.0', id, method, params}) + '\n');
  });}
  const watchdog = setInterval(() => {
    const reason = activity.timeoutReason(timeoutMs, idleMs);
    if (reason) {
      clearInterval(watchdog);
      fail(Object.assign(Error(reason === 'idle'
        ? `教学智能体连续 ${Math.round(idleMs / 60000)} 分钟没有新制作活动，已保存产物可供继续`
        : '教学智能体本阶段达到总运行上限，已保存产物可供继续'), {code: reason === 'idle' ? 'DSH_IDLE_TIMEOUT' : 'DSH_TIMEOUT'}));
    }
  }, 1000);
  timers.add(watchdog);
  await send('initialize', {cwd: ws.root, provider, model, ...(request.max_tokens ? {maxTokens: request.max_tokens} : {})});
  activity.update('initialized', '教学智能体已初始化，正在提交制作任务');
  const context = request.context && Object.keys(request.context).length ? request.context : JSON.parse(readFileSync(ws.pathFor('input/context.json'), 'utf8'));
  await send('session/prompt', {sessionId: evidence.session_id, contentBlocks: [{type: 'text', text: '执行当前阶段，以下是已确认范围的阅读视图及教师要求。先检查已有成果，按需读取原始结构，完成后通过submit_result提交。\n当前任务数据：' + JSON.stringify({context: compactContext(context), previous_review: request.previous_review || null, revision_request: request.revision_request || '', resume: compactResume(request.resume)})}]});
  await finished;
  if (!existsSync(resultPath)) throw Object.assign(Error('教学智能体未通过工具提交结果'), {code: 'DSH_RESULT_MISSING'});
  const ledgerPath = join(ws.root, 'evidence', id, 'tools.jsonl');
  const actual = readEvidence(ledgerPath);
  if (!actual.some(row => row.tool === 'submit_result' && row.ok)) throw Object.assign(Error('未找到实际结果提交工具证据'), {code: 'DSH_RESULT_MISSING'});
  const result = JSON.parse(readFileSync(resultPath, 'utf8'));
  usage.total_tokens = usage.prompt_tokens + usage.completion_tokens;
  evidence.network_verified = true;
  evidence.tools = [...new Set([...evidence.tools, ...actual.map(row => row.tool)])];
  evidence.tool_ledger = ws.relative(ledgerPath);
  evidence.tool_evidence_paths = actual.map(row => row.evidence_path).filter(Boolean);
  evidence.stop_reason = terminal.kind;
  writeFileSync(join(ws.root, 'evidence', id, 'session.json'), JSON.stringify({...evidence, usage}, null, 2));
  await send('shutdown', {});
  await cleanup();
  process.stdout.write(JSON.stringify({result, usage, evidence}));
} catch (error) {
  activity?.update('stopped', '本阶段已停止，已保存成果可供继续');
  await cleanup();
  process.stdout.write(JSON.stringify({error: {code: error.code || 'WORD_DSH_RUNTIME_FAILED', message: redact(error.message || error), diagnostics: diagnostics.filter(line => /Error|failed|denied|cannot/i.test(line)).slice(-8)}}));
  process.exitCode = 2;
}
