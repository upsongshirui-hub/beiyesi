# 学生阅读与班级学情

功能 ID：`student-analytics`。学生入口为 `/student/kecheng/{courseId}`；教师入口为 `/teacher/#analytics`。

## 子功能

- 学生打开当前发布课件，朗读可见正文、切换段落/小节，使用 Python 和讲解时协调暂停。
- 标记小节已读并保存阅读位置，班级、公开学习及各发布版本独立记录。
- 教师按班级/课程/小节查看学生进度、最近位置和明细。
- 小节阅读分布按课程折叠、每页 12 项、标题搜索与完成率筛选；15 秒刷新保留页码、关键词、焦点和展开状态。

## 用户入口和实际操作

使用隔离教师、两个班级和测试学生：在所属班级打开合成发布课件，朗读首段并暂停，跳转另一小节，标记已读；教师打开学情，核对已读数量及阅读位置。切换另一班级或发布版本，确认旧记录不会混入。

教师分布区实际控件为 `#analytics-dist-search`、`#analytics-dist-filter`、`[data-dist-action]`。从第 1 页翻到第 2 页，输入标题、选择低完成率，等待一次真实轮询回调；检查页码和输入光标。局部筛选不能改动上方学生进度、总完成率或图表。

## 文件和现有检查

- `web/published-lesson.js`、`web/word-course-reader.js`、`web/word-preview-runtime.js`；学生应用在 `student/qianduan/`。
- 教师：`web/learning-analytics.js`、`web/theme-jinke.css`；接口：`backend/app/learning_analytics.py`。
- 单元：`tools/tests/word-course-reader.test.mjs`、`word-site-student-contract.test.mjs`、`learning-analytics.test.mjs`。
- 接口：`backend/tests/test_student_course_access.py`、`test_learning_analytics.py`、`test_word_course_access.py`；浏览器运行时：`tools/tests/test_word_reader_runtime.py`。

```powershell
.venv\Scripts\python.exe tools\jinke_verify.py plan --feature student-analytics
.venv\Scripts\python.exe tools\jinke_verify.py run --feature student-analytics --layer unit --output <隔离证据目录>
.venv\Scripts\python.exe tools\jinke_verify.py run --feature student-analytics --layer api --output <隔离证据目录>
```

## 通过证据与保护范围

保留学生实际标记动作与教师读取结果、隔离的班级/版本断言、朗读段落数和播放/暂停状态、筛选翻页截图。教师局部搜索不得向 API 发送新的全局统计范围；同名课程按 ID 分组，零学生显示“暂无学生”。

学生课件内容、发布版本、字体、布局及现有阅读完成率口径是保护范围。朗读修复通过消息桥连接原界面，不能以换一套学生课件解决问题。验收产生的阅读记录只写入临时数据库。

## 验证边界

已读表示学生标记完成，不代表掌握知识；Python 操作和课内练习当前未汇总为成绩。模拟 TTS 可以证明播放器和段落协议，不证明真实语音供应商连通或发音质量。

学生 AI 问答与朗读继续要求学生登录，按现有成员／分钟阈值限制。PostgreSQL 上已复现并发读改写漏计，最小修复以数据库原子条件更新限制受理，不更换注册体系、课件样式或朗读交互。`backend/tests/test_ai_zhujiao_throttle.py` 对合成会话检查边界／窗口重置与并发，不发送模型或语音请求。请求频率限制不是人民币预算，运营方仍需供应商侧额度控制。
