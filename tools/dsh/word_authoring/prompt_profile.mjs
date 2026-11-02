/** Pass authored instructions through one DSH variable without parsing their braces. */
const VARIABLE = 'word_authoring_instructions';

export const name = 'word-authoring-prompt';
export const inject = ['systemPrompt'];

export function apply(ctx, config) {
  if (typeof config.text !== 'string' || !config.text.trim()) throw Error('Word 制作提示词为空');
  ctx.systemPrompt.variable(VARIABLE, () => config.text);
}

export function literalPromptPatches(text) {
  return [
    {id: 'system-prompt', config: {includeHarnessIdentity: false, includeRuntimeContext: false,
      personaPrefix: `{{${VARIABLE}}}`}},
    {insert: [{id: name, name: import.meta.url, config: {text}}]},
  ];
}
