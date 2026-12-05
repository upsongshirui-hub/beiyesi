import { EmptyView, ErrorView, Loading } from "@/gongxiang/jichu/fankui";
import { PageHeading } from "@/gongxiang/jichu/yemei";
import { useState } from "react";
import { ArrowRight, Search } from "lucide-react";
import { Link } from "react-router-dom";
import { AcademyNav } from "./daohang";
import { portraitSource } from "./tupian";
import { useAcademy, type Scholar } from "./shuju";
import "./yangshi.css";

function ScholarPortrait({ scholar }: { scholar: Scholar }) {
  const image = portraitSource(scholar);
  return image ? <img src={image} alt={scholar.name + "肖像"} /> :
    <div className="xy-name-plate"><span>{scholar.field}</span><strong>{scholar.name}</strong><small>{scholar.award_year ? scholar.award_year + " 诺贝尔经济学奖" : "经济学思想"}</small></div>;
}

export function Gallery() {
  const query = useAcademy<Scholar[]>("/xueyuan/scholars");
  const [search, setSearch] = useState("");
  const [awards, setAwards] = useState(false);
  const years = [...new Set(query.data?.flatMap(s => s.award_year ? [s.award_year] : []) ?? [])].sort((a,b) => b-a).slice(0, 5);
  const matches = query.data?.filter(s => [s.name, s.work, ...(s.works ?? []), s.field, s.question, String(s.award_year ?? "")].some(text => text.includes(search.trim())));
  const groups = awards ? years.map(year => ({ year, people: matches?.filter(s => s.award_year === year) ?? [] }))
    .filter(group => group.people.length) : [{ year: 0, people: matches ?? [] }];
  return <div className="ye-rongqi xy-page">
    <div className="xy-page-top"><Link className="fanhu-lianjie" to="/">← 学习首页</Link><AcademyNav /></div>
    <PageHeading eyebrow="贝叶斯学苑空间" title="经济学家画廊" description="从他们关注的问题，认识一种理解世界的方式。"
      action={<label className="xy-searchbox"><Search size={16} /><input aria-label="查找学者" placeholder="搜索学者、作品或理论" value={search} onChange={e => setSearch(e.target.value)} /></label>} />
    <div className="xy-filter" role="group" aria-label="学者范围"><button aria-pressed={!awards} onClick={() => setAwards(false)}>全部人物</button>
      {!!years.length && <button aria-pressed={awards} onClick={() => setAwards(true)}>诺奖得主</button>}</div>
    {query.data?.some(s => s.example) && <p className="xy-example-footnote">人物目录示例 · {query.data.length} 位学者，按代表作品组织资料。</p>}
    {query.isPending ? <Loading /> : query.error ? <ErrorView error={query.error} retry={() => void query.refetch()} /> :
      !groups.some(group => group.people.length) ? <EmptyView title={query.data.length ? "没有匹配的学者" : "暂无已发布的学者"}
        description={query.data.length ? "可以换一个姓名、作品名或年份。" : "学者档案发布后，可从这里选择人物进入会客厅。"}
        action={<Link className="wenzi-lianjie" to="/xueyuan/huiketing">查看会客厅</Link>} /> :
        groups.map(({ year, people }) => <section className="xy-gallery-year" key={year}>
          {!!year && <h2><span>{year} 年</span></h2>}
          <div className="xy-gallery-grid">{people.map(s => <article className="xy-person-card" key={s.slug}>
          <div className="xy-person-art"><ScholarPortrait scholar={s} />
            {s.award_year && <span className="xy-award">{s.award_year} 年诺贝尔经济学奖</span>}
          </div>
          <div className="xy-person-body"><h2>{s.name}</h2><p className="xy-person-field">{s.years && s.years + " · "}{s.field}</p>
            {!!(s.works?.length || s.work) && <div className="xy-person-section"><small>代表著作 / 理论</small>{(s.works?.length ? s.works : [s.work]).map(w => <Link className="xy-work-title" to={"/xueyuan/tushuguan?book=" + encodeURIComponent(w)} key={w}>{w}</Link>)}</div>}
            {s.award_motivation && <p className="xy-person-field">获奖理由 · {s.award_motivation}</p>}
            {s.award_source?.startsWith("https://www.nobelprize.org/") && <a className="xy-source-type" href={s.award_source}>官方获奖资料</a>}
            {s.portrait_credit && <p className="xy-source-type">{s.portrait_credit}</p>}
            <div className="xy-person-section"><small>从这个问题开始</small><p>{s.question}</p></div>
            <Link className="xy-enter" to={"/xueyuan/xuezhe/" + encodeURIComponent(s.slug)}>进入会客厅 <ArrowRight size={15} /></Link>
          </div></article>)}</div></section>)}
  </div>;
}

export { default as Study } from "./huiketing";
export { default as Shelf } from "./shujia";
