# 官网问卷与反馈

首页及共享页头的“问卷与反馈”由 `web/homepage/site-ui.js` 管理。表单草稿可留在当前浏览器；提交成功后由服务器返回编号，管理员在工作台的反馈面板查看和处理。

- 提交：`POST /api/v1/public/feedback`，见 `backend/app/site_feedback.py`。检查匿名限流、幂等回执、提交失败时保留草稿。
- 后台：`web/admin-feedback.js` 和 `web/admin-feedback.css`；`GET /api/v1/admin/feedback` 查询列表，`GET`、`PUT /api/v1/admin/feedback/{id}` 查看或处理单条记录。检查管理员角色和租户隔离。
- 持久化：`backend/alembic/versions/20261118_site_feedback.py`。回归应使用临时数据库和虚构意见，不提交到正式网站。此地图用于定位代码，通用验证工具尚未登记反馈专用自动化用例。
