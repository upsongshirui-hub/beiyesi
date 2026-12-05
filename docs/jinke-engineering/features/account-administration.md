# 账号开通、邀请制与管理员治理

功能 ID：`account-administration`。管理员入口为 `/admin/login` 与 `/admin/`，教师和学生使用各自登录入口。贝叶斯品牌显示不改变既有数据库路径、租户 ID、账号/成员 ID 或密码哈希。同一浏览器内的三方会话分别使用以 `_admin`、`_teacher`、`_student` 结尾的 Cookie，兼容按角色核对后的旧会话，不需要数据库迁移。

官网、登录、教师工作台、学生端、管理员工作台和平台在线课件壳的浏览器标签图标共用 `web/homepage/assets/brand.svg`。学生入口从 `student/qianduan/rukou.html` 构建，共用图标由后端静态资源路由提供。

## 用户动作和结果

- 管理员按角色、状态和姓名/账号/学号搜索成员；关键词最多 80 字符，列表最多 2000 人，`%`、`_` 按普通字符查询。
- 添加单个学生或下载两列 XLSX 名单模板，上传、预览、确认名单。学号保留前导零，登录名按既有规范小写。新账号等待一次性激活，不自动入班。
- 签发激活码后本人设置密码，登录所属角色入口；重复提交创建请求只创建一个账号，不覆盖既有身份或凭据。
- 激活码弹窗提供“复制激活码”，复制接口返回的完整原文，并显示成功或失败提示；复制不重新签发，不把码保存到浏览器存储，关闭弹窗清除码的显示。有效期仍为 24 小时。
- 师生登录页的中央标签和两侧身份切换同步更新网址中的 `portal`，保留其他查询参数与 hash；激活/注册/登录模式对应 `mode` 参数，刷新后保持一致。异步注册配置不能覆盖用户随后选择的模式，管理员入口保持独立。
- 停用教师/学生立即撤销已有会话；恢复已激活账号保留密码且需要重新登录。尚未设置密码的账号恢复为待激活，随后可签发激活码；不能通过启停跳过激活。管理员启停/重置仍由受控流程完成。
- 管理员查看本租户最近 100 条操作日志，仅返回动作、目标、操作者和时间，不返回审计详情、密码或一次性码。
- `REGISTRATION_MODE=invite` 为默认值；只有显式 `self_service` 与可用短信模式同时成立才允许自注册。邀请制和未知配置值同时拒绝验证码发送和注册完成，即使请求携带先前取得的有效验证码。
- 同一浏览器可以同时登录管理员、教师和学生；注册、登录或退出一个角色时保留其他两个角色的会话。同角色重新登录替换当前浏览器的该角色会话；改密码继续遵守已有撤销策略，其他角色不受影响。
- 页面请求通过 `X-Jinke-Portal` 声明入口；同源 Referer 或明确的角色资源路径支持浏览器原生请求。入口选择只确定会话，权限仍由数据库中的成员角色决定，写请求的 CSRF 必须属于所选会话。
- 缺少所选角色的 Cookie 时不借用其他角色；旧基础 Cookie 仅在实际角色匹配时兼容。没有入口选择的 API 请求只在存在一个有效会话时兼容；多个有效会话且无法确定入口时返回 `AUTH_PORTAL_REQUIRED`，无效显式入口拒绝处理。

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
| `POST /api/v1/auth/login`、`GET /api/v1/auth/me`、`POST /api/v1/auth/logout` | 按入口选择独立角色会话；会话实际角色、有效期、撤销状态和 CSRF 由服务端核验 |

源码：`backend/app/config.py`、`sms.py`、`phone_auth.py`、`roster.py`、`contracts.py`、`auth.py`、`portal_sessions.py`、`core.py`、`cli.py`；前端入口位于 `web/login.*`、`web/workspace.*`、`web/teacher.*` 和 `web/brand.*`。共享请求上下文由 `web/api-response.js`、`web/course-flow.js` 和学生端 `student/qianduan/yuanma/gongxiang/jiekou/qingqiu.ts` 传递。公开部署配置见 [公开部署与账号开通](../../公开部署与账号开通.md)。本轮复用已有账号、审计、会话和导入表，不新增数据库迁移。

## 验证与证据

`backend/tests/test_account_administration.py` 使用真实 TestClient 请求与临时 SQLite，覆盖单个学生、幂等/冲突、模板回传导入、组合筛选、输入校验、会话撤销和恢复、待激活恢复、管理员保护、角色/租户/CSRF/Origin/幂等边界及审计信息最小化。

`backend/tests/test_phone_registration.py` 的注册 fixture 显式启用 `self_service`。已有注册、开发码限制、供应商替身、冷却限流、验证码绑定和并发消费检查继续运行；新增邀请/空值/未知模式与两个 POST 入口的真实 API 禁注册断言，验证已发出的验证码也不能绕过切换后的邀请制。

`backend/tests/test_portal_sessions.py` 使用同一 TestClient Cookie 容器与合成账号，覆盖三角色同时在线、各角色单独退出、同角色替换及服务器撤销、改密码与自注册隔离、独立 Cookie 属性、入口/实际角色/CSRF/Referer 边界、旧会话兼容以及无选择器多会话的拒绝。它验证服务端行为，不代表实际浏览器或已部署网站已验收。

`backend/tests/test_m1.py` 回归已有账号密码、激活、导入、班级和跨租户隔离；其中退出测试重新送回学生角色 Cookie，验证服务器确实撤销旧会话。`backend/tests/test_cli.py` 回归初始化不覆盖已有账号。`tools/tests/api-response.test.mjs` 覆盖共享请求的角色选择与请求/响应处理；`tools/tests/brand-account.test.mjs` 检查入口及页面集成。`tools/verification/auth_browser_smoke.py` 已在同一个浏览器上下文的三个标签页完成三端登录、逐页刷新、三会话下原生 Excel 下载及各端退出隔离检查，并保存三端截图。实际覆盖和运行结果仍以该次报告为准，不能从 API 或单元检查通过推断界面已验收。

2026-11-04 的 `login-navigation-copy-20261104/browser-01` 隔离浏览器验收还覆盖了中央标签/两侧提示切换、网址模式与刷新、保留其他参数/hash、注册配置迟到响应，以及管理员独立入口。激活码检查通过真实临时后端签发、按钮复制、实际剪贴板粘贴和学生激活，另验证剪贴板拒绝后的回退、双失败提示、无重复签发/存储、关闭清理及迟到签发响应不覆盖新弹窗；保存桌面和手机截图。该证据不代表服务器已安装本次四文件更新，激活码有效期仍为 24 小时。

```powershell
.venv\Scripts\python.exe tools\jinke_verify.py plan --feature account-administration
.venv\Scripts\python.exe tools\jinke_verify.py run --feature account-administration --layer api --output <新的隔离证据目录>
```

检查运行时数据库、QMD、媒体和 OCR 目录均置于临时目录，供应商使用替身，不读取真实 `.env`，不使用正式教师/学生和课程。真实短信投递、公开服务器 HTTPS 配置、真实供应商调用和正式数据迁移不在这些检查的证明范围内。
