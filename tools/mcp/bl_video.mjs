import {mkdirSync, writeFileSync, readFileSync, existsSync, renameSync} from 'node:fs';
import {join} from 'node:path';
import {randomUUID} from 'node:crypto';
import {runBl} from './bl_runtime.mjs';


// 原子更新 journal（P1-03）：先写同目录临时文件再 rename，崩溃时不会留下半截 JSON。
function writeJournal(path, meta) {
  const temporary = `${path}.${process.pid}.tmp`;
  writeFileSync(temporary, JSON.stringify(meta));
  renameSync(temporary, path);
}

export function videoArguments({prompt, size, duration, model}) {
  const args = ['video', 'generate', '--prompt', prompt, '--async'];
  if (model) args.push('--model', model);
  if (duration) args.push('--duration', String(duration));
  if (size) {
    if (!['1280*720', '1920*1080', '720*1280', '1080*1920'].includes(size)) throw new Error('CLI 视频目前支持 720P / 1080P 的横屏或竖屏');
    args.push('--resolution', size.includes('1080') ? '1080P' : '720P', '--ratio', size.startsWith('720*') || size.startsWith('1080*') ? '9:16' : '16:9');
  }
  return args;
}
export function normalizeVideo(payload, taskId) {
  const data = payload.output || payload.data || payload;
  return {task_id: data.task_id || payload.task_id || taskId,
    task_status: data.task_status || payload.task_status || data.status,
    video_url: data.video_url || payload.video_url || data.results?.[0]?.url || null,
    message: data.message || null, usage: payload.usage || null};
}
export async function videoStatus(taskId) {
  return normalizeVideo(await runBl(['video', 'task', 'get', '--task-id', taskId]), taskId);
}
export async function generateVideo(args, {wait = true, timeout = 900000, invoke = runBl} = {}) {
  const started = Date.now();
  const directory = join(process.env.JINKE_ROOT, 'backend/data/media-tasks');
  mkdirSync(directory, {recursive: true});
  const key = args.request_key || randomUUID();
  if (!/^[a-f0-9-]{32,64}$/.test(key)) throw new Error('视频请求编号无效');
  const journal = join(directory, key + '.json');
  let meta;
  if (existsSync(journal)) {
    meta = JSON.parse(readFileSync(journal, 'utf8'));
    if (!meta.task_id) throw new Error('上次提交状态不确定，请先核对百炼任务；禁止自动重复提交');
  } else {
    meta = {transport: 'bl', model: args.model || 'cli-default', created_at: new Date().toISOString(),
      source_document_id: args.source_document_id, task_status: 'SUBMITTING'};
    // Exclusive create also prevents concurrent duplicate paid submissions.
    writeFileSync(journal, JSON.stringify(meta), {flag: 'wx'});
    const submitted = normalizeVideo(await invoke(videoArguments(args), 120000));
    submitted.task_status ||= 'PENDING';
    if (!submitted.task_id) throw new Error('百炼 CLI 未返回视频任务号，不能自动重新提交');
    meta = {...meta, ...submitted};
    writeFileSync(journal, JSON.stringify(meta));
  }
  const submitted = meta;
  let result = submitted;
  while (wait && !['SUCCEEDED', 'FAILED', 'CANCELED', 'UNKNOWN'].includes(result.task_status)) {
    if (Date.now() - started >= timeout) return {...result, journal, pending: true};
    await new Promise(done => setTimeout(done, 5000));
    try { result = normalizeVideo(await invoke(['video', 'task', 'get', '--task-id', submitted.task_id]), submitted.task_id); }
    catch { return {...result, journal, pending: true, notice: '任务已提交，查询暂时失败；重试将查询已有任务'}; }
    writeJournal(journal, {...meta, ...result});
  }
  return {...result, transport: 'bl', journal, model: args.model || 'cli-default',
    elapsed_ms: Date.now() - started, prompt: args.prompt};
}
