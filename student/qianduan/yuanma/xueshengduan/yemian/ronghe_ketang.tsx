import { prefersReducedMotion } from "@/gongxiang/jichu/dongxiao";
import { Button } from "@/gongxiang/jichu/anniu";
import { Badge } from "@/gongxiang/jichu/biaoqian";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/gongxiang/jichu/duihuakuang";
import { ErrorView, Loading } from "@/gongxiang/jichu/fankui";
import { cn } from "@/gongxiang/jichu/yangshi";
import { StatusCheck } from "@/gongxiang/jichu/zhuangtai";
import { readHash } from "@/gongxiang/jiekou/dizhi";
import { sceneName } from "@/gongxiang/kecheng/changjing";
import { CourseArt } from "@/gongxiang/kecheng/fengmian";
import { ContentRenderer } from "@/gongxiang/kecheng/neirong_kuai";
import type { Lesson } from "@/gongxiang/kecheng/xieyi";
import { useLesson } from "@/xueshengduan/shuju/kecheng";
import { useResumeSave } from "@/xueshengduan/shuju/weizhi";
import { useAutoReading } from "@/xueshengduan/shuju/yuedu";
import { useClassroom } from "@/xueshengduan/xuexi/ketang";
import { useNarration } from "@/xueshengduan/xuexi/langdu";
import { useSession } from "@/yingyong/huihua";
import { CourseActivities, ActivityUnavailable } from "../zujian/kecheng_huodong";
import { availableActivities, readingPercent } from "../xuexi/liucheng";
import { useAiWidth } from "@/ai_zhujiao/kuandu";
import "katex/dist/katex.min.css";
import {
  ArrowLeft,
  ArrowRight,
  Check,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  Headphones,
  Pause,
  Play,
  Volume2,
} from "lucide-react";
import { lazy, Suspense, useEffect, useRef, useState, type CSSProperties } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
const Experiment = lazy(() => import("@/xueshengduan/zujian/ketang_shiyan"));
const Tutor = lazy(() => import("@/ai_zhujiao/ketang"));
const PublishedClassroom = lazy(() => import("./published_ketang"));
export default function Classroom({
  experiment = false,
}: {
  experiment?: boolean;
}) {
  const context = useLesson();
  if (context.content.isPending) return <Loading />;
  if (context.content.error)
    return (
      <ErrorView
        error={context.content.error}
        retry={() => void context.content.refetch()}
      />
    );
  if (!experiment && context.content.data.interactive)
    return <Suspense fallback={<Loading />}><PublishedClassroom
      key={JSON.stringify([...context.key, context.content.data.version])}
      lesson={context.content.data} context={context} /></Suspense>;
  if (experiment && !context.content.data.course.capabilities?.experiment)
    return <ActivityUnavailable title="配套实验" back={context.link("ketang")} />;
  return (
    <ClassroomContent
      key={JSON.stringify([...context.key, context.content.data.version])}
      lesson={context.content.data}
      expanded={experiment}
      context={context}
    />
  );
}
function ClassroomContent({
  lesson,
  expanded,
  context,
}: {
  lesson: Lesson;
  expanded: boolean;
  context: ReturnType<typeof useLesson>;
}) {
  const { environment } = useSession();
  const location = useLocation();
  const navigate = useNavigate();
  const { path, link, progress, scene, key } = context;
  const lessonKey = JSON.stringify([...key, lesson.version]);
  const state = useClassroom();
  const tutorWidth = useAiWidth();
  const narration = useNarration(lesson, environment);
  const [videoError, setVideoError] = useState(false);
  const [readingCollapsed, setReadingCollapsed] = useState(false);
  const initialized = useRef(false),
    manualScroll = useRef(false),
    lastHash = useRef(""),
    videoTrigger = useRef<HTMLElement | null>(null);
  const resumeSave = useResumeSave(path("/progress"), lesson.version, state.current,
    initialized.current && state.lessonKey === lessonKey && progress.isSuccess);
  const reading = useAutoReading(lesson, context, expanded);
  const currentSection =
    lesson.sections.find((s) => s.blocks.some((b) => b.id === state.current)) ||
    lesson.sections[0];
  const videoBlock = lesson.sections
    .flatMap((s) => s.blocks)
    .find((b) => b.type === "video" && b.url === state.video);
  function jump(id: string) {
    manualScroll.current = false;
    const block =
      lesson.sections.flatMap((s) => s.blocks).find((b) => b.id === id) ||
      lesson.sections.find((s) => s.id === id)?.blocks[0];
    if (!block) return;
    useClassroom.getState().select(block.id);
    if (expanded) {
      navigate(link("ketang", "#" + block.id));
      return;
    }
    const element = document.getElementById(block.id);
    const target = lesson.sections.some((s) => s.blocks[0]?.id === block.id)
      ? element?.closest(".zhishi-jie")
      : element;
    target?.scrollIntoView({
      behavior: prefersReducedMotion() ? "instant" : "smooth",
      block: "start",
    });
  }
  useEffect(() => {
    if (progress.isPending || initialized.current) return;
    const hash = readHash(location.hash);
    const candidate =
      hash || resumeSave.restoredResume || progress.data?.resume || lesson.sections[0].blocks[0].id;
    const chosen = lesson.sections
      .flatMap((s) => s.blocks)
      .some((b) => b.id === candidate)
      ? candidate
      : lesson.sections[0].blocks[0].id;
    const frame = requestAnimationFrame(() => {
      if (initialized.current) return;
      useClassroom.getState().setLesson(lessonKey, chosen);
      useClassroom.getState().select(chosen);
      initialized.current = true;
      lastHash.current = hash;
      if (!expanded) {
        const element = document.getElementById(chosen);
        const target = lesson.sections.some((s) => s.blocks[0]?.id === chosen)
          ? element?.closest(".zhishi-jie")
          : element;
        target?.scrollIntoView({ block: "start" });
      }
    });
    return () => cancelAnimationFrame(frame);
  }, [
    progress.isPending,
    progress.data?.resume,
    location.hash,
    expanded,
    lessonKey,
  ]);
  useEffect(() => {
    const hash = readHash(location.hash);
    if (initialized.current && hash && hash !== lastHash.current) {
      lastHash.current = hash;
      jump(hash);
    }
  }, [location.hash]);
  useEffect(() => {
    if (expanded) return;
    let timer: ReturnType<typeof setTimeout>;
    const markManual = (event: Event) => {
      if (
        (event.target as HTMLElement)?.closest?.(
          ".ketang-mulu,.zhujiao-mianban,[role=dialog]",
        )
      )
        return;
      manualScroll.current = true;
    };
    const scroll = () => {
      if (useClassroom.getState().playing || !manualScroll.current) return;
      clearTimeout(timer);
      timer = setTimeout(() => {
        if (useClassroom.getState().playing || useClassroom.getState().video)
          return;
        const candidates = narration.blocks
          .map((b) => ({
            id: b.id,
            top:
              document.getElementById(b.id)?.getBoundingClientRect().top ??
              -9999,
          }))
          .filter((b) => b.top > 110 && b.top < window.innerHeight - 130);
        if (candidates.length) {
          const selected = candidates.sort(
            (a, b) => Math.abs(a.top - 200) - Math.abs(b.top - 200),
          )[0];
          useClassroom.getState().next(selected.id);
        }
        manualScroll.current = false;
      }, 180);
    };
    window.addEventListener("scroll", scroll, { passive: true });
    window.addEventListener("wheel", markManual, { passive: true });
    window.addEventListener("touchmove", markManual, { passive: true });
    return () => {
      clearTimeout(timer);
      window.removeEventListener("scroll", scroll);
      window.removeEventListener("wheel", markManual);
      window.removeEventListener("touchmove", markManual);
    };
  }, [expanded, narration.blocks]);
  useEffect(
    () => () => {
      useClassroom.getState().leave();
    },
    [],
  );
  return (
    <div
      className={cn(
        "ketang-buju",
        "aiz-classroom",
        state.assistant && "zhujiao-zhankai",
        expanded && "shiyan-ketang",
      )}
      style={{ "--tutor-width": `${tutorWidth.value}px` } as CSSProperties}
    >
      <aside className="ketang-mulu">
        <Link
          to={
            "/kecheng/" +
            lesson.course.id +
            "?scene=" +
            encodeURIComponent(scene)
          }
          className="fanhu-lianjie"
        >
          <ArrowLeft size={15} />
          课程概览
        </Link>
        <Link className="fanhu-lianjie" to={link("tupu") + "&anchor=" + encodeURIComponent(state.current || "")}>本节知识图谱</Link>
        <div className="mulu-fengmian">
          <CourseArt kind={lesson.course.cover} />
          <h2>{lesson.course.subject}</h2>
          <span>{lesson.course.title}</span>
        </div>
        <div className="mulu-jindu">
          <span>课件阅读进度</span>
          <b>
            {readingPercent(progress.data)}
            %
          </b>
        </div>
        <div className="jindutiao">
          <i
            style={{
              width: readingPercent(progress.data) + "%",
            }}
          />
        </div>
        {progress.error ? <ErrorView error={progress.error} retry={() => void progress.refetch()} /> : <div className="fuzhu">
          <span role="status">{reading.saving || Object.keys(reading.pending).length ? reading.status : resumeSave.status}</span>
          {resumeSave.error && <><p role="alert">{resumeSave.error}</p><Button size="sm" variant="outline" onClick={() => void resumeSave.retry()}>重试保存</Button></>}
        </div>}
        {reading.error && <p className="biaodan-cuowu" role="alert">{reading.error}</p>}
        <p className="fuzhu yuedu-shuoming">记录读过的内容，不代表已经掌握。</p>
        <div className="mulu-xiaobiao">
          课程目录<span>{lesson.sections.length} 个模块</span>
        </div>
        <nav aria-label="章节目录">
          {lesson.sections.map((s) => (
            <button
              key={s.id}
              className={cn(
                "mulu-xiang",
                !expanded && currentSection.id === s.id && "active",
              )}
              onClick={() => jump(s.blocks[0].id)}
            >
              <StatusCheck
                done={progress.data?.completed.includes(s.id) || false}
              />
              <span>
                <small>{s.number}</small>
                {s.title}
              </span>
            </button>
          ))}
          {!!availableActivities(lesson.course).length && <div className="mulu-fenge" />}
          <CourseActivities course={lesson.course} link={link} compact active={expanded ? "shiyan" : undefined} />
        </nav>
        <div className="mulu-laoshi">
          <span className="touxiang">{lesson.course.teacher.slice(0, 1)}</span>
          <span>
            {lesson.course.teacher}
            <small>
              {sceneName(scene, lesson.course.sceneLabels)} · {lesson.version}
            </small>
          </span>
        </div>
      </aside>
      <div className="ketang-zhu">
        {!lesson.interactive && <p className="legacy-course-notice" role="note">这份课件需要教师更新发布，才能展示完整公式、习题与互动内容。</p>}
        <div className="ketang-mianbao">
          <span>{lesson.course.subject}</span>
          <ChevronRight size={13} />
          <span>{expanded ? "配套实验" : lesson.course.title}</span>
          <Badge variant="outline">
            {scene === "gongkai" ? "公开课" : "班级课"}
          </Badge>
        </div>
        {expanded ? (
          <>
            <div className="shiyan-yemei">
              <h1>{lesson.experiment.title}</h1>
              <p>先猜一猜，再动手。让每一次参数变化，都有自己的解释。</p>
              <Link
                to={link(
                  "ketang",
                  "#" +
                    (lesson.sections.find((s) =>
                      s.blocks.some((b) => b.type === "experiment"),
                    )?.blocks[0].id || lesson.sections[0].blocks[0].id),
                )}
                className="wenzi-lianjie"
              >
                <ArrowLeft size={14} />
                回到对应教材
              </Link>
            </div>
            <Suspense fallback={<Loading />}>
              <Experiment lesson={lesson} expanded />
            </Suspense>
          </>
        ) : (
          <>
            {lesson.sections.map((s, i) => (
              <section
                key={s.id}
                className="zhishi-jie"
                aria-labelledby={"section-" + s.id}
              >
                <div className="zhishi-yemei">
                  <span className="zhishi-bianhao">
                    知识模块 {String(i + 1).padStart(2, "0")}
                  </span>
                  <span className="zhishi-shichang">{s.minutes} 分钟</span>
                  <h1 id={"section-" + s.id}>{s.summary}</h1>
                  <h2>
                    {s.number} {s.title}
                  </h2>
                </div>
                {s.blocks.map((b) => (
                  <div
                    id={b.id}
                    key={b.id}
                    className={cn(
                      "jiaocai-kuai",
                      "kuai-" + b.type,
                      state.current === b.id &&
                        state.playing &&
                        "zhengzai-langdu",
                    )}
                    onClick={() => {
                      if (
                        b.type === "text" ||
                        b.type === "formula" ||
                        b.type === "callout"
                      )
                        state.select(b.id);
                    }}
                  >
                    <ContentRenderer
                      block={b}
                      experiment={
                        b.type === "experiment" ? lesson.course.capabilities?.experiment ? (
                          <Suspense fallback={<Loading />}>
                            <Experiment lesson={lesson} />
                          </Suspense>
                        ) : <div className="shiyan-daikai"><p>{b.text}</p><small>互动实验暂未开放，可以先阅读本段说明。</small></div> : undefined
                      }
                      onVideo={(block, trigger) => {
                        videoTrigger.current = trigger;
                        setVideoError(false);
                        state.showVideo(block.url || null);
                      }}
                    />
                  </div>
                ))}
                <div className="jiexiaojie">
                  <span>{lesson.source.title} · 教师已发布</span>
                  <span className="yuedu-wancheng" role="status" aria-label={s.title + "阅读进度"}>
                    {progress.data?.completed.includes(s.id) ? <><Check size={15} />本节已自动记录</>
                      : reading.pending[s.id] ? "已阅读，等待同步"
                      : "已阅读 " + s.blocks.filter((block) => reading.seen.includes(block.id)).length + " / " + s.blocks.length + " 段 · 自动记录"}
                  </span>
                </div>
              </section>
            ))}
            <div className="ketang-jieshu">
              <h2>{lesson.course.capabilities?.assessment ? "把理解，变成自己的答案" : "这一章，哪些地方还想再想一想？"}</h2>
              <p>{lesson.course.capabilities?.assessment ? "完成本章练习，检查自己的理解。" : "可以向助教复述你的理解，或回到目录重读关键段落。"}</p>
              <Button asChild size="lg">
                <Link to={lesson.course.capabilities?.assessment ? link("ceshi") : "/wode"}>
                  {lesson.course.capabilities?.assessment ? "进入章末测试" : "返回我的课程"}
                  <ArrowRight data-icon="inline-end" />
                </Link>
              </Button>
            </div>
          </>
        )}
      </div>
      <Suspense fallback={null}>
        <Tutor
          lesson={lesson}
          onCitation={jump}
        />
      </Suspense>
      {readingCollapsed ? (
        <button
          type="button"
          className={cn("langdu-fubiao", state.playing && "is-playing")}
          onClick={() => setReadingCollapsed(false)}
          aria-label="展开教材朗读浮窗"
          title={state.playing ? "正在朗读，点击展开朗读条" : "展开教材朗读条"}
        >
          <Headphones size={20} />
          {state.playing && <span className="langdu-fubiao-bo" aria-hidden="true" />}
        </button>
      ) : (
        <div className={cn("langdu-tiao", state.assistant && "cebian-dakai")}>
          <Button
            variant={state.playing ? "secondary" : "default"}
            size="icon"
            disabled={state.blockers.length > 0 || !narration.blocks.length}
            onClick={() =>
              state.playing ? state.pause("已暂停朗读") : state.resume()
            }
            aria-label={state.playing ? "暂停教材朗读" : "开始教材朗读"}
          >
            {state.playing ? <Pause /> : <Play />}
          </Button>
          <div className="langdu-zhuangtai">
            <strong>
              <Headphones size={14} />
              {state.playing ? "正在朗读：" : "教材朗读 · "}
              {currentSection.title}
            </strong>
            <small>
              {state.playing ? "跟随已发布文字讲解" : state.pausedReason}
            </small>
          </div>
          <div className="langdu-duanluo">
            <Button
              variant="ghost"
              size="icon-sm"
              aria-label="上一段"
              disabled={narration.index === 0}
              onClick={() => jump(narration.blocks[narration.index - 1].id)}
            >
              <ChevronLeft />
            </Button>
            <span>
              段落 {narration.index + 1} / {narration.blocks.length}
            </span>
            <Button
              variant="ghost"
              size="icon-sm"
              aria-label="下一段"
              disabled={narration.index === narration.blocks.length - 1}
              onClick={() => jump(narration.blocks[narration.index + 1].id)}
            >
              <ChevronRight />
            </Button>
          </div>
          <label className="yusu">
            <Volume2 size={16} />
            <select
              aria-label="朗读语速"
              value={state.rate}
              onChange={(e) => state.setRate(+e.target.value)}
            >
              {[0.75, 1, 1.25, 1.5].map((r) => (
                <option key={r} value={r}>
                  {r}×
                </option>
              ))}
            </select>
          </label>
          <Button
            variant="ghost"
            size="sm"
            className="langdu-shouqi"
            onClick={() => setReadingCollapsed(true)}
            aria-label="收起朗读浮窗"
            title="收起为圆形浮标"
          >
            <ChevronDown size={15} />
            <span>收起</span>
          </Button>
        </div>
      )}
      <Dialog
        open={!!state.video}
        onOpenChange={(open) => {
          if (!open) state.showVideo(null);
        }}
      >
        <DialogContent
          className="shipin-fuchuang"
          onCloseAutoFocus={(e) => {
            e.preventDefault();
            videoTrigger.current?.focus();
          }}
        >
          <DialogHeader>
            <DialogTitle>{videoBlock?.title || "知识点视频"}</DialogTitle>
            <DialogDescription>
              本章知识点视频 · 教材朗读已暂停，关闭后可手动继续。
            </DialogDescription>
          </DialogHeader>
          {state.video && (
            <video
              src={state.video}
              controls
              autoPlay
              playsInline
              preload="metadata"
              aria-label={videoBlock?.title || "知识点视频"}
              onEnded={() => { if (videoBlock) reading.markRead(videoBlock.id); }}
              onError={() => setVideoError(true)}
            />
          )}{" "}
          {videoError ? (
            <p role="alert" className="biaodan-cuowu">
              视频暂时无法播放。请关闭后重试，其他教材内容仍可学习。
            </p>
          ) : (
            <div className="hang fenli">
              <span className="fuzhu">
                预制视频 · {lesson.course.teacher} 发布
              </span>
              <Button variant="outline" onClick={() => state.showVideo(null)}>
                回到教材
              </Button>
            </div>
          )}
        </DialogContent>
      </Dialog>
    </div>
  );
}
