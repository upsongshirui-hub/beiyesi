/** Structured delivery is an actual tool result, never an inferred assistant summary. */
import {readFileSync, writeFileSync} from 'node:fs';
import {z} from 'zod';
import Ajv from 'ajv';
import {McpServer} from '@modelcontextprotocol/sdk/server/mcp.js';
import {StdioServerTransport} from '@modelcontextprotocol/sdk/server/stdio.js';
const request = JSON.parse(readFileSync(process.env.JINKE_DSH_REQUEST, 'utf8'));
const validate = new Ajv({strict: false, allErrors: true}).compile(request.schema);
const server = new McpServer({name: 'jinke-authoring-result', version: '1.0.0'});
server.registerTool('submit_result', {description: '提交制作结果，必须符合下列 JSON Schema：' + JSON.stringify(request.schema),
  inputSchema: {result: z.record(z.string(), z.unknown())}, annotations: {openWorldHint: false, destructiveHint: false}},
  async ({result}) => {
    if (!validate(result)) return {isError: true, content: [{type: 'text', text: JSON.stringify({errors: validate.errors})}]};
    writeFileSync(process.env.JINKE_DSH_OUTPUT, JSON.stringify(result));
    return {content: [{type: 'text', text: JSON.stringify({accepted: true})}], structuredContent: {accepted: true}};
  });
await server.connect(new StdioServerTransport());
