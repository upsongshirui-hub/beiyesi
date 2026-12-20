/** Select the backend-pinned runtime while retaining legacy request compatibility. */
import {readFileSync} from 'node:fs';
import {isAbsolute} from 'node:path';
import {selectRuntime} from './runtime_router.mjs';

function fail(code, message) {
  process.stdout.write(JSON.stringify({error: {code, message, diagnostics: []}}));
  process.exitCode = 2;
}

let request;
try {
  request = JSON.parse(readFileSync(0, 'utf8').replace(/^\uFEFF/, ''));
  if (!request || typeof request !== 'object' || Array.isArray(request)
    || typeof request.workspace !== 'string' || !isAbsolute(request.workspace)
    || !['making', 'reviewing', 'revising', 'rechecking'].includes(request.stage)) throw Error('invalid request');
} catch {
  fail('WORD_REQUEST_INVALID', 'Word制作请求无效，请检查作业和阶段信息');
}

if (!process.exitCode) {
  let routing = null;
  try {routing = JSON.parse(readFileSync(new URL('./runtime-routing.json', import.meta.url), 'utf8'));} catch { /* Preserve the legacy path when routing metadata is unavailable. */ }
  let selected;
  try {
    selected = selectRuntime(request, routing);
  } catch {
    fail('WORD_RUNTIME_REQUEST_INVALID', 'Word制作运行身份或执行配置无效，请检查任务配置');
  }
  if (!process.exitCode) {
    globalThis[Symbol.for('jinke.word.runtime.request')] = request;
    try {
      if (selected === 'efficient') await import('../word_runtime_efficient.mjs');
      else await import('../word_runtime_legacy_20261021.mjs');
    } catch {
      fail('WORD_RUNTIME_DISPATCH_FAILED', 'Word制作运行时未能启动，请检查平台服务');
    }
  }
}
