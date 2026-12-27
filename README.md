# 智商博学（SMART BUSINESS · BROAD LEARNING）

> **面向高校新商科的开源人工智能教学平台** —— 将教材解构、交互式课件制作、内置离线 Python / Jupyter 实验、一句话动态板书讲解视频、经管虚拟仿真实验与多维班级学情融为一体。

[![Baseline](https://img.shields.io/badge/baseline-%E6%99%BA%E5%95%86%E5%8D%9A%E5%AD%A6v1.0-1f6f54)](https://github.com/upsongshirui-hub/beiyesi/releases)
[![License](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/Python-3.12%2B-3776AB.svg)](backend/pyproject.toml)
[![Node.js](https://img.shields.io/badge/Node.js-24.12%2B-339933.svg)](package.json)

- **当前开源发展基线**：`智商博学v1.0`（2026-12-27）
- **研发背景**：源自扬州大学商学院新商科数智化教学探索，秉持「**人工智能技术内驱 + 师生创造力共创**」与「**打破学与教、产业与学校、教学与科研的界限**」理念。
- **公开边界**：本仓库提供完整可运行源码、原创功能示意插图、合成测试样例与部署模板；真实师生账号、教材与课程资产、业务数据库与生产密钥均由各部署站点独立维护。

---

## 核心功能全景（v1.0）

### 1. 首页「一句话生成教学讲解视频」体验工坊（`/home`）
- **极简创作**：已授权师生在首页输入一句教学主题（可选上传 `.docx` / `.pdf` / `.txt` / `.md` 参考材料），即可自动完成脚本编导、结构化质检、语音合成与动态板书视频渲染。
- **多时长与多音色**：支持 `30 / 60 / 90 / 120` 秒预设及 `15–120` 秒自定义时长，内置 4 种教学讲解音色，并按账号实施每日额度控制（取消或失败自动退还额度）。
- **高清板书与成片管理**：内置 28 种矢量 SVG 教学图标（无系统 Emoji 字体依赖，Linux 无头渲染零方框）、KaTeX 公式三层排版与防遮挡同步字幕；配套「我的课程」浮窗支持搜索、本地 MP4 导入、置顶、在线播放、下载与移除。

### 2. 教师工作空间与智慧教学智能体（`/teacher/`）
- **教材解构与教学网页制作**：上传 Word 教材，确认章节范围与教学对象后，由教学智能体协同生成结构化教案、交互式教学网页与配套实验代码，支持自动质检、教师按需提出修订意见并多轮复核。
- **独立「智慧讲解agent」**：面向未发布或已发布教学网页按小节制作同步语音讲解与动态板书微课视频，也支持教师自由输入主题制作自主教学视频；支持学生视角实时预览（含小节灯泡入口与目录栏讲解标识）。
- **作业审核智能体**：审阅学生提交的交互式 HTML 报告与 Jupyter 分析作品，支持评语反馈、公开展示推荐与一键撤下。
- **多维班级学情分析**：按「**阅读进度**」「**自测结果**」「**实验结果**」三个独立维度追踪班级学习画像，支持多班级正确率对比曲线、8 章实验进度/质量下钻与只读学生代码审阅。

### 3. 学生学习空间与内置离线 Jupyter 实验台（`/student/` & `/lab/`）
- **沉浸式课堂阅读**：按小节阅读互动教学网页，内置正文伴读朗读、小节智慧讲解与知识图谱一键切换，自动同步阅读进度与课堂自测。
- **零配置浏览器端 Jupyter Notebook 实验台（`/lab/`）**：基于离线 Pyodide 运行时，直接在浏览器中运行 Python（支持 `numpy`、`pandas`、`scipy`、`matplotlib`、`scikit-learn`、`networkx`），支持数据表与中文图表渲染、自动补跑未执行前置单元、`.ipynb` 导入导出、检查点自动判分与教师演示模式（零写库）。
- **启发伴学与知识图谱**：内置智能助教实时答疑与知识点关联复习，帮助学生构建完整知识网络。

### 4. 经管虚拟仿真实验（`/student/shijian` & `/xiaozhen/`）
- 涵盖咖啡店经营与财务、银行授信与风控、采购库存与国际贸易、商圈定价博弈、消费数据挖掘与政策沙盘等多角色岗位实训与专项决策训练。
- 公开开源版默认内置可独立运行的银行信贷与咖啡经营等实验入口及开源占位图像；完整像素小镇大地图资源包需按授权另行配置。

### 5. 公开课程书架、作业展厅与团队主页
- **课程选择（`/classrooms`）**：公开展示已发布互动课程与体验入口。
- **作业展示（`/assignments`）**：展示经教师审核推荐的优秀学生交互式研究报告与实证分析作品，形成可沉淀的能力档案。
- **中英文切换与全站反馈**：共享顶栏支持中英双语切换、登录态多角色快捷切换与建议反馈收集。

---

## 系统架构与技术栈

```mermaid
flowchart LR
    U[师生 / 管理员浏览器] --> W[Web 门户与工作台<br/>web/ · 原生 ES Modules + CSS]
    U --> S[学生端 SPA<br/>student/qianduan/ · React + TS + Vite]
    U --> L[内置实验台 /lab/<br/>Pyodide WASM · 浏览器端 Python]
    W & S --> API[FastAPI 后端服务<br/>backend/app/ · REST + SSE]
    API --> DB[(PostgreSQL / SQLite<br/>SQLAlchemy + Alembic)]
    API --> STORE[(本地文件 / QMD / 媒体存储)]
    API --> WORKER[独立异步任务执行器<br/>generation_worker]
    WORKER --> DSH[DSH + MCP 工具运行时<br/>tools/dsh/ · tools/mcp/]
    WORKER --> RENDER[无头浏览器 + FFmpeg<br/>动态板书视频渲染引擎]
```

| 层级 | 主要技术 |
| --- | --- |
| **后端服务** | Python 3.12+、FastAPI、Uvicorn、SQLAlchemy 2、Alembic（当前迁移终点 `20261223_experiment_lab`）、SQLite / PostgreSQL (`psycopg`) |
| **教师端与官网门户** | 原生 HTML5 / CSS3 / ES Modules、KaTeX、自定义离线动效与 SVG 矢量图标体系 |
| **学生端与实验台** | React、TypeScript、Vite、TanStack Query、pnpm、Pyodide 0.27.7（浏览器端科学计算内核） |
| **智能体与媒体管线** | Node.js 24.12+、DSH (`@deepseek-ai/dsh`)、MCP Server、Playwright / Chromium、FFmpeg / FFprobe |
| **部署与质量门禁** | Docker / Docker Compose、Linux systemd + Nginx、统一验证工具 `tools/jinke_verify.py`、GitHub Actions |

---

## 主要访问入口

| 路径 | 用途 |
| --- | --- |
| `/home` | 智商博学项目主页、校园/功能隧道与「一句话生成教学讲解视频」体验工坊 |
| `/classrooms` | 公开课程书架 |
| `/assignments` | 学生优秀作业公开展厅 |
| `/team` | 团队介绍与办学理念 |
| `/teacher/` | 教师工作空间（教材制课、智慧讲解agent、作业审核智能体、班级学情） |
| `/student/` | 学生学习空间（我的课程、课堂阅读、知识图谱、智能助教、经管实验） |
| `/lab/` | 内置浏览器端 Jupyter Notebook Python 实验台 |
| `/xiaozhen/` | 经管虚拟仿真实验入口 |
| `/admin/login` | 管理员控制台登录（账号管理、班级与系统配置） |

---

## 目录结构

```text
beiyesi/
├── backend/                # FastAPI 后端、数据模型、Alembic 迁移、智能助教、经管仿真与后端测试
│   ├── app/                # 核心业务接口（认证、课程、Word 制课、首页视频、实验台、学情、作品审核）
│   ├── alembic/            # 数据库迁移脚本（head: 20261223_experiment_lab）
│   ├── ai_zhujiao/         # 学生端智能助教模块
│   ├── shijian/ & xueyuan/ # 经管实训与学苑后端接口
│   └── xiaozhen_app/       # 经管虚拟仿真引擎与独立子应用
├── student/qianduan/       # React + TypeScript 学生端前端源码与 pnpm 锁文件
├── web/                    # 项目主页、视频体验工坊、教师端、管理员端、Jupyter 实验台与课件播放器
├── xiaozhen/               # 经管仿真实验前端页面、样式与开源占位资源
├── tools/                  # DSH/MCP 工具运行时、验证工具 jinke_verify.py、源码打包与备份迁移工具
├── deploy/                 # Linux 单机部署模板（systemd / Nginx / server.env.example）
├── docs/                   # 部署手册、功能地图、作者与讲解规则、第三方授权说明
├── .github/workflows/      # GitHub Actions 自动化验证流水线
├── Dockerfile / compose.yaml # 容器化构建与编排配置
├── LICENSE / NOTICE        # Apache-2.0 许可证与版权声明
└── academy-catalog.json    # 学苑公开课程目录数据
```

---

## 快速开始

### 方式一：本机开发与试用（推荐）

前置环境：**Python 3.12+**、**Node.js 24.12+**、**pnpm 11.19.0**。以下命令均在仓库根目录执行；若仅体验门户、账号与课堂界面，模型 API 密钥可先留空。

#### Linux / macOS
```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements-lock.txt -r backend/requirements-xiaozhen.txt
.venv/bin/python -m pip install --no-deps -e backend

npm ci
npm install --global pnpm@11.19.0
pnpm --dir student/qianduan install --frozen-lockfile
pnpm --dir student/qianduan run build --manifest

cp -n backend/.env.example backend/.env
mkdir -p backend/data
.venv/bin/python deploy/linux/run_with_env.py --env-file backend/.env -- .venv/bin/python -m alembic -c backend/alembic.ini upgrade head
.venv/bin/python deploy/linux/run_with_env.py --env-file backend/.env -- .venv/bin/python -m app.cli init-admin
.venv/bin/python deploy/linux/run_with_env.py --env-file backend/.env -- .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

#### Windows PowerShell
```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements-lock.txt -r backend/requirements-xiaozhen.txt
.\.venv\Scripts\python.exe -m pip install --no-deps -e backend

npm ci
npm install --global pnpm@11.19.0
pnpm --dir student/qianduan install --frozen-lockfile
pnpm --dir student/qianduan run build --manifest

if (!(Test-Path backend/.env)) { Copy-Item backend/.env.example backend/.env }
New-Item -ItemType Directory -Force backend/data | Out-Null
.\.venv\Scripts\python.exe deploy/linux/run_with_env.py --env-file backend/.env -- .\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini upgrade head
.\.venv\Scripts\python.exe deploy/linux/run_with_env.py --env-file backend/.env -- .\.venv\Scripts\python.exe -m app.cli init-admin
.\.venv\Scripts\python.exe deploy/linux/run_with_env.py --env-file backend/.env -- .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

启动后访问：
- 项目主页：`http://127.0.0.1:8000/home`
- 管理员登录：`http://127.0.0.1:8000/admin/login`
- 教师工作台：`http://127.0.0.1:8000/teacher/`
- 学生学习空间：`http://127.0.0.1:8000/student/`

### 方式二：Docker Compose 部署

参照 [Linux 容器构建](docs/Linux容器构建.md) 与 [Linux 单机部署](docs/Linux单机部署.md) 准备环境变量后，可使用根目录 `Dockerfile` 与 `compose.yaml` 启动完整容器化服务（PostgreSQL + Web + 独立任务 Worker）。

---

## 进阶配置指南

| 能力 | 参考文档 / 工具 |
| --- | --- |
| **Linux 单机生产部署** | [docs/Linux单机部署.md](docs/Linux单机部署.md) |
| **PostgreSQL 迁移与备份恢复** | [docs/PostgreSQL迁移.md](docs/PostgreSQL迁移.md)、[docs/站点备份与恢复.md](docs/站点备份与恢复.md) |
| **AI 模型、DSH 与语音视频接入** | [docs/DSH接入说明.md](docs/DSH接入说明.md)、[docs/独立任务执行器.md](docs/独立任务执行器.md) |
| **离线 Pyodide 运行时准备** | `python tools/prepare_pyodide.py`（清单见 `tools/prepare_pyodide_manifest.json`） |
| **视频渲染浏览器准备** | `python tools/prepare_video_browser.py`（需系统安装 `ffmpeg` 与中文字体） |

---

## 质量自检与测试

仓库内置只读工程诊断与隔离测试入口 `tools/jinke_verify.py`（不影响正在运行的服务与正式数据）：

```bash
# 1. 环境与功能地图自检（只读，不启动服务）
python -B tools/jinke_verify.py doctor

# 2. 检验首页视频工坊与讲解模块接口测试
python -B -m pytest backend/tests/test_homepage_video.py backend/tests/test_experiment_lab.py -q

# 3. 检验开源源码打包边界
python -B tools/package_source.py --output artifacts/verification/public-source.zip
```

---

## 开源范围、素材边界与许可协议

- **开源原创素材**：首页隧道使用 9 张原创功能示意 SVG 插图（完整保留点击展开、自动滚动与快速首屏），团队页使用原创项目插图，学者页与经管实训使用开源占位图像。校园实拍照片与付费像素地图素材包未纳入本开源仓库。
- **许可协议**：本项目原创源码与自有素材采用 **Apache-2.0** 协议开源，详见 [LICENSE](LICENSE) 与 [NOTICE](NOTICE)。
- **第三方组件**：KaTeX、Noto Sans CJK SC 子集（JinkeCJK）、Pyodide、DSH、ECharts、Phaser 等第三方组件分别遵循其原上游许可，详细核对清单见 [第三方授权与公开范围](docs/第三方授权与公开范围.md)。
- **参与贡献**：欢迎通过 Issue 与 Pull Request 共建，提交前请阅读 [CONTRIBUTING.md](CONTRIBUTING.md) 与 [AGENTS.md](AGENTS.md)。
