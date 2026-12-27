import { useState } from "react";
import { Link } from "react-router-dom";
import { ArrowLeft, ArrowRight } from "lucide-react";
import { depths } from "./shendu";
import { activeRecords, counts, statuses, tracks, useProgress } from "./zhuxian";
import { WalletButton } from "./qianbao";

const catalog = tracks.flatMap(t => [
  ...t.stages.map(([code, title])=>({ code, title, project:t.id })),
  ...(t.id === "cafe" ? [{ code:"solo", title:"栖木咖啡 · 正式经营", project:t.id }] : []),
]);

export default function StudyLog() {
  const [focus, setFocus] = useState(false);
  const query = useProgress();
  const records = query.data?.records ?? {};
  const entries = catalog.filter(x => records[x.code]);
  const followUp = entries.filter(x => ["review", "retry"].includes(records[x.code].status));
  const list = focus ? followUp : entries;
  return <div className="jj-desk jj-log">
    <div className="jj-nav">
      <Link to="/shijian?view=hall" replace className="sj-back"><ArrowLeft size={15}/>实验大厅</Link>
      <WalletButton wallet={query.data?.wallet}/>
    </div>
    <header className="jj-title"><div>
      <small>经管小镇　/　单人实验</small><h1>我的学习档案</h1>
      <p>只展示本人封存的记录。达标按实验规则核对，不以利润排名，也不对文字理由自动判分。</p>
    </div></header>
    {query.data&&<section className="jj-paper zy-skills"><div className="jj-section"><h2>职业履历与能力证据</h2><button type="button" className="sj-link" onClick={()=>window.print()}>打印学习报告</button></div>
      <p>达标数仅统计通过规则核验的章节；试营业只记完成。每项可回查方法、证据、决定、结果与修正，文字理由留供师生评价。</p>
      {tracks.map(t=>{
        const profile=query.data.profiles?.[t.id];const n=counts(t,activeRecords(query.data));
        const total=t.stages.filter(([k])=>k!=="trial").length;
        return <Link key={t.id} replace to={`/shijian?view=${t.id}&section=archive`}><span><b>{profile?.role??t.role.split(" · ")[1]}</b><small>{profile?`首次实训 ${new Date(profile.started).toLocaleDateString("zh-CN")}`:"未入职"}</small></span>
          <span>已完成 {n.done}/{t.stages.length} · 待复盘 {n.pending} · 建议重练 {n.retry}</span><span><progress max={total} value={n.passed}/> {n.passed===total&&n.done===t.stages.length?"本岗规则达标":"已达标"} {n.passed}/{total} →</span></Link>;
      })}</section>}
    {query.isPending ? <p>正在读取封存记录…</p> : query.error ? <p role="alert">{query.error.message}
      <button className="sj-link" onClick={() => void query.refetch()}>重试</button></p> :
      entries.length === 0 ? <section className="jj-paper">
        <h2>还没有封存记录</h2><p>从三轮试玩开始，先估计销量，再查看单据、只改一个变量，写下下一轮的修正。</p>
        <Link className="bx-btn" data-kind="primary" to="/shijian?view=trial" replace>去试玩 <ArrowRight size={16}/></Link>
      </section> : <>
        <div className="jj-section">
          <h2>封存记录 · {entries.reduce((n, x) => n + records[x.code].count, 0)} 份</h2>
          <div className="jj-choices">
            <button type="button" aria-pressed={!focus} onClick={() => setFocus(false)}>全部</button>
            <button type="button" aria-pressed={focus} onClick={() => setFocus(true)}>待复盘或重练 · {followUp.length}</button>
          </div>
        </div>
        {!list.length && <p>暂时没有需要复盘或重练的记录。</p>}
        {tracks.map(t=>{
          const group = list.filter(x=>x.project===t.id);
          return group.length > 0 && <section className="jj-paper jj-log-list" key={t.id}>
            <Link replace className="sj-link" to={`/shijian?view=${t.id}`}>{t.title} <ArrowRight size={15}/></Link>
            {group.map(({code, title}) => {
          const r = records[code];
          const todo = r.status === "review" || r.status === "retry";
          return <article key={code}>
            <div className="jj-section">
              <h2>{title}</h2><span className="bx-chip" data-tone={todo ? "copper" : "brand"}>{statuses[r.status]}</span>
            </div>
            <small>{code === "trial" || code === "solo" ? "E-01" : code}　·　封存 {r.count} 份
              {r.reviews > 0 && `　·　复盘 ${r.reviews} 份`}　·　{r.at}</small>
            {r.course&&<small>委托 {r.course.cycle} · {depths[r.course.depth]}</small>}
            {r.experiment?.summary&&<p>{r.experiment.summary} · 假设判断：{r.verdict}</p>}
            <p>{r.feedback}</p>
            <div className="jj-section">
              <details><summary>回看判断与修正</summary><p>首次判断：{r.first}</p>
                <p>方法：{r.method}</p><p>证据：{r.at} · 第 {r.evidence_no} 份</p>
                {r.hypothesis&&<p>事前假设：{r.hypothesis}</p>}<p>最近决策：{r.decision}</p>
                {r.revision && <p>最近修正：{r.revision}</p>}
              </details>
              <Link className="sj-link" replace to={`/shijian?view=${code}`}>
                {r.status === "review" ? "继续复盘" : r.status === "active" ? "继续实验" : "查看回执"}<ArrowRight size={15}/>
              </Link>
            </div>
          </article>;
        })}</section>;
        })}
      </>}
  </div>;
}
