import { Button } from "@/gongxiang/jichu/anniu";
import { Badge } from "@/gongxiang/jichu/biaoqian";
import { ErrorView, Loading } from "@/gongxiang/jichu/fankui";
import { ToggleGroup, ToggleGroupItem } from "@/gongxiang/jichu/qiehuanzu";
import { dateText } from "@/gongxiang/jichu/shijian";
import { api } from "@/gongxiang/jiekou/qingqiu";
import { useLesson } from "@/xueshengduan/shuju/kecheng";
import type { Result } from "@/xueshengduan/shuju/leixing";
import { useQuery } from "@tanstack/react-query";
import {
  ArrowLeft,
  ArrowRight,
  Check,
  ChevronDown,
  LockKeyhole,
  X,
} from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { ActivityUnavailable } from "../zujian/kecheng_huodong";
export default function Analysis() {
  const c = useLesson();
  const [filter, setFilter] = useState("all");
  const q = useQuery({
    queryKey: ["result", ...c.key, c.content.data?.version],
    queryFn: ({ signal }) => api<Result>(c.path("/result"), { signal }),
    enabled: c.content.data?.course.capabilities?.assessment === true,
    retry: false,
  });
  if (c.content.error || q.error)
    return (
      <div className="ye-rongqi">
        <Link to={c.link("ceshi")} className="fanhu-lianjie">
          <ArrowLeft size={16} />
          回到本章作答
        </Link>
        <ErrorView
          error={c.content.error || q.error}
          retry={() => { if (c.content.error) void c.content.refetch(); else void q.refetch(); }}
        />
      </div>
    );
  if (c.content.data && !c.content.data.course.capabilities?.assessment)
    return <ActivityUnavailable title="测试解析" back={c.link("ketang")} />;
  if (c.content.isPending || q.isPending) return <Loading />;
  const r = q.data;
  const rows = r.questions.filter((x) => filter === "all" || !x.isCorrect);
  return (
    <div className="ye-rongqi jiexi-ye">
      <Link to={c.link("ketang")} className="fanhu-lianjie">
        <ArrowLeft size={16} />
        回到本章课堂
      </Link>
      <div className="ceshi-yemei">
        <div>
          <div className="meibiao">
            {c.content.data.course.subject} · {c.content.data.course.title}
          </div>
          <h1>一次回看，让理解更清晰</h1>
          <p>提交于 {dateText(r.submittedAt)} · 本次答卷已锁定</p>
        </div>
        <Badge variant="outline">
          <LockKeyhole size={13} />
          已完成整章提交
        </Badge>
      </div>
      <section className="chengji-gaikuang">
        <div className="zhengquelv">
          <strong>
            {r.accuracy}
            <small>%</small>
          </strong>
          <span>客观题正确率</span>
        </div>
        <div>
          <h2>从答案回到知识，再往前一步</h2>
          <p>
            选择题答对 {r.correct} / {r.total} 题。思考题已提交，不作自动评分。
          </p>
          <span>
            完成情况与正确率分开记录；结果用于回顾，不代表完整掌握程度。
          </span>
        </div>
        <Button variant="outline" asChild>
          <Link to={c.link("ketang")}>
            回到教材复习
            <ArrowRight data-icon="inline-end" />
          </Link>
        </Button>
      </section>
      <div className="qukuai-tou">
        <h2>选择题解析</h2>
        <ToggleGroup
          type="single"
          value={filter}
          onValueChange={(v) => v && setFilter(v)}
          aria-label="解析筛选"
        >
          <ToggleGroupItem value="all">全部 {r.total}</ToggleGroupItem>
          <ToggleGroupItem value="wrong">
            只看错题 {r.total - r.correct}
          </ToggleGroupItem>
        </ToggleGroup>
      </div>
      <div className="jiexi-liebiao">
        {rows.length ? (
          rows.map((q) => (
            <details
              className={"jiexi-ti " + (q.isCorrect ? "zhengque" : "cuoti")}
              key={q.id}
            >
              <summary>
                <span className="jiexi-zhuangtai">
                  {q.isCorrect ? <Check size={17} /> : <X size={17} />}
                </span>
                <span className="ti-xuhao">
                  {q.id.slice(1).padStart(2, "0")}
                </span>
                <strong>{q.text}</strong>
                <Badge variant="outline">
                  {q.isCorrect ? "答对" : "待复习"}
                </Badge>
                <ChevronDown size={16} />
              </summary>
              <div className="jiexi-nei">
                <div className="jiexi-xuanxiang">
                  {q.options.map((o) => (
                    <p
                      key={o.id}
                      className={
                        q.correct.includes(o.id) ? "zhengque-xuanxiang" : ""
                      }
                    >
                      <b>{o.id}</b>
                      {o.text}
                      {q.correct.includes(o.id) && <Check size={14} />}
                    </p>
                  ))}
                </div>
                <div className="jiexi-daan">
                  <span>
                    我的答案{" "}
                    <strong>{q.selected.join("、") || "未作答"}</strong>
                  </span>
                  <span>
                    参考答案 <strong>{q.correct.join("、")}</strong>
                  </span>
                </div>
                <div className="daan-jieshi">
                  <strong>解析</strong>
                  <p>{q.explanation}</p>
                  <Link
                    to={c.link("ketang", "#" + q.point + "-wen")}
                    className="wenzi-lianjie"
                  >
                    回到关联知识点
                    <ArrowRight size={14} />
                  </Link>
                </div>
              </div>
            </details>
          ))
        ) : (
          <p className="fuzhu">
            这次客观题全部答对，可以继续整理思考题中的理解。
          </p>
        )}
      </div>
      <section className="sikao-jiexi">
        <div className="qukuai-tou">
          <h2>思考题 · 参考思路</h2>
          <Badge variant="secondary">已提交 · 不评分</Badge>
        </div>
        {r.thinking.map((t, i) => (
          <article key={t.id}>
            <h3>
              <span>0{i + 1}</span>
              {t.text}
            </h3>
            <div>
              <h4>我的思考</h4>
              <p className="baoliu-huanhang">{t.response}</p>
            </div>
            <div className="cankao-silu">
              <h4>参考思路</h4>
              <p>{t.reference}</p>
            </div>
            <Link
              className="wenzi-lianjie"
              to={c.link("ketang", "#" + t.point + "-wen")}
            >
              回到教材继续思考
              <ArrowRight size={14} />
            </Link>
          </article>
        ))}
      </section>
    </div>
  );
}
