import { formatMinuteTime } from "@/gongxiang/jichu/shijian";
import { Button } from "@/gongxiang/jichu/anniu";
import { ErrorView, Loading } from "@/gongxiang/jichu/fankui";
import { PageHeading } from "@/gongxiang/jichu/yemei";
import { scope } from "@/gongxiang/jiekou/qingqiu";
import { sceneName } from "@/gongxiang/kecheng/changjing";
import { CourseArt } from "@/gongxiang/kecheng/fengmian";
import { useDashboard } from "@/xueshengduan/shuju/shouye";
import { CourseCard } from "@/xueshengduan/zujian/kecheng_ka";
import { useSession } from "@/yingyong/huihua";
import { ArrowRight, BookOpen, CheckCheck, CirclePlay, Clock3, GraduationCap, History, Layers, LibraryBig, Plus, Settings2, Sun } from "lucide-react";
import { Link } from "react-router-dom";
import { CourseActivities } from "../zujian/kecheng_huodong";
import { ExploreCards } from "@/xueyuan/tansuo";
import { availableActivities, learningScene, learningState, nextLearning, personalCourses, readingPercent } from "../xuexi/liucheng";

export default function Home() {
  const { user } = useSession();
  const query = useDashboard();
  if (query.isPending) return <Loading />;
  if (query.error) return <ErrorView error={query.error} retry={() => void query.refetch()} />;
  const { courses, progress, classes } = query.data;
  const next = nextLearning(query.data);
  const selected = next?.course;
  const scene = next?.scene || "gongkai";
  const currentProgress = next?.progress;
  const state = learningState(currentProgress);
  const otherCourses = courses.filter((course) => course.id !== selected?.id);
  const ownCourses = personalCourses(query.data);
  const count = (value: string) => ownCourses.filter((course) =>
    learningState(progress[course.id + "|" + learningScene(course, progress)]) === value).length;
  const statistics = [
    { label: "我的课程", value: ownCourses.length, icon: LibraryBig, href: "/wode", tone: "all" },
    { label: "未开始", value: count("notstarted"), icon: BookOpen, href: "/wode?status=notstarted", tone: "new" },
    { label: "学习中", value: count("learning"), icon: CirclePlay, href: "/wode?status=learning", tone: "active" },
    { label: "已完成", value: count("completed"), icon: CheckCheck, href: "/wode?status=completed", tone: "done" },
  ];
  return <div className="ye-rongqi shouye">
    <PageHeading title={"你好，" + user?.name + "。"} description={selected ? "接着上一次的阅读，开始今天的学习。" : "从班级课件出发，开启你的学习。"}
      action={<div className="riqi"><Sun size={18} /><span>{new Intl.DateTimeFormat("zh-CN", {
        month: "long", day: "numeric", weekday: "long",
      }).format(new Date())}</span></div>} />
    <nav className="xuexi-zonglan" aria-label="课程状态概览">
      {statistics.map(({ label, value, icon: Icon, href, tone }) => <Link key={tone} to={href} className={"zonglan-xiang " + tone}>
        <span className="zonglan-tubiao"><Icon size={21} /></span>
        <span><span>{label}</span><strong>{value}<small>门</small></strong></span>
        <ArrowRight size={16} className="zonglan-jiantou" />
      </Link>)}
    </nav>
    <div className="shouye-buju">
      <div className="shouye-zhu">
        {selected ? <section className="jixu-ka">
          <div className="jixu-wen">
            <span className="jixu-biaoqian">{state === "completed" ? "课程回顾" : state === "learning" ? "最近学习" : "待开始课程"}</span>
            <p className="jixu-xueke">{selected.subject}</p><h2>{selected.title}</h2>
            <p>{sceneName(scene, selected.sceneLabels)} · {selected.teacher}</p>
            <div className="hang jixu-xinxi">
              <span><Clock3 size={14} />{selected.duration} 分钟课程</span>
              <span><BookOpen size={14} />{selected.points} 个知识模块</span>
              {formatMinuteTime(selected.publishedAt) && (
                <span>发布于 {formatMinuteTime(selected.publishedAt)}</span>
              )}
            </div>
            <Button asChild variant="secondary" size="lg">
              <Link to={"/kecheng/" + encodeURIComponent(selected.id) + "/ketang" + scope(scene)}>
                {state === "completed" ? "回顾课件" : state === "learning" ? "继续学习" : "开始学习"}
                <ArrowRight data-icon="inline-end" />
              </Link>
            </Button>
          </div>
          <CourseArt kind={selected.cover} />
          <div className="jixu-di">
            <span>{state === "learning" ? "自动恢复上次阅读位置" : "阅读时自动记录进度"}</span>
            <div className="jixu-jindu"><span>阅读进度</span><b>{readingPercent(currentProgress)}%</b>
              <div className="jindutiao"><i style={{ width: readingPercent(currentProgress) + "%" }} /></div>
            </div>
          </div>
        </section> : <section className="shouye-qibu">
          <div><span className="jixu-biaoqian">{classes.length ? "已连接班级" : "准备开始"}</span>
            <h2>{classes.length ? "已加入班级，等待老师发布课程" : "从加入班级开始"}</h2>
            <p>{classes.length ? "收到课件后，这里将显示课程和你的学习进度。" : "输入老师提供的班级码，接收课件，开始学习。"}</p>
            <Button asChild variant="secondary" size="lg"><Link to={classes.length ? "/geren/banji" : "/geren/banji?join=1"}>
              {classes.length ? "查看我的班级" : "加入班级"}<ArrowRight /></Link></Button>
          </div>
          <div className="qibu-tushu" aria-hidden="true"><BookOpen strokeWidth={1} /></div>
        </section>}
        <ExploreCards />
        {!!otherCourses.length && <section>
          <div className="qukuai-tou"><div><h2>课程速览</h2><span>查看已开放的课程</span></div>
            <Link to="/wode" className="wenzi-lianjie">我的课程<ArrowRight size={15} /></Link>
          </div>
          <div className="kecheng-wangge lianglie">{otherCourses.slice(0, 4).map((course) =>
            <CourseCard key={course.id} course={course} scene={learningScene(course, progress)}
              progress={progress[course.id + "|" + learningScene(course, progress)]} />)}</div>
        </section>}
        <section className="shouye-jilu-ka">
          <div className="qukuai-tou"><div><h2>学习记录</h2><span>最近学习足迹与完成情况</span></div>
            <Link to="/geren/jilu" className="wenzi-lianjie">查看全部<ArrowRight size={15} /></Link>
          </div>
          <div className="jilu-gaikuang">
            <Link to="/geren/jilu" className="jilu-kuai"><History size={20} /><span><strong>{query.data.recent.length}</strong><small>条学习足迹</small></span><ArrowRight size={15} /></Link>
            <Link to="/geren/jilu" className="jilu-kuai"><BookOpen size={20} /><span><strong>{courses.length}</strong><small>门在学课程</small></span><ArrowRight size={15} /></Link>
            <Link to="/geren/jilu" className="jilu-kuai"><CheckCheck size={20} /><span><strong>{Object.values(progress).filter((value) => learningState(value) === "completed").length}</strong><small>项已完成课件</small></span><ArrowRight size={15} /></Link>
          </div>
        </section>
      </div>
      <aside className="shouye-ce">
        <section className="shouye-fuxi"><Link to="/fuxi"><Layers size={22}/><span><strong>知识复习中心</strong><small>知识点 · 错题本 · 课外拓展</small></span><ArrowRight size={18}/></Link></section>
        {classes.length > 0 && <section className="shouye-banji">
          <div className="qukuai-tou"><h2>我的班级 <small>{classes.length}</small></h2>
            <Link to="/geren/banji?join=1" aria-label="加入班级" className="banji-tianjia"><Plus size={18} /></Link>
          </div>
          <ul>{classes.slice(0, 3).map((classroom) => {
            const received = courses.filter((course) => course.scenes.includes(`banji:${classroom.id}`)).length;
            return <li key={classroom.id}><Link to={received ? "/wode?class=" + encodeURIComponent("banji:" + classroom.id) : "/geren/banji"}>
              <span className="banji-tubiao"><GraduationCap size={22} /></span>
              <span><strong>{classroom.name}</strong><small>{classroom.teacher} · {received ? received + " 门课程" : "等待课件"}</small></span>
              <ArrowRight size={15} />
            </Link></li>;
          })}</ul>
          <Link to="/geren/banji" className="banji-guanli">查看班级<ArrowRight size={15} /></Link>
        </section>}
        {selected && availableActivities(selected).length > 0 && <section className="shouye-huodong">
          <h2>本课学习任务</h2>
          <div className="daiban">
            <CourseActivities course={selected} link={(page) =>
              "/kecheng/" + encodeURIComponent(selected.id) + "/" + page + scope(scene)} />
          </div>
        </section>}
        <Link to="/geren/jilu" className="shouye-jilu"><Clock3 size={21} /><span><strong>学习记录</strong><small>查看进度与最近阅读</small></span><ArrowRight size={17} /></Link>
        {!selected && <Link to="/geren?tab=shezhi" className="shouye-jilu shouye-shezhi"><Settings2 size={21} /><span><strong>学习设置</strong><small>选择智能助教形象与动效</small></span><ArrowRight size={17} /></Link>}
      </aside>
    </div>
  </div>;
}
