# Windows 后端与 Cloudflare 公网入口

首次部署优先使用 Windows 原生环境，保持一个网页进程、现有独立生成执行器、PostgreSQL 和持久业务文件目录。Cloudflare 提供公网入口；教案制作、账号、数据库、Word／实验／媒体与发布快照仍在 Windows 主机上运行和保存。

这条路径不要求先完成 Linux／Docker 适配，也不改变教师或学生的界面、制作提示词及业务流程。已有 Linux 资料和验证结果作为可选成果保留。

## Pages 与 Tunnel 的区别

Cloudflare Pages 主要发布静态站点，Pages Functions 使用 Cloudflare Workers 运行环境。当前项目需要 FastAPI、长驻执行器、本地文件、Word 或 LibreOffice、DSH 子进程和 FFmpeg，不能把仓库连接 Pages 后仅填写构建命令就运行完整平台。

Pages 项目会得到免费的 `项目名.pages.dev` 地址，但这个地址属于 Pages 项目，不能直接作为当前命名隧道的自有域名。只发布静态前端仍需要另外部署可访问的业务后端，并核对登录、同源 API 和资源路径；首发不为获取这个地址额外拆分现有平台。无域名时可使用下文的临时 Quick Tunnel 做有限测试，完整稳定入口仍按命名隧道与域名准备。

本项目选择 **Windows 完整后端＋Cloudflare Tunnel**。因此在 Cloudflare 中进入 Tunnel 相关设置，而不是 Pages 的“导入 Git 仓库”页面：

| 项目 | 本方案填写方式 |
| --- | --- |
| GitHub 仓库 | 用于保存源码与部署版本；私有仓库也可以，不需连接 Pages |
| Pages 框架预设 | 不填写，不创建本平台的 Pages 项目 |
| Pages 构建指令／输出目录 | 不填写；Windows 上按安装说明准备应用 |
| Tunnel 服务地址 | 当前电脑隔离测试先用实际本机回环地址，例如 `http://127.0.0.1:8000`，端口应与该隔离实例一致 |
| 正式公网主机名 | 有域名后配置，例如 `teach.example.com`；示例地址不是已发布站点 |

学生前端当前固定 `/student/`，登录和教师入口为 `/login`、`/teacher/`，API 为同源 `/api/v1`，公共前端资源为 `/portal-assets`。Tunnel 保留这一整套同源路径；不要把学生 `dist` 当成完整平台直接上传 Pages，也不要把供应商密钥放进前端构建变量。

## 先准备 Windows 隔离实例

1. 按 [跨设备部署](跨设备部署.md) 的 Windows 说明安装本机依赖并建立自己的虚拟环境；固定版本，避免同时升级 Python、Node 和制作工具。不要将其他电脑的 `.venv` 或 `node_modules` 直接当作可移植依赖。
2. 为验收使用独立的空 PostgreSQL 数据库、教材／媒体目录、运行账号和合成师生账号。一个网页进程和执行器必须读取同一数据库与文件配置；原安装保持独立，不把正式数据作为测试目标。
3. 按 [独立任务执行器](独立任务执行器.md) 使用 `JINKE_GENERATION_EXECUTION=worker`。先检查本机 `/api/v1/health`、三个角色的登录、执行器心跳与静态资源，再考虑公网入口。
4. 用实际运行账号验证文档导出、中文和公式字体、Edge／Playwright、FFmpeg 和供应商配置路径。安装或 COM 注册存在不等于后台运行通过。桌面 Office 的服务器无人值守支持及适用授权需另核对；必要时只评估项目已有 Windows LibreOffice 渲染配置，不扩展为业务重写。
5. 固定应用工作目录、环境变量和运行账号，选择合适的 Windows 进程托管方式。网页和执行器分别自启，验证重启、暂停和子进程清理，不使用自动重新提交付费任务作为恢复手段。

目前只有本机验证时，继续使用回环地址。没有域名或目标服务器不妨碍准备这些配置，不需要先创建 Pages 项目。

## 无域名时的有限 Quick Tunnel 测试

Quick Tunnel 可以为临时运行的本机服务生成一个随机 `trycloudflare.com` HTTPS 地址，无需把 GitHub 连接 Pages。它只适合有明确范围的短时外部访问测试；地址会随新建进程变化，没有生产可用性保证。**Quick Tunnel 不支持 Server-Sent Events（SSE）**，不能据此验证视频任务的流式状态或学生流式答疑，也不能宣称完整教学平台已正式上线。

先从 [官方下载页](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/downloads/) 获取适合系统的 Windows 安装包。仅下载 MSI 不等于已安装；运行 MSI 并完成安装后，重新打开 cmd，执行 `cloudflared.exe --version`。如果仍提示找不到命令，找到安装生成的 `cloudflared.exe`，用带引号的实际绝对程序路径加 `--version` 验证；不要把 MSI 文件路径当成程序路径。使用便携 EXE 时也应以实际文件名和路径验证，不假定它已加入 PATH。

确认本机 `cloudflared` 可运行后，在单独终端中运行下列命令。示例端口必须改为隔离实例实际端口；执行这条命令会把该实例提供给公网，应只使用合成账号和无隐私样例，供应商功能按测试授权控制。

```powershell
cloudflared tunnel --url http://127.0.0.1:8000
```

从命令输出复制本次生成的完整 HTTPS 地址，不使用文档中的假定地址。将它加入该隔离实例的 `ALLOWED_ORIGINS`，HTTPS 入口设置 `COOKIE_SECURE=true`，按正常停止／启动流程使网页和执行器读取一致配置；已有任务先暂停并确认停止。更换随机地址后同步更新允许来源，不能设置任意来源来省略配置。

如果需同时保留本机 HTTP 调试，使用单独的配置／会话测试；Secure Cookie 不应被当作可在普通 HTTP 下传送的会话。Windows 后端只信任来自本机连接器／反向代理的转发头，让应用正确识别外部 HTTPS；不要信任任意远端代理头。具体启动参数按所用入口核对，不能只改 `.env` 就假定代理头已生效。

限量检查根地址→登录页、静态资源、合成账号、样例课程及无敏感信息的下载。检查返回内容和浏览器网络错误，不能只看 HTTP200。SSE、真实付费制作和正式历史数据不属于这个临时地址的通过结论。测试完成后在该 `cloudflared` 终端按 Ctrl+C，确认随机公网地址已不可用；不删除应用数据或备份。

官方限制见 [Quick Tunnels](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/do-more-with-tunnels/trycloudflare/)。如当前系统已有 `cloudflared` 配置，先按官方说明核对其与 Quick Tunnel 的兼容情况，不覆盖原连接器配置。

## 有域名后创建正式命名隧道

Cloudflare Tunnel 不替代 Windows 主机：电脑／服务器、网页、执行器和连接器必须持续运行。正式使用选择稳定主机及域名；域名转入或由 Cloudflare 管理 DNS 的具体步骤按账号控制台指引完成。

1. 登录 Cloudflare 控制台，进入 **Networking → Tunnels**，选择 **Create a tunnel**，按界面创建 Cloudflare Tunnel，连接器为 `cloudflared`。以下名称以当前已确认界面为准，Cloudflare 后续可能调整入口或按钮名称。
2. 为隧道起一个清楚的名称，选择 Windows。按当前控制台给出的安装／启动指令，在目标 Windows 主机安装连接器。命令中的隧道 Token 是私有凭据，不粘贴到 GitHub、截图、共享文档或聊天报告。
3. 打开隧道详情的 **Routes** 标签，选择 **Add route → Published application**。例如子域名填写 `teach`、域名选择 `example.com`；Service URL 填写实际服务地址，例如 `http://127.0.0.1:8000`。如果界面将协议和地址分开，协议选择 HTTP，地址填写实际 `127.0.0.1:8000`；不要填教材目录或 GitHub 仓库地址。
4. 将应用 `ALLOWED_ORIGINS` 设为最终来源，例如 `https://teach.example.com`，`COOKIE_SECURE=true`，保持 `REGISTRATION_MODE=invite`、`SMS_MODE=disabled`。供应商配置只在 Windows 私有配置中保存，网页和执行器读同一份配置。
5. 网页监听回环地址，转发头只信任本机连接器来源。不要开放数据库端口；管理入口的远程访问按实际需要限制。Tunnel 建立不要求把本机应用端口直接开放到整个互联网。
6. 托管 `cloudflared`、网页、执行器和 PostgreSQL，使其在重启后按同一账号／配置恢复。断开远程桌面后检查网页、文档渲染和制作工具是否仍能运行，不能只验证交互式桌面会话。
7. 从外部网络验证最终域名的 DNS、证书、登录、教师／学生权限、资源和媒体 Range 请求、Python运行、SSE、上传下载，以及停止／重启后的任务处理。不额外触发重复付费制作来测试代理。

需要轮换隧道 Token 时，进入 **Networking → Tunnels → 选择隧道 → Overview**，在右侧 **Refresh token** 区域选择 **Rotate token**，再按最新安装指令更新各连接器使用的 Token。轮换会阻止旧 Token 建立新连接，但不会自动断开已连接的副本；发生泄露时还需按 [官方 Token 处置说明](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/configure-tunnels/remote-tunnel-permissions/) 清理现有连接。不要把轮换后的 Token 写入文档或仓库。

可以选择 Cloudflare Access 额外限制试用入口；平台原有管理员、教师、学生授权仍必须保留。网站登录页可访问，不等于访客获准调用运营者的模型额度。由管理员开通受邀账号，明确教师生成、配音／视频和学生AI的供应商、授权范围与费用承担方式。

命名隧道和 HTTPS 并不自动证明生产功能通过，仍需按实际目标环境留证。官方流程见 [Cloudflare Tunnel 入门](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/get-started/)。

## 数据、更新与备份

GitHub 只保存经过审核的源码、依赖锁文件和无密钥配置示例；真实数据库、账号、教材、课件、视频、发布快照、供应商 API Key／CLI 登录配置与 Tunnel Token 均不上传。仓库设为私有也不代替这些排除规则。

PostgreSQL 和教材／课件／音视频／发布快照来自同一停机边界，使用 [站点备份与恢复](站点备份与恢复.md) 的成套工具，恢复到新目录和空库后再启动核对。服务器以外保留一份受控备份。Cloudflare Tunnel 与 GitHub 源码备份都不能替代业务数据库和文件备份。

更新时记录源码版本、环境、数据库与文件快照及恢复结果。已经写入新数据的站点不能直接切回旧 SQLite 丢弃新数据；先停止写入并保全最新快照，再选择修复或成套恢复。已有历史数据迁移必须保留账号ID、密码哈希、课程、视频与发布历史，有缺失引用时先有依据处理，不重新注册或生成代替迁移。

## 当前说明与验收边界

本文件提供 Windows＋Cloudflare 的部署流程。Windows 目标服务器、文档后台运行、命名隧道、正式域名／HTTPS 和完整真实业务均须分别实际验证；文档、配置准备、GitHub提交或临时免费地址可访问都不能代替这些结果。已有 Linux／PostgreSQL、合成业务和公开克隆安装证据只证明各自报告列出的范围。
