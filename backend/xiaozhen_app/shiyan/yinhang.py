"""小镇银行信贷会议、柜台审批和三个月后回访。金额单位为万元。"""
import hashlib
import json
import math
import os
import re
import secrets
from functools import lru_cache
from pathlib import Path
from threading import Lock
from typing import Literal

import numpy as np
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from .jiaojie import applicant_ledger
from .yinhang_cases import CASES, DOCUMENTS, QUESTIONS

ROOT = Path(__file__).resolve().parents[3] / "xiaozhen"
SAVE = Path(os.environ.get("YINHANG_SAVE") or ROOT / "data/shiyan/yinhang")


def configure_storage(save_dir: Path):
    global SAVE
    SAVE = save_dir / "shiyan" / "yinhang"
router = APIRouter()
lock = Lock()
GAIN = .08
# 教学授信政策，单位万元。
GUARANTEE_CAP = {"保证担保": 30, "信用担保": 20, "房产抵押": 40}
ABSOLUTE_CAP = 30
AUM_FACTOR = .8


def metrics(pd, bad, principal, recovery, threshold):
    approved = pd <= threshold / 100
    rejected = ~approved
    tn = int((approved & ~bad).sum())
    fn = int((approved & bad).sum())
    fp = int((rejected & ~bad).sum())
    tp = int((rejected & bad).sum())
    gain = (principal[approved & ~bad] * GAIN).sum()
    loss = (principal[approved & bad] * (1 - recovery[approved & bad])).sum()
    opportunity = (principal[rejected & ~bad] * GAIN).sum()
    return dict(tp=tp, fp=fp, fn=fn, tn=tn, approved=tn+fn, bad=fn, total=len(pd),
                gain=round(float(gain), 2), loss=round(float(loss), 2),
                profit=round(float(gain-loss), 2), opportunity=round(float(opportunity), 2),
                relationship=round(float(gain-loss-opportunity), 2))


@lru_cache(maxsize=64)
def portfolio(xh):
    seed = int.from_bytes(hashlib.sha256(xh.encode()).digest()[:4], "big")
    rng = np.random.default_rng(seed)
    n = 1600
    x = np.column_stack([rng.uniform(.08, .74, n), rng.uniform(.05, .66, n),
                         rng.uniform(1, 9, n), rng.choice([.1, .35, .7], n)])
    logit = -3.3 + 5*x[:, 0] + 2.6*x[:, 1] - .34*x[:, 2] - 1.3*x[:, 3]
    bad = rng.random(n) < 1 / (1 + np.exp(-logit))
    principal = rng.integers(5, 51, n)
    model = make_pipeline(StandardScaler(), LogisticRegression()).fit(x[:1000], bad[:1000])
    predictions = model.predict_proba(x)[:, 1]
    def evaluate(start, end):
        s = slice(start, end)
        return {t: metrics(predictions[s], bad[s], principal[s], x[s, 3], t) for t in range(1, 41)}
    val = slice(1000, 1300)
    scores = model.predict_proba([c.features for c in CASES])[:, 1]
    return evaluate(1000, 1300), evaluate(1300, 1600), scores, round(float(roc_auc_score(bad[val], predictions[val])), 3)


class Action(BaseModel):
    kind: Literal["policy", "ask", "verify", "sign", "restart", "follow"]
    rate: int = Field(default=8, ge=4, le=12)
    months: Literal[3, 6, 12] = 3
    treatment: Literal["催收", "展期", "重组"] = "催收"
    attempt: int = Field(default=0, ge=0)
    threshold: int = Field(default=12, ge=1, le=40)
    objective: Literal["cash", "relationship"] = "cash"
    case: str = ""
    question: int = Field(default=0, ge=0, le=5)
    decision: Literal["通过", "有条件通过", "拒绝"] | None = None
    amount: int = Field(default=0, ge=0, le=30)
    reason: str = Field(default="", max_length=400)
    condition: str = Field(default="", max_length=200)
    finding: Literal["existing", "support", "risk"] = "existing"
    document: str = ""
    basis: Literal["", "document", "economics", "policy", "invoice"] = ""
    exception_reason: str = Field(default="", max_length=300)


def state_path(xh):
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,32}", xh):
        raise HTTPException(400, "请填写有效学号")
    return SAVE / (xh + ".json")


def read(path):
    if path.exists():
        return json.loads(path.read_text("utf8"))
    return dict(threshold=None, interviews={}, decisions=[])


def proof_sheet(case, asked):
    if any(q in case.evidence_questions for q in asked):
        title, original, archive, finding = DOCUMENTS[case.id]
        proof = dict(id=case.id + "-new", title=title, original=original, archive=archive, finding=finding)
        if case.id == "linxiao":
            proof["ledger"] = applicant_ledger()
        return proof
    reserve = case.features[2]
    return dict(id=case.id + "-file", title="受理附件 · 资金储备核对单",
                original=f"{case.name}的银行流水核算结果为可覆盖 {reserve} 个月支出。",
                archive=f"模型的贷前摘要已录入资金储备 {reserve} 个月，与附件使用同一账户、同一观察期。",
                finding="existing")


def vehicle_invoice():
    title, paid, later = secrets.choice([
        ("分批交车通知", 4, 10), ("商队自筹款到账回单", 12, 0), ("验车后付尾款协议", 5, 12),
    ])
    later += secrets.randbelow(3) if later else 0
    paid += secrets.randbelow(3)
    return dict(title=title, total=30, paid=paid, later=later, due=30-paid-later)


def underwrite(case, prior, asked, threshold, objective, verification=None, invoice=None):
    odds = prior / (1 - prior)
    evidence = None
    source = next((q for q in asked if q in case.evidence_questions), None)
    if source is not None and verification == case.id + "-new":
        p_bad, p_good = case.frequencies
        lr = p_bad / p_good
        odds *= lr
        evidence = dict(title=case.evidence, source=source, bad=p_bad, good=p_good, lr=lr)
    posterior = odds / (1 + odds)
    lgd = 1 - case.features[3]
    penalty = GAIN if objective == "relationship" else 0
    break_even = (GAIN + penalty) / (GAIN + penalty + lgd)
    risk_cap = math.floor(case.amount * (1 - posterior))
    invoice = invoice if case.id == "aygul" else None
    cap = min(case.amount, risk_cap, GUARANTEE_CAP[case.guarantee], int(case.aum * AUM_FACTOR), ABSOLUTE_CAP,
              invoice["due"] if invoice else case.amount)
    # 原始精度供前端试算、导出及服务器签批共用，UI 按显示位置取舍小数。
    return dict(prior=prior, posterior=posterior, evidence=evidence, lgd=lgd, invoice=invoice,
                gain=GAIN, penalty=penalty, break_even=break_even, threshold=threshold,
                cash_per_unit=(1-posterior)*GAIN - posterior*lgd,
                reject_per_unit=-(1-posterior)*penalty,
                suggested=posterior <= threshold/100,
                economic=posterior <= break_even, risk_cap=risk_cap, guarantee_cap=GUARANTEE_CAP[case.guarantee],
                aum_cap=int(case.aum*AUM_FACTOR), absolute_cap=ABSOLUTE_CAP, cap=cap)


def applicant(case, analysis, asked, verification):
    proof = proof_sheet(case, asked) if asked else None
    return dict(id=case.id, name=case.name, use=case.use, amount=case.amount,
                guarantee=case.guarantee, features=case.features, opening=case.opening, aum=case.aum,
                pd=round(analysis["prior"]*100, 1), suggested=analysis["suggested"], analysis=analysis,
                document={k: v for k, v in proof.items() if k != "finding"} if proof else None,
                verified=bool(proof and verification == proof["id"]),
                answers={q: case.answers[q] for q in asked}, order=asked,
                evidence_questions=[q for q in asked if q in case.evidence_questions])


def review_row(case, decision, asked):
    amount = decision["amount"]
    unit = -(1-case.features[3]) if case.late else GAIN
    actual = round(amount * unit, 2)
    full = round(case.amount * unit, 2)
    row = dict(**decision, name=case.name, request=case.amount, outcome=(
        "未放款" if not amount else "第三个月逾期" if case.late else "按期还款"),
        scenario="第三个月逾期" if case.late else "按期还款", profit=actual, full_profit=full,
        scenario_cell=("fn" if case.late else "tn") if amount else ("tp" if case.late else "fp"),
        difference=round(actual-full, 2), story=case.funded_story if amount else case.declined_story)
    # 保留旧版面谈原文，新签批把当时看到的回答和数字一起写入存档。
    if "interview" not in decision:
        legacy = LEGACY_ANSWERS[case.id]
        row["interview"] = [dict(question=QUESTIONS[q], answer=legacy[q]) for q in asked if q < len(legacy)]
    checked = decision.get('verification', {}).get('id') == case.id + '-new'
    row['process'] = dict(interviews=len(asked), original=checked,
                         explanation=bool(decision.get('exception_reason') or not decision.get('exception')),
                         comment='已交叉核验，结合回访再看风险。' if checked and len(asked)>=2 else
                         '流程待改进：补查档案外原件并交叉询问。按期收款不能替代尽调。')
    row['sector'] = {'linxiao':'消费','zhoubo':'消费','aygul':'运输','xiaotan':'收藏'}[case.id]
    # 签约周期相同的报价对照：原会议规则的现金收益口径不变，另列风险定价估算。
    if a := decision.get('analysis'):
        months,rate = decision.get('months',3), decision.get('rate',8)
        pd = 1 - (1 - a['posterior'])**(months//3)
        row['pricing'] = dict(months=months, rate=rate, loss=round(amount*pd*(1-case.features[3]),3),
                              net=round(amount*((1-pd)*rate/100-pd*(1-case.features[3])),3))
    return row


LEGACY_ANSWERS = {
    "aygul": ("旺季跑商队，淡季有港口仓储的运输收入。", "旧车的贷款还剩两期。", "刚签了两年供货合同，去年沙尘暴时也按时还款。"),
    "linxiao": ("咖啡店已有三年稳定流水，可以核对门店账本。", "咖啡机的分期已经结清。", "先用老店利润还款，分店收入留作周转。"),
    "zhoubo": ("我给渔市的固定摊主供货。", "房子没有其他抵押。", "女儿愿做共同还款人，我准备再干五年。"),
    "xiaotan": ("平时在拍卖行领工资，偶尔转手藏品。", "上周在外镇平台借了一笔，还没有出现在征信里。", "打算在下次拍卖会上转手，暂时没有确定的买家。"),
}


def view(xh, st):
    curve, test, scores, auc = portfolio(xh)
    index = len(st["decisions"])
    objective = st.get("objective", "cash")
    result = dict(xh=xh, **st, curve=curve, auc=auc, questions=QUESTIONS, applicant=None)
    result["objective"] = objective
    result["attempt"] = st.get("attempt", 0)
    if st["threshold"] and index < len(CASES):
        c = CASES[index]
        asked = st["interviews"].get(c.id, [])
        verification = st.get("verified", {}).get(c.id)
        analysis = underwrite(c, float(scores[index]), asked, st["threshold"], objective, verification, st.get("invoice"))
        result["applicant"] = applicant(c, analysis, asked, verification)
    if index == len(CASES):
        result["test"] = test[st["threshold"]]
        result["review"] = [review_row(c, d, st["interviews"].get(c.id, [])) for c, d in zip(CASES, st["decisions"])]
    return result


@router.get("/shiyan/yinhang")
def page():
    return FileResponse(ROOT / "frontend/shiyan/yinhang.html")


@router.get("/api/yinhang/{xh}")
def session(xh: str, request: Request, archive: int | None = None):
    if request.app.state.economy_enabled:
        from ..jingji import career, luyou
        if not request.headers.get(career.HEADER) and archive is None:
            return {'placement_required': True, 'xh':xh}
        with luyou.session(request, write=False) as (conn, owner, _):
            career.require(conn, owner, request, 'E-03')
    path = state_path(xh)
    if archive is not None:
        path = path.with_suffix(f'.attempt-{archive}.json')
        if archive < 0 or not path.exists():
            raise HTTPException(404, '未找到历史柜台记录。')
        return read(path)
    return view(xh, read(path))



@router.post("/api/yinhang/{xh}")
def submit(xh: str, action: Action, request: Request):
    if request.app.state.economy_enabled:
        from ..jingji import career, luyou
        with luyou.session(request, write=False) as (conn, owner, _):
            career.require(conn, owner, request, 'E-03')
    path = state_path(xh)
    with lock:
        st = read(path)
        if action.attempt != st.get("attempt", 0):
            raise HTTPException(409, "此学号已开始新一轮实验，请刷新后继续")
        if action.kind == "restart":
            # 先保留原始签批、调查与处置，重练不覆盖旧卷宗。
            if path.exists():
                archive = path.with_suffix(f'.attempt-{action.attempt}.json')
                if not archive.exists():
                    archive.write_bytes(path.read_bytes())
            st = dict(attempt=action.attempt + 1, threshold=None, interviews={}, decisions=[])
        elif action.kind == 'follow':
            if len(st['decisions']) != len(CASES) or len(action.reason.strip()) < 4:
                raise HTTPException(400, '完成四人回访并说明处置依据。')
            if 'follow' in st:
                raise HTTPException(409, '本期已处理，请刷新回访记录。')
            bad = sum(d['amount']*(1-c.features[3]) for c,d in zip(CASES,st['decisions']) if c.late)
            cost, salvage = {'催收':(.05,.25), '展期':(.10,.30), '重组':(.18,.45)}[action.treatment]
            st['follow'] = dict(treatment=action.treatment, reason=action.reason.strip(),
                                cost=round(bad*cost,3), benefit=round(bad*(salvage-cost),3))
        elif action.kind == "policy":
            if st["threshold"] is not None and (st["threshold"] != action.threshold or st.get("objective", "cash") != action.objective):
                raise HTTPException(409, "本次审批采用已签发的会议规则")
            if st["threshold"] is None:
                st["invoice"] = vehicle_invoice()
            st.update(threshold=action.threshold, objective=action.objective)
        else:
            index = len(st["decisions"])
            if not st["threshold"] or index >= len(CASES) or action.case != CASES[index].id:
                raise HTTPException(409, "柜台进度已变化，请刷新查看")
            case = CASES[index]
            asked = st["interviews"].setdefault(case.id, [])
            if action.kind == "ask":
                if action.question not in asked:
                    if len(asked) >= 3:
                        raise HTTPException(400, "本次面谈的三个问题已问完")
                    asked.append(action.question)
            elif action.kind == "verify":
                if not asked:
                    raise HTTPException(400, "请先与申请人面谈，再查验材料")
                sheet = proof_sheet(case, asked)
                if sheet["id"] != action.document:
                    raise HTTPException(409, "本笔材料已更新，请刷新后核验")
                if sheet["finding"] != action.finding:
                    detail = {"existing": "对照两份材料的账户和观察期。这项数据在模型评分时已经可见。",
                              "support": "注意材料覆盖的期间、义务或收入来源。它补充了原档案中的还款支持。",
                              "risk": "比较借款回单和征信的日期，新负债增加了同期还款压力。"}
                    raise HTTPException(400, detail[sheet["finding"]] + " 请重新选择核验结论。")
                st.setdefault("verified", {})[case.id] = sheet["id"]
            else:
                if not action.decision:
                    raise HTTPException(400, "请选择通过、有条件通过或拒绝")
                if not asked or not action.reason.strip():
                    raise HTTPException(400, "请先面谈，再填写审批依据")
                sheet = proof_sheet(case, asked)
                if st.get("verified", {}).get(case.id) != sheet["id"]:
                    raise HTTPException(400, "请完成当前材料核验后再签批")
                analysis = underwrite(case, float(portfolio(xh)[2][index]), asked, st["threshold"], st.get("objective", "cash"), sheet["id"], st.get("invoice"))
                reason = action.reason.strip()
                if action.basis == "invoice" and not analysis["invoice"]:
                    raise HTTPException(400, "本笔没有车辆付款凭证，请选择本案依据")
                words = "".join(ch.lower() for ch in reason if ch.isalnum())
                if not action.basis or not words or (len(words) > 1 and len(set(words)) == 1):
                    raise HTTPException(400, "请选择本案依据，写明它怎样影响你的决定，例如“负债过高”")
                lend = action.decision != "拒绝"
                exception = (lend != analysis["suggested"] or lend != analysis["economic"] or
                             (lend and analysis["cash_per_unit"] < 0))
                if action.decision == "拒绝" and action.amount or action.decision != "拒绝" and not 0 < action.amount <= analysis["cap"]:
                    raise HTTPException(400, f"拒绝时额度为零，其余签批额度须为 1 至 {analysis['cap']} 万元")
                if action.decision == "有条件通过" and not action.condition.strip():
                    raise HTTPException(400, "请写明放款前要核验的条件")
                st["decisions"].append(dict(case=case.id, decision=action.decision, amount=action.amount,
                    rate=action.rate, months=action.months, reason=action.reason.strip(), condition=action.condition.strip() if action.decision == "有条件通过" else "",
                    analysis=analysis, verification=sheet, basis=action.basis, exception=exception,
                    exception_reason=action.exception_reason.strip() if exception else "",
                    interview=[dict(question=QUESTIONS[q], answer=case.answers[q]) for q in asked]))
        SAVE.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(st, ensure_ascii=False), "utf8")
        tmp.replace(path)
    return view(xh, st)
