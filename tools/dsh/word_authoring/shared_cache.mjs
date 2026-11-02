/** Server-owned cache for public dependencies only. Never stores workspace outputs. */
import {closeSync, copyFileSync, fstatSync, lstatSync, mkdirSync, openSync, readFileSync,
  readdirSync, renameSync, rmSync, unlinkSync, writeFileSync, constants} from 'node:fs';
import {basename, dirname, isAbsolute, join, parse, resolve} from 'node:path';
import {createHash, randomUUID} from 'node:crypto';

const DAY = 24 * 60 * 60 * 1000;
const SHA = /^[a-f0-9]{64}$/;
const WHEEL = /^[A-Za-z0-9][A-Za-z0-9_.+-]*\.whl$/;
const PACKAGE = /^[A-Za-z][A-Za-z0-9_.-]*(?:==[A-Za-z0-9_.+-]+)?$/;
const digest = value => createHash('sha256').update(value).digest('hex');
const pause = new Int32Array(new SharedArrayBuffer(4));

function renameAtomic(source, target) {
  // Windows briefly denies replacement while another worker has the old metadata open.
  for (let attempt = 0; ; attempt++) {
    pathWithoutLinks(target, {missing: true});
    try {renameSync(source, target); return;} catch (error) {
      if (!['EPERM', 'EBUSY', 'EACCES'].includes(error.code) || attempt >= 30) throw error;
      Atomics.wait(pause, 0, 0, 5);
    }
  }
}

function pathWithoutLinks(path, {missing = false, directory = false} = {}) {
  const full = resolve(path), root = parse(full).root;
  let current = root;
  for (const part of full.slice(root.length).split(/[\\/]/).filter(Boolean)) {
    current = join(current, part);
    let info;
    try {info = lstatSync(current);} catch (error) {
      if (missing && error.code === 'ENOENT') return full;
      throw error;
    }
    if (info.isSymbolicLink()) throw new Error('Cache paths must not contain links');
    if (current !== full && !info.isDirectory()) throw new Error('Invalid cache parent directory');
    if (current === full && directory && !info.isDirectory()) throw new Error('Expected a cache directory');
  }
  return full;
}

function directory(path) {
  const full = pathWithoutLinks(path, {missing: true});
  mkdirSync(full, {recursive: true});
  return pathWithoutLinks(full, {directory: true});
}

function readRegular(path) {
  pathWithoutLinks(path);
  const before = lstatSync(path);
  if (!before.isFile()) throw new Error('Expected a regular cache file');
  const fd = openSync(path, constants.O_RDONLY | (constants.O_NOFOLLOW || 0));
  try {
    const opened = fstatSync(fd);
    if (!opened.isFile() || opened.dev !== before.dev || opened.ino !== before.ino) throw new Error('Cache file changed while opening');
    return readFileSync(fd);
  } finally {closeSync(fd);}
}

function readJson(path) {
  const contents = readRegular(path);
  if (contents.length > 1024 * 1024) throw new Error('Cache metadata exceeds its size limit');
  return JSON.parse(contents.toString('utf8'));
}

function atomicJson(path, value) {
  pathWithoutLinks(path, {missing: true});
  const temporary = join(dirname(path), `.entry-${randomUUID()}.tmp`);
  try {
    writeFileSync(temporary, JSON.stringify(value), {flag: 'wx'});
    renameAtomic(temporary, path);
  } finally {try {unlinkSync(temporary);} catch {}}
}

function publicUrl(value) {
  if (typeof value !== 'string' || value.length > 8192) throw new Error('Invalid public resource URL');
  const url = new URL(value);
  if (!['https:', 'http:'].includes(url.protocol) || url.username || url.password || url.hash) throw new Error('Invalid public resource URL');
  return url.href;
}

function pinnedUrl(value) {
  // Stable numeric release segments and content-addressed revisions can be reused indefinitely.
  const url = new URL(value), path = url.pathname;
  // A numeric-looking directory after a mutable Git ref does not pin its bytes.
  // raw.githubusercontent.com/<owner>/<repo>/<40-hex commit>/<path> is pinned;
  // branch and tag refs retain the normal refresh interval.
  if (url.hostname === 'raw.githubusercontent.com') return /^\/[^/]+\/[^/]+\/[a-f0-9]{40}(?:\/|$)/i.test(path);
  return /(?:@|\/)v?\d+\.\d+\.\d+(?:[-+][A-Za-z0-9.-]+)?(?:\/|$)/.test(path)
    || /(?:\/|@)[a-f0-9]{40,64}(?:\/|$)/i.test(path);
}

function fresh(metadata, pinned) {
  const saved = Date.parse(metadata.created_at);
  return Number.isFinite(saved) && saved <= Date.now() + 60000 && (pinned || Date.now() - saved <= DAY);
}

function hashFile(path) {
  const contents = readRegular(path);
  if (!contents.length) throw new Error('Empty dependency cache file');
  return {sha256: digest(contents), bytes: contents.length};
}

function canonical(value) {
  if (typeof value === 'string') return value;
  if (!value || typeof value !== 'object' || Array.isArray(value) || Object.getPrototypeOf(value) !== Object.prototype) throw new Error('Invalid Python fingerprint');
  return Object.fromEntries(Object.keys(value).sort().map(key => {
    if (!['string', 'number', 'boolean'].includes(typeof value[key]) || typeof value[key] === 'number' && !Number.isFinite(value[key])) throw new Error('Invalid Python fingerprint');
    return [key, value[key]];
  }));
}

function wheelIdentity(packages, pythonFingerprint) {
  if (!Array.isArray(packages) || !packages.length || packages.length > 100 || packages.some(value => typeof value !== 'string' || !PACKAGE.test(value))) throw new Error('Invalid dependency package list');
  const normalized = [...new Set(packages.map(value => value.replace(/^([^=]+)/, name => name.toLowerCase().replace(/[-_.]+/g, '-'))))].sort();
  const fingerprint = canonical(pythonFingerprint), serialized = JSON.stringify(fingerprint);
  if (!serialized || serialized === '""' || serialized === '{}' || serialized.length > 8192) throw new Error('Invalid Python fingerprint');
  return {packages: normalized, python_fingerprint: fingerprint,
    key: digest(JSON.stringify({packages: normalized, python_fingerprint: fingerprint}))};
}

export function createSharedCache(root) {
  if (typeof root !== 'string' || !isAbsolute(root)) throw new Error('Shared cache root must be absolute');
  const cacheRoot = directory(root);
  function location(kind, key, create = false) {
    pathWithoutLinks(cacheRoot, {directory: true});
    const path = join(cacheRoot, kind, key);
    return create ? directory(path) : pathWithoutLinks(path, {directory: true});
  }
  function asset(url, expectedSha = null) {
    try {
      url = publicUrl(url);
      if (typeof expectedSha === 'string') expectedSha = expectedSha.toLowerCase();
      if (expectedSha !== null && (typeof expectedSha !== 'string' || !SHA.test(expectedSha))) return null;
      const folder = location('assets', digest(url)), metadata = readJson(join(folder, 'entry.json'));
      if (metadata.version !== 1 || metadata.url !== url || !SHA.test(metadata.sha256)
        || !Number.isSafeInteger(metadata.bytes) || metadata.bytes <= 0 || !fresh(metadata, pinnedUrl(url))
        || expectedSha && expectedSha !== metadata.sha256 || metadata.content_type !== null && typeof metadata.content_type !== 'string'
        || publicUrl(metadata.final_url) !== metadata.final_url) return null;
      const path = join(folder, `${metadata.sha256}.blob`), actual = hashFile(path);
      if (actual.sha256 !== metadata.sha256 || actual.bytes !== metadata.bytes) return null;
      return {path, bytes: actual.bytes, sha256: actual.sha256, content_type: metadata.content_type, final_url: metadata.final_url};
    } catch {return null;}
  }
  function saveAsset(url, source) {
    url = publicUrl(url);
    if (!source || typeof source.path !== 'string' || !isAbsolute(source.path) || !SHA.test(source.sha256)
      || source.content_type !== null && (typeof source.content_type !== 'string' || source.content_type.length > 512)) throw new Error('Invalid resource cache descriptor');
    const finalUrl = publicUrl(source.final_url || url), actual = hashFile(source.path);
    if (actual.sha256 !== source.sha256 || source.bytes !== undefined && source.bytes !== actual.bytes) throw new Error('Resource cache hash or size mismatch');
    const folder = location('assets', digest(url), true), target = join(folder, `${actual.sha256}.blob`);
    const temporary = join(folder, `.asset-${randomUUID()}.tmp`);
    try {
      copyFileSync(source.path, temporary, constants.COPYFILE_EXCL);
      const copied = hashFile(temporary);
      if (copied.sha256 !== actual.sha256 || copied.bytes !== actual.bytes) throw new Error('Resource changed while copying');
      let existing = null;
      try {existing = hashFile(target);} catch {}
      if (!existing || existing.sha256 !== actual.sha256 || existing.bytes !== actual.bytes) renameAtomic(temporary, target);
      atomicJson(join(folder, 'entry.json'), {version: 1, url, ...actual, content_type: source.content_type,
        final_url: finalUrl, created_at: new Date().toISOString()});
    } finally {try {unlinkSync(temporary);} catch {}}
    return asset(url, actual.sha256);
  }
  function wheelhouse(packages, pythonFingerprint) {
    try {
      const identity = wheelIdentity(packages, pythonFingerprint), folder = location('wheelhouses', identity.key);
      const pointer = readJson(join(folder, 'entry.json'));
      if (pointer.version !== 1 || !/^[a-f0-9-]{36}$/.test(pointer.snapshot)) return null;
      const snapshot = pathWithoutLinks(join(folder, pointer.snapshot), {directory: true});
      const metadata = readJson(join(snapshot, 'manifest.json'));
      if (metadata.version !== 1 || metadata.key !== identity.key || JSON.stringify(metadata.packages) !== JSON.stringify(identity.packages)
        || JSON.stringify(metadata.python_fingerprint) !== JSON.stringify(identity.python_fingerprint)
        || !fresh(metadata, identity.packages.every(value => value.includes('==')))
        || !Array.isArray(metadata.files) || !metadata.files.length || metadata.files.length > 500) return null;
      const wheelFolder = pathWithoutLinks(join(snapshot, 'wheels'), {directory: true});
      const entries = readdirSync(wheelFolder, {withFileTypes: true}), seen = new Set();
      if (entries.length !== metadata.files.length) return null;
      for (const file of metadata.files) {
        if (!file || typeof file.name !== 'string' || !WHEEL.test(file.name) || basename(file.name) !== file.name
          || seen.has(file.name.toLowerCase()) || !SHA.test(file.sha256) || !Number.isSafeInteger(file.bytes) || file.bytes <= 0) return null;
        seen.add(file.name.toLowerCase());
        const actual = hashFile(join(wheelFolder, file.name));
        if (actual.sha256 !== file.sha256 || actual.bytes !== file.bytes) return null;
      }
      if (entries.some(entry => !entry.isFile() || !seen.has(entry.name.toLowerCase()))) return null;
      return {path: wheelFolder, files: metadata.files.map(file => ({...file})), packages: [...identity.packages],
        python_fingerprint: identity.python_fingerprint, created_at: metadata.created_at};
    } catch {return null;}
  }
  function saveWheelhouse(packages, pythonFingerprint, sourceFolder) {
    const identity = wheelIdentity(packages, pythonFingerprint);
    if (typeof sourceFolder !== 'string' || !isAbsolute(sourceFolder)) throw new Error('Wheelhouse source must be absolute');
    pathWithoutLinks(sourceFolder, {directory: true});
    const entries = readdirSync(sourceFolder, {withFileTypes: true});
    if (!entries.length || entries.length > 500 || entries.some(entry => !entry.isFile() || !WHEEL.test(entry.name))) throw new Error('Wheelhouse may contain only regular wheel files');
    const names = new Set(), files = entries.sort((a, b) => a.name.localeCompare(b.name)).map(entry => {
      if (names.has(entry.name.toLowerCase())) throw new Error('Duplicate wheel filename');
      names.add(entry.name.toLowerCase());
      return {name: entry.name, ...hashFile(join(sourceFolder, entry.name))};
    });
    const folder = location('wheelhouses', identity.key, true), id = randomUUID();
    const temporary = join(folder, `.snapshot-${id}.tmp`), target = join(folder, id);
    directory(join(temporary, 'wheels'));
    try {
      for (const file of files) {
        const copiedPath = join(temporary, 'wheels', file.name);
        copyFileSync(join(sourceFolder, file.name), copiedPath, constants.COPYFILE_EXCL);
        const copied = hashFile(copiedPath);
        if (copied.sha256 !== file.sha256 || copied.bytes !== file.bytes) throw new Error('Wheel changed while copying');
      }
      writeFileSync(join(temporary, 'manifest.json'), JSON.stringify({version: 1, key: identity.key,
        packages: identity.packages, python_fingerprint: identity.python_fingerprint, files, created_at: new Date().toISOString()}), {flag: 'wx'});
      renameSync(temporary, target);
      atomicJson(join(folder, 'entry.json'), {version: 1, snapshot: id});
    } finally {
      // Only an unpublished, server-created snapshot inside this exact cache key may be removed.
      if (dirname(resolve(temporary)) === resolve(folder) && basename(temporary) === `.snapshot-${id}.tmp`) {
        try {rmSync(temporary, {recursive: true, force: true});} catch {}
      }
    }
    return wheelhouse(packages, pythonFingerprint);
  }
  return {asset, saveAsset, wheelhouse, saveWheelhouse};
}
