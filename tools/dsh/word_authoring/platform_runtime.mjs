import {join, isAbsolute} from 'node:path';
import {homedir} from 'node:os';

export function wordPython(root, env = process.env, platform = process.platform) {
  const value = env.JINKE_WORD_PYTHON || join(root, '.venv', platform === 'win32' ? 'Scripts/python.exe' : 'bin/python');
  if (!isAbsolute(value)) throw Error('JINKE_WORD_PYTHON must be an absolute executable path');
  return value;
}

// Only these service-owned settings reach trusted render/browser helpers.
// They never enter the environment of generated Python experiments.
export function helperRuntimeEnvironment(env = process.env, platform = process.platform) {
  const values = Object.fromEntries(['JINKE_WORD_BROWSER', 'JINKE_WORD_BROWSER_CHANNEL', 'JINKE_WORD_RENDERER',
    'JINKE_LIBREOFFICE_BIN', 'PLAYWRIGHT_BROWSERS_PATH', 'XDG_CACHE_HOME']
    .filter(key => env[key]).map(key => [key, env[key]]));
  // Trusted browser helpers use an isolated HOME. Preserve the service's cache
  // location explicitly so Playwright selects the same revision as diagnostics.
  if (!values.PLAYWRIGHT_BROWSERS_PATH && platform !== 'win32') {
    values.PLAYWRIGHT_BROWSERS_PATH = platform === 'darwin' ? join(homedir(), 'Library/Caches/ms-playwright')
      : join(env.XDG_CACHE_HOME || join(homedir(), '.cache'), 'ms-playwright');
  }
  return values;
}
