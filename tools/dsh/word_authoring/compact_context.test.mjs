import test from 'node:test';
import assert from 'node:assert/strict';
import {compactContext, compactResume} from './compact_context.mjs';

test('confirmed content and semantic marks survive while raw math remains addressable', () => {
  const context = {chapter_title: '8.1', audience: '本科生', confirmation: {selected_node_ids: ['eq']}, authoring_requirements: '保留原式',
    selected_blocks: [{block_id: 'eq', block_type: 'formula', source_anchor: ['p48'], needs_review: true, content: {
      text: '原定义', marks: [{strong: '关键条件'}], native_math: [{latex: '\\frac{x}{y}', latex_supported: true,
        omml: '<math>' + 'x'.repeat(8000) + '</math>', mathml: '<math><mi>x</mi></math>', structure: {type: 'fraction'}}]}}]};
  const original = JSON.stringify(context);
  const view = compactContext(context);
  assert.equal(JSON.stringify(context), original, 'the original context must remain immutable');
  assert.deepEqual(view.confirmation, context.confirmation);
  assert.equal(view.selected_blocks[0].needs_review, true);
  assert.deepEqual(view.selected_blocks[0].content.marks, context.selected_blocks[0].content.marks);
  const formula = view.selected_blocks[0].content.native_math[0];
  assert.equal(formula.latex, '\\frac{x}{y}');
  assert.equal(formula.original_structure, 'input/context.json#/selected_blocks/0/content/native_math/0');
  assert.equal(formula.omml, undefined);
  assert.ok(JSON.stringify(view).length < original.length / 3);
  assert.match(view.structure_note, /尚待原件核验/);
});

test('unsupported formulas and non-runnable content cannot silently become verified or runnable', () => {
  const view = compactContext({selected_blocks: [{block_id: 'f', block_type: 'formula', runnable: false,
    content: {native_math: [{latex_supported: false, omml: '<unknown/>'}], rows: [[{text: '表格', grid_span: 2, vmerge: 'restart'}]]}}]});
  assert.equal(view.selected_blocks[0].runnable, false);
  assert.equal(view.selected_blocks[0].content.native_math[0].latex_supported, false);
  assert.equal(view.selected_blocks[0].content.rows[0][0].grid_span, 2);
  assert.equal(view.selected_blocks[0].content.rows[0][0].vmerge, 'restart');
});

test('resume retains the recovery instruction without repeating hundreds of saved filenames', () => {
  const view = compactResume({previous_job_id: 'wa_old', stage: 'making', instruction: '接续制作',
    existing_files: Array.from({length: 200}, (_, n) => 'output/analysis/' + n)});
  assert.equal(view.saved_file_count, 200);
  assert.equal(view.instruction, '接续制作');
  assert.equal(view.existing_files, undefined);
  assert.equal(compactResume(null), null);
});
