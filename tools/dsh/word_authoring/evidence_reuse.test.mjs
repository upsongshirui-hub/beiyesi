import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtempSync, mkdirSync, writeFileSync, appendFileSync, readFileSync, rmSync, unlinkSync, symlinkSync} from 'node:fs';
import {join, dirname} from 'node:path';
import {tmpdir} from 'node:os';
import {createHash} from 'node:crypto';
import {createWorkspace} from './workspace.mjs';
import {createEvidenceReuse, stableHash, hashInspectionQuestion, hashSiteRequest, ACTIVITY_AUDIT_VERSION} from './evidence_reuse.mjs';

const png = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jq1sAAAAASUVORK5CYII=', 'base64');
const hash = value => createHash('sha256').update(value).digest('hex');

function fixture(t) {
  const root = mkdtempSync(join(tmpdir(), 'word-evidence-'));
  t.after(() => rmSync(root, {recursive: true, force: true}));
  const ws = createWorkspace(root), cache = createEvidenceReuse({ws});
  let seq = 0;
  function write(path, value) {mkdirSync(dirname(join(root, path)), {recursive: true}); writeFileSync(join(root, path), value); return path;}
  function sha(path) {return hash(readFileSync(join(root, path)));}
  function register(tool, body, {ok = true, registered = true, run = 'run-1'} = {}) {
    const path = `evidence/${run}/${tool}-${++seq}.json`;
    write(path, JSON.stringify({tool, ...body, at: `2026-10-21T12:00:${String(seq).padStart(2, '0')}Z`}));
    if (registered) appendFileSync(join(root, 'evidence', run, 'tools.jsonl'), JSON.stringify({tool, ok, evidence_path: path}) + '\n');
    return path;
  }
  function extraction(options = {}) {
    const source = write('input/source.docx', 'fixed source DOCX');
    const path = write('output/analysis/extract/source_extract.json', JSON.stringify({source: 'source.docx', blocks: [{id: 'block-1'}], media: [], ooxml_parts: []}));
    const record = {source, source_sha256: sha(source), exit_code: 0, timed_out: false,
      extraction: {path: join(root, path), blocks: 1, formulas: 0, media: 0}, ...options};
    return {source, path, record};
  }
  function render(options = {}) {
    const source = write('output/Word/lesson.docx', 'fixed lesson DOCX');
    const image = write('output/analysis/render/pages/page-001.png', png);
    const pdf = write('output/analysis/render/document.pdf', '%PDF-1.7\nfixture');
    const record = {source, source_sha256: sha(source), exported: true, pdf, pdf_sha256: sha(pdf),
      page_render: {rendered: true, pages: [{page: 1, image, text: 'lesson page'}]}, page_hashes: {[image]: sha(image)}, ...options};
    return {source, image, pdf, record};
  }
  function site(options = {}) {
    write('output/site/index.html', '<html><title>Lesson</title></html>');
    write('output/site/style.css', 'body{color:black}');
    const screenshot = write('output/analysis/browser/final.png', png);
    const report = write('output/analysis/browser/report.json', '{"passed":true}');
    const request = {entry: 'index.html', steps: [], width: 1440, height: 1000};
    const record = {passed: true, request, request_sha256: hashSiteRequest(request),
      site_hashes: {'index.html': sha('output/site/index.html'), 'style.css': sha('output/site/style.css')}, steps: [],
      page_errors: [], console_errors: [], blocked_external: [], failed_requests: [], http_errors: [], broken_images: [],
      screenshots: [screenshot], screenshot_hashes: {[screenshot]: sha(screenshot)}, report,
      activity_audit: {version: ACTIVITY_AUDIT_VERSION, passed: true, activities: [], errors: [], warnings: []}, ...options};
    return {request, screenshot, report, record};
  }
  return {root, ws, cache, write, sha, register, extraction, render, site};
}

test('request hashing preserves semantic defaults, keys and step order', () => {
  assert.equal(stableHash({b: 2, a: {d: 4, c: 3}}), stableHash({a: {c: 3, d: 4}, b: 2}));
  assert.equal(hashSiteRequest({}), hashSiteRequest({height: 1000, width: 1440, entry: 'index.html', steps: []}));
  assert.notEqual(hashSiteRequest({steps: [{action: 'click'}, {action: 'wait'}]}), hashSiteRequest({steps: [{action: 'wait'}, {action: 'click'}]}));
  assert.notEqual(hashInspectionQuestion('检查公式'), hashInspectionQuestion('检查公式 '));
});

test('reuses registered extraction across stages without modifying evidence', t => {
  const f = fixture(t), {source, path, record} = f.extraction();
  const evidence = f.register('read_docx', record), original = readFileSync(join(f.root, evidence), 'utf8');
  const result = createEvidenceReuse({ws: f.ws, stage: 'reviewing'}).findReadDocx(source);
  assert.equal(result.path, path); assert.equal(result.reused, true); assert.equal(result.evidence_path, evidence);
  assert.equal(readFileSync(join(f.root, evidence), 'utf8'), original);
  f.write(source, 'changed source DOCX');
  assert.equal(f.cache.findReadDocx(source), null);
});

test('unregistered, failed or wrong-tool evidence cannot become a cache hit', t => {
  const f = fixture(t), {record} = f.extraction();
  f.register('read_docx', record, {registered: false});
  f.register('read_docx', record, {ok: false});
  f.register('run_python', record);
  assert.equal(f.cache.findReadDocx(), null);
  f.register('read_docx', {...record, timed_out: true});
  assert.equal(f.cache.findReadDocx(), null);
});

test('extraction needs current JSON, media and XML dependencies', t => {
  const f = fixture(t), {path, record} = f.extraction();
  const media = f.write('output/analysis/extract/media/image1.png', png);
  const xml = f.write('output/analysis/extract/ooxml/word/document.xml', '<document/>');
  f.write(path, JSON.stringify({blocks: [], media: [{path: join(f.root, media)}], ooxml_parts: ['word/document.xml']}));
  f.register('read_docx', {...record, extraction_hashes: {[path]: f.sha(path), [media]: f.sha(media), [xml]: f.sha(xml)}});
  assert.ok(f.cache.findReadDocx());
  unlinkSync(join(f.root, media)); assert.equal(f.cache.findReadDocx(), null);
  f.write(media, png); assert.ok(f.cache.findReadDocx());
  f.write(xml, '<changed/>'); assert.equal(f.cache.findReadDocx(), null);
  unlinkSync(join(f.root, path)); assert.equal(f.cache.findReadDocx(), null);
});

test('renders are reusable only with current source, PDF and every real page hash', t => {
  const f = fixture(t), {source, image, pdf, record} = f.render();
  const evidence = f.register('render_docx', record);
  assert.equal(f.cache.findRender(source).evidence_path, evidence);
  f.write(image, Buffer.concat([png, Buffer.from('changed')])); assert.equal(f.cache.findRender(source), null);
  f.write(image, png); assert.ok(f.cache.findRender(source));
  f.write(pdf, '%PDF-1.7\nchanged'); assert.equal(f.cache.findRender(source), null);
  f.write(pdf, '%PDF-1.7\nfixture'); assert.ok(f.cache.findRender(source));
  f.write(source, 'changed lesson DOCX'); assert.equal(f.cache.findRender(source), null);
});

test('legacy renders without page hashes and incomplete renders are misses', t => {
  const f = fixture(t), {source, record} = f.render();
  const old = {...record}; delete old.page_hashes; f.register('render_docx', old);
  assert.equal(f.cache.findRender(source), null);
  f.register('render_docx', {...record, page_render: {rendered: true, pages: [{page: 2, image: record.page_render.pages[0].image}]}});
  f.register('render_docx', {...record, exported: false});
  assert.equal(f.cache.findRender(source), null);
});

test('visual reuse requires exact image, question and model and nonempty observation', t => {
  const f = fixture(t), path = f.write('output/analysis/image.png', png), question = '检查本页公式和表格', model = 'vision-fixture';
  const record = {path, image_sha256: f.sha(path), question_sha256: hashInspectionQuestion(question), model, transport: 'existing-bailian-cli', observation: '表格完整。'};
  const evidence = f.register('inspect_image', record);
  assert.equal(f.cache.findInspection(path, question, model).evidence_path, evidence);
  assert.equal(f.cache.findInspection(path, question + ' ', model), null);
  assert.equal(f.cache.findInspection(path, question, 'different-model'), null);
  f.write(path, Buffer.concat([png, Buffer.from('changed')])); assert.equal(f.cache.findInspection(path, question, model), null);
});

test('visual reuse follows identical page bytes into a new render folder, never different bytes', t => {
  const f = fixture(t), question = '检查本页排版', model = 'vision-fixture';
  const old = f.write('output/analysis/word_render/r1/pages/page-001.png', png);
  const evidence = f.register('inspect_image', {path: old, image_sha256: f.sha(old), question_sha256: hashInspectionQuestion(question), model, transport: 'existing-bailian-cli', observation: '版面正常。'});
  const moved = f.write('output/analysis/word_render/r2/pages/page-001.png', png);
  const hit = f.cache.findInspection(moved, question, model);
  assert.equal(hit.evidence_path, evidence); assert.equal(hit.same_path, false); assert.equal(hit.reused, true);
  assert.equal(f.cache.findInspection(old, question, model).same_path, undefined);
  const edited = f.write('output/analysis/word_render/r2/pages/page-002.png', Buffer.concat([png, Buffer.from('edited')]));
  assert.equal(f.cache.findInspection(edited, question, model), null);
  assert.equal(f.cache.findInspection(moved, question + '（另问）', model), null);
  assert.equal(f.cache.findInspection('output/analysis/word_render/r2/pages/missing.png', question, model), null);
});

test('legacy/empty visual records do not imply a new question has been checked', t => {
  const f = fixture(t), path = f.write('output/analysis/image.png', png), model = 'vision-fixture', question = '检查公式';
  f.register('inspect_image', {path, image_sha256: f.sha(path), model, observation: 'old observation'});
  f.register('inspect_image', {path, image_sha256: f.sha(path), question_sha256: hashInspectionQuestion(question), model, observation: '  '});
  f.register('inspect_image', {path, image_sha256: f.sha(path), question_sha256: hashInspectionQuestion(question), model, transport: 'unverified', observation: 'claim'});
  assert.equal(f.cache.findInspection(path, question, model), null);
});

test('site reuse requires identical complete dependency set and request', t => {
  const f = fixture(t), {request, record} = f.site();
  const evidence = f.register('check_site', record);
  assert.equal(f.cache.findSite({}).evidence_path, evidence);
  assert.equal(f.cache.findSite({...request, width: 1280}), null);
  assert.equal(f.cache.findSite({...request, steps: [{action: 'click', selector: '#run'}]}), null);
  f.write('output/site/style.css', 'body{color:red}'); assert.equal(f.cache.findSite(request), null);
  f.write('output/site/style.css', 'body{color:black}'); assert.ok(f.cache.findSite(request));
  f.write('output/site/extra.js', 'void 0'); assert.equal(f.cache.findSite(request), null);
});

test('site errors, missing screenshots, changed screenshots and missing request hash are misses', t => {
  const f = fixture(t), {request, screenshot, record} = f.site();
  const old = {...record}; delete old.request_sha256; f.register('check_site', old);
  f.register('check_site', {...record, passed: false});
  f.register('check_site', {...record, page_errors: ['Error']});
  f.register('check_site', {...record, screenshots: []});
  const unaudited = {...record}; delete unaudited.activity_audit; f.register('check_site', unaudited);
  f.register('check_site', {...record, activity_audit: {...record.activity_audit, passed: false, errors: [{code: 'reset_not_baseline'}]}});
  assert.equal(f.cache.findSite(request), null);
  f.register('check_site', record); assert.ok(f.cache.findSite(request));
  f.write(screenshot, Buffer.concat([png, Buffer.from('changed')])); assert.equal(f.cache.findSite(request), null);
  unlinkSync(join(f.root, screenshot)); assert.equal(f.cache.findSite(request), null);
});

test('hidden site dependencies or an explicit incomplete-manifest marker disable reuse', t => {
  const f = fixture(t), {request, record} = f.site();
  f.register('check_site', {...record, reuse_disabled: true});
  assert.equal(f.cache.findSite(request), null);
  f.register('check_site', record); assert.ok(f.cache.findSite(request));
  f.write('output/site/.hidden.js', 'window.hiddenDependency=true');
  assert.equal(f.cache.findSite(request), null);
  assert.equal(f.cache.verificationSummary().site_checks.length, 0);
  unlinkSync(join(f.root, 'output/site/.hidden.js'));
  f.write('output/site/vendor/.cache/helper.js', 'void 0');
  assert.equal(f.cache.findSite(request), null);
});

test('a ledger cannot register another run evidence and malformed ledger lines are ignored', t => {
  const f = fixture(t), {record} = f.extraction();
  const path = f.register('read_docx', record, {registered: false, run: 'other'});
  f.write('evidence/run-1/tools.jsonl', '{partial\n' + JSON.stringify({tool: 'read_docx', ok: true, evidence_path: path}) + '\n');
  assert.equal(f.cache.findReadDocx(), null);
});

test('summary lists current facts without fabricating quality approval or executable-tool reuse', t => {
  const f = fixture(t), extract = f.extraction(), render = f.render(), site = f.site();
  f.register('read_docx', extract.record); f.register('render_docx', render.record); f.register('check_site', site.record);
  const question = '检查表格', model = 'vision-fixture';
  f.register('inspect_image', {path: render.image, image_sha256: f.sha(render.image), question_sha256: hashInspectionQuestion(question), model, transport: 'existing-bailian-cli', observation: '表格完整。'});
  f.register('run_python', {script: 'output/labs/lab.py', exit_code: 0});
  const summary = f.cache.verificationSummary();
  assert.equal(summary.source_extractions.length, 1); assert.equal(summary.word_renders.length, 1);
  assert.equal(summary.visual_observations.length, 1); assert.equal(summary.site_checks.length, 1);
  assert.equal(summary.verdict, undefined); assert.equal(f.cache.findPython, undefined);
  f.write(render.image, Buffer.concat([png, Buffer.from('changed')]));
  const stale = f.cache.verificationSummary();
  assert.equal(stale.word_renders.length, 0); assert.equal(stale.visual_observations.length, 0);
  assert.equal(stale.source_extractions.length, 1);
});

test('summary remains bounded while preserving valid-evidence counts', t => {
  const f = fixture(t), path = f.write('output/analysis/image.png', png), model = 'vision-fixture';
  for (let index = 0; index < 65; index++) f.register('inspect_image', {
    path, image_sha256: f.sha(path), question_sha256: hashInspectionQuestion(`检查问题${index}`), model,
    transport: 'existing-bailian-cli', observation: '实际观察内容'.repeat(500),
  });
  const summary = f.cache.verificationSummary();
  assert.equal(summary.counts.visual_observations, 65);
  assert.ok(summary.visual_observations.length <= 60);
  assert.ok(summary.visual_observations.every(row => row.observation_preview.length <= 500 && row.more));
  assert.equal(summary.truncated, true); assert.ok(JSON.stringify(summary).length <= 48000);
});

test('symlinked dependencies never become evidence hits', t => {
  const f = fixture(t), {record, path} = f.extraction();
  const outside = mkdtempSync(join(tmpdir(), 'word-evidence-outside-'));
  t.after(() => rmSync(outside, {recursive: true, force: true}));
  writeFileSync(join(outside, 'image.png'), png);
  const linked = 'output/analysis/extract/media';
  try {symlinkSync(outside, join(f.root, linked), process.platform === 'win32' ? 'junction' : 'dir');}
  catch (error) {if (['EPERM', 'EACCES'].includes(error.code)) {t.skip('symlinks unavailable'); return;} throw error;}
  f.write(path, JSON.stringify({blocks: [], media: [{path: linked + '/image.png'}], ooxml_parts: []}));
  f.register('read_docx', record);
  assert.equal(f.cache.findReadDocx(), null);
});

test('site activity_audit reuses only on identical site hashes and current audit version, invalidating shared-asset edits', t => {
  const f = fixture(t);
  f.write('output/site/index.html', '<!doctype html><title>Site</title><script src="assets/js/motion-kit.js"></script>');
  f.write('output/site/assets/js/motion-kit.js', 'window.MotionKit={version:1};');
  const site_hashes = {
    'index.html': f.sha('output/site/index.html'),
    'assets/js/motion-kit.js': f.sha('output/site/assets/js/motion-kit.js'),
  };
  const screenshot = 'output/analysis/browser_checks/audit/final.png';
  f.write(screenshot, png);
  const ev = f.register('check_site', {
    tool: 'check_site', passed: true, browser: 'Chromium',
    request: {entry: 'index.html', steps: []}, request_sha256: hashSiteRequest({entry: 'index.html', steps: []}),
    site_hashes, screenshots: [screenshot], screenshot_hashes: {[screenshot]: hash(png)},
    activity_audit: {version: ACTIVITY_AUDIT_VERSION, passed: true, activities: [{id: 'lab-1', checks: []}], errors: [], warnings: []},
    page_errors: [], console_errors: [], blocked_external: [], failed_requests: [], http_errors: [], broken_images: [],
  });
  const hit = f.cache.findSiteActivityAudit('index.html', site_hashes);
  assert.ok(hit);
  assert.equal(hit.evidence_path, ev);
  assert.equal(hit.audit.passed, true);
  // Changing a shared asset invalidates activity_audit reuse immediately.
  f.write('output/site/assets/js/motion-kit.js', 'window.MotionKit={version:2};');
  const changed = {...site_hashes, 'assets/js/motion-kit.js': f.sha('output/site/assets/js/motion-kit.js')};
  assert.equal(f.cache.findSiteActivityAudit('index.html', changed), null);
  // Older audit version must never match.
  f.register('check_site', {
    tool: 'check_site', passed: true, browser: 'Chromium',
    request: {entry: 'index.html', steps: []}, request_sha256: hashSiteRequest({entry: 'index.html', steps: []}),
    site_hashes: changed, screenshots: [screenshot], screenshot_hashes: {[screenshot]: hash(png)},
    activity_audit: {version: ACTIVITY_AUDIT_VERSION - 1, passed: true, activities: [], errors: [], warnings: []},
    page_errors: [], console_errors: [], blocked_external: [], failed_requests: [], http_errors: [], broken_images: [],
  });
  assert.equal(f.cache.findSiteActivityAudit('index.html', changed), null);
});
