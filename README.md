# 贝叶斯 · 智能教学平台

> 首版目标是可维护的师生网站和别人能复现安装的开源项目。优先采用单机 Windows、单网页进程、独立生成执行器、PostgreSQL 和持久文件目录，复用已验证的运行方式；不要求先完成全部 JSON 迁库。Linux／Docker 为可选路径，已有适配和验收证据保留，不作为 Windows 首发前置。当前仍在隔离验收，原安装／私有预览仍使用 SQLite，目标服务器、公网和真实供应商验收另行记录。见 [首版交付计划](docs/首版交付计划.md) 和 [实施状态](docs/贝叶斯实施状态.md)。

教师端包含课件制作和独立教学视频制作；学生端提供课件学习与 AI 助教。教师发布课件版本，学生按授权学习，阅读进度回传教师班级学情。

## 启动与配置

- Windows 本机：双击 `start_platform.cmd`，访问 http://127.0.0.1:8000/login，选择教师或学生入口。
- 重启：`start_platform.cmd -Restart`。端口冲突时可用 `start_platform.cmd -Port 8010`。
- 平台配置：`backend/.env`；DSH 和百炼配置按服务账号读取。模型接入见 [DSH 接入说明](docs/DSH接入说明.md)。
- 首版 Windows 部署：安装准备见 [跨设备部署](docs/跨设备部署.md)，公网入口与验收见 [Windows＋Cloudflare 入门](docs/Windows与Cloudflare入门.md)。完整平台使用 Windows 后端和 Cloudflare Tunnel，不能仅上传到 Cloudflare Pages 运行。
- 可选 Linux 单机路径：见 [安装、停止、更新与备份](docs/Linux单机部署.md)。Linux／Docker 的验证范围独立记录，不阻塞 Windows 首发。
- 现有 SQLite 账号与历史记录迁入独立空 PostgreSQL：见 [PostgreSQL 迁移](docs/PostgreSQL迁移.md)，默认只读检查，显式停机确认后才能复制。
- 可选的教材、草稿历史与讲解入库：见 [文档元数据入库](docs/文档元数据入库.md)，默认仍用 JSON，首版单机部署不要求启用，停机导入后才显式切换。
- 讲解自动重做偏好与账本：见 [讲解偏好与账本入库](docs/讲解偏好与账本入库.md)，独立显式导入，避免并发覆盖或恢复后误读旧开关。
- SQLite/PostgreSQL 与教材、音视频成套备份及隔离恢复：见 [站点备份与恢复](docs/站点备份与恢复.md)，只还原至新目录与空库，启动时禁自动续跑旧任务。
- 管理入口：`/admin/login`。首次由操作者运行 `python -m app.cli init-admin` 创建自己的管理员，无公共默认账号。
- 账号开通：默认 `REGISTRATION_MODE=invite`，管理员创建账号并签发激活码；已有账号和密码继续使用。详见 [账号开通](docs/公开部署与账号开通.md)。
- 启动异常：见 [启动与重启常见问题](docs/启动与重启常见问题.md)。

## 功能与维护入口

| 系统 | 当前流程 | 主要代码 |
|---|---|---|
| 教师课件制作 | Word 确认范围与教学对象 → DSH 按 v12 制作 → 审核/修订 → 按需讲解与发布；原有 PDF/资源入口保留 | `backend/app/word_authoring.py`、`tools/dsh/`、`web/` |
| 教师视频制作 | 输入主题和讲解要求、生成脚本与配音、渲染、下载；参考课件可选 | `backend/app/video_authoring.py`、`backend/app/render_service.py` |
| 学生学习与 AI 助教 | 读取已发布版本、课内互动与 Python 实验、课件答疑 | `student/qianduan/yuanma/`、`backend/ai_zhujiao/` |
| 双端联动 | 班级授权、不可变版本、阅读进度、教师班级学情 | `backend/app/course_publication.py`、`backend/app/learning_analytics.py` |

- [班级学情阅读同步](docs/班级学情阅读同步.md)：统计口径、权限与版本边界。
- [独立视频渲染与导出](docs/视频制作-独立渲染服务与导出.md)：渲染服务部署、PPTX 和离线包。
- [技能包调用与迭代](docs/技能包调用与平台内迭代.md)：读取、改进提案、审批升版和回滚。

`docs/prompts/word_authoring_v12.md`、`docs/skills/interactive-courseware/`、`tools/dsh/skills/lesson-authoring/` 及 `docs/interaction-authoring-rules.md`、`docs/narration-authoring-rules.md` 是程序实际读取的制作规则，属于运行资源。`docs/contracts/` 保存接口快照与评估基线。

## 接口与验证

[OpenAPI 快照](docs/contracts/openapi-current.json) 包含 **114 个路径、126 个方法**，生成日期为 **2026-10-18**。运行中的 `/openapi.json` 是接口依据；接口改变后执行 `.venv/Scripts/python.exe tools/dump_openapi.py` 重新生成，测试会对比实际应用与快照。

以下为历史版本验收记录，不能代替当前分支验收。2026-10-18 全流程验收：Python 1055 项通过、5 项跳过，另有 44 个子检查通过；JavaScript 225 项通过、1 项跳过；浏览器 UI 15/15 通过；学生端 TypeScript 检查与生产构建通过。隔离环境真实模型与浏览器主链路完成 11 个阶段。详细证据保存在本机 `artifacts/fullflow-20261018/REPORT.md`（不随部署包交付）。

自动生成的内容仍需教师复核。当前班级学情统计阅读记录，不代表知识掌握程度；测验、Python 运行及实验活动尚未形成完整的教师汇总成绩。当前部署证据以 [实施状态](docs/贝叶斯实施状态.md) 为准；对象存储、多实例和多服务器不属于首次部署条件。

## 目录

- `backend/`：后端、迁移与测试；`backend/data/` 为业务数据。
- `web/`：教师界面、登录页与课件渲染资源。
- `student/qianduan/`：学生端源码与构建产物。
- `tools/`：启动、打包、模型工具、制作技能与验证工具。
- `deploy/`：部署配置；`docs/`：必要操作说明和程序读取的规则、契约。
- `artifacts/`：本机测试证据与恢复备份，不是运行依赖，不进入部署包。

原创部分按 [Apache-2.0](LICENSE) 发布；第三方组件保留各自许可证，见 [公开范围与授权清单](docs/第三方授权与公开范围.md)。公开源码不含真实师生、教材、课件、媒体、数据库或供应商账号，模型服务费用由部署运营者自行配置和承担。
# 可选独立任务执行器

Word 与三类视频长任务可使用数据库状态和独立进程执行，见 [独立任务执行器](docs/独立任务执行器.md)。默认本地安装保持 embedded 模式；源码 Compose 显式启用 worker 模式。当前仍限定单个网页进程，真实供应商及完整容器验收另行记录。
