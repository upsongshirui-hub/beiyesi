/** Reuse successful, registered tool observations only while their inputs are unchanged.
 * This module never creates or changes evidence, and never replays executable tools.
 */
import {readFileSync, readdirSync, existsSync, statSync} from 'node:fs';
import {join, dirname, isAbsolute} from 'node:path';
import {createHash} from 'node:crypto';

const HASH = /^[a-f0-9]{64}$/;
const PNG = Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]);
const digest = data => createHash('sha256').update(data).digest('hex');
const slash = value => String(value || '').replaceAll('\\', '/');
const plain = value => value !== null && typeof value === 'object' && !Array.isArray(value);

function canonical(value) {
  if (Array.isArray(value)) return value.map(canonical);
  if (plain(value)) return Object.fromEntries(Object.keys(value).sort().filter(key => value[key] !== undefined).map(key => [key, canonical(value[key])]));
  return value;
}

/** Must match AUDIT_VERSION in activity_audit.py (automatic walk-through inside check_site). */
export const ACTIVITY_AUDIT_VERSION = 2;
export const stableHash = value => digest(JSON.stringify(canonical(value)));
export const hashInspectionQuestion = question => digest(String(question));
export function hashSiteRequest(args = {}) {
  return stableHash({entry: args.entry ?? 'index.html', steps: args.steps ?? [], width: args.width ?? 1440, height: args.height ?? 1000});
}

export function createEvidenceReuse({ws, evidenceRoot, stage} = {}) {
  if (!ws?.root || typeof ws.pathFor !== 'function' || typeof ws.relative !== 'function') throw Error('workspace is required');
  // Stage is deliberately not an approval: source/asset hashes, tool requests and
  // genuine registered results determine validity across making and review runs.
  void stage;

  function relativeFile(value) {
    if (typeof value !== 'string' || !value || value.includes('\0')) throw Error('invalid path');
    const relative = slash(isAbsolute(value) ? ws.relative(value) : value);
    if (!relative || relative.includes('\\') || ws.relative(ws.pathFor(relative)) !== relative) throw Error('non-canonical path');
    return relative;
  }
  function file(value, png = false) {
    const relative = relativeFile(value), path = ws.pathFor(relative);
    if (!statSync(path).isFile() || !statSync(path).size) throw Error('missing or empty file');
    const bytes = readFileSync(path);
    if (png && !bytes.subarray(0, PNG.length).equals(PNG)) throw Error('not a PNG');
    return {path: relative, bytes, sha256: digest(bytes)};
  }
  function verifyHashes(hashes) {
    if (!plain(hashes) || !Object.keys(hashes).length) return false;
    return Object.entries(hashes).every(([path, expected]) => HASH.test(expected) && file(path).sha256 === expected);
  }
  function registered(tool) {
    let root;
    try {
      root = evidenceRoot ? ws.pathFor(relativeFile(evidenceRoot)) : ws.pathFor('evidence');
      const relative = slash(ws.relative(root));
      if (relative !== 'evidence' && !/^evidence\/[^/]+$/.test(relative)) return [];
      if (!existsSync(root)) return [];
      const dirs = relative === 'evidence' ? readdirSync(root, {withFileTypes: true}).filter(row => row.isDirectory()).map(row => ws.pathFor(`evidence/${row.name}`)) : [root];
      const values = [], seen = new Set();
      for (const directory of dirs) {
        const ledger = ws.pathFor(slash(ws.relative(join(directory, 'tools.jsonl'))));
        if (!existsSync(ledger) || !statSync(ledger).isFile()) continue;
        for (const line of readFileSync(ledger, 'utf8').split(/\r?\n/)) {
          try {
            const row = JSON.parse(line);
            if (row.ok !== true || row.tool !== tool) continue;
            const path = relativeFile(row.evidence_path);
            if (!/^evidence\/[^/]+\/[^/]+\.json$/.test(path) || dirname(ws.pathFor(path)) !== directory || seen.has(path)) continue;
            const record = JSON.parse(file(path).bytes.toString('utf8'));
            if (record.tool !== tool) continue;
            seen.add(path); values.push({...record, evidence_path: path});
          } catch { /* Partial ledger writes and stale/invalid records are misses. */ }
        }
      }
      return values.sort((a, b) => String(b.at || '').localeCompare(String(a.at || '')));
    } catch {return [];}
  }
  function find(tool, validate, result = record => record) {
    for (const record of registered(tool)) {
      try {if (validate(record)) return {...result(record), evidence_path: record.evidence_path, reused: true};} catch { /* Invalid dependencies never become successful cache hits. */ }
    }
    return null;
  }
  function sameSource(record, path) {
    const source = relativeFile(path);
    return relativeFile(record.source) === source && HASH.test(record.source_sha256) && file(source).sha256 === record.source_sha256;
  }

  function findReadDocx(path = 'input/source.docx') {
    return find('read_docx', record => {
      if (!sameSource(record, path) || record.exit_code !== 0 || record.timed_out !== false || !plain(record.extraction)) return false;
      const extracted = file(record.extraction.path), data = JSON.parse(extracted.bytes.toString('utf8'));
      if (!Array.isArray(data.blocks) || !Array.isArray(data.media) || !Array.isArray(data.ooxml_parts)) return false;
      if (record.extraction_hashes !== undefined && (!verifyHashes(record.extraction_hashes) || record.extraction_hashes[extracted.path] !== extracted.sha256)) return false;
      for (const row of data.media) file(row.path);
      for (const part of data.ooxml_parts) {
        if (typeof part !== 'string' || !part.startsWith('word/') || part.split(/[\\/]/).includes('..')) return false;
        file(slash(join(dirname(ws.pathFor(extracted.path)), 'ooxml', part)));
      }
      return true;
    }, record => ({...record.extraction, path: relativeFile(record.extraction.path), note: '复用已登记的相同DOCX提取结果；段号不是页码，公式仍需按实际内容核验。'}));
  }

  function findRender(path) {
    return find('render_docx', record => {
      if (!sameSource(record, path) || record.exported !== true || record.page_render?.rendered !== true || !Array.isArray(record.page_render.pages) || !record.page_render.pages.length || !plain(record.page_hashes)) return false;
      const pdf = file(record.pdf);
      if (!pdf.bytes.subarray(0, 5).equals(Buffer.from('%PDF-')) || (record.pdf_sha256 !== undefined && record.pdf_sha256 !== pdf.sha256)) return false;
      if (Object.keys(record.page_hashes).length !== record.page_render.pages.length) return false;
      for (let index = 0; index < record.page_render.pages.length; index++) {
        const page = record.page_render.pages[index], image = file(page.image, true);
        if (page.page !== index + 1 || !HASH.test(record.page_hashes[image.path]) || record.page_hashes[image.path] !== image.sha256) return false;
      }
      return true;
    });
  }

  function findInspection(path, question, model) {
    let current;
    try {current = file(path).sha256;} catch {return null;}
    const question_sha256 = hashInspectionQuestion(question);
    const valid = record => HASH.test(record.image_sha256) && current === record.image_sha256
      && record.question_sha256 === question_sha256
      && typeof model === 'string' && model.length > 0 && record.model === model
      && record.transport === 'existing-bailian-cli'
      && typeof record.observation === 'string' && record.observation.trim().length > 0;
    const exact = find('inspect_image', record => relativeFile(record.path) === relativeFile(path) && valid(record));
    if (exact) return exact;
    // A re-render writes pages to a new folder. A page whose PNG bytes are
    // identical was really observed already; the caller re-binds that genuine
    // observation to the current path instead of paying for the same image.
    const moved = find('inspect_image', valid);
    return moved ? {...moved, same_path: false} : null;
  }

  function siteHashes() {
    const hashes = {};
    function visit(relative) {
      const directory = ws.pathFor(relative);
      for (const item of readdirSync(directory, {withFileTypes: true})) {
        // Legacy acceptance hashes omit hidden resources, but the HTTP server
        // can still serve them. Never reuse that incomplete dependency manifest.
        if (item.name.startsWith('.')) throw Error('hidden site dependency prevents reuse');
        const path = `${relative}/${item.name}`;
        // pathFor rejects links/reparse points before considering their type.
        ws.pathFor(path);
        if (item.isDirectory()) visit(path);
        else if (item.isFile()) hashes[path.slice('output/site/'.length)] = file(path).sha256;
        else throw Error('unsupported site dependency');
      }
    }
    visit('output/site');
    return hashes;
  }
  function findSite(args = {}) {
    return find('check_site', record => {
      const entry = args.entry ?? 'index.html';
      if (relativeFile(`output/site/${entry}`) !== `output/site/${entry}` || !plain(record.site_hashes) || !Object.keys(record.site_hashes).length || !record.site_hashes[entry]
        || record.passed !== true || record.reuse_disabled === true || record.request_sha256 !== hashSiteRequest(args)) return false;
      // Records made before the automatic activity walk-through never checked activity behavior.
      if (record.activity_audit?.version !== ACTIVITY_AUDIT_VERSION || record.activity_audit.passed !== true) return false;
      if (Array.isArray(record.steps) && record.steps.some(row => row.status !== 'passed')) return false;
      if (!Array.isArray(record.steps) || record.steps.length !== (args.steps ?? []).length) return false;
      for (const key of ['page_errors', 'console_errors', 'blocked_external', 'failed_requests', 'http_errors', 'broken_images']) if (record[key]?.length) return false;
      const current = siteHashes();
      if (Object.keys(current).length !== Object.keys(record.site_hashes).length || !Object.entries(current).every(([path, hash]) => HASH.test(record.site_hashes[path]) && record.site_hashes[path] === hash)) return false;
      if (record.report) file(record.report);
      if (!Array.isArray(record.screenshots) || !record.screenshots.length) return false;
      for (const image of record.screenshots) file(image, true);
      if (record.screenshot_hashes !== undefined && !verifyHashes(record.screenshot_hashes)) return false;
      if (record.screenshots_hashes !== undefined && !verifyHashes(record.screenshots_hashes)) return false;
      return true;
    });
  }

  function findSiteActivityAudit(entry = 'index.html', currentSiteHashes = null) {
    const normalizedEntry = slash(entry || 'index.html');
    const current = currentSiteHashes || siteHashes();
    const keys = Object.keys(current);
    if (!keys.length) return null;
    for (const record of registered('check_site')) {
      if (record.reuse_disabled === true || record.incomplete_manifest === true) continue;
      if (record.activity_audit?.version !== ACTIVITY_AUDIT_VERSION || record.activity_audit?.passed !== true) continue;
      if (record.activity_audit?.skipped_for_reuse === true) continue;
      if (slash(record.request?.entry || 'index.html') !== normalizedEntry) continue;
      if (!plain(record.site_hashes)) continue;
      if (Object.keys(record.site_hashes).length !== keys.length) continue;
      if (!keys.every(path => HASH.test(record.site_hashes[path]) && record.site_hashes[path] === current[path])) continue;
      return {audit: record.activity_audit, evidence_path: record.evidence_path};
    }
    return null;
  }

  function verificationSummary() {
    const source_extractions = [], word_renders = [], visual_observations = [], site_checks = [];
    const sourcePaths = new Set(), renderPaths = new Set(), imageKeys = new Set(), siteRequests = new Set();
    const counts = {source_extractions: 0, word_renders: 0, visual_observations: 0, site_checks: 0};
    let truncated = false;
    for (const record of registered('read_docx')) {
      if (sourcePaths.has(record.source)) continue;
      sourcePaths.add(record.source);
      const current = findReadDocx(record.source);
      if (!current) continue;
      counts.source_extractions++;
      if (source_extractions.length >= 30) {truncated = true; continue;}
      source_extractions.push({source: record.source, path: current.path, evidence_path: current.evidence_path});
    }
    for (const record of registered('render_docx')) {
      if (renderPaths.has(record.source)) continue;
      renderPaths.add(record.source);
      const current = findRender(record.source);
      if (!current) continue;
      counts.word_renders++;
      if (word_renders.length >= 30) {truncated = true; continue;}
      if (current.page_render.pages.length > 20) truncated = true;
      word_renders.push({source: current.source, evidence_path: current.evidence_path, pdf: current.pdf,
        pages_total: current.page_render.pages.length, pages_truncated: current.page_render.pages.length > 20,
        pages: current.page_render.pages.slice(0, 20).map(page => ({page: page.page, image: page.image, sha256: current.page_hashes[relativeFile(page.image)]}))});
    }
    for (const record of registered('inspect_image')) {
      try {
        const path = relativeFile(record.path), key = `${path}\0${record.model}\0${record.question_sha256}`;
        if (imageKeys.has(key) || !HASH.test(record.question_sha256) || !HASH.test(record.image_sha256) || file(path).sha256 !== record.image_sha256
          || record.transport !== 'existing-bailian-cli' || typeof record.model !== 'string' || !record.model || typeof record.observation !== 'string' || !record.observation.trim()) continue;
        imageKeys.add(key);
        counts.visual_observations++;
        if (visual_observations.length >= 60) {truncated = true; continue;}
        visual_observations.push({path, evidence_path: record.evidence_path, model: record.model, question_sha256: record.question_sha256,
          observation_preview: record.observation.slice(0, 500), more: record.observation.length > 500});
      } catch {}
    }
    for (const record of registered('check_site')) {
      if (!plain(record.request) || siteRequests.has(record.request_sha256)) continue;
      siteRequests.add(record.request_sha256);
      const current = findSite(record.request);
      if (!current) continue;
      counts.site_checks++;
      if (site_checks.length >= 30) {truncated = true; continue;}
      const compactRequest = JSON.stringify(record.request).length > 3500;
      site_checks.push({evidence_path: current.evidence_path, request_sha256: current.request_sha256,
        ...(compactRequest ? {request_in_evidence: true, entry: record.request.entry ?? 'index.html', width: record.request.width ?? 1440, height: record.request.height ?? 1000} : {request: record.request}),
        steps: current.steps.length, screenshots: current.screenshots.slice(0, 5), screenshots_total: current.screenshots.length});
    }
    const result = {source_extractions, word_renders, visual_observations, site_checks, counts, truncated,
      note: '仅汇总当前文件哈希及依赖仍有效的已登记工具事实，不代表内容质量审核通过。视觉观察仅适用于相同图片、问题SHA256和模型；网页证据仅适用于所列相同请求。源文件、网页资源、检查问题或步骤变更后须重新检查；省略的详情可读取对应evidence_path。'};
    // Large browser scripts or many long file names must not inflate the next
    // model context. Counts retain how many current facts exist after truncation.
    while (JSON.stringify(result).length > 48000) {
      const largest = [source_extractions, word_renders, visual_observations, site_checks]
        .filter(rows => rows.length).sort((a, b) => JSON.stringify(b).length - JSON.stringify(a).length)[0];
      if (!largest) break;
      largest.pop(); result.truncated = true;
    }
    return result;
  }

  return {findReadDocx, findRender, findInspection, findSite, findSiteActivityAudit, verificationSummary};
}
