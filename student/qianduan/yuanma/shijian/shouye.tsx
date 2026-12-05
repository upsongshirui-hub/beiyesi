import { useSession } from "@/yingyong/huihua";
import { Navigate } from "react-router-dom";
import "./yangshi.css";

export default function PracticeHome() {
  const { user } = useSession();
  const studentId = (user?.studentNumber || user?.loginName || user?.id || "").trim();
  const studentName = (user?.name || "学苑新生").trim();
  const params = new URLSearchParams();
  if (studentId) params.set("xh", studentId);
  if (studentName) params.set("name", studentName);
  const src = "/xiaozhen/" + (params.toString() ? "?" + params.toString() : "");

  return (
    <div className="xz-town-shell">
      <iframe
        className="xz-town-frame"
        title="贝叶斯小镇"
        src={src}
      />
    </div>
  );
}

export function PracticeBrief() {
  return <Navigate to="/shijian" replace />;
}
