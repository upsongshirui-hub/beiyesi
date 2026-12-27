"""小镇建筑之间共用的交接信息。"""

from fastapi import APIRouter, Query

from .kafei import luyou, shuju

router = APIRouter()


@router.get("/api/kafei/ledger-evidence")
def sales_ledger(xh: str = Query(pattern=r"^[a-zA-Z0-9_-]{1,32}$")):
    return ledger_summary(luyou.data_of(xh, luyou.selected_store(xh)))


def applicant_ledger():
    # LX-03 属于林晓的独立分店；只用固定教学样本，不读取经办学生所选门店和个人进度。
    return ledger_summary(luyou.data_of("npc-linxiao-LX03", "B"))


def ledger_summary(data):
    # 只提供预测工作台开箱前可见的账簿，零杯日也保留。
    _, _, _, _, daily = data.parts("sales")
    recent = daily.tail(30)
    months = [
        dict(month=str(month), days=len(rows), cups=int(rows.sum()))
        for month, rows in daily.groupby(daily.index.to_period("M"))
    ]
    return dict(store=shuju.STORES[data.store]["name"],
                start=daily.index[0].date().isoformat(), end=daily.index[-1].date().isoformat(),
                trading_days=len(daily), cups=int(daily.sum()),
                recent_days=len(recent), recent_daily=round(float(recent.mean()), 1),
                monthly=months)


@router.get("/api/yinhang/{xh}/summary")
def bank_handover(xh: str):
    from . import yinhang

    state = yinhang.read(yinhang.state_path(xh))
    signed = state["decisions"]
    total = len(yinhang.CASES)
    summary = dict(started=state["threshold"] is not None, signed=len(signed), total=total)
    if summary["started"] and len(signed) < total:
        case = yinhang.CASES[len(signed)]
        asked = state["interviews"].get(case.id, [])
        if not asked:
            task = "询问借款情况"
        elif state.get("verified", {}).get(case.id) == yinhang.proof_sheet(case, asked)["id"]:
            task = "填写审批意见"
        else:
            task = "核对面谈材料"
        summary["next_step"] = f"{case.name} · {task}"
    elif len(signed) == total:
        rows = [yinhang.review_row(case, decision, state["interviews"].get(case.id, []))
                for case, decision in zip(yinhang.CASES, signed)]
        summary.update(funded=sum(row["amount"] > 0 for row in rows),
                       profit=round(sum(row["profit"] for row in rows), 2))
    return summary
