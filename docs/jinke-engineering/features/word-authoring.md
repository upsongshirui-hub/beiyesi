# DSH 制作、审核与恢复

功能 ID：`word-authoring`。教师入口为 `/teacher/#editor` 中已确认 Word 教材的制作页。

可选独立执行模式见 [generation-execution](generation-execution.md) 和 [独立任务执行器](../../独立任务执行器.md)。该模式数据库保存权威任务状态，网页只入队，暂停确认和执行器异常处理须按该图验证；默认 embedded 保持原有本地行为。

## 子功能

- 固定教材范围后制作教案、完整网页和实验，执行审核及必要修订。
- 展示三阶段、服务器提供的一位小数进度、真实活动和用量。
- 生成中暂停；暂停后继续；失败后重试；通过后按教师要求修订复核。
- 成功状态显示“预览配套网页”“下载完整资源包”和讲解演示入口；未完成时保留原任务控制。
- 制作前读取 `/api/v1/word-authoring/capabilities`，逐项展示本地依赖缺项；提交接口也先检查，未就绪时返回 `503 WORD_RUNTIME_UNAVAILABLE`，不创建任务、工作区或模型调用。旧任务的查询、预览和资源包下载不检查当前供应商状态。

## 用户入口和实际操作

隔离实例通过测试夹具准备已确认教材与模拟运行器。在编辑页分别驱动制作中、暂停、失败和完成状态：点击暂停后等待服务端响应；继续与重试应携带原任务检查点；完成后提交一条修订要求并核对来源任务。一次刷新只查询状态，不能创建任务。

关键接口为 `/api/v1/word-authoring/jobs`、`/jobs/{id}`、`/pause`、`/bundle`。界面选择器为 `[data-word-action]`；进度条为 `[role="progressbar"]`。验收重试时同时核对请求数量与任务关联，不能只看按钮文字。

## 文件和现有检查

- `web/word-authoring.js`、`web/course-flow.js`、`web/word-authoring.css`。
- `backend/app/word_authoring.py`、`backend/app/word_progress.py`；DSH 适配在 `tools/dsh/word_authoring/`。
- 本地依赖诊断：`backend/app/runtime_readiness.py`、`tools/check_runtime.py`、`backend/tests/test_runtime_readiness.py`。现有能力字段保留，新增 `prerequisites_ready`、`checks`、`assessment`、`network_verified: false` 和检查边界。
- 单元：`tests/test_word_authoring_frontend.mjs`；DSH 目录内有关超时、检查点、共享资源和证据复用的 `.test.mjs`。
- 接口：`backend/tests/test_word_authoring.py`、`test_word_progress.py`。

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
