/** Expose only the platform-requested tool; execute its exact arguments once. */
import {readFileSync, writeFileSync} from 'node:fs';
import {isDeepStrictEqual} from 'node:util';

export function registerTool(server, name, definition, handler) {
  const file = process.env.JINKE_DSH_REQUEST;
  const request = file ? JSON.parse(readFileSync(file, 'utf8')) : null;
  if (request?.tool && request.tool !== name) return;
  let execution;
  server.registerTool(name, definition, async args => {
    if (request?.tool && !isDeepStrictEqual(args, request.arguments)) {
      return {isError: true, content: [{type: 'text', text: '工具参数必须与平台确认的参数完全一致'}]};
    }
    const perform = async () => {
      let result;
      try { result = await handler(args); }
      catch (error) { result = {isError: true, content: [{type: 'text', text: error.message}],
        structuredContent: {error: {code: String(error.code || 'TOOL_FAILED'), message: error.message}}}; }
      if (request?.tool && process.env.JINKE_DSH_OUTPUT) {
        writeFileSync(process.env.JINKE_DSH_OUTPUT, JSON.stringify({tool: name, ...result}));
      }
      return result;
    };
    if (!request?.tool) return perform();
    execution ||= perform();
    return execution;
  });
}
