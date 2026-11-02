import { cn } from "@/gongxiang/jichu/yangshi";
import type { Progress } from "@/xueshengduan/shuju/leixing";
import { ChevronDown } from "lucide-react";
import { useState } from "react";
import { progressPercent } from "../xuexi/liucheng";
export function ProgressView({
  value,
  compact = false,
}: {
  value: Progress;
  compact?: boolean;
}) {
  const [expanded, setExpanded] = useState(false);
  const percent = progressPercent(value);
  const readingOnly = value.labTotal === 0 && value.assessmentTotal === 0;
  return (
    <div className={cn("jindu", compact && "jindu-small")}>
      <button
        className="jindu-tou"
        onClick={() => setExpanded(!expanded)}
        aria-expanded={expanded}
      >
        <span>
          {readingOnly ? "课件阅读进度" : "学习总进度"} <strong>{percent}%</strong>
        </span>
        <span>
          {value.done}/{value.total} 项{" "}
          <ChevronDown className={expanded ? "xuanzhuan" : ""} />
        </span>
      </button>
      <div
        className="jindutiao"
        role="progressbar"
        aria-label={readingOnly ? "课件阅读进度" : "学习总进度"}
        aria-valuenow={percent}
        aria-valuemin={0}
        aria-valuemax={100}
      >
        <i style={{ width: percent + "%" }} />
      </div>
      {expanded && (
        <div className="jindu-xiangqing">
          <span>
            课件阅读{" "}
            <b>
              {value.completed.length}/{value.contentTotal}
            </b>
          </span>
          {value.assessmentTotal !== 0 && <span>
            测试提交 <b>{value.submitted ? "已提交" : "未提交"}</b>
          </span>}
          {value.labTotal > 0 && <span>
            实验完成{" "}
            <b>
              {value.labDone}/{value.labTotal}
            </b>
          </span>}
          <small>仅统计已开放的学习任务，阅读完成不代表已经掌握。</small>
        </div>
      )}
    </div>
  );
}
