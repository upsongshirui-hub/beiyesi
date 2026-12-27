import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { ArrowRight, Landmark, PiggyBank } from "lucide-react";
import { exchange, money, useMarket, type Snapshot } from "./shichang";
import type { Wallet } from "./shuju";
import { useSession } from "@/yingyong/huihua";

export function Savings({wallet:w}:{wallet:Wallet}) {
  const [amount,setAmount]=useState(100);
  const [busy,setBusy]=useState(false);
  const [message,notify]=useState("");
  const client=useQueryClient();
  const {user}=useSession();
  async function move(action:"deposit"|"withdraw"|"badge") {
    if(busy) return;
    setBusy(true); notify("");
    try {
      const next=await exchange<Wallet>("personal", {version:w.version,action,amount:action==="badge"?50:amount});
      for(const key of ["town-progress","town-work","town-market","town-lab"]) {
        client.setQueriesData<{wallet:Wallet}>({queryKey:[key,user?.id]}, old=>old ? {...old,wallet:next} : old);
      }
      notify(action==="badge"?"纪念章已佩戴。":`${action==="deposit"?"已存入":"已取出"} ${amount} 小镇币，交易已入账。`);
    } catch(e){ notify((e as Error).message); }
    finally{ setBusy(false); }
  }
  const valid=Number.isSafeInteger(amount)&&amount>=1&&amount<=1000000;
  return <section className="zy-savings">
    <div className="jj-section"><b><PiggyBank size={18}/> 个人活期</b><strong>{w.savings.toLocaleString()} 小镇币</strong></div>
    <p>钱包余额 {w.balance.toLocaleString()} 小镇币。每个经营周末按活期余额的 1% 计息，取整后转存。</p>
    <div className="zy-actions"><input aria-label="存取金额" type="number" min={1} step={1} value={Number.isNaN(amount)?"":amount} onChange={e=>setAmount(e.target.valueAsNumber)}/>
      <button type="button" className="bx-btn" data-kind="primary" disabled={busy||!valid||amount>w.balance} onClick={()=>void move("deposit")}>存入</button>
      <button type="button" className="bx-btn" disabled={busy||!valid||amount>w.savings} onClick={()=>void move("withdraw")}>取出</button></div>
    <small aria-live="polite">{message || (!valid ? "请输入正整数。" : `本周预计利息 ${Math.floor(w.savings/100)}${amount<=w.balance ? `，存入后预计 ${Math.floor((w.savings+amount)/100)}`:""}。只影响个人账户。`)}</small>
    {w.badge?<b>⚓ 已佩戴港湾鱼获纪念章</b>:<details><summary>个人装饰 · 港湾鱼获纪念章</summary>
      <p>花 50 小镇币在钱包上佩戴纪念章。仅装饰，不影响成绩、钓鱼概率和企业资金。若改存活期，本周利息按存款合计取整。</p>
      <button type="button" className="sj-link" disabled={busy||w.balance<50} onClick={()=>void move("badge")}>确认购买 · 50 小镇币</button></details>}
    {!!w.savings_entries?.length && <details><summary>活期流水</summary>{w.savings_entries.map((e,i)=><p key={i}>{e.ts} · {e.memo}　{e.amount>0?"+":""}{e.amount} · 结余 {e.balance}</p>)}</details>}
  </section>;
}

const actions={pending:["audit","提交何明远审查"],approved:["sign","确认合同并签约"],signed:["draw","确认提款到账"]} as const;
const phases={missing:"待补件",pending:"待审批", approved:"获批未签约",signed:"待提款",funded:"已到账",rejected:"已拒绝",expired:"已失效",repaid:"已偿还",arrears:"已转欠付"};
export function BusinessBank() {
  const query=useMarket();
  const s=query.data;
  const [amount,setAmount]=useState(2000);
  const [receipts,expectReceipts]=useState(18000);
  const [purchases,expectPurchases]=useState(6000);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const client=useQueryClient();
  if(!s) return <section className="jj-paper">{query.error?<button type="button" onClick={()=>void query.refetch()}>重读银行资料</button>:"核对身份与正式账本…"}</section>;
  const {current,term}=s;
  const m=current.status==="closed"?current.state.result.next:s.market;
  const loan=current.state.loan;
  const last=s.history.at(-1)?.state.result;
  const action=loan && (loan.status==="pending"||loan.status==="approved"||loan.status==="signed")?actions[loan.status]:null;
  async function handle(step:string) {
    if(busy)return;
    setBusy(true);setError("");
    try {
      await client.cancelQueries({queryKey:query.key});
      const next=await exchange<Snapshot>("loan",{step,round_no:current.round_no,...(step==="apply"?{amount}:step==="supplement"?{receipts,purchases}:{})});
      client.setQueryData(query.key,next);
    } catch(e){setError((e as Error).message);void query.refetch();}
    finally{setBusy(false);}
  }
  const personal=<section className="jj-paper"><h2>居民服务</h2><Savings wallet={s.wallet}/></section>;
  return <div className="jj-columns zy-bank">
    {term?<section className="jj-paper"><h2><Landmark size={19}/> 企业客户 · 栖木咖啡</h2>
      <p>店长本人仅可申请，不能签批。第 {current.round_no} 周{current.status==="closed"?"期末":"门店"}现金 {money(m.cash)}，免息垫款上限 {money(m.credit)}，欠付 {money(m.arrears)}；应付豆款 {money(m.payable??0)}。</p>
      {current.status==="open"&&<div className="zy-liability"><div className="jj-line"><span>实际借入本金</span><strong>{money(m.principal??0)}</strong></div>
        <div className="jj-line"><span>本周到期合计</span><strong>{money(170000+m.arrears+(m.payable??0)+(m.principal??0)+(m.interest??0))}</strong></div>
        <small>含固定到期款 1,700、上期欠付、应付豆款与已提款本息。免息垫款按实际采购缺口使用，未提款的核准额不是现金。</small></div>}
      <div className="jj-replay"><b>何明远 · 一周经营贷 {loan?`／ ${phases[loan.status]}`:""}</b>
        <p>上周现金流覆盖不足 1 倍或有欠付则拒绝；达到 1 倍可借 1,000，达到 1.1 倍可借 3,000。教学周息 1%，提款后本周末自动还本付息。</p>
        {current.status!=="open"?<p>本周已结算，先完成复盘以进入下一期。{loan?.status==="arrears"&&"未偿部分已计入下期到期款。"}</p>:!last?<p>还缺第一周的正式经营流水。完成首轮结算和复盘后可申请。</p>:<>
          <p>附上第 {current.round_no-1} 周结算单：经营现金流 {money(last.flow)} ÷ 到期款 {money(last.due)} ＝ {last.coverage} 倍。</p>
          {!loan&&<small>申请超过 3,000 需补交当周预算，补件不能突破授信上限。</small>}
          {!loan?<div className="zy-actions"><select aria-label="申请经营贷金额" value={amount} onChange={e=>setAmount(+e.target.value)}>{[1000,2000,3000,5000].map(n=><option key={n} value={n}>{n} 小镇币</option>)}</select>
          <button className="bx-btn" data-kind="primary" disabled={busy} onClick={()=>void handle("apply")}>提交贷款申请</button></div>:<>
            <p>申请 {money(loan.requested)} · 核准 {money(loan.approved??0)} · 提款后利息 {money(loan.interest??0)}</p>
            <p aria-live="polite">{loan.message}</p>
            {loan.status==="missing"&&<form className="zy-inset" onSubmit={e=>{e.preventDefault();void handle("supplement");}}>
              <div className="zy-fields"><label>预计本周回款<input type="number" min="0" max="50000" step="1" required value={Number.isFinite(receipts)?receipts:""} onChange={e=>expectReceipts(e.target.valueAsNumber)}/></label>
              <label>预计采购付款<input type="number" min="0" max="30000" step="1" required value={Number.isFinite(purchases)?purchases:""} onChange={e=>expectPurchases(e.target.valueAsNumber)}/></label></div>
              <p>可付息余款 = 期初现金 + 回款 − 采购付款 − 两班租薪 10,000 − 原到期款 {money(170000+m.arrears+(m.payable??0))}。当周借还本金相抵，预算不足会被减额或拒绝。</p>
              <button type="submit" disabled={busy} className="bx-btn" data-kind="primary">补交现金预算</button></form>}
            {loan.budget!==undefined&&<p>已交预算：回款 {money(loan.receipts!)} · 采购付款 {money(loan.purchases!)} · 付息前余款 {money(loan.budget)}（仅审贷，不入账）。</p>}
            {action&&<button className="bx-btn" data-kind="primary" disabled={busy} onClick={()=>void handle(action[0])}>{action[1]}</button>}
          </>}
        </>}
        {error&&<p role="alert">{error}</p>}
      </div>
      <Link className="sj-link" replace to="/shijian?view=solo">返回正式门店安排采购 <ArrowRight size={16}/></Link>
    </section>:personal}
    {term?personal:<section className="jj-paper"><h2>想申请门店经营贷？</h2><p>你现在是居民。只有正式店长可为企业申请，个人存款不能补贴门店。想学习审贷请选择上方岗位实训。</p>
      <Link className="sj-link" replace to="/shijian?view=solo">查看自由经营与任期 →</Link></section>}
  </div>;
}
