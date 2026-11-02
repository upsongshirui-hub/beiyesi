import {readFileSync} from 'node:fs';
import {join} from 'node:path';
import {createHash} from 'node:crypto';
import yaml from 'js-yaml';

// References are delivered by the adapter: minimal DSH jobs have no general file reader.
export function loadAuthoringSkill(directory) {
  const entry = readFileSync(join(directory, 'SKILL.md'), 'utf8');
  const frontmatter = entry.match(/^---\r?\n([\s\S]*?)\r?\n---/);
  const metadata = frontmatter ? yaml.load(frontmatter[1]) : {};
  if (metadata?.name !== 'lesson-authoring') throw Error('课件制作技能名称应为 lesson-authoring');
  const paths = [...new Set([...entry.matchAll(/\]\(((?:references\/[a-z0-9-]+\.md)|(?:assets\/[a-z0-9-]+\.(?:mjs|html)))\)/g)].map(match => match[1]))].sort();
  const files = Object.fromEntries([['SKILL.md', entry], ...paths.map(path => [path, readFileSync(join(directory, path), 'utf8')])]);
  return {name: metadata.name, version: String(metadata.metadata?.version || '1'), files,
    sha256: createHash('sha256').update(JSON.stringify(files)).digest('hex')};
}

export function authoringGuidance(bundle, task = '', schema = {}) {
  let mode = 'general';
  if (/word_to_qmd/.test(task)) mode = 'conversion';
  else if (/narration|video/.test(task)) mode = 'narration';
  else if (/planning|gap_resolution/.test(task)) mode = 'planning';
  else if (/revising/.test(task)) mode = 'revision';
  else if (/review/.test(task)) mode = 'review';
  else if (/draft|qmd_to_course_resources/.test(task)) mode = 'production';
  else if (/contract_repair/.test(task)) {
    mode = schema.properties?.items || schema.properties?.actions ? 'planning' : schema.properties?.verdict ? 'review' : 'revision';
  }
  const routes = {
    conversion: ['source-conversion'], planning: ['course-design'], production: ['resource-making', 'interaction-engineering'],
    review: ['review-repair'], revision: ['resource-making', 'interaction-engineering', 'review-repair'],
    narration: ['narration-video'], general: [],
  };
  const references = routes[mode].map(name => `references/${name}.md`).filter(path => Object.hasOwn(bundle.files, path));
  return {text: references.map(path => `技能参考 ${path}\n${bundle.files[path]}`).join('\n\n'),
    evidence: {name: bundle.name, version: bundle.version, sha256: bundle.sha256, mode, references}};
}
