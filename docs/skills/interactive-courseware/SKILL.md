# 交互课件制作技能（interactive-courseware）

> 这是平台自己的课件制作技能包：把参考素材里的**精品课件结构**（第四章）与**交互版式**（第七章）
> 沉淀成可复用、可版本化、可迭代的规则，供设计阶段直接加载。
> 版本与变更见 [`CHANGELOG.md`](./CHANGELOG.md)，机器可读清单见 [`manifest.json`](./manifest.json)。

## 何时使用

- 要把一章教材变成"能上课"的课件（含可操作交互，而不是只有文字/图）；
- 要判断**这一节该配什么交互**（代码运行？图表运动？滑块？测验？）；
- 要在已有课件上**推陈出新**，避免整章都是同一种交互；
- 每次改 prompt/模型/模板后，需要按同一套标准做**质量回归**。

## 工作流程（五步）

1. **读内容特征**：一节的 QMD 块 → 时间序列 / 数值 / 文本 / 网络 / 公式 / 流程 / 案例 / 定义（见 `references/decision-rules.md`）。
2. **选模式**：`show`（呈现）、`animate`（运动）、`operate`（操作）、`assess`（测评）、`explain`（解释）。
   按学习目标选模式，适合实验的内容优先 `operate`；图表只是 `show`，不能冒充可计算实验。
3. **选交互**：从 `references/interaction-catalog.md` 按内容匹配度挑 1 个主交互 + 至多 1 个辅助；
   渲染器未上线的交互只能作为能力缺口/建议，**不能进交付**。
4. **出配方**：写清"为什么选它、学生操作什么、能看到什么变化、与教材哪一段对应"；
   代码可复用 `backend/app/interaction_planner.py`（`recommend_section` / `plan_sections`）。
5. **验收与回写**：按 `references/quality-bar.md` 验收；把新交互/教训形成改进提案，回归和审批通过后升版（见 `references/evolution.md`）。

## 出新原则（推陈出新）

- 同一章不要连续三节用同一种交互；同一节最多一个主实验。
- 允许**组合**：`滑块 + 图表运动`、`代码运行 + 输出高亮`、`网络拖拽 + 传播曲线`；
  组合必须落到已有渲染能力，不能只是文案上的"炫"。
- 新交互上线顺序：先在 `interaction_planner.PATTERNS` 登记（含模式/信号/渲染器状态），
  再有学生端渲染器与测试，最后才允许设计阶段自动产出。

## 参考素材的定位

- 第四章（QMD+代码）：**内容组织与实验深度**参考；代码有前置模块、数据和样式依赖，数量是样例特征，不是其他课程最低配额。
- 第七章（单文件平台）：**交互与版式**标杆 —— demo 单元 = 控件 + 即时图形 + 一句说明；26 个滑块、33 个 SVG。

## 目录

| 文件 | 内容 |
|---|---|
| `references/interaction-catalog.md` | 交互能力图谱（模式 / 适合内容 / 渲染器状态） |
| `references/decision-rules.md` | 内容 → 交互的判断规则与出新约束 |
| `references/courseware-structure.md` | 精品课件的章节骨架与密度标准 |
| `references/visual-style.md` | 版式与视觉规范（五色/字体/组件语义） |
| `references/quality-bar.md` | 精品验收清单（可检查项） |
| `references/reference-examples.md` | 从两份真实精品课件提炼的可照做规则（密度/交互单元/版式） |
| `references/evolution.md` | 技能如何迭代（反馈 → 修改 → 版本 → 回归） |
