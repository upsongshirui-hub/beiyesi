import {existsSync, lstatSync, realpathSync, mkdirSync, readFileSync, appendFileSync} from 'node:fs';
import {resolve, relative, isAbsolute, dirname, join, sep} from 'node:path';

export function createWorkspace(directory) {
  if (!directory || !isAbsolute(directory)) throw Error('workspace 必须是绝对路径');
  const root = realpathSync(directory);
  mkdirSync(join(root, 'output'), {recursive: true});
  const inside = (path, parent) => { const rel = relative(parent, path); return rel === '' || (!rel.startsWith('..' + sep) && rel !== '..' && !isAbsolute(rel)); };
  function pathFor(value, writing = false) {
    if (typeof value !== 'string' || value.includes('\0') || isAbsolute(value)) throw Error('只允许工作区相对路径');
    const target = resolve(root, value);
    const boundary = writing ? join(root, 'output') : root;
    if (!inside(target, boundary) || (!writing && !['input', 'output', 'evidence'].includes(relative(root, target).split(sep)[0]))) {
      throw Error(writing ? '只能写入 output 目录' : '只能读取 input 或 output 目录');
    }
    let cursor = root;
    for (const part of relative(root, target).split(sep).filter(Boolean)) {
      cursor = join(cursor, part);
      if (existsSync(cursor) && (lstatSync(cursor).isSymbolicLink() || !inside(realpathSync(cursor), boundary))) throw Error('不允许链接或重解析目录');
    }
    if (writing) mkdirSync(dirname(target), {recursive: true});
    return target;
  }
  return {root, pathFor, relative: path => relative(root, path).split(sep).join('/')};
}

export function cleanEnvironment(extra = {}) {
  const allowed = ['PATH', 'Path', 'SystemRoot', 'SYSTEMROOT', 'WINDIR', 'COMSPEC', 'PATHEXT', 'PROGRAMFILES', 'ProgramFiles', 'ProgramFiles(x86)', 'PROCESSOR_ARCHITECTURE', 'NUMBER_OF_PROCESSORS', 'USERPROFILE', 'LOCALAPPDATA', 'APPDATA', 'HOMEDRIVE', 'HOMEPATH'];
  return Object.fromEntries([...allowed.filter(name => process.env[name]).map(name => [name, process.env[name]]), ...Object.entries(extra)]);
}

export function redact(text) {
  let value = String(text);
  for (const [key, secret] of Object.entries(process.env)) if (/KEY|TOKEN|PASSWORD|SECRET/i.test(key) && secret?.length > 5) value = value.split(secret).join('<redacted>');
  return value.replace(/(?:sk-[\w-]{12,}|Bearer\s+\S+)/gi, '<redacted>');
}

export function appendEvidence(path, data) {
  mkdirSync(dirname(path), {recursive: true});
  appendFileSync(path, JSON.stringify({...data, at: new Date().toISOString()}) + '\n');
}

export function readEvidence(path) {
  if (!existsSync(path)) return [];
  return readFileSync(path, 'utf8').trim().split('\n').filter(Boolean).map(line => {try {return JSON.parse(line);} catch {return null;}}).filter(Boolean);
}
