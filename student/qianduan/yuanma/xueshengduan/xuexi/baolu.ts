// Sample vertical coverage, not scroll distance. Three observations are needed
// before a band counts, so a fast swipe cannot fill the gaps in a long lesson.
export type RangeSample = { start: number; end: number };
export type Exposure = { ms: number; bands: number[] };
export function validRange(value: unknown): value is RangeSample {
  if (!value || typeof value !== "object") return false;
  const { start, end } = value as RangeSample;
  return Number.isFinite(start) && Number.isFinite(end) && start >= 0 && end <= 1 && end > start;
}
export const emptyExposure = (): Exposure => ({ ms: 0, bands: Array(40).fill(0) });
export function tick(state: Exposure, range: RangeSample, ms: number, active: boolean) {
  if (!active || !validRange(range) || ms < 1 || ms > 1000) return;
  state.ms = Math.min(8000, state.ms + ms);
  for (let i = 0; i < state.bands.length; i++) {
    const point = (i + .5) / state.bands.length;
    if (point >= range.start && point <= range.end) state.bands[i] = Math.min(1300, state.bands[i] + Math.min(ms, 550));
  }
}
export function qualifies(state: Exposure) {
  return state.ms >= 8000 && state.bands.filter(n => n >= 1300).length >= 30 && state.bands.slice(-4).some(n => n >= 1300);
}
