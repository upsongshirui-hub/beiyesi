#!/usr/bin/env node
/**
 * 最小 MCP server（S2 spike / §8.1 T7.4-S2）。
 *
 * 为什么工具读的是**平台自己的 OpenAPI 契约快照**，而不是一个 echo：
 * 这样一次调用就能拿到**可核对的事实**（路径数、方法数、匹配到的路径），
 * 从而同时证明两件事——「DSH 注册了我的工具」和「我拿到了真实结果」；
 * echo 只能证明通路打通，证明不了数据真的来自我的进程。
 *
 * 由 dsh-mcp-client 以 stdio 拉起；工具在模型侧的名字是
 * `mcp__<serverName>__contract_summary`。
 *
 * 依赖：只使用 DSH 自带的 @modelcontextprotocol/sdk 与 zod，无需额外安装。
 * ⚠️ 因为 ESM 解析不认 NODE_PATH，运行副本必须放在
 * `$DSH_HOME/profiles/<profile>/` 之下（那里能向上找到 profiles/node_modules）。
 * 见 tools/mcp/spike-s2.ps1；生产化时应改为声明自己的依赖（平台侧工具用 Python SDK
 * 更贴合后端），这属于 T7.x 的待定项。
 */
import {readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
import {dirname, join} from 'node:path';
import {z} from 'zod';
import {McpServer} from '@modelcontextprotocol/sdk/server/mcp.js';
import {StdioServerTransport} from '@modelcontextprotocol/sdk/server/stdio.js';

const HERE = dirname(fileURLToPath(import.meta.url));
const ROOT = process.env.JINKE_ROOT || join(HERE, '..', '..');
const SNAPSHOT = join(ROOT, 'docs', 'contracts', 'openapi-current.json');
const METHODS = new Set(['get', 'post', 'put', 'patch', 'delete']);

const server = new McpServer({name: 'jinke-platform', version: '0.1.0'});

server.registerTool('contract_summary', {
  title: 'OpenAPI 契约摘要',
  description: '读取津课平台已提交的 OpenAPI 契约快照，返回路径数、方法数，以及（可选按前缀过滤后的）路径清单。只读，不发网络请求。',
  inputSchema: {
    prefix: z.string().optional().describe('只看路径以此开头的接口，例如 /api/v1/narrations'),
  },
  annotations: {readOnlyHint: true, idempotentHint: true, openWorldHint: false},
}, async ({prefix}) => {
  let schema;
  try {
    schema = JSON.parse(readFileSync(SNAPSHOT, 'utf8'));
  } catch (error) {
    return {isError: true, content: [{type: 'text', text: `读不到契约快照 ${SNAPSHOT}：${error.message}`}]};
  }
  const entries = Object.entries(schema.paths ?? {}).filter(([path]) => !prefix || path.startsWith(prefix));
  const operations = entries.reduce(
    (total, [, item]) => total + Object.keys(item).filter(method => METHODS.has(method)).length, 0);
  const summary = {
    openapi: schema.openapi,
    title: schema.info?.title,
    snapshot: 'docs/contracts/openapi-current.json',
    prefix: prefix ?? null,
    paths: entries.length,
    operations,
    matched: entries.map(([path]) => path),
  };
  return {
    content: [{type: 'text', text: JSON.stringify(summary, null, 2)}],
    structuredContent: summary,
  };
});

await server.connect(new StdioServerTransport());
