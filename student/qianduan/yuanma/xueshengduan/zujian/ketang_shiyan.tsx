import { api, post } from "@/gongxiang/jiekou/qingqiu";
import type { Lesson } from "@/gongxiang/kecheng/xieyi";
import type { Snapshot } from "@/gongxiang/shiyan/leixing";
import type { CodeRun } from "@/gongxiang/shiyan/suzhu";
import LinearFit from "@/gongxiang/shiyan/xianxing_nihe";
import { useSession } from "@/yingyong/huihua";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useScope } from "../shuju/kecheng";
import { useClassroom } from "../xuexi/ketang";
export default function StudentExperiment({
  lesson,
  expanded = false,
}: {
  lesson: Lesson;
  expanded?: boolean;
}) {
  const { path, key, link } = useScope();
  const { environment } = useSession();
  const qc = useQueryClient();
  const history = useQuery({
    queryKey: ["snapshots", ...key, lesson.version],
    queryFn: ({ signal }) =>
      api<Snapshot[]>(
        path("/snapshots") +
          (key[3] === "published"
            ? "&version=" + encodeURIComponent(lesson.version)
            : ""),
        { signal },
      ),
    enabled: expanded,
  });
  async function save(snapshot: Snapshot) {
    const saved = await post<Snapshot>(path("/snapshots"), snapshot);
    await Promise.all([
      qc.invalidateQueries({ queryKey: ["snapshots", ...key] }),
      qc.invalidateQueries({ queryKey: ["progress", ...key] }),
      qc.invalidateQueries({ queryKey: ["dashboard"] }),
      qc.invalidateQueries({ queryKey: ["records"] }),
    ]);
    return saved;
  }
  return (
    <LinearFit
      lesson={lesson}
      mode={expanded ? "workspace" : "inline"}
      host={{
        workspaceHref:
          link("shiyan") +
          (key[3] === "published"
            ? "&version=" + encodeURIComponent(lesson.version)
            : ""),
        codeExecution: environment.codeExecution,
        history: history.data,
        historyError: history.error,
        onInteract: () =>
          useClassroom.getState().pause("正在操作实验，点击继续可恢复教材朗读"),
        onRunningChange: (running) =>
          useClassroom
            .getState()
            .block("running", running, running ? "实验运行中" : ""),
        onRunCode: (input: CodeRun) => post<Snapshot>(path("/run"), input),
        onSave: save,
      }}
    />
  );
}
