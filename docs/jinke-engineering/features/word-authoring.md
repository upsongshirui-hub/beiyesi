# DSH 制作、审核与恢复

功能 ID：`word-authoring`。教师入口为 `/teacher/#editor` 中已确认 Word 教材的制作页。

可选独立执行模式见 [generation-execution](generation-execution.md) 和 [独立任务执行器](../../独立任务执行器.md)。该模式数据库保存权威任务状态，网页只入队，暂停确认和执行器异常处理须按该图验证；默认 embedded 保持原有本地行为。

## 子功能

- 教师侧栏从“制作教学网页”进入，教材导入页可继续使用已有素材；「智慧讲解agent」已作为独立一级导航放在其下方，课程编辑与发布沿用原内部路由与检查点。查看已发布网页从教学网页库进入。
- 固定教材范围后制作教案、完整网页和实验，执行审核及必要修订。
- 展示三阶段、服务器提供的一位小数进度、真实活动和用量。
- 生成中暂停；暂停后继续；失败后重试；通过后按教师要求修订复核。
- 成功状态显示“预览配套网页”“下载完整资源包”，以及并行的“直接预览与发布”与“进入智慧讲解agent”入口；未完成时保留原任务控制。
- 后端使用 v2 执行请求显式传递任务身份及 `efficient-v1`，数据库模式不依赖任务目录中的 `job.json` 选择运行器。身份与工作区不匹配或协议不完整时明确拒绝，不静默回退 Windows 专用旧路径；未携带显式身份的旧协议保持兼容。
- 制作和审核以已确认的 `selected_blocks` 为范围，原 Word 全文只用于核对选区来源、公式和图片。任务公开视图及 context 保存同源范围摘要；摘要作为派生显示信息，不改变未修改输入的旧任务哈希。
- 打开旧课件、读取未完成任务、已有网页预览和资源包不重新执行新范围门禁；冻结内容、检查点和原状态保持。新生成与重试仍严格检查范围，不借读取兼容绕过提交校验。
- 制作前读取 `/api/v1/word-authoring/capabilities`，逐项展示本地依赖缺项；提交接口也先检查，未就绪时返回 `503 WORD_RUNTIME_UNAVAILABLE`，不创建任务、工作区或模型调用。旧任务的查询、预览和资源包下载不检查当前供应商状态。教师界面显示实际缺项，管理员 API 配置页另有“Word 教案制作”状态，读取同一能力接口并可刷新；核心模型的配置状态单独保留。

## 耗时诊断与复用（2026-11-29）

`tools/word_timing_report.py <任务工作区>` 只读拆分一个任务的启动/阶段交接、各阶段模型响应间隔与工具耗时（视觉、网页、依赖、渲染等），并标出对同一页面图片的重复视觉检查；没有工具记录的任务判为启动失败，不作耗时样本。数据库模式用 `--job-json` 提供导出的任务记录。服务器导出时需要：任务的 `created_at`/`updated_at`/`status`/`usage`/`revision_round`，以及工作区 `evidence/*/tools.jsonl`、`evidence/*/session.json`、`evidence/*/visual-inspection-*.json`。

依据 10-21 真实任务（67.1 分钟，其中视觉逐页 24.4 分钟、一次修订复核 31.7 分钟），efficient 工具做了三处调整：`inspect_images` 每页固定基础排版问题，额外核对写在 `focus`，制作/审核/修订/复核之间同一页面字节复用真实观察；重新渲染后字节未变的页面把原观察重新绑定到新路径并记录 `reused_from`（后端仍逐页核对当前路径与哈希）；默认并行 4 页（`JINKE_WORD_VISION_CONCURRENCY` 可调 1–6）。`render_docx` 追加 `layout_check.py` 的几何测量：页面墨迹越出版心（容差 8pt）、表格声明宽度或单元格宽度合计超过版心（Word 会按单元格宽度撑开）、图片宽于版心；只作旁证，不改变审核判定。工具账本新增 `duration_ms` 与目标路径，便于下次导出分析。提示词补充放在 `word_runtime_efficient.mjs` 的执行适配中，不改 v12 文件，以免改变旧任务的 `context_sha256`。

## 网页教学活动与自动走查（2026-11-29）

针对历史 8.1 成品的问题（“先提交再揭示”的曲线在提交前已全部画出、反馈不随输入变化、双情景冲击总量不同不可比、重做不恢复基准），制作链路分三层调整，不改 v12 文件：

- 活动设计：`word_runtime_efficient.mjs` 的执行适配用【网页教学活动】段替换原“交互模块成品基线”（后者把每个交互推向“滑块＋读数＋播放”）。要求先在 `analysis/interaction_design.md` 为每个候选活动写明易误解点、能区分两种解释的单一操作、学会的证据；按知识选择参数权衡/单步推进/先判断后揭示/双栏对照或保留静态图文，整节最多两三个。审核提示增加逐个活动核对“只改一个可比条件、反馈讲原因与适用条件、不把特定参数结论写成普遍规律”。
- 交互实现：新 MCP 工具 `install_activity_kit` 把 `tools/dsh/word_authoring/site_kit/activity-kit.{js,css}` 复制到 `output/site/assets/`，提供先判断后揭示、单步推进、基准快照与重置、与 Python 逐位一致的可复现随机数（`with_python_rng` 返回 `rng_reference.py` 源码）。只管活动状态，计算与反馈由各页按教材写。标记契约为 `data-activity` + `data-role`（task/controls/prediction/commit/next/reset/evidence/step/play/back/feedback/history/legend）。
- 审核漏检：`browser_check.py` 每次在新页面调用 `activity_audit.py`（AUDIT_VERSION=1）按契约走查：任务说明、反馈区、图例；先判断活动提交前证据隐藏、未判断不能提交、提交后证据出现且输入锁定；单步有状态变化；改动后重置回到加载时基准；390px 宽度不溢出、控件不出屏。errors 使 `check_site` 不通过；未声明 `data-activity` 的旧交互只给 warning。`evidence_reuse.mjs` 不复用没有当前版本 `activity_audit` 或其未通过的旧网页证据。

自动走查只证明活动行为，不证明交互贴合教材或反馈讲对；后者仍由审核者阅读判断。真实 DSH 是否按新规则产出需要一次真实生成确认。单元：`efficient_tools.test.mjs` 新增“activity kit installs real assets and check_site walks every declared activity”；`evidence_reuse.test.mjs` 覆盖无走查/走查失败不复用。

## 用户入口和实际操作

隔离实例通过测试夹具准备已确认教材与模拟运行器。在编辑页分别驱动制作中、暂停、失败和完成状态：点击暂停后等待服务端响应；继续与重试应携带原任务检查点；完成后提交一条修订要求并核对来源任务。一次刷新只查询状态，不能创建任务。

关键接口为 `/api/v1/word-authoring/jobs`、`/jobs/{id}`、`/pause`、`/bundle`。界面选择器为 `[data-word-action]`；进度条为 `[role="progressbar"]`。验收重试时同时核对请求数量与任务关联，不能只看按钮文字。

## 文件和现有检查

- `web/word-authoring.js`、`web/course-flow.js`、`web/word-authoring.css`。
- 网页活动：`tools/dsh/word_authoring/site_kit/`、`activity_audit.py`（由 `browser_check.py` 调用）。
- `backend/app/word_authoring.py`、`backend/app/word_progress.py`；DSH 适配在 `tools/dsh/word_authoring/`。
- 本地依赖诊断：`backend/app/runtime_readiness.py`、`tools/check_runtime.py`、`backend/tests/test_runtime_readiness.py`。现有能力字段保留，新增 `prerequisites_ready`、`checks`、`assessment`、`network_verified: false` 和检查边界。
- 单元：`tests/test_word_authoring_frontend.mjs`；DSH 目录内有关超时、检查点、共享资源和证据复用的 `.test.mjs`。
- 接口：`backend/tests/test_word_authoring.py`、`test_word_progress.py`。
- 数据库任务无 JSON 侧车的回归需从后端实际请求走到路由；纯函数通过或单独执行 LibreOffice helper 不能证明任务选中了正确运行器。路由测试与本地替代模型验证不证明生产环境已启用或真实 DSH 质量、耗时。

```powershell
.venv\Scripts\python.exe tools\jinke_verify.py plan --feature word-authoring
.venv\Scripts\python.exe tools\jinke_verify.py run --feature word-authoring --layer unit --output <隔离证据目录>
.venv\Scripts\python.exe tools\jinke_verify.py run --feature word-authoring --layer api --output <隔离证据目录>
```

## 通过证据与保护范围

记录实际点击、请求/状态变化、任务来源、进度值和可下载成果的内容断言。失败或暂停不得被显示为审核通过；未通过当前哈希校验的旧证据不得支持成功或进度。对同一任务重复暂停应避免重复发起。

保护正式 `backend/data/materials/word-authoring/`、原始 Word、已完成成果、发布快照和教师修订。开发验证不能重启正式服务或重复调用真实模型。

## 验证边界

模拟运行器验证的是本地编排、存储和恢复，不证明 DSH 网络连通、模型产物质量、真实耗时或付费量。进度也不是按时间推算的“预计完成百分比”。性能改动需要相同输入、相同验证口径的前后测量，分别列出模型与本地工具耗时。

依赖诊断只运行解释器元数据和 `node --version`，检查所选 Python（`JINKE_WORD_PYTHON` 或项目 `.venv`）、Node >=24.12、DSH/MCP 包及入口、v12 文件、所选浏览器、Word/LibreOffice、PDF 页渲染依赖、百炼 CLI/config 文件。Windows 默认仍用 Word COM 与 Edge；Linux 默认使用 LibreOffice Writer/Math 与 Playwright Chromium。安装或注册存在不能证明服务账号可启动浏览器、导出 Word、连接模型或有余额；逐页真实视觉检查、哈希绑定和 `word_render` 门禁均保留。

可配置 `JINKE_WORD_RENDERER=auto|word|libreoffice`、`JINKE_WORD_BROWSER_CHANNEL=chromium|msedge|chrome`，以及绝对路径 `JINKE_WORD_PYTHON`、`JINKE_WORD_BROWSER`、`JINKE_LIBREOFFICE_BIN`。诊断和实际工具使用同一份 `runtime_options.py` 选择规则；MCP 桥显式转交服务端设置，不把凭据传给生成的 Python。LibreOffice 每次使用独立配置与只读源文件副本，必须产生真实 PDF，再渲染全部页面；导出失败不能绕过审核。暂停和超时会清理转换进程。

单独执行 `tools/verification/cross_platform_smoke.py --output <新目录>` 可用合成两页 DOCX 实际走 MCP 提取、导出、页图片、本地网页 Pyodide 和 Python 实验，不启动 DSH 或调用模型。这是显式的本机依赖验收，不并入普通离线单元测试；需人工查看其两页图片和网页截图。它不验证百炼视觉内容判定、真实 DSH 或完整发布主链路。

可用 `.venv/Scripts/python.exe tools/check_runtime.py --scope all`（或 `word`、`video`、`narration`）离线输出 JSON；Linux 使用 `.venv/bin/python`。CLI 不加载 `.env`、不打开凭据/profile 内容，不启动 DSH、浏览器、Word、视频或配音，不安装依赖和访问网络。Word/配音的 DSH 配置因此标为未检查，退出码为 1；认证能力接口沿用已有 DSH inspect 元数据检查配置，不把它当作网络验证。视频诊断另查实际所选 Python、Playwright 及匹配版本浏览器文件、FFmpeg/FFprobe；配音诊断针对 DSH → 百炼 CLI 通道，未覆盖旧直连 SDK。CLI 的成功仅表示所选范围的本地前提齐备。
