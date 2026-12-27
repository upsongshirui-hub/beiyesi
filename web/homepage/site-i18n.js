(() => {
  'use strict';
  const storageKey = 'bayes-home-language';
  const english = {
    '跳至主要内容':'Skip to main content',
    '智商博学':'Smart Business',
    '智商博学首页':'Smart Business home',
    'GitHub 仓库（新窗口打开）':'GitHub repository (opens in a new tab)',
    '主导航':'Main navigation',
    '项目主页':'Project Home',
    '课程选择':'Courses',
    '作业展示':'Student Work',
    '团队介绍':'Our Team',
    '教学可能':'Possibilities',
    '制作流程':'Workflow',
    '教学书架':'Library',
    '关于智商博学':'About',
    '师生登录':'Sign in',
    '从一份教材，':'From one textbook,',
    '展开课堂的更多可能。':'open up more possibilities for learning.',
    '进入智商博学':'Enter Smart Business',
    '项目介绍':'About Us',
    '了解更多':'Learn more',
    '智慧教学智能体 · 新商科全链路协同场景':'Smart Teaching Agents · Full-Chain Business Education',
    '四大智慧教学智能体':'Four core smart teaching agents',
    '教材解构智能体':'Deconstruction Agent',
    '精准解析 Word/PDF 目录与公式，自动生成结构化教案。':'Parses Word/PDF outlines and formulas into structured lesson plans.',
    '多模态创课智能体':'Course Creation Agent',
    '自动编译互动网页、Python 实验沙箱与微课语音讲解。':'Compiles interactive web pages, Python sandboxes, and narrated micro-lessons.',
    '质量审校智能体':'Quality Review Agent',
    '人机回环自动质检与按需打磨，将严谨质量留在教师手中。':'Runs human-in-the-loop checks and iterative refinements for teachers.',
    '启发伴学智能体':'AI Companion Agent',
    '嵌入零配置经管实验室，支持实时答疑、伴读与学情画像。':'Embeds zero-setup labs with live Q&A, read-aloud, and learning analytics.',
    '智商博学教学能力':'What you can do with Smart Business',
    'Word 教材':'Word textbooks',
    '教案制作':'Lesson creation',
    '互动网页':'Interactive pages',
    'Python 实验':'Python labs',
    '质量审核':'Quality review',
    '视频讲解':'Video explanations',
    '课程发布':'Course publishing',
    '班级学情':'Class insights',
    '向下，发现更多':'Scroll to explore',
    '从一个想法，到一次理解。':'From an idea to understanding.',
    '你的教学，':'Your teaching,',
    '由你展开。':'your way.',
    '从 Word 出发，去更远的课堂。':'Start with Word. Take your classroom further.',
    '确认教学范围与对象，制作教案、网页和实验，在审核与修订中打磨；按需加入讲解，再分享给学生。':'Choose your scope and learners. Create lessons, pages and labs, refine them through review, add explanations when needed, and share with students.',
    '为每一份想教与想学的好奇。':'For every curious teacher and learner.',
    '教学内容示意：从教材章节到互动课件，在同一页阅读、运行 Python 并查看结果。':'Teaching illustration: turn textbook sections into interactive lessons with reading, Python and results on one page.',
    '智商博学课堂':'Smart Business classroom',
    '探索中':'Exploring',
    '让每一个“为什么”，':'Give every “why”',
    '都有下一步。':'a next step.',
    '从读懂一段文字，到亲手验证一个想法。':'From understanding a passage to testing an idea yourself.',
    'Python · 动手试一试':'Python · Try it yourself',
    '# 从观察开始，发现变化':'# Observe first. Discover what changes.',
    '观察 · 验证 · 理解':'Observe · Test · Understand',
    '一页课件，更多可能。':'One page. More possibilities.',
    '内容示意':'Illustration',
    '到你想上的那堂课。':'to the class you want to teach.',
    '让重复的准备变得有序，':'Bring order to repetitive preparation.',
    '把教学的判断留在教师手中。':'Keep teaching decisions in your hands.',
    '选好范围，再出发。':'Choose a scope. Then begin.',
    '上传 Word 教材，确认章节范围与教学对象。为这一次制作，划定清楚的起点。':'Upload a Word textbook and confirm the sections and learners. Give each lesson a clear starting point.',
    '教材确认示意':'Explore textbook selection',
    '生成之后，还要打磨。':'Create first. Then refine.',
    '制作教案、网页和实验，经过质量审核，再按教学需要提出修订与复核要求。':'Create lessons, web pages and labs. Review their quality, then request changes and another review to suit your teaching.',
    '制作与审核示意':'Explore creation and review',
    '准备就绪，交给课堂。':'Ready for your classroom.',
    '预览课件、下载完整资源；需要时加入小节讲解视频，也可以直接发布给学生。':'Preview the lesson and download the full resource bundle. Add a section video if helpful, or publish directly to students.',
    '讲解与发布示意':'Explore explanations and publishing',
    '教师制作与审核介绍，静音循环播放':'Teacher creation and review overview, muted loop',
    '教师制作与审核功能示意':'Illustration of teacher creation and review',
    '确认 · 制作 · 打磨 · 分享':'Choose · Create · Refine · Share',
    '学生实验与讲解介绍，静音循环播放':'Student labs and explanations overview, muted loop',
    '学生实验与讲解功能示意':'Illustration of student labs and explanations',
    '每一次尝试，都是理解的开始。':'Every attempt begins an understanding.',
    '换到学生的这一侧，':'See it from the learner’s side.',
    '知识有了更多入口。':'More ways into knowledge.',
    '同一门课程，可以读、可以听，':'Read a course. Listen to it.',
    '也可以动手验证，跟着讲解慢慢理解。':'Test ideas and build understanding with explanations.',
    '读到关键处':'Read what matters',
    '按小节阅读，让知识脉络更清楚。':'Read section by section to follow the ideas clearly.',
    '让想法运行':'Put ideas into action',
    '在配套 Python 实验中观察结果。':'Explore results in the accompanying Python labs.',
    '换一种听法':'Listen your way',
    '通过课文朗读，跟上自己的节奏。':'Use read-aloud to learn at your own pace.',
    '需要时再讲一遍':'Another explanation, when needed',
    '打开教师制作的小节视频讲解。':'Open the section videos prepared by your teacher.',
    '去书架里，挑一种可能':'Find a possibility on the shelf',
    '抽出一本，':'Pick a book.',
    '展开一种课堂可能。':'Open a classroom possibility.',
    '从教师的准备，到学生的发现。':'From teacher preparation to student discovery.',
    '书本缓慢流动，悬停后可用滚轮左右浏览；点击展开介绍。':'Books drift slowly. Hover and use the wheel to browse, or select a book to explore.',
    '悬停滚轮浏览 · 轻点展开':'Hover to browse · Select to explore',
    '向左浏览书架':'Browse books to the left',
    '向右浏览书架':'Browse books to the right',
    '智商博学功能介绍书架':'Smart Business feature library',
    '打开第一本：教材确认':'Open book 1: Textbook selection',
    '打开第二本：制作与审核':'Open book 2: Creation and review',
    '打开第三本：网页与实验':'Open book 3: Pages and labs',
    '打开第四本：讲解与发布':'Open book 4: Explanations and publishing',
    '打开第五本：学生阅读与朗读':'Open book 5: Reading and read-aloud',
    '打开第六本：学生实验与讲解':'Open book 6: Labs and explanations',
    '01 / 从教材出发':'01 / START WITH A TEXTBOOK',
    '先选好':'Choose',
    '这一节。':'your scope.',
    '教材与范围确认':'Textbook and scope selection',
    '教材确认':'Textbook selection',
    '02 / 准备一堂好课':'02 / PREPARE A GREAT CLASS',
    '好课，':'Great lessons,',
    '慢慢打磨。':'thoughtfully refined.',
    '生成、审核与修订':'Create, review and revise',
    '制作与审核':'Creation and review',
    '03 / 让想法运行':'03 / PUT IDEAS INTO ACTION',
    '把“如果”，':'What if?',
    '运行一次。':'Try it out.',
    '网页与 Python 实验':'Web pages and Python labs',
    '网页与实验':'Pages and labs',
    '04 / 把知识讲清楚':'04 / EXPLAIN IT CLEARLY',
    '这一处，':'This part,',
    '再讲一遍。':'explained again.',
    '小节讲解与课程发布':'Section videos and publishing',
    '讲解与发布':'Explanations and publishing',
    '05 / 跟上自己的节奏':'05 / LEARN AT YOUR OWN PACE',
    '读进去，':'Read it.',
    '也听进去。':'Hear it.',
    '学生阅读与课文朗读':'Student reading and read-aloud',
    '阅读与朗读':'Reading and read-aloud',
    '06 / 为好奇多走一步':'06 / FOLLOW YOUR CURIOSITY',
    '亲手试，':'Try it yourself.',
    '才更懂。':'Understand more.',
    '动手实验与视频讲解':'Hands-on labs and video explanations',
    '实验与讲解':'Labs and explanations',
    '这里的配图与短片帮助你快速了解智商博学。':'These illustrations and short films introduce what Smart Business can do.',
    '让教学有时间表达，让学习有空间探索。':'Time for teaching to express. Space for learning to explore.',
    '回到顶部':'Back to top',
    '从你的角色，开始。':'Start with your role.',
    '选择入口，进入你的教与学空间。':'Choose your space for teaching and learning.',
    '我是教师':'I’m a teacher',
    '准备课程，分享知识与想法。':'Prepare courses. Share knowledge and ideas.',
    '进入教师端':'Teacher workspace',
    '我是学生':'I’m a student',
    '打开课程，在探索中理解。':'Open a course. Understand through exploration.',
    '进入学生端':'Student workspace',
    '使用已有账号登录 · 首次使用请向平台管理员获取激活方式':'Sign in with your account · Ask your administrator about first-time activation',
    '关闭入口选择':'Close role selection',
    '功能介绍':'Feature overview',
    '功能介绍视频':'Feature overview video',
    '功能示意图':'Feature illustration',
    '介绍短片暂时无法播放，可以先查看上方示意图与右侧说明。':'This short film is unavailable. You can still explore the illustration and description.',
    '以上短片用于介绍功能，不是真实制作任务的录屏。':'These films illustrate features; they are not recordings of real creation tasks.',
    '一本书，一种课堂可能。':'One book. One classroom possibility.',
    '下一本':'Next book',
    '收起介绍，放回书架':'Close overview and return to the shelf',
    '教师视角':'For teachers',
    '教学资源':'Teaching resources',
    '学生视角':'For learners',
    '从一份 Word 开始，先明确这次要教什么、教给谁。':'Start with a Word file. Decide what to teach and who will learn.',
    '选择 Word 教材':'Choose a Word textbook',
    '确认章节范围与教学对象':'Confirm sections and learners',
    '确认后开始制作':'Confirm, then start creating',
    '让内容先成形，再用教学判断把它打磨得更好。':'Give the content shape, then use your teaching judgment to refine it.',
    '制作教案、网页与实验':'Create lessons, web pages and labs',
    '质量审核与问题修订':'Review quality and address issues',
    '按教学需要继续修订复核':'Revise and review to suit your teaching',
    '让知识走出静态文字，在课件与实验之间建立联系。':'Take knowledge beyond static text. Connect lessons with experiments.',
    '在网页中阅读课程':'Read the course online',
    '运行配套 Python 实验':'Run the accompanying Python labs',
    '预览并下载完整资源包':'Preview and download the full resource bundle',
    '需要讲解的地方多讲一步，准备好的课程就可以分享。':'Explain where it helps. Share the course when it is ready.',
    '按需制作小节讲解':'Create section explanations as needed',
    '预览课件和讲解内容':'Preview lessons and explanations',
    '发布课程；不做视频也可以发布':'Publish your course, with or without videos',
    '用适合自己的节奏，进入一节课，理解一个知识点。':'Enter a lesson and understand an idea at your own pace.',
    '按小节阅读课程':'Read the course section by section',
    '听课文朗读':'Listen to the text read aloud',
    '回到关键内容继续理解':'Revisit key ideas to understand more',
    '从“好像懂了”，走到亲手试过、跟着讲清楚。':'Move from “I think I understand” to trying it and seeing it explained.',
    '在实验中观察变化':'Observe changes in a lab',
    '打开教师制作的小节讲解':'Open your teacher’s section explanations',
    '在阅读、实验与讲解之间探索':'Explore through reading, labs and explanations',
    '问卷与反馈':'Survey and feedback',
    '选择语言':'Choose a language',
    '搜索语言…':'Search languages…',
    '搜索语言':'Search languages',
    '选择你的语言':'Choose your language',
    '没有找到这个语言':'No matching language',
    '英语':'English',
    '让教学有时间表达，|让学习有空间探索。':'Time for teaching to express.|Space for learning to explore.',
    '始于一份教材，不止于一堂课。':'Starting with a textbook. Reaching beyond one class.',
    '从教师的准备，到学生的发现。|让技术照顾重复，让好奇走得更远。':'From teacher preparation to student discovery.|Let technology handle repetition, and let curiosity go further.',
    '探索智商博学':'Explore Smart Business',
    '教师的制作流程':'The teacher’s workflow',
    '学生的学习视角':'The learner’s perspective',
    '教学功能书架':'The feature library',
    '一起完善':'Make it better together',
    '参与使用问卷':'Take the short survey',
    '分享问题与想法':'Share a problem or idea',
    '每一种声音，都有下一步。':'Every voice can be a beginning.',
    '一个使用中的小发现，也可能成为下一次改进的起点。':'A small discovery while using Smart Business can inspire its next improvement.',
    '为教与学保留创造的空间':'Room for creativity in teaching and learning',
    '关闭问卷与反馈':'Close survey and feedback',
    '好课堂，|也从倾听开始。':'Great classrooms|begin with listening.',
    '一个想法，一点不同。|一起把智商博学变得更好。':'One idea can make a difference.|Let’s make Smart Business better together.',
    '听听你的声音。':'We’re listening.',
    '哪里让你停了一下？又有什么值得再往前一步？':'What made you pause? What could help you go further?',
    '反馈方式':'Ways to share feedback',
    '问题与建议':'Problems and ideas',
    '一分钟问卷':'A one-minute survey',
    '这次想分享':'What would you like to share?',
    '遇到问题':'A problem',
    '一个建议':'An idea',
    '喜欢这里':'Something I like',
    '你正在使用':'What are you exploring?',
    '官网首页':'The homepage',
    '教案与课件制作':'Lesson and course creation',
    '讲解视频':'Explanation videos',
    '学生学习与实验':'Student learning and labs',
    '其他':'Something else',
    '你的身份':'Your role',
    '先来看看':'Just looking around',
    '教师':'Teacher',
    '学生':'Student',
    '说说具体情况':'Tell us a little more',
    '必填':'Required',
    '可以描述发生了什么、你期待怎样，或一个新的想法。':'Describe what happened, what you expected, or a new idea.',
    '方便的话，留个联系方式':'Leave a way to reach you, if you like',
    '选填':'Optional',
    '邮箱或其他联系方式':'Email or another way to reach you',
    '你希望用智商博学做些什么？':'What would you like to do with Smart Business?',
    '可以多选':'Choose as many as you like',
    '更轻松地准备课程':'Prepare courses more easily',
    '制作可运行的实验':'Create labs that learners can run',
    '把难点讲得更清楚':'Explain difficult ideas more clearly',
    '探索新的学习方式':'Explore new ways to learn',
    '现在的智商博学，给你的感觉如何？':'How does Smart Business feel to you so far?',
    '还需要打磨':'Needs more refinement',
    '很期待继续使用':'Excited to keep exploring',
    '如果只能改进一件事…':'If we could improve just one thing…',
    '你最希望我们下一步做什么？':'What would you most like us to do next?',
    '提交后仅平台管理员可查看。草稿暂存当前浏览器；请勿填写密码或密钥。':'Only platform administrators can view your submission. Drafts stay in this browser; do not include passwords or API keys.',
    '为每一份认真表达留个位置':'A little space for every thoughtful voice',
    '导出副本':'Export a copy',
    '提交反馈':'Submit feedback',
    '已提交给平台管理员，感谢你的分享。':'Sent to the platform administrators. Thank you for sharing.',
    '反馈编号：':'Reference: ',
    '正在提交，请稍候…':'Sending, please wait…',
    '当前浏览器无法保存草稿，提交前请勿关闭页面，或先导出副本。':'This browser cannot save drafts. Keep this page open until you submit, or export a copy.',
    '提交过于频繁，请稍后重试。内容仍保留在这里。':'Too many submissions. Please try again later. Your response is still here.',
    '此次提交暂时无法确认，请保留内容并联系管理员。':'We could not confirm this submission. Keep your response and contact an administrator.',
    '尚未确认提交成功。内容仍保留在这里，请检查网络后重试，重复点击不会重复提交。':'Submission is not confirmed. Your response is still here. Check your connection and try again; retrying uses the same submission ID.',
    '内容未能保存，请导出文件保留。':'Unable to save your response. Please export a copy to keep it.',
    '副本已导出；导出不会向平台提交，请点击“提交反馈”发送。':'Your copy was exported. Exporting does not submit it; choose Submit feedback to send it.',
    '请先填写具体内容。':'Please tell us a little more first.',
    '反馈内容':'Feedback response',
    '使用问卷':'Usage survey',
    '智商博学 · 问卷与反馈':'Smart Business · Survey and feedback',
    '账号与剩余时长':'Account & remaining video quota',
    '账号信息与选项':'Account info & options',
    '平台账号':'Account',
    '手机号':'Phone',
    '学号':'Student ID',
    '管理员':'Admin',
    '用户':'User',
    '剩余可生成时长':'Remaining video time',
    '每日上限 2 分钟 · 次日 00:00 重置':'Daily limit: 2 min · Resets at 00:00',
    '已登录身份':'Signed-in roles',
    '进入工作空间':'Open workspace',
    '进入教师空间':'Teacher workspace',
    '进入学生空间':'Student workspace',
    '进入管理后台':'Admin console',
    '教学讲解视频体验':'Video Studio Experience',
    '我的课程':'My Courses',
    '返回我的课程':'Back to My Courses',
    '搜索我的课程':'Search my courses',
    '导入课堂':'Import Lesson',
    '正在导入…':'Importing…',
    '关闭我的课程':'Close My Courses',
    '还没有已生成的讲解视频':'No generated course videos yet',
    '在首页「智慧讲解工坊」一句话生成教学讲解视频，或点击右上角「导入课堂」添加本地 MP4。':'Generate a teaching video in the Video Studio on the homepage, or click "Import Lesson" to upload a local MP4.',
    '前往制作讲解视频':'Go to Video Studio',
    '清空搜索':'Clear search',
    '换个关键词试试，或清空搜索查看全部已生成的讲解视频。':'Try another keyword or clear search to see all your generated videos.',
    '智商博学 · 讲解视频':'Smart Business · Lesson Video',
    '本地导入':'Imported',
    '已导入':'Imported',
    '置顶':'Pin',
    '取消置顶':'Unpin',
    '下载 MP4':'Download MP4',
    '移除':'Remove',
    '确认移除':'Confirm remove',
    '取消':'Cancel',
    '正在上传本地 MP4 课堂视频，请稍候…':'Uploading local MP4 lesson video, please wait…',
    '已成功导入到「我的课程」，点击卡片即可播放。':'Imported into My Courses. Click the card to play.',
    '导入课堂失败，请确认文件为有效 MP4。':'Failed to import video. Please select a valid MP4 file.',
    '导入课堂失败，请稍后重试。':'Failed to import video. Please try again later.',
    '置顶操作失败。':'Failed to update pin state.',
    '移除视频失败。':'Failed to remove video.',
    '已从「我的课程」中移除该视频。':'Removed from My Courses.',
    '暂时无法加载我的课程列表，请稍后重试。':'Unable to load My Courses right now. Please try again.',
    '切换其他账号登录':'Sign in with another account',
    '退出登录':'Sign out',
    '每日 2 分钟体验':'2 min daily free trial',
    '智商博学 · 智慧讲解工坊':'Smart Business · AI Video Studio',
    '一句话生成教学讲解视频':'Turn Any Idea into a Teaching Video',
    '扬州大学商学院 · 智慧教学智能体协同 · 脚本编写 × 语音讲解 × 动态板书一体成片':'Business School of Yangzhou University · Smart Teaching Agents · Script × Voice × Animated Slides',
    '描述你想生成的教学讲解视频':'Describe the teaching video you want to create',
    '描述你想生成的教学讲解视频主题或要求，例如：用咖啡店涨价举例，讲解需求价格弹性与收入变化…':'Describe the teaching topic or lesson video you want to create, e.g. explain price elasticity of demand using a coffee shop pricing example…',
    '移除参考材料':'Remove attached material',
    '正在语音输入，请开始说话（再次点击麦克风结束）':'Listening… speak now (click mic again to stop)',
    '添加参考材料':'Attach material',
    '添加参考材料（DOCX / PDF / TXT / MD）':'Attach material (DOCX / PDF / TXT / MD)',
    '添加材料':'Add material',
    '选择生成视频时长':'Select video duration',
    '讲解声音':'Voice',
    '选择讲解声音':'Select narration voice',
    '4 种音色':'4 voices',
    '预设时长':'Preset durations',
    '30 秒':'30s',
    '60 秒':'60s',
    '90 秒':'90s',
    '120 秒':'120s',
    '概念快讲':'Quick brief',
    '标准微课':'Standard micro-lesson',
    '深度拆解':'In-depth walk-through',
    '完整精讲':'Full 2-min lesson',
    '自定义时长':'Custom duration',
    '自定义视频秒数':'Custom duration in seconds',
    '秒':'sec',
    '确定':'Apply',
    '支持 15–120 秒，且不超过今日剩余可生成时长':'15–120 seconds, within your daily remaining quota',
    '语音输入':'Voice input',
    '发送并生成教学讲解视频':'Generate teaching video',
    '生成教学讲解视频（Ctrl + Enter）':'Generate teaching video (Ctrl + Enter)',
    '示例主题':'Sample prompts',
    '试试这样问':'Try a prompt',
    '咖啡店涨价与需求价格弹性':'Coffee shop pricing & elasticity',
    '机会成本与沉没成本辨析':'Opportunity cost vs. sunk cost',
    '移动平均法与窗口权衡':'Moving averages & window size',
    '仅限管理员授权账号登录后体验 · 每人每日最多可生成 2 分钟教学讲解视频':'Sign in with an admin-authorized account · Up to 2 minutes of generated teaching video per day',
    '立即登录体验':'Sign in to try',
    '今日剩余可生成时长':'Remaining today',
    '视频生成进度与成品':'Video generation status and output',
    '我的近期体验视频':'Recent generated videos',
    '正在解析材料…':'Parsing file…',
    '请先登录管理员授权账号，再添加参考材料并生成视频。':'Please sign in with an authorized account before attaching materials.',
    '请先登录后再添加参考材料。':'Please sign in first to attach materials.',
    '参考材料上传失败，请检查文件格式与大小。':'Failed to upload material. Check file type and size.',
    '参考材料解析失败。':'Failed to parse attached material.',
    '当前浏览器暂不支持语音识别，请使用 Edge / Chrome 浏览器或直接输入文字。':'Speech recognition is not supported in this browser. Please type your prompt directly.',
    '未获取麦克风权限，请在浏览器地址栏允许麦克风后再试。':'Microphone permission denied. Allow mic access in your browser to use voice input.',
    '未检测到语音输入，请靠近麦克风重试。':'No speech detected. Please try again.',
    '未检测到可用的麦克风设备。':'No microphone detected.',
    '语音识别服务暂不可用，请直接输入文字。':'Speech service unavailable. Please type your prompt.',
    '语音输入已中断，请直接输入文字或重试。':'Voice input interrupted. Please type or try again.',
    '无法启动语音输入，请检查浏览器麦克风权限。':'Could not start voice input. Check microphone permissions.',
    '请输入 15 到 120 之间的整数秒数。':'Enter a whole number between 15 and 120.',
    '视频时长需在 15 秒至 120 秒（2 分钟）之间。':'Duration must be between 15 and 120 seconds.',
    '排队中':'Queued',
    '生成中':'Generating',
    '重试中':'Retrying',
    '已生成':'Ready',
    '生成失败':'Failed',
    '已停止':'Stopped',
    '脚本':'Script',
    '配音':'Voice',
    '合成':'Render',
    '质检':'Verify',
    '保存':'Publish',
    '正在生成教学讲解视频…':'Generating teaching video…',
    '生成通常需要 1–3 分钟，停止后预占时长会自动退还。':'Usually takes 1–3 minutes. Stopping refunds reserved daily quota.',
    '停止制作':'Stop',
    '中文讲解与同步字幕':'Narrated slides & subtitles',
    '下载 MP4':'Download MP4',
    '已停止本次视频生成，未消耗你今日的 2 分钟体验时长。':'Generation stopped. Your daily 2-minute quota was not charged.',
    '视频生成未完成，未消耗你今日的体验时长，请调整描述后重试。':'Generation did not complete. Your daily quota was not charged.',
    '教学讲解视频':'Teaching Video',
    '教学讲解视频已生成，可以直接播放或下载。':'Your teaching video is ready to watch or download.',
    '停止任务失败。':'Failed to stop job.',
    '已停止生成，预占时长已退还。':'Stopped generation and refunded reserved quota.',
    '请先登录管理员授权账号，即可开始生成教学讲解视频。':'Please sign in with an authorized account to generate a teaching video.',
    '请先输入至少 2 个字的视频讲解主题或要求。':'Please enter at least 2 characters describing the video topic.',
    '你今日 2 分钟教学讲解视频体验额度已用完，明日 00:00 自动重置。':'Your daily 2-minute video quota is used up. It resets tomorrow at 00:00.',
    '正在提交教学讲解视频任务…':'Submitting video generation job…',
    '登录状态已失效，请重新登录。':'Your session expired. Please sign in again.',
    '提交视频任务失败，请稍后重试。':'Failed to submit video job. Please try again.',
    '已开始制作教学讲解视频，可在下方查看实时进度。':'Video generation started. Follow live progress below.',
    '提交失败，请检查网络或模型配置后重试。':'Submission failed. Please check network or provider settings.',
    '相关服务':'required services'
  };

  const headings = {
    'hero-title': {
      'zh-CN':'<span class="hero-line">扬州大学商学院</span> <span class="hero-line">面向商科的<span class="highlight">人工智能</span>教学平台</span>',
      en:'<span class="hero-line">Business School of Yangzhou University</span> <span class="hero-line">An <span class="highlight">AI</span> teaching platform for business</span>'
    },
    'statement-title': {
      'zh-CN':'以智慧教学智能体协同，<br>将静态教材编译为沉浸式数字商科好课。<br>重塑新商科“教、学、研、训、评”全链路，<br>把时间留给教师的创造，把空间留给学生的探索。',
      en:'Powered by collaborative smart teaching agents, <br>compiling static textbooks into immersive digital business courses. <br>Reshaping teaching, learning, research, practice and assessment— <br>giving teachers time to create, and learners room to explore.'
    },
    'split-title': {
      'zh-CN':'工具简单一点，<br>想法走远一点。',
      en:'Simpler tools.<br>Ideas that go further.'
    }
  };
  let language = 'zh-CN';
  try { if (localStorage.getItem(storageKey) === 'en') language = 'en'; } catch (_) {}
  const aliases = {};
  let reverse = new Map();
  function rebuildReverse() { reverse = new Map(Object.entries(english).map(([zh,en]) => [en,zh])); }
  rebuildReverse();
  function t(key) {
    const original = aliases[key]?.['zh-CN'] || reverse.get(key) || key;
    return language === 'en' ? (aliases[key]?.en || english[original] || original) : original;
  }
  function elements(root,selector) {
    const matches = [...root.querySelectorAll(selector)];
    if (root.nodeType === Node.ELEMENT_NODE && root.matches(selector)) matches.unshift(root);
    return matches;
  }
  function apply(root = document, options = {}) {
    const isDocument = root === document;
    if (isDocument) {
      document.documentElement.lang = language;
      const currentPage = document.querySelector('.nav-links [aria-current="page"]');
      if (currentPage) document.title = `${t('智商博学')} · ${t(currentPage.textContent.trim())}`;
      document.querySelector('meta[name="description"]')?.setAttribute('content', language === 'en'
        ? 'Smart Business · Broad Learning makes room for creative teaching. Turn Word textbooks into lessons, interactive pages, labs and explanations.'
        : '智商博学，为教学留出创造的空间。从 Word 教材出发，展开教案、互动课件、实验与讲解。');
      if (options.headings !== false) Object.entries(headings).forEach(([id,copy]) => {
        const element = document.getElementById(id);
        if (element) {element.innerHTML = copy[language];element.removeAttribute('aria-label');}
      });
    }
    // Exact text-node replacements preserve SVGs, links, <br> and existing listeners.
    const walker = document.createTreeWalker(root === document ? document.body : root,NodeFilter.SHOW_TEXT);
    const nodes = [];
    while (walker.nextNode()) nodes.push(walker.currentNode);
    nodes.forEach(node => {
      if (node.parentElement.closest('script,style,textarea,[data-i18n],[data-no-translate],[data-language],.reveal-text')) return;
      const text = node.textContent.trim();
      const translated = t(text);
      if (translated !== text) node.textContent = node.textContent.replace(text,translated);
    });
    elements(root,'[data-i18n]').forEach(element => {
      const lines = t(element.dataset.i18n).split('|');
      const content = [];
      lines.forEach((line,index) => {
        if (index) content.push(document.createElement('br'));
        content.push(document.createTextNode(line));
      });
      element.replaceChildren(...content);
    });
    elements(root,'[data-i18n-attr]').forEach(element => {
      element.dataset.i18nAttr.split(';').forEach(rule => {
        const colon = rule.indexOf(':');
        if (colon > 0) element.setAttribute(rule.slice(0,colon).trim(),t(rule.slice(colon + 1).trim()));
      });
    });
    elements(root,'[aria-label],[title],[placeholder],img[alt]').forEach(element => {
      if (element.closest('[data-no-translate],.reveal-text')) return;
      ['aria-label','title','placeholder','alt'].forEach(attribute => {
        if (element.hasAttribute(attribute)) element.setAttribute(attribute,t(element.getAttribute(attribute)));
      });
    });
    elements(root,'[data-current-language]').forEach(element => {element.textContent = language === 'en' ? 'EN' : '中文';});
    elements(root,'[data-language-option]').forEach(element => {element.setAttribute('aria-checked',String(element.dataset.languageOption === language));});
  }
  function setLanguage(next) {
    if (!['zh-CN','en'].includes(next)) return false;
    if (language === next) return true;
    language = next;
    try { localStorage.setItem(storageKey,language); } catch (_) {}
    apply();
    window.dispatchEvent(new CustomEvent('bayes:languagechange',{detail:{language}}));
    return true;
  }
  // New interface copy can be registered without coupling translations to its markup.
  function register(entries) {
    Object.entries(entries).forEach(([key,value]) => {
      if (typeof value === 'string') english[key] = value;
      else { aliases[key] = value; if (value['zh-CN'] && value.en) english[value['zh-CN']] = value.en; }
    });
    rebuildReverse();
  }
  window.BayesI18n = {get language() {return language;},t,apply,setLanguage,register};
  apply();
})();
