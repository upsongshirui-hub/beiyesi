#!/usr/bin/env node
/**
 * 津课平台的**联网检索** MCP 工具（视频「补充制作方向」的资料搜集）。
 *
 * 背景：用户要求"老师补充制作方向 → 平台做资料搜集 → 再结合课件制作"。
 * 平台自身没有检索能力，但本机装了百炼 CLI（`bl`），它提供 DashScope MCP WebSearch。
 * 按项目架构（平台直连 MCP 工具），这里把 `bl search web` 包成一个 MCP 工具。
 *
 * 工具：`web_search`
 *   in : {query, count?}
 *   out: {query, count, results:[{title,url,snippet}], source, notice?}
 *
 * ⚠️ 三条边界：
 *  1. **不编造**：拿不到结果就返回空数组并说明原因，绝不返回假条目；
 *  2. **有超时**：CLI 卡住不能拖死整条流水线（默认 20 秒，可配 JINKE_SEARCH_TIMEOUT_MS）；
 *  3. **不泄漏**：只回传标题/链接/摘要，不回传密钥、原始响应体或命令行。
 */
import {runBl} from './bl_runtime.mjs';
import {registerTool} from './tool_gate.mjs';
import {z} from 'zod';
import {McpServer} from '@modelcontextprotocol/sdk/server/mcp.js';
import {StdioServerTransport} from '@modelcontextprotocol/sdk/server/stdio.js';

const TIMEOUT_MS = Number(process.env.JINKE_SEARCH_TIMEOUT_MS || 20000);

function pickResults(payload) {
  const buckets = [payload?.results, payload?.data?.results, payload?.data,
                   payload?.items, payload?.pages, payload?.documents];
  for (const bucket of buckets) {
    if (Array.isArray(bucket)) return bucket;
  }
  return [];
}

const server = new McpServer({name: 'jinke-web-search', version: '1.0.0'});

registerTool(server, 'web_search', {
  title: '联网检索（资料搜集）',
  description: '为教学视频的"补充制作方向"搜集真实资料：返回标题/链接/摘要。只读，不写文件，不返回任何密钥。',
  inputSchema: {
    query: z.string().min(1).max(300).describe('搜索查询文本'),
    count: z.number().int().min(1).max(10).optional().describe('返回条数，默认 5'),
  },
  annotations: {readOnlyHint: true, openWorldHint: true},
}, async ({query, count}) => {
  const wanted = count || 5;
  let payload;
  try {
    payload = await runBl(['search', 'web', '--query', query, '--count', String(wanted)], TIMEOUT_MS + 5000);
  } catch (error) {
    const body = {query, count: 0, results: [], source: 'unavailable',
                  notice: `检索失败或超时：${String(error.message || error).slice(0, 160)}`};
    return {content: [{type: 'text', text: JSON.stringify(body)}], structuredContent: body};
  }
  const results = pickResults(payload).slice(0, wanted).map(entry => ({
    title: String(entry?.title || entry?.name || '').slice(0, 160),
    url: String(entry?.url || entry?.link || '').slice(0, 500),
    snippet: String(entry?.snippet || entry?.summary || entry?.content || entry?.description || '').slice(0, 500),
  })).filter(entry => entry.title || entry.url || entry.snippet);
  const body = {
    query, count: results.length, results,
    source: results.length ? 'bailian-cli' : 'unavailable',
    notice: results.length ? undefined
      : '检索没有返回可用条目',
  };
  return {content: [{type: 'text', text: JSON.stringify(body)}], structuredContent: body};
});

await server.connect(new StdioServerTransport());
