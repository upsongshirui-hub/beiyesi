import { cn } from "@/gongxiang/jichu/yangshi";
import { prefersReducedMotion } from "@/gongxiang/jichu/dongxiao";
import { useTutorMotion } from "@/zhujiao/pianhao";
import { TutorAvatar, type TutorMood } from "@/zhujiao/xingxiang";
import { useTutorVoice } from "@/zhujiao/yuyin";
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";

/** 形象动作：点头、挥手、前倾、雀跃、歪头、指向课件。 */
export type TeacherAction = "none" | "nod" | "wave" | "lean" | "hop" | "tilt" | "point";
const durations: Record<TeacherAction, number> = { none: 0, nod: 900, wave: 1300, lean: 1200, hop: 900, tilt: 1100, point: 1600 };

export function useTeacherAction() {
  const [action, setAction] = useState<TeacherAction>("none");
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  const play = useCallback((next: TeacherAction) => {
    clearTimeout(timer.current);
    setAction("none");
    if (next === "none" || prefersReducedMotion()) return;
    // 先复位再在下一帧设置，保证同一动作可以连续触发。
    requestAnimationFrame(() => {
      setAction(next);
      timer.current = setTimeout(() => setAction("none"), durations[next]);
    });
  }, []);
  useEffect(() => () => clearTimeout(timer.current), []);
  return [action, play] as const;
}

/** 空闲时偶尔歪头或点头，让形象更像真人；朗读、思考时不打扰。 */
export function useIdleLife(mood: TutorMood, busy: boolean, play: (action: TeacherAction) => void) {
  const motion = useTutorMotion();
  const speaking = useTutorVoice((state) => state.speaking);
  useEffect(() => {
    if (!motion.enabled || busy || speaking || mood !== "idle") return;
    const timer = setTimeout(() => {
      if (!document.hidden) play(Math.random() < 0.5 ? "tilt" : "nod");
    }, 14000 + Math.random() * 12000);
    return () => clearTimeout(timer);
  }, [motion.enabled, busy, speaking, mood, play]);
}

function VoiceWave() {
  const mouth = useTutorVoice((state) => state.mouth);
  const speaking = useTutorVoice((state) => state.speaking);
  if (!speaking) return null;
  return (
    <span className="aiz-shengbo" aria-hidden="true">
      {[0.6, 1, 0.8, 1, 0.6].map((weight, index) => (
        <i key={index} style={{ transform: `scaleY(${0.25 + Math.min(1, mouth * weight + (index % 2 ? 0.1 : 0))})` }} />
      ))}
    </span>
  );
}

const moodBubbles: Partial<Record<TutorMood, string>> = {
  thinking: "嗯，我翻一下课件…",
  celebrating: "这一节完成啦",
  curious: "我们换个角度想想？",
};

export function VirtualTeacher({ mood, action = "none", bubble, size = "large", character, className }: {
  mood: TutorMood;
  action?: TeacherAction;
  bubble?: ReactNode;
  size?: "small" | "medium" | "large";
  character?: "male" | "female";
  className?: string;
}) {
  const speaking = useTutorVoice((state) => state.speaking);
  const shown = bubble ?? moodBubbles[mood];
  return (
    <span className={cn("aiz-xingxiang", "aiz-" + size, className)} data-action={action} data-mood={mood}>
      {shown && <span className="aiz-qipao" role="status">{shown}</span>}
      {mood === "thinking" && <span className="aiz-sikao" aria-hidden="true"><i /><i /><i /></span>}
      {mood === "celebrating" && <span className="aiz-caidai" aria-hidden="true">{Array.from({ length: 8 }, (_, i) => <i key={i} />)}</span>}
      <span className="aiz-shenti">
        <TutorAvatar mood={mood} standing={mood === "idle" || speaking} character={character} />
      </span>
      <VoiceWave />
    </span>
  );
}
