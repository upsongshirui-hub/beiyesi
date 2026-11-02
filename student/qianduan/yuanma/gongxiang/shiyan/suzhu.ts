import type { Snapshot } from "./leixing";
export type CodeRun = {
  code: string;
  version: string;
  activityId: string;
  datasetId: string;
};
export type ExperimentHost = {
  workspaceHref: string;
  codeExecution: boolean;
  history?: Snapshot[];
  historyError?: unknown;
  onInteract: () => void;
  onRunningChange: (running: boolean) => void;
  onRunCode: (input: CodeRun) => Promise<Snapshot>;
  onSave: (snapshot: Snapshot) => Promise<Snapshot>;
};
