# 完整课件预览与资源下载

功能 ID：`course-preview`。教师入口为制作完成后的“预览配套网页”；“预览与发布”中的学生视角预览是另一条必须检查的入口。

## 子功能

- `/teacher/#lessons` 在有发布内容时优先列出网页卡片。点击标题或工作台的“打开网页”，通过 `GET /api/v1/teacher/published-courses/{course_id}/preview?version=...` 读取当前发布版本。关闭后留在原页。制作记录的编辑动作独立，班级 HTML 导入记录不提供 Word 续做。撤回、他人账号和过期版本必须被拒绝。教师预览不触发学生进度写入。
- 保留生成的完整 HTML、CSS、JS、数学和实验资源，不重排为另一套课件。
- 在隔离 iframe 中预览；适配 Python 运行、小节讲解入口与实验小节开头的「打开实验台」按钮（教师预览点击进入 `/lab/` 教师演示模式，可自由运行与展示代码，不写入任何学生学情）。
- 教师网页库可只读打开当前已发布版本；预览凭据绑定教师登录会话、课程、版本及原快照，每个资源请求再次校验，不加载可编辑草稿。
- 讲解粉色标记、标题灯泡、约一秒浮现的浮窗及背景模糊；关闭后停止媒体。
- 完整资源包保留目录结构，避免仅下载 `index.html` 丢失样式。
- 保存课件的前置代码上下文只定位原选中标题，不以新的制作范围检查阻断历史预览和读取；不会重写已有正文、媒体或证据。

## 用户入口和实际操作

教师在网页库选择“打开网页”，应看到与学生当前发布版本一致的原始网页；撤回课程或版本变化后，访问拒绝或要求刷新。

隔离实例中准备含样式、脚本和实验的合成成果，先从课程编辑点击“预览配套网页”，再从“预览与发布”进入学生视角。打开末尾小节，运行 `print(42)`，点击灯泡、按 Escape 关闭，再验证实验和滚动仍可用。

预览 iframe 为 `[data-word-course-frame]`，保持 `sandbox="allow-scripts allow-downloads"`。讲解浮窗为 `[data-word-explanation]`。下载完整包后，在临时目录全部解压，通过包内启动方式打开并核对资源加载；不能仅检查 ZIP 返回 200。

## 文件和现有检查

- `web/word-course-preview.js`、`web/word-course-preview.css`、`web/word-preview-runtime.js`、`web/course-flow.js`。
- `backend/app/word_course_access.py`、`word_course_bridge.py` 和 `word_authoring.py` 的成果资源路由。
- 单元：`tools/tests/word-course-preview.test.mjs`、`word-site-student-contract.test.mjs`、`lesson-python.test.mjs`；`tests/test_word_authoring_frontend.mjs` 的完成入口。
- 接口：`backend/tests/test_word_course_access.py`、`test_word_preview_runtime.py`、`test_word_course_bridge.py`。

```powershell
.venv\Scripts\python.exe tools\jinke_verify.py plan --feature course-preview
.venv\Scripts\python.exe tools\jinke_verify.py run --feature course-preview --layer unit --output <隔离证据目录>
.venv\Scripts\python.exe tools\jinke_verify.py run --feature course-preview --layer api --output <隔离证据目录>
```

## 通过证据与保护范围

保存两条入口的截图、资源响应结果、Python stdout、灯泡打开与关闭的状态、ZIP 文件清单和解压运行结果。教师和学生必须看到同一交付内容；预览适配不能重写原始生成文件。保留不相关侧栏、课件字体/布局和发布版本。

## 验证边界

直接双击解压后的 HTML 可显示样式，但 `file://` 可能阻止 Python Worker，应使用包内 HTTP 启动脚本。模拟资源不证明所有真实教材都无内容错误；JavaScript 合约测试也不能替代浏览器中的实际 Python 执行。预览 token、会话和媒体能力地址不得写入可共享报告。
