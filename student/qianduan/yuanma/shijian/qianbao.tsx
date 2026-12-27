import { Savings } from "./yewu";
import { useState } from "react";
import { Coins, Wallet as WalletIcon, X } from "lucide-react";
import { Sheet } from "@/gongxiang/sheji/zujian";
import type { Wallet } from "./shuju";

export function WalletButton({ wallet }: { wallet?: Wallet }) {
  const [walletOpen, setWalletOpen] = useState(false);
  if (!wallet) return null;
  const roleLabel = wallet.role ?? "小镇居民";
  const balance = wallet.balance;
  return <>
        <button type="button" className="sj-wallet-btn" onClick={() => setWalletOpen(true)} aria-label="打开钱包">
          <span className="sj-role-tag">{wallet.role?`正式 · ${roleLabel}`:roleLabel}</span>
          <span className="sj-wallet-balance"><WalletIcon size={15} aria-hidden="true"/>{balance.toLocaleString("zh-CN")} 小镇币</span>
        </button>
    <Sheet open={walletOpen} onClose={() => setWalletOpen(false)} title="我的钱包">
      <header className="sj-sheet-head"><h2><WalletIcon size={15} />我的钱包</h2><button className="bx-icon-btn" onClick={() => setWalletOpen(false)} aria-label="关闭"><X size={16} /></button></header>
      <div className="sj-sheet-body">
        <div className="sj-wallet-hero">
          <span className="sj-role-tag">{wallet.role?`正式 · ${roleLabel}`:roleLabel}</span>
          <span className="sj-wallet-big"><Coins size={23} aria-hidden="true"/>{balance.toLocaleString("zh-CN")} 小镇币</span>
        </div>
        <Savings wallet={wallet}/>
        <p className="sj-fine">个人钱包与门店现金分开记录。最近 20 笔{wallet.experience?` · 旧版经验 ${wallet.experience}（保留历史）`:""}</p>
        {wallet.entries.length ? (
          <ol className="sj-wallet-entries">
            {wallet.entries.map((e, i) => (
              <li key={i} data-neg={e.amount < 0 || undefined}>
                <span className="sj-wallet-ts">{e.ts}</span>
                <span className="sj-wallet-memo">{e.memo || e.scene}</span>
                <span className="sj-wallet-amt">{e.amount > 0 ? "+" : ""}{e.amount.toLocaleString("zh-CN")}</span>
                <span className="sj-wallet-bal">余额 {e.balance.toLocaleString("zh-CN")}</span>
              </li>
            ))}
          </ol>
        ) : (
          <p className="sj-fine">暂无分录记录。工资、鱼获收入和存取款会出现在这里。</p>
        )}
      </div>
    </Sheet>
  </>;
}
