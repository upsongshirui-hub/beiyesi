# 交互能力图谱（v1.4.0）

模式：`show` 静态呈现 · `animate` 运动演化 · `operate` 动手操作 · `assess` 测评 · `explain` 解释归因

| 交互 | 模式 | 适合内容 | 学生做什么 | 渲染器 |
|---|---|---|---|---|
| 静态图表展示 `chart-static` | show | 数值、对比 | 看柱/折线与差异 | ✅ 可交付（chart-v1） |
| 图表运动 `chart-animate` | animate | 时间序列、趋势 | 看逐帧生长/柱状竞赛，观察拐点 | ⏳ 待建 |
| 参数滑块 + 图表联动 `chart-slider` | operate | 公式、模型参数 | 拖滑块看曲线变形 | ⏳ 待建 |
| 图表探索 `chart-explore` | operate | 多数值图表 | 悬停读数、框选区间 | ⏳ 待建 |
| 时间序列预测实验 `forecast-lab` | operate | 时间序列 | 改序列、调窗口与平滑系数 | ✅（forecast-lab-v1） |
| 回归/相关实验 `regression-lab` | operate | 成对数值、变量关系 | 拖数据点看斜率/残差/R² | ✅（regression-lab-v1） |
| 文本分析实验 `text-lab` | operate | 文本、词表、情感 | 改语料与词典看分词/词频/情感 | ✅（text-analysis-lab-v1） |
| 传播模型实验 `sir-lab` | operate | 传染、扩散、级联 | 调传播率看峰值与阈值 | ✅（sir-v1） |
| 真代码运行 `code-run` | operate | 算法、代码 | 改代码看文本/图片输出 | ✅ 本地Pyodide白名单依赖；其他依赖逐项确认 |
| 邻接矩阵与网络结构 `network-matrix` | operate | 节点、边、可达性 | 点矩阵改边、删点看指标联动 | ✅ network-structure-lab-v1，仅无向无权 |
| 网络模型比较 `network-models` | operate | ER/WS/BA | 切模型、改参数/种子、换样本与复位 | ✅ network-models-lab-v1，3—40节点 |
| 代码分步执行 `code-step` | animate | 算法、流程 | 看执行到哪一行、变量怎么变 | ⏳ 待建 |
| 代码填空/改错 `code-fill` | assess | 算法、代码 | 补关键一行并验证 | ⏳ 待建 |
| 示意图逐步构建 `schematic-build` | animate | 流程、结构、公式 | 看骨架→标注的构建过程 | ⏳ 待建 |
| 可拖拽关系网络 `network-drag` | operate | 网络、传播 | 拖节点/改边权看结构影响 | ⏳ 待建 |
| 时间轴回放 `timeline-play` | animate | 时间演化、叙事 | 拖动时间轴看状态变化 | ⏳ 待建 |
| 公式分步推导 `derivation-step` | explain | 公式推导 | 逐步展开并看旁注 | ⏳ 待建 |
| 归因瀑布/依赖图 `shap-waterfall` | explain | 模型解释、SHAP | 看每个特征贡献多少 | ⏳ 待建 |
| 热力图/矩阵探索 `heatmap-explore` | show | 相关系数、载荷矩阵 | 看矩阵并联动行列 | ⏳ 待建 |
| 术语卡/概念对照 `term-card` | show | 首次出现的定义 | 点开术语看解释与原句 | ⏳ 待建 |
| 随堂单选 `quiz-mcq` | assess | 易混概念、关键判断 | 作答并看解析 | ✅（quiz） |
| 排序/拖拽匹配 `quiz-order` | assess | 流程、步骤 | 排出正确顺序 | ⏳ 待建 |
| 情境决策题 `quiz-case` | assess | 案例情境 | 选方案并说明理由 | ⏳ 待建 |

**交付底线**：每节配方里至少有一个"可交付"交互；待建交互只能作为建议/能力缺口写清楚，
不能让学生端出现空白页。机器可读版本见 `backend/app/interaction_planner.py` 的 `PATTERNS`。
