/** Current trusted linear-fit component defaults; other teaching experiments need their own renderer. */
export const linearFitDefaults = {
  slope: { initial: 1.2, min: 0, max: 3, step: 0.01 },
  intercept: { initial: 0.8, min: -2, max: 4, step: 0.01 },
} as const;
