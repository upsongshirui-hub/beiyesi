# 账号开通、邀请制与管理员治理

功能 ID：`account-administration`。管理员入口为 `/admin/login` 与 `/admin/`，教师和学生使用各自登录入口。贝叶斯品牌显示不改变既有数据库路径、租户 ID、账号/成员 ID、密码哈希或会话 Cookie 名称。

## 用户动作和结果

- 管理员按角色、状态和姓名/账号/学号搜索成员；关键词最多 80 字符，列表最多 2000 人，`%`、`_` 按普通字符查询。
- 添加单个学生或下载两列 XLSX 名单模板，上传、预览、确认名单。学号保留前导零，登录名按既有规范小写。新账号等待一次性激活，不自动入班。
- 签发激活码后本人设置密码，登录所属角色入口；重复提交创建请求只创建一个账号，不覆盖既有身份或凭据。
- 停用教师/学生立即撤销已有会话；恢复已激活账号保留密码且需要重新登录。尚未设置密码的账号恢复为待激活，随后可签发激活码；不能通过启停跳过激活。管理员启停/重置仍由受控流程完成。
- 管理员查看本租户最近 100 条操作日志，仅返回动作、目标、操作者和时间，不返回审计详情、密码或一次性码。
- `REGISTRATION_MODE=invite` 为默认值；只有显式 `self_service` 与可用短信模式同时成立才允许自注册。邀请制和未知配置值同时拒绝验证码发送和注册完成，即使请求携带先前取得的有效验证码。

## 接口与依赖

| 接口 | 行为与边界 |
| --- | --- |
| `GET /api/v1/admin/members?role=&status=&q=` | 管理员、本租户查询 |
| `POST /api/v1/admin/students` | 管理员、CSRF、幂等键，创建待激活学生 |
| `GET /api/v1/admin/student-roster-template` | 管理员下载文本学号模板 |
| `POST /api/v1/student-roster-imports` 及 `/{id}/commit` | 已有预览、摘要核对和幂等提交 |
| `POST /api/v1/admin/members/{id}/activation` | 本租户非管理员、一次性激活码；重复请求不回显原码 |
| `POST /api/v1/admin/members/{id}/status` | 本租户非管理员、CSRF、幂等键；停用撤销会话 |
| `GET /api/v1/admin/audit-logs` | 管理员，本租户最近 100 条 |
| `GET /api/v1/auth/registration-config` | 邀请制与短信模式共同计算 `enabled` 和开发码可见性 |
| `POST /api/v1/auth/registration-code`、`POST /api/v1/auth/register` | 两个入口均调用 `require_registration` 服务端准入 |

源码：`backend/app/config.py`、`sms.py`、`phone_auth.py`、`roster.py`、`contracts.py`、`auth.py`、`core.py`、`cli.py`；前端入口位于 `web/login.*`、`web/workspace.*` 和 `web/brand.*`。公开部署配置见 [公开部署与账号开通](../../公开部署与账号开通.md)。本轮复用已有账号、审计、会话和导入表，不新增数据库迁移。

## 验证与证据

`backend/tests/test_account_administration.py` 使用真实 TestClient 请求与临时 SQLite，覆盖单个学生、幂等/冲突、模板回传导入、组合筛选、输入校验、会话撤销和恢复、待激活恢复、管理员保护、角色/租户/CSRF/Origin/幂等边界及审计信息最小化。

`backend/tests/test_phone_registration.py` 的注册 fixture 显式启用 `self_service`。已有注册、开发码限制、供应商替身、冷却限流、验证码绑定和并发消费检查继续运行；新增邀请/空值/未知模式与两个 POST 入口的真实 API 禁注册断言，验证已发出的验证码也不能绕过切换后的邀请制。

`backend/tests/test_m1.py` 回归已有账号密码、激活、导入、班级和跨租户隔离；`backend/tests/test_cli.py` 回归初始化不覆盖已有账号。`tools/tests/brand-account.test.mjs` 与 `tools/verification/auth_browser_smoke.py` 的实际浏览器覆盖以该次报告为准，不能从 API 通过推断界面已验收。

```powershell
.venv\Scripts\python.exe tools\jinke_verify.py plan --feature account-administration
.venv\Scripts\python.exe tools\jinke_verify.py run --feature account-administration --layer api --output <新的隔离证据目录>
```

检查运行时数据库、QMD、媒体和 OCR 目录均置于临时目录，供应商使用替身，不读取真实 `.env`，不使用正式教师/学生和课程。真实短信投递、公开服务器 HTTPS 配置、真实供应商调用和正式数据迁移不在这些检查的证明范围内。
