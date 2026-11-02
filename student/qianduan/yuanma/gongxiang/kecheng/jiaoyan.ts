import { z } from "zod";
import { isMediaUrl } from "../jiekou/dizhi.ts";
import type { Lesson } from "./xieyi";
const id = z.string().min(1);
const number = z.number().finite();
const media = z.string().refine(isMediaUrl, "媒体地址格式不受支持");
const scene = z.string().regex(/^(gongkai|banji:.+)$/);
const wordSite = z.object({
  snapshotId: z.string().regex(/^ws_[0-9a-f]{64}$/),
  entry: z.string().min(1).max(500),
  sha256: z.string().regex(/^[0-9a-f]{64}$/),
  sectionAnchors: z.record(z.string(), z.string()).default({}),
  url: z.string(),
}).superRefine((value, ctx) => {
  const match = /^\/api\/v1\/word-course-assets\/[A-Za-z0-9_-]{40,100}\/([^?#\\\u0000-\u0020]+)$/.exec(value.url);
  let path = "";
  try { path = match ? decodeURIComponent(match[1]) : ""; } catch { /* Invalid escapes fail below. */ }
  if (!match || path !== value.entry || value.snapshotId !== `ws_${value.sha256}` ||
      /[\\:\u0000-\u0020]/.test(path) || path.startsWith("/") ||
      path.split("/").some(part => !part || part.startsWith("."))) {
    ctx.addIssue({ code: "custom", message: "课程网页地址不属于已授权的发布资源" });
  }
});
const block = z
  .object({
    id,
    type: z.enum(["text", "callout", "formula", "experiment", "video"]),
    text: z.string(),
    formula: z.string().optional(),
    title: z.string().optional(),
    audioUrl: media.optional(),
    url: media.optional(),
  })
  .superRefine((value, ctx) => {
    if (value.type === "video" && !value.url)
      ctx.addIssue({ code: "custom", message: "视频资源缺失" });
    if (value.type === "formula" && !value.formula)
      ctx.addIssue({ code: "custom", message: "公式内容缺失" });
  });
const schema = z
  .object({
    course: z.object({
      id,
      subject: z.string(),
      title: z.string(),
      subtitle: z.string(),
      teacher: z.string(),
      category: z.string(),
      disciplineId: z.string().optional(),
      categoryId: z.string().optional(),
      level: z.string(),
      cover: z.enum(["regression", "statistics", "python"]),
      duration: number.nonnegative(),
      points: number.int().nonnegative(),
      learners: number.int().nonnegative(),
      description: z.string(),
      goals: z.array(z.string()),
      scenes: z.array(scene),
      sceneLabels: z.record(z.string(), z.string()),
      download: z.boolean(),
      revision: id,
      capabilities: z.object({ experiment: z.boolean(), assessment: z.boolean(), discussion: z.boolean(), download: z.boolean() }).optional(),
    }),
    sections: z
      .array(
        z.object({
          id,
          number: z.string(),
          title: z.string(),
          summary: z.string(),
          minutes: number.nonnegative(),
          blocks: z.array(block).min(1),
        }),
      )
      .min(1),
    version: id,
    source: z.object({ title: z.string(), page: number.int().nonnegative() }),
    experiment: z.object({
      id,
      title: z.string(),
      points: z.array(z.tuple([number, number])).min(1),
      datasetId: id,
      template: z.string(),
    }),
    interactive: z.object({
      chapterTitle: z.string(),
      courseTitle: z.string(),
      sourceDocumentId: id,
      blocks: z.array(z.record(z.string(), z.unknown())),
      prerequisiteBlocks: z.array(z.record(z.string(), z.unknown())),
      resources: z.array(z.record(z.string(), z.unknown())),
      learningObjectives: z.array(z.string()),
      reviewRequired: z.boolean(),
      sectionAnchors: z.record(z.string(), z.string()).default({}),
      narrations: z.array(z.record(z.string(), z.unknown())).max(100).default([]),
      wordSite: wordSite.optional(),
    }).optional(),
  })
  .superRefine((value, ctx) => {
    const sectionIds = value.sections.map((s) => s.id);
    const blockIds = value.sections.flatMap((s) => s.blocks.map((b) => b.id));
    if (
      new Set(sectionIds).size !== sectionIds.length ||
      new Set(blockIds).size !== blockIds.length
    )
      ctx.addIssue({ code: "custom", message: "课程定位标识重复" });
    if (value.course.revision !== value.version)
      ctx.addIssue({ code: "custom", message: "课程版本不一致" });
  });
/** Runtime validation protects the renderer; publication and access remain backend responsibilities. */
const cleanHeadingText = (value?: string): string | undefined => {
  if (!value) return value;
  return String(value)
    .replace(/^\s*#{1,6}\s+/, "")
    .replace(/\s+#+\s*$/, "")
    .replace(/_/g, " ")
    .replace(/\s{2,}/g, " ")
    .trim();
};

export function parseLesson(
  input: unknown,
  expected: { courseId: string; version?: string | null },
): Lesson {
  const result = schema.safeParse(input);
  if (!result.success)
    throw new Error("课程内容格式或资源地址异常，请重新载入或联系教师。");
  if (
    result.data.course.id !== expected.courseId ||
    (expected.version && result.data.version !== expected.version)
  )
    throw new Error("返回的课程或版本不匹配，请重新载入。");
  const data = result.data as Lesson;
  return {
    ...data,
    course: {
      ...data.course,
      subject: cleanHeadingText(data.course.subject) || data.course.subject,
      title: cleanHeadingText(data.course.title) || data.course.title,
      subtitle: cleanHeadingText(data.course.subtitle) || data.course.subtitle,
    },
    sections: data.sections.map((section) => ({
      ...section,
      title: cleanHeadingText(section.title) || section.title,
      summary: cleanHeadingText(section.summary) || section.summary,
      blocks: section.blocks.map((item) => ({
        ...item,
        title: item.title ? cleanHeadingText(item.title) : item.title,
        text: cleanHeadingText(item.text) || item.text,
      })),
    })),
    experiment: {
      ...data.experiment,
      title: cleanHeadingText(data.experiment.title) || data.experiment.title,
    },
  };
}
