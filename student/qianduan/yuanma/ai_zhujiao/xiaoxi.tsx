import { Button } from "@/gongxiang/jichu/anniu";
import { ReplyContent } from "@/zhujiao/huifu_neirong";
import { BookOpen, ChevronRight, Lightbulb, Quote, RotateCcw, Square, Volume2 } from "lucide-react";
import type { AiMode, AiRequest } from "./jiekou";

export type AiMessage = {
  id: string;
  role: "user" | "assistant";
  mode: AiMode;
  text: string;
  extension?: string;
  selection?: string;
  citations: { blockId: string; label: string; quote?: string }[];
  followups: string[];
  partial?: boolean;
  reviewing?: boolean;
  stopped?: boolean;
  error?: boolean;
  refused?: boolean;
  request?: AiRequest;
};

/** 只保留已完成、未被拒答的近几轮问答，供模型理解追问指代。 */
export function historyOf(messages: AiMessage[], version: string): NonNullable<AiRequest["history"]> {
  return messages
    .filter((m) => m.role === "assistant" && m.request?.version === version && m.text && !m.partial && !m.error && !m.refused && !m.stopped)
    .slice(-3)
    .map((m) => ({ question: m.request!.message, answer: m.text.slice(0, 4500), currentBlock: m.request!.currentBlock }));
}

export function MessageView({ message, last, busy, reading, onCitation, onRead, onRetry, onFollowup }: {
  message: AiMessage;
  last: boolean;
  busy: boolean;
  reading: boolean;
  onCitation: (blockId: string) => void;
  onRead: () => void;
  onRetry: () => void;
  onFollowup: (text: string) => void;
}) {
  const m = message;
  if (m.role === "user") return (
    <article className="xiaoxi user">
      <span className="xiaoxi-juese">我</span>
      {m.selection && <blockquote className="aiz-xuanzhong"><Quote size={12} />{m.selection}</blockquote>}
      <div className="xiaoxi-neirong">{m.text}</div>
    </article>
  );
  return (
    <article className={"xiaoxi assistant" + (m.refused ? " aiz-jujue" : "")}>
      <span className="xiaoxi-juese">智能助教</span>
      <div className="xiaoxi-neirong">
        {m.text ? <ReplyContent text={m.text} /> : m.partial && (m.reviewing ? "正在核对课件依据…" : "正在思考…")}
        {m.partial && <span className="liushi-guangbiao" />}
      </div>
      {m.extension && (
        <aside className="aiz-tuozhan" aria-label="课外拓展">
          <strong><Lightbulb size={14} />补充说明</strong>
          <ReplyContent text={m.extension} />
        </aside>
      )}
      {m.citations.length > 0 && (
        <div className="aiz-yinyong" aria-label="课件依据">
          <span className="aiz-yinyong-title">课件依据 · {m.citations.length} 条</span>
          {m.citations.map((c) => (
            <button key={c.blockId} className="yinyong" title={c.quote ? "“" + c.quote + "”" : undefined}
              aria-label={c.quote ? `${c.label}：${c.quote}` : `定位到${c.label}`} onClick={() => onCitation(c.blockId)}>
              <BookOpen size={13} />{c.label}<ChevronRight size={12} />
            </button>
          ))}
        </div>
      )}
      {m.error && m.request && (
        <Button variant="ghost" size="sm" disabled={busy} onClick={onRetry}><RotateCcw data-icon="inline-start" />重试本次提问</Button>
      )}
      {!m.partial && !m.error && !m.stopped && m.text && (
        <Button variant="ghost" size="sm" onClick={onRead} aria-label={reading ? "停止朗读" : "朗读这段回复"}>
          {reading ? <Square /> : <Volume2 />}{reading ? "停止朗读" : "朗读"}
        </Button>
      )}
      {last && !busy && !m.partial && !m.error && !m.stopped && (
        <div className="zhujiao-zhuiwen" aria-label="继续追问">
          {[...new Set(m.refused ? ["请解释当前段落的关键概念"] : [...m.followups, "再简单一点", "先给我一个提示"])].slice(0, 3).map((prompt) =>
            <button key={prompt} onClick={() => onFollowup(prompt)}>{prompt}</button>)}
        </div>
      )}
    </article>
  );
}
