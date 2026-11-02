import { useQuery } from "@tanstack/react-query";
import { z } from "zod";
import { api } from "../jiekou/qingqiu";
const item = z.object({ id: z.string().min(1), name: z.string().min(1) });
const catalog = z
  .object({
    revision: z.string(),
    disciplines: z.array(item.extend({ children: z.array(item) })),
  })
  .superRefine((value, ctx) => {
    const ids = value.disciplines.flatMap((d) => [
      d.id,
      ...d.children.map((c) => c.id),
    ]);
    if (ids.length !== new Set(ids).size)
      ctx.addIssue({ code: "custom", message: "学科标识重复" });
  });
export type DisciplineCatalog = z.infer<typeof catalog>;
/** Shared read contract; teacher assignments and student filters use the same stable IDs. */
export function useDisciplines() {
  return useQuery({
    queryKey: ["disciplines"],
    queryFn: async ({ signal }) =>
      catalog.parse(await api<unknown>("/catalog/disciplines", { signal })),
    staleTime: 30_000,
    refetchInterval: 60_000,
    retry: 1,
  });
}
