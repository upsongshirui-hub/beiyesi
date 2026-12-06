import { useSession } from "@/yingyong/huihua";
import { ArrowLeft } from "lucide-react";
import { Link, Navigate, useLocation } from "react-router-dom";
import "./yangshi.css";

export default function PracticeHome() {
  const { user } = useSession();
  const previous: unknown = useLocation().state?.fromStudentPage;
  const returnTo = typeof previous === "string" && /^\/(?![/\\])/.test(previous)
    && !/^\/shijian(?:[/?#]|$)/i.test(previous) ? previous : null;
  const studentId = (user?.studentNumber || user?.loginName || user?.id || "").trim();
  const studentName = (user?.name || "学苑新生").trim();
  const params = new URLSearchParams();
  if (studentId) params.set("xh", studentId);
  if (studentName) params.set("name", studentName);
  const src = "/xiaozhen/" + (params.toString() ? "?" + params.toString() : "");

  return (
    <div className="xz-town-shell">
      <div className="xz-town-return">
        <Link className="bx-btn" to={returnTo ?? "/"} replace>
          <ArrowLeft aria-hidden="true" size={16} />{returnTo ? "返回上一页" : "返回学习首页"}
        </Link>
      </div>
      <iframe
        className="xz-town-frame"
        title="经管实验"
        src={src}
      />
    </div>
  );
}

export function PracticeBrief() {
  return <Navigate to="/shijian" replace />;
}
