import { EmptyView, ErrorView, Loading } from "@/gongxiang/jichu/fankui";
import { Button } from "@/gongxiang/jichu/anniu";
import { api } from "@/gongxiang/jiekou/qingqiu";
import { useLesson } from "@/xueshengduan/shuju/kecheng";
import type { Attempt } from "@/xueshengduan/shuju/leixing";
import { TestWorkspace } from "@/xueshengduan/zujian/ceshi_gongzuotai";
import { useQuery } from "@tanstack/react-query";
import { Link, Navigate } from "react-router-dom";
import { useEffect } from "react";
import { useSession } from "@/yingyong/huihua";
import { learningStorageKey, removeLocal } from "../shuju/bendi";
import { ActivityUnavailable } from "../zujian/kecheng_huodong";
export default function Test() {
  const { user } = useSession();
  const context = useLesson();
  const q = useQuery({
    queryKey: ["attempt", ...context.key, context.content.data?.version],
    queryFn: ({ signal }) => api<Attempt>(context.path("/attempt"), { signal }),
    enabled: context.content.data?.course.capabilities?.assessment === true,
    staleTime: 0,
  });
  useEffect(() => {
    if (q.data?.submitted && context.content.data) removeLocal(learningStorageKey("attempt",
      [user?.tenantId, user?.id], [...context.key, context.content.data.version, q.data.id]));
  }, [q.data, context.content.data, user?.id, user?.tenantId]);
  if (context.content.error || q.error)
    return (
      <ErrorView
        error={context.content.error || q.error}
        retry={() => {
          if (context.content.error) void context.content.refetch();
          else void q.refetch();
        }}
      />
    );
  if (context.content.data && !context.content.data.course.capabilities?.assessment)
    return <ActivityUnavailable title="章末测试" back={context.link("ketang")} />;
  if (context.content.isPending || q.isPending)
    return <Loading label="正在载入本章作答…" />;
  if (q.data.submitted) return <Navigate to={context.link("jiexi")} replace />;
  if (!q.data.questions.length && !q.data.thinking.length) return <EmptyView
    title="本章测验尚未发布" description="可以先继续学习课件，等待老师发布测验。"
    action={<Button asChild><Link to={context.link("ketang")}>回到课件</Link></Button>} />;
  return <TestWorkspace key={JSON.stringify([...context.key, context.content.data.version, q.data.id])} initial={q.data} context={context} />;
}
