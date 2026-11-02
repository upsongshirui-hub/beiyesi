# SQLite 快照迁入 PostgreSQL

本工具适用于停机后取得的当前版本 SQLite 私有快照与独立空 PostgreSQL 数据库。默认只读检查；不会自动切换本地安装或开发预览，不运行教案、配音或视频供应商。

迁移包括完整 Alembic 定义的 24 张业务表和版本标记，以及源已启用 worker 时的三张任务表、已启用文档入库时的两张文档表。账号 ID、密码哈希、会话、课程、所有发布版本、阅读记录、审计、任务和事件序号、草稿/讲解载荷、版本与删除标记按原值复制。日期统一按原应用的 UTC 约定处理，SQL NULL 与 JSON null 分别保留；旧执行器心跳置为过期，目标必须启动自己的执行器。

## 迁移前

1. 确认所有制作停止。关闭源网页、独立执行器、OCR 与其他写入进程，完整备份数据库及 `backend/data`。工具检查活跃任务，但不能证明进程已停止，也不能保证持续写入中的文件与数据库处于同一时间点。
2. 使用一致的 SQLite 快照，保留 WAL 中已提交数据；可停机检查点后备份，或用 Python SQLite backup API。不要只复制运行中的 `.db` 而遗漏 `.db-wal`。
3. 教材、QMD/讲解 JSON、Word/网页/实验成果、媒体、发布快照及两个 `.generation-store-id` 一起复制到目标的私有材料目录。文档已入库时，还须保留 `materials/`、`narration/` 的 `.document-store-id`，并在目标保持 `JINKE_DOCUMENT_STORAGE=database`；保留的旧 JSON 不再是当前稿。数据库迁移工具不传输这些文件。当前检查按默认 `backend/data/{materials,video-jobs,narration}` 布局执行；自定义目录应先整理一致的停机快照布局，不能提供空目录绕过检查。
4. 源应处于当前 Alembic head。旧版本只在备份副本中先升级再迁移，不在正在使用的原库上试跑升级。拒绝未知表列、缺失字段、非法外键和不兼容值，不能跳表“先迁一部分”。
5. 准备独立空 PostgreSQL 数据库和具有建表权限的账号，应用使用 `postgresql+psycopg://` 驱动。凭据写在私有环境变量中，不放源码或命令行 URL 参数。

源没有三张任务表时可以迁移；若只有部分任务表，或者任务仍在准备、排队、执行、等待确认停止、目录标识不匹配，检查会拒绝。迁移不会悄悄把它们改成完成，也不会触发旧任务恢复。

## 默认只读检查

在源码根目录使用当前安装的 Python，指定私有快照文件及对应完整成果目录：

```powershell
.venv\Scripts\python.exe -B tools\migrate_database.py --source D:\私有停机快照\backend\data\jinke.db --data-root D:\私有停机快照\backend\data
```

输出仅为表名、条数、规范化哈希与检查结果，不输出账号信息、密码哈希值、教案正文或数据库 URL。Linux 将 Python 路径改为 `.venv/bin/python`。此命令不要求目标库连接，不创建 App，不导入旧任务。

## 向空库写入

操作者以私有方式设置 `BAYES_MIGRATION_TARGET_URL`。格式为 `postgresql+psycopg://<账号>:<URL编码的密码>@<主机>:5432/<独立空库>`。勿将真实连接信息粘贴到公开日志或截图。

```powershell
.venv\Scripts\python.exe -B tools\migrate_database.py --source D:\私有停机快照\backend\data\jinke.db --data-root D:\私有停机快照\backend\data --apply --confirm-stopped
```

`--confirm-stopped` 是操作者对停机和快照完整性的确认，不是自动杀进程功能。默认目标变量名可通过 `--target-env <变量名>` 指定。

目标的用户 schema 中有任何表、视图或物化视图都会拒绝，包含已初始化但尚无用户的库。工具在同一 PostgreSQL 事务中运行完整 Alembic、建立可选任务/文档表、按外键次序复制，再逐表核对全部行；任何不匹配都会使未提交事务回滚。并发迁移用事务锁串行检查，不能覆盖或合并旧库。

若提交时连接中断，提交结果可能无法确认。先只读检查目标，不要删除数据或强行合并重试；非空目标保护会拒绝再次复制。源快照始终以只读方式打开，失败不会修改源记录。

## 切换与备份

核对迁移成功报告和全部成果文件后，再在目标私有 `backend/.env` 或 `deploy/server.env` 中设置 `DATABASE_URL`，并使网页与 worker 读取同一数据库、同一实际成果目录及相同供应商配置。`JINKE_GENERATION_EXECUTION=worker` 启用独立制作执行器；当前网页仍须只有一个进程。

保留原 SQLite 安装及完整快照，在新站上分别检查管理员、教师、学生登录，旧课程阅读、媒体、Word 下载、讲解与发布。账号密码不重新初始化，不重新生成或重新发布历史课件。独立执行器在新机产生新心跳后才算就绪。

PostgreSQL 使用 `pg_dump`/`pg_restore` 及对应文件快照做备份恢复演练。现有 `tools/package_source.py --with-data` 仍面向 SQLite 安装，不能拿它导出 PostgreSQL 记录；公开部署包不含任何私有数据。源快照或旧库回退不会自动带回新站之后产生的编辑，切换后回退需另外规划。

## 已验收与范围

专项使用本机隔离 PostgreSQL、合成全表记录及临时成果标识，检查完整结构/字段、类型、空值、排序差异、事务回滚、非空目标拒绝、迁移后师生登录和已发布课程读取、并发领取与租约控制。无 `BAYES_TEST_POSTGRES_URL` 时 PostgreSQL 专项跳过，不能当作通过。

这些验收不代表真实历史数据已经迁入 PostgreSQL，也不代表其余 JSON 存储已迁入数据库、全站支持多网页进程、容器镜像或目标公网服务器已通过验收。教材与媒体仍保存在文件目录，本批不接入对象存储或执行付费生成。
