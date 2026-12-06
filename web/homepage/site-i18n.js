(() => {
  'use strict';
  const storageKey = 'bayes-home-language';
  const english = {
    '跳至主要内容':'Skip to main content',
    '贝叶斯':'Bayes',
    '贝叶斯首页':'Bayes home',
    'GitHub 仓库（新窗口打开）':'GitHub repository (opens in a new tab)',
    '主导航':'Main navigation',
    '项目主页':'Project Home',
    '课程选择':'Courses',
    '作业展示':'Student Work',
    '团队介绍':'Our Team',
    '教学可能':'Possibilities',
    '制作流程':'Workflow',
    '教学书架':'Library',
    '关于贝叶斯':'About',
    '师生登录':'Sign in',
    '从一份教材，':'From one textbook,',
    '展开课堂的更多可能。':'open up more possibilities for learning.',
    '进入贝叶斯':'Enter Bayes',
    '项目介绍':'About Bayes',
    '了解更多':'Learn more',
    '贝叶斯教学能力':'What you can do with Bayes',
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
    '贝叶斯课堂':'Bayes classroom',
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
    '贝叶斯功能介绍书架':'Bayes feature library',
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
    '这里的配图与短片帮助你快速了解贝叶斯。':'These illustrations and short films introduce what Bayes can do.',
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
    '探索贝叶斯':'Explore Bayes',
    '教师的制作流程':'The teacher’s workflow',
    '学生的学习视角':'The learner’s perspective',
    '教学功能书架':'The feature library',
    '一起完善':'Make it better together',
    '参与使用问卷':'Take the short survey',
    '分享问题与想法':'Share a problem or idea',
    '每一种声音，都有下一步。':'Every voice can be a beginning.',
    '一个使用中的小发现，也可能成为下一次改进的起点。':'A small discovery while using Bayes can inspire its next improvement.',
    '为教与学保留创造的空间':'Room for creativity in teaching and learning',
    '关闭问卷与反馈':'Close survey and feedback',
    '好课堂，|也从倾听开始。':'Great classrooms|begin with listening.',
    '一个想法，一点不同。|一起把贝叶斯变得更好。':'One idea can make a difference.|Let’s make Bayes better together.',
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
    '你希望用贝叶斯做些什么？':'What would you like to do with Bayes?',
    '可以多选':'Choose as many as you like',
    '更轻松地准备课程':'Prepare courses more easily',
    '制作可运行的实验':'Create labs that learners can run',
    '把难点讲得更清楚':'Explain difficult ideas more clearly',
    '探索新的学习方式':'Explore new ways to learn',
    '现在的贝叶斯，给你的感觉如何？':'How does Bayes feel to you so far?',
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
    '贝叶斯 · 问卷与反馈':'Bayes · Survey and feedback'
  };

  const headings = {
    'hero-title': {
      'zh-CN':'<span class="hero-line">扬州大学商学院</span> <span class="hero-line">面向商科的<span class="highlight">人工智能</span>教学平台</span>',
      en:'<span class="hero-line">Business School of Yangzhou University</span> <span class="hero-line">An <span class="highlight">AI</span> teaching platform for business</span>'
    },
    'statement-title': {
      'zh-CN':'让一份教材，展开成<br>可阅读、可运行、可讲解的课程。<br>把时间留给教师的创造，<br>把空间留给学生的探索。',
      en:'Turn one textbook into<br>a course to read, run and explore.<br>Give teachers time to create.<br>Give learners room to discover.'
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
      if (currentPage) document.title = `${t('贝叶斯')} · ${t(currentPage.textContent.trim())}`;
      document.querySelector('meta[name="description"]')?.setAttribute('content', language === 'en'
        ? 'Bayes makes room for creative teaching. Turn Word textbooks into lessons, interactive pages, labs and explanations.'
        : '贝叶斯，为教学留出创造的空间。从 Word 教材出发，展开教案、互动课件、实验与讲解。');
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
