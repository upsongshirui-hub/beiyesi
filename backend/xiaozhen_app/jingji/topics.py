"""专题实验教学包。每个包固定一份期初资料，试算、封存、重进共用同一口径。"""

from math import sqrt, tanh, atanh
from statistics import fmean, pstdev
from fastapi import HTTPException

from . import analysis_recipe, market


def number(key, label, lo, hi, value, step=1):
    return dict(key=key, label=label, min=lo, max=hi, value=value, step=step)


def pick(key, label, labels, selected=0):
    return dict(number(key, label, 0, len(labels) - 1, selected), options=labels)


def case(question, lesson, fields, headings, rows, **extra):
    return dict(question=question, lesson=lesson, fields=fields, headings=headings, rows=rows, **extra)


def answer(estimate, headings, rows, finding, passed, **extra):
    return dict(
        estimate=estimate, headings=headings, rows=rows, finding=finding, passed=bool(passed), **extra
    )


def require(ok, message):
    if not ok:
        raise HTTPException(422, message)


PRODUCTS = [('拿铁', 22, 9, 380, 1.2), ('美式', 16, 5, 420, 1.9), ('单品', 28, 11, 200, 0.75)]
CHANNELS = ['会员券', '集市传单', '学苑联名']
LOANS = ['自有留存', '银行贷款', '供应商赊账']
METRICS = ['售价', '销量', '豆价', '净利润', '经营现金流', '授信', '销售额']


# 每项只检验可从封存数据复算的指标，书面理由留给本人复盘，不做关键词打分。
GOALS = {
    'S2-A': '选出实测弧弹性最大的饮品，三款弹性估计的平均绝对误差不超过 0.5。',
    'S2-B': '两周无投放销量估计与含节庆效应的基线相差不超过 10%（最低容差 1 杯）。',
    'S2-C': '在相同的悲观客流假设下，选出前四期最大资金缺口最小的方案。',
    'S2-D': '本期凭证的借方与贷方均匹配。金额为零时按同类业务判断。',
    'S3-A': '经营现金流准确到分，覆盖倍数准确到小数点后两位，批复与未取整的倍数分档一致。',
    'S3-B': '判断第二期不良风险代理指标相对中性政策的变化方向。',
    'S3-D': '选择真实、未质押且两端相符的凭证，压力回款足以覆盖放款。',
    'S4-A': '用表中每轮平均需求作 D，手算经济订货量与模型值相差不超过 1 公斤。',
    'S4-B': '路线与保险组合的预期净收益为正，未投保的最大货损不超过 300 小镇币。按发货时汇率评估，不按随机结果评分。',
    'S5-A': '采取至少一项干预，两期财政净收合计非负，第二期销量不低于同样游客冲击下的不干预情形。',
    'S5-B': '第二期销量差预测与模型结果相差不超过 100 杯。',
    'D-01': '手动分群三类都有样本，营收预测与同一组周数据的所选模型预测相差不超过 20%（最低容差 1 小镇币）。这不是未来实绩评分。',
    'D-02': '所选抽佣率与模型收入峰值相差不超过 3 个百分点。',
    'D-04': '正确判断两组相关方向。|r| 小于 0.1 或任一指标无变异时选“不明显或无法判断”。',
}


def weekly(c):
    return [
        [x['week'], x['price'], x['sold'], x['beans'], x['profit'], x['flow'], x['credit'], x['sales']]
        for x in c['weeks']
    ]


def platform(rate, users=100, stores=3):
    join = max(0.05, 1 - (rate / 32) ** 2)
    frequency = (1 - rate / 65) * (stores / 3) ** 0.6
    unit = 18 + 2 * rate / 15
    volume = users * frequency * join
    return [
        rate,
        round(100 * join, 1),
        round(100 * frequency, 1),
        round(volume * unit * rate / 100, 2),
        round(volume / stores, 1),
    ]


def policy_paths(c, sub, tax, rate):
    w = c['weeks'][-1]
    paths = []
    for t in (1, 2):
        # 两条路径用同一个客流冲击、同一成本。第二期才体现利率对备货的影响。
        units = round(w['sold'] * 1.2 * (1 + sub * 0.015 - tax * 0.004 - (t - 1) * rate * 0.02))
        unit = w['price'] * (1 + tax * 0.004)
        gross = units * unit
        subsidy, taxes = gross * sub / 100, gross * tax / 100
        profit = w['profit'] + (units - w['sold']) * (w['price'] - 6) + (unit - w['price']) * units - taxes
        flow = w['flow'] + profit - w['profit']
        paths.append(
            [
                t,
                units,
                round(unit * (1 - sub / 100), 2),
                round(subsidy, 2),
                round(taxes, 2),
                round(taxes - subsidy, 2),
                round(profit, 2),
                market.credit_for(round(100 * flow), 170000) // 100,
            ]
        )
    return paths


def prepare(code, c):
    weeks, last = c['weeks'], c['weeks'][-1]
    overview = ['轮次', *METRICS]
    if code == 'S2-A':
        fields = [pick('elastic', '预计最敏感的饮品', [p[0] for p in PRODUCTS])]
        rows = []
        for i, (name, price, cost, base, _) in enumerate(PRODUCTS):
            fields += [
                number(f'p{i}', name + ' · 调价 %', -15, 15, [5, -10, 10][i], 5),
                number(f'e{i}', name + ' · 预估弹性绝对值', 0, 4, 1, 0.05),
            ]
            rows.append([name, price, cost, *[round(x['sold'] * base / 1000) for x in weeks[-4:]]])
        return case(
            '给三款饮品调价，哪一款顾客反应最强？',
            '历史销量按门店周销量拆分。弧弹性用两期均值作分母；不调价时无法识别。',
            fields,
            ['产品', '原价', '成本', *[f"第{x['week']}轮" for x in weeks[-4:]]],
            rows,
        )
    if code == 'S2-B':
        return case(
            '200 小镇币投到哪里，才会带来额外订单？',
            '同期有 5% 的节庆自然增长。每杯贡献 8，广告增量与自然增长分开核算。',
            [
                number(k, n, 0, 200, v)
                for k, n, v in zip(['voucher', 'leaflet', 'school'], CHANNELS, [80, 70, 50])
            ]
            + [number('baseline', '两周无投放预计销量', 0, 10000, c.get('menu_sales', last['sold']) * 2)],
            overview,
            weekly(c),
        )
    if code == 'S2-C':
        return case(
            '扩建需要 8,000 小镇币，产能提高 30%。哪种资金来源更稳？',
            '银行年息 8%，按周等本分 12 期；赊账第 4 期付清并加价 4%。留存按年 3% 计机会成本。',
            [pick('method', '融资方式', LOANS, 1), number('drop', '悲观客流下降 %', 0, 40, 15),
             pick('timing','投资决定',['维持现状','立即扩建','第 5 周再投'],1),
             number('extra_demand','新增需求 · 每周杯数',0,300,100), number('discount','年折现率 %',0,30,8)],
            overview,
            weekly(c),
        )
    if code == 'S2-D':
        accounts = ['库存商品', '营业收入', '管理费用', '短期借款', '主营业务成本', '银行存款', '财务费用', '应付利息', '应付账款']
        docs = c['docs']
        fields = []
        for i, (name, amount, _, _) in enumerate(docs):
            fields.extend(
                [pick(f'd{i}', name + ' · 借方', accounts), pick(f'c{i}', name + ' · 贷方', accounts, 5)]
            )
        return case(
            '根据结算单归类借贷科目，核对三表摘要。',
            '凭证选取本期部分业务供制证练习，报表摘要按所示期间的完整收付核算。存豆按加权成本结转，鲜料当期耗用或报废。',
            fields,
            ['摘要', '金额'],
            [[n, a] for n, a, _, _ in docs],
        )
    if code == 'S3-A':
        return case(
            '请核算独立客户的偿债能力，写明复核意见。',
            '覆盖倍数 =（销售回款 − 采购 − 实付租薪）÷ 到期款。分界为 1.10、1.00、0.80。',
            [
                number('flow', '经营现金流', -50000, 50000, 0, 0.01),
                number('ratio', '手算覆盖倍数', -50, 50, 1, 0.01),
                pick(
                    'decision', '批复', ['批准 5,000', '减额 3,000', '附条件 1,800', '拒绝新增 · 保留 1,000']
                ),
                number('windfall', '假设本期回款含一次性收入 %', 0, 30, 0),
                number('fall', '后续客流下降 %', 0, 40, 15),
                number('inflation', '原料涨价 %', 0, 30, 0),
                number('delayed', '回款延迟至下期 %', 0, 60, 0),
            ],
            ['原始单据', '金额'],
            [
                [n, last[key]]
                for n, key in [
                    ('销售回款', 'sales'),
                    ('采购付款', 'cost'),
                    ('实付租薪', 'fixed'),
                    ('到期款', 'due'),
                    ('期末现金', 'cash'),
                ]
            ],
        )
    if code == 'S3-B':
        return case(
            '在外部利率情景下选择准备策略，观察风险如何滞后。',
            '用订单与贷款作教学代理。模型系数：加息 1 个百分点，放款意愿下降 8%，产出变化随放款传导，不良风险第二期才显现。加息每 0.5 个百分点或准备每收紧一档，风险代理各上升 1 个百分点，反向则下降，限制在 0–100%。',
            [
                number('rate', '外部利率情景 · 百分点', -0.5, 0.5, 0.5, 0.5),
                pick('stance', '准备策略', ['偏松', '中性', '偏紧'], 1),
                pick('risk', '第二期风险相对中性政策', ['下降', '不变', '上升'], 1),
            ],
            overview,
            weekly(c),
        )
    if code == 'S3-D':
        return case(
            '核对应收凭证，给出质押折扣率。',
            '同笔应收不能重复融资。对照本金、外币敞口及交货延迟，估算银行资金缺口。',
            [
                pick('doc', '选一张质押凭证', ['采购单 A', '采购单 A-副本', '采购单 B']),
                number('discount', '放款比例 %', 10, 100, 75),
                number('fx', '汇率变化 %', -15, 15, -5),
                number('delay', '延误轮数', 0, 4, 1),
            ],
            ['编号', '应收', '门店应付', '已质押'],
            [
                ['A', c['claim'], c['claim'], '否'],
                ['A-副本', c['claim'], c['claim'], '是'],
                ['B', 4300, 4200, '否'],
            ],
        )
    if code == 'S4-A':
        return case(
            '确定经济订货量、交货方式与下一轮报价。',
            'EOQ = √(2DS/H)，S=60，H=2，交期两轮。安全库存 = z × 需求标准差 × √2。现货成本 40，期货折让 15%。',
            [
                number('eoq', '手算 EOQ · 公斤', 0, 500, 50, 0.1),
                number('expected', '预估三店本期总需求 · 公斤', 0, 200, round(weeks[-1]['orders'])),
                number('qty', '本次订货 · 公斤', 0, 100, 50),
                pick('service', '服务水平', ['95%', '99%']),
                pick('delivery', '交货方式', ['现货', '期货 · 两轮后到港']),
                number('quote', '挂牌报价', 35, 65, 50),
            ],
            ['轮次', '三店订量估计 kg', '豆价'],
            [[w['week'], w['orders'], w['beans']] for w in weeks],
            stock=c['stock'],
        )
    if code == 'S4-B':
        return case(
            '承运咖啡豆，怎样处理汇率、路线与账期？',
            '每 50 kg 运价 900，近路成本 320、远路 400，货损 600，均按重量折算。外币报价折让 2%。保险费 = 风险概率 × 货损 × 1.2。现付折让 3%，账期按年 8% 折现。',
            [
                pick('currency', '计价币种', ['本币', '外币']),
                pick('route', '路线', ['近路 · 25% 风险', '远路 · 8% 风险']),
                pick('insured', '货运保险', ['不投保', '投保'], 1),
                pick('term', '收款时间', ['现付', '30 天账期']),
                pick('trade','交付约定',['到仓交付 · 承运全程担险','装运交接 · 客户担险，运价减 15%']),
                pick('hedge','外币账期锁汇',['不锁汇','锁定发货汇率 · 成本 1%']),
            ],
            ['最近四期', '外币汇率'],
            [[i + 1, x] for i, x in enumerate(c['fx'][:4])],
        )
    if code == 'S5-A':
        return case(
            '游客增加 20%，如何配置税收和补贴？',
            '税率部分转嫁到售价；补贴直接降低顾客实付价，政府补足差价。单一商品涨价不等于通胀。',
            [
                number('sub', '消费补贴 %', 0, 8, 4),
                number('tax', '营业税率 %', 0, 10, 2),
                number('rate', '利率指导 · 百分点', -1, 1, 0, 0.5),
            ],
            overview,
            weekly(c),
        )
    if code == 'S5-B':
        return case(
            '比较同源的干预组与不干预组。谁受益，谁支付？',
            f"两组起点均为 {last['sold']} 杯，游客增加 20%。第二期补贴每点推动销量 1.5%，税率每点压低 0.4%，加息每点压低 2%。以 A 组减去无干预的 B 组。",
            [
                pick('view', '分析立场', ['消费者', '店长', '财政部门', '银行']),
                number('forecast', '预计第二期销量差', -10000, 10000, 100),
            ],
            ['A 组补贴 %', 'A 组税率 %', '利率调整'],
            [c['policy']],
        )
    if code == 'D-01':
        return case(
            '从匿名购买样本中划分三类顾客，预测下一期销售额。',
            '240 人是按历史售价和合成频次生成的教学样本，不等于真实客流。R 为距今周数，越小越近期；F 为购买次数；M 为消费总额（小镇币）。'
            '原始样本只读。导入副本中，1 号重复，2 号金额丢失，3 号被错录为 −1。清洗不改变门店周账。'
            + ('' if c.get('basic') else 'KMeans 只处理标准化 R、F、M，聚类编号不表示价值高低。'),
            [
                number('frequency', '高频最低次数', 2, 8, 5),
                number('value', '高价值最低金额', 40, 170, 90),
                number('forecast', '下一轮营收预测', 0, 200000, last['sales']),
                number('window','训练与留出总周数',3,len(weeks),len(weeks)),
                number('k', '聚类数 K', 2, 5, 3),
                number('alpha', '平滑系数 α', 0.1, 1, 0.4, 0.1),
                pick('model', '预测方法', ['上周持平','线性趋势','指数平滑','隔周季节'], 0 if c.get('basic') else 1),
                pick('clean', '清洗策略', ['金额中位数填补','删除缺失及异常行']),
                pick('factor', '最看重的特征', ['价格', '销量', '客群结构']),
            ] + ([pick('basket', '商品搭配', ['可颂 → 拿铁','可颂 → 美式','拿铁 → 可颂']),
                  pick('design', '对照分组', ['平日与节庆各自随机分组','仅节庆发券，对照用平日']),
                  number('coupon','每单优惠 · 小镇币',1,5,3)] if c.get('campaign') else []),
            ['样本号', '最近距今 R', '次数 F', '金额 M', '券单数'],
            c['customers'],
            revenue=[[x['week'], x['sales']] for x in weeks],
        )
    if code == 'D-02':
        return case(
            '平台抽佣后，消费者、门店与平台怎么分？',
            '下表以 100 人为基准。20 小镇币订单，15% 抽佣为 3，门店得 17。调整佣金后平台价同步变动。试着找收入峰值，再分析退出策略。',
            [
                number('rate', '佣金率 %', 5, 30, 15),
                number('users', '注册消费者', 10, 100, 70),
                pick('strategy', '涨佣至 25% 时', ['接受', '集体退出', '单独退出']),
                pick('others', '预计其他门店', ['留下', '退出']),
            ],
            ['佣金 %', '门店意愿 %', '使用频率 %', '平台收入', '每店单量'],
            [platform(i) for i in range(5, 31)],
        )
    return case(
        '选择三个不同指标，检验两条相关性假设。',
        '以第一个指标分别对照另外两个。小样本可能无法计算区间；相关不能替代因果。请在依据中给出假设、控制变量和政策建议。',
        [pick(f'm{i}', f'指标 {i+1}', METRICS, v) for i, v in enumerate([0, 1, 3] if c.get('dashboard') else [2, 3, 1])]
        + [
            pick(f'sign{i}', f'指标 1 与指标 {i+1} 的关系', ['负相关', '不明显或无法判断', '正相关'], 1)
            for i in (1, 2)
        ]
        + ([number('window', '检验周数', 3, len(weeks), len(weeks)),
            pick('method', '检验方法', ['Pearson 线性相关', 'Spearman 秩相关'])] if c.get('comparison') else [])
        + [number('forecast', '预计下两期总销售额', 0, 500000, last['sales'] * 2)],
        overview,
        weekly(c),
    )


def sheet(title, headings, rows, note):
    return dict(title=title,headings=headings,rows=rows,note=note)


def inventory(stock, q, demand, spot, incoming=0):
    rows=[]
    for i in range(3):
        arrival = q if i == (0 if spot else 2) else incoming if i == 1 else 0
        balance=stock+arrival-demand
        rows.append([f'T+{i}',stock,arrival,demand,max(0,-balance),max(0,balance)])
        stock=max(0,balance)
    return rows


def stress_test(w, d):
    """逐项施加压力，每行只改变一个因素；不改写原件，也不按假设重新给历史批复打分。"""
    sales, cost = w['sales'], w['cost']
    rows = []

    def compare(label, received, purchase):
        flow = round(received - purchase - w['fixed'], 2)
        rows.append([label, round(received, 2), round(purchase, 2), flow,
                     round(flow / w['due'], 3), round(max(0, w['due'] - flow), 2)])

    compare('原始单据', sales, cost)
    sales *= 1 - d['windfall'] / 100
    compare('剔除一次性收入', sales, cost)
    sales *= 1 - d['fall'] / 100
    compare('叠加客流下降', sales, cost)
    cost *= 1 + d['inflation'] / 100
    compare('叠加原料涨价', sales, cost)
    delayed = sales * d['delayed'] / 100
    compare('再延迟回款', sales - delayed, cost)
    return sheet('压力测试 · 逐项叠加', ['情形','当期回款','采购付款','净流入','覆盖倍数','经营流入缺口'], rows,
                 f'采购量和租薪不变，多项压力按顺序叠加。延迟的 {delayed:.2f} 是应收而非坏账。缺口不抵期初现金。批复仍按原件核验，请在意见中说明何时需补材料或收紧条件。')


def rate_channel(rate):
    """独立的利率传导演示，不把就业渠道再加进已计过利率冲击的门店销量。"""
    rows = []
    # 与零调整比较，借款 10000，新增利息每增加 1，下一期缩减 3 的设备预算。
    change = rate * 100
    for t in range(1, 5):
        investment = -3 * change if t >= 2 else 0
        hours = investment / 30 if t >= 3 else 0
        spending = hours * 20 * .8 if t >= 4 else 0
        rows.append([t, change, investment, hours, round(spending, 2)])
    return sheet('利率传导 · 各期相对不干预的变化', ['期次','融资成本 Δ','投资 Δ','就业工时 Δ','居民消费 Δ'], rows,
                 f'仅隔离利率渠道，调整 {rate:+g} 个百分点，其他条件不变。教学假设：借款 10,000；每多付 1 利息，下期少投 3；每 30 投资再下一期带动 1 工时；时薪 20，下一期消费 80%。不与两期门店备货效应累加。')


def effects(c, a, b, tax_rate):
    rows=[]
    price=c['weeks'][-1]['price']
    for intervention, control in zip(a,b):
        _,cups,unit,sub,tax,fiscal,profit,_=intervention
        gross = price*cups
        shifted = gross * tax_rate * .004
        surplus = (price-unit)*(cups+control[1])/2
        rows.append([intervention[0],cups-control[1],round(shifted,2),round(tax-shifted,2),
                     round(profit-control[6],2),fiscal,round((cups-control[1])*price/sub,2) if sub else '—',round(surplus,2)])
    return sheet('同基线 · A 减 B',['期次','新增杯数','顾客税负','企业税负','利润差','财政净收','每元补贴新增消费','消费者剩余变化估计'],rows,
                 '按提价计算税负转嫁，其余税由企业承担。新增消费按原价计；剩余变化以两组平均销量乘实付降幅作局部线性近似，供给变化时不能视为完整福利。利率经备货约束在第二期传导。')


def evaluate(code, c, d):
    weeks, w = c['weeks'], c['weeks'][-1]
    if code == 'S2-A':
        rows, errors = [], []
        for i, (name, price, cost, base, elasticity) in enumerate(PRODUCTS):
            change = d[f'p{i}'] / 100
            require(change, '每款饮品都要改变一次价格，才能计算弧弹性。')
            start = max(1, round(w['sold'] * base / 1000))
            volumes = [round(start * (1 + change) ** (-elasticity * t)) for t in (0.65, 1)]
            arc = abs((volumes[1] - start) / (volumes[1] + start) * (2 + change) / change)
            errors.append(abs(arc - d[f'e{i}']))
            rows.append(
                [name, round(price * (1 + change), 2), start, *volumes, round(arc, 2), round(errors[-1], 2)]
            )
        estimate = [
            round(max(1, w['sold'] * v[3] / 1000) * (1 + d[f'p{i}'] / 100) ** (-d[f'e{i}']))
            for i, v in enumerate(PRODUCTS)
        ]
        return answer(
            f'按你的弹性估计，第二周分别卖出 {estimate} 杯。',
            ['产品', '新价', '原销量', '第一周', '第二周', '弧弹性', '估计误差'],
            rows,
            f'三款平均绝对误差 {fmean(errors):.3f}。比较相对变化率，而不是单看销量的绝对差。',
            rows[d['elastic']][5] == max(row[5] for row in rows) and fmean(errors) <= 0.5,
        )
    if code == 'S2-B':
        allocations = [d[k] for k in ('voucher', 'leaflet', 'school')]
        require(0 < sum(allocations) <= 200, '三渠道预算合计必须在 1 至 200 之间。')
        response = [(0.45,160), (0.6,50), (0.37,300)]

        def lift(amount, channel):
            v, k = response[channel]
            return round(amount*v/(1+amount/k))

        increment = [lift(a,i) for i,a in enumerate(allocations)]
        natural = round(2 * c.get('menu_sales', w['sold']) * 1.05)
        actual = natural + sum(increment)
        rows = [
            [name, a, b, round(100 * (b * 8 - a) / a, 1) if a else '未投放']
            for name, a, b in zip(CHANNELS, allocations, increment)
        ]
        return answer(
            f'已用 {sum(allocations)}，增量估计 {int(sum(increment)*.8)}–{round(sum(increment)*1.2)} 杯。',
            ['渠道', '投入', '模拟增量', 'ROI %'],
            rows,
            f"两期共 {actual} 杯，你的基线推得增量 {actual-d['baseline']} 杯；扣除自然增长后可归因 {sum(increment)} 杯。",
            abs(d['baseline'] - natural) <= max(1, natural * 0.1),
            evidence=sheet('渠道对照 · 增量贡献与边际回报', ['渠道','投入','新增杯数','净增贡献','再投 10 的净变化'],
                [[name, a, cups, cups*8-a, 8*(lift(a+10,i)-cups)-10]
                 for i,(name,a,cups) in enumerate(zip(CHANNELS, allocations, increment))],
                '只增加该渠道 10 小镇币的独立对照，不会自动加预算。总额上限 200，若已用完，先从别处调出。'),
        )
    if code == 'S2-C':
        # 投资是增量现金流，融资是付款能力，两者不能重复扣设备价款或把计划写入总账。
        projects = [['维持现状',0,0,'—']]
        discount = d['discount']/5200
        for label,delay in [('立即扩建',0),('延期四周',4)]:
            additions = []
            for drop in (0, d['drop']):
                extra = min(300, max(0, round((1000+d['extra_demand'])*(1-drop/100))-1000))
                gain = extra*(w['price']-5-w['beans']*.02)-100
                additions.append(round(sum(gain/(1+discount)**i for i in range(delay+1,13))
                                       -8000/(1+discount)**delay,2))
            period = delay+8000/gain if gain>0 else 13
            projects.append([label,*additions,round(period,1) if period<=12 else '12 周内未回本'])
        rows = []
        for i, name in enumerate(LOANS):
            cash = w['cash'] + c.get('campaign_gain', 0) - (8000 if i == 0 else 0)
            low, cost = cash, 0
            for t in range(1, 13):
                charge = [8000 * 0.03 / 52, 8000 * (13 - t) / 12 * 0.08 / 52, 320 if t == 4 else 0][i]
                cost += charge
                principal = [0, 8000 / 12, 8000 if t == 4 else 0][i]
                recurring = w['flow'] - c.get('deferred_last', 0) - w['due'] + c.get('one_time_due', 0)
                carry = c.get('next_extra_due', 0) if t == 1 else 0
                cash += recurring - carry - w['sales'] * d['drop'] / 100 - principal - (charge if i else 0)
                if t <= 4:
                    low = min(low, cash)
            rows.append([name, round(cost, 2), round(max(0, -low), 2), round(cash, 2)])
        return answer(
            f"所选方案前四期最大缺口 {rows[d['method']][2]}，不实际放款。",
            ['方案', '资金成本', '前四期缺口', '12 期末现金'],
            rows,
            f"所选{LOANS[d['method']]}的最大缺口为 {rows[d['method']][2]}，三种方案最低为 {min(r[2] for r in rows)}。悲观情形不额外计入扩产收益。",
            rows[d['method']][2] == min(r[2] for r in rows),
            evidence=sheet('投资对照 · ' + projects[d['timing']][0], ['方案','基准 NPV','悲观 NPV','悲观回收期（周）'],projects,
                           '12 周期末无残值。原产能与基准需求均为千杯，新增产能 300 杯，悲观时下调总需求。增量贡献按末周售价与豆价扣原料，再减每周维护费 100；年折现率除以 52。上方融资缺口独立按立即扩建比较。'),
        )
    if code == 'S2-D':
        errors = [
            name for i, (name, _, dr, cr) in enumerate(c['docs']) if (d[f'd{i}'], d[f'c{i}']) != (dr, cr)
        ]
        total = round(sum(x[1] for x in c['docs']), 2)
        profit = round(sum(x['profit'] for x in weeks), 2)
        cash = round(sum(x['flow'] for x in weeks), 2)
        return answer(
            f'借、贷各 {total}；平衡不代表科目正确。',
            ['报表', '科目', '金额'],
            [
                ['利润表', '本期净利润', profit],
                ['现金流量表', '经营净流入', cash],
                ['资产负债表', '期末现金', w['cash']],
                ['资产负债表', '存豆账面值', w['book']],
                ['资产负债表', '欠付款项', w['arrears']],
                ['权益变动', '留存收益增加', profit],
            ],
            '待复核：' + '、'.join(errors) if errors else '借贷方向与凭证一致。分清存货占款与当期费用。',
            not errors,
            evidence=sheet('利润与现金逐周勾稽', ['周','期初现金','净利润','经营净流入','实贷到账','垫款净增','偿付到期','期末现金'],
                           c['bridge'], '期末现金 = 期初现金 + 经营净流入 + 实贷到账 + 垫款净增 − 偿付到期。利润列仅作比较，包含未付费用、耗用与应计利息；到期款包括实际支付的上期应付豆款。') if c.get('bridge') else None,
        )
    if code == 'S3-A':
        ratio = w['flow'] / w['due']
        limits = [5000, 3000, 1800, 1000]
        credit = limits[d['decision']]
        standard = market.credit_for(round(w['flow'] * 100), round(w['due'] * 100)) // 100
        available = market.affordable(
            dict(cash=round(w['cash'] * 100), credit=credit * 100, price=w['quote_cents'], stock=w['stock']),
            1500,
        )
        return answer(
            f'申请档位支持最多 {available} 杯。',
            ['授信回执', '核验结果'],
            [
                ['经营现金流', w['flow']],
                ['覆盖倍数', round(ratio, 4)],
                ['规则额度', standard],
                ['所批额度', credit],
                ['备货上限', available],
                ['客流下降 15% 后现金流', round(w['flow'] - 0.15 * w['sales'], 2)],
            ],
            '减额不一定代表违约；当期覆盖水平决定下一期可承担的风险。',
            round(d['flow'] * 100) == round(w['flow'] * 100)
            and abs(d['ratio'] - ratio) <= 0.00501
            and credit == standard,
            evidence=stress_test(w, d),
        )
    if code == 'S3-B':

        def path(t, rate, stance):
            lending = 1 - 0.08 * rate - 0.05 * (stance - 1)
            volume = 1 + (lending - 1) * 0.65 * t / 2
            return [
                t,
                8 + rate,
                round(w['credit'] * lending),
                round(w['sold'] * volume),
                round(100 * (volume - 1) * 0.4, 2),
                round(min(100, max(0, c['npl'] + (rate * 2 + stance - 1) * (t - 1))), 2),
            ]

        direction = '收缩' if path(2, d['rate'], d['stance'])[2] < w['credit'] else '趋稳或扩张'
        risk = path(2, d['rate'], d['stance'])[-1] - path(2, 0, 1)[-1]
        sign = 2 if risk > 0 else 0 if risk < 0 else 1
        return answer(
            '信贷投放方向：' + direction,
            ['期次', '利率 %', '额度', '交易量', '价格变化 %', '不良代理 %'],
            [path(i, d['rate'], d['stance']) for i in [1, 2, 3]] + [['中性对照', *path(2, 0, 1)[1:]]],
            f'第二期风险比中性对照变化 {risk:+.2f} 个百分点。不良率是滞后指标，不能只看第一期。',
            d['risk'] == sign,
        )
    if code == 'S3-D':
        loan = round(c['claim'] * d['discount'] / 100, 2) if d['doc'] == 0 else 0
        recovery = round(c['claim'] * (1 + d['fx'] / 100) * (1 - d['delay'] * 0.06), 2)
        return answer(
            f'名义融资上限 {c["claim"]*d["discount"]/100:.2f}，以核验结果为准。',
            ['核验项目', '金额'],
            [['出账', loan], ['压力情形回款', recovery], ['银行风险敞口', round(max(0, loan - recovery), 2)]],
            '凭证重复或两端金额不符，拒绝放款。' if not loan else '运输延误与外币贬值会同时侵蚀回款。',
            0 < loan <= recovery,
        )
    if code == 'S4-A':
        history = [x['orders'] for x in weeks]
        q = d['qty']
        eoq = sqrt(60 * fmean(history))
        safety = round([1.645, 2.326][d['service']] * pstdev(history) * sqrt(2), 2)
        spot = not d['delivery']
        available = c['stock'] + (q if spot else 0)
        demand = max(0, round(history[-1] - (d['quote'] - c.get('last_quote', 50))))
        sold = min(available, demand)
        stock = available - sold
        costs = q * (40 if spot else 34) + 60 * (q > 0) + stock * 2 + 4 * (demand - sold)
        return answer(
            f"到货后可售 {available} kg，期货在途 {0 if spot else q} kg。"
            + (' 报价大幅偏离基准。' if abs(d['quote'] - c.get('last_quote', 50)) >= 10 else ''),
            ['EOQ', '安全库存', '需求', '交付', '结存', '净现金流'],
            [[round(eoq, 2), safety, demand, sold, stock, sold * d['quote'] - costs]],
            '期货降低单价但推迟到货。下轮贸易演练沿用本次订货量。',
            abs(d['eoq'] - eoq) <= 1,
            stock=stock,
            evidence=sheet('两期交付时间轴 · kg',['时间','期初','到货','预计需求','欠交','期末'],
                inventory(c['stock'],q,demand,spot,c.get('incoming',0)),
                f"预估 {d['expected']} kg，报价对应的需求为 {demand} kg，估计偏差 {d['expected']-demand:+} kg。"
                f'两期提前量下，再订货点 = 两期平均需求 + 安全库存 = {2*fmean(history)+safety:.2f} kg。后两期固定本轮需求、不追加新单，仅演示交期风险。'),
        )
    if code == 'S4-B':
        scale = c['quantity'] / 50
        risk = [0.25, 0.08][d['route']]
        buyer = bool(d['trade'])
        loss = round(600 * scale, 2) if c['event'] < risk else 0
        premium = round(600 * scale * risk * 1.2, 2) if d['insured'] and not buyer else 0
        gross = 900 * scale * (0.98 if d['currency'] else 1) * (.85 if buyer else 1)
        discount = 1 / (1 + 0.08 * 30 / 365) if d['term'] else 0.97
        fx_risk = d['currency'] and d['term']
        free = gross * discount * (c['fx'][4] / c['fx'][3] if fx_risk else 1)
        locked = gross * discount * (.99 if fx_risk else 1)
        pv = locked if d['hedge'] else free
        cost = premium + [320, 400][d['route']] * scale
        exposure = 0 if d['insured'] or buyer else round(600 * scale, 2)
        expected = (locked if d['hedge'] else gross*discount) - cost - exposure*risk
        net = pv - cost - (loss if exposure else 0)
        return answer(
            f'承运 {c["quantity"]} kg，保费 {premium}，本次货损概率 {risk*100:.0f}%。',
            ['到期汇率', '到货轮数', '货损', '赔付', '收款现值', '净收益'],
            [
                [
                    c['fx'][4],
                    1 + d['route'] + int(bool(loss)),
                    loss,
                    loss * d['insured'] if not buyer else 0,
                    round(pv, 2),
                    round(net, 2),
                ]
            ],
            f'发货时预期净收益 {expected:.2f}，未保货损上限 {exposure:.2f}。只有外币账期收款承担汇率变动。',
            expected > 0 and exposure <= 300,
            evidence=sheet('合同与汇率敞口',['不锁汇现值','锁汇现值','买方担损','卖方自担'],
                [[round(free,2), round(locked,2),loss if buyer else 0, loss if exposure else 0]],
                ('装运时转移风险，买方自行投保，卖方保险选项不计费。' if buyer else '到仓才转移风险，卖方承担途中损失。')+
                ('外币远期按发货价锁定并扣 1%。' if fx_risk else '现付或本币没有外币账期敞口，不计锁汇费用。')),
        )
    if code == 'S5-A':
        rows = policy_paths(c, d['sub'], d['tax'], d['rate'])
        balance = round(sum(row[5] for row in rows), 2)
        base = policy_paths(c, 0, 0, 0)[1][1]
        return answer(
            f'预计首期财政净收入 {rows[0][5]}。',
            ['期次', '杯数', '顾客实付', '补贴', '税收', '财政净收', '利润', '额度'],
            rows,
            f'合计财政净收 {balance}，不干预时第二期销量 {base} 杯。政府补足价差，不重复计入营业收入。',
            any(d.values()) and balance >= 0 and rows[1][1] >= base,
            transmission=rate_channel(d['rate']),
            evidence=effects(c,rows,policy_paths(c,0,0,0),d['tax']),
        )
    if code == 'S5-B':
        a, b = policy_paths(c, *c['policy']), policy_paths(c, 0, 0, 0)
        gap = a[1][1] - b[1][1]
        metric, col = [('顾客实付单价', 2), ('门店利润', 6), ('财政净收', 5), ('银行额度', 7)][d['view']]
        delta = a[1][col] - b[1][col]
        return answer(
            '对照组不干预，两组客流冲击相同。',
            ['路径', '期次', '销量', '实付单价', '门店利润', '授信', '财政净收'],
            [
                [label, r[0], r[1], r[2], r[6], r[7], r[5]]
                for label, rows in [('A', a), ('B', b)]
                for r in rows
            ],
            f"第二期销量差 {gap} 杯，你的估计偏差 {abs(gap-d['forecast'])} 杯。所选立场：{metric}变化 {delta:+.2f}。",
            abs(gap - d['forecast']) <= 100,
            transmission=rate_channel(c['policy'][2]),
            evidence=effects(c, a, b, c['policy'][1]),
        )
    if code == 'D-01':
        result = analysis_recipe.run(c['customers'], [r['sales'] for r in weeks[-d['window']:]],
                                     **{key:d[key] for key in ('k','alpha','model','clean','frequency','value','basket','design','coupon') if key in d})
        prediction, rows = result['prediction'], result['rows']
        campaign = result['campaign']
        promo = ''
        if c.get('campaign'):
            effect = ('节庆与发券重叠，不能识别增量' if campaign['net'] is None
                      else f"随机分组下预计净增贡献 {campaign['net']} 小镇币")
            promo = f"{campaign['goods']} 提升度 {campaign['lift']}；{effect}。"
        error = abs(prediction - d['forecast'])
        factor = [f"最后售价 {w['price']}，调价同时影响销量", "售罄不等于需求见顶",
                  f"高频高价值组 {rows[0][1]} 人，合成客群不能直接外推"][d['factor']]
        return answer(
            f"{result['selected']}预计 {prediction}，留出 MAE {result['metrics'][d['model']][1]}。",
            ['手动分组', '人数', *[f'聚类 {i+1}' for i in range(d['k'])]], rows,
            f"学生预测与{result['selected']}相差 {error:.2f}。{factor}。{promo}"
            + ('观察哪类顾客人数最少。改变高频门槛，留客方案还合适吗？' if c.get('basic') else
               '纯度仅衡量和手工标签的一致性；分群数增加也可能抬高纯度。'),
            all(r[1] for r in rows) and error <= max(1, prediction*0.2), model=prediction, analysis=result,
        )
    if code == 'D-02':
        rate = d['rate']
        users = d['users']
        selected = platform(rate, users)
        best = max(range(5, 31), key=lambda i: platform(i, users)[3])
        price = round(18 + 2 * rate / 15, 2)
        # 集体退出需其他店响应；未响应时提议方仍留在平台。
        active = d['strategy'] == 0 or (d['strategy'] == 1 and not d['others'])
        stores = int(active) + 2 * (1 - d['others'])
        volume = platform(25, users, stores)[-1] if active else 0
        comparison = ''
        if 'store_sales' in c:
            fee = c['store_sales'] * c['store_price'] * rate / 100
            comparison = f"若上环销量、售价、成本不变，转上平台将扣佣金 {fee:.2f}，利润变成 {c['store_profit']-fee:.2f}。该静态对照未计平台新增客流。"
        return answer(
            f'下单价 {price}，平台收 {price*rate/100:.2f}，门店得 {price*(1-rate/100):.2f}。当前加入意愿 {selected[1]}%，使用频率 {selected[2]}%，平台收入 {selected[3]}。',
            ['状态', '平台收入', '每店订单'],
            [
                [label, *r[3:]]
                for label, r in [
                    ('10 人', platform(rate, 10)),
                    ('100 人', platform(rate)),
                    ('当前', selected),
                    ('一家退出', platform(rate, users, 2)),
                    ('涨至 25%', platform(25, users)),
                ]
            ],
            comparison
            + f'收入峰值在 {best}% 左右。涨佣后按你的选择和预期，留下 {stores} 家，本店平台订单 {volume}。集体退出需其他门店响应，未响应则提议方留下；未计线下客流。',
            abs(rate - best) <= 3,
        )
    keys = [d[f'm{i}'] for i in range(3)]
    require(len(set(keys)) == 3, '请选三个不同指标。')
    window = d.get('window', len(weeks))
    method = d.get('method', 0)
    test = analysis_recipe.dashboard(weekly(c), keys, window, method)
    matrix = test['correlations']
    rows = []
    correct = 0
    for i, k in enumerate(keys[1:], 1):
        r = matrix[0][i]
        sign = 1 if r is None or abs(r) < 0.1 else (2 if r > 0 else 0)
        correct += int(d[f'sign{i}'] == sign)
        interval = '秩相关不套用此区间' if method else '样本不足' if r is None or window <= 3 else '完全线性'
        if not method and r is not None and window > 3 and abs(r) < 1:
            margin = 1.96 / sqrt(window - 3)
            interval = ' 至 '.join(f'{tanh(atanh(r)+m):.2f}' for m in [-margin, margin])
        rows.append([METRICS[keys[0]], METRICS[k], round(r, 3) if r is not None else '无变异', interval])
    return answer(
        f"按你的两期预测上下浮动 15%：{d['forecast']*.85:.0f}–{d['forecast']*1.15:.0f}，仅作情景对照。",
        ['变量 A', '变量 B', 'Spearman ρ' if method else 'Pearson r', '约 95% 区间'],
        rows,
        f"方向判断正确 {correct}/2。按最近三轮销售额均值外推两期为 {2*fmean(x['sales'] for x in weeks[-3:]):.2f}，你的预测为 {d['forecast']}。短时序相关不等于因果，区间仅作教学参考。",
        correct == 2,
        correlations=matrix,
        model=test['prediction'], comparison=test,
    )
