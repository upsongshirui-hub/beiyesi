# SQLite 快照与 PostgreSQL 数据迁移

功能 ID：`database-portability`。入口 `tools/migrate_database.py`，默认只读检查 SQLite 与匹配的材料目录；只有显式 `--apply --confirm-stopped` 才写入独立空 PostgreSQL 目标。

目标从完整 Alembic 链、可选三张任务表及两张文档表构建，保留原账号、密码哈希、会话、课程、发布版本、阅读、审计、任务事件及已入库的草稿讲解。逐表规范化哈希核对；失败整体回滚。旧执行器心跳重置为过期，不伪装目标执行器已就绪。活跃任务、执行未确认、未知表列、旧版本、目录标识不符和非空目标均拒绝。不会导入 App 或执行付费制作。

数据库迁移不搬教材/媒体/JSON 文件；这些仍须停机共同复制并保持 `.generation-store-id`。当前仍要求单网页进程，不自动切换本地预览或原安装。

默认 API 检查为临时 SQLite 合成快照。PostgreSQL 专项需要明确的本机一次性验收数据库变量 `BAYES_TEST_POSTGRES_URL`；无该环境时跳过，不算 PostgreSQL 通过。专项覆盖完整结构、类型/空值、故障回滚、重复拒绝、迁移后登录与课程读取、并发任务领取及租约控制。
