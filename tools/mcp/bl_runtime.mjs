/** Bailian argument arrays are never interpreted by a command shell. */
import {execFile} from 'node:child_process';
import {existsSync} from 'node:fs';
import {resolve, dirname} from 'node:path';
import {fileURLToPath} from 'node:url';
const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '../..');
export const LOCAL_BL = resolve(ROOT, '.tools/bailian/node_modules/bailian-cli/dist/bailian.mjs');
const PROJECT_BL = resolve(ROOT, 'node_modules/bailian-cli/dist/bailian.mjs');
export function blCommand() {
  const bin = process.env.JINKE_BL_BIN || (existsSync(PROJECT_BL) ? PROJECT_BL : existsSync(LOCAL_BL) ? LOCAL_BL : 'bl');
  if (/\.(?:mjs|cjs|js)$/i.test(bin)) return {executable: process.execPath, prefix: [bin]};
  if (/\.(?:cmd|bat|ps1)$/i.test(bin)) throw new Error('请将 JINKE_BL_BIN 指向 CLI 的 .mjs 或可执行程序');
  return {executable: existsSync(bin) ? bin : 'bl', prefix: []};
}
export function runBl(args, timeout = 120000) {
  const {executable, prefix} = blCommand();
  const config = process.env.JINKE_BL_CONFIG;
  // Direct-API settings belong to the legacy transport. The CLI owns its
  // credentials and endpoint through the selected profile.
  const env = {...process.env, NO_COLOR: '1'};
  for (const name of ['DASHSCOPE_API_KEY', 'DASHSCOPE_BASE_URL', 'DASHSCOPE_WS_URL', 'DASHSCOPE_WORKSPACE_ID']) delete env[name];
  if (process.env.JINKE_BL_CONFIG_HOME) env.BAILIAN_CONFIG_DIR = resolve(ROOT, process.env.JINKE_BL_CONFIG_HOME);
  return new Promise((resolveCall, reject) => {
    execFile(executable, [...prefix, ...args, ...(config ? ['--config', config] : []), '--output', 'json'],
      {timeout, windowsHide: true, maxBuffer: 32 * 1024 * 1024, env},
      (error, stdout, stderr) => {
        let payload;
        try { payload = JSON.parse(String(stdout).replace(/^\uFEFF/, '').trim()); } catch {}
        // CLI service errors may be written to stderr even in JSON mode.
        // Extract the structured code without exposing the raw diagnostics.
        if (!payload && error) {
          const diagnostics = String(stderr).replace(/^\uFEFF/, '').trim();
          for (let i = diagnostics.indexOf('{'); i >= 0; i = diagnostics.indexOf('{', i + 1)) {
            try { payload = JSON.parse(diagnostics.slice(i)); break; } catch {}
          }
        }
        if (error || payload?.error) {
        const type = payload?.error?.api_code || payload?.error?.type || payload?.error?.cause?.code || (error?.killed ? 'timeout' : 'cli_failed');
          reject(Object.assign(new Error(`百炼 CLI 调用失败：${type}；请检查登录、模型权限或端点`),
            {code: type, exitCode: error?.code}));
        } else if (!payload || typeof payload !== 'object') {
          // CosyVoice streaming commands return the saved filename, even in JSON mode.
          const out = args[0] === 'speech' && args[1] === 'synthesize' ? args[args.indexOf('--out') + 1] : null;
          if (args.includes('--out') && out && existsSync(out) && String(stdout).trim() === out) resolveCall({output_path: out});
          else reject(new Error('百炼 CLI 没有返回 JSON'));
        }
        else resolveCall(payload);
      });
  });
}
export function extractText(payload) {
  if (typeof payload?.text === 'string') return payload.text;
  if (typeof payload?.content === 'string') return payload.content;
  if (typeof payload?.output_text === 'string') return payload.output_text;
  if (typeof payload?.output?.text === 'string') return payload.output.text;
  if (payload?.choices?.[0]?.message?.content) return payload.choices[0].message.content;
  const parts = payload?.output?.filter?.(item => item.type === 'message').flatMap(item => item.content || []) || [];
  return parts.filter(part => typeof part.text === 'string').map(part => part.text).join('\n');
}
export function cliMedia() {
  const value = process.env.JINKE_MEDIA_TRANSPORT || 'api';
  if (!['bl', 'api'].includes(value)) throw new Error('未知多模态执行通道，请配置 bl 或 api');
  return value === 'bl';
}
