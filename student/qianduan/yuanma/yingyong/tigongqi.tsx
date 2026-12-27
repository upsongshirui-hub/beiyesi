import { ErrorView, Loading } from "@/gongxiang/jichu/fankui";
import { api, ApiError, setCsrfToken } from "@/gongxiang/jiekou/qingqiu";
import type { Environment, PlatformIdentity, User } from "@/gongxiang/jiekou/shenfen";
import { SessionContext } from "@/yingyong/huihua";
import { applyGexinghua } from "@/gongxiang/geren/gexinghua";
import { useQuery } from "@tanstack/react-query";
import { Suspense, useEffect } from "react";
import { Outlet, useLocation } from "react-router-dom";
import { Toaster } from "sonner";
import { queryClient } from "./huancun";

const environment: Environment = {
  browserNarration: "speechSynthesis" in window && "SpeechSynthesisUtterance" in window,
  codeExecution: false,
  registration: false,
};

async function loadSession(): Promise<User | null> {
  try {
    const identity = await api<PlatformIdentity>("/auth/me");
    setCsrfToken(identity.csrf_token);
    return {
      id: identity.user_id,
      name: identity.display_name,
      role: identity.role,
      email: "",
      loginName: identity.login_name,
      phone: identity.phone || undefined,
      studentNumber: identity.student_number || undefined,
      memberId: identity.member_id,
      tenantId: identity.tenant_id,
      portalPath: identity.portal_path,
    };
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) {
      setCsrfToken("");
      return null;
    }
    throw error;
  }
}

export function Root() {
  const session = useQuery({ queryKey: ["session"], queryFn: loadSession, retry: false });
  useEffect(() => { applyGexinghua(); }, []);
  const location = useLocation();
  useEffect(() => {
    const expired = () => {
      queryClient.clear();
      window.location.replace("/login?portal=student&reason=session-expired");
    };
    window.addEventListener("jinke-session-expired", expired);
    return () => window.removeEventListener("jinke-session-expired", expired);
  }, []);
  useEffect(() => {
    document.title = "智商博学 · " + (
      location.pathname === "/fuxi" ? "个人知识复习中心" :
      location.pathname.startsWith("/shijian") ? "经管实验" :
      /^\/xueyuan\/(?:xuezhe|huiketing)(?:\/|$)/.test(location.pathname) ? "与大师对话" :
      location.pathname.startsWith("/geren/banji") ? "我的班级" :
      location.pathname.startsWith("/geren") ? "个人中心" : "我的学习"
    );
  }, [location.pathname]);
  if (session.isPending) return <Loading label="正在读取账号信息…" />;
  if (session.error) return <ErrorView error={session.error} retry={() => void session.refetch()} />;
  return (
    <SessionContext value={{ user: session.data || null, environment, refresh: () => session.refetch() }}>
      <Suspense fallback={<Loading />}><Outlet /></Suspense>
      <Toaster position="top-center" richColors closeButton />
    </SessionContext>
  );
}
