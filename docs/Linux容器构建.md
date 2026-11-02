# Linux 容器构建与验收

本页对应贝叶斯本地整理的第 3、5 步。镜像从公开源码构建学生端、Python/Node 依赖和浏览器 Python 资源；不会复制开发机的虚拟环境、node_modules、已有学生 dist、Pyodide 成品、账号数据库或服务配置。

## 构建路径

```sh
docker build --pull -t bayes:local .
```

构建需要可访问容器镜像仓库、Debian 软件源、npm、PyPI、Playwright 下载站，以及 Pyodide CDN 和上游许可证。构建下载不需要模型密钥，不调用模型、配音或视频服务。

学生构建阶段按 `packageManager` 固定 pnpm 11.19.0，使用仓库 `pnpm-lock.yaml` 执行 `pnpm install --frozen-lockfile`，经过 TypeScript 和 Vite 构建。旧 npm 锁文件含不完整的可选平台依赖记录，不用于此构建路径。运行阶段使用 `tools/start_platform.py` 的 `fingerprint` 与校验函数生成与实际 Linux 文件一致的 `.prebuilt-build.json`，启动不会依赖开发机留下的构建指纹。

后端统一安装到 `/app/.venv`，Word 与视频执行器使用同一解释器。Linux Word 渲染选用 LibreOffice Writer 与 Math（缺少 Math 会丢失原生公式，预检将阻止新任务），网页检查选用已安装的 Playwright Chromium；这些默认通过 `JINKE_WORD_RENDERER`、`JINKE_WORD_BROWSER_CHANNEL` 和相应解释器变量明确设置。真实排版是否正确仍须查看每页输出，不能用依赖安装成功替代质量审核。

镜像以 `10001:10001` 普通用户运行。Chromium 的启动与操作系统沙箱仍需在目标主机验证；非 root 身份本身不能代替生成任务隔离、资源限额或公开站点安全边界。不要为解决启动失败而给正式站点添加 `--privileged`。

## 配置与持久目录

现有 `compose.yaml` 保留 `backend/data` 和 `deploy/config` 的挂载约定。新安装先在私有目录创建配置，复制示例后按实际地址设置 `ALLOWED_ORIGINS`；不要把真实配置放进源码提交。`DATABASE_URL` 由服务环境文件提供，未设置时启动器使用本地 SQLite 默认值，Compose 不再固定覆盖为 SQLite。

Linux 主机首次准备新的空目录时，确保容器 UID 10001 有写入数据目录的权限，并有读取供应商配置的权限。例如只针对自己选定的新安装目录执行：

```sh
mkdir -p backend/data deploy/config/dsh deploy/config/bailian
sudo chown -R 10001:10001 backend/data deploy/config
```

已有生产目录应先备份，按实际权限策略处理，不要直接照抄改权限命令。映射端口、HTTPS、注册策略和密钥由站点维护者配置。管理员首次初始化参见 `公开部署与账号开通.md`。

## Pyodide 版本与授权

`tools/prepare_pyodide_manifest.json` 固定 Pyodide **0.27.7** 的 27 个运行时/计算包文件和上游许可证文件，共 28 项，记录来源 URL、精确字节数和 SHA256。核心文件以现有已使用版本为基线，计算包哈希还可与同版本 `pyodide-lock.json` 交叉核对。

```sh
python -B tools/prepare_pyodide.py
python -B tools/prepare_pyodide.py --check
```

准备工具只在 SHA256 与大小均一致后原子替换文件；下载中断、文件过大或内容不匹配会失败并保留已有文件。`--check` 只读检查，不下载、不创建目录。可以用 `--base-url https://mirror.example/pyodide/v0.27.7/full` 指定相同内容的镜像，清单哈希不会随镜像改变。

Pyodide 本身采用 MPL-2.0，准备工具将上游许可证保存为 `PYODIDE-LICENSE.txt`，同时保存所用哈希清单 `verified-manifest.json`。随附 CPython、NumPy、pandas、Matplotlib、SciPy、scikit-learn、NetworkX 等各自保留其上游许可；wheel 中的 `*.dist-info` 许可证和通知不可删除。该列表是资源来源说明，不代替整个项目的许可证选择及正式发布前第三方授权清单。

## 本批验收边界

构建验收应使用无业务数据的隔离容器，检查登录、健康接口、学生构建指纹、同源 Pyodide 执行，以及合成 Word 文档的 PDF/逐页图片输出。任务素材、模型配置和正式数据库不要挂载到验收容器。

2026-11-01 在本机启动 Docker Desktop 时，Linux 引擎因为 Inference manager 本地 socket 初始化错误退出，因此本批尚未完成完整镜像构建与容器运行验收。源文件、哈希下载工具和相应合成测试可独立检查；WSL 下的 Word/浏览器实测证据不等同于此 Docker 镜像已经验收。最终实施状态以本批验收说明为准。
