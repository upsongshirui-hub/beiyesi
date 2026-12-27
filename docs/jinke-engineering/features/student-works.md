# 学生作品提交、教师审核与作业展示

功能 ID：`student-works`。学生在学生端「我的作品」提交作品，班级任课教师在教师空间「作业审核智能体」通过后，作品才出现在官网 `/assignments`。

## 用户动作和边界

- 学生：只能提交到自己已加入且有效的班级。作品是一个文件（`.html` 演示页或 `.ipynb` 笔记本，≤4 MB）加标题、学科、研究问题、方法与证据、主要发现。待审核或被退回的作品可修改重交、可撤回；已通过的作品锁定。
- 教师：只看到自己班级的作品（管理员可看全部）。在沙箱 iframe 中预览；通过时至少写一句点评（亮点或可改进），可勾选「推荐到首屏」；退回必须写理由，学生可见；已展出的作品可撤下，撤下后可重新展出。所有决定写审计日志，修订号防止过时操作。
- 官网：`GET /api/v1/public/gallery` 只返回已通过作品，作者只显示「姓氏 + 同学」，教师只显示姓氏，不返回学号、账号或成员 ID。没有任何已通过作品或接口不可用时，页面展出 `gallery-data.js` 中标注为「示例」的作品。点赞、收藏、评论仍只保存在访客本机。
- 教师或学生作品预览即使不带来源页，也按对应入口使用本角色会话；同一浏览器可以同时登录不同角色。教师仍只可预览任课班级作品，学生仍只可预览本人作品。
- 上传文件不可信：内容接口统一返回 `Content-Security-Policy: sandbox allow-scripts …`（不含 `allow-same-origin`），页面侧 iframe 也带 `sandbox`。作品脚本可运行，但读不到平台页面和 Cookie，不能带会话调用平台接口；`connect-src 'none'`。允许从 https CDN 加载脚本/样式/图片。笔记本由后端渲染：代码与报错按文本转义，Markdown 与 `text/html` 输出放在同一沙箱文档中。
- 无模型、供应商、邮件或短信调用。

## 源码与接口

`backend/app/student_works.py`、`models.py`（`StudentWork`）、Alembic `20261128_student_work`（文件内容存于数据库，随完整备份/迁移一起走）。教师端 `web/work-review.{js,css}` 由 `teacher.js` 加载；学生端 `yuanma/xueshengduan/yemian/zuopin.tsx`，路由 `/student/zuopin`。官网 `web/homepage/assignments.*`。

| 接口 | 结果 |
| --- | --- |
| `GET /api/v1/student/works` | 本人作品与可提交班级 |
| `POST /api/v1/student/works` | 学生、CSRF、幂等键；校验班级成员、文件类型与大小 |
| `PUT /api/v1/student/works/{id}` | 待审核/退回作品修改重交，修订号校验 |
| `POST /api/v1/student/works/{id}/withdraw` | 撤回待审核/退回作品 |
| `GET /api/v1/teacher/works` | 教师本人班级（管理员全部），按状态、班级筛选并计数 |
| `POST /api/v1/teacher/works/{id}/review` | `approve` / `return` / `hide`，修订号校验，写审计 |
| `GET /api/v1/{student,teacher,public/gallery}/…/{id}/content` | 沙箱化的作品文档（公开接口只限已通过） |
| `GET /api/v1/public/gallery` | 已通过作品的公开字段 |

## 验证

`backend/tests/test_student_works.py` 走真实 HTTP：提交与幂等重放、审核前不公开、点评必填、修订冲突、通过/撤下、退回重交、撤回、班级与角色隔离、文件类型/大小/笔记本格式、沙箱响应头和笔记本转义。`test_database_transfer.py` 覆盖新表随迁移成套核对。2026-11-28 另做过一次隔离全流程（临时 SQLite、合成账号、构建后的学生端、Chromium）：学生上传 HTML 与 ipynb → 教师退回一件、通过并推荐一件 → 学生看到结果 → 官网显示通过作品，iframe 内读取父页面和 Cookie 均被阻止。该浏览器路径尚未登记为可重复的 harness，也未在 PostgreSQL 上实测。

## 作品包（2026-11-30）

学生上传 HTML / Notebook / ZIP，在草稿中选入口、填写说明、标记课程材料或填写隐藏原因。只有同班任课教师或管理员可审核。材料默认隐藏，教师明确授权后才进入公开版本。清单、原始文件、文件预览和下载包依据同一份版本权限。浏览器通过沙箱运行静态网页；Python 和数据库代码只预览。作品元数据和授权在数据库，文件在教材目录同级的 `student_works/`，迁移和备份必须包括这两处。主站不得把资料目录直接映射为静态目录。

入口：`/student/work-bundles/inspect`、`/teacher/works/{id}/bundle`（API 均带 `/api/v1`）、`/works/{work}/v/{version}/{path}`。完整上线与撤回步骤见项目根《部署说明_作品完整展示_给GPT.md》。
