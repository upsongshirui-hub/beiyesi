#!/usr/bin/env node
/** DSH speech tool, backed by the already authenticated Bailian CLI. */
import {McpServer} from '@modelcontextprotocol/sdk/server/mcp.js';
import {StdioServerTransport} from '@modelcontextprotocol/sdk/server/stdio.js';
import {z} from 'zod';
import {mkdirSync, mkdtempSync, readFileSync, renameSync, statSync, writeFileSync, rmSync} from 'node:fs';
import {join, resolve, dirname} from 'node:path';
import {fileURLToPath} from 'node:url';
import {runBl} from './bl_runtime.mjs';
import {registerTool} from './tool_gate.mjs';

const ROOT = process.env.JINKE_ROOT || resolve(dirname(fileURLToPath(import.meta.url)), '../..');
const SAFE_MP3_NAME = /^[0-9a-f]{64}\.mp3$/;
const server = new McpServer({name: 'jinke-media', version: '1.1.0'});
registerTool(server, 'synthesize_audio', {
  title: '教学讲解配音', description: '按平台确认的文字、模型与音色生成 MP3，复用百炼 CLI 登录。',
  inputSchema: {text: z.string().min(1).max(20000), model: z.string().min(1),
    voice: z.string().min(1), rate: z.number().min(0.5).max(2)},
}, async ({text, model, voice, rate}) => {
  const root = join(ROOT, 'backend/data/speech-tmp');
  mkdirSync(root, {recursive: true});
  const directory = mkdtempSync(join(root, 'speech-'));
  try {
    const input = join(directory, 'text.txt');
    const output = join(directory, 'audio.mp3');
    writeFileSync(input, text, 'utf8');
    await runBl(['speech', 'synthesize', '--text-file', input, '--model', model,
      '--voice', voice, '--rate', String(rate), '--format', 'mp3', '--out', output], 180000);
    const audio = readFileSync(output);
    if (!audio.length) throw new Error('百炼返回空音频');
    const result = {transport: 'bl', model, format: 'mp3', bytes: audio.length,
      audio_base64: audio.toString('base64'), words: []};
    return {content: [{type: 'text', text: JSON.stringify({transport: 'bl', model, bytes: audio.length})}],
      structuredContent: result};
  } finally { rmSync(directory, {recursive: true, force: true}); }
});

registerTool(server, 'synthesize_audio_batch', {
  title: '批量教学讲解配音', description: '按平台批量清单并发调用百炼 CLI 生成多句 MP3，减少重复启动开销。',
  inputSchema: {batch_path: z.string().min(1)},
}, async ({batch_path}) => {
  const spec = JSON.parse(readFileSync(resolve(batch_path), 'utf8'));
  const model = String(spec.model || '');
  const voice = String(spec.voice || '');
  const rate = Number(spec.rate || 1);
  const outputDir = resolve(String(spec.output_dir || ''));
  const items = Array.isArray(spec.items) ? spec.items : [];
  if (!model || !voice || !outputDir || !items.length) {
    throw new Error('批量配音清单缺少必要字段');
  }
  mkdirSync(outputDir, {recursive: true});
  const root = join(ROOT, 'backend/data/speech-tmp');
  mkdirSync(root, {recursive: true});
  const tempDir = mkdtempSync(join(root, 'speech-batch-'));
  const concurrency = Math.max(1, Math.min(6, Number(spec.concurrency) || 5));
  const completed = [];
  const failed = [];
  let cursor = 0;

  async function worker() {
    while (true) {
      const idx = cursor++;
      if (idx >= items.length) return;
      const item = items[idx] || {};
      const id = String(item.id || '');
      const text = String(item.text || '');
      const filename = String(item.filename || '');
      if (!id || !text || !SAFE_MP3_NAME.test(filename)) {
        failed.push({id, error: '无效的配音条目或文件名'});
        continue;
      }
      const input = join(tempDir, `in-${idx}.txt`);
      const tempOut = join(outputDir, `${filename}.${process.pid}.${idx}.tmp`);
      const finalOut = join(outputDir, filename);
      try {
        writeFileSync(input, text, 'utf8');
        await runBl(['speech', 'synthesize', '--text-file', input, '--model', model,
          '--voice', voice, '--rate', String(rate), '--format', 'mp3', '--out', tempOut], 180000);
        const bytes = statSync(tempOut).size;
        if (!bytes) throw new Error('百炼返回空音频');
        renameSync(tempOut, finalOut);
        completed.push({id, filename, bytes});
      } catch (err) {
        rmSync(tempOut, {force: true});
        failed.push({id, error: String(err?.message || '语音合成失败').slice(0, 200), code: String(err?.code || 'TTS_FAILED')});
      }
    }
  }

  try {
    await Promise.all(Array.from({length: Math.min(concurrency, items.length)}, () => worker()));
    const result = {transport: 'bl', model, completed, failed};
    return {
      content: [{type: 'text', text: JSON.stringify({transport: 'bl', model, completed: completed.length, failed: failed.length})}],
      structuredContent: result,
    };
  } finally {
    rmSync(tempDir, {recursive: true, force: true});
  }
});
await server.connect(new StdioServerTransport());
