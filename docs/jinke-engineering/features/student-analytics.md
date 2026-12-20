# 学生阅读与班级学情

功能 ID：`student-analytics`。学生入口为 `/student/kecheng/{courseId}`；教师入口为 `/teacher/#analytics`。

## 子功能

- 环图三组互斥。点击图例只过滤名单，顶部有记录人数包含全部标记已读的成员。网页对比同时显示有记录人数和小节已读比例，点击网页按课程 ID 切换到小节，继续点击只展示该小节的进度。首次记录按当前班级与当前版本内各学生最早的 `ReadingProgress.created_at` 去重，日期使用浏览器本地时区。换范围加载失败时清除旧图表与名单。
- 导入网页只回传已编入索引的位置。浏览器测试依次滚到短末节、嵌套小标题，确认平台接收到正确的章节 ID。筛选某一小节时，其他小节的最近位置与时间不能归到所选小节。
- 学生端课程列表 → 概览 → 已发布网页课堂：窄屏按实际设备宽度布局，内层课件不能被 760px 的桌面最小宽度裁切。见 `student/qianduan/yuanma/xueshengduan/yangshi/kecheng.css`；重建后检查 `rukou.html` 及 Vite 资源链，保留旧哈希文件。
- 学生打开当前发布课件，朗读可见正文、切换段落/小节，使用 Python 和讲解时协调暂停。
- 标记小节已读并保存阅读位置，班级、公开学习及各发布版本独立记录。
- 教师按班级/课程/小节查看学生进度、最近位置和明细。
- 概览趋势仅统计学生在范围内**首次写入**课程阅读记录的日期；不据此生成日活、在线时长或每节停留时间。小节筛选下不展示课程首次记录趋势。
- 小节阅读分布按课程折叠、每页 12 项、标题搜索与完成率筛选；15 秒刷新保留页码、关键词、焦点和展开状态。

### 自测结果（Phase 1：结构化 QMD 单选题）

- 教师端「班级学情」在阅读行为之外独立提供「自测结果」与「实验结果」两个维度；三类证据分开呈现，不合并为学情总分。
- 发布结构化 QMD 课程时，把可无歧义判分的单选题答案固化到服务端私有表 `published_assessment_item`；学生内容响应会移除全部答案与解析字段，只下发只读题目标识和知识点。无法可靠判分的题目保持不可自动判分，不阻断发布。
- 学生在班级课堂内通过宿主同源桥提交自测；`allowAssessmentSubmit` 只是交互开关，权限、发布版本、班级场景和判分均由服务端校验。逐题记录写入 `assessment_submission`，同一学生的重复提交递增 `attempt_no`，并用请求幂等键与 `client_event_id` 防止重复或冲突。
- 教师自测聚合按当前班级活跃成员和当前发布版本统计参与率、本平台首次作答正确率、订正后最新正确率、薄弱知识点与首次作答选项分布；无结构化题库的课程列入 `uncovered_courses`，不进入分母，也不显示 0%。历史任意 HTML、Word `activity-kit` 与实验事件不在 Phase 1 范围内。
- 学生自测提交接口只允许学生角色且拒绝 `teacher-preview`；教师预览不产生作答记录。学生载荷继续保留 `course.capabilities.assessment === false`。

自测接口与实现：`backend/app/assessments.py`、`backend/app/learning_analytics.py::classroom_assessment_analytics` 与 `GET /api/v1/classrooms/{class_id}/learning-analytics/assessments`；前端桥接位于 `web/published-lesson.js`、`web/lesson-preview.js`、`student/qianduan/yuanma/xueshengduan/yemian/published_ketang.tsx`。隔离浏览器验收须检查教师预览零写入、班级提交后教师端可见、桌面与 390px 移动端无错位。

## 用户入口和实际操作

班级学情以学生数、已读占比、首次阅读记录趋势、阅读状态环图、章节分布和逐人明细组织。自动保存的位置与学生主动点击“标记已读”属于两类证据；“有记录”不等于正在上网，“全标已读”不等于知识掌握或测验通过。

使用隔离教师、两个班级和测试学生：在所属班级打开合成发布课件，朗读首段并暂停，跳转另一小节，标记已读；教师打开学情，核对已读数量及阅读位置。切换另一班级或发布版本，确认旧记录不会混入。

教师分布区实际控件为 `#analytics-dist-search`、`#analytics-dist-filter`、`[data-dist-action]`。从第 1 页翻到第 2 页，输入标题、选择低完成率，等待一次真实轮询回调；检查页码和输入光标。局部筛选不能改动上方学生进度、总完成率或图表。

## 文件和现有检查

- `web/published-lesson.js`、`web/word-course-reader.js`、`web/word-preview-runtime.js`；学生应用在 `student/qianduan/`。
- 教师：`web/learning-analytics.js`、`web/theme-jinke.css`；接口：`backend/app/learning_analytics.py`、`backend/app/classes.py`、`backend/app/assessments.py`。
- 自测数据：`backend/app/models.py`、`backend/app/course_publication.py`、`backend/app/courses.py`、`backend/app/course_schema.py`、`backend/app/main.py`、`backend/alembic/versions/20261218_assessment_evidence.py`、`web/lesson-preview.js`、`web/published-lesson.js`、`student/qianduan/yuanma/`。
- 单元：`tools/tests/word-course-reader.test.mjs`、`word-site-student-contract.test.mjs`、`learning-analytics.test.mjs`。
- 接口：`backend/tests/test_student_course_access.py`、`test_learning_analytics.py`、`test_assessment_analytics.py`、`test_word_course_access.py`、`test_word_preview_runtime.py`；浏览器运行时：`tools/tests/test_word_reader_runtime.py`。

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
