# 内容 → 交互的判断规则（v1.0.0）

## 1. 先认内容特征

从一节的 QMD 块提取（确定性、零模型调用）：

| 信号 | 判定线索 |
|---|---|
| `time_series` | 出现"年/季度/月/期/序列/趋势/同比/环比/预测"且有 ≥3 个数字 |
| `numeric_series` | 数字 ≥3 |
| `scatter_data` | 表格或成组数值 ≥6 |
| `text_corpus` / `text_terms` | 文本/语料/情感/分词/词频/词典/术语 |
| `network` / `propagation` | 网络/节点/关系/传播/传染/扩散/级联 |
| `formula` | 公式/定理/推导/定义，或含 formula 块 |
| `process` | 步骤/流程/首先/然后/第一步 |
| `algorithm` / `code` | 算法/迭代/求解/训练；代码/Python/运行/import |
| `model_relation` / `model_interpretation` | 回归/拟合/分类/因子；SHAP/归因/贡献/重要性 |
| `comparison` / `case` / `definition` | 对比/比较/差异；案例/情境；定义/概念/是指 |

## 2. 再按信号选交互（主交互最多 1 个）

| 内容特征 | 首选交互 | 备选 |
|---|---|---|
| 时间序列 + 数值 | 预测实验（forecast-lab） | 图表运动（chart-animate） |
| 成对数值 / 变量关系 | 回归实验（regression-lab） | 图表探索 |
| 文本 + 词表 | 文本分析实验（text-lab） | 情感仪表 |
| 传播 / 级联 | 传播模型（sir-lab） | 可拖拽网络 |
| 公式 / 参数 | 参数滑块 + 曲线（chart-slider） | 公式分步推导 |
| 算法 / 代码 | 真代码运行（code-run） | 代码分步执行 |
| 流程 / 结构 | 示意图逐步构建 | 排序题 |
| 模型解释（SHAP） | 归因瀑布/依赖图 | 热力图 |
| 只有定义/对比 | 术语卡 + 随堂测验 | 图表展示 |

## 3. 出新与多样性约束

1. 同一章**不要连续三节**用同一种交互；同一节最多一个主实验。
2. 优先选**本章还没出现过**的交互（新交互 = 更强的新鲜感与迁移）。
3. 允许组合，但必须落到已有能力：`滑块 + 图表运动`、`代码运行 + 输出高亮`、`网络拖拽 + 传播曲线`。
4. 覆盖率：没有配出交互的节要告警，至少补图表或带解析测验。
5. 图表只作呈现，不能冒充可计算实验；教材没有的数字不能编。

## 4. 机器可执行版本

```python
from app.interaction_planner import plan_sections, interaction_vocabulary_prompt
plan = plan_sections([{"section_id": "s1", "title": "...", "blocks": [...]}])
# plan["plans"][i]["recipes"] -> [{pattern, mode, template, reason, available, ...}]
# plan["modes_used"] / plan["distinct_patterns"] / plan["warnings"]
```

设计阶段可把 `interaction_vocabulary_prompt()` 放进提示词，教模型按内容选交互。
