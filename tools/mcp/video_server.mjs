#!/usr/bin/env node
/**
 * 视频生成 MCP 工具（T5.7；用户点名的方式："利用 dsh 调用百炼来做视频"）。
 *
 * 机制与 OCR 工具同源：平台 → DSH → 本工具 → 百炼。S1/S2 已证明这条链路可用。
 *
 * 工具：
 *   `generate_video`  in: {prompt, size?, duration?, model?}
 *                     out: {task_id, video_url, model, size, elapsed_ms, prompt}
 *   `video_request`   in: 同上 → out: **将要发送的请求形状**（不发请求、不花钱）
 *   `video_status`    in: {task_id} → out: 任务状态与（就绪时的）video_url
 *
 * ⚠️ **真花钱、真耗时**：视频合成是异步任务，通常**分钟级**，按生成时长计费。
 * 所以：`video_request` 用来零成本核对形状；`generate_video` 只在教师**按需触发**时调用
 * （§2.9 F1：不生成视频不影响发布）。本工具**不下载**视频——只回 URL，由平台决定
 * 存到媒体层哪里（避免假设两边共享文件系统）。
 *
 * 鉴权与端点：密钥来自 `.env`（不落 MCP 配置）；视频是**原生**路径 `/api/v1/...`，
 * 所以 host 用工作空间专属地址（从 `DASHSCOPE_WS_URL` 推导），**不加** `/compatible-mode/v1`。
 */
import {existsSync, mkdirSync, readFileSync, renameSync, writeFileSync} from 'node:fs';
import {join} from 'node:path';
import {randomUUID} from 'node:crypto';
import {z} from 'zod';
import {McpServer} from '@modelcontextprotocol/sdk/server/mcp.js';
import {StdioServerTransport} from '@modelcontextprotocol/sdk/server/stdio.js';
import {registerTool} from './tool_gate.mjs';
import {cliMedia} from './bl_runtime.mjs';
import {videoArguments, videoStatus, generateVideo} from './bl_video.mjs';

const DEFAULT_MODEL = process.env.VIDEO_MODEL || 'wanx2.1-t2v-turbo';
const DEFAULT_SIZE = process.env.VIDEO_SIZE || '1280*720';
const POLL_INTERVAL_MS = Number(process.env.VIDEO_POLL_INTERVAL_MS || 5000);
const POLL_TIMEOUT_MS = Number(process.env.VIDEO_POLL_TIMEOUT_MS || 900000);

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
  } catch { /* 读不到当空 */ }
  return map;
}

const apiKey = () => (process.env.DASHSCOPE_API_KEY || '').trim() || (envFile().DASHSCOPE_API_KEY || '').trim();

/** 视频是原生 `/api/v1` 路径 → 只取 host（工作空间专属），不拼 `/compatible-mode/v1`。 */
function apiBase() {
  const explicit = (process.env.BAILIAN_API_BASE || '').trim();
  if (explicit) return explicit.replace(/\/+$/, '');
  const ws = (process.env.DASHSCOPE_WS_URL || envFile().DASHSCOPE_WS_URL || '').trim();
  const host = /^wss?:\/\/([^/]+)/.exec(ws);
  return host ? `https://${host[1]}/api/v1` : 'https://dashscope.aliyuncs.com/api/v1';
}

// ---------------------------------------------------------------------------
// 持久任务日志（问题清单 P0-12）
//
// 历史缺陷：直连百炼通道只把 task_id 打到 stderr，超时后远端仍在计费，
// 重试又提交一次 → 孤儿任务 + 重复付费。这里复用百炼 CLI 通道同一套 journal：
// 提交前独占创建（wx），提交成功立刻落 task_id；重试先查 journal，绝不重复提交。
// ---------------------------------------------------------------------------
function taskJournal(requestKey) {
  const root = (process.env.JINKE_ROOT || process.cwd()).trim();
  const directory = join(root, 'backend', 'data', 'media-tasks');
  mkdirSync(directory, {recursive: true});
  const key = (requestKey || '').trim() || randomUUID();
  if (!/^[a-f0-9-]{32,64}$/.test(key)) throw new Error('视频请求编号无效');
  return {path: join(directory, key + '.json'), key};
}

function readJournal(path) {
  if (!existsSync(path)) return null;
  try { return JSON.parse(readFileSync(path, 'utf8')); } catch { return null; }
}

function writeJournal(path, meta) {
  // 原子更新（P1-03）：先写临时文件再 rename，崩溃不会留下半截 JSON。
  const temporary = `${path}.${process.pid}.tmp`;
  writeFileSync(temporary, JSON.stringify(meta));
  renameSync(temporary, path);
}

function requestShape({prompt, size, duration, model}) {
  const parameters = {size: size || DEFAULT_SIZE};
  if (duration) parameters.duration = duration;
  return {url: `${apiBase()}/services/aigc/video-generation/video-synthesis`,
          headers: {'Content-Type': 'application/json', 'X-DashScope-Async': 'enable'},
          body: {model: model || DEFAULT_MODEL, input: {prompt}, parameters}};
}

async function submit(shape, key) {
  const response = await fetch(shape.url, {
    method: 'POST',
    headers: {...shape.headers, Authorization: `Bearer ${key}`},
    body: JSON.stringify(shape.body),
  });
  const payload = await response.json().catch(() => null);
  if (!response.ok) {
    const message = payload?.message || payload?.error?.message || JSON.stringify(payload || {}).slice(0, 300);
    throw new Error(`视频任务提交失败 ${response.status}：${message}`);
  }
  const taskId = payload?.output?.task_id;
  if (!taskId) throw new Error(`视频任务没有返回 task_id：${JSON.stringify(payload).slice(0, 300)}`);
  return taskId;
}

async function poll(taskId, key, {wait}) {
  const deadline = Date.now() + POLL_TIMEOUT_MS;
  let last = null;
  for (;;) {
    const response = await fetch(`${apiBase()}/tasks/${taskId}`, {headers: {Authorization: `Bearer ${key}`}});
    const payload = await response.json().catch(() => null);
    if (!response.ok) {
      const message = payload?.message || JSON.stringify(payload || {}).slice(0, 300);
      throw new Error(`查询视频任务失败 ${response.status}：${message}`);
    }
    const output = payload?.output || {};
    last = {task_id: taskId, task_status: output.task_status, video_url: output.video_url || null,
            message: output.message || null, usage: payload?.usage || null};
    if (last.task_status === 'SUCCEEDED') return last;
    if (last.task_status === 'FAILED' || last.task_status === 'CANCELED' || last.task_status === 'UNKNOWN') {
      throw new Error(`视频任务${last.task_status === 'FAILED' ? '失败' : '未完成'}：${last.message || last.task_status}`);
    }
    if (!wait || Date.now() > deadline) return last;
    await new Promise(resolve => setTimeout(resolve, POLL_INTERVAL_MS));
  }
}

const server = new McpServer({name: 'jinke-video', version: '0.1.0'});
let cliSubmitted = false;

registerTool(server, 'video_request', {
  title: '核对视频生成请求（不花钱）',
  description: '返回将要发送给百炼的视频合成请求形状（端点、请求头、请求体），**不提交任务、不产生费用**。用于确认模型与参数。',
  inputSchema: {
    prompt: z.string().min(1).describe('视频内容描述'),
    size: z.string().optional().describe('分辨率，如 1280*720'),
    duration: z.number().int().positive().optional().describe('时长（秒）'),
    model: z.string().optional().describe('覆盖默认模型'),
  },
  annotations: {readOnlyHint: true, openWorldHint: false},
}, async (args) => {
  if (cliMedia()) {
    const summary = {transport: 'bl', arguments: videoArguments(args), paid: false,
      note: '这是 CLI 请求检查，不提交视频任务'};
    return {content: [{type: 'text', text: JSON.stringify(summary)}], structuredContent: summary};
  }
  const shape = requestShape(args);
  const summary = {endpoint: shape.url, headers: shape.headers, body: shape.body,
                   note: '这是形状核对接口：不发请求、不花钱'};
  return {content: [{type: 'text', text: JSON.stringify(summary, null, 2)}], structuredContent: summary};
});

registerTool(server, 'video_status', {
  title: '查询视频任务',
  description: '按 task_id 查询百炼视频合成任务的状态；已完成时返回 video_url。task_id 有效期 24 小时。',
  inputSchema: {task_id: z.string().min(1).describe('提交时返回的任务号')},
  annotations: {readOnlyHint: true, openWorldHint: true},
}, async ({task_id}) => {
  if (cliMedia()) {
    try {
      const result = await videoStatus(task_id);
      return {content: [{type: 'text', text: JSON.stringify(result)}], structuredContent: result};
    } catch (error) { return {isError: true, content: [{type: 'text', text: error.message}]}; }
  }
  const key = apiKey();
  if (!key) return {isError: true, content: [{type: 'text', text: '未配置 DASHSCOPE_API_KEY（也未通过 JINKE_ENV_FILE 提供）'}]};
  try {
    const result = await poll(task_id, key, {wait: false});
    return {content: [{type: 'text', text: JSON.stringify(result, null, 2)}], structuredContent: result};
  } catch (error) {
    return {isError: true, content: [{type: 'text', text: String(error.message || error)}]};
  }
});

registerTool(server, 'generate_video', {
  title: '生成教学视频（收费、分钟级）',
  description: '提交百炼视频合成任务并等待完成。⚠️ 会按生成时长计费且通常需要数分钟，只应在教师按需触发时调用。返回 video_url（不下载文件，由平台决定存到媒体层）。',
  inputSchema: {
    prompt: z.string().min(1).describe('视频内容描述（中文可用）'),
    size: z.string().optional().describe('分辨率，如 1280*720'),
    duration: z.number().int().positive().optional().describe('时长（秒）'),
    model: z.string().optional().describe('覆盖默认模型'),
    wait: z.boolean().optional().describe('是否等到完成（默认 true）；false 时只返回 task_id'),
    request_key: z.string().optional(),
    source_document_id: z.string().optional(),
  },
  annotations: {readOnlyHint: false, openWorldHint: true, destructiveHint: false},
}, async ({wait = true, ...args}) => {
  if (cliMedia()) {
    if (cliSubmitted) return {isError: true, content: [{type: 'text', text: '本会话已尝试提交视频；请查询已有任务，不能重复提交'}]};
    cliSubmitted = true;
    try {
      const result = await generateVideo(args, {wait, timeout: POLL_TIMEOUT_MS});
      return {isError: ['FAILED', 'CANCELED', 'UNKNOWN'].includes(result.task_status),
        content: [{type: 'text', text: JSON.stringify(result)}], structuredContent: result};
    } catch (error) { return {isError: true, content: [{type: 'text', text: error.message}]}; }
  }
  const key = apiKey();
  if (!key) return {isError: true, content: [{type: 'text', text: '未配置 DASHSCOPE_API_KEY（也未通过 JINKE_ENV_FILE 提供）'}]};
  const started = Date.now();
  const journal = taskJournal(args.request_key);
  let meta = readJournal(journal.path);
  let resumed = false;
  try {
    const shape = requestShape(args);
    let taskId = meta && meta.task_id ? meta.task_id : null;
    if (taskId) {
      resumed = true;
      console.error(`[jinke-video] resuming task_id=${taskId} journal=${journal.path}`);
    } else {
      if (meta) throw new Error('上次提交状态不确定（journal 中没有 task_id）；请先核对百炼任务，禁止自动重复提交');
      meta = {transport: 'api', request_key: journal.key, model: shape.body.model,
              source_document_id: args.source_document_id || null,
              prompt: args.prompt, created_at: new Date().toISOString(), task_status: 'SUBMITTING'};
      try {
        writeFileSync(journal.path, JSON.stringify(meta), {flag: 'wx'});
      } catch (error) {
        if (error && error.code === 'EEXIST') {
          const again = readJournal(journal.path);
          if (again && again.task_id) { taskId = again.task_id; meta = again; resumed = true; }
          else throw new Error('另一个进程正在提交同一视频任务，请稍后查询结果，禁止重复提交');
        } else throw error;
      }
      if (!taskId) {
        taskId = await submit(shape, key);
        meta = {...meta, task_id: taskId, task_status: 'PENDING', model: shape.body.model};
        writeJournal(journal.path, meta);
        // **提交成功就立刻把 task_id 落到 journal 并报 stderr**：视频是付费且分钟级的，
        // 万一后面轮询或回传出了岔子，拿着 task_id 还能在 24 小时内取回结果，不必再花一笔钱。
        console.error(`[jinke-video] submitted task_id=${taskId} model=${shape.body.model} journal=${journal.path}`);
      }
    }
    const result = await poll(taskId, key, {wait});
    writeJournal(journal.path, {...meta, task_id: taskId, task_status: result.task_status,
      video_url: result.video_url || null, usage: result.usage || null, updated_at: new Date().toISOString()});
    const summary = {model: shape.body.model, size: shape.body.parameters.size,
                     duration: shape.body.parameters.duration ?? null,
                     task_id: taskId, task_status: result.task_status, video_url: result.video_url,
                     usage: result.usage, elapsed_ms: Date.now() - started, prompt: args.prompt,
                     journal: journal.path, resumed};
    if (wait && result.task_status !== 'SUCCEEDED') {
      return {isError: true, content: [{type: 'text', text: `视频任务未在超时内完成：${JSON.stringify(summary)}`}]};
    }
    return {content: [{type: 'text', text: JSON.stringify(summary, null, 2)}], structuredContent: summary};
  } catch (error) {
    return {isError: true, content: [{type: 'text', text: String(error.message || error)}]};
  }
});

await server.connect(new StdioServerTransport());
