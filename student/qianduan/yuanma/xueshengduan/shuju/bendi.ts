import { z } from "zod";

export function learningStorageKey(kind: string, identity: readonly unknown[], scope: readonly unknown[]) {
  return "jinke-learning:v1:" + JSON.stringify([kind, ...identity, ...scope]);
}

export function readLocal<T>(key: string, schema: z.ZodType<T>): T | null {
  try {
    const raw = localStorage.getItem(key);
    if (!raw) return null;
    const result = schema.safeParse(JSON.parse(raw));
    return result.success ? result.data : null;
  } catch { return null; }
}

export function writeLocal(key: string, value: unknown): boolean {
  try {
    localStorage.setItem(key, JSON.stringify(value));
    return true;
  } catch { return false; }
}

export function removeLocal(key: string) {
  try { localStorage.removeItem(key); } catch {}
}

export const resumeSchema = z.object({ resume: z.string().min(1), id: z.string().min(1) });
export const readingSchema = z.object({ seen: z.array(z.string()), pending: z.record(z.string(), z.string().min(1)) });
export const draftSchema = z.object({
  answers: z.record(z.string(), z.array(z.string())),
  thoughts: z.record(z.string(), z.string()),
  marked: z.array(z.string()),
});
export const attemptRecoverySchema = z.object({
  draft: draftSchema,
  revision: z.number().int().nonnegative(),
  dirty: z.boolean(),
  operation: z.object({
    id: z.string().min(1), draft: draftSchema, revision: z.number().int().nonnegative(),
  }).nullable(),
  submission: z.object({ id: z.string().min(1), revision: z.number().int().nonnegative() }).nullable(),
});
