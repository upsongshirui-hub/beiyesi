import { api, scope } from "@/gongxiang/jiekou/qingqiu";
import { parseLesson } from "@/gongxiang/kecheng/jiaoyan";
import type { Scene } from "@/gongxiang/kecheng/xieyi";
import type { Progress } from "@/xueshengduan/shuju/leixing";
import { useSession } from "@/yingyong/huihua";
import { useEffect } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useParams, useSearchParams } from "react-router-dom";
export function useScope() {
  const { id = "" } = useParams();
  const [params] = useSearchParams();
  const scene = (params.get("scene") || "gongkai") as Scene;
  const requestedVersion = params.get("version");
  const versionQuery = requestedVersion
    ? "&version=" + encodeURIComponent(requestedVersion)
    : "";
  const { user } = useSession();
  const key = [user?.id, id, scene, requestedVersion || "published", user?.tenantId] as const;
  const path = (suffix = "") =>
    "/courses/" + encodeURIComponent(id) + suffix + scope(scene) + versionQuery;
  const link = (page: string, hash = "") =>
    "/kecheng/" +
    encodeURIComponent(id) +
    "/" +
    page +
    scope(scene) +
    versionQuery +
    hash;
  return { id, scene, key, path, link, requestedVersion };
}
export function useLesson() {
  const context = useScope();
  const content = useQuery({
    queryKey: ["content", ...context.key],
    queryFn: async ({ signal }) =>
      parseLesson(await api<unknown>(context.path("/content"), { signal }), {
        courseId: context.id,
        version: context.requestedVersion,
      }),
    // 教师随时可能“更新发布版本”：内容不做长缓存，切回窗口时重新取，
    // 学生不必手动刷新或重新登录就能看到新讲解和新内容。
    staleTime: 0,
    refetchOnWindowFocus: true,
    refetchInterval: 30_000,
  });
  const progress = useQuery({
    queryKey: ["progress", ...context.key, content.data?.version],
    queryFn: ({ signal }) =>
      api<Progress>(
        context.path("/progress") +
          (!context.requestedVersion && content.data
            ? "&version=" + encodeURIComponent(content.data.version)
            : ""),
        { signal },
      ),
    enabled: !!content.data,
    staleTime: 0,
    refetchOnWindowFocus: true,
  });
  const pinnedQuery =
    !context.requestedVersion && content.data
      ? "&version=" + encodeURIComponent(content.data.version)
      : "";
  const cache = useQueryClient();
  const graphPath = context.path("/graph") + pinnedQuery;
  const loaded = !!content.data;
  const [memberId, , , , tenantId] = context.key;
  useEffect(() => {
    if (!loaded || !memberId) return;
    // Start indexing the authorized published version without delaying the first page.
    void cache.prefetchQuery({
      queryKey: ["academy", tenantId, memberId, graphPath],
      queryFn: ({ signal }) => api(graphPath, { signal }),
      staleTime: 30_000, retry: false,
    });
  }, [cache, graphPath, loaded, memberId, tenantId]);
  return {
    ...context,
    content,
    progress,
    path: (suffix = "") => context.path(suffix) + pinnedQuery,
    link: (page: string, hash = "") => context.link(page) + pinnedQuery + hash,
  };
}
