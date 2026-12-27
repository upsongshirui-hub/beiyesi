# 项目主页：校园隧道与功能介绍视频

范围：`web/homepage/index.html` 的 project-content 标记内的首页、`tunnel-home.*`、`data/campus-photos.js`、9 张校园照片的双尺寸资源、`preview.js` 与 `site-i18n.js` 的对应改动，以及 `assets/demo-media.js` 和制作流程/师生视角的五组新版媒体。课程选择、作品展示、团队介绍沿用同一标记外的壳，保留原有导航、登录、反馈、页脚。发布不涉及后端代码、数据库、模型、课程或视频生成。

2026-12-06 验收在只读程序副本上完成（交付证据与安装包存档于本地非开源交付目录）。`stage.py` 组装发布候选，保留页脚，把隧道模块、样式和弹层限定在首页；`browser_check.py` 用现有项目路由和 CSP 运行隔离本机 Chrome。已测九张图片、自动移动、悬停减速、点开、关闭、项目介绍跳转、五个视频入口、手机触控、减少动效设置、中英文切换、反馈弹窗，以及三个非首页公共路由及登录对话框。未提交公网反馈，未运行真实课件生成或付费服务。此条浏览器流程当前使用独立验收脚本，尚未接入通用 `jinke_verify` 浏览器驱动。

上线安装器仅允许明确列出的静态路径，按现网哈希核对，支持只读 check、原子替换、精确回退，不需要重启服务或备份整个数据库。

## 首屏加载修复（2026-12-06）

线上版原先由延迟模块添加首页样式类，随后等整批缩略图解码并统一淡入。本地第二版现已同步生产兼容性收口与四文件补丁：首屏采用最终排版，四张内嵌小图即时铺出；隧道模块接手同一批元素，每张图解码后单独替换。保留滚动引导、弹层、视频和非首页共享入口（对应交付证据与静态包存档于本地非开源交付目录）。

## 首页教学讲解视频体验工坊与登录态账号菜单（2026-12-22）

- 位置：位于首页 `#students`（学生视角）与 `#about`（页脚）之间（`web/homepage/index.html` 的 `project-content` 标记内），仅在 `/home` 展示；顶部导航栏登录态胶囊与展开菜单位于共享壳中（`site-ui.css`、`site-ui.js`），覆盖 `/home`、`/classrooms`、`/assignments`、`/team`。
- 权限与额度：依赖 `backend/app/homepage_video.py`（零数据库迁移，任务与临时材料存于 `<qmd_storage_dir>/../homepage-video-jobs`）。仅管理员授权的已激活账号（教师 / 学生 / 管理员）登录后可上传参考材料（`.docx/.pdf/.txt/.md`）并生成教学讲解视频；每人每日（北京时间 00:00 重置）最多可生成 120 秒（2 分钟），支持预设时长（30/60/90/120 秒）与自定义秒数（15–120 秒）；取消或失败自动退还预占额度。
- 隔离边界：不修改 `/api/v1/auth/me` 与 `portal_sessions.select_session` 多端会话契约，不写入教师课程库与 `qmd_store`，不改动现有教学视频工作室 `#videos` 与数据库迁移链。接口回归测试见 `backend/tests/test_homepage_video.py`。
- 2026-12-23 增量扩展（「我的课程」浮窗与讲解音色选择）：① 在时长选择按钮旁新增 4 音色选择胶囊（`#vs-speaker-btn` / `#vs-speaker-popover`，CosyVoice `longxiaochun_v2` / `longwan_v2` / `longcheng_v2` / `longshu_v2`，自动向上展开防遮挡）并将 `voice` 透传至后端 `HomepageVideoRequest`；② 在缩短后的「今日剩余可生成时长」条右侧放置「我的课程」入口按钮（`#vs-my-courses-btn`），点击缓慢浮现共享壳浮窗 `#my-courses-dialog`（关闭缓慢淡出，`html{scrollbar-gutter:stable}` 消除 Windows 滚动条开关抖动，不含「新建文件夹」按钮），支持搜索、导入本地 `.mp4`（`POST /api/v1/homepage/video-studio/import`，不扣每日额度）、置顶（`POST .../pin`）、卡片内播放、下载与移除（`DELETE .../jobs/{id}`，保留当日已用额度）；③ 移除底部重复「我的近期体验视频」条，下方视频卡片仅在当次新生成/制作中展示，后续登录统一收纳于「我的课程」浮窗。
- 2026-12-24 讲解视频图标渲染、脚本质量与全链路生成速度优化：① 在 `web/narration-player.js` 与 `web/narration.css` 中将全部 28 种平台图标、`summary` 勾选标记与热点箭头替换为内置矢量 SVG（零系统 Emoji 字体依赖，彻底根除 Linux 服务器无头 Chromium 渲染视频时的方框 `□` 缺字问题），修复 `token` 公式与双层说明文字层级（`.nar-token > span:not(.nar-latex)` + `.nar-token-detail`）、4 张以上卡片自动 2×2 网格、非卡片图标行内排版、底部字幕宽幅（`left: 7%; right: 7%`）与 `web/narration-video.js` 防字幕遮挡自适应缩放，并清除 `web/homepage/video-studio-home.js` 任务失败后的残留顶部提示条；② 在 `backend/app/homepage_video.py` 升级首页视频编导与快审规范：15–24 秒超短模式启用 `HOMEPAGE_SHORT_SCHEMA`（2–3 场景，115 字上限），按真实 CosyVoice 语速（~4.8 字/秒）重校 15/30/60/90/120 秒每页字数预算，精简审核载荷并增强确定性自愈（去除与标题重复的 `heading`、剥离 LaTeX 外层 `$`/`$$`、自动拆分 `row` 的 `label: text`、`speak` 符号口语化、`repair_captions` + 空格缩写合并、空/摘要字幕回填、无效动作/偏位 `mark`/缺柱 `chart`/超长文本/重复 ID 自动修复），修复重试提示词膨胀并在 `VIDEO_SCRIPT_INVALID` 回显首条具体原因；同步修复 `backend/app/narration_models.py` 中 `PHONETIC_CAPTION_HINTS` 误杀「德/贝/阿/欧/兰/斐」等正常中文单字的问题；③ **全链路生成提速**：`tools/dsh/runtime.mjs` 对 `operation === 'tool'` 跳过无用 skill 插件并连同 `teaching_video_content_review` 关闭 `reasoningEffort`；`tools/mcp/media_server.mjs` + `backend/app/narration_tts.py` 新增 `synthesize_audio_batch`（单次 DSH 会话并发 5 路百炼 CLI 合成全片未命中句子，取代逐句 N 次重启 DSH/LLM）并启用跨任务共享 `_audio_cache` 与原子化 `write_json`；`backend/app/teaching_video_render.py` 升级两阶段渲染（先批量截屏并立即释放浏览器内存 → 多线程并发 FFmpeg 编码 `-framerate 2 -tune stillimage -preset veryfast -crf 20`），缓存分段时长消除 O(S×N) 冗余 `ffprobe`，并为首页视频启用 `skip_clips: True`（本地 4 场景 8 句实测渲染由 `7.712s` 降至 `3.647s` 提速 **52.7%**，MP4 由 `483 KB` 压至 `421 KB`，`ffprobe` 由 `33` 次降至 `17` 次）；缓存版本链统一刷新至 `?v=20261224-video-opt2`。
