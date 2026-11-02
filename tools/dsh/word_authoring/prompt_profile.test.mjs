import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {Context} from '@deepseek-ai/cordis';
import SystemPrompt, {renderPrompt} from '@deepseek-ai/dsh-system-prompt';
import {literalPromptPatches} from './prompt_profile.mjs';

const v12 = readFileSync(new URL('../../../docs/prompts/word_authoring_v12.md', import.meta.url), 'utf8');

async function profile(text) {
  // Round-trip the same JSON patch representation persisted by word_runtime.
  const patches = JSON.parse(JSON.stringify(literalPromptPatches(text)));
  const system = patches.find(patch => patch.id === 'system-prompt');
  assert.ok(system, 'the profile must configure the real system-prompt service');
  const ctx = new Context();
  const fibers = [await ctx.plugin(SystemPrompt, system.config)];
  try {
    for (const patch of patches) {
      for (const entry of patch.insert || []) {
        const plugin = await import(entry.name);
        assert.ok(plugin.inject.includes('systemPrompt'));
        fibers.push(await ctx.plugin(plugin, entry.config));
      }
    }
  } catch (error) {
    while (fibers.length) await fibers.pop().dispose();
    throw error;
  }
  return {
    ctx,
    render: async () => renderPrompt(await ctx.systemPrompt.assemble()),
    close: async () => {
      while (fibers.length) await fibers.pop().dispose();
    },
  };
}

test('the real SDK reproduces the v12 raw-persona template failure', async () => {
  const ctx = new Context();
  const fiber = await ctx.plugin(SystemPrompt, {
    includeHarnessIdentity: false, includeRuntimeContext: false, personaPrefix: v12,
  });
  try {
    assert.throws(() => renderPrompt({sections: [{name: 'deployment:persona-prefix', text: v12}], variables: {}}), /malformed prompt variable reference/);
    await assert.rejects(async () => renderPrompt(await ctx.systemPrompt.assemble()), /malformed prompt variable reference/);
  } finally {
    await fiber.dispose();
  }
});

test('the real SDK renders the complete v12 and execution adapter unchanged', async () => {
  const text = v12 + '\n\n【执行适配】保留原文 {{中文占位}}、{{...}} 与嵌套 {{outer {{inner}}}}。';
  const runtime = await profile(text);
  try {
    const rendered = await runtime.render();
    assert.equal(rendered, text);
    assert.deepEqual(Buffer.from(rendered, 'utf8'), Buffer.from(text, 'utf8'));
    assert.deepEqual((await runtime.ctx.systemPrompt.assemble()).contexts, []);
  } finally {
    await runtime.close();
  }
});

test('literal model and cwd references are never interpolated a second time', async () => {
  const text = v12 + '\n保留 {{model}}、{{cwd}}、{{unknown_variable}} 和 {{中文占位}}。';
  const runtime = await profile(text);
  try {
    runtime.ctx.systemPrompt.variable('model', () => 'SHOULD_NOT_REPLACE_MODEL');
    runtime.ctx.systemPrompt.variable('cwd', () => 'SHOULD_NOT_REPLACE_CWD');
    assert.equal(await runtime.render(), text);
    assert.equal(await runtime.render(), text, 'repeated assembly must preserve literal text too');
  } finally {
    await runtime.close();
  }
});

test('two loaded profiles retain their own instruction values without cross-context leakage', async () => {
  const firstText = v12 + '\n作业甲 {{教师要求甲}}';
  const secondText = v12 + '\n作业乙 {{教师要求乙}}';
  const first = await profile(firstText);
  const second = await profile(secondText);
  try {
    const [firstRendered, secondRendered] = await Promise.all([first.render(), second.render()]);
    assert.equal(firstRendered, firstText);
    assert.equal(secondRendered, secondText);
    await second.close();
    assert.equal(await first.render(), firstText, 'disposing another job must not change this job');
  } finally {
    await second.close();
    await first.close();
  }
});
