import { usePracticeDelivery } from "@/xueyuan/dati";
import { useProgressDelivery } from "../shuju/tongbu";
import { Button } from "@/gongxiang/jichu/anniu";
import { Avatar } from "@/gongxiang/geren/touxiang";
import { Logo } from "@/gongxiang/jichu/pinpai";
import { post, setCsrfToken } from "@/gongxiang/jiekou/qingqiu";
import { useSession } from "@/yingyong/huihua";
import { useQueryClient } from "@tanstack/react-query";
import { GraduationCap, LogOut } from "lucide-react";
import { useEffect, useState } from "react";
import { createPath, Link, NavLink, Outlet, useLocation } from "react-router-dom";
import { toast } from "sonner";
import { TutorProvider } from "@/zhujiao/peizhi";
export default function StudentShell() {
  const { user } = useSession();
  const memoryOnly = useProgressDelivery();
  usePracticeDelivery();
  const location = useLocation();
  const qc = useQueryClient();
  const [loggingOut, setLoggingOut] = useState(false);
  const [showBackTop, setShowBackTop] = useState(false);
  const isClassroom = /^\/kecheng\/[^/]+\/ketang(?:\/|$)/.test(location.pathname);
  const isTownLab = /^\/shijian\/?$/.test(location.pathname);
  const hideTopBar = isClassroom || isTownLab;
  useEffect(() => {
    const onScroll = () => setShowBackTop((window.scrollY || document.documentElement.scrollTop) > 240);
    window.addEventListener("scroll", onScroll, { passive: true });
    onScroll();
    return () => window.removeEventListener("scroll", onScroll);
  }, []);
  useEffect(() => { window.scrollTo(0, 0); }, [location.pathname]);
  async function logout() {
    if (loggingOut) return;
    if (memoryOnly && !window.confirm("有阅读记录尚未上传，浏览器也无法备份。退出后这部分记录可能丢失。仍要退出吗？")) return;
    setLoggingOut(true);
    try {
      await post("/auth/logout");
      setCsrfToken("");
      await qc.cancelQueries();
      qc.clear();
      window.location.replace("/login?portal=student");
    } catch (e) {
      toast.error((e as Error).message);
      setLoggingOut(false);
    }
  }
  return (
    <TutorProvider value={{ accountScope: JSON.stringify([user?.tenantId, user?.id]) }}>
      <a className="tiaoguo" href="#zhuyao">跳到主要内容</a>
      <button type="button" className="jinke-back-top" hidden={!showBackTop}
        onClick={() => window.scrollTo({ top: 0, behavior: "smooth" })} aria-label="回到顶部" title="回到顶部">↑</button>
      {!hideTopBar && <header className="dinglan">
        <Logo />
        <nav className="student-main-nav" aria-label="主要导航">
          {[
            ["/", "学习首页"],
            ["/wode", "我的课程"],
            ["/fuxi", "复习中心"],
            ["/guangchang", "公开课程"],
            ["/zuopin", "我的作品"],
            ["/xueyuan/xuezhe", "与大师对话"],
            ["/shijian", "经管实验"],
          ].map(([to, label]) => <NavLink end={to === "/"} key={to} to={to}
            state={to === "/shijian" ? (location.pathname === to ? location.state : { fromStudentPage: createPath(location) }) : undefined}
          >{label}</NavLink>)}
        </nav>
        <div className="dinglan-you">
          <Link to="/geren/banji?join=1" className="sousuo-rukou"><GraduationCap size={16} /><span>加入班级</span></Link>
          <Link className="geren-rukou" to="/geren" aria-label="进入个人中心" title="个人中心">
            <Avatar kind={user?.avatar} /><span className="yonghu-ming">{user?.name}</span>
          </Link>
          <Button variant="ghost" size="icon" aria-label="退出登录" title="退出登录" disabled={loggingOut} onClick={() => void logout()}><LogOut /></Button>
        </div>
      </header>}
      <main id="zhuyao" tabIndex={-1} className={hideTopBar ? "ketang-quanping" : undefined}><Outlet /></main>
    </TutorProvider>
  );
}
