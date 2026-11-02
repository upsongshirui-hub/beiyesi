#!/usr/bin/env node
/**
 * S1 + S2 合并 spike（§8.1 T7.4-S1/S2）。
 *
 * 目标：证明**平台可以从外部进程驱动 DSH，并拿到结构化结果**，而且这条链上还能
 * 挂到自己写的 MCP 工具——这正是"用 DSH 调百炼做 OCR"所需的形状：
 *
 *     平台（Python/Node）→ dsh-sdk-jsonrpc-server(stdio) → agent → MCP 工具 → 结构化回传
 *
 * 协议（来自 @deepseek-ai/dsh-sdk-protocol）：
 *   → initialize      {cwd, provider, model, reasoningEffort?, maxTokens?}   ← {serverInfo}
 *   → session/prompt  {sessionId, contentBlocks[]}                          ← {messageId}
 *   ← session.event   {sessionId, event}         （流式，会话日志事件）
 *   ← session.status  {sessionId, status: 'idle'|'running'}
 *   → shutdown
 *
 * 用法（由 tools/mcp/spike-s1.ps1 调用，也可单独跑）：
 *   node tools/mcp/spike-s1.mjs "<任务>" [--profile s1-probe] [--overlay <yml>] [--raw]
 */
import {spawn, spawnSync} from 'node:child_process';
import {existsSync, mkdirSync, writeFileSync, copyFileSync} from 'node:fs';
import {dirname, join} from 'node:path';
import {fileURLToPath} from 'node:url';
import {createInterface} from 'node:readline';

const HERE = dirname(fileURLToPath(import.meta.url));
const REPO = join(HERE, '..', '..');
const DSH_HOME = process.env.DSH_HOME || join(process.env.USERPROFILE || process.env.HOME || '', '.dsh');
const DSH_BIN = join(DSH_HOME, 'profiles', 'node_modules', '@deepseek-ai', 'dsh', 'lib', 'bin.js');

const argv = process.argv.slice(2);
const raw = argv.includes('--raw');
const flag = (name, fallback) => {
  const index = argv.indexOf(name);
  return index >= 0 && argv[index + 1] ? argv[index + 1] : fallback;
};
const profile = flag('--profile', 's1-probe');
const serverName = flag('--name', 'jinke');
const serverSource = flag('--server', join(REPO, 'tools', 'mcp', 'platform_contract_server.mjs'));
const DEFAULT_TASK = 'Use the contract_summary tool to read the platform OpenAPI snapshot: report the number of paths and operations, and which file they came from.';
const task = flag('--task', DEFAULT_TASK);
const overlayPath = flag('--overlay', join(DSH_HOME, 'profiles', profile, 'spike', `${serverName}-overlay.yml`));

const report = {profile, serverName, serverSource, overlay: overlayPath, task, steps: []};
const step = (name, value) => { report.steps.push({name, ...value}); };

// ── 准备 profile（sdk 模板含 sdk-jsonrpc-server + agents）与 MCP 覆盖层 ──────────
const profileDir = join(DSH_HOME, 'profiles', profile);
if (!existsSync(join(profileDir, 'package.json'))) {
  const created = spawnSync('node', [DSH_BIN, '--profile', profile, '--from-default-profile', 'sdk', '--dump-config'],
    {encoding: 'utf8', maxBuffer: 64 * 1024 * 1024});
  step('create-profile', {exit: created.status, ok: existsSync(join(profileDir, 'package.json'))});
}
const spikeDir = join(profileDir, 'spike');
mkdirSync(spikeDir, {recursive: true});
const serverTarget = join(spikeDir, `${serverName}-server.mjs`);
copyFileSync(serverSource, serverTarget);
writeFileSync(overlayPath, `# 由 tools/mcp/spike-s1.mjs 生成。spike 专用，不属于任何正式 profile。
- insert:
    - id: mcp-jinke-${serverName}
      name: "@deepseek-ai/dsh-mcp-client"
      config:
        serverName: ${serverName}
        transport: stdio
        command: node
        args:
          - "${serverTarget.replace(/\\/g, '/')}"
        env:
          JINKE_ROOT: "${REPO.replace(/\\/g, '/')}"
          JINKE_ENV_FILE: "${join(REPO, 'backend', '.env').replace(/\\/g, '/')}"
          BAILIAN_BASE_URL: "${process.env.BAILIAN_BASE_URL || 'https://dashscope.aliyuncs.com/compatible-mode/v1'}"
        failOnStartupError: true
        toolCallTimeoutMs: 120000
`, 'utf8');
// 注意：**不把密钥写进覆盖层**——只给它 .env 的路径，由 server 自己读。
step('prepare', {profileDir, serverTarget, overlayPath});

// ── 驱动：stdio JSON-RPC ──────────────────────────────────────────────────────
const child = spawn('node', [DSH_BIN, '--profile', profile, '--patch', overlayPath],
  {cwd: REPO, stdio: ['pipe', 'pipe', 'pipe']});
const notifications = [];
const stderrLines = [];
let nextId = 1;
const pending = new Map();

createInterface({input: child.stdout}).on('line', line => {
  if (!line.trim()) return;
  let frame;
  try { frame = JSON.parse(line); } catch { return; }
  if (frame.method) {
    notifications.push(frame);
    return;
  }
  const resolver = pending.get(frame.id);
  if (resolver) { pending.delete(frame.id); resolver(frame); }
});
createInterface({input: child.stderr}).on('line', line => {
  stderrLines.push(line);
  if (raw) process.stderr.write('[dsh] ' + line + '\n');
});

const send = (method, params) => new Promise((resolve, reject) => {
  const id = nextId++;
  pending.set(id, resolve);
  child.stdin.write(JSON.stringify({jsonrpc: '2.0', id, method, params}) + '\n');
  setTimeout(() => { if (pending.has(id)) { pending.delete(id); reject(new Error(`timeout: ${method}`)); } }, 300000);
});

/** 从任意嵌套结构里收集看起来像"模型输出"的字符串。 */
const gatherText = (value, out = []) => {
  if (typeof value === 'string') { if (value.trim().length > 2) out.push(value); return out; }
  if (Array.isArray(value)) { for (const item of value) gatherText(item, out); return out; }
  if (value && typeof value === 'object') {
    for (const [key, item] of Object.entries(value)) {
      if (['thinking', 'reasoning'].includes(key)) continue;
      gatherText(item, out);
    }
  }
  return out;
};

try {
  const init = await send('initialize', {cwd: REPO, provider: 'deepseek-official', model: 'deepseek-flash'});
  step('initialize', {ok: !init.error, serverInfo: init.result?.serverInfo, error: init.error?.message});
  if (init.error) throw new Error('initialize failed: ' + init.error.message);

  // ⚠️ sessionId 必须**每次唯一**：SDK 运行时会把会话持久化，固定 id 第二次运行会
  // 直接报 `session "…" already exists`。这也意味着平台若走这条路径，需要会话保留策略。
  const sessionId = flag('--session', 'jinke-spike-' + Date.now().toString(36));
  const prompted = await send('session/prompt', {sessionId, contentBlocks: [{type: 'text', text: task}]});
  step('session/prompt', {ok: !prompted.error, messageId: prompted.result?.messageId, error: prompted.error?.message});
  if (prompted.error) throw new Error('session/prompt failed: ' + prompted.error.message);

  // 等运行态回到 idle（或等到出现终态事件），最多 4 分钟
  const deadline = Date.now() + 240000;
  let sawRunning = false;
  while (Date.now() < deadline) {
    await new Promise(resolve => setTimeout(resolve, 500));
    for (const frame of notifications) {
      if (frame.method === 'session.status' && frame.params?.status === 'running') sawRunning = true;
    }
    const last = [...notifications].reverse().find(frame => frame.method === 'session.status');
    if (sawRunning && last?.params?.status === 'idle') break;
  }

  const kinds = {};
  for (const frame of notifications) {
    const key = frame.method + ':' + (frame.params?.event?.type || frame.params?.event?.kind || '');
    kinds[key] = (kinds[key] || 0) + 1;
  }
  // 精确取文本：assistant/message 与 tool/result 的 event.data.message.content[] 里
  // `type === 'text'` 的部分（`reasoning` 是思考过程，不算答案）。
  const pickTexts = content => (Array.isArray(content)
    ? content.filter(part => part?.type === 'text' && typeof part.text === 'string').map(part => part.text)
    : []);
  // 工具结果的文本在 content[].content[].text（多一层），只取顶层会是空的（实测踩过）。
  const deepTexts = value => {
    const out = [];
    const walk = node => {
      if (!node) return;
      if (Array.isArray(node)) { for (const item of node) walk(item); return; }
      if (typeof node !== 'object') return;
      if (node.type === 'text' && typeof node.text === 'string') out.push(node.text);
      if (Array.isArray(node.content)) walk(node.content);
    };
    walk(value);
    return out;
  };
  const assistantTexts = [];
  const toolResultTexts = [];
  for (const frame of notifications) {
    if (frame.method !== 'session.event') continue;
    const event = frame.params?.event || {};
    const content = event.data?.message?.content;
    if (event.type === 'assistant/message') assistantTexts.push(...pickTexts(content));
    if (event.type === 'tool/result') toolResultTexts.push(...deepTexts(content));
  }
  const expects = [];
  argv.forEach((item, index) => { if (item === '--expect' && argv[index + 1]) expects.push(argv[index + 1]); });
  const answer = assistantTexts.slice(-2);
  const toolResults = toolResultTexts.slice(0, 4);
  const toolCalled = notifications.some(frame => frame.method === 'session.event' &&
    ['tool/call', 'tool/result'].includes(frame.params?.event?.type));

  // min/maxTokens 之类的 provider 路由错误会以事件形式出现，这里如实收集
  const errors = [];
  for (const frame of notifications) {
    const text = JSON.stringify(frame.params || {});
    if (/"error"|failed|InvalidParameter|not configured/i.test(text)) errors.push(text.slice(0, 400));
  }

  step('run', {notificationCount: notifications.length, eventKinds: kinds,
                sawRunning, toolCalled, errors: errors.slice(0, 4)});
  report.verdict = {
    drivenFromOutside: true,
    structuredFrames: notifications.length > 0,
    toolCalled,
    expected: expects,
    expectationMatched: expects.length ? expects.every(item => answer.some(text => text.includes(item))) : null,
    answerCandidates: answer.map(text => text.slice(0, 2500)),
    toolResults: toolResults.map(text => text.slice(0, 1800)),
  };
  report.stderrTail = stderrLines.slice(-6);
  await send('shutdown', {}).catch(() => {});
} catch (error) {
  report.error = String(error.message || error);
} finally {
  try { child.stdin.end(); } catch {}
  setTimeout(() => { try { child.kill(); } catch {} }, 1500);
}

console.log(JSON.stringify(report, null, 2));
const ok = Boolean(report.verdict?.structuredFrames && report.verdict?.toolCalled) &&
  report.verdict?.expectationMatched !== false;
process.exit(ok ? 0 : 2);
