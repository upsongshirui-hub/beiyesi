export type Scene = "gongkai" | `banji:${string}`;

export type Course = {
  id: string;
  subject: string;
  title: string;
  subtitle: string;
  teacher: string;
  category: string;
  disciplineId?: string;
  categoryId?: string;
  level: string;
  cover: "regression" | "statistics" | "python";
  duration: number;
  points: number;
  learners: number;
  description: string;
  goals: string[];
  scenes: Scene[];
  sceneLabels: Record<string, string>;
  download: boolean;
  revision: string;
  capabilities?: { experiment: boolean; assessment: boolean; discussion: boolean; download: boolean };
};

export type ContentBlock = {
  id: string;
  type: "text" | "callout" | "formula" | "experiment" | "video";
  text: string;
  formula?: string;
  title?: string;
  audioUrl?: string;
  url?: string;
};

export type Section = {
  id: string;
  number: string;
  title: string;
  summary: string;
  minutes: number;
  blocks: ContentBlock[];
};

export type WordSite = {
  snapshotId: string;
  entry: string;
  sha256: string;
  sectionAnchors: Record<string, string>;
  /** Session-bound capability for the immutable published website. */
  url: string;
};

export type Lesson = {
  course: Course;
  sections: Section[];
  version: string;
  source: { title: string; page: number };
  experiment: {
    id: string;
    title: string;
    points: [number, number][];
    datasetId: string;
    template: string;
  };
  interactive?: {
    chapterTitle: string;
    courseTitle: string;
    sourceDocumentId: string;
    blocks: Record<string, unknown>[];
    prerequisiteBlocks: Record<string, unknown>[];
    resources: Record<string, unknown>[];
    learningObjectives: string[];
    reviewRequired: boolean;
    sectionAnchors: Record<string, string>;
    /** 教师已确认的智慧讲解，播放器在课件 iframe 内渲染。 */
    narrations: Record<string, unknown>[];
    wordSite?: WordSite;
  };
};
