# 教材选择与范围确认

功能 ID：`textbook-confirmation`。教师入口为 `/teacher/#upload`，已有教材也可从“素材管理”恢复。

## 子功能

- 选择 Word/PDF、解析文本和目录，填写课程、章标题、教学对象和目标。
- 在目录确认页选择全文或指定小节；父子勾选保持一致。
- 目录改名、增删或调级先应用，再确认固定范围。扫描页识别与旧 `.doc` 转换是条件依赖。
- Word 目录可在原提示区域点击“核对实际范围”，只读显示服务端计算的小节、块数及下一小节前的截止边界，不调用模型。目录修改和切换教材后旧核对结果失效。
- 局部选区中的独立编号标题若与目录层级矛盾，确认返回 `SOURCE_SCOPE_AMBIGUOUS`，不扩大范围后继续制作。误层级可在现有目录编辑中修正；漏识别标题需先修正 Word 标题样式后重新导入。正文里的普通跨节引用不作为边界。
- 素材管理打开已保存课件时，前置代码上下文只按既有选中节点定位，不重新执行新制作的范围门禁。旧选区有疑点仍可读取旧任务与成果；重新确认、估算或提交制作继续严格检查范围，读取不能改写冻结记录。

## 用户入口和实际操作

在隔离实例使用无隐私的 `.docx` 样章：通过 `#source-file-input` 选择文件，点击“上传并解析目录”；核对课程和教学对象，选择“只生成勾选的小节”，勾选两个相邻小节，取消其中一个，再确认剩余范围。另测目录改名后未应用时不能直接确认。

上传经过 `POST /api/v1/source-documents/uploads`，确认经过 `POST /api/v1/source-document-versions/{id}/confirm-outline`。浏览器验收应记录教师选择及返回的确认范围；此处到确认边界即可，不能顺势调用真实 DSH。

历史读取回归另使用合成的旧记录：8.4 的冻结选区错误包含 8.5.1，且存在中断的 Word 任务。从“素材管理”点击“打开继续编辑”，应读取并显示原任务，不提交制作；核对冻结确认、输入、检查点和部分成果未改变。该场景已通过实际浏览器点击；不代表旧范围已纠正或付费任务已恢复生成。

## 文件和现有检查

- 界面：`web/course-flow.js` 的 `uploadView`、目录选择和 `confirm` 路径；入口壳为 `web/teacher.js`。
- 接口：`backend/app/qmd.py`、`backend/app/source_parser.py`、`backend/app/source_scope.py`、`backend/app/lesson_context.py`。
- 单元：`tools/tests/course-flow.test.mjs` 中所选小节级联、全文/空范围、目录修改应用和迟到响应场景。
- 接口：`backend/tests/test_source_parser.py`、`test_qmd_outline_scope.py`、`test_directory_edit.py`。

```powershell
.venv\Scripts\python.exe tools\jinke_verify.py plan --feature textbook-confirmation
.venv\Scripts\python.exe tools\jinke_verify.py run --feature textbook-confirmation --layer unit --output <隔离证据目录>
.venv\Scripts\python.exe tools\jinke_verify.py run --feature textbook-confirmation --layer api --output <隔离证据目录>
```

## 通过证据与保护范围

保留确认前后的选择截图、确认请求与教材范围的脱敏断言、测试结果。确认内容必须与所选小节一致；切换教材后旧响应不能覆盖新教材；教师只核对目录时不应产生生成任务。

范围回归样章包含8.4、8.4.1、8.5及8.6：只选8.4应保留其下级、图表及公式，并在8.5之前截止。另覆盖8.5误设为更深标题、8.5漏识别、正常正文引用8.5及明确的教师层级覆盖。范围摘要来自同一份有序选区；不使用页面显示名称推断授权范围。

只修改确认流程时保护侧栏、制作状态页、学生课件和已发布版本。缓存版本号仅按实际依赖链更新。

## 验证边界

原生 `.docx` 测试通过不代表扫描 PDF 的 OCR、旧 `.doc` 的 LibreOffice 转换可用。需要这些格式时单独检查依赖和实际输入；不能把“解析失败”记作空教材成功。

本地第 8 章验收：正文句末 `## 8.5 …` 等明确编号标题单独入树，前文留在原节。8.4 和 8.6 的后台选区分别截止在 8.5 和 8.7 前。Word 横线重音 U+203E 保留为 LaTeX overline；目录页保留按需核对按钮，不再默认展开选区说明。
