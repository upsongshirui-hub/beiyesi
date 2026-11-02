# 津课开发与验收入口

这套工具服务于津课代码的分析、修改和验收，不增加教师制作教案的步骤。顺序为：源码基线 → 功能地图与改动范围 → 选择检查 → 隔离执行 → 审查差异与证据 → 维护地图。

## 已接入的部分

1. 源码采用本地 Git 管理；`.gitignore` 排除真实数据库、教材、媒体、环境配置、依赖及验收产物。只对源码提交，不推送远端。源码回退不处理业务数据回退。
2. [五条核心流程地图](features/README.md) 记录入口、用户动作、保护范围、相关源码、验证和边界。
3. `tools/jinke_verify.py` 按功能或改动文件选检查，汇总日志、结果、差异与浏览器截图。数据和浏览器实例在临时目录运行，报告保留在指定证据目录。
4. [jinke-engineering 技能](../../.agents/skills/jinke-engineering/SKILL.md) 及根目录 `AGENTS.md` 让后续开发读取这套规则。模型、审查人数及测试范围依任务决定。
5. 独立审查验证工具的目录保护、隔离环境、失败处理和证据完整性；再用一次实际排查请求试用技能，发现问题后修正。

## 按顺序落地的用途

| 顺序 | 用在什么地方 | 产物与验收方式 |
| --- | --- | --- |
| 1. 源码基线 | 每次修改前后对照、发现越界、回退源码 | 本地 Git 提交；忽略正式数据和密钥；不自动推送 |
| 2. 功能地图 | 分析页面与接口关联，避免改一个按钮影响学生课件 | 五份地图记录入口、依赖、保护范围、验证证据与限制 |
| 3. 选择检查 | 按本次文件变更选择单元、接口和浏览器检查 | `plan` 解释范围；`run` 去重执行；未知路径明确报缺口 |
| 4. 分析、实施和复核 | 修复报错、调整局部界面、排查性能 | 先复现原因，再做局部修改；性能用相同工作量前后比较 |
| 5. 保存证据与维护 | 审查结果、后续接手、更新功能规则 | `report.json`、日志、截图、源码哈希、差异与独立审查结论 |

这属于开发侧接入，不在教师或学生界面增加按钮。项目内技能保留源码版本；本机技能目录中的 `jinke-engineering` 提供发现入口。以后可直接说“按津课工程验证流程修复这个问题”，也可显式使用 `$jinke-engineering`。修改技能后需同步本机副本。

## 日常命令

在项目根目录执行，以下均不启动正式 8000 端口服务：

```powershell
# 只检查运行环境、版本基线、忽略规则和功能登记
.venv\Scripts\python.exe -B tools\jinke_verify.py doctor

# 查看改动涉及哪些流程和已有测试，不运行测试
.venv\Scripts\python.exe -B tools\jinke_verify.py plan --files web/learning-analytics.js

# 单个功能的快速测试；省略 output 时生成唯一证据目录
.venv\Scripts\python.exe -B tools\jinke_verify.py run --feature student-analytics --layer unit

# 接口测试使用临时数据库和替代模型；不接入真实供应商
.venv\Scripts\python.exe -B tools\jinke_verify.py run --feature word-authoring --layer api

# 浏览器层的覆盖范围以功能地图和报告为准
.venv\Scripts\python.exe -B tools\jinke_verify.py run --feature course-preview --layer browser

# 例如：声明本次只允许这两个源码路径变化
.venv\Scripts\python.exe -B tools\jinke_verify.py scope --base HEAD --allow web/learning-analytics.js --allow tools/tests/learning-analytics.test.mjs
```

`--feature` 可重复；`--feature all --layer unit` 运行五条核心流程去重后的单元检查。`--feature all --layer all` 请求三层全跑；尚未登记的浏览器路径会作为缺失报告并返回失败。共享主题或入口文件涉及多个流程，`plan` 会列出全部，仍需根据实际改动判断是否增加截图对照。未映射文件不会悄悄视为已覆盖，需要先更新地图和登记。项目内证据目录仅允许 `artifacts/verification/`，已有非空目录会拒绝覆盖。

| 浏览器流程 | 当前自动检查范围 |
| --- | --- |
| 教材确认 | 真实教师登录、合成 Word 上传与解析、小节和教学对象确认、提交一次任务；制作运行时为替身 |
| DSH 制作 | 真实前端控制器的暂停、继续、重试来源、完成后的预览与整包下载入口；任务接口为合成边界 |
| 课程预览 | 隔离 iframe、完整样式/脚本资源、Worker 适配、讲解标记和浮窗、朗读提取；未执行真实 Python |
| 讲解发布 | 真实登录、完成课件到讲解页、替代模型和静音配音、教师确认、发布按钮及临时数据库版本/小节绑定 |
| 班级学情 | 真实前端控制器的分页、章节筛选、同名小节区分、刷新状态保持和窄屏布局；学情数据为合成边界 |

浏览器检查默认使用本机 Microsoft Edge 的无头模式，需要安装 `playwright` Python 包与 Edge。启动失败会记录失败，不会跳过后宣称通过。

## 报告如何解释

- `report.json`：实际命令、退出码、耗时、验证层、限制和源码是否被检查过程改变。
- `*-selected.log`：原始测试结果；失败时按日志定位，不把超时或未覆盖算成通过。
- `browser-<feature>/browser-report.json`：浏览器实际检查、截图和已知限制。组件检查与登录到发布的接口集成检查需按报告范围区分。
- `source-before.json`、`changes-before.diff`：此次测试开始时的源码哈希及工作区差异。临时数据库、教材、登录状态在退出后清理；证据不会随它们删除。

默认验证清除供应商密钥环境变量。Python 验证插件阻止打开正式数据和环境文件，并约束网络；Node 测试加载隔离网络保护，浏览器只访问本次临时服务器。这是工程验证防误操作机制，不是针对恶意代码的操作系统沙箱。无需为此安装新的生产依赖。

## 每次修改的收尾

确认原问题的触发路径已经验证；检查业务数据和学生课件保护范围；用 `git diff` 和 `scope` 排查越界；对涉及流程做独立复核；报告已经验证和仍未验证的行为。新功能或入口变化时同步更新功能地图及 `manifest.json`，避免文档逐渐落后。

`scope` 会列出相对基线的所有改动，包括任务开始前已有的改动。若工作区原本不干净，应先保存起始差异清单，再逐项区分；不要为让检查变绿而回退或提交他人的工作。Windows 下若需把中文 JSON 通过 PowerShell 管道保存，先设置 `$env:PYTHONUTF8='1'` 和 `[Console]::OutputEncoding=[Text.UTF8Encoding]::new()`。

真实 DSH 成品质量、首次依赖下载耗时、真实配音/视频、完整 Pyodide 实验和正式部署仍需与任务相匹配的专项实测。这套工具不会把替代服务的通过结果包装成供应商质量保证。参见 [上游方法与接入边界](UPSTREAM.md)。
