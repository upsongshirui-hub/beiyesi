#!/usr/bin/env node
/**
 * 工具桥：**平台调用 DSH** 的那一层（路径 B）。
 *
 * 平台是 Python，不希望它去实现 SDK 的 JSON-RPC 客户端，所以这里放一层薄桥：
 *
 *     Python(backend/app/*.py) → node tools/mcp/ocr_bridge.mjs --server ... --tool ... --args ...
 *        → dsh --profile <临时 profile> --patch <overlay>   （stdio JSON-RPC）
 *        → agent → 指定的 MCP 工具 → 供应商
 *     ← 把**工具的原始 JSON 结果**打到 stdout
 *
 * 为什么取 `tool/result` 而不是让 agent 复述：agent 的总结会带语气与省略，
 * 而工具返回的正文本身就是 JSON，所以直接取工具结果**确定性更好**，也不依赖模型是否听话。
 *
 * 用法：
 *   node tools/mcp/ocr_bridge.mjs --tool parse_page --server tools/mcp/ocr_server.mjs \
 *        --name jinke-ocr --args '{"path":"/abs/page.png","model":"qwen-vl-ocr-latest"}'
 *   （也可只给一个文件路径，等价于旧的 OCR 调用方式：`... ocr_bridge <图片> [--model m]`）
 * 退出码：0 成功（stdout 是一段 JSON）；2 失败（stdout 是 {"error": ...}）
 *
 * 说明：客户端逻辑与 tools/mcp/spike-s1.mjs 同源（那边是探索性验证器，这里是平台
 * 调用路径）。两份都保留是为了让 spike 可以独立于平台演化。
 */
import {spawn, spawnSync} from 'node:child_process';
import {existsSync, mkdirSync, readFileSync, writeFileSync, copyFileSync} from 'node:fs';
import {dirname, join, resolve} from 'node:path';
import {fileURLToPath} from 'node:url';
import {createInterface} from 'node:readline';

const HERE = dirname(fileURLToPath(import.meta.url));
const REPO = join(HERE, '..', '..');
const DSH_HOME = process.env.DSH_HOME || join(process.env.USERPROFILE || process.env.HOME || '', '.dsh');
const DSH_BIN = join(DSH_HOME, 'profiles', 'node_modules', '@deepseek-ai', 'dsh', 'lib', 'bin.js');

const argv = process.argv.slice(2);
const flag = (name, fallback) => {
  const index = argv.indexOf(name);
  return index >= 0 && argv[index + 1] ? argv[index + 1] : fallback;
};
// 默认值 = 原先的 OCR 调用方式，保证 ocr.py 不改也能继续用；视频等新能力显式传 --tool/--args。
const positional = argv.find((item, index) => !item.startsWith('--')
  && !['--model', '--profile', '--timeout', '--server', '--name', '--tool', '--args'].includes(argv[index - 1]));
const tool = flag('--tool', 'parse_page');
const serverSource = flag('--server', join(HERE, 'ocr_server.mjs'));
const serverName = flag('--name', tool === 'parse_page' ? 'jinke-ocr' : `jinke-${tool}`);
const profile = flag('--profile', 'dsh-tools');
const timeoutMs = Number(flag('--timeout', '900000'));
const model = flag('--model', process.env.OCR_MODEL || 'qwen-vl-ocr-latest');

let toolArgs;
const argsFile = flag('--args-file', '');
if (argsFile) {
  // **优先用文件传 JSON**：命令行里的 JSON 会被 shell 的引号规则弄坏
  // （PowerShell 实测踩过：传进去变成 `{prompt:...}` 直接解析失败）。
  // 平台侧写临时文件即可，完全不碰 shell 引号。
  try {
    // 顺手容忍 UTF-8 BOM：Windows 上写 JSON 文件的常见工具（含 PowerShell 的 utf8）都会加。
    toolArgs = JSON.parse(readFileSync(argsFile, 'utf8').replace(/^\uFEFF/, ''));
  } catch (error) {
    console.log(JSON.stringify({error: `--args-file 读取或解析失败：${error.message}`}));
    process.exit(2);
  }
} else if (flag('--args', '')) {
  try {
    toolArgs = JSON.parse(flag('--args'));
  } catch (error) {
    console.log(JSON.stringify({error: `--args 不是合法 JSON：${error.message}`}));
    process.exit(2);
  }
} else {
  if (!positional) {
    console.log(JSON.stringify({error: '需要 --args <json>，或给一个文件路径（OCR 用法）'}));
    process.exit(2);
  }
  const file = resolve(positional);
  if (!existsSync(file)) {
    console.log(JSON.stringify({error: `文件不存在：${file}`}));
    process.exit(2);
  }
  toolArgs = {path: file, model};
}

// ⚠️ `done()` 会 `process.exit()`，**跳过 finally 里的清理** → 每次失败都留下一个孤儿
// DSH 进程，占着 profile 锁，于是下一次 `initialize` 一直等（实测踩过：表现为"超时"）。
// 所以退出前必须显式干掉子进程。
let dshChild = null;
const done = payload => {
  if (dshChild) {
    try { dshChild.stdin.end(); } catch { /* 已经关了 */ }
    try { dshChild.kill(); } catch { /* 已经退了 */ }
  }
  console.log(JSON.stringify(payload));
  process.exit(payload.error ? 2 : 0);
};

// ── 准备临时 profile 与覆盖层（幂等） ─────────────────────────────────────────
const profileDir = join(DSH_HOME, 'profiles', profile);
if (!existsSync(join(profileDir, 'package.json'))) {
  spawnSync('node', [DSH_BIN, '--profile', profile, '--from-default-profile', 'sdk', '--dump-config'],
    {encoding: 'utf8', maxBuffer: 64 * 1024 * 1024});
  if (!existsSync(join(profileDir, 'package.json'))) done({error: `无法初始化 profile：${profileDir}`});
}
// ⚠️ overlay **必须放在 profile 目录里面**：DSH 按 profile 的插件上下文解析 `--patch`，
// 放在外面会得到 `initialize 失败：cannot create effect on inactive context`
// （实测：同一个桥、同一个工具，overlay 在 profile 内成功、在仓库里失败）。
// 而平台（Python）起的子进程**写不进**该目录（EPERM），所以策略是：
//   · 文件名**稳定**（不带 pid ✅），内容相同就**不写** → 平台路径只需读，不需要写；
//   · 真要写又写不进去时**明确报错并给出准备办法**，绝不静默换到会失败的路径。
const spikeDir = process.env.JINKE_BRIDGE_DIR || join(profileDir, 'spike');
mkdirSync(spikeDir, {recursive: true});
const serverTarget = join(spikeDir, `${serverName}-server.mjs`);

const writeIfChanged = (target, content, what) => {
  try {
    if (existsSync(target) && readFileSync(target, 'utf8') === content) return;
  } catch { /* 读不了就当需要写 */ }
  try {
    writeFileSync(target, content, 'utf8');
  } catch (error) {
    console.log(JSON.stringify({
      error: `无法把${what}写入 profile 目录（${error.code || error.message}）。`
        + `请先从命令行跑一次本桥来准备它（平台侧只需要读）：${target}`,
      dest: target}));
    process.exit(2);
  }
};

writeIfChanged(serverTarget, readFileSync(serverSource, 'utf8'), 'MCP server 副本');
const overlayPath = join(spikeDir, `${serverName}-overlay.yml`);
writeIfChanged(overlayPath, `# 由 tools/mcp/ocr_bridge.mjs 生成；spike 专用，不属于任何正式 profile。
- insert:
    - id: mcp-${serverName}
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
        failOnStartupError: true
        # **固定值**：不要嵌入每次调用都变的 timeout，否则 overlay 每次内容都不同，
        # 平台路径每次都要重写 → 那个目录平台写不进去（EPERM）。整体等待由本桥自己控制。
        toolCallTimeoutMs: 900000
`, 'overlay');

// ── 驱动 DSH ─────────────────────────────────────────────────────────────────
const child = spawn('node', [DSH_BIN, '--profile', profile, '--patch', overlayPath],
  {cwd: REPO, stdio: ['pipe', 'pipe', 'pipe']});
const notifications = [];
let nextId = 1;
const pending = new Map();
const cleanup = () => { try { child.stdin.end(); } catch {} setTimeout(() => { try { child.kill(); } catch {} }, 1500); };

createInterface({input: child.stdout}).on('line', line => {
  if (!line.trim()) return;
  let frame;
  try { frame = JSON.parse(line); } catch { return; }
  if (frame.method) { notifications.push(frame); return; }
  const resolver = pending.get(frame.id);
  if (resolver) { pending.delete(frame.id); resolver(frame); }
});
// ⚠️ 把 DSH 的 stderr **转发到本桥的 stderr**：先前这里是空的（直接丢弃），
// 于是 `initialize` 超时之类的故障**完全拿不到原因**，排查只能靠猜。
// 转发后平台侧的错误详情里就能看到 DSH 到底说了什么。
createInterface({input: child.stderr}).on('line', line => {
  const text = line.trim();
  if (text) process.stderr.write(`[dsh] ${text}\n`);
});

const send = (method, params) => new Promise((resolveFrame, reject) => {
  const id = nextId++;
  pending.set(id, resolveFrame);
  try { child.stdin.write(JSON.stringify({jsonrpc: '2.0', id, method, params}) + '\n'); }
  catch (error) { reject(error); return; }
  setTimeout(() => { if (pending.has(id)) { pending.delete(id); reject(new Error(`超时：${method}`)); } }, timeoutMs);
});

const pickTexts = content => (Array.isArray(content)
  ? content.filter(part => part?.type === 'text' && typeof part.text === 'string').map(part => part.text)
  : []);

/** 工具结果的文本是**嵌套**的：`content[].content[].text`（外面那层 type 是 `tool-result`）。
    只取顶层会什么都拿不到——实测踩过：事件里明明有 `tool/result`，提取器却是空的。 */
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

try {
  const init = await send('initialize', {cwd: REPO, provider: 'deepseek-official', model: 'deepseek-flash'});
  if (init.error) throw new Error('initialize 失败：' + init.error.message);
  const task = `Call the ${tool} tool exactly once with these arguments: ${JSON.stringify(toolArgs)}. ` +
    'Do not call any other tool. After the call, reply with one short sentence.';
  const prompted = await send('session/prompt', {
    sessionId: `jinke-${tool}-` + Date.now().toString(36), contentBlocks: [{type: 'text', text: task}]});
  if (prompted.error) throw new Error('session/prompt 失败：' + prompted.error.message);

  const deadline = Date.now() + timeoutMs;
  let sawRunning = false;
  while (Date.now() < deadline) {
    await new Promise(resolveWait => setTimeout(resolveWait, 400));
    for (const frame of notifications) {
      if (frame.method === 'session.status' && frame.params?.status === 'running') sawRunning = true;
    }
    const last = [...notifications].reverse().find(frame => frame.method === 'session.status');
    if (sawRunning && last?.params?.status === 'idle') break;
  }

  const results = [];
  for (const frame of notifications) {
    if (frame.method !== 'session.event') continue;
    const event = frame.params?.event || {};
    if (event.type === 'tool/result') results.push(...deepTexts(event.data?.message?.content));
  }
  if (!results.length) {
    const kinds = [...new Set(notifications.map(frame => frame.params?.event?.type).filter(Boolean))];
    done({error: '没有拿到工具结果', events: kinds.slice(0, 20)});
  }
  // 工具把 JSON 作为文本返回；这里把它解析成对象再原样输出，平台侧直接 load 即可。
  for (const text of results) {
    try {
      const parsed = JSON.parse(text);
      done({tool: tool, args: toolArgs, result: parsed});
    } catch { /* 试下一条 */ }
  }
  done({error: '工具结果不是 JSON', raw: results[0].slice(0, 500)});
} catch (error) {
  done({error: String(error.message || error)});
} finally {
  cleanup();
}
