import { Loading } from "@/gongxiang/jichu/fankui";
import { useEffect } from "react";

/** Account creation, activation and login belongs to the shared platform. */
export default function Auth({ teacher = false }: { teacher?: boolean }) {
  useEffect(() => {
    window.location.replace(`/login?portal=${teacher ? "teacher" : "student"}`);
  }, [teacher]);
  return <Loading label="正在前往统一登录…" />;
}
