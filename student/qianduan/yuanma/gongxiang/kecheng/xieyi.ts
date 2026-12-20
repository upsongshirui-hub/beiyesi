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
  publishedAt?: string;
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

/**
 * 服务端判分自测：学生课程内容 `interactive.resources[].questions[]` 上附带的只读标识。
 * 只用于标识题目，不携带答案或解析；`server_graded === true` 才允许向宿主提交。
 */
export type AssessmentQuestionMarker = {
  assessment_question_id: string;
  assessment_section_id: string;
  knowledge_point: string;
  server_graded: true;
};

/** 学生端课程播放器的已答回显；由 GET .../assessments/me 的 items 映射得到。 */
export type AssessmentEcho = {
  selectedIndex: number;
  isCorrect: boolean;
  explanation: string;
  attemptCount: number;
};

export type AssessmentState = Record<string, AssessmentEcho>;

export type AssessmentMeItem = {
  question_id: string;
  section_id: string;
  knowledge_point: string;
  first_is_correct: boolean;
  latest_selected_index: number;
  latest_is_correct: boolean;
  attempt_count: number;
  explanation: string;
};

export type AssessmentMeResponse = { version: string; items: AssessmentMeItem[] };

/** POST .../assessments/submissions 的判分结果（服务端 snake_case 字段）。 */
export type AssessmentSubmissionResult = {
  question_id: string;
  section_id: string;
  knowledge_point: string;
  attempt_no: number;
  selected_index: number;
  is_correct: boolean;
  explanation: string;
  submitted_at: string;
};
