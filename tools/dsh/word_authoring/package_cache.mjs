/** Trusted dependency preparation; shared cache locations never enter the tool result. */
import {lstatSync, mkdirSync, mkdtempSync, rmSync} from 'node:fs';
import {basename, dirname, isAbsolute, join, parse, relative, resolve, sep} from 'node:path';
import {pathToFileURL} from 'node:url';

const PACKAGE = /^[A-Za-z][A-Za-z0-9_.-]*(?:==[A-Za-z0-9_.+-]+)?$/;
const FINGERPRINT = 'import json,sys,sysconfig; print(json.dumps({"cache_tag":sys.implementation.cache_tag,"version":".".join(map(str,sys.version_info[:3])),"platform":sysconfig.get_platform()}))';
const RENDERER_PROBE = `import json
renderer = None
try:
    import pypdfium2
    from PIL import Image
    renderer = "pypdfium2"
except Exception:
    try:
        import fitz
        renderer = "fitz"
    except Exception:
        pass
print(json.dumps({"renderer": renderer}))
raise SystemExit(0 if renderer else 1)
`;

function safeDirectory(value) {
  if (typeof value !== 'string' || !isAbsolute(value)) throw new Error('Dependency cache root must be absolute');
  const full = resolve(value), root = parse(full).root;
  let current = root;
  for (const part of full.slice(root.length).split(/[\\/]/).filter(Boolean)) {
    current = join(current, part);
    let info;
    try {info = lstatSync(current);} catch (error) {
      if (error.code !== 'ENOENT') throw error;
      try {mkdirSync(current);} catch (created) {if (created.code !== 'EEXIST') throw created;}
      info = lstatSync(current);
    }
    if (info.isSymbolicLink() || !info.isDirectory()) throw new Error('Dependency cache directories must not be links');
  }
  return full;
}

function jsonOutput(result) {
  if (!result || result.exit_code !== 0 || result.timed_out) return null;
  for (const line of String(result.stdout || '').trim().split(/\r?\n/).reverse()) {
    try {return JSON.parse(line);} catch {}
  }
  return null;
}

export function createPackageInstaller({ws, cache, cacheRoot, python, execute}) {
  if (!ws?.root || typeof ws.pathFor !== 'function' || !cache || typeof execute !== 'function' || typeof python !== 'string') throw new Error('Invalid dependency installer configuration');
  const sharedRoot = safeDirectory(cacheRoot), rel = relative(resolve(ws.root), sharedRoot);
  if (rel === '' || rel !== '..' && !rel.startsWith('..' + sep) && !isAbsolute(rel)) throw new Error('Shared dependencies must not be stored inside a user workspace');
  const downloadRoot = safeDirectory(join(sharedRoot, 'downloads'));
  const hiddenPaths = [sharedRoot, sharedRoot.replace(/\\/g, '/'), pathToFileURL(sharedRoot).href,
    encodeURI(sharedRoot.replace(/\\/g, '/'))].sort((a, b) => b.length - a.length);
  function publicResult(result) {
    const copy = {...result};
    for (const key of ['stdout', 'stderr']) if (typeof copy[key] === 'string') {
      for (const privatePath of hiddenPaths) {
        const escaped = privatePath.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
        copy[key] = copy[key].replace(new RegExp(escaped + '[^\\s"\'<>]*', process.platform === 'win32' ? 'gi' : 'g'), '<shared dependency cache>');
      }
    }
    return copy;
  }
  let fingerprintPromise, queue = Promise.resolve();
  async function fingerprint() {
    fingerprintPromise ??= (async () => {
      const result = await execute(python, ['-I', '-B', '-c', FINGERPRINT], 30000, false, false);
      const parsed = jsonOutput(result);
      if (!parsed || !['cache_tag', 'version', 'platform'].every(key => typeof parsed[key] === 'string' && parsed[key].length > 0 && parsed[key].length < 256)) return null;
      return {cache_tag: parsed.cache_tag, version: parsed.version, platform: parsed.platform};
    })().catch(() => null);
    return fingerprintPromise;
  }
  async function fallbackInstall(packages, reason) {
    const target = ws.pathFor('output/.python-packages', true);
    const result = await execute(python, ['-I', '-m', 'pip', '--isolated', 'install', '--index-url', 'https://pypi.org/simple',
      '--timeout', '20', '--retries', '1', '--disable-pip-version-check', '--no-input', '--no-cache-dir',
      '--target', target, '--upgrade', ...packages], 300000, false, true);
    return {...publicResult(result), cache_hit: false, cached_wheel_count: 0, fallback: true, fallback_reason: reason};
  }
  async function performInstall(packages) {
    const abi = await fingerprint();
    if (!abi) return fallbackInstall(packages, 'python_fingerprint_unavailable');
    let wheels = null, hit = false;
    try {wheels = cache.wheelhouse(packages, abi); hit = Boolean(wheels);} catch {}
    if (!wheels) {
      let temporary;
      try {
        safeDirectory(downloadRoot);
        temporary = mkdtempSync(join(downloadRoot, 'binary-'));
        const downloaded = await execute(python, ['-I', '-m', 'pip', '--isolated', 'download', '--only-binary=:all:',
          '--index-url', 'https://pypi.org/simple', '--dest', temporary, '--timeout', '20', '--retries', '1',
          '--disable-pip-version-check', '--no-input', '--no-cache-dir', ...packages], 300000, false, true);
        if (downloaded.exit_code === 0 && !downloaded.timed_out) {
          cache.saveWheelhouse(packages, abi, temporary);
          // Re-read verifies the published manifest and hashes independently of the writer.
          wheels = cache.wheelhouse(packages, abi);
        }
      } catch {} finally {
        if (temporary && dirname(resolve(temporary)) === resolve(downloadRoot) && basename(temporary).startsWith('binary-')) {
          try {
            const info = lstatSync(temporary);
            if (!info.isSymbolicLink() && info.isDirectory()) rmSync(temporary, {recursive: true, force: true});
          } catch {}
        }
      }
    }
    if (!wheels) return fallbackInstall(packages, 'binary_download_or_cache_unavailable');
    const target = ws.pathFor('output/.python-packages', true);
    const result = await execute(python, ['-I', '-m', 'pip', '--isolated', 'install', '--no-index', '--find-links', wheels.path,
      '--target', target, '--upgrade', '--disable-pip-version-check', '--no-input', '--no-cache-dir', ...packages], 300000, false, false);
    if (result.exit_code !== 0 || result.timed_out) return fallbackInstall(packages, 'cached_wheel_install_failed');
    return {...publicResult(result), cache_hit: hit, cached_wheel_count: wheels.files.length, fallback: false};
  }
  function install(packages) {
    if (!Array.isArray(packages) || !packages.length || packages.length > 15 || packages.some(value => typeof value !== 'string' || !PACKAGE.test(value))) return Promise.reject(new Error('Only package names or exact versions are allowed'));
    const requested = [...packages];
    const operation = queue.then(() => performInstall(requested));
    queue = operation.catch(() => {});
    return operation;
  }
  async function ensureRenderer() {
    async function probe() {
      const result = await execute(python, ['-B', '-c', RENDERER_PROBE], 30000, false, false);
      const parsed = jsonOutput(result), renderer = ['pypdfium2', 'fitz'].includes(parsed?.renderer) ? parsed.renderer : null;
      return {result: publicResult(result), renderer};
    }
    const initial = await probe();
    if (initial.renderer) return {...initial.result, ready: true, renderer: initial.renderer, prepared: false, cache_hit: false, cached_wheel_count: 0, fallback: false};
    const installed = await install(['pypdfium2', 'Pillow']);
    if (installed.exit_code !== 0 || installed.timed_out) return {...installed, ready: false, renderer: null, prepared: true};
    const verified = await probe();
    return {...installed, ready: Boolean(verified.renderer), renderer: verified.renderer, prepared: true,
      exit_code: verified.result.exit_code, timed_out: Boolean(installed.timed_out || verified.result.timed_out),
      renderer_probe: verified.result};
  }
  return {install, ensureRenderer};
}
