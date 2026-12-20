import type { Course, Scene } from "@/gongxiang/kecheng/xieyi";
import type { Dashboard, Progress } from "../shuju/leixing";

export function learningState(progress?: Progress) {
  if (progress && progress.total > 0 && progress.done >= progress.total) return "completed";
  return progress && (progress.done > 0 || progress.resume) ? "learning" : "notstarted";
}

export function personalCourses(dashboard: Dashboard) {
  return dashboard.courses.filter((course) => course.scenes.some((scene) =>
    scene.startsWith("banji:") || learningState(dashboard.progress[course.id + "|" + scene]) !== "notstarted"));
}

function percent(done: number, total: number) {
  if (total <= 0 || done <= 0) return 0;
  return done >= total ? 100 : Math.max(1, Math.min(99, Math.round(done / total * 100)));
}
export function progressPercent(progress?: Progress) {
  return progress ? percent(progress.done, progress.total) : 0;
}

export function readingPercent(progress?: Progress) {
  return progress ? percent(progress.completed.length, progress.contentTotal) : 0;
}

function updatedAt(progress?: Progress) {
  const timestamp = Date.parse(progress?.updated || "");
  return Number.isFinite(timestamp) ? timestamp : 0;
}

export function learningScene(course: Course, progress: Dashboard["progress"]): Scene {
  const recent = course.scenes.filter((scene) => learningState(progress[course.id + "|" + scene]) !== "notstarted")
    .sort((first, second) => updatedAt(progress[course.id + "|" + second]) - updatedAt(progress[course.id + "|" + first]));
  return recent[0] || course.scenes.find((scene) => scene.startsWith("banji:")) || "gongkai";
}

export function nextLearning(dashboard: Dashboard) {
  const options = dashboard.courses.flatMap((course) => course.scenes.map((scene) => ({
    course, scene, progress: dashboard.progress[course.id + "|" + scene],
  })));
  const unfinished = options.filter((option) => learningState(option.progress) !== "completed");
  return [...(unfinished.length ? unfinished : options)].sort((first, second) =>
    Number(learningState(second.progress) === "learning") - Number(learningState(first.progress) === "learning") ||
    updatedAt(second.progress) - updatedAt(first.progress))[0];
}

export const courseActivities = [
  { key: "experiment", path: "shiyan", label: "配套实验", description: "调整参数，观察数据与结果" },
  { key: "assessment", path: "ceshi", label: "章末测试", description: "完成教师发布的测验与思考题" },
  { key: "discussion", path: "taolun", label: "本章讨论", description: "分享理解，提出问题" },
] as const;

export function availableActivities(course: Course) {
  return courseActivities.filter((activity) => course.capabilities?.[activity.key] === true);
}
