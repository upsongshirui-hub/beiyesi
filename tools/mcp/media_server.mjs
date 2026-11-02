#!/usr/bin/env node
/** DSH speech tool, backed by the already authenticated Bailian CLI. */
import {McpServer} from '@modelcontextprotocol/sdk/server/mcp.js';
import {StdioServerTransport} from '@modelcontextprotocol/sdk/server/stdio.js';
import {z} from 'zod';
import {mkdirSync, mkdtempSync, readFileSync, writeFileSync, rmSync} from 'node:fs';
import {join, resolve, dirname} from 'node:path';
import {fileURLToPath} from 'node:url';
import {runBl} from './bl_runtime.mjs';
import {registerTool} from './tool_gate.mjs';

const ROOT = process.env.JINKE_ROOT || resolve(dirname(fileURLToPath(import.meta.url)), '../..');
const server = new McpServer({name: 'jinke-media', version: '1.0.0'});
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
await server.connect(new StdioServerTransport());
