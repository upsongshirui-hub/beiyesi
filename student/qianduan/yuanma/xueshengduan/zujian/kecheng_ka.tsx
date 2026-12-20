import { formatMinuteTime } from "@/gongxiang/jichu/shijian";
import { Badge } from "@/gongxiang/jichu/biaoqian";
import { scope } from "@/gongxiang/jiekou/qingqiu";
import { firstScene, sceneName } from "@/gongxiang/kecheng/changjing";
import { CourseArt } from "@/gongxiang/kecheng/fengmian";
import type { Course, Scene } from "@/gongxiang/kecheng/xieyi";
import type { Progress } from "@/xueshengduan/shuju/leixing";
import { ProgressView } from "@/xueshengduan/zujian/jindu";
import { ArrowRight, Clock3 } from "lucide-react";
import { Link, useLocation } from "react-router-dom";
import { learningState } from "../xuexi/liucheng";
export function CourseCard({
  course,
  progress,
  scene,
}: {
  course: Course;
  progress?: Progress;
  scene?: Scene;
}) {
  const location = useLocation();
  const state = { catalog: location.pathname + location.search };
  const s = scene || firstScene(course.scenes);
  const started = learningState(progress) !== "notstarted";
  const overview = "/kecheng/" + encodeURIComponent(course.id) + scope(s);
  const destination = started ? "/kecheng/" + encodeURIComponent(course.id) + "/ketang" + scope(s) : overview;
  const publishedText = formatMinuteTime(course.publishedAt);
  return (
    <article className="kecheng-ka">
      <Link
        to={overview} state={state}
        className="kecheng-fengmian"
        aria-label={"查看" + course.subject + " · " + course.title}
      >
        <CourseArt kind={course.cover} />
        <Badge variant="secondary">{course.category}</Badge>
      </Link>
      <div className="kecheng-ka-nei">
        <div className="hang fenli">
          <span className="fuzhu">{course.teacher}</span>
          <span className="fuzhu">
            <Clock3 size={13} />
            {course.duration} 分钟
          </span>
        </div>
        <Link to={overview} state={state}>
          <h3>{course.subject}</h3>
          <p>{course.title}</p>
        </Link>
        {progress ? (
          <ProgressView value={progress} compact />
        ) : (
          <p className="kecheng-miaoshu">{course.subtitle}</p>
        )}
        {publishedText && (
          <div className="kecheng-fabu-shijian">
            发布于 {publishedText}
          </div>
        )}
        <div className="hang fenli kecheng-ka-di">
          <span className="fuzhu">{sceneName(s, course.sceneLabels)}</span>
          <Link
            className="wenzi-lianjie"
            to={destination} state={state}
          >
            {learningState(progress) === "completed" ? "回顾课件" : started ? "继续学习" : "查看课程"}
            <ArrowRight size={15} />
          </Link>
        </div>
      </div>
    </article>
  );
}
