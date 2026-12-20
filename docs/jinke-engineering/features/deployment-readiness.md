# 本地制作依赖与交付边界

功能 ID：`deployment-readiness`。入口为 `tools/check_runtime.py`、目标平台启动器及 `tools/package_source.py`。

诊断只验证本地组件和版本元数据，不联网、不读取 CLI 凭据、不启动模型/浏览器/Word。教师 Word 制作接口沿用原凭据检查并在依赖缺失时阻断新任务，历史成果预览与下载继续可用。服务器发布目录必须保留项目根目录的 `package.json`、`package-lock.json` 与对应的 Node 依赖。复用旧发布的 `node_modules` 时也必须交付两份清单，否则制作依赖检查会拒绝新任务。发布检查应使用正式服务账号的实际环境验证 Word 制作所需依赖。

默认源码/部署包排除实际业务数据、配置、备份、旧成品及依赖副本。私有迁移须明确选择数据与配置并确认；SQLite 使用一致性快照。打包测试使用临时目录与合成凭据，不能读取或打包正式安装的数据。

本层没有独立浏览器旅程：品牌和账号页面由 `account-administration` 覆盖，制作页面由 `word-authoring` 覆盖。

```powershell
.venv\Scripts\python.exe tools\jinke_verify.py plan --feature deployment-readiness
.venv\Scripts\python.exe tools\jinke_verify.py run --feature deployment-readiness --layer api --output <新证据目录>
```

API 层在这里表示 Python 本地工具检查，包含打包边界、启动器、渲染配置、Pyodide 下载哈希边界与真实合成 PDF 页图片输出。它不证明干净系统安装、Windows Word 排版、Linux/Docker 构建或真实供应商调用。显式跨平台验收与 Docker 构建分别留证，不能把静态 Dockerfile 检查当镜像运行成功。构建资源准备见 `docs/Linux容器构建.md`；尚未完成的服务器部署见 `docs/贝叶斯实施状态.md`。

首版采用 Windows 原生运行，参考 [跨设备部署](../../跨设备部署.md)、[Windows＋Cloudflare 入门](../../Windows与Cloudflare入门.md) 和 [首版交付计划](../../首版交付计划.md)。保持一个网页、独立执行器、PostgreSQL 与持久文件目录；仅补验 Windows 运行账号、原生数据库服务、路径／权限、文档／浏览器／视频工具、进程托管与暂停清理、恢复后启动和公网同源入口。已有数据库／权限逻辑证据保留，不因系统选择变化重复扩大验证或重构。

Cloudflare Tunnel 连接实际 Windows 后端，不使用 Pages 构建指令或输出目录。无域名时只准备配置和本机隔离检查；Quick Tunnel 是有限的短时访问测试入口，不支持 SSE，不能用于宣称视频流式状态、学生流式答疑或正式上线验收通过。命名隧道／域名要单独验证 HTTPS、Cookie、Origin、SSE 和媒体读取，默认不通过隧道发布真实私有验收数据。

[Linux 单机原生部署](../../Linux单机部署.md) 与 `deploy/linux/` 中现有网页／执行器／反向代理模板保留为可选成果，不是 Windows 首发前置。模板只信任本机代理头以保留 HTTPS 资源地址。`.github/workflows/core-deployment.yml` 运行锁文件安装、相关离线回归、真实一次性 PostgreSQL 数据迁移／恢复检查和学生构建；本机检查通过与 GitHub 托管工作流真正运行分别记录，也不等于 Windows 目标服务器已通过。

`tools/verification/postgresql_site_acceptance.py` 是显式验收工具，不会被普通测试自动写入任意站点：仅使用命名为 acceptance 的本机 PostgreSQL 和独立数据目录，停机 seed 合成成果后，真实 HTTP 检查角色／资源／发布；浏览器实际运行本地 Pyodide、合成 MP4、学生课件路由与正文桥。它没有调用 DSH 或真实配音。`--read-only` 仅禁止改写业务夹具，登录仍会写会话／审计，因此恢复启动前比较数据库摘要，启动后的读回单独记录。测试依赖、模拟供应商和真实供应商不相互代替。

PostgreSQL 站点验收的字面配置复用 `deploy/linux/run_with_env.py`，无需额外安装 `python-dotenv`；JSON 配置入口保留。配置读取回归显式屏蔽该可选模块，仅验证环境加载与分发，不连接数据库或供应商。

源码／部署包包含 CI 和 Linux 模板，继续排除实际业务数据、供应商配置和私有备份。第三方范围见 [授权清单](../../第三方授权与公开范围.md)；PPTX 模板仅清除作者元数据，幻灯片及媒体部件保持字节一致。
