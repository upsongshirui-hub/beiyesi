export type Snapshot = {
  id?: string;
  activityId: string;
  version: string;
  datasetId: string;
  w: number;
  b: number;
  mse: number;
  points: [number, number][];
  code: string;
  runId: string;
  createdAt: string;
  mode: "parameters" | "python";
  prediction?: string;
};
