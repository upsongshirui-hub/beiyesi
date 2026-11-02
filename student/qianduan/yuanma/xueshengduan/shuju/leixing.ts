import type { Course, Scene } from "@/gongxiang/kecheng/xieyi";
export type Progress = {
  completed: string[];
  total: number;
  done: number;
  contentTotal: number;
  labDone: number;
  labTotal: number;
  assessmentTotal?: number;
  submitted: boolean;
  accuracy: number | null;
  resume: string;
  updated: string;
};

export type ClassInfo = {
  id: string;
  name: string;
  teacher: string;
  members: number;
  courses: string[];
  term: string;
};

export type ClassroomJoinRequest = {
  id: string;
  classroom_id: string;
  classroom_name: string;
  status: "pending" | "approved" | "rejected" | "cancelled";
  revision_no: number;
  requested_at: string;
  decision_reason: string | null;
};

export type Question = {
  id: string;
  text: string;
  type: "single" | "multiple";
  options: { id: string; text: string }[];
  point: string;
};

export type Thinking = {
  id: string;
  text: string;
  hint: string;
  point: string;
};

export type Attempt = {
  id: string;
  revision: number;
  submitted: boolean;
  questions: Question[];
  thinking: Thinking[];
  answers: Record<string, string[]>;
  thoughts: Record<string, string>;
  marked: string[];
  submittedAt?: string;
};

export type Result = {
  correct: number;
  total: number;
  accuracy: number;
  questions: (Question & {
    correct: string[];
    explanation: string;
    selected: string[];
    isCorrect: boolean;
  })[];
  thinking: (Thinking & { response: string; reference: string })[];
  submittedAt: string;
};

export type Topic = {
  id: string;
  title: string;
  body: string;
  author: string;
  role: string;
  createdAt: string;
  pinned: boolean;
  replies: {
    id: string;
    author: string;
    body: string;
    createdAt: string;
    role: string;
  }[];
  point?: string;
};

export type RecordItem = {
  id: string;
  courseId: string;
  courseTitle: string;
  scene: Scene;
  kind: "content" | "test" | "experiment";
  text: string;
  createdAt: string;
};

export type Dashboard = {
  courses: Course[];
  progress: Record<string, Progress>;
  classes: ClassInfo[];
  recent: RecordItem[];
};
