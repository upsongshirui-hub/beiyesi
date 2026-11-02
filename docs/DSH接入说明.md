# DSH 接入说明

更新：2026-10-18。本文保留接入配置与排障入口。

2026-11-02 首版部署补充：当前教师课程编辑的 Word v12 路径，在确认范围与教学对象后，由独立执行器按 `docs/prompts/word_authoring_v12.md` 直接制作 Word、完整网页和实验，再审核／修订。后文的 QMD 导入说明适用于保留的兼容入口。服务账号接入条件可复用，真实 Word v12 验收应按 [首版交付计划](首版交付计划.md) 执行，不能用旧 QMD 验收脚本替代。

本机使用下述 DSH / 工具 / 百炼 CLI 制作配置；迁移设备需在目标服务账号下配置凭据，详见 [跨设备部署](跨设备部署.md)。

## 接法与配置

教师制作任务使用 **平台 → DSH → DeepSeek**。DSH 加载项目教学 skill，调用已注册 MCP 工具；多模态工具使用 **百炼 CLI** 的已有登录态。平台负责教材范围、课件契约、预览、版本、确认和发布。

DSH 已经使用自己的 DeepSeek 配置，平台无需再填写一份 DeepSeek API。DeepSeek 做理解、规划、起草和审核；百炼提供 Wan 视频、CosyVoice 配音、视觉识别等能力。教师只设置教学目标、制作方向和音色。

安装与启动前检查：

1. 在服务账号下配置 DSH 的 DeepSeek 连接和百炼 CLI 登录。
2. 运行 `python tools/provision_tools_runtime.py`，准备项目内运行时、百炼 CLI 2.1.0 和 Koffi Windows 本地依赖。
3. 在 `backend/.env` 设置：

```dotenv
JINKE_MODEL_TRANSPORT=dsh
JINKE_TOOL_TRANSPORT=dsh
JINKE_MEDIA_TRANSPORT=bl
VIDEO_MODEL=wan2.6-t2v
TTS_MODEL=cosyvoice-v2
TTS_VOICE=longxiaochun_v2
OCR_MODEL=qwen3-vl-plus
```

DSH 默认读取服务账号的 `~/.dsh`。需要指定现有配置时，设置 `JINKE_DSH_CONFIG_HOME`；需要选择现有百炼 profile 时设置 `JINKE_BL_CONFIG=default`，百炼配置目录可用 `JINKE_BL_CONFIG_HOME` 指定。`JINKE_BL_BIN` 可指向 CLI 的 `.mjs` 或原生可执行文件，不能指向 shell 脚本。主模型可通过 `JINKE_DSH_PROVIDER` / `JINKE_DSH_MODEL` 指定，但必须与 DSH 模型目录一致。

运行时通过 `node tools/dsh/runtime.mjs` 接受 stdin JSON。`inspect` 只检查配置，不表示网络调用成功；`initialize` 验证 SDK 启动；真实任务的 `evidence.network_verified=true` 才表示本次已调用模型。平台状态接口不展示密钥。

## 已实现的执行入口

- 正文整理、交互规划、资源起草、审核、讲稿和视频方向设计：统一 `DshProvider`。
- OCR、联网资料检索、视频：统一 MCP 调度器；DSH 模式不再经过旧 OCR spike 桥。
- 配音：`DshSpeechProvider` 调用百炼 CLI，句子音频仍按内容缓存；没有词时间戳时明确使用空词列表。
- 视频：先提交，再查询同一任务；平台重试同一教材和描述会复用持久任务号。提交状态不确定时停止自动重提，防止重复收费。
- 工具执行只暴露平台指定的工具，参数必须与确认内容一致；同一会话重复调用返回已有执行结果。

原有 QMD 是平台的 `jinke-teaching-qmd` 契约。DSH 并无要求全平台改用的课件格式，正文、公式、表格和实验仍由原校验器检查，学生端继续运行注册模板。

导入含两个明确阶段：上传 Word/PDF 后先解析原文件与目录；教师确认范围后，DSH 将内容转换为统一 QMD 格式，再自动生成交互、实验与测验。旧版 `.doc` 先由 LibreOffice 转为可解析文件；无文本层的扫描页先逐页转图片，由 DSH 调用百炼 CLI 识别后并入教材。教师无需自行转换文件或手工编写 QMD。

视频、配音及 OCR 的调用路径为 **平台 → DSH → 注册 MCP 工具 → 百炼 CLI → 百炼模型 API**。CLI 使用已有 profile 的 API 凭据；制作不以免费额度为前提，允许按量付费。API 调用认证与控制台登录是两回事：前者用于调用模型，后者用于修改账号计费或停用策略；控制台登录过期本身不代表视频 API 不可用。

每个制作阶段使用独立 DSH profile、会话和目录，凭据从现有配置读取。平台保留生成缓存、审核与发布门禁，DSH 不拥有发布工具。通道失败明确报错，不自动回退供应商 API。

## 视频与运行依赖

教师导航中的“教学视频”可按主题、教学对象、讲解要求、目标时长和声音独立制作，参考课件可选。DSH 编写脚本和分镜，通过百炼 CLI 配音，再调用本地渲染与 FFmpeg 合成带讲解和字幕的 MP4。成品可独立下载或由教师选择插入课件；课件制作和发布不要求有视频。

新部署需准备 FFmpeg／FFprobe 和启动器锁定的 Playwright 依赖。Windows 使用已安装的 Edge，其它环境可安装 Playwright Chromium。独立渲染服务与导出见 [渲染与导出说明](视频制作-独立渲染服务与导出.md)。

DSH 官方连接使用 settings 中的 baseURL，或 `JINKE_DSH_BASE_URL`，缺省为 `https://api.deepseek.com`。百炼 CLI 使用自身 profile 的凭据与端点。模型是否可调用应以当前任务返回的证据为准。

## 技能与排障

`tools/dsh/skills/lesson-authoring/SKILL.md` 是自动加载的课件制作技能。各阶段只加载相关参考；技能与引用文件内容影响指纹，修改后旧制作缓存失效。生成证据记录实际调用技能、版本及参考文件。算法能力仍需平台契约与渲染器支持。提案和版本管理见 [技能包调用与平台内迭代](技能包调用与平台内迭代.md)。

回归测试默认不调用真实模型，`JINKE_DSH_E2E=1` 才运行真实 DSH 样章验收。原 `api` / `direct` 路径保留为显式兼容模式，切换需修改配置并重启。

真实生成成功后若验收脚本中断，可运行 `python tools/verify_dsh_courseware.py <artifacts 下已保存的教师样章测试目录>` 恢复检查，避免重复生成。该工具只接受隔离 pytest 数据；`--publish` 检查隔离数据库中的发布。`python tools/verify_dsh_media.py TASK_ID` 只查询已提交媒体任务，不重新生成视频。
