import katex from "katex";
import "katex/dist/katex.min.css";
import { BookOpen, ChevronRight, Play } from "lucide-react";
import { useMemo, type ReactNode } from "react";
import { Badge } from "../jichu/biaoqian";
import { Alert, AlertDescription, AlertTitle } from "../jichu/tishi";
import type { ContentBlock } from "./xieyi";
function Formula({ value }: { value: string }) {
  const html = useMemo(
    () =>
      katex.renderToString(value, {
        throwOnError: false,
        strict: "warn",
        trust: false,
        displayMode: true,
      }),
    [value],
  );
  return <div className="gongshi" dangerouslySetInnerHTML={{ __html: html }} />;
}
export function ContentRenderer({
  block,
  experiment,
  onVideo,
}: {
  block: ContentBlock;
  experiment?: ReactNode;
  onVideo: (block: ContentBlock, trigger: HTMLElement) => void;
}) {
  switch (block.type) {
    case "formula":
      return (
        <>
          <Formula value={block.formula || ""} />
          <p className="gongshi-shuoming">{block.text}</p>
        </>
      );
    case "callout":
      return (
        <Alert role="note">
          <BookOpen />
          <AlertTitle>{block.title}</AlertTitle>
          <AlertDescription>{block.text}</AlertDescription>
        </Alert>
      );
    case "experiment":
      return experiment ?? <p role="alert">当前页面暂不支持此交互。</p>;
    case "video":
      return (
        <button
          className="shipin-rukou"
          onClick={(e) => onVideo(block, e.currentTarget)}
        >
          <span className="shipin-suolue">
            <Play fill="currentColor" size={18} />
          </span>
          <span>
            <strong>{block.title}</strong>
            <small>{block.text}</small>
          </span>
          <Badge variant="outline">知识点视频</Badge>
          <ChevronRight size={19} />
        </button>
      );
    case "text":
      return <p className="jiaocai-zhengwen">{block.text}</p>;
    default:
      return <p role="alert">当前版本暂不支持此教材内容，请联系教师。</p>;
  }
}
