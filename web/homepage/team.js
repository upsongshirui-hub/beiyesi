(() => {
  'use strict';
  const root = document.querySelector('#team-root');
  if (!root) return;

  const $ = selector => root.querySelector(selector);
  const $$ = selector => [...root.querySelectorAll(selector)];
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  const en = () => window.BayesI18n?.language === 'en';
  const t = (zh, enText) => en() ? enText : zh;

  window.BayesI18n?.register({
    '扬州大学商学院院标': 'Emblem of Business School of Yangzhou University',
    '扬州大学商学院 · 产业经济研究院 · 扬子津校区': 'Business School · Institute of Industrial Economics · Yangzijin Campus',
    '扬州大学商学院|与智商博学教学团队': 'Yangzhou University Business School & Smart Business Team',
    '扬州大学商学院（同时挂牌“产业经济研究院”）坐落于江苏省扬州市扬子津校区（华扬西路 196 号）。学院秉承扬州大学“求是担当”校训与“市场化、实践化、国际化”办学理念，融通经济学与管理学两大门类；由罗立群老师指导、两位数字经济专业本科生共同构建的智商博学平台，以人工智能技术与师生创造力为双核内驱，让教研与实践在真实商业场景中协同进化。': 'Located at Yangzijin Campus (196 Huayang West Road, Yangzhou), Yangzhou University Business School (alongside the Institute of Industrial Economics) upholds the motto of “Seeking Truth and Taking Responsibility” and a market-oriented, practice-driven, internationalized vision. Advised by Prof. Liqun Luo and co-built with two Digital Economy undergraduates, the Smart Business · Broad Learning platform combines AI technology and teacher-student creativity as a dual-core engine for evolving business education.',
    '1998 年 7 月正式建院': 'Established in July 1998',
    '扬州大学扬子津校区（西区）': 'Yangzijin West Campus, YZU',
    '国家级一流本科专业建设点': 'National First-Class Majors',
    '扬州大学商学院官网': 'Official School Site',
    '扬州大学商学院行政楼与向学楼校园全景照片': 'Panoramic view of Business School Administration Building and Xiangxue Building, Yangzhou University',
    '扬州大学商学院行政楼与向学楼实景 · 扬子津校区': 'Business School Administration Building & Xiangxue Building · Yangzijin Campus',
    '学院与学科核心数据': 'School & academic key figures',
    '办学溯源': 'Heritage Origin',
    '六校合并组建扬州大学，汇集商科与经管育人传统': 'Founded in the 1992 merger of six colleges that formed Yangzhou University.',
    '正式建院（7 月）': 'School Founded (July)',
    '整合经济类与管理类学科资源，正式组建扬州大学商学院': 'Consolidated economics and management disciplines into the Business School.',
    '教职工队伍': 'Faculty & Staff',
    '汇聚教授、副教授与海内外博士学位中青年骨干教师': 'Professors, associate professors, doctoral advisors, and overseas-trained scholars.',
    '经管本科专业': 'Undergraduate Programs',
    '含工商管理、经济学国家级一流本科专业及省级一流建设点': 'Includes National & Provincial First-Class Undergraduate Construction Sites.',
    '专业硕士学位点': 'Professional Master’s Degrees',
    'MBA、MPA、MPAcc、金融硕士、农业硕士等本硕博贯通体系': 'MBA, MPA, MPAcc, Master of Finance, Agricultural Management PhD & more.',
    '从多校汇流，到面向数智时代的新商科': 'From Historical Roots to Digital-Era Business Education',
    '沿时间线点击节点，了解扬州大学商学院的发展脉络与数智教研探索。': 'Select a milestone on the timeline to explore the school’s evolution and digital teaching innovation.',
    '学院发展阶段': 'School development milestones',
    '本硕博一体的经管学科格局': 'Integrated Undergraduate, Master’s & Doctoral Disciplines',
    '按学科层次筛选': 'Filter by discipline group',
    '全部方向': 'All Tracks',
    '一流专业建设': 'First-Class Majors',
    '经济学门类': 'Economics',
    '管理学门类': 'Management',
    '硕博与专业学位': 'Graduate Degrees',
    '校园气象与经管实验图景': 'Campus Life & Digital Business Lab',
    '扬子津校区向学楼、笃行楼与昭文馆等教学科研空间，同线上智能实验环境相互呼应。': 'Physical halls like Xiangxue Building, Duxing Building, and Zhaowen Library pair with online interactive labs.',
    '扬州大学教学楼建筑与“严谨求实 团结奋进”校风题字实景摄影': 'Yangzhou University teaching building with calligraphy inscription',
    '校园实景摄影': 'Campus Photo',
    '求是担当，学在扬大': 'Rigorous Scholarship on Campus',
    '建筑外立面与校园林荫记录着一代代经管学子的求学岁月。摄影：清影QY（Wikimedia Commons, CC BY 3.0）。': 'Leafy walkways and teaching halls reflect generations of student scholarship. Photo by 清影QY (Wikimedia Commons, CC BY 3.0).',
    '数智商科与经管实验空间教学功能示意': 'Illustration of the Digital Economics & Management Lab',
    '教学实验示意': 'Lab Illustration',
    '数智化经管实验生态': 'Digital Economics Lab Ecosystem',
    '围绕计量实证、经济数据挖掘与虚拟仿真实验，让模型推演与 Python 运行在浏览器中一步到位。': 'Econometric modeling, data mining, and browser-based Python notebooks bring empirical thinking into class.',
    '智商博学师生共创教研与作业展厅互动循环示意': 'Illustration of faculty-student co-creation and public gallery feedback loop',
    '教研闭环示意': 'Co-Creation Loop',
    '教研相长与开放展厅': 'Teaching & Student Work Co-Creation',
    '教师将教材转化为可运行课堂，学生用真实研究回答现实议题，经点评审核后面向全站公开讨论。': 'Teachers turn textbooks into interactive classes; students investigate real questions and share reviewed results.',
    '双核内驱、三个打破，打造持续进化的商业智能教学平台': 'Dual-Core Drive & Three Breakthroughs: A Self-Evolving Business AI Platform',
    '秉持项目指导教师罗立群老师的建设理念，区别于传统“单向固化”教学软件，平台随技术进步、产业发展与师生共创不断演化生长。': 'Guided by Prof. Liqun Luo’s vision, Smart Business breaks from static one-way courseware to continuously evolve alongside technology, industry, and co-creation.',
    '人工智能技术内驱': 'AI-Powered Inner Drive',
    '面向商业人工智能与数智商科转型，将教师从繁重重复的备课准备中解放，把更多时间投入到教学启发与教学创新。': 'Frees teachers from repetitive lesson preparation in the era of Business AI so they can focus on inspiration and pedagogy.',
    '师生创造力共创': 'Teacher-Student Creativity',
    '不把老师和学生限制在预设模板里，而是以学生作为课堂与平台的真正主角，在师生共同参与中持续扩展平台形态与能力。': 'Places students at the center as co-creators rather than passive viewers, expanding the platform’s capabilities together.',
    '打破学与教的界限': 'Break the Boundary Between Learning & Teaching',
    '告别教师单向传输、学生死记硬背的旧模式，倡导“做中学、学中做”，激发师生双方的主动性与创造力。': 'Replaces passive memorization and one-way lectures with learning by doing, unleashing both faculty and student creativity.',
    '打破产业与学校的界限': 'Break the Boundary Between Industry & Campus',
    '紧扣经济学、管理学与商业实践特点，把真实产业场景和企业难题搬进平台，转化为学生的实训与研究课题。': 'Brings authentic business scenarios and industry problems directly into coursework as hands-on student projects.',
    '打破教学与科研的界限': 'Break the Boundary Between Teaching & Research',
    '在平台内开展经济学模拟、政策演化分析、风险测度与数据挖掘实证，让课堂实验自然衔接科研训练。': 'Integrates economic simulation, policy evolution modeling, and empirical data mining directly into everyday classes.',
    '成果可见，伴随终身成长与求职就业：': 'Visible Outcomes for Growth & Careers:',
    '学生在平台完成的项目、实证网页与数据分析成果不仅是对学习成长的记录与激励，更可作为面向社会公开展示的能力档案，在升学与求职时直观呈现自己做过什么、解决过什么真问题。': 'Projects and interactive studies published on the platform form a lasting portfolio demonstrating real problem-solving skills for graduate study and careers.',
    '智商博学平台共建团队与分工协作': 'The Team Behind Smart Business',
    '由扬州大学商学院罗立群老师担任项目指导教师，与两位数字经济专业本科生共同发起构建、持续迭代。': 'Advised by Prof. Liqun Luo (Business School, Yangzhou University) and co-built with two Digital Economy undergraduates.',
    '指导教师 · 罗立群老师': 'Faculty Advisor · Prof. Liqun Luo',
    '扬州大学商学院教师，主讲《经济数据挖掘与分析》《移动开发技术》等课程，研究聚焦经济数据挖掘、产业战损情报与评估及关键技术出口管制风险治理，著有《产业战损情报与评估的理论和方法》。负责项目顶层教育理念、“三个打破”商科方向与产教研融合指导。': 'Faculty at Yangzhou University Business School teaching Economic Data Mining and Mobile Development. His research spans economic data mining, industrial damage intelligence, and export-control risk governance. Guides the dual-core vision and Three Breakthroughs.',
    '教师个人主页': 'Faculty Profile',
    '核心共建 · 两位数字经济专业本科生': 'Co-Builders · Two Digital Economy Undergraduates',
    '立足数字经济专业兼修经管理论与数据工程的学科背景，践行“让学生成为平台主角”的共创理念，承担需求规划、前后端工程开发、互动课件与全站交流体系的持续研发与打磨。': 'Combining economics training with data engineering, two Digital Economy undergraduates lead product design, full-stack development, interactive labs, and continuous platform iteration.',
    '人工智能内驱与数智实验': 'AI Engine & Empirical Labs',
    '以人工智能技术与师生创造力为双核，打通 Word 教材解析、教案与互动网页制作、Pyodide 浏览器实证及经济学模拟演化，将教师从繁重准备中解放，让学生在做中学、学中做。': 'Connects Word textbook parsing, interactive pages, browser-native Pyodide labs, and economic simulations into a dual-core self-evolving studio.',
    '真实项目沉淀与成长档案': 'Public Portfolio & Career Archive',
    '围绕真实商业与科研议题，支持学生提交 HTML 交互报告与 Jupyter 分析笔记本，经教师审阅点评后进入公开作业展厅，沉淀为可展示、可交流的个人能力档案，赋能升学与就业。': 'Students publish faculty-reviewed HTML reports and Jupyter notebooks to a public gallery that serves as an enduring portfolio of verified capabilities.',
    '欢迎体验课程书架，或与教学团队交流共建建议': 'Explore the course shelf or share suggestions with our team',
    '扬州大学商学院地址：江苏省扬州市邗江区华扬西路 196 号（扬子津校区）。': 'Address: No. 196 Huayang West Road, Hanjiang District, Yangzhou (Yangzijin Campus).',
    '提出改进建议': 'Send Feedback',
  });
  window.BayesI18n?.apply(root);

  const TIMELINE = [
    {
      year: '1992',
      labelZh: '六校汇流',
      labelEn: 'Six-College Merger',
      titleZh: '扬州大学组建，商科育人奠基',
      titleEn: 'Founding of Yangzhou University',
      bodyZh: '1992 年，由扬州师范学院、江苏农学院、扬州工学院、扬州医学院、江苏水利工程专科学校、江苏商业专科学校等六校合并组建扬州大学，汇集了深厚的财经与商业管理教育积淀。',
      bodyEn: 'In 1992, six institutions—including Jiangsu Commercial College—merged to form Yangzhou University, bringing together rich traditions in commerce and economic management.',
      facts: [
        {kZh: '历史起点', kEn: 'ORIGIN', vZh: '融合原江苏商业专科学校与多校经管力量', vEn: 'Combined faculty from Jiangsu Commercial College and partner schools'},
        {kZh: '校训传承', kEn: 'ETHOS', vZh: '求是担当 · 知行合一', vEn: 'Seeking truth, taking responsibility, uniting theory and practice'},
      ],
    },
    {
      year: '1997',
      labelZh: '经管重组',
      labelEn: 'Reorganization',
      titleZh: '经济与管理学科整合优化',
      titleEn: 'Economics & Management Integration',
      bodyZh: '随着学校学科体系的调整优化，1997 年将全校相关经济类与管理类专业进行重组，组建经济管理学院，为跨专业协同培养奠定制度基础。',
      bodyEn: 'In 1997, related economics and management majors across the university were reorganized into the School of Economics and Management.',
      facts: [
        {kZh: '学科口径', kEn: 'SCOPE', vZh: '打通经济学与工商管理教学资源', vEn: 'Unified curriculum across economics and management'},
        {kZh: '办学导向', kEn: 'ORIENTATION', vZh: '市场化、实践化、国际化', vEn: 'Market-oriented, practice-focused, internationalized'},
      ],
    },
    {
      year: '1998.07',
      labelZh: '正式建院',
      labelEn: 'Business School Founded',
      titleZh: '扬州大学商学院正式成立',
      titleEn: 'Official Establishment of the Business School',
      bodyZh: '1998 年 7 月，扬州大学商学院正式组建成立（同时挂牌“产业经济研究院”）。历经二十余年建设，逐步形成涵盖本、硕、博及多类专业学位的完整经管人才培养体系。',
      bodyEn: 'In July 1998, Yangzhou University Business School (alongside the Institute of Industrial Economics) was formally established, growing into a full undergraduate-to-doctoral system.',
      facts: [
        {kZh: '挂牌机构', kEn: 'INSTITUTE', vZh: '扬州大学商学院 · 产业经济研究院', vEn: 'Business School & Institute of Industrial Economics'},
        {kZh: '学位跨越', kEn: 'DEGREES', vZh: '从本科拓展至学术硕士、专业硕士与交叉博士点', vEn: 'Undergraduate, Academic Master’s, Professional Master’s & PhD'},
      ],
    },
    {
      year: '扬子津',
      labelZh: '扬子津新篇',
      labelEn: 'Yangzijin Campus',
      titleZh: '扎根扬子津校区，深化经管实验教学',
      titleEn: 'Modern Teaching & Labs at Yangzijin Campus',
      bodyZh: '学院整体坐落于扬州市邗江区华扬西路 196 号扬子津校区（西区），依托向学楼、笃行楼、昭文馆及经济管理实验教学中心，面向长三角产业与乡村全面振兴需求开展产学研协同育人。',
      bodyEn: 'Based at Yangzijin West Campus (196 Huayang West Road), the school integrates modern teaching halls, Zhaowen Library, and empirical economics labs serving the Yangtze River Delta.',
      facts: [
        {kZh: '校区地址', kEn: 'LOCATION', vZh: '江苏省扬州市邗江区华扬西路 196 号', vEn: '196 Huayang West Road, Yangzhou, Jiangsu'},
        {kZh: '实践平台', kEn: 'PRACTICE', vZh: '经管综合实验室 · MBA 案例中心 · 产学研基地', vEn: 'Integrated Business Labs & MBA Case Center'},
      ],
    },
    {
      year: 'TODAY',
      labelZh: '数智与智商博学',
      labelEn: 'Digital & Smart Business',
      titleZh: '探索人工智能赋能的商科教研新范式',
      titleEn: 'AI-Assisted Business Curriculum & Smart Business',
      bodyZh: '面向数字经济与人工智能浪潮，教学与工程团队共创“智商博学教学平台”：教师从 Word 教材出发生成教案、互动网页与 Python 实验，学生在浏览器中亲手验证经济规律并将优秀作业推向公开展示。',
      bodyEn: 'Faculty and engineers co-built the Smart Business · Broad Learning Teaching Platform: turning Word textbooks into interactive lessons and browser-native Python labs, with faculty-reviewed student work published openly.',
      facts: [
        {kZh: '核心突破', kEn: 'PLATFORM', vZh: 'Word 教材 → 互动课件 / Python 实验 → 公开作业展厅', vEn: 'Word textbooks → Interactive classes & Python → Public gallery'},
        {kZh: '育人目标', kEn: 'GOAL', vZh: '把准备效率留给工具，把思辨与创造留给师生', vEn: 'Keep scholarly judgment with teachers and hands-on discovery with students'},
      ],
    },
  ];

  const DISCIPLINES = [
    {
      group: 'first-class economics',
      badge: 'national',
      badgeZh: '国家级一流本科建设点',
      badgeEn: 'National First-Class Major',
      code: '020101',
      titleZh: '经济学（国家级一流）',
      titleEn: 'Economics (National First-Class)',
      descZh: '夯实微观、宏观与计量经济学理论功底，强化经济数据采集、定量建模与政策评估能力。',
      descEn: 'Rigorous training in microeconomics, macroeconomics, econometrics, and policy evaluation.',
      tagsZh: ['理论经济', '计量实证', '政策分析'],
      tagsEn: ['Theory', 'Econometrics', 'Policy'],
    },
    {
      group: 'first-class management',
      badge: 'national',
      badgeZh: '国家级一流本科建设点',
      badgeEn: 'National First-Class Major',
      code: '120201',
      titleZh: '工商管理（国家级一流）',
      titleEn: 'Business Administration (National First-Class)',
      descZh: '聚焦现代企业战略、组织治理与运营决策，依托案例教学与数智沙盘培养复合管理人才。',
      descEn: 'Focuses on corporate strategy, organizational governance, operations, and case-based leadership.',
      tagsZh: ['战略管理', '组织决策', '案例竞赛'],
      tagsEn: ['Strategy', 'Governance', 'Case Method'],
    },
    {
      group: 'first-class management',
      badge: 'provincial',
      badgeZh: '省级一流本科建设点',
      badgeEn: 'Provincial First-Class Major',
      code: '120203',
      titleZh: '会计学与财务管理',
      titleEn: 'Accounting & Financial Management',
      descZh: '会计学获批省级一流本科专业建设点，与财务管理协同推进智能财务、审计合规与资本运营教学。',
      descEn: 'Provincial First-Class Accounting major paired with Financial Management and intelligent financial analytics.',
      tagsZh: ['智能会计', '公司金融', '审计合规'],
      tagsEn: ['Smart Accounting', 'Corporate Finance', 'Audit'],
    },
    {
      group: 'first-class management',
      badge: 'provincial',
      badgeZh: '省级一流本科建设点',
      badgeEn: 'Provincial First-Class Major',
      code: '120301',
      titleZh: '农林经济管理',
      titleEn: 'Agricultural & Forestry Economics',
      descZh: '省级一流本科专业建设点，依托农业管理现代化博士点，聚焦乡村产业振兴与食物系统现代治理。',
      descEn: 'Provincial First-Class major connected to the doctoral track in agricultural modernization and rural governance.',
      tagsZh: ['乡村产业', '现代农业', '涉农治理'],
      tagsEn: ['Rural Industry', 'Agri-Policy', 'Governance'],
    },
    {
      group: 'economics',
      badge: 'track',
      badgeZh: '经济学门类专业',
      badgeEn: 'Economics Track',
      code: '0201 / 0203',
      titleZh: '数字经济 · 金融学 · 国际经贸',
      titleEn: 'Digital Economy · Finance · Int’l Trade',
      descZh: '面向平台经济、金融科技与开放型经济需求，训练机器学习预测、风险测度与跨境贸易实务能力。',
      descEn: 'Covers platform economics, quantitative finance, systemic risk, and international trade practice.',
      tagsZh: ['数字经济', '金融学', '国际经济与贸易'],
      tagsEn: ['Digital Economy', 'Finance', 'Int’l Trade'],
    },
    {
      group: 'management',
      badge: 'track',
      badgeZh: '管理学与中外合作',
      badgeEn: 'Management & Joint Program',
      code: '1202 / 1204',
      titleZh: '市场营销 · 电商 · 公共管理 · 国际商务',
      titleEn: 'Marketing · E-Commerce · Public Mgmt · Int’l Business',
      descZh: '涵盖市场营销、电子商务、公共事业管理、行政管理及国际商务（中外合作办学），兼顾商业洞察与公共治理。',
      descEn: 'Integrates consumer analytics, digital commerce, public administration, and international business.',
      tagsZh: ['市场营销', '公共管理', '国际商务(中外合作)'],
      tagsEn: ['Marketing', 'Public Mgmt', 'Joint Int’l Business'],
    },
    {
      group: 'graduate',
      badge: 'national',
      badgeZh: '博士与一级学科学位',
      badgeEn: 'PhD & Academic Master’s',
      code: 'PHD / MS',
      titleZh: '交叉学科博士与一级学科硕士点',
      titleEn: 'Doctoral & Academic Master’s Programs',
      descZh: '拥有农业管理现代化二级交叉学科博士点，以及应用经济学、工商管理、管理科学与工程、农林经济管理等硕士学位点。',
      descEn: 'Doctoral program in Agricultural Management Modernization plus Academic Master’s in Applied Economics and Management.',
      tagsZh: ['农业管理现代化博士点', '应用经济学硕士', '工商管理硕士'],
      tagsEn: ['PhD Track', 'Applied Economics MS', 'Management MS'],
    },
    {
      group: 'graduate',
      badge: 'provincial',
      badgeZh: '专业学位教育中心',
      badgeEn: 'Professional Degrees',
      code: 'PRO DEGREES',
      titleZh: 'MBA · MPA · MPAcc · 金融 · 农业硕士',
      titleEn: 'MBA · MPA · MPAcc · MF · MAE',
      descZh: '构建苏中地区具有重要影响力的专业学位教育体系，强化企业真实课题、政策咨询与案例大赛实训。',
      descEn: 'Established professional degree hub in central Jiangsu emphasizing real industry projects and case competitions.',
      tagsZh: ['MBA 教育中心', 'MPAcc / MPA', '金融与农业硕士'],
      tagsEn: ['MBA Center', 'MPAcc / MPA', 'Finance & Agri Master'],
    },
  ];

  // ---------- 1. Timeline ----------
  let activeMilestone = 4; // Start on today/Bayes or switch freely
  function renderTimeline(animate = false) {
    const tabs = $('#timeline-tabs');
    const stage = $('#timeline-stage');
    const fill = $('#timeline-fill');
    if (!tabs || !stage) return;

    tabs.innerHTML = TIMELINE.map((item, idx) => `
      <button type="button" class="timeline-tab" role="tab" data-step="${idx}"
        aria-selected="${idx === activeMilestone}" tabindex="${idx === activeMilestone ? 0 : -1}">
        <b>${item.year}</b>
        <span>${en() ? item.labelEn : item.labelZh}</span>
      </button>
    `).join('');

    const pct = ((activeMilestone + 1) / TIMELINE.length) * 100;
    if (fill) fill.style.setProperty('--progress', `${pct}%`);

    const cur = TIMELINE[activeMilestone];
    stage.classList.remove('is-switching');
    void stage.offsetWidth;
    if (animate && !reduced.matches) stage.classList.add('is-switching');
    stage.innerHTML = `
      <div>
        <span class="stage-year">${cur.year} · ${en() ? cur.labelEn : cur.labelZh}</span>
        <h3>${en() ? cur.titleEn : cur.titleZh}</h3>
        <p>${en() ? cur.bodyEn : cur.bodyZh}</p>
      </div>
      <dl class="stage-facts">
        ${cur.facts.map(f => `<div><dt>${en() ? f.kEn : f.kZh}</dt><dd>${en() ? f.vEn : f.vZh}</dd></div>`).join('')}
      </dl>
    `;
  }

  $('#timeline-tabs')?.addEventListener('click', e => {
    const btn = e.target.closest('[data-step]');
    if (!btn) return;
    activeMilestone = Number(btn.dataset.step);
    renderTimeline(true);
  });
  $('#timeline-tabs')?.addEventListener('keydown', e => {
    if (!['ArrowLeft', 'ArrowRight'].includes(e.key)) return;
    e.preventDefault();
    activeMilestone = (activeMilestone + (e.key === 'ArrowRight' ? 1 : -1) + TIMELINE.length) % TIMELINE.length;
    renderTimeline(true);
    $(`#timeline-tabs [data-step="${activeMilestone}"]`)?.focus();
  });

  // ---------- 2. Discipline matrix ----------
  let activeFilter = 'all';
  function renderDisciplines(animate = false) {
    const grid = $('#discipline-grid');
    if (!grid) return;
    const list = DISCIPLINES.filter(d => activeFilter === 'all' || d.group.split(' ').includes(activeFilter));
    grid.innerHTML = list.map((d, idx) => `
      <article class="discipline-card${animate && !reduced.matches ? ' is-entering' : ''}" style="--i:${idx}">
        <div class="d-top">
          <span class="d-badge ${d.badge}">${en() ? d.badgeEn : d.badgeZh}</span>
          <span class="d-code">${d.code}</span>
        </div>
        <h3>${en() ? d.titleEn : d.titleZh}</h3>
        <p>${en() ? d.descEn : d.descZh}</p>
        <ul class="d-tags">
          ${(en() ? d.tagsEn : d.tagsZh).map(tag => `<li>${tag}</li>`).join('')}
        </ul>
      </article>
    `).join('');
  }

  $('#discipline-filters')?.addEventListener('click', e => {
    const btn = e.target.closest('[data-filter]');
    if (!btn) return;
    activeFilter = btn.dataset.filter;
    $$('#discipline-filters [data-filter]').forEach(b => b.setAttribute('aria-pressed', String(b === btn)));
    renderDisciplines(true);
  });

  // ---------- 3. Scroll-triggered reveals & metric count-ups ----------
  function animateCounter(el) {
    const target = Number(el.dataset.countTarget);
    const suffix = el.dataset.countSuffix || '';
    if (!Number.isFinite(target) || reduced.matches) {
      el.textContent = `${target}${suffix}`;
      return;
    }
    const start = performance.now();
    const duration = 900;
    const from = target > 1900 ? target - 40 : 0;
    function step(now) {
      const p = Math.min(1, (now - start) / duration);
      const eased = 1 - Math.pow(1 - p, 3);
      el.textContent = `${Math.round(from + (target - from) * eased)}${suffix}`;
      if (p < 1) requestAnimationFrame(step);
    }
    requestAnimationFrame(step);
  }

  if (!reduced.matches && 'IntersectionObserver' in window) {
    root.classList.add('js-team-ready');
    const seenObserver = new IntersectionObserver(entries => {
      for (const entry of entries) {
        if (!entry.isIntersecting) continue;
        entry.target.classList.add('seen');
        const counter = entry.target.querySelector('[data-count-target]');
        if (counter && !counter.dataset.counted) {
          counter.dataset.counted = '1';
          animateCounter(counter);
        }
        seenObserver.unobserve(entry.target);
      }
    }, {threshold: 0.14, rootMargin: '0px 0px -30px 0px'});
    $$('.reveal-up, .reveal-stagger, .reveal-clip').forEach(el => seenObserver.observe(el));
  }

  // ---------- 4. Subtle pointer tilt on hero campus frame ----------
  const parallax = $('#team-parallax');
  const frame = parallax?.querySelector('.hero-photo-frame');
  if (parallax && frame && !reduced.matches) {
    parallax.addEventListener('pointermove', e => {
      const r = parallax.getBoundingClientRect();
      const nx = ((e.clientX - r.left) / Math.max(1, r.width) - 0.5) * 2;
      const ny = ((e.clientY - r.top) / Math.max(1, r.height) - 0.5) * 2;
      frame.style.setProperty('--rx', `${(-ny * 3.2).toFixed(2)}deg`);
      frame.style.setProperty('--ry', `${(nx * 3.6).toFixed(2)}deg`);
    });
    parallax.addEventListener('pointerleave', () => {
      frame.style.setProperty('--rx', '0deg');
      frame.style.setProperty('--ry', '0deg');
    });
  }

  // Clean up the entry veil node after fade finishes
  $('.team-veil')?.addEventListener('animationend', e => { e.currentTarget.remove(); }, {once: true});

  window.addEventListener('bayes:languagechange', () => {
    window.BayesI18n?.apply(root);
    renderTimeline(false);
    renderDisciplines(false);
  });

  renderTimeline(false);
  renderDisciplines(false);
})();
