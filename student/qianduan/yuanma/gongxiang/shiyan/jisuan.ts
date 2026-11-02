import type { Snapshot } from "@/gongxiang/shiyan/leixing";
export function meanSquaredError(
  points: [number, number][],
  w: number,
  b: number,
) {
  return (
    points.reduce((sum, [x, y]) => sum + (y - (w * x + b)) ** 2, 0) /
    Math.max(1, points.length)
  );
}
export function bestFit(points: [number, number][]) {
  const n = points.length,
    sx = points.reduce((s, p) => s + p[0], 0),
    sy = points.reduce((s, p) => s + p[1], 0),
    sxy = points.reduce((s, p) => s + p[0] * p[1], 0),
    sxx = points.reduce((s, p) => s + p[0] ** 2, 0);
  const denominator = n * sxx - sx * sx;
  const w = denominator ? (n * sxy - sx * sy) / denominator : 0;
  return { w, b: (sy - w * sx) / Math.max(n, 1) };
}
export function createSnapshot(
  input: Omit<Snapshot, "mse" | "createdAt" | "runId">,
): Snapshot {
  return {
    ...input,
    points: input.points.map((p) => [...p] as [number, number]),
    mse: meanSquaredError(input.points, input.w, input.b),
    createdAt: new Date().toISOString(),
    runId: crypto.randomUUID(),
  };
}
