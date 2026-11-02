import type { Lesson } from "@/gongxiang/kecheng/xieyi";
import { useScope } from "@/xueshengduan/shuju/kecheng";
import { useClassroom } from "@/xueshengduan/xuexi/ketang";
import { stopTutorVoice } from "@/zhujiao/yuyin";
import { useEffect } from "react";
import AiTeacherPanel from "./mianban";
import "./yangshi.css";

/** 将当前课堂、段落与引用定位接入 AI 助教。 */
export default function StudentAiTeacher({ lesson, onCitation }: {
  lesson: Lesson;
  onCitation: (id: string) => void;
}) {
  const { id, scene, key } = useScope();
  const open = useClassroom((s) => s.assistant);
  const current = useClassroom((s) => s.current);
  const celebration = useClassroom((s) => s.celebration);
  const video = useClassroom((s) => s.video);
  useEffect(() => { if (video) stopTutorVoice(); }, [video]);
  return (
    <AiTeacherPanel
      key={JSON.stringify([...key, lesson.version])}
      lesson={lesson}
      onCitation={onCitation}
      host={{
        course: id,
        scene,
        draftScope: JSON.stringify([id, scene, lesson.version]),
        open,
        current,
        celebration,
        onOpen: () => useClassroom.getState().showAssistant(true),
        onDismissCourse: () => useClassroom.getState().showAssistant(false),
        onClose: () => {
          useClassroom.getState().showAssistant(false);
          requestAnimationFrame(() => document.getElementById("ketang-zhujiao-rukou")?.focus({ preventScroll: true }));
        },
        onInteract: () => useClassroom.getState().pause("正在向老师提问"),
        onRead: () => useClassroom.getState().pause("正在听老师讲解"),
        onBusyChange: (busy) => useClassroom.getState().block("asking", busy, busy ? "正在向老师提问" : ""),
      }}
    />
  );
}
