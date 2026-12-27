import { ArrowUpRight, BookOpen, ChartNoAxesCombined, ChevronRight, Coins, Landmark, Library, MessageSquare, Network, Sailboat, Search, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { EmptyView, ErrorView, Loading } from "@/gongxiang/jichu/fankui";
import { AcademyNav } from "./daohang";
import { academyAssetUrl, useAcademy, type Work } from "./shuju";
import { PersonalShelf, SaveToShelf } from "./shoucang";
import "./yangshi.css";
import "./shujia.css";

const LICENSE = {
  full: { label: "可读全文", note: "公版或开放获取" },
  excerpt: { label: "授权节选", note: "原文受版权保护" },
  guide: { label: "导读与梳理", note: "全文请借阅" },
} as const;
const TABS = [["guide", "导读"], ["map", "知识点梳理"], ["excerpt", "原文节选"], ["full", "全文"]] as const;
const DIVISIONS = ["经济学与金融", "会计与管理", "数据与分析"];
type Tab = typeof TABS[number][0];
const bookName = (work: Work) => work.title.replace(/[《》]/g, "");
const divisionOf = (work: Work) => work.category.split(" / ")[0];
const BINDINGS = ["cream", "green", "ochre", "blue", "rust", "olive", "sage", "tan"] as const;
type Binding = typeof BINDINGS[number];

function assignBindings(books: Work[]) {
  const paletteByDivision = new Map<string, Set<Binding>>();
  const lastInDivision = new Map<string, Binding>();
  const lastInCategory = new Map<string, Binding>();
  const byBook = new Map<Work, Binding>();
  for (const book of books) {
    const division = divisionOf(book);
    const used = paletteByDivision.get(division) ?? new Set<Binding>();
    paletteByDivision.set(division, used);
    const separated = BINDINGS.filter(color => color !== lastInDivision.get(division) && color !== lastInCategory.get(book.category));
    const fresh = separated.filter(color => !used.has(color));
    if (!fresh.length) used.clear();
    const available = fresh.length ? fresh : separated;
    let seed = 0;
    for (const character of book.id || book.title) seed = (Math.imul(seed, 31) + character.codePointAt(0)!) >>> 0;
    const binding = available[seed % available.length];
    used.add(binding);
    lastInDivision.set(division, binding);
    lastInCategory.set(book.category, binding);
    byBook.set(book, binding);
  }
  return byBook;
}

function BookEmblem({ work, size }: { work: Work; size: number }) {
  const category = work.category;
  const Icon = /国际/.test(category) ? Sailboat : /货币|金融市场/.test(category) ? Coins :
    /宏观|微观/.test(category) ? Landmark : divisionOf(work) === "数据与分析" ? ChartNoAxesCombined : BookOpen;
  return <Icon size={size} strokeWidth={1} aria-hidden="true" />;
}

export default function Shelf() {
  const query = useAcademy<Work[]>("/xueyuan/shelf");
  const [params, setParams] = useSearchParams();
  const [search, setSearch] = useState("");
  const [division, setDivision] = useState("");
  const [category, setCategory] = useState("");
  const personal = params.get("view") === "personal";
  const all = query.data ?? [];
  const bindings = assignBindings(all);
  const groups = [...new Set(all.map(w => w.category))];
  const divisions = [...new Set([...DIVISIONS, ...groups.map(g => g.split(" / ")[0])])];
  const subcategories = groups.filter(g => g.startsWith(division + " / "));
  const works = all.filter(w => (!division || w.category.split(" / ")[0] === division) &&
    (!category || w.category === category) &&
    [w.title, w.category, ...(w.authors ?? []), ...(w.themes ?? [])].join(" ").includes(search.trim()));
  const selected = all.find(w => w.title === params.get("book")) ?? null;
  const tab = (TABS.some(t => t[0] === params.get("tab")) ? params.get("tab") : "guide") as Tab;

  function open(work: Work | null, nextTab?: Tab) {
    const next = new URLSearchParams(params);
    if (work) next.set("book", work.title); else { next.delete("book"); next.delete("tab"); }
    if (nextTab) next.set("tab", nextTab); else if (!work) next.delete("tab");
    setParams(next, { replace: true });
  }

  function showShelf(showPersonal: boolean) {
    const next = new URLSearchParams();
    if (showPersonal) next.set("view", "personal");
    setParams(next);
  }

  return <div className={"ye-rongqi xy-page xy-library" + (selected ? " has-drawer" : "")}>
    <div className="xy-page-top"><Link className="fanhu-lianjie" to="/">← 学习首页</Link><AcademyNav /></div>
    <header className="xy-lib-head">
      <div><span className="xy-eyebrow">智商博学学苑空间 · 理论书架</span><h1>经济学图书馆</h1>
        <p>从一本书走进一种理论。点击书脊，在侧面展开导读、知识点梳理与原文。</p></div>
      {!personal && <label className="xy-searchbox"><Search size={16} /><input aria-label="查找馆藏" placeholder="书名、人物或理论" value={search} onChange={e => setSearch(e.target.value)} /></label>}
    </header>
    <div className="xy-filter xy-shelf-view" role="group" aria-label="书架范围">
      <button aria-pressed={!personal} onClick={() => showShelf(false)}>学苑馆藏</button>
      <button aria-pressed={personal} onClick={() => showShelf(true)}>我的书架</button>
    </div>
    {personal ? <PersonalShelf onOpen={open} /> : <>
    <div className="xy-lib-bar">
      <div>
        <div className="xy-filter" role="group" aria-label="一级门类">
          <button aria-pressed={!division} onClick={() => { setDivision(""); setCategory(""); }}>全部分馆</button>
          {divisions.map(g => <button key={g} aria-pressed={division === g} onClick={() => { setDivision(g); setCategory(""); }}>{g}</button>)}
        </div>
        {!!subcategories.length && <div className="xy-filter xy-library-subcategories" role="group" aria-label="二级门类">
          <button aria-pressed={!category} onClick={() => setCategory("")}>全部子类</button>
          {subcategories.map(g => <button key={g} aria-pressed={category === g} onClick={() => setCategory(g)}>{g.split(" / ").slice(1).join(" / ")}</button>)}
        </div>}
      </div>
      <div className="xy-lib-legend">{Object.entries(LICENSE).map(([k, v]) => <span key={k}><i data-license={k} />{v.label}</span>)}
        {!!all.length && <em>{all.length} 部 · {groups.length} 个子类</em>}</div>
    </div>
    {query.isPending ? <Loading /> : query.error ? <ErrorView error={query.error} retry={() => void query.refetch()} /> :
      !works.length ? <EmptyView title={all.length ? "没有匹配的馆藏" : "书架等待上架"} description="可选择其他门类，或换一个书名和主题搜索。" /> :
      <div className="xy-cloth-shelves">
        {[...new Set(works.map(divisionOf))].map(group => {
          const row = works.filter(w => divisionOf(w) === group);
          const label = category || group;
          const featured = row.find(work => work === selected) ?? row.find(work => work.category.endsWith(" / 国际经济")) ??
            row[Math.min(Math.floor(row.length / 2), 3)];
          return <section key={group} className="xy-cloth-shelf" aria-label={label}>
            <header><h2>{label}</h2><span>{row.length} 部</span></header>
            <div className="xy-cloth-row" aria-label={label + "书籍"}>
              {row.map(work => <button key={work.id || work.title} type="button" className="xy-cloth-book"
                data-binding={bindings.get(work)} data-cover={work === featured || undefined}
                data-latin={/^[A-Za-z]/.test(work.title) || undefined}
                aria-pressed={selected === work} aria-label={"打开 " + work.title} title={bookName(work)}
                onClick={() => open(selected === work ? null : work)}>
                <span className="xy-cloth-spine" aria-hidden="true">
                  <span className="xy-cloth-spine-emblem"><BookEmblem work={work} size={23} /></span>
                  <span className="xy-cloth-spine-title">{bookName(work)}</span>
                  <span className="xy-cloth-licence" data-license={work.license ?? "guide"} title={LICENSE[work.license ?? "guide"].label} />
                </span>
                <span className="xy-cloth-front" aria-hidden="true">
                  <span className="xy-cloth-field">{work.category.split(" / ").at(-1)}</span>
                  <span className="xy-cloth-title">{bookName(work)}</span>
                  <span className="xy-cloth-author">{work.authors?.join(" · ")}{work.year && " · " + work.year}</span>
                  <span className="xy-cloth-front-emblem"><BookEmblem work={work} size={61} /></span>
                </span>
              </button>)}
            </div>
          </section>;
        })}
        {all.some(w => w.example) && <p className="xy-example-footnote"><Library size={14} />示例馆藏 · 导读与梳理为教学概述；原文仅展示公版英文或平台转述。</p>}
      </div>}
    </>}
    {selected && <BookDrawer work={selected} tab={tab} binding={bindings.get(selected)} onTab={t => open(selected, t)} onClose={() => open(null)} />}
  </div>;
}

function BookDrawer({ work, tab, binding, onTab, onClose }: { work: Work; tab: Tab; binding?: Binding; onTab: (t: Tab) => void; onClose: () => void }) {
  const panel = useRef<HTMLElement>(null);
  const license = work.license ?? "guide";
  const pdf = work.pdf_asset_id ? academyAssetUrl(work.pdf_asset_id) : null;
  const accessUrl = work.access_url && /^https?:\/\//i.test(work.access_url) ? work.access_url : null;
  useEffect(() => { panel.current?.focus({ preventScroll: true }); panel.current?.querySelector(".xy-drawer-body")?.scrollTo({ top: 0 }); }, [work.title]);
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !document.querySelector('[data-slot="dialog-content"][data-state="open"]')) onClose();
    };
    document.addEventListener("keydown", key);
    return () => document.removeEventListener("keydown", key);
  }, [onClose]);
  const steps = work.chapters?.reduce((n, c) => n + c.steps.length, 0) ?? 0;
  const available: Record<Tab, boolean> = { guide: true, map: !!work.chapters?.length, excerpt: !!work.excerpts?.length, full: !!pdf || license === "full" };
  return <>
    <div className="xy-drawer-scrim" onClick={onClose} aria-hidden="true" />
    <aside className="xy-drawer" ref={panel} tabIndex={-1} role="dialog" aria-modal="false" aria-label={work.title}>
      <header className="xy-drawer-cover xy-cloth-drawer" data-binding={binding}>
        <button type="button" className="xy-drawer-close" aria-label="收起" onClick={onClose}><X size={18} /></button>
        <small>{work.category}</small>
        <h2>{bookName(work)}</h2>
        <p>{work.authors?.join(" · ")}{work.year && " · " + work.year}</p>
        <span className="xy-cloth-drawer-mark"><BookEmblem work={work} size={64} /></span>
        <div className="xy-drawer-layers">{TABS.map(([k, name]) => <span key={k} data-on={available[k]}>{name}</span>)}</div>
      </header>
      <nav className="xy-drawer-tabs" role="tablist">{TABS.map(([k, name]) => <button key={k} role="tab" aria-selected={tab === k} onClick={() => onTab(k)}>
        {name}{k === "map" && steps > 0 && <small>{steps}</small>}{k === "excerpt" && !!work.excerpts?.length && <small>{work.excerpts.length}</small>}</button>)}</nav>
      <div className="xy-drawer-body">
        {tab === "guide" && <>
          <div className="xy-drawer-meta"><span>{work.kind === "topic" ? "教研专题" : "代表作品"}</span><span>{pdf ? "电子版 PDF" : LICENSE[license].label + " · " + LICENSE[license].note}</span>{work.pages && <span>{work.pages}</span>}</div>
          <section className="xy-drawer-section"><h3>这部作品讨论什么</h3><p>{work.introduction || "详细导读将在资料发布后展示。"}</p></section>
          {!!work.themes?.length && <div className="xy-topic-tags">{work.themes.map(t => <span key={t}>{t}</span>)}</div>}
          {!!work.reading_guide?.length && <section className="xy-drawer-section"><h3>建议怎样读</h3>
            <ol className="xy-drawer-steps">{work.reading_guide.map(s => <li key={s}>{s}</li>)}</ol></section>}
          {work.discussion && <section className="xy-thought-card"><span>带着问题阅读</span><p>{work.discussion}</p></section>}
          {available.map && <button type="button" className="xy-drawer-next" onClick={() => onTab("map")}>看知识点梳理<ChevronRight size={15} /></button>}
        </>}
        {tab === "map" && (work.chapters?.length ? work.chapters.map((c, ci) => <details key={c.title} className="xy-argument" open={ci === 0}>
          <summary><b>{c.title}</b><small>约 {c.minutes} 分钟 · {c.steps.length} 条论点</small></summary>
          <ol>{c.steps.map((s, i) => <li key={i}><i>{i + 1}</i><div><p>{s.claim}</p><span>
            {s.concept && <Link to={"/xueyuan/tupu?node=" + encodeURIComponent(s.concept)}><Network size={12} />在图谱中查看</Link>}
            <button type="button" onClick={() => onTab("excerpt")}>原文 · {s.anchor}</button></span></div></li>)}</ol>
        </details>) : <p className="xy-drawer-empty">本书的知识点梳理正在编写，可先阅读导读。</p>)}
        {tab === "excerpt" && (work.excerpts?.length ? work.excerpts.map(e => <figure key={e.anchor + e.text} className="xy-excerpt">
          <blockquote>{e.text}</blockquote>{e.original && <p lang="en">{e.original}</p>}
          <figcaption><span>{e.anchor}</span><small>{e.license}</small>
            {!!work.scholars?.length && <Link to={"/xueyuan/xuezhe/" + encodeURIComponent(work.scholars[0]) + "?question=" + encodeURIComponent("关于“" + e.text.replace(/（平台转述）/, "").slice(0, 30) + "”，能再讲讲吗？")}>带去会客厅讨论<ArrowUpRight size={12} /></Link>}</figcaption>
        </figure>) : <p className="xy-drawer-empty">本书暂无已授权的原文节选。</p>)}
        {tab === "full" && <div className="xy-fulltext">
          {pdf ? <><BookOpen size={22} strokeWidth={1.4} /><h3>电子版 PDF</h3>
            <a className="xy-primary-link" href={pdf} target="_blank" rel="noopener">在新标签页阅读 <ArrowUpRight size={15} /></a></> :
            license === "full" ? <><BookOpen size={22} strokeWidth={1.4} /><h3>本书原文为公版，可在平台内全文阅读</h3>
            {accessUrl && <a className="xy-primary-link" href={accessUrl} target="_blank" rel="noopener noreferrer">打开公开英文原文 <ArrowUpRight size={15} /></a>}</>
            : <><Library size={22} strokeWidth={1.4} /><h3>本书未开放全文</h3><p>平台提供导读、知识点梳理与{license === "excerpt" ? "授权节选" : "阅读线索"}。需要全文时，请通过学校图书馆或数据库借阅。</p></>}
        </div>}
      </div>
      <footer className="xy-drawer-actions">
        {pdf && <a className="xy-primary-link" href={pdf} target="_blank" rel="noopener">阅读 PDF <ArrowUpRight size={15} /></a>}
        {work.id && <SaveToShelf source={{ scope: "catalog", ref: work.id }} title={work.title} />}
        {accessUrl && <a className="xy-quiet-link" href={accessUrl} target="_blank" rel="noopener noreferrer">{license === "full" ? "查看公开原文" : "查看出版资料或馆藏"} <ArrowUpRight size={14} /></a>}
        {work.concept && <Link className="xy-primary-link" to={"/xueyuan/tupu?node=" + encodeURIComponent(work.concept)}><span><Network size={15} />在知识图谱中查看</span><ChevronRight size={15} /></Link>}
        {work.scholars?.map((slug, i) => <Link key={slug} className="xy-quiet-link" to={"/xueyuan/xuezhe/" + encodeURIComponent(slug) + (work.discussion ? "?question=" + encodeURIComponent(work.discussion) : "")}>
          <span><MessageSquare size={14} />与{work.authors?.[i] || "作者"}讨论</span><ChevronRight size={14} /></Link>)}
      </footer>
    </aside>
  </>;
}
