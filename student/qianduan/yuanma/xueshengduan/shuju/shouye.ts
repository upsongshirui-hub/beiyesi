import { useQuery } from "@tanstack/react-query";
import { api } from "@/gongxiang/jiekou/qingqiu";
import { useSession } from "@/yingyong/huihua";
import type { Dashboard } from "./leixing";

export function useDashboard() {
  const { user } = useSession();
  return useQuery({
    queryKey: ["dashboard", user?.id, user?.tenantId],
    queryFn: ({ signal }) => api<Dashboard>("/student/dashboard", { signal }),
    enabled: user?.role === "student",
    refetchInterval: 15_000,
    refetchOnWindowFocus: true,
    refetchOnReconnect: true,
  });
}
