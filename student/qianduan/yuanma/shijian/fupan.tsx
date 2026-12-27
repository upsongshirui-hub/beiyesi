import { inTown, useTownWindow } from "./chuangkou";
import { ArrowLeft, ArrowRight, Check, Copy, MessagesSquare, RotateCcw, X as Cross } from "lucide-react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { toast } from "sonner";
import { ErrorView } from "@/gongxiang/jichu/fankui";
import { Radar, ScoreRing, SkeletonPage } from "@/gongxiang/sheji/zujian";
import { StoryMapView } from "./ditu";
import { SALON, startAttempt, usePractice, type MarketResult, type Review, type SimReport } from "./shuju";
import { MarketChart, ProfitHistory } from "./tubiao";
import "./yangshi.css";

export default function PracticeReview() {
  useTownWindow();
  const { attempt = "" } = useParams();
  const navigate = useNavigate();
  const query = usePractice<Review>("/shijian/attempts/" + attempt + "/review");
  if (query.isPending) return <SkeletonPage cards={3} label="正在生成复盘" />;
  if (query.error) return <div className="ye-rongqi sj-page"><ErrorView error={query.error} retry={() => void query.refetch()} /></div>;
  const r = query.data;
  const pkg = r.package;
  const salon = SALON[pkg.id];
  const maxBin = Math.max(1, ...r.cohort.bins);
  const myBin = Math.min(9, Math.floor((r.score ?? 0) / 10));
  const sims = r.rounds.filter((x): x is SimReport => "quarter" in x);
  const markets = r.rounds.filter((x): x is MarketResult => "efficiency" in x);
  async function again() {
    try { const v = await startAttempt(pkg.id, { assignment_id: r.attempt.assignment_id, restart: true }); navigate(`/shijian/${pkg.id}/zuo?attempt=${v.attempt.id}`, {replace:inTown}); }
    catch (e) { toast.error(e instanceof Error ? e.message : "暂时无法重新开始。"); }
  }
  function copy() {
    const text = [`【${pkg.title}】复盘`, `结局：${r.ending.title}　总分：${r.score}`, ...r.dims.map(d => `${d.name}：${d.value}`), "",
      "关键时刻：", ...r.moments.map(m => "· " + m.text), "", ...r.reflections.map(x => "我的反思：" + x.text)].join("\n");
    void navigator.clipboard?.writeText(text).then(() => toast.success("复盘已复制，可放进作品集"));
  }
  return <div className="ye-rongqi sj-page sj-review">
    <Link replace={inTown} to={"/shijian/" + pkg.id} className="sj-back"><ArrowLeft size={15} />{pkg.title}</Link>
    <section className="sj-review-hero" data-tone={r.ending.tone}>
      <div className="sj-review-ending">
        <p className="sj-kicker">结局 · {r.endings.findIndex(e => e.id === r.ending.id) + 1}/{r.endings.length}</p>
        <h1>{r.ending.title}</h1>
        <p>{r.ending.text}</p>
        <div className="sj-review-actions">
          {salon && <Link target={inTown ? "_blank" : undefined} rel="noopener" className="bx-btn" data-kind="primary" to={`/xueyuan/xuezhe/${salon.slug}?question=${encodeURIComponent(salon.question)}`}><MessagesSquare size={15} />带着问题去会客厅</Link>}
          <button className="bx-btn" onClick={() => void again()}><RotateCcw size={14} />再走一次，换一种选择</button>
          <button className="bx-btn" data-kind="ghost" onClick={copy}><Copy size={14} />复制复盘</button>
        </div>
      </div>
      <div className="sj-review-score">
        <ScoreRing value={Math.round(r.score)} size={150} />
        <Radar items={r.dims.map(d => ({ name: d.name, value: d.value }))} size={230} />
      </div>
    </section>

    <div className="sj-review-grid">
      <section className="bx-panel"><h2>四个维度</h2>
        <ul className="sj-dims">{r.dims.map(d => <li key={d.key}><span>{d.name}<small>权重 {Math.round(d.weight * 100)}%</small></span>
          <div className="bx-meter" style={{ ["--v" as string]: d.value / 100 }}><i /></div><b className="bx-num">{Math.round(d.value)}</b></li>)}</ul>
        <p className="sj-fine">使用提示 {r.hints} 次{Object.keys(r.mistakes).length ? `，差错 ${Object.values(r.mistakes).reduce((a, b) => a + b, 0)} 次` : ""}。提示次数供老师了解学习过程，默认不影响成绩。</p>
      </section>
      <section className="bx-panel"><h2>在{r.cohort.scope}中的位置</h2>
        {r.cohort.count > 1 ? <>
          <div className="sj-hist" role="img" aria-label={`共 ${r.cohort.count} 人完成，你超过了 ${r.cohort.percentile}% 的同学`}>
            {r.cohort.bins.map((n, i) => <i key={i} data-me={i === myBin || undefined} style={{ height: `${Math.max(4, n / maxBin * 100)}%` }} title={`${i * 10}–${i * 10 + 9} 分：${n} 人`} />)}
          </div>
          <div className="sj-hist-axis"><span>0</span><span>50</span><span>100</span></div>
          <p>共 {r.cohort.count} 人完成（匿名），你超过了 <b>{r.cohort.percentile}%</b> 的同学。</p>
        </> : <p className="sj-fine">你是第一位完成的同学。更多同学完成后，这里会显示匿名分布。</p>}
      </section>
    </div>

    <section className="bx-panel sj-review-moments"><h2>关键时刻</h2>
      <ol className="bx-timeline">{r.moments.map((m, i) => <li key={i} data-tone={m.tone === "good" ? "good" : m.tone === "bad" ? "bad" : m.tone === "warn" ? "warn" : undefined}>
        <b>{m.title}</b><p>{m.text}</p>
        {m.concept && <Link target={inTown ? "_blank" : undefined} rel="noopener" className="bx-chip" data-tone="copper" to={"/xueyuan/tupu?node=" + encodeURIComponent(m.concept)}>{r.concepts.find(c => c.id === m.concept)?.name ?? m.concept} ↗</Link>}
      </li>)}</ol>
    </section>

    {(sims.length > 0 || markets.length > 0) && <section className="bx-panel"><h2>{sims.length ? "六个季度的利润（万元）" : "三轮成交价"}</h2>
      {sims.length > 0 && <><ProfitHistory rounds={sims} />
        <ul className="sj-reasons">{sims.map(s => <li key={s.quarter}><b>Q{s.quarter}</b><span>定价 {s.price} 元 · {s.stores} 家店 · 利润 {s.profit} 万元</span><em>“{s.reason}”</em></li>)}</ul></>}
      {markets.length > 0 && <MarketChart result={markets[markets.length - 1]} history={markets.map(m => ({ round: m.round, mean: m.mean, trades: m.trades }))} />}
    </section>}

    <section className="bx-panel"><h2>你走过的故事</h2><p className="sj-fine">实线是这一次的路径；虚线是没有选择的分支，不同的选择通向其他结局。</p>
      <StoryMapView map={r.map} visited={r.visited} choices={r.choices} ending={r.ending.id} /></section>

    <div className="sj-review-grid">
      <section className="bx-panel"><h2>沉淀到图谱</h2>
        <p className="sj-fine">这些概念已在知识图谱中标为“在实践中用过”。</p>
        <ul className="sj-review-concepts">{r.concepts.map(c => <li key={c.id}>
          <Link target={inTown ? "_blank" : undefined} rel="noopener" to={"/xueyuan/tupu?node=" + encodeURIComponent(c.id)}>{c.name}</Link>
          <span>{c.results.map((ok, i) => ok ? <Check key={i} size={13} className="ok" aria-label="答对" /> : <Cross key={i} size={13} className="no" aria-label="答错" />)}</span>
        </li>)}</ul>
        <Link target={inTown ? "_blank" : undefined} rel="noopener" className="sj-link" to="/xueyuan/tupu">打开学科知识图谱 <ArrowRight size={13} /></Link>
      </section>
      <section className="bx-panel"><h2>我的反思</h2>
        {r.reflections.map(x => <blockquote key={x.scene} className="sj-reflection"><small>{x.prompt}</small><p>{x.text}</p></blockquote>)}
      </section>
    </div>
  </div>;
}
