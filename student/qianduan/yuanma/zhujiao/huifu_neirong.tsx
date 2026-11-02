import { Fragment, useMemo } from "react";
import katex from "katex";
import "katex/dist/katex.min.css";

function MathText({ value, display = false }: { value: string; display?: boolean }) {
  const html = useMemo(() => katex.renderToString(value, {
    displayMode: display, throwOnError: false, trust: false, strict: "ignore", maxExpand: 500, maxSize: 10,
  }), [value, display]);
  return <span className={display ? "huifu-gongshi" : undefined} dangerouslySetInnerHTML={{ __html: html }} />;
}

function InlineText({ text }: { text: string }) {
  return text.split(/(\\\([\s\S]*?\\\)|\$[^\n$]+\$|\*\*[^\n]+?\*\*|`[^\n`]+`)/g).map((part, index) => {
    if (part.startsWith("\\(") && part.endsWith("\\)")) return <MathText key={index} value={part.slice(2, -2)} />;
    if (part.startsWith("$") && part.endsWith("$") && part.length > 2) return <MathText key={index} value={part.slice(1, -1)} />;
    if (part.startsWith("**") && part.endsWith("**")) return <strong key={index}>{part.slice(2, -2)}</strong>;
    if (part.startsWith("`") && part.endsWith("`")) return <code key={index}>{part.slice(1, -1)}</code>;
    return <Fragment key={index}>{part}</Fragment>;
  });
}

function Paragraphs({ text }: { text: string }) {
  return text.split(/\n\s*\n/).filter((part) => part.trim()).map((part, index) => {
    const lines = part.trim().split("\n");
    if (lines.every((line) => /^\s*[-*] /.test(line))) return <ul key={index}>{lines.map((line, lineIndex) =>
      <li key={lineIndex}><InlineText text={line.replace(/^\s*[-*] /, "")} /></li>)}</ul>;
    if (lines.every((line) => /^\s*\d+[.)] /.test(line))) return <ol key={index}>{lines.map((line, lineIndex) =>
      <li key={lineIndex}><InlineText text={line.replace(/^\s*\d+[.)] /, "")} /></li>)}</ol>;
    return <p key={index}><InlineText text={part} /></p>;
  });
}

export function ReplyContent({ text }: { text: string }) {
  const pieces = text.split(/(```[\s\S]*?```|\$\$[\s\S]*?\$\$|\\\[[\s\S]*?\\\])/g);
  return <div className="huifu-zhengwen">{pieces.map((part, index) => {
    if (part.startsWith("```") && part.endsWith("```")) {
      const body = part.slice(3, -3).replace(/^[\w+#.-]*\n/, "");
      return <pre key={index}><code>{body}</code></pre>;
    }
    if ((part.startsWith("$$") && part.endsWith("$$")) || (part.startsWith("\\[") && part.endsWith("\\]")))
      return <MathText key={index} value={part.slice(2, -2)} display />;
    return <Paragraphs key={index} text={part} />;
  })}</div>;
}
