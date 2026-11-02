#!/usr/bin/env node
/**
 * 津课平台的排版解析 / OCR MCP 工具（§4.4 ②档主路径；T1.1 的 OCR 通道）。
 *
 * 为什么是 MCP 工具而不是平台直连：用户已定"平台用 DSH，由 DSH 去调百炼"。
 * S1 已实测「出进程 → DSH → MCP 工具 → 结构化回传」这条链路可用，S2 已实测自写
 * server 能被 `dsh-mcp-client` 注册并被 agent 调用，所以 OCR 照同一机制挂上即可。
 *
 * 工具：`parse_page`
 *   in : {path} 或 {data, mimeType}；可选 {model}
 *   out: {model, blocks:[{type,text,latex?,level?}], raw, usage}
 * 输出刻意落成**与电子版同一种块形状**（heading/paragraph/formula/table），
 * 这样 ② 与 ③ 不需要为"内容是 OCR 来的"改任何东西（G1 能力插件化）。
 *
 * 依赖：只用 DSH 自带的 @modelcontextprotocol/sdk 与 zod；模型调用走 httpx 等价的
 * fetch（Node 内置），打的是百炼 **OpenAI 兼容**端点——与 T7.4-S8 已验证的是同一个。
 *
 * ⚠️ 关于质量：本工具的输出**格式正确**不代表**版面还原正确**。验证质量必须用
 * 真实扫描教材样张；用合成页只能验通路。
 */
import {readFileSync, mkdtempSync, writeFileSync, rmSync, mkdirSync} from 'node:fs';
import {join} from 'node:path';
import {registerTool} from './tool_gate.mjs';
import {runBl, extractText, cliMedia} from './bl_runtime.mjs';
import {extname} from 'node:path';
import {z} from 'zod';
import {McpServer} from '@modelcontextprotocol/sdk/server/mcp.js';
import {StdioServerTransport} from '@modelcontextprotocol/sdk/server/stdio.js';

const BASE_URL = (process.env.BAILIAN_BASE_URL || 'https://dashscope.aliyuncs.com/compatible-mode/v1').replace(/\/+$/, '');
// 图片走 VL/OCR 模型；PDF 走"PDF 理解"能力——官方文档明确 PDF 理解**只在这几个模型上**
//  (qwen3.8-max / qwen3.8-max-0902 / qwen3.8-flash / qwen3.8-27b)，且**不能用 Responses API**
//  （那条路会返回 200 但文件不传给模型，属静默失效）。见 §4.6 的 OCR 选型记录。
const DEFAULT_MODEL = process.env.OCR_MODEL || 'qwen3-vl-plus';
const DEFAULT_PDF_MODEL = process.env.OCR_PDF_MODEL || 'qwen3.8-flash';
const MIME = {'.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg',
              '.webp': 'image/webp', '.gif': 'image/gif', '.pdf': 'application/pdf'};

const PROMPT = [
  '你是教学教材的版面解析器。读这一页，只返回一个 JSON 对象，不要解释、不要代码围栏。',
  '形状：{"blocks":[{"type":"heading"|"paragraph"|"formula"|"table","text":"...","latex":"可选","level":可选整数}],"notes":"可选"}',
  '要求：',
  '1. 保持原文语言与顺序；标题给 level（1-6）。',
  '2. 公式必须额外给出 LaTeX 放在 "latex" 字段（行内公式也单独成块）。',
  '3. 表格用 type="table"，text 里每行用 " | " 连接各单元格。',
  '4. 看不清的内容写进 notes，不要编造。',
  // 实测教训：一页密集的真实教材，模型只返回了开头一段就停下（366 字，中途还跳字）。
  // 缺的就是"完整性"这条硬要求 —— 它默认会"概括"。
  '5. **必须完整转录整页**：从上到下一直到页面最后一行，有多少内容就返回多少块。',
  '6. **禁止总结、禁止省略、禁止用"等""略"跳过大段内容**；宁可块多，不可丢内容。',
  '7. 代码与数据逐行保留（每行一个 paragraph 块），不要合并成一段。',
  '8. 如果内容很长，也要继续输出到底——不要因为块多就停下。',
].join('\n');

/** 修 JSON 字符串里的**裸控制字符**。

    实测两次在同一位置（3483 / line 83）损坏，而且把 max_tokens 加大也没用 →
    说明**不是截断，而是内容里有裸换行/制表符**（多行表格文本最常见）。
    标准 JSON 不允许字符串里出现裸控制字符，`JSON.parse` 会直接失败；把它们转义掉
    就能救回整页（含表格），而不是只抢救前半部分。 */
function repairControlChars(text) {
  let out = '';
  let inString = false;
  let escaped = false;
  for (const char of text) {
    if (inString) {
      if (escaped) { out += char; escaped = false; continue; }
      if (char === '\\') { out += char; escaped = true; continue; }
      if (char === '"') { out += char; inString = false; continue; }
      if (char === '\n') { out += '\\n'; continue; }
      if (char === '\r') { out += '\\r'; continue; }
      if (char === '\t') { out += '\\t'; continue; }
      out += char;
      continue;
    }
    if (char === '"') inString = true;
    out += char;
  }
  return out;
}

/** 与平台侧 `_loads_json_object` 同样的加固：模型常把 JSON 包进代码围栏。 */
function loadsJsonObject(text) {
  if (typeof text !== 'string' || !text.trim()) throw new Error('模型没有返回文本');
  let candidate = text.trim();
  const fenced = /^\s*```[A-Za-z0-9_-]*\s*([\s\S]*?)\s*```\s*$/.exec(candidate);
  if (fenced) candidate = fenced[1].trim();
  let value;
  try {
    value = JSON.parse(candidate);
  } catch {
    value = JSON.parse(repairControlChars(candidate));  // 先修裸控制字符，再解一次
  }
  if (!value || typeof value !== 'object' || Array.isArray(value)) throw new Error('模型返回的不是 JSON 对象');
  return value;
}

/** 宽松抢救：正常 JSON 解析失败时，从 `"blocks": [` 开始逐个救出**完整**的对象。

    实测（合成页第一次运行）暴露过这个失败模式：模型输出的 JSON 在 3483 字节处损坏
    （截断或未转义），但**前面的块是完好的、内容也是对的**。硬失败会让教师什么都拿不到，
    而 T1.4 的原则就是"部分成功 + 问题页列清单"——所以这里抢救并标注 partial。 */
function recoverBlocks(text) {
  const start = text.indexOf('[');
  if (start < 0) return [];
  const blocks = [];
  let depth = 0, objectStart = -1, inString = false, escaped = false;
  for (let index = start; index < text.length; index += 1) {
    const char = text[index];
    if (inString) {
      if (escaped) escaped = false;
      else if (char === '\\') escaped = true;
      else if (char === '"') inString = false;
      continue;
    }
    if (char === '"') { inString = true; continue; }
    if (char === '{') { if (depth === 0) objectStart = index; depth += 1; continue; }
    if (char === '}') {
      depth -= 1;
      if (depth === 0 && objectStart >= 0) {
        try {
          const block = JSON.parse(text.slice(objectStart, index + 1));
          if (block && typeof block === 'object') blocks.push(block);
        } catch { /* 这个块本身也坏了，跳过 */ }
        objectStart = -1;
      }
    }
  }
  return blocks;
}

function buildInput({path, data, mimeType}) {
  if (path) {
    const bytes = readFileSync(path);
    const resolved = mimeType || MIME[extname(path).toLowerCase()] || 'application/octet-stream';
    return {url: `data:${resolved};base64,${bytes.toString('base64')}`, bytes: bytes.length,
            source: path, mime: resolved, filename: path.split(/[\\/]/).pop()};
  }
  if (data) {
    const resolved = mimeType || 'image/png';
    return {url: `data:${resolved};base64,${data}`, bytes: Math.floor(data.length * 0.75),
            source: 'inline', mime: resolved,
            filename: resolved === 'application/pdf' ? 'inline.pdf' : 'inline.png'};
  }
  throw new Error('需要 path 或 data 之一');
}

/** 图片用 image_url；PDF 用 file（**必须带 filename**，官方明确 file_data 时 filename 必填）。 */
function contentPart(input) {
  if (input.mime === 'application/pdf') {
    return {type: 'file', file_data: input.url, filename: input.filename};
  }
  return {type: 'image_url', image_url: {url: input.url}};
}

/** 读 .env（密钥与工作空间地址都在里面）。返回 KEY→VALUE。 */
function envFile() {
  const path = (process.env.JINKE_ENV_FILE || '').trim();
  const map = {};
  if (!path) return map;
  try {
    for (const line of readFileSync(path, 'utf8').split(/\r?\n/)) {
      const trimmed = line.trim();
      if (!trimmed || trimmed.startsWith('#') || !trimmed.includes('=')) continue;
      const [name, ...rest] = trimmed.split('=');
      map[name.trim()] = rest.join('=').trim().replace(/^["']|["']$/g, '');
    }
  } catch { /* 读不到就当空 */ }
  return map;
}

/** 取百炼密钥：优先进程环境；否则从 JINKE_ENV_FILE 指向的 .env 里读。

    **刻意不把密钥写进 MCP 配置**：`dsh-mcp-client` 以 scrubbed env 起子进程，所以配置里
    必须给出获取途径；但把明文密钥落到配置文件里是另一回事。这里只传文件路径。 */
function apiKey() {
  const direct = (process.env.DASHSCOPE_API_KEY || '').trim();
  if (direct) return direct;
  return (envFile().DASHSCOPE_API_KEY || '').trim();
}

/** 解析要打哪个兼容端点。

    PDF 理解（`type: "file"`）**不在公共端点上**：公共 `dashscope.aliyuncs.com` 会回
    `400 Invalid value: file. Supported values are: 'text','image_url','video_url' and 'video'`。
    官方示例与 TTS 用的是**工作空间专属端点**，而它的 host 就在既有的 `DASHSCOPE_WS_URL` 里
    （形如 `wss://ws-xxxx.cn-beijing.maas.aliyuncs.com/api-ws/v1/inference`），
    因此**从它推导 HTTP 端点，不需要任何新配置**。 */
function baseUrl() {
  const explicit = (process.env.BAILIAN_BASE_URL || '').trim();
  if (explicit) return explicit.replace(/\/+$/, '');
  const ws = (process.env.DASHSCOPE_WS_URL || envFile().DASHSCOPE_WS_URL || '').trim();
  const host = /^wss?:\/\/([^/]+)/.exec(ws);
  if (host) return `https://${host[1]}/compatible-mode/v1`;
  return 'https://dashscope.aliyuncs.com/compatible-mode/v1';
}

async function callBailian({input, model, retryHint = false}) {
  // 重试时把**已知的失败成因**直接告诉模型：实测反复出现"字符串里有裸换行"导致
  // JSON 在固定位置解析失败（表格文本最容易踩）。
  const prompt = retryHint
    ? `${PROMPT}\n注意：上一次输出不是合法 JSON。请确保所有字符串内部的换行都写成 \\n，不要输出代码围栏。`
    : PROMPT;
  if (cliMedia()) {
    if (input.mime === 'application/pdf') throw new Error('CLI OCR 接受逐页图片；请先将扫描 PDF 转成页面图片');
    let image = input.source;
    let temporary;
    try {
      if (image === 'inline') {
        const root = join(process.env.JINKE_ROOT, 'backend/data/ocr-tmp');
        mkdirSync(root, {recursive: true});
        temporary = mkdtempSync(join(root, 'page-'));
        image = join(temporary, input.filename);
        writeFileSync(image, Buffer.from(input.url.split(',')[1], 'base64'));
      }
      const payload = await runBl(['vision', 'describe', '--image', image, '--prompt', prompt,
        '--model', model], 180000);
      return {text: extractText(payload), usage: payload.usage || null, finish: payload.choices?.[0]?.finish_reason || null};
    } finally { if (temporary) rmSync(temporary, {recursive: true, force: true}); }
  }
  const key = apiKey();
  if (!key) throw new Error('未配置 DASHSCOPE_API_KEY（也未通过 JINKE_ENV_FILE 提供）');
  const payload = {
    model,
    temperature: 0.0,
    // 显式给足输出额度：整页教材的块 + LaTeX 很容易超过提供商的默认上限，
    // 上界不够会表现为"JSON 被截断"（实测踩过一次）。
    max_tokens: Number(process.env.OCR_MAX_TOKENS || 8192),
    messages: [{role: 'user', content: [{type: 'text', text: prompt}, contentPart(input)]}],
  };
  // 实测：MCP 子进程的**首次**出网请求偶发 `fetch failed`，重试即成功（连续两次都是
  // 这个形状）。工具内置一次重试，不依赖 agent 是否愿意重试。
  let response;
  let lastError;
  for (let attempt = 0; attempt < 2; attempt += 1) {
    try {
      response = await fetch(`${baseUrl()}/chat/completions`, {
        method: 'POST',
        headers: {Authorization: `Bearer ${key}`, 'Content-Type': 'application/json'},
        body: JSON.stringify(payload),
      });
      break;
    } catch (error) {
      lastError = error;
      await new Promise(resolve => setTimeout(resolve, 800));
    }
  }
  if (!response) throw new Error(`出网请求失败（已重试一次）：${lastError?.message || lastError}`);
  const body = await response.json().catch(() => null);
  if (!response.ok) {
    const message = body?.error?.message || body?.message || JSON.stringify(body || {}).slice(0, 300);
    throw new Error(`百炼返回 ${response.status}：${message}`);
  }
  const choice = body?.choices?.[0];
  return {text: choice?.message?.content ?? '', usage: body?.usage || null, finish: choice?.finish_reason ?? null};
}

/** 把段落里**行内公式**拆成独立的 formula 块。

    实测（合成页）暴露过这个偏差：模型把公式写成段落里的 `\\(...\\)` 行内形式，
    于是 `formulas_with_latex` 统计为 0——**LaTeX 是对的，但落在错误的结构槽位**。
    而 T1.3 要求公式是 LaTeX 单一真源，扫描版与电子版必须产出同一种块形状，
    所以这里做归一化，而不是指望模型每次都听话。 */
const INLINE_MATH = /\\\(([\s\S]*?)\\\)|\\\[([\s\S]*?)\\\]|\$([^$\n]+)\$/g;

function normalizeBlocks(blocks) {
  const out = [];
  let split = 0;
  for (const block of blocks) {
    const text = typeof block?.text === 'string' ? block.text : '';
    // 表格**绝不拆**：表头单元格里的行内公式一旦抽出来，表头与表体就会被切成两个
    // table 块，表格结构当场损坏（实测踩过：agent 明确指出 `\hat{y}(t)` 把表劈开了）。
    if (block?.type === 'formula' || block?.type === 'table' || !text) { out.push(block); continue; }
    const pieces = [];
    let cursor = 0;
    let match;
    INLINE_MATH.lastIndex = 0;
    while ((match = INLINE_MATH.exec(text)) !== null) {
      const before = text.slice(cursor, match.index).trim();
      if (before) pieces.push({type: block.type, text: before, ...(block.level ? {level: block.level} : {})});
      const latex = (match[1] || match[2] || match[3] || '').trim();
      if (latex) pieces.push({type: 'formula', text: latex, latex});
      cursor = match.index + match[0].length;
    }
    const rest = text.slice(cursor).trim();
    if (rest) pieces.push({type: block.type, text: rest, ...(block.level ? {level: block.level} : {})});
    if (pieces.length) { out.push(...pieces); split += 1; } else { out.push(block); }
  }
  return {blocks: out, split};
}

const server = new McpServer({name: 'jinke-ocr', version: '0.1.0'});

registerTool(server, 'parse_page', {
  title: '教材页面排版解析（OCR）',
  description: '把一页教材（图片或 PDF 的某一页截图）解析成结构化块：heading / paragraph / formula / table，公式同时给出 LaTeX。只读，不写文件。',
  inputSchema: {
    path: z.string().optional().describe('本地图片路径（png/jpg/webp）'),
    data: z.string().optional().describe('base64 图片数据；与 path 二选一'),
    mimeType: z.string().optional().describe('当 data 给出时的 MIME，默认 image/png'),
    model: z.string().optional().describe('覆盖默认模型，例如 qwen-vl-ocr-latest'),
  },
  annotations: {readOnlyHint: true, openWorldHint: true},
}, async ({path, data, mimeType, model}) => {
  try {
    const input = buildInput({path, data, mimeType});
    // PDF 必须换成"PDF 理解"支持的模型，否则会得到 400（实测：
    // "The image format is illegal and cannot be opened"）。
    const chosen = model || (input.mime === 'application/pdf' ? DEFAULT_PDF_MODEL : DEFAULT_MODEL);
    const started = Date.now();
    // 解析失败就**重试一次**：实测"字符串里有裸换行"会反复在固定位置毁掉 JSON，
    // 只靠抢救会丢表格；重试通常能拿到一份干净的输出。
    let text = '';
    let usage = null;
    let finish = null;
    let lastError = null;
    let partial = false;
    let parsed = null;
    let attempts = 0;
    for (let attempt = 1; attempt <= 2 && !parsed; attempt += 1) {
      attempts = attempt;
      ({text, usage, finish} = await callBailian({input, model: chosen, retryHint: attempt > 1}));
      try {
        parsed = loadsJsonObject(text);
      } catch (error) {
        lastError = error;
        const salvaged = recoverBlocks(text);
        if (salvaged.length) {
          parsed = {blocks: salvaged, notes: `第 ${attempt} 次输出被截断或损坏（${error.message}），已抢救出完整的块`};
          partial = true;
        }
      }
    }
    if (!parsed) {
      return {isError: true, content: [{type: 'text', text: `模型输出不是可解析的 JSON（${lastError?.message}）。原文前 400 字：${text.slice(0, 400)}`}]};
    }
    const rawBlocks = Array.isArray(parsed.blocks) ? parsed.blocks : [];
    const {blocks, split} = normalizeBlocks(rawBlocks);
    const summary = {
      model: chosen, endpoint: baseUrl(), source: input.source, mime: input.mime, input_bytes: input.bytes,
      latency_ms: Date.now() - started, attempts, finish_reason: finish, block_count: blocks.length,
      partial, inline_formulas_split: split,
      types: blocks.reduce((acc, block) => ({...acc, [block?.type || 'unknown']: (acc[block?.type || 'unknown'] || 0) + 1}), {}),
      formulas_with_latex: blocks.filter(block => block?.type === 'formula' && block?.latex).length,
      notes: parsed.notes ?? null, usage,
    };
    return {content: [{type: 'text', text: JSON.stringify({...summary, blocks}, null, 2)}],
            structuredContent: {...summary, blocks}};
  } catch (error) {
    return {isError: true, content: [{type: 'text', text: String(error.message || error)}],
      structuredContent: {error: {code: String(error.code || 'OCR_TOOL_FAILED'), message: String(error.message || error)}}};
  }
});

await server.connect(new StdioServerTransport());
