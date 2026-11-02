import {existsSync, readFileSync, readdirSync} from 'node:fs';
import {join} from 'node:path';
import {readEvidence} from './workspace.mjs';

const normal = value => String(value || '').replaceAll('\\', '/');
const mapping = {
  source_coverage: {tool: 'read_docx', source: 'input/source.docx', hint: 'read_docx({path:"input/source.docx"}) 返回的 evidence_path'},
  formulas: {tool: 'read_docx', source: 'input/source.docx', hint: 'read_docx({path:"input/source.docx"}) 返回的 evidence_path；成品公式提取/视觉观察只作旁证'},
  word_render: {tool: 'render_docx', hint: 'render_docx({path:"output/<已提交的Word教案路径>"}) 返回的 evidence_path；inspect_image记录是逐页旁证，不能替代render_docx主证据'},
  web_runtime: {tool: 'check_site', hint: 'check_site(...) 返回的 evidence_path'},
  labs_runtime: {tool: 'run_python', hint: 'run_python({path:"output/<已提交的Python实验路径>"}) 返回的 evidence_path'},
};

function toolRecord(ws, path, tool) {
  const relative = normal(path);
  if (!/^evidence\/[^/]+\/[^/]+\.json$/.test(relative)) return null;
  const target = ws.pathFor(relative);
  if (!existsSync(target)) return null;
  const ledger = readEvidence(join(target, '..', 'tools.jsonl'));
  if (!ledger.some(row => row.ok === true && row.tool === tool && normal(row.evidence_path) === relative)) return null;
  const value = JSON.parse(readFileSync(target, 'utf8'));
  return value.tool === tool ? value : null;
}

function declarations(ws) {
  const evidence = join(ws.root, 'evidence');
  if (!existsSync(evidence)) return [];
  const submissions = [];
  for (const run of readdirSync(evidence, {withFileTypes: true})) if (run.isDirectory()) {
    for (const file of readdirSync(join(evidence, run.name))) if (/^submission-.+\.json$/.test(file)) {
      try {
        const record = toolRecord(ws, `evidence/${run.name}/${file}`, 'submit_result');
        if (record && ['making', 'revising'].includes(record.stage) && Array.isArray(record.result?.artifacts)) submissions.push(record);
      } catch {}
    }
  }
  submissions.sort((a, b) => String(b.at).localeCompare(String(a.at)));
  return submissions[0]?.result.artifacts || [];
}

/** Fast feedback for metadata mistakes; final hashes/coverage remain backend-owned. */
export function validateReviewEvidence(ws, review) {
  if (review.verdict !== 'pass') return;
  const artifacts = declarations(ws);
  const lessons = new Set(artifacts.filter(row => row.kind === 'lesson').map(row => 'output/' + normal(row.path)));
  const labs = artifacts.filter(row => row.kind === 'labs').map(row => 'output/' + normal(row.path));
  for (const [id, expected] of Object.entries(mapping)) {
    const check = review.checks.find(row => row.id === id);
    const fail = reason => {throw Error(`审核元数据 ${id}.evidence_path 不匹配：${reason}。应引用 ${expected.hint}。请核对现有 evidence/ 工具记录，只更正审核检查项并重新调用 submit_result；不要因此重做或修改正确成品。`);};
    let record;
    try {record = toolRecord(ws, check?.evidence_path, expected.tool);} catch {fail('路径不是可读的工具证据');}
    if (!record) fail(`没有找到由 ${expected.tool} 实际生成且已登记的对应证据`);
    if (expected.source && normal(record.source) !== expected.source) fail(`证据来源为 ${normal(record.source) || '未知'}，要求原教材 ${expected.source}`);
    if (id === 'word_render') {
      if (!lessons.size) fail('找不到当前作业制作/修订时通过 submit_result 声明的 lesson 成果元数据');
      if (!lessons.has(normal(record.source))) fail(`渲染对象 ${normal(record.source)} 不是已提交的 Word 教案 ${[...lessons].join('、')}`);
      if (record.exported !== true || record.page_render?.rendered !== true) fail('Word 导出或全页渲染尚未实际完成，不能将该项写为 passed');
    }
    if (id === 'web_runtime' && record.passed !== true) fail('网页工具结果不是 passed，仍需修复或标记未通过');
    if (id === 'labs_runtime') {
      const script = normal(record.script);
      if (!labs.some(path => script === path || (!/\.(?:py|ipynb)$/i.test(path) && script.startsWith(path.replace(/\/$/, '') + '/')))) fail(`运行脚本 ${script || '未知'} 不是已提交的 labs 成果`);
      if (record.exit_code !== 0 || record.timed_out !== false) fail('实验未成功运行，不能写为 passed');
    }
  }
}
