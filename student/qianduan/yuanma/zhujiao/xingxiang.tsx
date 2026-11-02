import { cn } from "@/gongxiang/jichu/yangshi";
import { useEffect, useRef, useState, type RefObject } from "react";
import { useTutorCharacter, useTutorMotion, type TutorCharacter } from "./pianhao";
import { useTutorVoice } from "./yuyin";

export type TutorMood = "idle" | "thinking" | "explaining" | "encouraging" | "celebrating" | "curious";
const assets = import.meta.glob<string>("./assets/adult/*.webp", { eager: true, query: "?url", import: "default" });
const poses = ["standing", "idle", "thinking", "explaining", "encouraging", "celebrating", "curious"] as const;
const characters: TutorCharacter[] = ["male", "female"];

function MouthFrames({ character, enabled, avatar }: {
  character: TutorCharacter; enabled: boolean; avatar: RefObject<HTMLSpanElement | null>;
}) {
  const mouth = useTutorVoice((state) => state.mouth);
  useEffect(() => { if (avatar.current) avatar.current.dataset.mouth = String(enabled ? mouth : 0); }, [avatar, enabled, mouth]);
  return (["talk-small", "talk-open"] as const).map((expression, index) =>
    <img key={character + expression} className="zhujiao-kouxing" src={assets[`./assets/adult/${character}-${expression}.webp`]}
      style={{ opacity: enabled ? Math.min(1, Math.max(0, mouth * 2 - index)) : 0 }}
      alt="" width={384} height={464} draggable={false} decoding="async" />);
}

export function TutorAvatar({
  mood = "idle",
  standing = false,
  character: selected,
  animated = true,
}: {
  mood?: TutorMood;
  standing?: boolean;
  character?: TutorCharacter;
  animated?: boolean;
}) {
  const { character } = useTutorCharacter();
  const motion = useTutorMotion();
  const speaking = useTutorVoice((state) => state.speaking) && animated;
  const voiceMode = useTutorVoice((state) => state.mode);
  const avatar = useRef<HTMLSpanElement>(null);
  const [loaded, setLoaded] = useState<Set<string>>(() => new Set());
  const current = selected || character;
  const pose = standing || speaking ? "standing" : mood;
  const source = assets[`./assets/adult/${current}-${pose}.webp`];
  const fallback = assets[`./assets/adult/${current}-standing.webp`];
  const [visible, setVisible] = useState(fallback);
  useEffect(() => {
    if (!animated) { setVisible(source); return; }
    if (!loaded.has(source)) return;
    const timer = setTimeout(() => setVisible(source), speaking || !motion.enabled ? 0 : 100);
    return () => clearTimeout(timer);
  }, [animated, source, loaded, speaking, motion.enabled]);
  const activeVoice = speaking && motion.enabled && visible === source && pose === "standing";
  useEffect(() => {
    const element = avatar.current;
    if (!element) return;
    let inView = true;
    const update = () => {
      element.dataset.motion = animated && motion.enabled && inView && !document.hidden ? "running" : "paused";
    };
    const observer = new IntersectionObserver(([entry]) => {
      inView = entry.isIntersecting;
      update();
    });
    observer.observe(element);
    document.addEventListener("visibilitychange", update);
    update();
    return () => {
      observer.disconnect();
      document.removeEventListener("visibilitychange", update);
    };
  }, [animated, motion.enabled]);
  return (
    <span ref={avatar} className={cn("zhujiao-touxiang", standing && "standing")}
      data-character={current} data-mood={mood} data-speaking={speaking}
      data-voice-mode={voiceMode}
      data-animated={animated && motion.enabled} aria-hidden="true">
      <span className="zhujiao-dongzuo">
        {(animated ? characters : [current]).flatMap((choice) => (animated ? poses : [pose]).map((expression) => {
          const url = assets[`./assets/adult/${choice}-${expression}.webp`];
          return <img key={choice + expression} src={url} className={cn("zhujiao-biaoqing", (!animated || url === visible) && "is-current")}
            onLoad={(event) => { void event.currentTarget.decode().then(() =>
              setLoaded((previous) => previous.has(url) ? previous : new Set([...previous, url]))).catch(() => {}); }}
            alt="" width={384} height={464} draggable={false} decoding="async" />;
        }))}
        {animated && <MouthFrames character={current} enabled={activeVoice} avatar={avatar} />}
      </span>
    </span>
  );
}

export function TutorCharacterSwitch() {
  const { character, select } = useTutorCharacter();
  return (
    <div className="zhujiao-xingxiang-xuanze" role="group" aria-label="助教形象">
      <span>助教形象</span>
      <div>
        {(["male", "female"] as const).map((choice) => (
          <button type="button" key={choice} aria-pressed={character === choice}
            aria-label={choice === "male" ? "切换为男助教" : "切换为女助教"}
            onClick={() => select(choice)} title="自动保存到当前账号的本机设置">
            <TutorAvatar character={choice} standing animated={false} />
            <span>{choice === "male" ? "男助教" : "女助教"}</span>
          </button>
        ))}
      </div>
    </div>
  );
}
