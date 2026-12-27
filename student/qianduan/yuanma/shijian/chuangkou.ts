import { useLayoutEffect } from "react";
import { ApiError } from "@/gongxiang/jiekou/qingqiu";

// 只在小镇的实验浮窗内使用简版外壳；普通学生页面和独立访问不受影响。
export const inTown = window.parent !== window && window.name === "town-practice";
export const townMapEvent = "jinke-town-show-map";

// 仅用于读取。权限、参数、主动取消及写入失败均不能自动重发。
export const practiceRead = {
  retry: (count: number, error: Error) => count < 2 && (
    error instanceof ApiError ? error.status >= 500 : error instanceof TypeError || error.name === "TimeoutError"
  ),
  retryDelay: (count: number) => 350 * (count + 1),
};

// 只兼容旧版外壳里的实验子窗口。已有浮窗支持的外壳、顶层应用和普通页面均不接管。
export function useTownWindow() {
  useLayoutEffect(() => {
    if (!inTown) return;
    const main = document.getElementById("zhuyao");
    if (!main || main.classList.contains("sj-town-practice")) return;
    main.classList.add("sj-town-practice");
    function close(e: KeyboardEvent) {
      if (e.key === "Escape" && !e.defaultPrevented && !document.querySelector('[aria-modal="true"]')) {
        window.parent.postMessage({ type: "town-close" }, window.location.origin);
      }
    }
    window.addEventListener("keydown", close, true);
    return () => {
      main.classList.remove("sj-town-practice");
      window.removeEventListener("keydown", close, true);
    };
  }, []);
}
