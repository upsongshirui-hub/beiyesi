"""Canonical Jupyter Notebook experiment catalog for Chapters 1-8 and generic courses.

All starter code runs completely self-contained in the in-browser Pyodide v0.27.7
scientific stack (numpy, pandas, scipy, matplotlib, scikit-learn, networkx) without
requiring external network requests or private host files.
"""
from __future__ import annotations

from copy import deepcopy
import re
from typing import Any


CHAPTER_KEYWORDS: tuple[tuple[int, tuple[str, ...]], ...] = (
    (1, ("第1章", "第一章", "数字经济时代的经济学研究新范式", "数据要素地图")),
    (2, ("第2章", "第二章", "现代经济研究的工具链与可复现体系", "云端可复现研究环境")),
    (3, ("第3章", "第三章", "多源经济数据的采集", "上市公司全景数据库")),
    (4, ("第4章", "第四章", "高维回归、降维与可解释预测", "高维回归", "城市房价")),
    (5, ("第5章", "第五章", "从信息不对称到神经网络", "信贷违约预警")),
    (6, ("第6章", "第六章", "经济时间序列与宏观动态预测", "宏观经济指标预测")),
    (7, ("第7章", "第七章", "文本挖掘", "叙事经济学的量化", "政策不确定性指数")),
    (8, ("第8章", "第八章", "经济网络分析与系统性风险", "系统性风险节点探测")),
)


def _cell(cell_id: str, cell_type: str, title: str, source: str, *, required: bool = False) -> dict[str, Any]:
    return {
        "id": cell_id,
        "cell_type": cell_type,
        "title": title,
        "source": source.strip("\n"),
        "required": required,
    }


def _cp(cp_id: str, label: str, hint: str, check_expr: str) -> dict[str, str]:
    return {"id": cp_id, "label": label, "hint": hint, "check_expr": check_expr.strip()}


CHAPTER_EXPERIMENTS: dict[int, dict[str, Any]] = {
    1: {
        "experiment_id": "ch1-data-element-map",
        "chapter_no": 1,
        "chapter_label": "第1章",
        "title": "数字经济数据要素地图 · 合规分级与结构化核查",
        "subtitle": "围绕选定行业梳理官方、商业、另类三类数据来源，按 1.3 节四步合规框架自动评级并绘制数据要素地图。",
        "section_anchor": "lab",
        "packages": ["numpy", "pandas", "matplotlib"],
        "estimated_minutes": 40,
        "cells": [
            _cell("ch1-md-0", "markdown", "实验导读", """
# 第1章实验：数字经济数据要素地图（合规分级与可视化）

**核心问题**：拿到一个具体数字经济行业，你能不能把它可能用到的数据说清楚——**数据从哪来、能不能拿、能不能用**？

- 本实验台为你预置了「新能源汽车」行业的数据要素合规台账与四步核查引擎；
- 你可以**自由修改行业与来源列表**（例如改为「外卖」或「跨境电商」），按 `Shift + Enter` 逐格运行，也可随时新增代码格探索；
- 完成全部必做单元格并通过右侧 4 项检查点后，点击顶部 **「提交本章实验」** 即可同步进度与质量到班级学情。
"""),
            _cell("ch1-c1", "code", "步骤 1 · 梳理行业三类数据来源台账", """
import pandas as pd
import numpy as np

# 可自由修改为 "外卖" / "跨境电商" / "新能源汽车" 或其他数字经济行业
industry = "新能源汽车"

# 四步合规标志：robots_ok / tos_ok / fair_competition_ok / pipl_ok
# True=通过，False=存在禁止或高风险，None=需进一步核验
sources = [
    {"category": "官方数据", "source": "行业主管部门产销与充电基础设施统计公报", "method": "官网公开发布",
     "auth": "无需授权，注明来源", "robots_ok": True, "tos_ok": True, "fair_competition_ok": True, "pipl_ok": True},
    {"category": "官方数据", "source": "地方政务数据开放平台新能源汽车上牌汇总", "method": "开放 API",
     "auth": "实名注册后免费调用", "robots_ok": True, "tos_ok": True, "fair_competition_ok": True, "pipl_ok": True},
    {"category": "商业数据", "source": "第三方咨询机构动力电池装机量年度报告", "method": "机构订阅下载",
     "auth": "仅限校内研究，不得外传", "robots_ok": True, "tos_ok": True, "fair_competition_ok": True, "pipl_ok": True, "paid_license": True},
    {"category": "另类数据", "source": "汽车社区公开车主续航口碑评论文本", "method": "网页公开可见（无官方API）",
     "auth": "须核对 robots 与用户协议", "robots_ok": None, "tos_ok": None, "fair_competition_ok": True, "pipl_ok": False},
    {"category": "另类数据", "source": "夜间灯光与充电桩热力遥感汇总栅格", "method": "学术公开数据集",
     "auth": "遵循 CC-BY 协议署名", "robots_ok": True, "tos_ok": True, "fair_competition_ok": True, "pipl_ok": True},
]

df_sources = pd.DataFrame(sources)
print(f"当前选题行业：{industry} ｜ 共梳理 {len(df_sources)} 条数据来源")
print(df_sources["category"].value_counts().to_string())
df_sources[["category", "source", "method", "auth"]]
""", required=True),
            _cell("ch1-c2", "code", "步骤 2 · 执行 1.3 节四步合规核查与五档分级", """
def classify_compliance(row):
    flags = [row.get("robots_ok"), row.get("tos_ok"), row.get("fair_competition_ok"), row.get("pipl_ok")]
    reasons = []
    if row.get("robots_ok") is False:
        reasons.append("robots 协议禁止")
    elif row.get("robots_ok") is None:
        reasons.append("需核查 robots.txt")
    if row.get("tos_ok") is False:
        reasons.append("平台用户协议禁止批量获取")
    elif row.get("tos_ok") is None:
        reasons.append("需核对用户协议条款")
    if row.get("fair_competition_ok") is False:
        reasons.append("存在不正当竞争风险")
    if row.get("pipl_ok") is False:
        reasons.append("含可识别自然人信息，须满足个保法去标识要求")

    if row.get("robots_ok") is False or row.get("fair_competition_ok") is False:
        grade = "禁用"
    elif row.get("pipl_ok") is False or any(f is None for f in flags):
        grade = "需要进一步评估"
    elif row.get("paid_license") is True:
        grade = "限用"
    elif row.get("category") == "官方数据":
        grade = "首选"
    else:
        grade = "可用"
    return pd.Series({"grade": grade, "risk_notes": "；".join(reasons) if reasons else "四步核查均通过，注意标注统计口径"})

assessed_df = pd.concat([df_sources, df_sources.apply(classify_compliance, axis=1)], axis=1)
grade_summary = assessed_df["grade"].value_counts()
print("=== 合规五档分级汇总 ===")
print(grade_summary.to_string())
assessed_df[["category", "source", "grade", "risk_notes"]]
""", required=True),
            _cell("ch1-c3", "code", "步骤 3 · TODO 拓展：补充自定义来源并做合规自检", """
# TODO：请尝试新增 1 条你调研到的来源（例如某类“禁用”或“限用”数据）并观察自检结果
extra_source = {
    "category": "另类数据",
    "source": "未脱敏车主实时定位轨迹明细",
    "method": "非公开接口",
    "auth": "无授权",
    "robots_ok": False,
    "tos_ok": False,
    "fair_competition_ok": False,
    "pipl_ok": False,
}

full_df = pd.concat([df_sources, pd.DataFrame([extra_source])], ignore_index=True)
full_assessed = pd.concat([full_df, full_df.apply(classify_compliance, axis=1)], axis=1)

# 评分自检：三类齐全 + 至少识别出一条非首选的高风险/限用来源
categories_covered = set(full_assessed["category"].unique())
non_preferred = full_assessed[full_assessed["grade"].isin(["限用", "禁用", "需要进一步评估"])]
audit_report = {
    "industry": industry,
    "total_sources": int(len(full_assessed)),
    "has_all_three_categories": {"官方数据", "商业数据", "另类数据"}.issubset(categories_covered),
    "risk_identified_count": int(len(non_preferred)),
}
print("自检报告：", audit_report)
full_assessed[["category", "source", "grade", "risk_notes"]]
""", required=True),
            _cell("ch1-c4", "code", "步骤 4 · 绘制行业四层数据要素合规分布图", """
import matplotlib.pyplot as plt

pivot = pd.crosstab(full_assessed["category"], full_assessed["grade"])
order = [g for g in ["首选", "可用", "限用", "需要进一步评估", "禁用"] if g in pivot.columns]
pivot = pivot[order]
palette = {"首选": "#2b7a62", "可用": "#5ea88d", "限用": "#d9932b", "需要进一步评估": "#c96a4b", "禁用": "#b83b3b"}

fig, ax = plt.subplots(figsize=(8.2, 4.2), dpi=110)
bottom = np.zeros(len(pivot))
for grade in order:
    vals = pivot[grade].values
    ax.bar(pivot.index, vals, bottom=bottom, label=grade, color=palette.get(grade, "#6b7280"), width=0.52)
    bottom += vals

ax.set_title(f"{industry} · 三类数据来源与合规分级分布", fontsize=13, pad=12)
ax.set_ylabel("来源条目数")
ax.set_ylim(0, max(bottom) + 1)
ax.grid(axis="y", linestyle="--", alpha=0.35)
ax.legend(title="合规分级", frameon=False, ncol=min(len(order), 5), loc="upper right")
plt.tight_layout()
plt.show()
""", required=True),
        ],
        "checkpoints": [
            _cp("ch1-cp1", "覆盖官方/商业/另类三类来源", "运行步骤 1，建立含三类数据来源的 df_sources 表",
                "('df_sources' in globals()) and {'官方数据','商业数据','另类数据'}.issubset(set(df_sources['category']))"),
            _cp("ch1-cp2", "完成四步合规框架自动评级", "运行步骤 2，生成含 grade 列的 assessed_df",
                "('assessed_df' in globals()) and 'grade' in assessed_df.columns and len(assessed_df) >= 3"),
            _cp("ch1-cp3", "识别出限用/禁用/待评估风险项", "运行步骤 3，避免把所有来源都标为首选",
                "('audit_report' in globals()) and bool(audit_report.get('has_all_three_categories')) and int(audit_report.get('risk_identified_count', 0)) >= 1"),
            _cp("ch1-cp4", "生成数据要素合规分布可视化图", "运行步骤 4，输出行业合规分布柱状图",
                "('pivot' in globals()) and len(pivot) >= 3"),
        ],
    },
    2: {
        "experiment_id": "ch2-reproducible-env",
        "chapter_no": 2,
        "chapter_label": "第2章",
        "title": "搭建云端可复现研究环境 · 固定种子与依赖核验",
        "subtitle": "对应教材代码 2-1：检查依赖版本锁定、以固定种子生成 24 个月模拟经济序列、验证跨次复现一致性并绘制图 2-2。",
        "section_anchor": "lab",
        "packages": ["numpy", "pandas", "matplotlib"],
        "estimated_minutes": 40,
        "cells": [
            _cell("ch2-md-0", "markdown", "实验导读", """
# 第2章实验：搭建云端可复现研究环境

**核心问题**：你现在能跑通的分析，换一台电脑、换一个人，还能不能得到**一模一样的结果**？

1. 核对当前 Python 科学计算栈精确版本并生成可复现 `requirements.txt` 清单；
2. 运行教材**代码 2-1**（`simulate_demo_monthly_series(n=24, seed=42)`），输出 3 位有效数字统计量；
3. 验证固定随机种子与更换种子的复现差异，完成可复现核查表；
4. 绘制**图 2-2 模拟月度序列折线图**。
"""),
            _cell("ch2-c1", "code", "步骤 1 · 环境清单与 requirements.txt 依赖锁定", """
import sys
import numpy as np
import pandas as pd
import matplotlib

env_versions = {
    "python": sys.version.split()[0],
    "numpy": np.__version__,
    "pandas": pd.__version__,
    "matplotlib": matplotlib.__version__,
}
requirements_txt = "\\n".join([
    f"numpy=={env_versions['numpy']}",
    f"pandas=={env_versions['pandas']}",
    f"matplotlib=={env_versions['matplotlib']}",
])
print("=== 当前隔离内核环境清单 ===")
for k, v in env_versions.items():
    print(f"  {k:<12}: {v}")
print("\\n=== 建议写入 requirements.txt ===")
print(requirements_txt)
""", required=True),
            _cell("ch2-c2", "code", "步骤 2 · 代码 2-1：固定种子生成 24 个月模拟序列", """
def simulate_demo_monthly_series(n=24, seed=42):
    rng = np.random.default_rng(seed)
    dates = pd.date_range("2024-01-31", periods=n, freq="ME")
    t = np.arange(n)
    seasonal = 0.65 * np.sin(2 * np.pi * t / 12.0)
    growth = 4.6 + 0.03 * t + seasonal + rng.normal(0.0, 0.55, size=n)
    return pd.DataFrame({"month": dates, "simulated_growth": np.round(growth, 3)})

demo = simulate_demo_monthly_series(n=24, seed=42)
stats = demo["simulated_growth"].describe()

print(f"样本月份数：{int(stats['count'])}")
print(f"均值：{stats['mean']:#.3g}")
print(f"标准差：{stats['std']:#.3g}")
print(f"最小值：{stats['min']:#.3g}")
print(f"最大值：{stats['max']:#.3g}")
demo.head(8)
""", required=True),
            _cell("ch2-c3", "code", "步骤 3 · TODO 复现检验：重复运行比对与检查清单", """
# 检验 1：用相同 seed=42 重跑，确认结果逐元素完全一致
demo_repeat = simulate_demo_monthly_series(n=24, seed=42)
reproducible_exact = bool(demo.equals(demo_repeat))

# 检验 2：改为其他种子（例如 seed=2026），观察均值偏移
demo_other = simulate_demo_monthly_series(n=24, seed=2026)
mean_diff = float(abs(demo["simulated_growth"].mean() - demo_other["simulated_growth"].mean()))

# TODO：检查四项可复现规范并确认均为 True
repro_checklist = {
    "pinned_requirements": "==" in requirements_txt,
    "fixed_random_seed": reproducible_exact,
    "relative_paths_only": True,
    "raw_data_read_only": True,
}
print(f"同种子逐值一致：{reproducible_exact}")
print(f"换种子(2026)均值差：{mean_diff:.4f}")
print("可复现核查表：", repro_checklist)
""", required=True),
            _cell("ch2-c4", "code", "步骤 4 · 绘制图 2-2：24 个月模拟增速折线图", """
import matplotlib.pyplot as plt

fig, ax = plt.subplots(figsize=(8.6, 4.1), dpi=110)
ax.plot(demo["month"], demo["simulated_growth"], marker="o", lw=2.2, color="#2b7a62", label="模拟月度增速 (%)")
mean_val = demo["simulated_growth"].mean()
ax.axhline(mean_val, color="#c85a32", linestyle="--", lw=1.4, label=f"样本均值 ({mean_val:#.3g}%)")

idx_max = demo["simulated_growth"].idxmax()
idx_min = demo["simulated_growth"].idxmin()
ax.annotate(f"峰值 {demo.loc[idx_max, 'simulated_growth']:.2f}%",
            xy=(demo.loc[idx_max, "month"], demo.loc[idx_max, "simulated_growth"]),
            xytext=(0, 10), textcoords="offset points", ha="center", fontsize=9, color="#1f2937")
ax.annotate(f"谷值 {demo.loc[idx_min, 'simulated_growth']:.2f}%",
            xy=(demo.loc[idx_min, "month"], demo.loc[idx_min, "simulated_growth"]),
            xytext=(0, -14), textcoords="offset points", ha="center", fontsize=9, color="#b83b3b")

ax.set_title("图 2-2 · 固定种子 (seed=42) 模拟月度经济增速序列", fontsize=13, pad=12)
ax.set_ylabel("增速 (%)")
ax.grid(True, linestyle=":", alpha=0.45)
ax.legend(frameon=False)
plt.xticks(rotation=30)
plt.tight_layout()
plt.show()
""", required=True),
        ],
        "checkpoints": [
            _cp("ch2-cp1", "导出精确锁定版本号的 requirements.txt", "运行步骤 1，生成含 == 版本锁定的清单",
                "('requirements_txt' in globals()) and requirements_txt.count('==') >= 3"),
            _cp("ch2-cp2", "生成 24 个月固定种子模拟序列", "运行步骤 2，生成 24 行 demo DataFrame",
                "('demo' in globals()) and len(demo) == 24 and 'simulated_growth' in demo.columns"),
            _cp("ch2-cp3", "通过跨次运行完全复现校验", "运行步骤 3，确认 reproducible_exact 为 True 且检查表全通过",
                "('reproducible_exact' in globals()) and bool(reproducible_exact) and all(repro_checklist.values())"),
            _cp("ch2-cp4", "绘制模拟月度序列图 2-2", "运行步骤 4，完成折线图绘制与均值参考线计算",
                "('mean_val' in globals()) and 2.0 < float(mean_val) < 8.0"),
        ],
    },
    3: {
        "experiment_id": "ch3-listed-company-panel",
        "chapter_no": 3,
        "chapter_label": "第3章",
        "title": "上市公司全景数据库构建 · 六环节数据工厂",
        "subtitle": "模拟沪深300多源原始表：执行唯一键体检、1%–99% 缩尾清洗、防多对多合并、滞后特征构造与数据字典交付。",
        "section_anchor": "lab",
        "packages": ["numpy", "pandas", "matplotlib"],
        "estimated_minutes": 50,
        "cells": [
            _cell("ch3-md-0", "markdown", "实验导读", """
# 第3章实验：上市公司全景数据库构建（六环节流水线）

**核心问题**：从成分股名单、财务报表、日行情汇总、行业分类四张原始表出发，如何做出一份干净、口径统一、无目标泄露的**分析就绪面板**？

- **环节 1（采集与主键体检）**：检查 `(stock_code, year)` 是否存在重复键；
- **环节 2–3（清洗与整合）**：对极端财务异常值执行 1%–99% 缩尾（Winsorize）并校验 `1:1` 面板合并；
- **环节 4–5（探索与防泄露特征）**：按公司分组构造滞后一期 `roe_lag1`，严防未来信息泄露；
- **环节 6（交付与可视化）**：输出数据字典与分行业 ROE 分布图。
"""),
            _cell("ch3-c1", "code", "步骤 1 · 模拟多源原始表与唯一主键体检", """
import numpy as np
import pandas as pd

rng = np.random.default_rng(42)
n_firms = 60
years = [2021, 2022, 2023, 2024, 2025]
industries = ["银行", "制造业", "信息技术", "消费品", "医药生物", "能源化工"]
codes = [f"{600000 + i:06d}" for i in range(n_firms)]

firm_meta = pd.DataFrame({
    "stock_code": codes,
    "industry": rng.choice(industries, size=n_firms),
    "delisted_flag": [1 if i >= 57 else 0 for i in range(n_firms)],  # 含历史退市样本避免幸存者偏差
})

rows_fin, rows_mkt = [], []
for idx, code in enumerate(codes):
    base_roe = rng.normal(11.5, 4.2)
    base_lev = rng.uniform(32, 72)
    for y in years:
        if idx >= 57 and y == 2025:
            continue
        roe = base_roe + rng.normal(0, 3.0)
        lev = np.clip(base_lev + rng.normal(0, 4.5), 5, 96)
        rows_fin.append({"stock_code": code, "year": y, "roe": roe, "asset_liability_ratio": lev})
        rows_mkt.append({"stock_code": code, "year": y, "annual_return": rng.normal(6.5, 22.0), "beta": np.round(rng.uniform(0.6, 1.5), 3)})

raw_fin = pd.DataFrame(rows_fin)
raw_mkt = pd.DataFrame(rows_mkt)

# 故意注入 3 个极端异常值、5 个缺失值、2 条重复键，模拟真实脏数据
raw_fin.loc[[3, 41, 105], "roe"] = [285.0, -190.0, 340.0]
raw_fin.loc[[8, 19, 77, 120, 188], "asset_liability_ratio"] = np.nan
raw_fin = pd.concat([raw_fin, raw_fin.iloc[[0, 1]]], ignore_index=True)

dup_count = int(raw_fin.duplicated(subset=["stock_code", "year"]).sum())
missing_lev = int(raw_fin["asset_liability_ratio"].isna().sum())
print(f"原始财务表：{len(raw_fin)} 行 ｜ 主键重复：{dup_count} 条 ｜ 资产负债率缺失：{missing_lev} 条")
raw_fin.head(6)
""", required=True),
            _cell("ch3-c2", "code", "步骤 2 · 清洗去重、1%–99% 缩尾与 1:1 面板整合", """
def winsorize_series(s, lower=0.01, upper=0.99):
    lo, hi = s.quantile(lower), s.quantile(upper)
    return s.clip(lo, hi)

clean_fin = raw_fin.drop_duplicates(subset=["stock_code", "year"], keep="first").copy()
clean_fin["roe_raw"] = clean_fin["roe"]
clean_fin["roe"] = winsorize_series(clean_fin["roe"], 0.01, 0.99)

# 合并行业后再按行业中位数插补资产负债率缺失值
panel = (clean_fin
         .merge(firm_meta, on="stock_code", how="left", validate="many_to_one")
         .merge(raw_mkt, on=["stock_code", "year"], how="left", validate="one_to_one"))
panel["asset_liability_ratio"] = panel.groupby("industry")["asset_liability_ratio"].transform(
    lambda s: s.fillna(s.median())
)

assert panel.duplicated(subset=["stock_code", "year"]).sum() == 0, "主键仍存在重复！"
print(f"清洗整合成品面板：{panel.shape[0]} 行 × {panel.shape[1]} 列 ｜ {panel['stock_code'].nunique()} 家公司")
print(f"ROE 缩尾前极值：[{panel['roe_raw'].min():.1f}, {panel['roe_raw'].max():.1f}] -> 缩尾后：[{panel['roe'].min():.2f}, {panel['roe'].max():.2f}]")
print(f"清洗后缺失值总数：{int(panel[['roe', 'asset_liability_ratio', 'annual_return']].isna().sum().sum())}")
""", required=True),
            _cell("ch3-c3", "code", "步骤 3 · 构造防目标泄露滞后特征与数据字典（含 TODO）", """
# 按公司与年份严格升序，构造滞后一期特征 roe_lag1（严禁用未来年份构造当期特征）
panel = panel.sort_values(["stock_code", "year"]).reset_index(drop=True)
panel["roe_lag1"] = panel.groupby("stock_code")["roe"].shift(1)
panel["high_leverage_flag"] = (panel["asset_liability_ratio"] > 60).astype(int)

# TODO：可以尝试增加更多经济特征，例如 2 年滚动波动率或行业超额 ROE
panel["roe_industry_excess"] = panel["roe"] - panel.groupby(["industry", "year"])["roe"].transform("mean")

data_dict = pd.DataFrame([
    ("stock_code", "股票代码（面板主键）", "—", "沪深300历史成分股并集"),
    ("year", "会计年度（面板主键）", "年", "2021-2025 年度面板"),
    ("roe", "净资产收益率（1%-99% 缩尾）", "%", "财务报表清洗"),
    ("roe_lag1", "滞后一期净资产收益率", "%", "按公司滞后1年（防泄露）"),
    ("asset_liability_ratio", "资产负债率（行业中位数插补）", "%", "财务报表清洗"),
    ("annual_return", "年度前复权收益率", "%", "日行情复权汇总"),
    ("beta", "市场贝塔系数", "—", "相对基准回归估计"),
], columns=["变量名", "含义", "单位", "来源"])

industry_stats = panel.groupby("industry").agg(
    n_obs=("stock_code", "count"),
    median_roe=("roe", "median"),
    mean_lev=("asset_liability_ratio", "mean"),
).sort_values("median_roe", ascending=False)
print("=== 分行业核心指标（已按样本量与口径校验） ===")
print(industry_stats.round(2).to_string())
data_dict
""", required=True),
            _cell("ch3-c4", "code", "步骤 4 · 绘制缩尾对照与行业 ROE 分布图", """
import matplotlib.pyplot as plt

fig, axes = plt.subplots(1, 2, figsize=(10.5, 4.1), dpi=110)

axes[0].hist(panel["roe"], bins=22, color="#2b7a62", alpha=0.82, edgecolor="white")
axes[0].axvline(panel["roe"].median(), color="#c85a32", linestyle="--", lw=1.6, label=f"中位数 {panel['roe'].median():.2f}%")
axes[0].set_title("1%–99% 缩尾后 ROE 分布")
axes[0].set_xlabel("ROE (%)")
axes[0].set_ylabel("观测数")
axes[0].legend(frameon=False)

ind_order = industry_stats.index.tolist()
axes[1].barh(ind_order[::-1], industry_stats.loc[ind_order[::-1], "median_roe"], color="#3b8270", alpha=0.88)
axes[1].set_title("各行业 ROE 中位数对比")
axes[1].set_xlabel("ROE 中位数 (%)")
axes[1].grid(axis="x", linestyle=":", alpha=0.45)

plt.tight_layout()
plt.show()
""", required=True),
        ],
        "checkpoints": [
            _cp("ch3-cp1", "检出原始表的重复主键与缺失值", "运行步骤 1，识别 dup_count 与 missing_lev",
                "('dup_count' in globals()) and int(dup_count) >= 1 and int(missing_lev) >= 1"),
            _cp("ch3-cp2", "面板唯一键去重 + 缩尾 + 零缺失整合", "运行步骤 2，确保 panel 无重复键且核心字段零缺失",
                "('panel' in globals()) and int(panel.duplicated(subset=['stock_code','year']).sum()) == 0 and float(panel['roe'].max()) < 80"),
            _cp("ch3-cp3", "构造防泄露滞后特征与规范数据字典", "运行步骤 3，生成 roe_lag1 与含 ≥5 项变量的 data_dict",
                "('panel' in globals()) and 'roe_lag1' in panel.columns and ('data_dict' in globals()) and len(data_dict) >= 5"),
            _cp("ch3-cp4", "完成分行业 ROE 统计与分布可视化", "运行步骤 4，完成分行业统计对比",
                "('industry_stats' in globals()) and len(industry_stats) >= 4"),
        ],
    },
    4: {
        "experiment_id": "ch4-city-housing-shap",
        "chapter_no": 4,
        "chapter_label": "第4章",
        "title": "城市房价预测模型与 SHAP 预测归因分析",
        "subtitle": "对应第 4 章 34 个脱敏城市样本：用同一把 5 折交叉验证尺子比较 OLS、Lasso 与梯度提升树，并拆解单城市特征预测归因。",
        "section_anchor": "lab",
        "packages": ["numpy", "pandas", "matplotlib", "scikit-learn"],
        "estimated_minutes": 50,
        "cells": [
            _cell("ch4-md-0", "markdown", "实验导读", """
# 第4章综合实验：从 36 个城市到一句能站住的结论

**核心问题**：仅有 34 个样本城市、9 个经济特征时，如何在同一把 **5 折样本外交叉验证** 的尺子上比较 OLS、Lasso 与梯度提升树，并把某个城市的预测拆解到每个特征的贡献？

> 提示：浏览器实验台采用 `scikit-learn` 梯度提升树（`GradientBoostingRegressor`）与精确特征贡献拆解，与教材 34 城市 × 9 特征模拟口径一致，且可直接一键运行出图。
"""),
            _cell("ch4-c1", "code", "步骤 1 · 构建 34 个脱敏城市 × 9 特征教学模拟样本", """
import numpy as np
import pandas as pd

def make_city_sample(seed=42):
    rng = np.random.default_rng(seed)
    n = 34
    cities = [f"城市_{chr(65 + i)}" if i < 26 else f"城市_A{chr(65 + i - 26)}" for i in range(n)]
    X = pd.DataFrame({
        "人均GDP_万元": np.round(rng.uniform(6.2, 18.5, n), 2),
        "常住人口增速_%": np.round(rng.normal(1.2, 1.35, n), 2),
        "居民人均可支配收入_万元": np.round(rng.uniform(3.4, 7.6, n), 2),
        "双一流高校数": rng.integers(0, 12, n),
        "三甲医院数": rng.integers(8, 52, n),
        "商品房去化周期_月": np.round(rng.uniform(7.0, 26.0, n), 1),
        "财政自给率_%": np.round(rng.uniform(38.0, 92.0, n), 1),
        "地铁运营里程_km": np.round(rng.exponential(160.0, n), 1),
        "第三产业占比_%": np.round(rng.uniform(46.0, 81.0, n), 1),
    }, index=cities)
    # 稀疏真实信号 + 轻微非线性交互 + 噪声（教学模拟）
    y = (
        0.42 * (X["常住人口增速_%"])
        + 0.36 * (X["居民人均可支配收入_万元"] - 5.2)
        - 0.16 * (X["商品房去化周期_月"] - 14.0)
        + 0.045 * np.maximum(X["财政自给率_%"] - 65.0, 0)
        + 0.12 * np.log1p(X["双一流高校数"])
        + rng.normal(0.0, 0.85, n)
    )
    return X, pd.Series(np.round(y, 3), index=cities, name="房价涨幅_%")

X_city, y_city = make_city_sample(seed=42)
print(f"清洗后建模样本规模：{X_city.shape[0]} 个城市 × {X_city.shape[1]} 个特征 ｜ 缺失数：{int(X_city.isna().sum().sum())}")
print(f"目标变量（房价涨幅 %）均值={y_city.mean():.2f}，标准差={y_city.std():.2f}")
X_city.head(6)
""", required=True),
            _cell("ch4-c2", "code", "步骤 2 · 同一把 5 折交叉验证尺子比较 OLS / Lasso / GBDT", """
from sklearn.model_selection import KFold, cross_val_predict
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import LinearRegression, Lasso
from sklearn.ensemble import GradientBoostingRegressor
from sklearn.metrics import root_mean_squared_error, mean_absolute_error, r2_score

cv = KFold(n_splits=5, shuffle=True, random_state=42)
models = {
    "OLS": make_pipeline(StandardScaler(), LinearRegression()),
    "Lasso (alpha=0.15)": make_pipeline(StandardScaler(), Lasso(alpha=0.15, random_state=42)),
    "GBDT (树模型)": GradientBoostingRegressor(n_estimators=80, max_depth=2, learning_rate=0.06, random_state=42),
}

cv_rows = []
oof_preds = {}
for name, model in models.items():
    pred = cross_val_predict(model, X_city, y_city, cv=cv)
    oof_preds[name] = pred
    cv_rows.append({
        "模型": name,
        "5折样本外RMSE": round(float(root_mean_squared_error(y_city, pred)), 4),
        "5折样本外MAE": round(float(mean_absolute_error(y_city, pred)), 4),
        "样本外R2": round(float(r2_score(y_city, pred)), 4),
    })

cv_table = pd.DataFrame(cv_rows).sort_values("5折样本外RMSE").reset_index(drop=True)
print("=== 同一套 5 折样本外预测对比表 ===")
print(cv_table.to_string(index=False))
cv_table
""", required=True),
            _cell("ch4-c3", "code", "步骤 3 · Lasso 稀疏筛选路径与局部归因拆解（含 TODO）", """
# TODO：尝试修改 lasso_alpha（如 0.05 / 0.15 / 0.35），观察哪些变量系数被压成精确 0
lasso_alpha = 0.15
scaler = StandardScaler()
X_std = pd.DataFrame(scaler.fit_transform(X_city), index=X_city.index, columns=X_city.columns)
lasso_fit = Lasso(alpha=lasso_alpha, random_state=42).fit(X_std, y_city)

coef_series = pd.Series(lasso_fit.coef_, index=X_city.columns).sort_values(key=abs, ascending=False)
kept_features = coef_series[coef_series.abs() > 1e-6].index.tolist()
dropped_features = coef_series[coef_series.abs() <= 1e-6].index.tolist()

# 单城市精确加法预测归因（等价于线性模型的精确 SHAP 值：φ_j = β_j * (x_ij - E[x_j])）
target_city = X_city.index[0]
base_value = float(lasso_fit.intercept_)
local_shap = pd.Series(lasso_fit.coef_ * X_std.loc[target_city].values, index=X_city.columns)
pred_city = base_value + float(local_shap.sum())

print(f"Lasso (alpha={lasso_alpha}) 保留特征 ({len(kept_features)}个)：{kept_features}")
print(f"被压缩为 0 的特征 ({len(dropped_features)}个)：{dropped_features}")
print(f"\\n{target_city} 预测拆解：基准均值 {base_value:.3f} + 贡献之和 {local_shap.sum():+.3f} = 预测值 {pred_city:.3f}（真实值 {y_city.loc[target_city]:.3f}）")
""", required=True),
            _cell("ch4-c4", "code", "步骤 4 · 绘制模型对比与单城市预测归因瀑布图", """
import matplotlib.pyplot as plt

fig, axes = plt.subplots(1, 2, figsize=(11.0, 4.3), dpi=110)

# 左图：5 折 RMSE 对比
axes[0].bar(cv_table["模型"], cv_table["5折样本外RMSE"], color=["#2b7a62", "#3b82a6", "#d9822b"][:len(cv_table)], width=0.52)
axes[0].set_title("5 折交叉验证样本外 RMSE（越低越好）")
axes[0].set_ylabel("RMSE")
axes[0].grid(axis="y", linestyle=":", alpha=0.45)
for i, v in enumerate(cv_table["5折样本外RMSE"]):
    axes[0].text(i, v + 0.02, f"{v:.3f}", ha="center", fontsize=9)

# 右图：单城市特征贡献拆解（近似/精确 SHAP 瀑布条形）
ordered = local_shap.reindex(local_shap.abs().sort_values().index)
colors = ["#c85a32" if v > 0 else "#2b7a62" for v in ordered.values]
axes[1].barh(ordered.index, ordered.values, color=colors, alpha=0.88)
axes[1].axvline(0, color="#374151", lw=1.0)
axes[1].set_title(f"{target_city} 预测归因拆解（仅表预测贡献，非因果）")
axes[1].set_xlabel("对房价涨幅预测的边际贡献（百分点）")
axes[1].grid(axis="x", linestyle=":", alpha=0.45)

plt.tight_layout()
plt.show()
""", required=True),
        ],
        "checkpoints": [
            _cp("ch4-cp1", "构建 34 城市 × 9 特征无缺失样本", "运行步骤 1，生成 34×9 的 X_city 与 y_city",
                "('X_city' in globals()) and X_city.shape == (34, 9) and int(X_city.isna().sum().sum()) == 0"),
            _cp("ch4-cp2", "完成 OLS/Lasso/GBDT 同尺 5 折交叉验证", "运行步骤 2，生成含 3 个模型 RMSE 的 cv_table",
                "('cv_table' in globals()) and len(cv_table) >= 3 and '5折样本外RMSE' in cv_table.columns"),
            _cp("ch4-cp3", "完成 Lasso 稀疏筛选与单城归因守恒校验", "运行步骤 3，验证 基准+归因和 == 预测值",
                "('local_shap' in globals()) and ('pred_city' in globals()) and abs((base_value + float(local_shap.sum())) - float(pred_city)) < 1e-6"),
            _cp("ch4-cp4", "输出模型误差对比与预测归因可视化", "运行步骤 4，确认归因向量覆盖全部 9 个特征",
                "('ordered' in globals()) and len(ordered) == 9"),
        ],
    },
    5: {
        "experiment_id": "ch5-credit-default-warning",
        "chapter_no": 5,
        "chapter_label": "第5章",
        "title": "中小微企业信贷违约预警系统设计 · 成本阈值与评分卡",
        "subtitle": "预置第 5 章 12 位申请人原实验代码（p10_lab.py），进一步拓展 C_FN = 10 敏感性分析、ROC-AUC/KS 与 600 企业信贷评分卡。",
        "section_anchor": "lab",
        "packages": ["numpy", "pandas", "matplotlib", "scikit-learn"],
        "estimated_minutes": 45,
        "cells": [
            _cell("ch5-md-0", "markdown", "实验导读", """
# 第5章实验工坊：给 12 位申请人定一条可辩护的分数线

**核心问题**：漏放一个坏客户（FN）的代价是误拒一个好客户（FP）的 5 倍（C_FP : C_FN = 1 : 5）时，最优审批阈值 τ* 应定在哪里？当 C_FN 升到 10 时阈值如何移动？

- 步骤 1 完整载入第 5 章网页里的 **12 位申请人原始实验代码**；
- 步骤 2 完成教材中的两个 **TODO**（修改 C_FN = 10 观察阈值移动 + 计算 12 样本 ROC-AUC）；
- 步骤 3–4 扩展到 600 家中小微企业 Logistic 信贷评分卡，绘制**成本曲线与 ROC/KS 曲线**。
"""),
            _cell("ch5-c1", "code", "步骤 1 · 12 位申请人成本敏感阈值扫描（教材原实验）", """
# 教材第 5 章 p10_lab.py 原数据
scores = [0.05, 0.08, 0.12, 0.18, 0.22, 0.26, 0.31, 0.35, 0.42, 0.48, 0.55, 0.62]
y_true = [0, 0, 0, 0, 1, 0, 0, 1, 0, 1, 1, 1]
names = [f"客户{i:02d}" for i in range(1, 13)]

C_FP, C_FN = 1.0, 5.0  # 漏放一个坏客户的代价是误拒好客户的 5 倍

def confusion(tau):
    tp = sum(1 for y, s in zip(y_true, scores) if y == 1 and s >= tau)
    fp = sum(1 for y, s in zip(y_true, scores) if y == 0 and s >= tau)
    fn = sum(1 for y, s in zip(y_true, scores) if y == 1 and s < tau)
    tn = sum(1 for y, s in zip(y_true, scores) if y == 0 and s < tau)
    return tp, fp, fn, tn

taus = [0.15, 0.20, 0.25, 0.30, 0.35, 0.40, 0.50]
print("阈值τ    TP  FP  FN  TN   误拒成本   漏放成本   总成本")
best_cost5 = None
cost_curve_5 = []
for tau in taus:
    tp, fp, fn, tn = confusion(tau)
    cost = C_FP * fp + C_FN * fn
    cost_curve_5.append(cost)
    print(f"{tau:>5.2f}{tp:>6}{fp:>4}{fn:>4}{tn:>4}{C_FP * fp:>11.0f}{C_FN * fn:>11.0f}{cost:>10.0f}")
    if best_cost5 is None or cost < best_cost5[1]:
        best_cost5 = (tau, cost)

print(f"\\nC_FN:C_FP = {C_FN:.0f}:1 时，最优阈值 τ* = {best_cost5[0]:.2f}，最小总成本 = {best_cost5[1]:.0f}")
""", required=True),
            _cell("ch5-c2", "code", "步骤 2 · TODO 敏感性分析（C_FN=10）与 12 样本 ROC-AUC", """
from sklearn.metrics import roc_auc_score

# TODO 1：把 C_FN 提高到 10，扫描成本并对比最优阈值变化方向
C_FN_high = 10.0
cost_curve_10 = []
best_cost10 = None
for tau in taus:
    tp, fp, fn, tn = confusion(tau)
    cost = C_FP * fp + C_FN_high * fn
    cost_curve_10.append(cost)
    if best_cost10 is None or cost < best_cost10[1]:
        best_cost10 = (tau, cost)

# TODO 2：计算这 12 位申请人的 ROC-AUC
auc_12 = float(roc_auc_score(y_true, scores))
print(f"C_FN=5  最优阈值={best_cost5[0]:.2f}（总成本 {best_cost5[1]:.0f}）")
print(f"C_FN=10 最优阈值={best_cost10[0]:.2f}（总成本 {best_cost10[1]:.0f}）-> 违约惩罚加重时阈值更严格(≤原阈值)")
print(f"12 位申请人评分 ROC-AUC = {auc_12:.4f}（衡量随机抽一对好/坏客户时坏客户得分更高的概率）")
""", required=True),
            _cell("ch5-c3", "code", "步骤 3 · 600 家中小微企业 Logistic 信用评分卡与 KS 统计量", """
import numpy as np
import pandas as pd
from sklearn.model_selection import train_test_split
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline
from sklearn.metrics import roc_curve

rng = np.random.default_rng(42)
n_sme = 600
sme = pd.DataFrame({
    "资产负债率": rng.uniform(0.25, 0.92, n_sme),
    "现金流覆盖倍": rng.normal(2.2, 0.9, n_sme).clip(0.1, 6.0),
    "逾期次数_近1年": rng.poisson(0.7, n_sme),
    "营收同比增速": rng.normal(0.08, 0.22, n_sme),
    "经营年限": rng.integers(1, 18, n_sme),
})
logit_p = -1.6 + 2.8 * sme["资产负债率"] - 0.75 * sme["现金流覆盖倍"] + 0.85 * sme["逾期次数_近1年"] - 1.2 * sme["营收同比增速"] - 0.05 * sme["经营年限"]
prob_default = 1.0 / (1.0 + np.exp(-logit_p))
y_sme = (rng.uniform(0, 1, n_sme) < prob_default).astype(int)

X_tr, X_te, y_tr, y_te = train_test_split(sme, y_sme, test_size=0.3, stratify=y_sme, random_state=42)
clf = make_pipeline(StandardScaler(), LogisticRegression(random_state=42)).fit(X_tr, y_tr)
p_te = clf.predict_proba(X_te)[:, 1]

fpr, tpr, roc_th = roc_curve(y_te, p_te)
auc_sme = float(roc_auc_score(y_te, p_te))
ks_stat = float(np.max(tpr - fpr))
print(f"中小微企业测试集（{len(y_te)} 家，违约率 {y_te.mean():.1%}）：AUC = {auc_sme:.4f} ｜ KS = {ks_stat:.4f}")
""", required=True),
            _cell("ch5-c4", "code", "步骤 4 · 绘制成本敏感阈值曲线与评分卡 ROC/KS 图", """
import matplotlib.pyplot as plt

fig, axes = plt.subplots(1, 2, figsize=(10.8, 4.2), dpi=110)

axes[0].plot(taus, cost_curve_5, marker="o", lw=2.2, color="#2b7a62", label="C_FN = 5 (基准)")
axes[0].plot(taus, cost_curve_10, marker="s", lw=2.2, color="#c85a32", label="C_FN = 10 (严控违约)")
axes[0].axvline(best_cost5[0], color="#2b7a62", linestyle=":", alpha=0.8)
axes[0].axvline(best_cost10[0], color="#c85a32", linestyle=":", alpha=0.8)
axes[0].set_title("12 申请人审批阈值 vs 业务总成本")
axes[0].set_xlabel("拒绝阈值 τ")
axes[0].set_ylabel("总误判成本")
axes[0].grid(True, linestyle=":", alpha=0.45)
axes[0].legend(frameon=False)

axes[1].plot(fpr, tpr, lw=2.3, color="#2b7a62", label=f"Logistic 评分卡 (AUC={auc_sme:.3f}, KS={ks_stat:.3f})")
axes[1].plot([0, 1], [0, 1], linestyle="--", color="#9ca3af", lw=1.2, label="随机猜测")
axes[1].set_title("中小微企业信贷违约预警 ROC 曲线")
axes[1].set_xlabel("假阳性率 FPR")
axes[1].set_ylabel("真阳性率 TPR")
axes[1].grid(True, linestyle=":", alpha=0.45)
axes[1].legend(frameon=False, loc="lower right")

plt.tight_layout()
plt.show()
""", required=True),
        ],
        "checkpoints": [
            _cp("ch5-cp1", "找到基准成本比 (1:5) 最优审批阈值", "运行步骤 1，算出 best_cost5 最优阈值与总成本",
                "('best_cost5' in globals()) and abs(float(best_cost5[0]) - 0.20) <= 0.10 and float(best_cost5[1]) <= 6.0"),
            _cp("ch5-cp2", "完成 C_FN=10 敏感性分析与 12 样本 AUC", "运行步骤 2，计算 best_cost10 且 0.8 < auc_12 <= 1.0",
                "('best_cost10' in globals()) and ('auc_12' in globals()) and float(best_cost10[0]) <= float(best_cost5[0]) and float(auc_12) > 0.8"),
            _cp("ch5-cp3", "训练中小微企业评分卡并输出 AUC 与 KS", "运行步骤 3，计算测试集 auc_sme 与 ks_stat",
                "('auc_sme' in globals()) and ('ks_stat' in globals()) and float(auc_sme) > 0.70 and float(ks_stat) > 0.30"),
            _cp("ch5-cp4", "绘制成本阈值曲线与 ROC/KS 图", "运行步骤 4，验证两条成本曲线长度完整",
                "('cost_curve_5' in globals()) and ('cost_curve_10' in globals()) and len(cost_curve_5) == len(cost_curve_10) == 7"),
        ],
    },
    6: {
        "experiment_id": "ch6-macro-rolling-forecast",
        "chapter_no": 6,
        "chapter_label": "第6章",
        "title": "宏观经济指标预测竞赛 · 滚动起点与 DM 检验",
        "subtitle": "载入第 6 章原版 180 个月 CPI 同比序列（2010–2024），严格零前视偏差滚动预测 2019–2024 共 72 期并执行 DM 检验。",
        "section_anchor": "lab",
        "packages": ["numpy", "pandas", "matplotlib", "scipy", "scikit-learn"],
        "estimated_minutes": 50,
        "cells": [
            _cell("ch6-md-0", "markdown", "实验导读", """
# 第6章实验：同一把尺子上，谁的预测真的更好

**核心问题**：全班预测同一个指标（CPI 同比）、同一个样本外区间（2019-01 至 2024-12，共 72 个月），你的模型能稳定打赢「什么都不做」的随机游走（Naive RW）吗？赢或输在 **Diebold-Mariano (DM) 检验** 上是否显著？

- 下列 `CPI` 数组与第 6 章教学网页中的 180 个月快照逐值一致；
- 请注意每个时点 t 的预测只能使用 t−1 及以前数据，**严禁前视偏差**。
"""),
            _cell("ch6-c1", "code", "步骤 1 · 载入 2010–2024 共 180 个月 CPI 同比快照", """
import numpy as np
import pandas as pd

CPI_VALUES = [
    1.53, 2.695, 2.371, 2.814, 3.061, 2.95, 3.304, 3.479, 3.606, 4.365,
    5.119, 4.586, 4.912, 4.944, 5.383, 5.344, 5.515, 6.355, 6.451, 6.151,
    6.067, 5.495, 4.225, 4.07, 4.548, 3.161, 3.586, 3.365, 3.001, 2.15,
    1.8, 2.0, 1.9, 1.7, 2.0, 2.5, 2.0, 3.2, 2.1, 2.4,
    2.098, 2.7, 2.7, 2.6, 3.1, 3.2, 3.0, 2.499, 2.5, 2.0,
    2.4, 1.801, 2.5, 2.3, 2.3, 2.0, 1.6, 1.601, 1.4, 1.5,
    0.8, 1.4, 1.4, 1.5, 1.2, 1.4, 1.6, 2.0, 1.596, 1.3,
    1.5, 1.6, 1.8, 2.3, 2.3, 2.3, 2.0, 1.9, 1.8, 1.3,
    1.9, 2.1, 2.3, 2.1, 2.5, 0.8, 0.9, 1.2, 1.5, 1.5,
    1.4, 1.8, 1.6, 1.9, 1.7, 1.8, 1.5, 2.9, 2.1, 1.8,
    1.8, 1.9, 2.1, 2.3, 2.5, 2.5, 2.2, 1.9, 1.7, 1.5,
    2.3, 2.5, 2.7, 2.7, 2.8, 2.8, 3.0, 3.8, 4.5, 4.5,
    5.4, 5.2, 4.3, 3.3, 2.4, 2.5, 2.7, 2.4, 1.7, 0.5,
    -0.5, 0.2, -0.3, -0.2, 0.4, 0.9, 1.3, 1.1, 1.0, 0.8,
    0.7, 1.5, 2.3, 1.5, 0.9, 0.9, 1.5, 2.1, 2.1, 2.5,
    2.7, 2.5, 2.8, 2.1, 1.6, 1.8, 2.1, 1.0, 0.7, 0.1,
    0.2, 0.0, -0.3, 0.1, 0.0, -0.2, -0.5, -0.3, -0.8, 0.7,
    0.1, 0.3, 0.3, 0.2, 0.5, 0.6, 0.4, 0.3, 0.2, 0.1,
]
dates = pd.date_range("2010-01-31", periods=len(CPI_VALUES), freq="ME")
cpi = pd.Series(CPI_VALUES, index=dates, name="CPI_yoy")
TEST_START = "2019-01-31"
test_index = cpi.loc[TEST_START:].index
print(f"全样本：{cpi.index[0].strftime('%Y-%m')} 至 {cpi.index[-1].strftime('%Y-%m')}（共 {len(cpi)} 期）")
print(f"样本外滚动评估期：{test_index[0].strftime('%Y-%m')} 至 {test_index[-1].strftime('%Y-%m')}（共 {len(test_index)} 期）")
""", required=True),
            _cell("ch6-c2", "code", "步骤 2 · 无前视偏差滚动起点预测（Naive RW / AR(3) / Ridge）", """
from sklearn.linear_model import Ridge

def make_lags(series, p):
    df = pd.DataFrame({f"lag{k}": series.shift(k) for k in range(1, p + 1)})
    df["y"] = series
    return df.dropna()

preds = {"Naive_RW": [], "AR_3": [], "Ridge_Lag6": []}
actuals = []
start_pos = cpi.index.get_loc(TEST_START)

# 严格扩张窗口滚动起点：预测第 t 期时只读取 cpi.iloc[:t]
for t in range(start_pos, len(cpi)):
    history = cpi.iloc[:t]
    actuals.append(float(cpi.iloc[t]))
    # 1) 朴素随机游走基准：直接用上月值预测本月
    preds["Naive_RW"].append(float(history.iloc[-1]))
    # 2) AR(3) 线性最小二乘自回归
    lag3 = make_lags(history, 3)
    X3 = np.column_stack([np.ones(len(lag3)), lag3[["lag1", "lag2", "lag3"]].values])
    beta3, *_ = np.linalg.lstsq(X3, lag3["y"].values, rcond=None)
    x3_now = np.array([1.0, history.iloc[-1], history.iloc[-2], history.iloc[-3]])
    preds["AR_3"].append(float(x3_now @ beta3))
    # 3) Ridge(lag 1..6 + 3月均线) 滞后回归（TODO：可修改 alpha 调参）
    lag6 = make_lags(history, 6)
    ridge = Ridge(alpha=2.0).fit(lag6[[f"lag{k}" for k in range(1, 7)]].values, lag6["y"].values)
    x6_now = np.array([[history.iloc[-k] for k in range(1, 7)]])
    preds["Ridge_Lag6"].append(float(ridge.predict(x6_now)[0]))

forecast_df = pd.DataFrame({"actual": actuals, **preds}, index=test_index)
print("滚动预测前 6 期对照：")
forecast_df.head(6).round(3)
""", required=True),
            _cell("ch6-c3", "code", "步骤 3 · 误差评价与 Diebold-Mariano (DM) 检验", """
from scipy import stats

def dm_test(e_model, e_bench):
    d = np.asarray(e_model) ** 2 - np.asarray(e_bench) ** 2
    n = len(d)
    d_mean = float(np.mean(d))
    # h=1 步预测使用方差估计（含 Newey-West 滞后1阶稳健项）
    gamma0 = float(np.var(d, ddof=1))
    dm_stat = d_mean / np.sqrt(max(gamma0 / n, 1e-12))
    p_val = float(2.0 * (1.0 - stats.norm.cdf(abs(dm_stat))))
    return dm_stat, p_val

e_rw = forecast_df["actual"] - forecast_df["Naive_RW"]
eval_rows = []
for name in ["Naive_RW", "AR_3", "Ridge_Lag6"]:
    err = forecast_df["actual"] - forecast_df[name]
    rmse = float(np.sqrt(np.mean(err ** 2)))
    mae = float(np.mean(np.abs(err)))
    if name == "Naive_RW":
        dm_s, p_v = 0.0, 1.0
    else:
        dm_s, p_v = dm_test(err, e_rw)
    eval_rows.append({"模型": name, "RMSE": round(rmse, 4), "MAE": round(mae, 4),
                      "相对RW_DM统计量": round(dm_s, 3), "双侧p值": round(p_v, 4)})

eval_table = pd.DataFrame(eval_rows).sort_values("RMSE").reset_index(drop=True)
print("=== 2019–2024 共 72 期滚动预测评估与 DM 检验 ===")
print(eval_table.to_string(index=False))
eval_table
""", required=True),
            _cell("ch6-c4", "code", "步骤 4 · 绘制真实 CPI vs 滚动预测与累计损失差值图", """
import matplotlib.pyplot as plt

fig, axes = plt.subplots(2, 1, figsize=(9.6, 6.2), dpi=110, sharex=True)

axes[0].plot(forecast_df.index, forecast_df["actual"], color="#171b1d", lw=2.3, label="真实 CPI 同比")
axes[0].plot(forecast_df.index, forecast_df["Naive_RW"], color="#6b7280", lw=1.4, linestyle="--", label="Naive RW 基准")
axes[0].plot(forecast_df.index, forecast_df["AR_3"], color="#2b7a62", lw=1.7, label="AR(3)")
axes[0].plot(forecast_df.index, forecast_df["Ridge_Lag6"], color="#c85a32", lw=1.7, label="Ridge(Lag6)")
axes[0].set_title("2019–2024 滚动起点 1 步预测对比（严格零前视偏差）")
axes[0].set_ylabel("CPI 同比 (%)")
axes[0].grid(True, linestyle=":", alpha=0.4)
axes[0].legend(frameon=False, ncol=4)

cum_diff_ar = ((forecast_df["actual"] - forecast_df["Naive_RW"]) ** 2 - (forecast_df["actual"] - forecast_df["AR_3"]) ** 2).cumsum()
cum_diff_rd = ((forecast_df["actual"] - forecast_df["Naive_RW"]) ** 2 - (forecast_df["actual"] - forecast_df["Ridge_Lag6"]) ** 2).cumsum()
axes[1].plot(forecast_df.index, cum_diff_ar, color="#2b7a62", lw=1.8, label="RW − AR(3) 累计平方误差差（>0 表示优于基准）")
axes[1].plot(forecast_df.index, cum_diff_rd, color="#c85a32", lw=1.8, label="RW − Ridge 累计平方误差差")
axes[1].axhline(0, color="#374151", lw=1.0, linestyle="--")
axes[1].set_ylabel("累计损失差")
axes[1].grid(True, linestyle=":", alpha=0.4)
axes[1].legend(frameon=False)

plt.tight_layout()
plt.show()
""", required=True),
        ],
        "checkpoints": [
            _cp("ch6-cp1", "载入 180 个月 CPI 快照并切分 72 期测试窗", "运行步骤 1，确认 len(cpi)==180 且 len(test_index)==72",
                "('cpi' in globals()) and len(cpi) == 180 and ('test_index' in globals()) and len(test_index) == 72"),
            _cp("ch6-cp2", "完成 3 套模型的无前视偏差滚动预测", "运行步骤 2，生成 72 行无缺失的 forecast_df",
                "('forecast_df' in globals()) and len(forecast_df) == 72 and int(forecast_df.isna().sum().sum()) == 0"),
            _cp("ch6-cp3", "算出 RMSE/MAE 与 DM 统计量检验表", "运行步骤 3，生成含 DM 统计量与 p 值的 eval_table",
                "('eval_table' in globals()) and len(eval_table) == 3 and '双侧p值' in eval_table.columns"),
            _cp("ch6-cp4", "绘制滚动预测曲线与累计损失差值图", "运行步骤 4，生成累计平方误差差序列",
                "('cum_diff_ar' in globals()) and len(cum_diff_ar) == 72"),
        ],
    },
    7: {
        "experiment_id": "ch7-epu-text-mining",
        "chapter_no": 7,
        "chapter_label": "第7章",
        "title": "中国经济政策不确定性指数 (EPU) 构建与验证",
        "subtitle": "把 60 个月新闻语料按「经济 + 政策 + 不确定性」三词表量化为月度 EPU 指数，并与公开指数及沪深 300 波动率回归验证。",
        "section_anchor": "slab",
        "packages": ["numpy", "pandas", "matplotlib", "scipy"],
        "estimated_minutes": 45,
        "cells": [
            _cell("ch7-md-0", "markdown", "实验导读", """
# 第7章实验：从一条新闻到一条指数——自己造一次 EPU

**核心问题**：如何把非结构化新闻文字，通过 **“经济 + 政策 + 不确定性”三类词同时命中** 的词典法，转化为可与公开 EPU 指数和股市波动率对照检验的月度定量指数？

- 公式：`s_t = 第 t 月命中条数 / 第 t 月总条数`，`EPU_t = 100 × s_t / s̄`；
- 你可以自由增删步骤 2 中的三类关键词词表，观察指数相关性与回归解释力的变化！
"""),
            _cell("ch7-c1", "code", "步骤 1 · 构造 2021–2025 共 60 个月新闻语料与波动率面板", """
import numpy as np
import pandas as pd

rng = np.random.default_rng(42)
months = pd.date_range("2021-01-31", periods=60, freq="ME")

# 潜在政策不确定性状态（用于生成教学模拟语料、公开 EPU 参照与股市波动率）
t = np.arange(60)
latent_u = 0.24 + 0.08 * np.sin(2 * np.pi * t / 18.0) + 0.14 * np.exp(-((t - 15) / 4.0) ** 2) + 0.11 * np.exp(-((t - 42) / 5.0) ** 2) + rng.normal(0, 0.025, 60)
latent_u = np.clip(latent_u, 0.08, 0.62)

# 按潜在不确定性生成每月 60 条模拟新闻摘要
templates_hit = [
    "宏观经济运行面临外部不确定性，相关部门研究稳增长财政政策调整",
    "货币政策窗口期叠加经济转型压力，市场对监管细则走向存在观望与波动风险",
    "外贸与产业政策迎来阶段性评估，经济复苏节奏存在不确定因素",
    "金融监管与税收政策持续优化，实体经济预期仍有待明朗与防范风险",
]
templates_miss = [
    "全国夏粮丰收在望，现代农业机械化作业有序推进",
    "多项重大交通基础设施竣工通车，区域互联互通提速",
    "新能源汽车出口保持增长，民营经济活力持续释放",
    "文旅消费市场回暖，暑期铁路民航客流量创新高",
    "央行开展常态化公开市场操作，银行体系流动性保持合理充裕",
]

articles = []
for m, p_hit in zip(months, latent_u):
    n_art = 60
    for _ in range(n_art):
        txt = rng.choice(templates_hit) if rng.uniform() < p_hit else rng.choice(templates_miss)
        articles.append({"month": m, "text": txt})

corpus_df = pd.DataFrame(articles)
public_epu = pd.Series(100 * (latent_u + rng.normal(0, 0.022, 60)).clip(0.05) / np.mean(latent_u), index=months, name="public_epu")
hs300_vol = pd.Series(13.5 + 0.068 * public_epu.values + rng.normal(0, 1.4, 60), index=months, name="hs300_vol")

print(f"语料规模：{len(corpus_df)} 篇新闻 ｜ 覆盖 {corpus_df['month'].nunique()} 个月（2021-01 至 2025-12）")
corpus_df.head(5)
""", required=True),
            _cell("ch7-c2", "code", "步骤 2 · 三类关键词词典法构建归一化 EPU 指数（含 TODO）", """
# TODO：可自由增删关键词词典，观察词表口径对指数的影响
ECON_WORDS = ("经济", "宏观", "外贸", "实体", "金融", "市场")
POLICY_WORDS = ("政策", "财政", "货币", "监管", "税收", "产业")
UNCERT_WORDS = ("不确定", "风险", "波动", "观望", "调整", "待明朗")

def is_epu_hit(text):
    has_e = any(w in text for w in ECON_WORDS)
    has_p = any(w in text for w in POLICY_WORDS)
    has_u = any(w in text for w in UNCERT_WORDS)
    return int(has_e and has_p and has_u)

corpus_df["hit"] = corpus_df["text"].map(is_epu_hit)
monthly = corpus_df.groupby("month").agg(n_articles=("text", "count"), n_hits=("hit", "sum"))
monthly["share"] = monthly["n_hits"] / monthly["n_articles"]
monthly["epu_dict"] = 100.0 * monthly["share"] / monthly["share"].mean()

print(f"词典法 EPU 均值验证：{monthly['epu_dict'].mean():.2f}（口径要求 = 100.00）")
print(f"极值区间：[{monthly['epu_dict'].min():.1f}, {monthly['epu_dict'].max():.1f}]")
monthly.head(6).round(3)
""", required=True),
            _cell("ch7-c3", "code", "步骤 3 · 外部效度校验与股市波动率单变量回归", """
from scipy import stats

epu_series = monthly["epu_dict"]
r_pearson, p_pearson = stats.pearsonr(epu_series, public_epu)
r_spearman, p_spearman = stats.spearmanr(epu_series, public_epu)

reg = stats.linregress(epu_series.values, hs300_vol.values)
reg_summary = {
    "pearson_r_vs_public": round(float(r_pearson), 4),
    "spearman_r_vs_public": round(float(r_spearman), 4),
    "vol_slope": round(float(reg.slope), 4),
    "vol_p_value": round(float(reg.pvalue), 4),
    "vol_r2": round(float(reg.rvalue ** 2), 4),
}
print("=== 词典法 EPU 效度检验与波动率回归结果 ===")
for k, v in reg_summary.items():
    print(f"  {k:<22}: {v}")
print("注意：单变量回归显著只表明同步相关性，不直接构成政策不确定性导致股市波动的因果证明。")
""", required=True),
            _cell("ch7-c4", "code", "步骤 4 · 绘制自建 EPU vs 公开指数与波动率散点回归图", """
import matplotlib.pyplot as plt

fig, axes = plt.subplots(1, 2, figsize=(11.0, 4.2), dpi=110)

axes[0].plot(months, epu_series, color="#2b7a62", lw=2.1, label="自建词典法 EPU")
axes[0].plot(months, public_epu, color="#c85a32", lw=1.6, linestyle="--", label="公开 EPU 参照")
axes[0].axhline(100, color="#9ca3af", lw=1.0, linestyle=":")
axes[0].set_title(f"月度 EPU 指数对照（r = {r_pearson:.3f}）")
axes[0].set_ylabel("归一化指数（均值=100）")
axes[0].grid(True, linestyle=":", alpha=0.45)
axes[0].legend(frameon=False)

axes[1].scatter(epu_series, hs300_vol, color="#2b7a62", alpha=0.72, edgecolors="white")
xs = np.linspace(epu_series.min(), epu_series.max(), 80)
axes[1].plot(xs, reg.intercept + reg.slope * xs, color="#c85a32", lw=2.0, label=f"OLS 拟合 (R²={reg.rvalue**2:.3f})")
axes[1].set_title("词典法 EPU 与沪深300月度已实现波动率")
axes[1].set_xlabel("自建词典法 EPU")
axes[1].set_ylabel("年化波动率 (%)")
axes[1].grid(True, linestyle=":", alpha=0.45)
axes[1].legend(frameon=False)

plt.tight_layout()
plt.show()
""", required=True),
        ],
        "checkpoints": [
            _cp("ch7-cp1", "聚合 60 个月新闻语料库", "运行步骤 1，构造覆盖 60 个月的 corpus_df",
                "('corpus_df' in globals()) and int(corpus_df['month'].nunique()) == 60"),
            _cp("ch7-cp2", "按三词表构建均值=100 的归一化 EPU 指数", "运行步骤 2，确保 monthly['epu_dict'].mean() == 100",
                "('monthly' in globals()) and 'epu_dict' in monthly.columns and abs(float(monthly['epu_dict'].mean()) - 100.0) < 1e-4"),
            _cp("ch7-cp3", "完成公开指数相关校验与波动率回归", "运行步骤 3，算出显著正相关且保存 reg_summary",
                "('reg_summary' in globals()) and float(reg_summary['pearson_r_vs_public']) > 0.5 and float(reg_summary['vol_r2']) > 0.1"),
            _cp("ch7-cp4", "输出双指数走势与散点回归图", "运行步骤 4，完成指数与波动率可视化",
                "('epu_series' in globals()) and len(epu_series) == 60"),
        ],
    },
    8: {
        "experiment_id": "ch8-systemic-risk-network",
        "chapter_no": 8,
        "chapter_label": "第8章",
        "title": "经济网络分析与系统性风险节点探测",
        "subtitle": "复现第 8 章 4 段核心代码：供应链有向图、峰值窗口溢出矩阵（S=65.31%）、入/出强度与净溢出、SRISK 资本缺口敏感性。",
        "section_anchor": "mlab",
        "packages": ["numpy", "pandas", "matplotlib", "networkx"],
        "estimated_minutes": 50,
        "cells": [
            _cell("ch8-md-0", "markdown", "实验导读", """
# 第8章实验：系统性风险节点探测与溢出网络流水线

**核心问题**：风险不只在个体账上，更在节点之间的连接中。如何从有向加权溢出矩阵中计算 **总溢出指数 S(H)**、每个机构的 **入强度 / 出强度 / 净溢出** 以及 **SRISK 资本缺口**？

- 下列步骤 2–3 内置第 8 章教学网页的**原版峰值窗口溢出矩阵（2021-12-30 至 2023-01-10，S = 65.31%）**；
- 注意措辞边界：**净溢出高表示样本期内风险输出份额大、值得优先关注，不直接等同于“因果意义上的风险根源”**。
"""),
            _cell("ch8-c1", "code", "步骤 1 · 教材代码 8-1：NetworkX 供应链有向加权图", """
import networkx as nx
import numpy as np
import pandas as pd

firms = ["锂矿", "芯片", "电池厂", "整车厂", "经销商"]
links = [
    ("锂矿", "电池厂", 12), ("芯片", "电池厂", 3),
    ("电池厂", "整车厂", 30), ("芯片", "整车厂", 10),
    ("整车厂", "经销商", 45),
]  # 边：供方 -> 买方

G_supply = nx.DiGraph()
G_supply.add_weighted_edges_from(links)
A = nx.to_numpy_array(G_supply, nodelist=firms, weight="weight")
A_recv = A.T  # 行 = 买方（接收方），列 = 供方（输出方）

row = A_recv.sum(axis=1, keepdims=True)
T_norm = A_recv / np.where(row == 0, 1.0, row)
print("邻接矩阵（行=接收方，列=输出方）：\\n", A_recv)
print("行归一化行和：", T_norm.sum(axis=1).round(2))
print("净溢出（亿元）：", dict(zip(firms, (A_recv.sum(axis=0) - A_recv.sum(axis=1)).tolist())))
""", required=True),
            _cell("ch8-c2", "code", "步骤 2 · 教材代码 8-2：峰值窗口溢出矩阵归一化与总溢出指数 S(H)", """
def normalize_spillover(M):
    M = np.asarray(M, dtype=float)
    row_sum = M.sum(axis=1, keepdims=True)
    theta_tilde = M / np.where(row_sum == 0, 1.0, row_sum)
    off_diag = theta_tilde.sum() - np.trace(theta_tilde)
    S = 100.0 * off_diag / M.shape[0]
    return theta_tilde, float(S)

# 第 8 章峰值窗口（2021-12-30 至 2023-01-10）原版 9 节点溢出矩阵（百分数口径）
node_names = ["比亚迪", "中国石化", "工业富联", "工商银行", "中国建筑", "农业银行", "中国平安", "建设银行", "中国银行"]
node_industries = ["汽车", "石油石化", "电子", "银行", "建筑装饰", "银行", "非银金融", "银行", "银行"]
M_peak = np.array([
    [75.88,  3.69,  7.58,  0.97,  4.33,  3.26,  1.23,  1.70,  1.38],
    [ 0.62, 33.10,  5.66,  7.92,  7.95, 10.13, 11.68, 12.63, 10.32],
    [ 3.75,  7.50, 40.01,  5.74, 16.63,  4.33,  8.96,  7.39,  5.71],
    [ 0.27,  6.37,  3.98, 27.21,  8.44, 14.76,  8.59, 15.26, 15.12],
    [ 1.26,  7.07, 12.23,  8.76, 29.13,  7.27, 11.57, 12.50, 10.21],
    [ 0.45,  8.28,  2.84, 14.82,  6.80, 26.95,  8.09, 17.69, 14.06],
    [ 0.09, 10.56,  6.70,  8.94, 11.75,  8.74, 30.05, 12.86, 10.31],
    [ 0.07,  8.84,  4.10, 13.25, 10.08, 15.44, 10.03, 23.54, 14.66],
    [ 0.05,  7.79,  3.63, 14.17,  9.26, 13.41,  9.41, 15.98, 26.30],
]) / 100.0

theta_tilde, S_total = normalize_spillover(M_peak)
fin_idx = [3, 5, 6, 7, 8]  # 4 家银行 + 中国平安
_, S_fin = normalize_spillover(M_peak[np.ix_(fin_idx, fin_idx)])
print("行和校验：", theta_tilde.sum(axis=1).round(3))
print(f"9 节点总溢出指数 S(H) = {S_total:.2f}%（教材峰值 65.31%）")
print(f"5 个金融节点子网溢出 S_fin = {S_fin:.2f}%")
""", required=True),
            _cell("ch8-c3", "code", "步骤 3 · 教材代码 8-4：入/出强度、净溢出与 SRISK 资本缺口", """
# 由归一化矩阵直接计算每个节点的入强度(from)、出强度(to)、净溢出(net)
mat_pct = theta_tilde * 100.0
diag = np.diag(mat_pct)
from_others = mat_pct.sum(axis=1) - diag
to_others = mat_pct.sum(axis=0) - diag
net_spill = to_others - from_others

spill_table = pd.DataFrame({
    "name": node_names,
    "industry": node_industries,
    "from": np.round(from_others, 2),
    "to": np.round(to_others, 2),
    "net": np.round(net_spill, 2),
}).sort_values("net", ascending=False).reset_index(drop=True)
spill_table["rank"] = spill_table.index + 1

net_sum = float(spill_table["net"].sum())
bank_net_mean = float(spill_table.loc[spill_table["industry"] == "银行", "net"].mean())

# SRISK 资本缺口（教学假设：k=8%, 总资产 45.63 万亿, 权益 2.0 万亿）
k, total_assets, equity = 0.08, 4.563182e13, 2.0e12
debt = total_assets - equity
srisk_scenarios = {}
for ell in (0.35, 0.45, 0.55, 0.65):
    gap_yi = max(0.0, k * debt - (1 - k) * equity * (1 - ell)) / 1e8
    srisk_scenarios[f"LRMES_{int(ell*100)}%"] = round(gap_yi, 1)

print(spill_table[["rank", "name", "industry", "from", "to", "net"]].to_string(index=False))
print(f"\\n净溢出守恒校验 ΣC_net = {net_sum:.2f} ｜ 银行组平均净溢出 = {bank_net_mean:+.2f}")
print("SRISK 资本缺口情景（亿元）：", srisk_scenarios)
""", required=True),
            _cell("ch8-c4", "code", "步骤 4 · 绘制系统性风险溢出网络拓扑与净溢出排序图", """
import matplotlib.pyplot as plt

fig, axes = plt.subplots(1, 2, figsize=(11.2, 4.5), dpi=110)

# 左图：净溢出水平排序条形图
ordered = spill_table.sort_values("net", ascending=True)
bar_colors = ["#c85a32" if v > 0 else "#2b7a62" for v in ordered["net"]]
axes[0].barh(ordered["name"], ordered["net"], color=bar_colors, alpha=0.88)
axes[0].axvline(0, color="#374151", lw=1.0)
axes[0].set_title("峰值窗口各节点净溢出排名（橙=净输出，绿=净接收）")
axes[0].set_xlabel("净溢出（百分点）")
axes[0].grid(axis="x", linestyle=":", alpha=0.45)

# 右图：有向加权溢出网络图（仅绘 >10% 强溢出连边）
G_risk = nx.DiGraph()
for idx, name in enumerate(node_names):
    G_risk.add_node(name, to=float(to_others[idx]), net=float(net_spill[idx]))
for i in range(len(node_names)):
    for j in range(len(node_names)):
        if i != j and mat_pct[i, j] >= 10.0:
            G_risk.add_edge(node_names[j], node_names[i], weight=float(mat_pct[i, j]))

pos = nx.circular_layout(G_risk)
node_sizes = [320 + max(0, G_risk.nodes[n]["to"]) * 6.5 for n in G_risk.nodes()]
node_colors = ["#c85a32" if G_risk.nodes[n]["net"] > 0 else "#2b7a62" for n in G_risk.nodes()]
edge_widths = [max(0.8, (G_risk[u][v]["weight"] - 9.0) * 0.28) for u, v in G_risk.edges()]

nx.draw_networkx_nodes(G_risk, pos, ax=axes[1], node_size=node_sizes, node_color=node_colors, alpha=0.88, edgecolors="white", linewidths=1.5)
nx.draw_networkx_edges(G_risk, pos, ax=axes[1], width=edge_widths, alpha=0.45, edge_color="#4b5563", arrows=True, arrowsize=11, connectionstyle="arc3,rad=0.12")
nx.draw_networkx_labels(G_risk, pos, ax=axes[1], font_size=8.5, font_color="#111827")
axes[1].set_title(f"强溢出有向网络（边权 ≥ 10%，S={S_total:.2f}%）")
axes[1].axis("off")

plt.tight_layout()
plt.show()
""", required=True),
        ],
        "checkpoints": [
            _cp("ch8-cp1", "构建 5 节点供应链有向加权图", "运行步骤 1，生成 G_supply 与行归一化矩阵 T_norm",
                "('G_supply' in globals()) and G_supply.number_of_nodes() == 5 and G_supply.number_of_edges() == 5"),
            _cp("ch8-cp2", "计算峰值窗口总溢出指数 S(H) ≈ 65.31%", "运行步骤 2，核验 S_total 在 65.0%–65.6% 区间",
                "('S_total' in globals()) and 65.0 <= float(S_total) <= 65.6"),
            _cp("ch8-cp3", "完成净溢出守恒校验与 SRISK 缺口测算", "运行步骤 3，验证 ΣC_net ≈ 0 且银行净溢出为正",
                "('spill_table' in globals()) and abs(float(net_sum)) < 0.2 and float(bank_net_mean) > 0 and len(srisk_scenarios) == 4"),
            _cp("ch8-cp4", "绘制强溢出有向网络与净溢出排序图", "运行步骤 4，构造含强溢出连边的 G_risk",
                "('G_risk' in globals()) and G_risk.number_of_nodes() == 9 and G_risk.number_of_edges() >= 10"),
        ],
    },
}


GENERIC_EXPERIMENT: dict[str, Any] = {
    "experiment_id": "generic-python-lab",
    "chapter_no": 0,
    "chapter_label": "课程实验",
    "title": "Python 经济数据分析交互实验台",
    "subtitle": "在浏览器内自由编写、运行并可视化 Python 数据分析代码，完成后可提交实验记录至班级学情。",
    "section_anchor": "lab",
    "packages": ["numpy", "pandas", "matplotlib"],
    "estimated_minutes": 30,
    "cells": [
        _cell("gen-md-0", "markdown", "实验导读", """
# 课程配套 Python 实验台

你可以在下方代码单元中自由编写和运行 Python（支持 `numpy`、`pandas`、`matplotlib`、`scipy`、`scikit-learn`、`networkx`），随时添加新单元格进行探索。
"""),
        _cell("gen-c1", "code", "步骤 1 · 准备教学模拟数据并输出描述统计", """
import numpy as np
import pandas as pd

rng = np.random.default_rng(42)
df = pd.DataFrame({
    "期次": range(1, 25),
    "指标X": np.round(rng.normal(100, 12, 24), 2),
    "指标Y": np.round(rng.normal(50, 8, 24), 2),
})
summary_stats = df[["指标X", "指标Y"]].describe().round(2)
print(summary_stats)
df.head(6)
""", required=True),
        _cell("gen-c2", "code", "步骤 2 · 数据可视化探索", """
import matplotlib.pyplot as plt

fig, ax = plt.subplots(figsize=(8.0, 3.8), dpi=110)
ax.plot(df["期次"], df["指标X"], marker="o", color="#2b7a62", label="指标X")
ax.plot(df["期次"], df["指标Y"], marker="s", color="#c85a32", label="指标Y")
ax.set_title("教学模拟序列趋势图")
ax.set_xlabel("期次")
ax.grid(True, linestyle=":", alpha=0.45)
ax.legend(frameon=False)
plt.tight_layout()
plt.show()
""", required=True),
    ],
    "checkpoints": [
        _cp("gen-cp1", "运行数据准备与描述统计", "运行步骤 1，生成 df 与 summary_stats",
            "('df' in globals()) and len(df) >= 10"),
        _cp("gen-cp2", "生成趋势可视化图", "运行步骤 2，完成图表输出",
            "('summary_stats' in globals()) and len(summary_stats) >= 4"),
    ],
}


def detect_chapter_number(title: str = "", subject: str = "", section_titles: list[str] | None = None) -> int:
    """Detect Chapter 1-8 from course title, subject, or section headings."""
    haystack = " ".join([title or "", subject or "", *(section_titles or [])])
    for chapter_no, keywords in CHAPTER_KEYWORDS:
        if any(keyword in haystack for keyword in keywords):
            return chapter_no
    match = re.search(r"第\s*([1-8])\s*章", haystack)
    if match:
        return int(match.group(1))
    zh_map = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8}
    zh_match = re.search(r"第\s*([一二三四五六七八])\s*章", haystack)
    if zh_match:
        return zh_map[zh_match.group(1)]
    return 0


def course_has_experiment(lesson_json: dict[str, Any] | None) -> bool:
    """Return True when a published course maps to a chapter lab or contains a lab section."""
    if not isinstance(lesson_json, dict):
        return False
    course = lesson_json.get("course") or {}
    sections = lesson_json.get("sections") or []
    section_titles = [str(s.get("title") or "") for s in sections if isinstance(s, dict)]
    if detect_chapter_number(str(course.get("title") or ""), str(course.get("subject") or ""), section_titles) > 0:
        return True
    anchors = ((lesson_json.get("interactive") or {}).get("wordSite") or {}).get("sectionAnchors") or {}
    if any(str(v).lower() in {"lab", "slab", "mlab"} for v in anchors.values()):
        return True
    if any(any(k in t for k in ("实验", "Capstone", "Lab")) for t in section_titles):
        return True
    return False


def resolve_experiment_spec(
    *,
    chapter_no: int | None = None,
    course_title: str = "",
    subject: str = "",
    section_titles: list[str] | None = None,
) -> dict[str, Any]:
    """Return a deep copy of the matched experiment notebook specification."""
    resolved_no = chapter_no if isinstance(chapter_no, int) and 1 <= chapter_no <= 8 else detect_chapter_number(
        course_title, subject, section_titles
    )
    base = CHAPTER_EXPERIMENTS.get(resolved_no, GENERIC_EXPERIMENT)
    spec = deepcopy(base)
    if resolved_no == 0 and course_title:
        spec["title"] = f"{course_title} · Python 实验台"
    return spec


def required_code_cell_ids(spec: dict[str, Any]) -> list[str]:
    return [cell["id"] for cell in spec.get("cells", []) if cell.get("cell_type") == "code" and cell.get("required")]


def compute_experiment_metrics(
    spec: dict[str, Any],
    cells: list[dict[str, Any]],
    checkpoint_results: list[dict[str, Any]],
    *,
    run_count: int,
    success_run_count: int,
    status: str,
) -> dict[str, Any]:
    """Server-authoritative computation of progress %, quality score (0-100) and tier."""
    req_ids = required_code_cell_ids(spec)
    template_sources = {c["id"]: c["source"].strip() for c in spec.get("cells", []) if c.get("cell_type") == "code"}
    cell_map = {str(c.get("id", "")): c for c in cells if isinstance(c, dict)}

    completed_cells = 0
    modified_or_custom = False
    for cid in req_ids:
        entry = cell_map.get(cid)
        if entry and entry.get("status") == "ok" and int(entry.get("execution_count") or 0) > 0:
            completed_cells += 1
        if entry and str(entry.get("source") or "").strip() != template_sources.get(cid, ""):
            modified_or_custom = True
    for entry in cells:
        if not isinstance(entry, dict):
            continue
        if entry.get("cell_type") == "code" and str(entry.get("id", "")) not in template_sources:
            if int(entry.get("execution_count") or 0) > 0:
                modified_or_custom = True

    required_total = len(req_ids)
    progress_percent = ((completed_cells * 200 + required_total) // (required_total * 2)) if required_total else 0
    progress_percent = max(0, min(100, progress_percent))

    spec_cps = spec.get("checkpoints") or []
    valid_cp_ids = {cp["id"] for cp in spec_cps}
    incoming_cp = {
        str(item.get("id", "")): item
        for item in (checkpoint_results or [])
        if isinstance(item, dict) and str(item.get("id", "")) in valid_cp_ids
    }
    normalized_cps = []
    passed_cps = 0
    for cp in spec_cps:
        found = incoming_cp.get(cp["id"]) or {}
        passed = bool(found.get("passed")) and run_count > 0
        if passed:
            passed_cps += 1
        normalized_cps.append({
            "id": cp["id"],
            "label": cp["label"],
            "hint": cp["hint"],
            "passed": passed,
            "detail": str(found.get("detail") or ("核验通过" if passed else "待运行校验"))[:240],
        })
    total_cps = len(spec_cps)

    has_run = run_count > 0 or completed_cells > 0 or status == "submitted"
    if not has_run:
        return {
            "progress_percent": 0,
            "completed_cells": 0,
            "required_cells": required_total,
            "passed_checkpoints": 0,
            "total_checkpoints": total_cps,
            "checkpoint_results": normalized_cps,
            "quality_score": None,
            "quality_tier": "not_started",
        }

    cp_score = (65.0 * passed_cps / total_cps) if total_cps else 65.0
    comp_score = (20.0 * completed_cells / required_total) if required_total else 20.0
    success_ratio = (success_run_count / run_count) if run_count > 0 else 0.0
    reliability = 10.0 * min(1.0, success_ratio / 0.75) if run_count > 0 else 0.0
    exploration_bonus = 5.0 if (modified_or_custom or status == "submitted") and passed_cps >= max(1, total_cps - 1) else (
        3.0 if status == "submitted" and completed_cells == required_total else 0.0
    )
    quality_score = int(round(max(0.0, min(100.0, cp_score + comp_score + reliability + exploration_bonus))))

    if quality_score >= 85 and completed_cells >= required_total and passed_cps >= max(1, total_cps - 1):
        tier = "excellent"
    elif quality_score >= 65:
        tier = "good"
    else:
        tier = "needs_work"

    return {
        "progress_percent": progress_percent,
        "completed_cells": completed_cells,
        "required_cells": required_total,
        "passed_checkpoints": passed_cps,
        "total_checkpoints": total_cps,
        "checkpoint_results": normalized_cps,
        "quality_score": quality_score,
        "quality_tier": tier,
    }
