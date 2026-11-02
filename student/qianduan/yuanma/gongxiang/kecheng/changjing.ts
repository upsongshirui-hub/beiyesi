import type { Scene } from "@/gongxiang/kecheng/xieyi";
export const sceneName = (scene: string, labels?: Record<string, string>) =>
  labels?.[scene] || (scene === "gongkai" ? "公开课程" : "班级课程");
export const firstScene = (scenes: Scene[]) =>
  scenes.find((s) => s.startsWith("banji:")) || "gongkai";
