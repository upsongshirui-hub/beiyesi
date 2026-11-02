import { Button } from "@/gongxiang/jichu/anniu";
import { Badge } from "@/gongxiang/jichu/biaoqian";
import { EmptyView, ErrorView, Loading } from "@/gongxiang/jichu/fankui";
import { dateText } from "@/gongxiang/jichu/shijian";
import { PageHeading } from "@/gongxiang/jichu/yemei";
import { scope } from "@/gongxiang/jiekou/qingqiu";
import { sceneName } from "@/gongxiang/kecheng/changjing";
import { useDashboard } from "@/xueshengduan/shuju/shouye";
import { ProgressView } from "@/xueshengduan/zujian/jindu";
import {
  ArrowRight,
  BookOpen,
  FileCheck2,
  FlaskConical,
  History,
} from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { learningState } from "../xuexi/liucheng";
export default function Records() {
  const [course, setCourse] = useState("all"),
    [scene, setScene] = useState("all");
  const dash = useDashboard();
  if (dash.isPending) return <Loading />;
  if (dash.error)
    return (
      <ErrorView
        error={dash.error}
        retry={() => void dash.refetch()}
      />
    );
  const rows = dash.data.recent.filter(
    (r) =>
      (course === "all" || r.courseId === course) &&
      (scene === "all" || r.scene === scene),
  );
  const entries = dash.data.courses
    .flatMap((c) =>
      c.scenes.map((s) => ({ c, s, p: dash.data.progress[c.id + "|" + s] })),
    )
    .filter(
      ({ c, s, p }) =>
        p &&
        (learningState(p) !== "notstarted" ||
          rows.some((r) => r.courseId === c.id && r.scene === s)) &&
        (course === "all" || course === c.id) &&
        (scene === "all" || scene === s),
    );
  const scopes = [...new Set(dash.data.courses.flatMap((c) => c.scenes))];
  const readingCompleted = entries.filter((entry) => entry.p.contentTotal > 0 && entry.p.completed.length >= entry.p.contentTotal).length;
  const assessmentAvailable = dash.data.courses.some((entry) => entry.capabilities?.assessment);
  const statistics: [string, number, string][] = [
    ["有学习记录的课程", entries.length, "按课程与场景区分"],
    ["已读完课件", readingCompleted, "阅读完成不代表已经掌握"],
  ];
  if (assessmentAvailable) statistics.push(["已提交测试", entries.filter((entry) => entry.p.submitted).length, "仅统计已开放的测试"]);
  return (
    <div className="geren-neirong">
      <PageHeading
        level={2}
        title="学习记录"
        description="查看阅读进度，回到上次学习的位置。"
        action={
          <Badge variant="outline">
            <History size={13} />
            个人学习记录
          </Badge>
        }
      />
      <div className="jilu-shaixuan">
        <label>
          课程
          <select
            aria-label="按课程筛选记录"
            value={course}
            onChange={(e) => setCourse(e.target.value)}
          >
            <option value="all">全部课程</option>
            {dash.data.courses.map((c) => (
              <option key={c.id} value={c.id}>
                {c.subject} · {c.title}
              </option>
            ))}
          </select>
        </label>
        <label>
          学习场景
          <select
            aria-label="按场景筛选记录"
            value={scene}
            onChange={(e) => setScene(e.target.value)}
          >
            <option value="all">全部场景</option>
            {scopes.map((s) => (
              <option key={s} value={s}>
                {sceneName(
                  s,
                  Object.assign(
                    {},
                    ...dash.data.courses.map((c) => c.sceneLabels),
                  ),
                )}
              </option>
            ))}
          </select>
        </label>
        <span>班级和公开课分别记录</span>
      </div>
      <div className="jilu-shuzi">
        {statistics.map(([t, v, d]) => (
          <div key={String(t)}>
            <span>{t}</span>
            <b>{String(v)}</b>
            <small>{d}</small>
          </div>
        ))}
      </div>
      <div className="qukuai-tou">
        <h2>课程进度</h2>
        <span className="fuzhu">按课程与学习场景记录</span>
      </div>
      <div className="jilu-kecheng">
        {entries.length ? (
          entries.map(({ c, s, p }) => (
            <article key={c.id + s}>
              <div>
                <Badge variant="outline">
                  {sceneName(
                    s,
                    Object.assign(
                      {},
                      ...dash.data.courses.map((c) => c.sceneLabels),
                    ),
                  )}
                </Badge>
                <h3>{c.subject}</h3>
                <p>
                  {c.title} · {c.revision}
                </p>
              </div>
              <ProgressView value={p} />
              {c.capabilities?.assessment && <div className="jilu-zhengquelv">
                <span>客观题正确率</span>
                <b>{p.accuracy === null ? "—" : p.accuracy + "%"}</b>
                <small>
                  {p.accuracy === null ? "最终提交后展示" : "思考题不评分"}
                </small>
              </div>}
              <div className="jilu-caozuo">
                <Button asChild variant="outline" size="sm">
                  <Link to={"/kecheng/" + encodeURIComponent(c.id) + "/ketang" + scope(s)}>
                    {learningState(p) === "completed" ? "回顾课件" : "继续学习"}
                    <ArrowRight data-icon="inline-end" />
                  </Link>
                </Button>
                {c.capabilities?.assessment && p.submitted && (
                  <Link
                    className="wenzi-lianjie"
                    to={"/kecheng/" + encodeURIComponent(c.id) + "/jiexi" + scope(s)}
                  >
                    回看答卷
                  </Link>
                )}
              </div>
            </article>
          ))
        ) : (
          <EmptyView
            title="还没有学习记录"
            description="打开课件开始阅读，学习位置与阅读进度会自动记录。"
          />
        )}
      </div>
      <div className="qukuai-tou">
        <h2>最近学习足迹</h2>
        <span className="fuzhu">{rows.length} 条记录</span>
      </div>
      <div className="jilu-shijianxian">
        {rows.length ? (
          rows.map((r) => {
            const Icon =
              r.kind === "test"
                ? FileCheck2
                : r.kind === "experiment"
                  ? FlaskConical
                  : BookOpen;
            return (
              <Link
                key={r.id}
                className="jilu-hang"
                to={
                  "/kecheng/" +
                  r.courseId +
                  "/" +
                  (r.kind === "test"
                    ? "jiexi"
                    : r.kind === "experiment"
                      ? "shiyan"
                      : "ketang") +
                  scope(r.scene)
                }
              >
                <span className="jilu-tubiao">
                  <Icon size={19} />
                </span>
                <div>
                  <strong>{r.text}</strong>
                  <small>
                    {r.courseTitle} ·{" "}
                    {sceneName(
                      r.scene,
                      dash.data.courses.find((c) => c.id === r.courseId)
                        ?.sceneLabels,
                    )}
                  </small>
                </div>
                <time>{dateText(r.createdAt)}</time>
                <ArrowRight size={16} />
              </Link>
            );
          })
        ) : (
          <p className="fuzhu jilu-kong">当前筛选范围内暂无学习足迹。</p>
        )}
      </div>
    </div>
  );
}
