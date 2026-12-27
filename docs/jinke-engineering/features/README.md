# 津课功能验证地图

这张地图用于决定修改影响哪些教师、学生入口，以及需要留下什么证据。它复用现有业务测试，不改变教案制作规则和发布流程。

| 功能 ID | 用户流程 | 验证重点 |
| --- | --- | --- |
| [textbook-confirmation](textbook-confirmation.md) | 教材导入 → 核对目录和教学对象 | 只生成确认范围；确认前不开始模型制作 |
| [word-authoring](word-authoring.md) | DSH 制作 → 审核 → 暂停、重试或修订 | 真实任务状态、检查点、单文件下载入口收敛为完整资源包 |
| [luo-chapters](luo-chapters.md) | 私有八章包 → 教师班级发布 → 学生书架 | 仅目标教师有效班级、原网页快照、重复不覆盖 |
| [course-preview](course-preview.md) | 制作完成 → 预览配套网页、下载 | 完整样式和资源；Python、讲解浮窗；隔离与权限 |
| [narration-publication](narration-publication.md) | 讲解演示 → 按需制作视频 → 预览与发布 | 可直接发布；讲解仅挂到所选小节；修订不丢失已有视频 |
| [student-analytics](student-analytics.md) | 学生读课件 → 标记已读 → 教师查看班级学情 | 学生版本和样式、朗读协议、版本与班级隔离、分页筛选 |
| [homepage-motion](homepage-motion.md) | 官网首页照片隧道 → 展开与关闭 → 介绍视频 | 共享页面导航、语言、手机布局与静态发布边界 |
| [site-feedback](site-feedback.md) | 官网填写 → 真实提交 → 管理员查看处理 | 草稿、幂等、匿名限流、权限隔离与备份恢复 |
| [student-navigation](student-navigation.md) | 学习首页 → 学生主菜单、书架与图谱 → 经管实验 → 返回 | 相同入口地址、手机导航、已有实验存档保护 |
| [student-works](student-works.md) | 学生提交作品 → 教师审核点评 → 官网作业展示 | 班级与角色隔离、修订号、沙箱显示上传文件、仅公开已通过作品 |
| [account-administration](account-administration.md) | 管理员开通账号、激活与启停用 | 贝叶斯品牌、原教师青瓷主题、后端邀请策略与跨角色权限 |
| [deployment-readiness](deployment-readiness.md) | 依赖诊断、启动与打包 | 不调用付费服务、默认不含私有数据、私有迁移显式确认 |
| [generation-execution](generation-execution.md) | 排队 → 独立执行 → 暂停、取消与恢复 | 数据库权威状态、独占领取、失联不自动付费重放 |
| [database-portability](database-portability.md) | 只读检查快照 → 空 PostgreSQL 迁移 → 逐表核对 | 账号历史保留、完整 Alembic、失败回滚、活跃任务拒绝 |
| [document-persistence](document-persistence.md) | JSON 元数据检查 → 显式导入 → 数据库草稿与讲解 | 版本冲突、不可变历史、删除不复活、原文件保留 |
| [site-recovery](site-recovery.md) | 数据库与文件成套备份 → 新目录还原 → 隔离核对 | 逐项摘要、拒绝覆盖、恢复未完成阻断、禁止自动付费重放 |
| [narration-auto-persistence](narration-auto-persistence.md) | 讲解偏好和重做账本检查 → 显式入库 → 并发保存 | 关闭设置不丢失、事件不覆盖、旧 JSON 不回灌、恢复模式匹配 |

在项目根目录使用当前虚拟环境的 Python：

```powershell
.venv\Scripts\python.exe tools\jinke_verify.py doctor
.venv\Scripts\python.exe tools\jinke_verify.py plan --feature course-preview
.venv\Scripts\python.exe tools\jinke_verify.py run --feature course-preview --layer unit --output <隔离证据目录>
```

将 `<隔离证据目录>` 换成新的本地输出目录。`plan` 给出当前登记的命令和边界；`run` 只能证明报告列出的层和路径。修改横跨两个功能时，查看两张地图并运行两边相关检查；不因某个单元测试通过而省略实际受影响的用户入口。

接口验收使用临时数据库与合成教材。浏览器层中，教材确认、讲解发布使用隔离账号和真实本地后端；制作、预览、学情使用真实前端组件和合成接口边界。正式用户的阅读记录、生成任务、发布版本和媒体不作为测试写入目标。模拟模型只证明本地编排与接口行为；真实 DSH、语音、视频供应商的质量、速度和费用需要与任务相匹配的实测。
