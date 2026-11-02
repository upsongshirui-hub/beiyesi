import { useQuery } from "@tanstack/react-query";
import { z } from "zod";
import { api } from "../jiekou/qingqiu";
import { isMediaUrl } from "../jiekou/dizhi";
const slideSchema = z
  .object({
    id: z.string().min(1),
    eyebrow: z.string(),
    title: z.string(),
    description: z.string(),
    visual: z.enum(["curve", "orbit", "timeline", "image"]),
    imageUrl: z.string().refine(isMediaUrl).optional(),
    imageAlt: z.string().optional(),
  })
  .superRefine((slide, ctx) => {
    if (slide.visual === "image" && (!slide.imageUrl || !slide.imageAlt))
      ctx.addIssue({ code: "custom", message: "展示画面信息缺失" });
  });
const showcaseSchema = z
  .array(slideSchema)
  .min(1)
  .superRefine((slides, ctx) => {
    if (new Set(slides.map((s) => s.id)).size !== slides.length)
      ctx.addIssue({ code: "custom", message: "展示标识重复" });
  });
export type ShowcaseSlide = z.infer<typeof slideSchema>;
export const introSlides: ShowcaseSlide[] = [
  {
    id: "tansuo",
    eyebrow: "01 / 看见知识",
    title: "让抽象的原理，\n成为眼前的风景。",
    description:
      "文字、图形与讲解融为一课。\n从读懂一个概念，到看见它如何发生。",
    visual: "curve",
  },
  {
    id: "dongshou",
    eyebrow: "02 / 动手理解",
    title: "每一次尝试，\n都离理解更近。",
    description:
      "调节参数，观察变化，验证自己的猜想。\n让好奇心带着你，把知识真正学明白。",
    visual: "orbit",
  },
  {
    id: "lianjie",
    eyebrow: "03 / 连接世界",
    title: "跨越学科边界，\n发现知识的联系。",
    description:
      "从科学的规律，到人文的思考。\n在多样的课堂里，找到属于你的探索方向。",
    visual: "timeline",
  },
];
export function useShowcase() {
  return useQuery({
    queryKey: ["public-showcase"],
    queryFn: async ({ signal }) =>
      showcaseSchema.parse(await api<unknown>("/public/showcase", { signal })),
    staleTime: 60_000,
    retry: false,
  });
}
