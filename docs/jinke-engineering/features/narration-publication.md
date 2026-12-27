# 讲解演示、视频与发布

功能 ID：`narration-publication`。入口为教师左侧栏独立的「智慧讲解agent」（`/teacher/#studio`）、课程制作完成后的「进入智慧讲解agent」、教学网页库内的「智慧讲解」快捷入口，以及 `/teacher/#review`。

三类视频任务的可选数据库队列、按类型重试、取消确认与执行器生命周期另见 [generation-execution](generation-execution.md)。讲解正文生成与其他 JSON 存储仍保留原单网页进程边界。

## 子功能

- 「智慧讲解agent」（`/teacher/#studio`）独立置于左侧「教学空间」下「制作教学网页」下方，可直接选择任意已完成或已发布的教学网页制作小节讲解/教学视频并前往预览与发布（或更新发布版本）；也可从「制作教学网页」完成后点击「进入智慧讲解agent」带入当前课程。隔离测试保留 `#editor` 旧链接，再点击 `[data-course-action="go-narration"]`。教师只读预览只接受本人当前发布版本中的讲解音频。
- 审核通过的 Word 成果进入讲解演示，无需重新生成课件。
- 教师可直接进入预览发布，也可选择小节制作并确认讲解，按需制作视频后发布。
- 发布目标为公开或指定班级；未确认、过期或内容已变的讲解不得当作当前可用讲解。
- 课件修订后保留已有媒体，并标明哪些讲解需要复核。

## 用户入口和实际操作

在隔离实例准备合成完成成果。先走“不制作视频 → 预览与发布 → 选择隔离班级 → 发布”的路径，验证新课程可供该班级学生读取。再为第二个合成小节准备已确认的讲解与本地测试音频，打开灯泡；视频插入只应落在所选小节。

制作结果到讲解入口为 `[data-course-action="go-narration"]`；发布动作由现有发布表单和受控 API 完成。测试供应商必须替代真实配音、视频生成服务。课程发布只在测试数据库执行，不能使用正式课程做验收样例。

## 文件和现有检查

- `web/narration-studio.js`、`web/narration-player.js`、`web/course-flow.js`、`web/word-course-preview.js`。
- `backend/app/word_course_bridge.py`、`narration.py`、`narration_playback.py`、`course_publication.py`。
- 单元：`tools/tests/narration-studio.test.mjs`、`course-flow.test.mjs`、`word-course-preview.test.mjs`。
- 接口：`backend/tests/test_word_course_bridge.py`、`test_narration_confirm.py`、`test_narration_playback.py`、`test_course_publication.py`、`test_publish_review_gate.py`。

```powershell
.venv\Scripts\python.exe tools\jinke_verify.py plan --feature narration-publication
.venv\Scripts\python.exe tools\jinke_verify.py run --feature narration-publication --layer unit --output <隔离证据目录>
.venv\Scripts\python.exe tools\jinke_verify.py run --feature narration-publication --layer api --output <隔离证据目录>
```

## 通过证据与保护范围

保留目标班级、发布版本、学生读取结果、所选小节与讲解关联的断言。重复准备成果不能生成多份版本或覆盖教师添加的视频；失败的插入或发布不能显示成功。未制作视频应仍可完成发布，幻灯片/音频讲解也可独立播放。

保护已有视频文件、媒体摘要、确认记录、正式发布快照与其他小节。课件改动涉及讲解时检查影响提示，不能自动删除所有旧视频或未经教师操作重发课程。

## 验证边界

测试音频和模拟视频供应商只证明队列、保存、授权和播放流程，不证明真实配音质量、口型或视频渲染性能。涉及这些质量目标时，单独报告尚未实测的供应商路径。
