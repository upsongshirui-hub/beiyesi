import { PythonCell, RunRecord, type Depth, type Run } from "./shendu";
import { VizView } from "./tubiao";

type Matrix=(string|number)[][];
export type Campaign = {goods:string;counts:number[];support:number;confidence:number;base:number;lift:number;control:number;treatment:number;coupon:number;net:number|null};
export type Analysis={campaign?:Campaign;audit?:Matrix;comparison?:Matrix;stability?:Matrix;rows:(number|string)[][];clusters:number[][];purity:number;association:(number|null)[];
  imported:number;kept:number;median:number;metrics:(number|string)[][];held:number[];predicted:number[];prediction:number;selected:string};
const parameters=["k","alpha","model","clean"];
type Values=Record<string,number>;
export const scriptText=(recipe:string,d:Values)=>recipe+inputs(d)+"\n"+command(d);
const models=["上周持平","线性趋势","指数平滑","隔周季节"];
const inputs=(d:Values)=>parameters.map(key=>`${key} = ${d[key]}`).join("\n");
const command=(d:Values)=>`result = run(customers, sales[-${d.window}:], k, alpha, model, clean, ${d.frequency}, ${d.value})\nprint(result)\n`;

export function CampaignResult({value:v}:{value:Campaign}){
  return <section className="zy-inset sd-campaign"><h2>搭配销售还是发券？</h2>
    <p>{v.goods} · 另取 1,000 笔教学订单。前者 {v.counts[0]} 笔，后者 {v.counts[1]} 笔，共购 {v.counts[2]} 笔。</p>
    <p>支持度 {v.support}% · 置信度 {v.confidence}% · 后者本来就有 {v.base}% 的购买率。提升度 <b>{v.lift}</b>，越接近 1，搭配优势越小。</p>
    <VizView viz={{kind:"bars",title:"独立 A/B 样本 · 每组 500 人，转化率 %",items:[{label:"未发券",value:v.control},{label:`发券 ${v.coupon} 元`,value:v.treatment}]}}/>
    <p>观察差 {v.treatment-v.control} 个百分点。{v.net===null?"节庆和发券同时发生，无法分清各自贡献。请尝试在每个时期内随机分组。":`平日、节庆各自随机分组。增量贡献 ${5*(v.treatment-v.control)} 单 × 12 − 全部核销 ${5*v.treatment} 单 × ${v.coupon} = ${v.net} 小镇币。`}</p>
    <small>模拟设定：平日自然转化 10%、节庆 20%，优惠 1 元增加 1 个百分点。不是本人实际交易。</small>
  </section>;
}
export function AnalysisResult({a,basic=false}:{a:Analysis;basic?:boolean}) {
  return <><p>导入 {a.imported} 条，去重 1 条。金额缺失与负值各 1 条，{a.kept===240?`用中位数 ${a.median} 填补`:"删除两条"}，保留 {a.kept} 人。周营收取自独立周账，不由客群累加。</p>
    {a.audit&&<details><summary>核对清洗前后记录</summary>
      <VizView viz={{kind:"table",title:"导入副本 · 只列受影响行",columns:["样本号","问题","导入金额","处理后"],rows:a.audit}}/>
      <small>同号保留首条；金额异常时用有效金额中位数或删行。哪一种会改变客群占比？在报告中写明理由。</small></details>}
    <VizView viz={{kind:"bars",title:"手工客群 · 人数",items:a.rows.map(r=>({label:String(r[0]),value:Number(r[1])}))}}/>
    {a.campaign&&<CampaignResult value={a.campaign}/>}
    {basic?<><VizView viz={{kind:"bars",title:"预测平均偏离实际多少？越短越好 · 小镇币",items:a.metrics.map(r=>({label:String(r[0]),value:Number(r[1])}))}}/>
      <p>用之前的记录预测最后 {a.held.length} 周，再和真实数值对照。按{a.selected}估算，下周销售额约为 <b>{a.prediction}</b>。短时间的好表现不一定能持续。</p>
      <p>用券者更常来吗？用券与高频同时出现的比例为 {(100*(a.association[0]??0)).toFixed(1)}%。没有未发券的可比组，不能断定发券带来了增长。</p></>:<><VizView viz={{kind:"table",title:"按时间滚动留出 · 误差越小越好",columns:["方法","MAE","RMSE","下周预测"],rows:a.metrics}}/>
    <p><b>{a.selected} · 下周 {a.prediction}</b>。验证只用此前周数据，共留出 {a.held.length} 期。小样本下最小误差不是长期优势。</p>
    <details><summary>核对模型表现与客群画像</summary>
      <VizView viz={{kind:"lines",title:"留出期营收",x:a.held.map((_,i)=>`留出 ${i+1}`),series:[{name:"实际",values:a.held},{name:a.selected,values:a.predicted}]}}/>
      {a.stability&&<VizView viz={{kind:"table",title:"逐期绝对误差 · 小镇币",columns:["预测方法",...a.held.map((_,i)=>`留出 ${i+1}`)],rows:a.stability}}/>}
      {a.comparison&&<><VizView viz={{kind:"table",title:"选多少群？同一批顾客与标准化口径",columns:["K","群内平方和","最小群人数","手工标签纯度 %"],rows:a.comparison}}/>
        <p>群内平方和越小，群内特征越相似。增加 K 常会缩小误差，但小群可能难以单独运营。请结合群规模、均值和投放成本给每群命名。</p></>}
      <VizView viz={{kind:"table",title:"标准化 KMeans · 原单位均值",columns:["群号","人数","近期 R","频次 F","金额 M"],rows:a.clusters}}/>
      <p>相对手工分类的纯度 {a.purity}%。群号没有价值高低；试为每群命名并说明为什么选择它，而不是只追求纯度。</p>
      <p>用券 → 高频：支持度 {a.association[0]}，置信度 {a.association[1]??"不可算"}，提升度 {a.association[2]??"不可算"}。高频者本就更可能用券，不能据此认定发券有增量。</p>
    </details></>}</>;
}

export type Field = { key:string; label:string; min:number; max:number; step:number; value:number; options?:string[] };
export type MatrixTest = {correlations:(number|null)[][];baseline:(number|null)[][]};
export const businessFields=["forecast","factor","sign1","sign2"];
export function AnalysisDesk({d,fields,mode,change,proof,code,run,draft,busy,invalidate}:{
  d:Values;fields:Field[];mode:Depth;change:(v:Values)=>void;proof?:Run;code:string;
  run:(v:Values)=>void;draft:string;busy:boolean;invalidate:()=>void;
}) {
  const first=code==="D-01";
  const advanced=mode==="python";
  const controls=fields.filter(f=>!businessFields.includes(f.key));
  const keys=controls.map(f=>f.key);
  const columns=controls.find(f=>f.key==="m0")?.options??[];
  const update=(k:string,v:number)=>{invalidate();change({...d,[k]:v});};
  return <section className="zy-analysis sd-config">
    <h2>{first?"整理客户资料与周账":"搭建经营仪表盘"}</h2>
    <p>{first?"用频次和金额筛出高价值客群，再区分仅用券和偶尔消费的人。周营业额另取周账，不把样本金额当成店铺收入。":"以第一项为主指标，分别对照另两项。先观察曲线，再判断方向。遇到售价不变等情况，不要硬猜正负。"}</p>
    {advanced?<PythonCell draft={draft} busy={busy} onEdit={invalidate} initial={Object.fromEntries(keys.map(k=>[k,d[k]]))}
      command={first?"result = run(customers, sales[-window:], k, alpha, model, clean, frequency, value, basket, design, coupon)":"result = dashboard(weeks, [m0, m1, m2], window, method)"}
      hint={first?`frequency 高频次数 2–8，value 金额 40–170，window 最近 3–${controls.find(f=>f.key==="window")?.max} 周。k 分 2–5 群，alpha 取 0.1–1（步长 0.1）。model：${models.map((m,i)=>`${i} ${m}`).join("、")}。clean：0 中位数填补，1 删除异常行。basket：0 可颂配拿铁、1 可颂配美式、2 拿铁配可颂。design：0 各期随机、1 节庆发券平日对照，coupon 每单优惠 1–5。`:
        `指标编号不重复：${columns.map((m,i)=>`${i} ${m}`).join("、")}。window 最近 3–${controls.find(f=>f.key==="window")?.max} 周，method：0 Pearson，1 Spearman。`}
      run={args=>run({...d,...args as Values})}/>:<><div className="zy-fields">{controls.filter(f=>mode!=="basic" || !["k","alpha","model"].includes(f.key)).map(f=>{
        const k=f.key;
        return <label key={k}>{f.options?<>{f.label}<select aria-label={f.label} value={d[k]} disabled={busy} onChange={e=>update(k,+e.target.value)}>{f.options.map((x,i)=><option key={i} value={i}>{x}</option>)}</select></>:
          <>{f.label} · {d[k]}<input aria-label={f.label} type="range" min={f.min} max={f.max} step={f.step} value={d[k]} disabled={busy||f.min===f.max} onChange={e=>update(k,+e.target.value)}/></>}</label>;
      })}</div>
      {mode==="professional"&&<><small>{first?"以持平作基准，比较四种模型。α 只影响指数平滑；聚类数只影响画像，不会抬高销售额。":"用全窗口 Pearson 作基准。Spearman 比较排序，能检验非线性单调关系，不能证明因果。"}</small>
        <button type="button" className="bx-btn" data-kind="primary" disabled={busy} onClick={()=>run(d)}>运行模型对照</button></>}
    </>}
    {proof&&<RunRecord proof={proof}/>}
  </section>;
}
