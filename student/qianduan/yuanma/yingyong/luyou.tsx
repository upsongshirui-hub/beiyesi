import { ErrorView, Loading } from "@/gongxiang/jichu/fankui";
import StudentShell from "@/xueshengduan/zujian/waike";
import { useSession } from "@/yingyong/huihua";
import { lazy, useEffect } from "react";
import { createBrowserRouter, Navigate, useLocation, useParams } from "react-router-dom";
import { Root } from "./tigongqi";
const Auth = lazy(() => import("@/yingyong/denglu"));
const PersonalCenter = lazy(() => import("@/xueshengduan/yemian/geren_jicheng"));
const Home = lazy(() => import("@/xueshengduan/yemian/shouye"));
const Classes = lazy(() => import("@/xueshengduan/yemian/banji"));
const Catalog = lazy(() => import("@/xueshengduan/yemian/kecheng_liebiao"));
const Overview = lazy(() => import("@/xueshengduan/yemian/kecheng_gailan"));
const Classroom = lazy(() => import("@/xueshengduan/yemian/ronghe_ketang"));
const Discussion = lazy(() => import("@/xueshengduan/yemian/taolun"));
const Test = lazy(() => import("@/xueshengduan/yemian/ceshi"));
const Analysis = lazy(() => import("@/xueshengduan/yemian/jiexi"));
const Records = lazy(() => import("@/xueshengduan/yemian/jilu"));
const Works = lazy(() => import("@/xueshengduan/yemian/zuopin"));
const Gallery = lazy(() => import("@/xueyuan/yemian").then(m => ({ default: m.Gallery })));
const Study = lazy(() => import("@/xueyuan/yemian").then(m => ({ default: m.Study })));
const Shelf = lazy(() => import("@/xueyuan/yemian").then(m => ({ default: m.Shelf })));
const ReviewCenter = lazy(() => import("@/xueyuan/fuxi"));
const GraphPage = lazy(() => import("@/xueyuan/tupu"));
const PracticeHome = lazy(() => import("@/shijian/shouye"));
const PracticeBrief = lazy(() => import("@/shijian/shouye").then(m => ({ default: m.PracticeBrief })));
const PracticePlay = lazy(() => import("@/shijian/zuo"));
const PracticeReview = lazy(() => import("@/shijian/fupan"));

function PersonalRedirect({ section }: { section: "banji" | "jilu" }) {
  const { classId } = useParams();
  const location = useLocation();
  return <Navigate replace to={"/geren/" + section + (classId ? "/" + encodeURIComponent(classId) : "") + location.search + location.hash} />;
}

function ExternalPortal({ role }: { role: "teacher" | "admin" }) {
  useEffect(() => { window.location.replace(role === "teacher" ? "/teacher/" : "/admin/"); }, [role]);
  return <Loading label="正在进入你的工作台…" />;
}

function Guard() {
  const { user } = useSession();
  if (user?.role === "teacher" || user?.role === "admin") return <ExternalPortal role={user.role} />;
  return user ? <StudentShell /> : <Navigate to="/denglu" replace />;
}

export const router = createBrowserRouter([{
  element: <Root />,
  errorElement: <ErrorView error={new Error("页面不存在或暂时不可用。")} retry={() => window.location.assign("/student/")} />,
  children: [
    { path: "/denglu", element: <Auth /> },
    { path: "/jiaoshi", element: <Auth teacher /> },
    {
      element: <Guard />,
      children: [
        { index: true, element: <Home /> },
        { path: "wode", element: <Catalog own /> },
        { path: "guangchang", element: <Catalog /> },
        { path: "zuopin", element: <Works /> },
        { path: "xueyuan/xuezhe", element: <Gallery /> },
        { path: "xueyuan/huiketing", element: <Study /> },
        { path: "xueyuan/xuezhe/:slug", element: <Study /> },
        { path: "xueyuan/tushuguan", element: <Shelf /> },
        { path: "fuxi", element: <ReviewCenter /> },
        { path: "xueyuan/tupu", element: <GraphPage /> },
        { path: "kecheng/:id/tupu", element: <GraphPage course /> },
        { path: "shijian", element: <PracticeHome /> },
        { path: "shijian/fupan/:attempt", element: <PracticeReview /> },
        { path: "shijian/:id", element: <PracticeBrief /> },
        { path: "shijian/:id/zuo", element: <PracticePlay /> },
        { path: "banji", element: <PersonalRedirect section="banji" /> },
        { path: "banji/:classId", element: <PersonalRedirect section="banji" /> },
        { path: "jilu", element: <PersonalRedirect section="jilu" /> },
        {
          path: "geren", element: <PersonalCenter />, children: [
            { path: "banji", element: <Classes /> },
            { path: "banji/:classId", element: <Classes /> },
            { path: "jilu", element: <Records /> },
          ],
        },
        { path: "kecheng/:id", element: <Overview /> },
        { path: "kecheng/:id/ketang", element: <Classroom /> },
        { path: "kecheng/:id/shiyan", element: <Classroom experiment /> },
        { path: "kecheng/:id/taolun", element: <Discussion /> },
        { path: "kecheng/:id/ceshi", element: <Test /> },
        { path: "kecheng/:id/jiexi", element: <Analysis /> },
        { path: "*", element: <ErrorView error={new Error("页面不存在。")} retry={() => window.location.assign("/student/")} /> },
      ],
    },
  ],
}], { basename: "/student" });
