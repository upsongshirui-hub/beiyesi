import { useRef, useState } from "react";
import { ArrowLeft, ArrowRight } from "lucide-react";
import { Portrait } from "./changnei";
import { useDraft, useDraftKey } from "./caogao";
import { VizView } from "./tubiao";

// 独立教学数据，不提交岗位成绩，也不调用企业交易接口。
type Field = [string, string[], number?] | [string, number, number, number, number];
type Focus = "full" | "first" | "second";
type Card = {npc:string;role:string;title:string;task:string;indices?:number[]};
// 每组两张单项卡取自同一案例，保留原字段序号，共用这次练习的参数和笔记。
const exercises: Record<string, {title:string;task:string;fields:Field[];npc:string;role:string;first:Card;second:Card}> = {
  supply:{npc:"laogu",role:"老顾 · 采购谈判",
    first:{npc:"linxiao",role:"林晓 · 门店补货",title:"团购日会断货吗？",task:"比较两家报价，把交期延后两天。沿七天库存表找出第一次缺货，判断要不要买应急货。",indices:[0,1,2,3,4,5,6]},
    second:{npc:"laogu",role:"老顾 · 上游调度",title:"追单与牛鞭效应",task:"把追涨倍数从 1 调到 3。零售需求不变，哪一级的订货波动最大？试着为工厂定一条补货规则。",indices:[7]},
    title:"老顾的交期谈判",task:"仓库还有 240 包。合同从第 1 天发运，第 3 天会有一批团购，谁来承担延误？",fields:[
    ["供应商",["老顾 · 8 元 / 3 天 / 合格 98%","城内仓 · 11 元 / 1 天 / 合格 100%"]],
    ["订货量（包）",200,900,50,600],["还价（每包）",0,2,1,1],["结款",["预付","账期 30 天"]],
    ["延期条款",["无赔偿","迟到每包赔 1 元"]],["运输冲击",["准时","延迟两天"],1],["替代方案",["部分履约","当日应急 · 每包 15 元，限 80 包"]],
    ["上游追涨倍数",1,4,1,2]]},
  competition:{npc:"chenjie",role:"陈姐 · 商圈调研",
    first:{npc:"chenjie",role:"陈姐 · 供需调查",title:"热销还是缺货？",task:"先让需求多出 100 杯，再单独上调售价。对照供需曲线，找到短缺消失时的价格和成交量。",indices:[0,1,2]},
    second:{npc:"linxiao",role:"林晓 · 新店筹备",title:"合并还是开新店？",task:"先固定客流和售价，比较合并前后的市场集中度。改选新店进入，试出能保本的日固定成本上限。"},
    title:"商圈客流与并购",task:"访谈显示：每提价 1 元，需求少 60 杯。商户每日多供应 40 杯。新店能否覆盖固定成本？",fields:[
    ["商圈价格",12,24,1,18],["需求变化（杯）",-200,200,50,0],["供给变化（杯）",-200,200,50,0],
    ["新店日固定成本",500,4000,100,1800],["市场结构",["三店","二、三店合并","新店进入"]]]},
  digital:{npc:"suqing",role:"苏晴 · 促销评估",
    first:{npc:"linxiao",role:"林晓 · 商品搭配",title:"可颂该搭哪杯咖啡？",task:"分开筛选平日和节庆的购物篮。比较搭配的置信度与提升度，解释为什么热卖不等于适合捆绑。",indices:[0,1]},
    second:{npc:"suqing",role:"苏晴 · A/B 测试",title:"优惠券真的有效吗？",task:"在同一优惠金额下改变分组方式，找出节庆带来的偏差。再调券面额，比较增量毛利和核销成本。",indices:[2,3]},
    title:"从购物篮到促销实验",task:"苏晴：大家都爱买拿铁，真值得和可颂捆绑吗？把商品共购与优惠券的因果效果分开检验。",fields:[
    ["商品规则",["可颂 → 拿铁","可颂 → 美式","拿铁 → 可颂"]],["筛选交易",["全部","平日","节庆"]],
    ["分组策略",["分层随机，各期对半","节庆只发券，平日不发"]],["每份优惠",1,5,1,3]]},
};
const sum=(xs:number[])=>xs.reduce((a,b)=>a+b,0);
type ToolProps = {v:number[];focus:Focus};
function Supply({v:[local,q,discount,delay,claim,shock,rescue,amp],focus}:ToolProps){
  const arrival=(local?2:4)+2*shock, floor=200+discount*150+delay*100+claim*100;
  const price=(local?11:8)-discount, good=Math.floor(q*(local?1:.98));
  const sales=[100,108,130,113,100,98,105];
  const amplify=(x:number[])=>x.map((n,i)=>Math.max(0,n+(n-(x[i-1]??100))*(amp-1)));
  let stock=240,loss=0,buy=0,hold=0;
  const rows=sales.map((n,i)=>{
    const day=i+1,land=day===arrival?good:0;stock+=land;
    const gap=Math.max(0,n-stock), extra=rescue?Math.min(gap,80):0;
    loss+=gap-extra;buy+=extra;stock=Math.max(0,stock-n);hold+=stock;
    return [day,n,day<arrival?q:0,land,extra,gap-extra,stock];
  });
  const freight=local?90:180, cost=q*price+freight+buy*15+loss*20+hold*.1-claim*shock*q;
  return <>{focus!=="second"&&<><VizView viz={{kind:"table",title:"供应商档案 · 最近 10 张教学合同",columns:["供应商","原报价","交期（天）","合格率","按时交付","运费"],rows:[["老顾",8,3,"98%","8 / 10",180],["城内仓",11,1,"100%","9 / 10",90]]}}/>
    <small>按时交付是历史记录，不保证本次。用同一运输冲击比较两家：不合格品由买方承担，急单每天最多 80 包，延期赔款按原订量。</small>
    <p>对方还盘：让价、赊购和赔付需以批量换取。当前最低 {floor} 包；单价 {price}，第 {arrival} 天验收 {good} 包。{delay?"验收后记应付":"签约预付"} {q*price} 元。</p>
    {q<floor?<p className="jj-risk">未达起订量。增加订单或减少附加条件再谈。</p>:<>
      <VizView viz={{kind:"table",title:"到货时间轴 · 包",columns:["日","需求","在途","验收","应急","未交","结余"],rows}}/>
      <p>总成本 {cost.toFixed(1)} 元 = 采购 {q*price} + 运费 {freight} + 应急 {buy*15} + 违约 {loss*20} + 占仓 {(hold*.1).toFixed(1)} − 索赔 {claim*shock*q}。未交 {loss} 包，期末库存 {stock} 包。</p></>}</>}
    {focus!=="first"&&<><VizView viz={{kind:"lines",title:"牛鞭效应 · 逐级追涨的独立对照",x:sales.map((_,i)=>`日${i+1}`),series:[{name:"零售",values:sales},{name:"批发",values:amplify(sales)},{name:"工厂",values:amplify(amplify(sales))}]}}/>
    <small>各级订货 = 当前需求 + 与昨日差额 ×（倍数 − 1），负值按零。独立试算，不改变合同。</small></>}</>;
}
function Market({v:[price,d,s,f,structure],focus}:ToolProps){
  const prices=Array.from({length:13},(_,i)=>12+i);
  const demand=(p:number)=>900+d-(p-18)*60, supply=(p:number)=>900+s+(p-18)*40;
  const volume=Math.min(demand(price),supply(price));
  const shares=[[50,30,20],[50,50],[40,24,16,20]][structure];
  return <>{focus!=="second"&&<><p>陈姐：18 元时实际卖了 900 杯。调研有 60 位顾客愿意在每降 1 元时多买一杯；商户说每加价 1 元能多供应 40 杯。把它们作为局部线性假设，试着改变周边客流或供货条件。</p>
    <VizView viz={{kind:"table",title:"从访谈与交易基准推算需求表 · 杯",columns:["售价","愿意购买","可供应","实际可成交"],rows:prices.filter(p=>Math.abs(p-price)<=2).map(p=>[p,demand(p),supply(p),Math.min(demand(p),supply(p))])}}/>
    <VizView viz={{kind:"lines",title:"价格 / 杯数 · 18 元时原供需均为 900",x:prices.map(String),series:[{name:"需求",values:prices.map(demand)},{name:"供给",values:prices.map(supply)}]}}/>
    </>}
    <p>均衡价 {18+(d-s)/100} 元；当前需求 {demand(price)}，供给 {supply(price)}，成交 {volume}，短缺 {demand(price)-volume}，剩余 {supply(price)-volume}。</p>
    {focus!=="first"&&<><VizView viz={{kind:"table",title:"假定总量不变 · 单杯成本 6 元，原店日固定成本各 1200",columns:["门店","份额 %","杯数","日利润"],rows:shares.map((x,i)=>[structure===1&&i===1?"合并店":`店 ${i+1}`,x,x*volume/100,x*volume/100*(price-6)-(i===3?f:structure===1&&i===1?2400:1200)])}}/>
    <p>份额百分数平方和 HHI：{sum(shares.map(n=>n*n))}（三店 3800）。若新店分得两成，日利润 {Math.round(volume*.2*(price-6)-f)} 元。集中度上升不等于福利一定下降。</p></>}</>;
}
function Basket({v:[rule,period,bias,coupon],focus}:ToolProps){
  // 每行是相同交易口径下的样本计数：总笔、可颂、拿铁、美式、可颂+拿铁、可颂+美式。
  const data=[[500,100,300,125,60,40],[500,200,350,100,140,70]];
  const [n,c,l,m,cl,cm]=data[0].map((a,i)=>period?data[period-1][i]:a+data[1][i]);
  const [a,b,both]=[[c,l,cl],[c,m,cm],[l,c,cl]][rule];
  const base=bias?10:15, rate=(bias?20:15)+coupon, delta=rate-base;
  return <>{focus!=="second"&&<><VizView viz={{kind:"table",title:"合成交易摘要 · 笔",columns:["样本","前件 A","后件 B","同时购买"],rows:[[n,a,b,both]]}}/>
    <p>支持度 {(100*both/n).toFixed(1)}%，置信度 {(100*both/a).toFixed(1)}%，后件基准率 {(100*b/n).toFixed(1)}%，提升度 {(both*n/a/b).toFixed(2)}。接近 1 表示搭配不比随机更多。</p></>}
    {focus!=="first"&&<><VizView viz={{kind:"bars",title:"另取模拟触达 1000 人 · 各组 500，转化率 %",items:[{label:"对照",value:base},{label:"发券",value:rate},{label:"观察差",value:delta}]}}/>
    <p>平日自然转化 10%，节庆 20%。教学假设每元优惠提高 1 个百分点。{bias?"两组时期不重叠，不能把观察差归因于券。":"各期均衡。"}按同一时期核算，增量毛利 {5*coupon*12} − 核销 {5*rate*coupon} = {5*coupon*(12-rate)} 元。单笔贡献 12 元，所有用券成交均支付券成本。</p></>}</>;
}
export function PracticeTools({id}:{id:string}){
  const lesson=exercises[id];
  const {fields}=lesson;
  const [focus,open]=useState<Focus>();
  const selected:Card=focus&&focus!=="full"?lesson[focus]:lesson;
  const {title,task}=selected;
  const visible=(i:number)=>!selected.indices||selected.indices.includes(i);
  const [d,edit,reset]=useDraft(useDraftKey(`practice:${id}`),{values:fields.map(x=>x.length===5?x[4]:x[2]??0),note:""});
  const output=useRef<HTMLDivElement>(null);
  function card(key:Focus,c:Card){
    return <button type="button" data-tool={key} onClick={()=>open(key)}>
      <span><Portrait id={c.npc}/><span><small>{c.role}</small><b>{c.title}</b></span></span>
      <p>{c.task}</p><strong>{key==="full"?"进入综合推演":"开始单项试算"}<ArrowRight size={15}/></strong>
    </button>;
  }
  if(!focus)return <section aria-label="专项训练" className="cn-board">
    <div className="jj-section"><h2>综合案例</h2><small>独立教学样本 · 不计入岗位成绩</small></div>
    <div className="cn-roles">{card("full",lesson)}</div>
    <div className="jj-section"><h2>单项工具</h2><small>可单独试算，与上方案例共用参数和笔记</small></div>
    <div className="cn-roles">{card("first",lesson.first)}{card("second",lesson.second)}</div>
  </section>;
  const Tool=id==="supply"?Supply:id==="competition"?Market:Basket;
  const report=()=>{
    const text=[title,"独立教学样本，不写入正式账本",...fields.flatMap(([label,opts],i)=>visible(i)?[`${label}：${typeof opts==="number"?d.values[i]:opts[d.values[i]]}`]:[]),output.current?.innerText,d.note].join("\n");
    const link=document.createElement("a");link.href=URL.createObjectURL(new Blob([text],{type:"text/plain;charset=utf-8"}));link.download=title+".txt";link.click();setTimeout(()=>URL.revokeObjectURL(link.href),1000);
  };
  return <article className="jj-paper zy-tool"><div className="jj-section">
    <button type="button" className="sj-link" onClick={()=>open(undefined)}><ArrowLeft size={15}/>返回专项卡片</button>
    <small>独立教学样本 · 本标签内共用参数和笔记</small></div><h2>{title}</h2><p>{task}</p>
    <div className="zy-fields">{fields.map((field,i)=>{
      if(!visible(i))return null;
      const value=d.values[i],update=(n:number)=>edit({...d,values:d.values.map((v,j)=>i===j?n:v)});
      return <label key={field[0]}>{field[0]}{field.length===5?<>{` · ${value}`}<input type="range" min={field[1]} max={field[2]} step={field[3]} value={value} onChange={e=>update(+e.target.value)}/></>:<select value={value} onChange={e=>update(+e.target.value)}>{field[1].map((name,j)=><option key={j} value={j}>{name}</option>)}</select>}</label>;
    })}</div><div className="zy-result" ref={output}><Tool v={d.values} focus={focus}/></div>
    <label>决策记录<textarea rows={3} value={d.note} onChange={e=>edit({...d,note:e.target.value})} placeholder="对照两次试算，解释建议与风险。"/></label>
    <div className="zy-actions"><button className="bx-btn" data-kind="primary" disabled={!d.note.trim()} onClick={report}>导出本次记录</button><button className="sj-link" onClick={reset}>重置练习</button></div></article>;
}
