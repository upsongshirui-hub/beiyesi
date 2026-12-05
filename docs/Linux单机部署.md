# Linux 单机部署：首版安装、运行与恢复

首版固定为 Ubuntu 24.04 x86_64、Python 3.12、Node.js 24.12.0、PostgreSQL 16，一个网页进程和一个独立生成执行器。教材、Word、网页、实验、音视频、发布快照与现有 JSON 保存到持久目录；不要求继续迁移 JSON，也不启动多个网页副本。SQLite 兼容入口保留。

2026-11-02 已在独立 Ubuntu/WSL Linux 目录执行新的 venv、锁文件 Python 安装和 npm 安装、完整 Alembic 初始化、非超级用户 PostgreSQL、真实 HTTP 管理员登录及独立执行器心跳。该演练未覆盖正式服务器、域名、真实历史数据和付费供应商；Docker 不作为这条路径的前提。后续业务/浏览器/恢复验收以同批交付证据为准，不能用依赖安装或合成成果替代真实 DSH 制作。公开源码的许可和历史审计仍须完成。

## 1. 目录与系统依赖

源码按已核对的提交号放在 `/srv/bayes/releases/<版本>/`，`/srv/bayes/current` 指向当前版本。业务文件统一放 `/var/lib/bayes/data`，浏览器放 `/var/lib/bayes/browsers`，配置在 `/etc/bayes`，私有备份在 `/var/backups/bayes`。备份不放源码仓库或网站静态目录。

以下系统安装由维护者执行，应用进程用专属 `bayes` 账号运行，不共用 root，也不共用开发电脑的供应商登录目录：

```bash
sudo apt-get update
sudo apt-get install -y python3.12 python3.12-venv postgresql-16 postgresql-client-16 \
  libreoffice-writer libreoffice-math ffmpeg poppler-utils fonts-noto-cjk \
  fonts-liberation ca-certificates curl xz-utils git
sudo useradd --system --create-home --home-dir /var/lib/bayes --shell /bin/bash bayes
sudo install -d -o bayes -g bayes -m 0750 /srv/bayes/releases /var/lib/bayes/data \
  /var/lib/bayes/data/materials /var/lib/bayes/data/media /var/lib/bayes/data/ocr-queue \
  /var/lib/bayes/browsers /etc/bayes /etc/bayes/dsh /etc/bayes/bailian /var/backups/bayes
```

从 Node.js 官方发行渠道安装 **24.12.0** 到 `/opt/node`，先核对官方 SHA256/签名，保留安装来源和版本记录。目标 `/opt/node/bin/node --version` 应为 `v24.12.0`，且同目录有 npm。不要使用 Ubuntu 仓库中低于 24.12 的 Node，也不要复制 Windows 的 node_modules。本轮实测 Node v24.12.0、Python 3.12.3；后续安全升级需重新验证锁文件安装。

将已审查的公开源码放入一个全新版本目录。下面 `<版本>` 必须替换为实际版本，不使用示例名直接启动。以 `bayes` 用户进入该版本目录，设置本次安装 PATH：

```bash
export PATH=/opt/node/bin:/usr/local/bin:/usr/bin:/bin
python3.12 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements-lock.txt -r backend/requirements-xiaozhen.txt
.venv/bin/python -m pip install --no-deps -e backend
.venv/bin/python -m pip check
npm ci --no-audit --no-fund
```

Python 和 Node 依赖都安装在当前 Linux 目录；不要链接旧项目的 venv/node_modules。保留安装输出，失败时不启动服务。

## 2. 学生页面、浏览器与运行资源

公开源码需要构建学生页面。完整部署包若附带成品，也应核对来源和指纹。以下使用锁定的 pnpm 11.19.0，不使用旧 npm 锁文件构建学生端：

```bash
cd student/qianduan
npm exec --yes --package=pnpm@11.19.0 -- pnpm install --frozen-lockfile
npm exec --yes --package=pnpm@11.19.0 -- pnpm run build --manifest
cd ../..
.venv/bin/python -B - <<'PY'
import json, sys
sys.path.insert(0, 'tools')
import start_platform as s
f = s.FRONTEND
inputs = [f/'yuanma'] + [p for p in f.iterdir() if p.is_file() and p.name != s.PREBUILT_STAMP]
stamp = {'sources': s.fingerprint(f, inputs),
         'dependencies': s.fingerprint(f, [f/n for n in ('package.json','pnpm-lock.yaml','pnpm-workspace.yaml')]),
         'publication': s.PUBLICATION_VERSION, 'output': s.fingerprint(f, [f/'dist'])}
s.validate_student_build(f/'dist')
(f/s.PREBUILT_STAMP).write_text(json.dumps(stamp), encoding='utf-8')
PY
.venv/bin/python -B tools/prepare_pyodide.py
.venv/bin/python -B tools/prepare_pyodide.py --check
```

Pyodide 固定为 0.27.7，工具逐项核对清单 SHA256。不要仅检查 index.html 是否存在。Word 排版及讲解视频使用当前锁文件安装的 Playwright Chromium：

```bash
sudo .venv/bin/python -m playwright install-deps chromium
PLAYWRIGHT_BROWSERS_PATH=/var/lib/bayes/browsers .venv/bin/python -m playwright install chromium
```

系统依赖安装用 sudo；下载浏览器和后续制作仍用 `bayes` 账号。LibreOffice、FFmpeg、字体与浏览器启动均须在目标机器检查。扫描 PDF/Word 的 OCR、TTS 和 AI 功能仍依赖供应商配置，不能因上述命令成功就宣称可用。

## 3. PostgreSQL、持久目录与私有配置

创建专用非超级用户及数据库，不向公网开放 PostgreSQL；用交互式密码输入，避免密码出现在命令参数或 shell 历史：

```bash
sudo -u postgres createuser --pwprompt --no-superuser --no-createdb --no-createrole bayes_app
sudo -u postgres createdb --owner=bayes_app --encoding=UTF8 bayes
```

本机 `pg_hba.conf` 使用 SCRAM 密码认证，仅允许所需的本地应用连接；生产环境不复制验收实例的私有 socket/trust 设置。应用连接串中的密码须 URL 编码。

复制 `deploy/linux/server.env.example` 为 `/etc/bayes/server.env`，设为 `bayes:bayes`、权限 `0600`。填写数据库、稳定的 `TENANT_ID`、实际 HTTPS 来源和供应商路径；新站可用 `.venv/bin/python -c 'import uuid; print(uuid.uuid4())'` 生成一次租户 ID，已有数据站必须保留原值。配置格式是字面 `KEY=VALUE`，不写变量替换、命令、反斜杠转义或行尾注释；数据库和 API 凭据只进入私有配置。不要把示例覆盖已有站点配置。

示例保留 `JINKE_DOCUMENT_STORAGE=json`、`JINKE_NARRATION_AUTO_STORAGE=json`。若迁移来源已入库，必须保留其真实模式，不能照抄 JSON；参见恢复报告。两个服务共同使用 `JINKE_GENERATION_EXECUTION=worker`、相同数据库和同一实际文件目录。

为兼容已有代码中少数固定 `backend/data` 位置，每个新版本目录的空 `backend/data` 可链接到 `/var/lib/bayes/data`；建立前确认它完全为空、没有需要保留的文件，不覆盖已有业务目录。实际备份始终使用 **`/var/lib/bayes/data` 真实路径**，不要把源码中的符号链接交给备份工具；归档工具拒绝数据根或内部的链接。

```bash
# 仅用于全新源码目录；目录非空时 rmdir 会失败，应停下核对。
rmdir backend/data
ln -s /var/lib/bayes/data backend/data
```

若公开包未创建 `backend/data`，省略 rmdir，直接建立链接。确认数据库与全部配置完成后，设置 `/srv/bayes/current` 指向当前版本；更新时只有停机核对后才切换指向。不要运行 `start_platform.py` 的 Windows 双击入口。

新空站初始化完整 Alembic 链，再交互创建管理员：

```bash
.venv/bin/python -B deploy/linux/run_with_env.py -- .venv/bin/python -m alembic -c backend/alembic.ini upgrade head
.venv/bin/python -B deploy/linux/run_with_env.py -- .venv/bin/python -m app.cli init-admin
```

`run_with_env.py` 读取与服务相同的私有文件，不执行 shell 配置，不输出配置值；文件值优先于维护终端中残留的变量。管理员没有固定默认密码；登录入口 `/admin/login`，教师/学生入口 `/login`，由现有管理员界面开通账号。**已有历史迁移应迁移账号及密码哈希，不重新创建账号**；源数据库及文件快照使用 [PostgreSQL 迁移](PostgreSQL迁移.md)。空目标迁移不能先执行以上建表命令。

## 4. 供应商配置与两个服务

在 `bayes` 服务账号下单独配置 DSH/DeepSeek 与百炼登录，目录使用 `/etc/bayes/dsh`、`/etc/bayes/bailian`，不复制别人的 profile。配置解析与最小真实验收见 [DSH 接入说明](DSH接入说明.md) 和首版验收记录。运营者明确教师制作、TTS/视频、学生 AI 的供应商授权和费用承担；未决定前不向所有账号授予生成权限。

可在准备阶段运行以下本地插件检查，它可能安装尚缺的锁文件依赖，但不发送制作提示词、不等于真实网络调用成功：

```bash
.venv/bin/python -B deploy/linux/run_with_env.py -- .venv/bin/python -B tools/provision_tools_runtime.py
```

安装并核对 `deploy/linux/bayes-web.service`、`bayes-worker.service`，路径与私有配置相匹配后复制到 `/etc/systemd/system/`。服务仅执行现有程序，不在每次启动时 pip/npm 安装或自动升级数据库。模板的网页登录只监听 loopback、一个 worker，不启用 reload；仅信任本机 `127.0.0.1` 代理提供的协议和客户地址头。无需把 worker 单独暴露网络端口。

```bash
sudo systemd-analyze verify deploy/linux/bayes-web.service deploy/linux/bayes-worker.service
sudo install -m 0644 deploy/linux/bayes-web.service deploy/linux/bayes-worker.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable bayes-web.service bayes-worker.service
sudo systemctl start bayes-web.service
curl --fail --retry 30 --retry-connrefused --retry-delay 1 http://127.0.0.1:8000/api/v1/health
sudo systemctl start bayes-worker.service
.venv/bin/python -B deploy/linux/run_with_env.py -- .venv/bin/python -B tools/generation_worker.py --check
sudo journalctl -u bayes-web.service -u bayes-worker.service --since today
```

首次启动先等网页健康，再启动执行器；任何一步失败先检查日志。执行器刚启动时心跳可能尚未写入，稍后重试 `--check`，持续失败不能视为成功。先核对本地三个角色登录、课程与权限，再接公网。模板设置独立 `JINKE_WORKER_ID`；`--check` 检查心跳，不提交任务、不产生费用。模板尚需在真实服务器按实际路径安装启用；WSL 演练直接启动相同 uvicorn/worker 命令，不把模板语法检查说成 systemd 生产运行验收。

## 5. 公网 HTTPS

使用已指向服务器的域名，安装 Caddy 并按 `deploy/linux/Caddyfile.example` 配置 HTTPS 反向代理；仅公开 80/443 与受控管理 SSH，8000/5432 不对公网开放。Caddy 处理证书，`ALLOWED_ORIGINS` 改为实际完整 HTTPS 来源，`COOKIE_SECURE=true`。本地仅 HTTP 演练时使用相应 loopback 来源和 `false`，不要将该设置原样上线。

首次不开发新注册体系：公网可打开登录入口，师生由管理员开通。反向代理保持 Origin 校验，不能通过通配来源绕过认证。模板用 `--proxy-headers --forwarded-allow-ips 127.0.0.1` 识别本机 Caddy 终止的 HTTPS；否则预览中根据请求生成的绝对资源地址仍是 HTTP，会受混合内容限制。这是 HTTPS 预览部署的最小配置修正，不改变业务界面。此信任仅适用于代理和网页服务同机、应用只监听 loopback 的方案；不设置 `*` 信任所有来路。反向代理须覆盖外部伪造的 forwarded 头，登录限流仍须结合实际班级流量验证，不直接关闭保护。

有了服务器和域名后，还必须从外网验收 HTTPS、登录 cookie、上传、流式进度、媒体 Range、Python、学生朗读与讲解浮窗；当前没有这些条件，配置模板不构成公网上线完成。

## 6. 停止、成套备份与恢复

停止前让教师暂停/完成制作，核对没有运行、排队或状态未确认的任务，然后停止网页、执行器、OCR 等全部写入者。systemd 等待退出不代表已证明付费子进程停止；超时或机器重启后不得手工把未知任务改成排队来反复生成，按独立执行器文档核对旧进程和已有供应商任务号。

```bash
sudo systemctl stop bayes-web.service bayes-worker.service
.venv/bin/python -B deploy/linux/run_with_env.py -- .venv/bin/python -B tools/site_backup.py backup \
  --database-env DATABASE_URL --data-root /var/lib/bayes/data
.venv/bin/python -B deploy/linux/run_with_env.py -- .venv/bin/python -B tools/site_backup.py backup \
  --database-env DATABASE_URL --data-root /var/lib/bayes/data \
  --output /var/backups/bayes/site-REPLACE_TIMESTAMP.zip --apply --confirm-stopped
.venv/bin/python -B tools/site_backup.py verify --archive /var/backups/bayes/site-REPLACE_TIMESTAMP.zip
```

更换归档文件名，不覆盖旧备份。工具把 PostgreSQL 完整业务结构/记录与持久目录成套归档、校验，不依赖只复制 `.db`，也不读取供应商配置。另把对应源码提交号、锁文件和 `/etc/bayes` 配置作为受限私有记录保存；该配置可能含密钥，不能放公开交付。备份本身未加密，应限制权限、加密后离机保留，周期按可接受的数据损失和停机窗口确定。

恢复演练创建独立的空 PostgreSQL 数据库及不存在的目标目录，不覆盖旧站。准备另一个权限 0600 的 `/etc/bayes/restore.env`，其中 `BAYES_RESTORE_TARGET_URL` 保存该空库连接串；通过 `--env-file` 读取，不把密码放命令参数：

```bash
.venv/bin/python -B deploy/linux/run_with_env.py --env-file /etc/bayes/restore.env -- \
  .venv/bin/python -B tools/site_backup.py restore --archive /var/backups/bayes/site-REPLACE_TIMESTAMP.zip \
  --destination /var/lib/bayes/restore-REPLACE_TIMESTAMP --target-env BAYES_RESTORE_TARGET_URL --apply --confirm-stopped
.venv/bin/python -B deploy/linux/run_with_env.py --env-file /etc/bayes/restore.env -- \
  .venv/bin/python -B tools/site_backup.py check-restored --archive /var/backups/bayes/site-REPLACE_TIMESTAMP.zip \
  --destination /var/lib/bayes/restore-REPLACE_TIMESTAMP --target-env BAYES_RESTORE_TARGET_URL
```

按报告设置恢复实例的数据库、`目标/data/materials`、`目标/data/media`、`目标/data/ocr-queue` 及存储模式，使用独立端口，核对账号 ID、密码哈希、草稿/历史、视频和发布版本。保留 `.generation-store-id`、已启用的 `.document-store-id`、恢复控制文件；不要为“修好启动”删除它们。恢复默认阻止旧付费任务自动重放；文件和数据库未匹配时不得上线。完整限制见 [站点备份与恢复](站点备份与恢复.md)。

## 7. 更新、切换与回退

先将新提交放全新版本目录，建立它自己的 venv、npm/pnpm 依赖和构建；用合成环境验收，不能指向正在使用的业务库试跑。准备完才申请正式停机窗口。停机后为旧站保存同一时点数据库、文件、配置与源码版本，使用私有副本演练迁移，比较逐表行数/摘要、账号 ID/密码哈希和逐文件集合/大小/SHA256。

核对通过再切换 `/srv/bayes/current` 及经过审核的配置，在停机状态执行该版本需要的迁移，启动两个服务、确认新心跳和已有成果。切换期间原安装保持独立且停止接受写入，不能让两个不同文件副本共同写同一库。无视频的教案必须可以直接发布；视频是按需功能。

上线后新数据继续使用相同成套备份。尚无新写入时，可按已验证方案恢复停机前整套快照并使用匹配代码；**已有新写入时不能只改回旧 SQLite 或旧源码**。先冻结新站、保全最新数据库/文件/配置，再修复新站或在兼容回退实例恢复这套最新数据。旧快照不会自动包含上线后的账号、编辑、视频和阅读记录，回退不承诺跨结构自动合并。

完成标准是指定机器按说明重装启动、最小真实业务跑通、实际历史副本迁移及恢复有依据，再完成公开源许可/私密历史审计。该标准不以文件数、测试数或候选压缩包数替代。
