export type TutorSpeechRequest = {
  text: string;
  rate: number;
  character?: "male" | "female";
};

export type TutorSpeechAudio = {
  url: string;
  release?: () => void;
};

export interface TutorSpeechProvider {
  synthesize: (request: TutorSpeechRequest, signal: AbortSignal) => Promise<TutorSpeechAudio>;
}

export function speechSegments(text: string, limit = 180) {
  const clauses = text.match(/[^。！？；\n.!?;]+[。！？；\n.!?;]*|[。！？；\n.!?;]+/gu) || [];
  const segments: string[] = [];
  let pending = "";
  for (const clause of clauses) {
    if (pending.length + clause.length <= limit) { pending += clause; continue; }
    if (pending.trim()) segments.push(pending.trim());
    pending = "";
    const characters = Array.from(clause);
    while (characters.length > limit) segments.push(characters.splice(0, limit).join(""));
    pending = characters.join("");
  }
  if (pending.trim()) segments.push(pending.trim());
  return segments;
}
