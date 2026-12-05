# 站点备份与恢复

功能 ID：`site-recovery`。入口 `tools/site_backup.py`，备份/恢复默认只读检查，写入需 `--apply --confirm-stopped`。流程：完整数据库与文件备份 → 逐项验证 → 新目录/空数据库还原 → 数据库与文件复核 → 隔离登录和历史内容核对。

完整 Alembic 和可选队列/文档表使用规范 JSONL；所有业务文件、标识、旧 JSON 与空目录保留。SQLite/真实 PostgreSQL 均须验证 NULL、UTC、账号/发布记录和心跳归零。默认 JSON 与运行预览不切换。工具不加载 App、供应商或自动恢复，不测试真实数据。

数据库已有讲解偏好/账本导入状态时，备份、恢复报告及启动守卫须保留 `narration_auto_storage=database`，不能恢复后读回旧关闭开关。旧 v1 归档缺字段按 JSON 兼容；专项验收见 `narration-auto-persistence`。

归档拒绝路径穿越、盘符/ADS/设备名、大小写别名、重复条目、符号链接/reparse、特殊文件、漏清单条目及过量展开。还原只用全新目录和独立空库，保留 `.restore-incomplete` 直到确认提交及核对完成；`.restore-review-required` 阻止付费任务在启动时自动重放，并检查库、材料、媒体、OCR路径及模式。失败不得覆盖原站。

API 层包含合成 SQLite 完整恢复、真实认证、损坏/恶意归档、故障回滚和守卫检查，原恢复器与打包/数据库迁移回归。PostgreSQL 专项须显式 `BAYES_TEST_POSTGRES_URL` 的一次性本机数据库；无配置时跳过。此层无网页样式改动，不替代真实模型、完整容器或生产恢复演练。
