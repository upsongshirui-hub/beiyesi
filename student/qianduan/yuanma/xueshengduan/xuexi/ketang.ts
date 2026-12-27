import { create } from "zustand";
type Blocker = "video" | "asking" | "running";
type Classroom = {
  lessonKey: string;
  current: string;
  playing: boolean;
  rate: number;
  pausedReason: string;
  blockers: Blocker[];
  assistant: boolean;
  celebration: number;
  video: string | null;
  setLesson: (key: string, block: string) => void;
  select: (id: string) => void;
  pause: (reason: string) => void;
  leave: () => void;
  resume: (from?: string) => void;
  block: (id: Blocker, on: boolean, reason: string) => void;
  setRate: (rate: number) => void;
  showAssistant: (open: boolean) => void;
  celebrate: () => void;
  showVideo: (url: string | null) => void;
  next: (id: string) => void;
};
export const useClassroom = create<Classroom>((set, get) => ({
  lessonKey: "",
  current: "",
  playing: false,
  rate: 1,
  pausedReason: "随时开始这一课",
  blockers: [],
  assistant: false,
  celebration: 0,
  video: null,
  setLesson: (key, current) => {
    if (get().lessonKey !== key)
      set({
        lessonKey: key,
        current,
        playing: false,
        blockers: [],
        assistant: false,
        celebration: 0,
        video: null,
        pausedReason: "已回到上次学习的位置",
      });
  },
  select: (current) =>
    set({ current, playing: false, pausedReason: "已切换学习内容" }),
  pause: (pausedReason) => set({ playing: false, pausedReason }),
  leave: () =>
    set({
      playing: false,
      assistant: false,
      video: null,
      blockers: [],
      pausedReason: "已离开当前课堂",
    }),
  resume: (from) => {
    const { current, blockers } = get();
    if (!blockers.length) set({ current: from ?? current, playing: true, pausedReason: "" });
  },
  block: (id, on, reason) =>
    set((s) => ({
      blockers: on
        ? [...new Set([...s.blockers, id])]
        : s.blockers.filter((x) => x !== id),
      ...(on ? { playing: false, pausedReason: reason } : {}),
    })),
  setRate: (rate) => set({ rate }),
  showAssistant: (assistant) => set({ assistant }),
  celebrate: () => set((state) => ({ celebration: state.celebration + 1 })),
  showVideo: (video) => {
    set({ video });
    get().block("video", !!video, "正在播放知识点视频");
  },
  next: (current) => set({ current }),
}));
