# 贝叶斯 Bayes · 智能教学平台

贝叶斯把课件制作、学习和课堂实践放在同一个平台。教师可以从 Word 教材确认教学范围，制作教案与交互网页，复核后发布，并按需制作配套讲解。学生可以在课程中学习、使用助教、提交作品；教师可以审核作品并查看班级学习进度。

- [贝叶斯项目主页](https://8.153.90.49/home)
- 本版整理自 2026 年 12 月 5 日 R3 的程序源码，并同步 12 月 6 日的首页纵深隧道动效、功能介绍视频及首屏加载优化。公开版自带原创功能示意、合成样例和通用配置示例。真实课件、账号、作品、生产配置和数据均由各站点独立管理。

| 目录 | 内容 |
| --- | --- |
| `backend/` | FastAPI 服务、账号与课程、课件制作、作品审核、Alembic 迁移 |
| `student/qianduan/` | React 学生端，包含学苑书架与知识图谱 |
| `web/` | 项目主页、教师端、管理员端与课件预览 |
| `xiaozhen/` | 经管实验：银行信贷和咖啡经营实验前端 |
| `deploy/`、`docs/`、`tools/` | 配置示例、专业部署指引和本地验证工具 |

## 在本机试用

下面使用 Python 3.12、Node.js 24.12+、pnpm 11.19.0 和一个新 SQLite 库。命令在本仓库根目录执行；模型密钥可以先留空，浏览首页和登录入口不调用模型。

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

Windows PowerShell 使用 `py -3.12 -m venv .venv`，把 `.venv/bin/python` 换成 `.\.venv\Scripts\python.exe`；若 `backend/.env` 不存在，用 `Copy-Item backend/.env.example backend/.env`。初始化管理员时设置你自己的账号和密码。启动后访问 `http://127.0.0.1:8000/home`，管理员入口为 `/admin/login`。

正式单机部署可使用 [Linux 部署说明](docs/Linux单机部署.md) 与 PostgreSQL；想试 AI 制作时，再按 [DSH 接入说明](docs/DSH接入说明.md) 配置自己的模型、工具和媒体服务。大模型、配音和视频的实际可用性依赖部署者的供应商配置。

## 公开版素材与许可

首页隧道使用九张功能示意插图，保留点击展开、自动滚动和快速首屏；校园实拍照片未纳入开源版。团队页使用项目插图；学者页使用占位图像。公开版「经管实验」直接提供银行和咖啡实验，完整像素地图需要另外取得授权的素材包。示意动画不包含真实师生或教材。

本版的项目原创内容（含已纳入的协作代码）经授权按 Apache 2.0 发布，见 [LICENSE](LICENSE) 和 [NOTICE](NOTICE)。第三方组件按原许可分发，详见 [第三方授权与公开范围](docs/第三方授权与公开范围.md)。
