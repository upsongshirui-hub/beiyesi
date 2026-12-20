import { useDelivery } from "../shuju/tongbu";
import { formatMinuteTime } from "@/gongxiang/jichu/shijian";
import { Button } from "@/gongxiang/jichu/anniu";
import { Badge } from "@/gongxiang/jichu/biaoqian";
import { ErrorView, Loading } from "@/gongxiang/jichu/fankui";
import { StatusCheck } from "@/gongxiang/jichu/zhuangtai";
import { sceneName } from "@/gongxiang/kecheng/changjing";
import { CourseArt } from "@/gongxiang/kecheng/fengmian";
import { useLesson } from "@/xueshengduan/shuju/kecheng";
import { ProgressView } from "@/xueshengduan/zujian/jindu";
import { CourseActivities } from "../zujian/kecheng_huodong";
import { learningState } from "../xuexi/liucheng";
import {
  ArrowLeft,
  ArrowRight,
  Check,
  Clock3,
  Download,
  FileText,
  FlaskConical,
  Headphones,
  LockKeyhole,
  Play,
} from "lucide-react";
import { Link, useLocation } from "react-router-dom";
export default function Overview() {
  const origin = useLocation().state?.catalog;
  const { content, progress, path, link, scene, id } = useLesson();
  const delivery = useDelivery({course:id, scene, version:content.data?.version || ""});
  if (content.isPending) return <Loading />;
  if (content.error)
    return (
      <ErrorView error={content.error} retry={() => void content.refetch()} />
    );
  const { course, sections, version } = content.data;
  return (
    <div className="ye-rongqi">
      <Link className="fanhu-lianjie" to={typeof origin === "string" && /^\/(wode|guangchang)(\?|$)/.test(origin) ? origin : scene === "gongkai" ? "/guangchang" : "/wode"}>
        <ArrowLeft size={16} />
        返回课程列表
      </Link>
      <section className="gailan-yingxiong">
        <div>
          <div className="hang">
            <Badge variant="secondary">{course.category}</Badge>
            <Badge variant="outline">
              {sceneName(scene, course.sceneLabels)}
            </Badge>
          </div>
          <h1>{course.subject}</h1>
          <h2>{course.title}</h2>
          <p>{course.description}</p>
          <div className="hang gailan-yuanshu">
            <span className="touxiang">{course.teacher.slice(0, 1)}</span>
            <strong>{course.teacher}</strong>
            <span>·</span>
            <span>
              <Clock3 size={15} />
              {course.duration} 分钟
            </span>
            <span>·</span>
            <span title={version}>
              {formatMinuteTime(course.publishedAt)
                ? `发布于 ${formatMinuteTime(course.publishedAt)}`
                : "已发布"}
            </span>
          </div>
          {progress.error && <ErrorView error={progress.error} retry={() => void progress.refetch()} />}
          {delivery.count > 0 && <p role="status" className="gailan-resume">{delivery.status} · {delivery.count} 条待同步，页面显示已同步进度。{delivery.error}
            {!delivery.conflict && <Button size="sm" variant="ghost" onClick={delivery.retry}>重试保存</Button>}
          </p>}
          {progress.data?.resume && <p className="gailan-resume">上次读到 · {sections.find(s => s.blocks.some(b => b.id === progress.data?.resume))?.title || "本章"}</p>}
          <div className="gailan-actions">
          <Button asChild size="lg">
            <Link state={{ catalog: origin }} to={link("ketang")}>
              {learningState(progress.data) === "completed" ? "回顾课件" : learningState(progress.data) === "learning" ? "继续学习" : "开始这堂课"}
              <ArrowRight data-icon="inline-end" />
            </Link>
          </Button>
          <Button asChild variant="outline"><Link to={link("tupu")}>课程知识图谱</Link></Button>
          </div>
        </div>
        <CourseArt kind={course.cover} />
      </section>
      <div className="gailan-buju">
        <div>
          {!!course.goals.length && <section className="gailan-mubiao">
            <h2>学完这一章，你将能够</h2>
            {course.goals.map((g, i) => (
              <div key={g}>
                <span>{String(i + 1).padStart(2, "0")}</span>
                <p>{g}</p>
                <Check size={16} />
              </div>
            ))}
          </section>}
          <section>
            <div className="qukuai-tou">
              <h2>这一堂课的旅程</h2>
              <span className="fuzhu">{sections.length} 个知识模块</span>
            </div>
            <div className="gailan-mulu">
              {sections.map((s) => (
                <Link key={s.id} state={{ catalog: origin }} to={link("ketang", "#" + s.blocks[0].id)}>
                  <span className="mulu-xuhao">{s.number}</span>
                  <div>
                    <strong>{s.title}</strong>
                    {s.summary && s.summary !== s.title && <small>{s.summary}</small>}
                  </div>
                  <span className="fuzhu">{s.minutes} 分钟</span>
                  <StatusCheck
                    done={progress.data?.completed.includes(s.id) || false}
                  />
                </Link>
              ))}
              <CourseActivities course={course} link={link} />
            </div>
          </section>
        </div>
        <aside>
          <section className="bianlan-kuai">
            <h3>按你的节奏学习</h3>
            <p className="fuzhu">
              已发布教材、可视化互动与视频融合呈现，随时暂停，随时继续。
            </p>
            {progress.data && <ProgressView value={progress.data} />}
            <div className="gailan-nengli">
              <span>
                <FileText />
                连续教材
              </span>
              {course.capabilities?.experiment && <span>
                <FlaskConical />
                互动实验
              </span>}
              {sections.some((section) => section.blocks.some((block) => block.type === "video")) && <span>
                <Play />
                知识点视频
              </span>}
              <span>
                <Headphones />
                随文朗读
              </span>
            </div>
          </section>
          <section className="bianlan-kuai">
            <h3>本章资料</h3>
            <p className="fuzhu">由任课教师发布，与当前章节对应。</p>
            {course.download && course.capabilities?.download ? (
              <Button asChild variant="outline" className="kuan-anniu">
                <a href={"/api/v1" + path("/material")} download>
                  <Download data-icon="inline-start" />
                  下载本章讲义
                </a>
              </Button>
            ) : (
              <p className="fuzhu">
                <LockKeyhole size={15} />
                教师暂未授权下载
              </p>
            )}
          </section>
          <div className="bianlan-beizhu">
            本章的学习、作答和讨论记录归属「
            {sceneName(scene, course.sceneLabels)}」。
          </div>
        </aside>
      </div>
    </div>
  );
}
