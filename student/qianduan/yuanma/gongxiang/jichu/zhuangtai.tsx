import { cn } from "@/gongxiang/jichu/yangshi";
import { Check } from "lucide-react";
export function StatusCheck({ done }: { done: boolean }) {
  return (
    <span
      className={cn("zhuangtai-dian", done && "yiwan")}
      aria-label={done ? "已完成" : "未完成"}
    >
      {done ? <Check size={12} /> : null}
    </span>
  );
}
