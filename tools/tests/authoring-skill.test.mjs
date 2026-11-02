import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtempSync, mkdirSync, writeFileSync, rmSync} from 'node:fs';
import {join, resolve} from 'node:path';
import {loadAuthoringSkill, authoringGuidance} from '../dsh/authoring_skill.mjs';

const bundle = loadAuthoringSkill(resolve('tools/dsh/skills/lesson-authoring'));

test('each production stage receives only its relevant maintained references', () => {
  const cases = [
    ['word_to_qmd_text_v3', {}, ['source-conversion']],
    ['interaction_planning_part2', {}, ['course-design']],
    ['interaction_draft_1', {}, ['resource-making', 'interaction-engineering']],
    ['interaction_final_review_round2', {}, ['review-repair']],
    ['interaction_revising', {}, ['resource-making', 'interaction-engineering', 'review-repair']],
    ['interaction_contract_repair', {properties: {items: {}}}, ['course-design']],
    ['interaction_contract_repair', {properties: {verdict: {}}}, ['review-repair']],
    ['teaching_video_content_review', {}, ['narration-video']],
  ];
  for (const [task, schema, expected] of cases) {
    const guide = authoringGuidance(bundle, task, schema);
    assert.deepEqual(guide.evidence.references, expected.map(name => `references/${name}.md`));
    for (const file of guide.evidence.references) assert.ok(guide.text.includes(bundle.files[file]));
    assert.equal(guide.evidence.sha256, bundle.sha256);
  }
});

test('reference edits invalidate the skill fingerprint; broken links fail explicitly', () => {
  const root = resolve('artifacts/skill-unit');
  mkdirSync(root, {recursive: true});
  const dir = mkdtempSync(join(root, 'bundle-'));
  try {
    mkdirSync(join(dir, 'references'));
    writeFileSync(join(dir, 'SKILL.md'), '---\nname: lesson-authoring\ndescription: test\n---\n[guide](references/course-design.md)');
    const path = join(dir, 'references/course-design.md');
    writeFileSync(path, 'before');
    const before = loadAuthoringSkill(dir);
    writeFileSync(path, 'after');
    const after = loadAuthoringSkill(dir);
    assert.notEqual(before.sha256, after.sha256);
    assert.ok(authoringGuidance(after, 'interaction_planning').text.includes('after'));
    rmSync(path);
    assert.throws(() => loadAuthoringSkill(dir), /ENOENT/);
  } finally { rmSync(dir, {recursive: true, force: true}); }
});
