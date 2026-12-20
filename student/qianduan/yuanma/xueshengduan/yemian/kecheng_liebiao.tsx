import { Button } from "@/gongxiang/jichu/anniu";
import { EmptyView, ErrorView, Loading } from "@/gongxiang/jichu/fankui";
import { Input } from "@/gongxiang/jichu/shurukuang";
import { PageHeading } from "@/gongxiang/jichu/yemei";
import { learningScene, learningState as progressState, personalCourses } from "../xuexi/liucheng";
import { useDashboard } from "@/xueshengduan/shuju/shouye";
import { CourseCard } from "@/xueshengduan/zujian/kecheng_ka";
import { CourseFilters } from "@/xueshengduan/zujian/kecheng_shaixuan";
import type { Course, Scene } from "@/gongxiang/kecheng/xieyi";
import { Search, X, RefreshCw } from "lucide-react";
import { useDeferredValue } from "react";
import { Link, useSearchParams } from "react-router-dom";

export default function Catalog({ own = false }: { own?: boolean }) {
  const [params, setParams] = useSearchParams();
  const search = params.get("q") || "";
  const category = params.get("category") || "";
  const classroom = own ? params.get("class") || "" : "";
  const status = ["notstarted", "learning", "completed"].includes(params.get("status") || "") ? params.get("status")! : "all";
  const order = ["learning", "name"].includes(params.get("sort") || "") ? params.get("sort")! : "default";
  function change(name: string, value: string) {
    setParams((previous) => { const next = new URLSearchParams(previous); if (value) next.set(name, value); else next.delete(name); return next; }, { replace: true, preventScrollReset: true });
  }
  function reset() { setParams({}, { replace: true, preventScrollReset: true }); }
  const text = useDeferredValue(search.normalize("NFKC").trim().toLocaleLowerCase());
  const query = useDashboard();
  if (query.isPending) return <Loading />;
  if (query.error) return <ErrorView error={query.error} retry={() => void query.refetch()} />;
  const visible = own ? personalCourses(query.data) : query.data.courses.filter((course) => course.scenes.includes("gongkai"));
  const categories = [...new Set(visible.map((course) => course.category).filter(Boolean))];
  const selectedCategory = category;
  const selectedScene = (course: Course): Scene => !own ? "gongkai" : classroom && course.scenes.includes(classroom as Scene) ? classroom as Scene : learningScene(course, query.data.progress);
  const learningState = (course: Course) => {
    const progress = query.data.progress[course.id + "|" + selectedScene(course)];
    return progressState(progress);
  };
  const filtered = !!text || !!selectedCategory || !!classroom || status !== "all" || order !== "default";
  const matching = visible.filter((course) =>
    (!selectedCategory || course.category === selectedCategory) &&
    (!classroom || course.scenes.includes(classroom as Scene)) &&
    text.split(/\s+/).every(term => [course.subject, course.title, course.teacher, course.description, course.subtitle, course.category]
      .some(value => value.normalize("NFKC").toLocaleLowerCase().includes(term))));
  const courses = matching.filter((course) => status === "all" || learningState(course) === status);
  if (order === "name") courses.sort((first, second) => first.subject.localeCompare(second.subject, "zh-CN", { numeric: true }) || first.title.localeCompare(second.title, "zh-CN", { numeric: true }));
  if (order === "learning") {
    const priority = { learning: 0, notstarted: 1, completed: 2 };
    courses.sort((first, second) => priority[learningState(first)] - priority[learningState(second)]);
  }
  const classes = [...new Set(visible.flatMap((course) => course.scenes).filter((scene) => scene.startsWith("banji:")))].map((scene) => ({
    value: scene, label: query.data.classes.find((item) => "banji:" + item.id === scene)?.name || visible.find((course) => course.sceneLabels[scene])?.sceneLabels[scene] || "班级课程",
  }));
  return (
    <div className="ye-rongqi">
      <PageHeading
        title={own ? "我的课程" : "公开课程"}
        description={own ? "老师发布到班级的课程，以及你已经开始的学习。" : "浏览已向你开放的公开课件。"}
        action={<Button variant="outline" disabled={query.isFetching} onClick={() => void query.refetch()}><RefreshCw />{query.isFetching ? "同步中…" : "同步课程"}</Button>}
      />
      <div className="sousuo-kuai">
        <div className="sousuo-shuru">
          <Search size={19} />
          <Input aria-label="搜索课程" value={search} onChange={(event) => change("q", event.target.value)} placeholder="搜索课程、学科或教师…" />
          {search && <Button size="icon-sm" variant="ghost" aria-label="清空搜索" onClick={() => change("q", "")}><X /></Button>}
        </div>
        <span className="fuzhu" role="status">{filtered ? "筛选结果 " : "共 "}{courses.length} 门课程</span>
      </div>
      {(visible.length > 0 || filtered) && <CourseFilters
        categories={[{ value: "all", label: "全部分类", count: visible.length }, ...categories.map((name) => ({ value: name, label: name, count: visible.filter((course) => course.category === name).length }))]}
        states={[["all", "全部"], ["notstarted", "未开始"], ["learning", "学习中"], ["completed", "已完成"]].map(([value, label]) => ({ value, label, count: matching.filter((course) => value === "all" || learningState(course) === value).length }))}
        classes={own ? classes : []} category={selectedCategory} status={status} classroom={classroom} order={order}
        filtered={filtered && courses.length > 0} onChange={change} onReset={reset}
      />}
      {courses.length ? <div className="kecheng-wangge">
        {courses.map((course) => <CourseCard key={course.id} course={course}
          scene={selectedScene(course)}
          progress={query.data.progress[course.id + "|" + selectedScene(course)]}
        />)}
      </div> : <EmptyView
        title={filtered ? "没有找到相关课程" : own ? "暂未收到课程" : "暂无公开课程"}
        description={filtered ? "换个关键词，或者清空分类筛选再看看。" : own
          ? query.data.classes.length ? "已加入班级。老师发布课件后，课程会自动同步到这里。" : "输入老师提供的班级码，接收班级发布的课件。"
          : "教师发布公开课件后，会展示在这里。"}
        action={filtered ? <Button variant="outline" onClick={reset}>清空筛选</Button>
          : own ? <Button asChild><Link to={query.data.classes.length ? "/geren/banji" : "/geren/banji?join=1"}>{query.data.classes.length ? "查看我的班级" : "加入班级"}</Link></Button> : undefined}
      />}
    </div>
  );
}
