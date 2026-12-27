# 智商博学（SMART BUSINESS · BROAD LEARNING）v1.0

智商博学是一套面向高校新商科的开源人工智能教学平台，把教材解构、交互课件制作、在线 Python 实验、智慧讲解视频、经管仿真实验与多维班级学情放在同一个平台中。

- **当前开源基线版本**：`智商博学v1.0`（2026-12-27）
- 公开版自带原创功能示意、合成样例与通用配置示例；真实课件、账号、作品、生产配置和业务数据均由各部署站点独立管理。

## 核心能力（v1.0）

- **教师工作空间**：从 Word 教材确认教学范围，调用教学智能体制作教案、交互网页与配套实验，经审核与多轮修订后发布给班级；内置独立的 **智慧讲解agent**（小节动态板书讲解与自主教学视频）、**作业审核智能体** 与 **班级学情**（阅读进度 / 自测结果 / 8 章实验结果）。
- **首页教学讲解视频体验工坊**：支持已授权师生在首页输入一句话（可选上传 `.docx`/`.pdf`/`.txt`/`.md` 参考材料），自选时长（15–120 秒）与 4 种讲解音色生成同步字幕的动态板书 MP4，提供「我的课程」浮窗管理与每日额度控制。
- **学生学习空间与内置 Jupyter 实验台**：提供课程阅读、内置离线 Pyodide/Jupyter Notebook 实验台（`/lab/`，支持 `numpy`/`pandas`/`scipy`/`matplotlib`/`scikit-learn`/`networkx` 浏览器端运行与检查点提交）、智能助教、知识图谱复习与经管虚拟仿真实验。

| 目录 | 内容 |
| --- | --- |
| `backend/` | FastAPI 服务、账号与课程、课件制作、首页视频工坊、实验台接口、作品审核、Alembic 迁移（`20261223_experiment_lab`） |
| `student/qianduan/` | React 学生端，包含学苑书架、智能助教、经管实验与知识图谱 |
| `web/` | 智商博学项目主页、视频体验工坊、教师端、管理员端、内置 Jupyter 实验台与课件/讲解播放器 |
| `xiaozhen/` | 经管实验前端（银行信贷、咖啡经营等） |
| `deploy/`、`docs/`、`tools/` | 配置示例、Linux 部署指引、DSH/MCP 工具运行时与本地验证工具 `tools/jinke_verify.py` |

## 在本机试用

使用 Python 3.12+、Node.js 24.12+、pnpm 11.19.0 和全新 SQLite 数据库。命令在仓库根目录执行；模型密钥可以先留空，浏览首页和登录入口不调用模型。

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements-lock.txt -r backend/requirements-xiaozhen.txt
.venv/bin/python -m pip install --no-deps -e backend
npm install --global pnpm@11.19.0
pnpm --dir student/qianduan install --frozen-lockfile
pnpm --dir student/qianduan run build --manifest
cp -n backend/.env.example backend/.env
mkdir -p backend/data
.venv/bin/python deploy/linux/run_with_env.py --env-file backend/.env -- .venv/bin/python -m alembic -c backend/alembic.ini upgrade head
.venv/bin/python deploy/linux/run_with_env.py --env-file backend/.env -- .venv/bin/python -m app.cli init-admin
.venv/bin/python deploy/linux/run_with_env.py --env-file backend/.env -- .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Windows PowerShell 使用 `py -3.12 -m venv .venv`，将 `.venv/bin/python` 换成 `.\.venv\Scripts\python.exe`；若 `backend/.env` 不存在，使用 `Copy-Item backend/.env.example backend/.env`。初始化管理员时设置你自己的账号和密码；启动后访问 `http://127.0.0.1:8000/home`，管理员入口为 `/admin/login`。

正式单机部署参见 [Linux 单机部署](docs/Linux单机部署.md) 与 PostgreSQL 配置；如需启用 AI 课件/讲解视频制作，按 [DSH 接入说明](docs/DSH接入说明.md) 配置自己的模型、工具和语音服务。

## 公开版素材与许可

首页隧道使用九张原创功能示意 SVG 插图（保留点击展开、自动滚动与快速首屏），校园实拍照片未纳入开源版；团队页使用原创项目插图；学者页与经管实验对话使用开源占位图像。公开版「经管实验」默认提供银行与咖啡实验，完整像素地图需另行取得授权素材包。

本版项目原创内容（含已纳入的协作代码）按 Apache-2.0 许可发布，见 [LICENSE](LICENSE) 与 [NOTICE](NOTICE)。第三方组件分别遵守其原许可，详见 [第三方授权与公开范围](docs/第三方授权与公开范围.md)。
