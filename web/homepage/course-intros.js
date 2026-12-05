// 课程介绍：课程选择页书架下方的「课程介绍」区读取这里。键与 subjects.js 的 id 对应。
// 只做介绍，不放进入学习平台的链接。新增课程时在 subjects.js 加一本书，再在这里补一条介绍即可。
// 每条：intro 为一段介绍，topics 为核心主题，question 为这门课回答的核心问题。[中文, English]
export const courseIntros = {
  'economics': {
    intro: ['微观经济学研究个人、家庭和企业如何在有限资源下做选择，以及这些选择如何通过市场价格相互影响。课程从消费者偏好与预算出发，延伸到企业的成本与定价、不同市场结构下的竞争，最后讨论市场在什么情况下会失灵、政府又能做什么。',
      'Microeconomics studies how individuals, households and firms choose under scarcity, and how those choices meet through market prices. The course moves from preferences and budgets to costs and pricing, competition across market structures, and finally to market failure and the role of policy.'],
    topics: [['供给与需求', '弹性', '消费者选择', '生产与成本', '市场结构', '市场失灵'], ['Supply & demand', 'Elasticity', 'Consumer choice', 'Production & cost', 'Market structure', 'Market failure']],
    question: ['价格是怎样形成的，资源又是怎样被配置的？', 'How are prices formed, and how are resources allocated?'],
  },
  'finance': {
    intro: ['金融学关注资金在时间和风险之间如何配置。课程从货币的时间价值讲起，学习如何为债券、股票等资产定价，理解风险与收益之间的权衡，再进入投资组合、资本成本与公司融资决策，帮助你看懂金融市场的基本运行逻辑。',
      'Finance is about allocating money across time and risk. Starting from the time value of money, the course prices bonds and shares, weighs risk against return, and then turns to portfolios, the cost of capital and corporate financing decisions.'],
    topics: [['货币时间价值', '资产定价', '风险与收益', '投资组合', '资本成本', '公司融资'], ['Time value of money', 'Asset pricing', 'Risk & return', 'Portfolios', 'Cost of capital', 'Corporate finance']],
    question: ['一笔未来的钱今天值多少？承担风险能换来多少回报？', 'What is future money worth today, and what does risk pay?'],
  },
  'accounting': {
    intro: ['会计学是企业的“通用语言”。课程从会计要素和借贷记账法开始，跟随一笔笔交易完成确认、计量与记录，最终编制资产负债表、利润表和现金流量表，并学习用财务报表分析企业的经营状况与财务风险。',
      'Accounting is the common language of business. Beginning with the accounting equation and double entry, the course follows transactions through recognition, measurement and recording into the balance sheet, income statement and cash-flow statement, then reads those statements for performance and risk.'],
    topics: [['会计要素', '借贷记账', '会计循环', '三大报表', '成本核算', '财务分析'], ['Accounting elements', 'Double entry', 'The accounting cycle', 'Financial statements', 'Costing', 'Financial analysis']],
    question: ['一家企业的经营成果，如何被准确地记录和呈现？', 'How is a business’s performance recorded and reported faithfully?'],
  },
  'international-trade': {
    intro: ['国际贸易研究国家之间为什么会进行贸易、贸易带来了哪些收益，以及这些收益在不同群体之间如何分配。课程覆盖比较优势等经典理论、关税与非关税壁垒等贸易政策，以及国际贸易实务中的术语、结算与全球价值链。',
      'International trade asks why countries trade, what they gain and who gains. The course covers classic theory such as comparative advantage, trade policy from tariffs to non-tariff barriers, and the practice of trade: terms, payments and global value chains.'],
    topics: [['比较优势', '要素禀赋', '贸易政策', '汇率', '贸易术语与结算', '全球价值链'], ['Comparative advantage', 'Factor endowments', 'Trade policy', 'Exchange rates', 'Trade terms & payment', 'Global value chains']],
    question: ['国家之间为什么要贸易，谁从中受益？', 'Why do nations trade, and who benefits?'],
  },
  'management': {
    intro: ['管理学研究组织如何通过计划、组织、领导和控制来实现目标。课程从管理思想的演变讲起，讨论决策方法、组织结构设计、激励与领导、团队沟通以及组织变革，结合真实企业案例理解“管人”和“管事”的方法。',
      'Management studies how organisations reach their goals through planning, organising, leading and controlling. From the history of management thought, the course moves through decision making, organisational design, motivation and leadership, team communication and change, using real company cases.'],
    topics: [['管理职能', '决策', '组织设计', '激励与领导', '团队沟通', '组织变革'], ['Management functions', 'Decision making', 'Organisational design', 'Motivation & leadership', 'Team communication', 'Change']],
    question: ['一群人怎样分工协作，才能把事情做成？', 'How do people divide work and cooperate to get things done?'],
  },
  'marketing': {
    intro: ['市场营销研究企业如何发现并满足顾客需求、创造和传递价值。课程从市场调研与消费者行为分析入手，学习市场细分、目标市场选择与定位，再围绕产品、价格、渠道、促销制定营销策略，并关注品牌建设与数字营销的新变化。',
      'Marketing is about finding and meeting customer needs, and creating and delivering value. The course starts with market research and consumer behaviour, moves to segmentation, targeting and positioning, builds strategy around product, price, place and promotion, and looks at brands and digital marketing.'],
    topics: [['市场调研', '消费者行为', 'STP 战略', '4P 组合', '品牌管理', '数字营销'], ['Market research', 'Consumer behaviour', 'STP', 'The 4Ps', 'Brand management', 'Digital marketing']],
    question: ['顾客为什么选择这个品牌，而不是另一个？', 'Why do customers choose one brand over another?'],
  },
  'econometrics': {
    intro: ['计量经济学把经济理论、统计方法和真实数据结合起来，用来估计经济关系、检验理论假设。课程以线性回归为核心，讲解参数估计与假设检验、模型设定问题，再进入面板数据、工具变量等因果推断方法，并配合软件动手分析数据。',
      'Econometrics brings economic theory, statistics and real data together to estimate relationships and test ideas. Built around linear regression, the course covers estimation and inference and model specification, then panel data and instrumental variables for causal inference, with hands-on analysis in software.'],
    topics: [['线性回归', '假设检验', '异方差与自相关', '面板数据', '工具变量', '因果推断'], ['Linear regression', 'Hypothesis testing', 'Heteroskedasticity', 'Panel data', 'Instrumental variables', 'Causal inference']],
    question: ['数据里的关联，什么时候才能说明因果？', 'When does a correlation in the data show cause and effect?'],
  },
  'economic-data-mining': {
    intro: ['经济数据挖掘学习从大量经济与商业数据中发现规律、做出预测。课程覆盖数据获取与清洗、可视化探索，以及分类、聚类、关联规则等常用机器学习方法，强调把模型结果放回经济情境中解释，回答“数据说明了什么”。',
      'Economic data mining finds patterns in large economic and business datasets and makes predictions from them. The course covers collecting and cleaning data, visual exploration, and common machine-learning methods such as classification, clustering and association rules, always interpreting results in their economic context.'],
    topics: [['数据清洗', '可视化', '分类与预测', '聚类分析', '关联规则', '模型评估'], ['Data cleaning', 'Visualisation', 'Classification', 'Clustering', 'Association rules', 'Model evaluation']],
    question: ['海量经济数据背后，藏着哪些可以解释的规律？', 'What explainable patterns lie inside large economic datasets?'],
  },
};
