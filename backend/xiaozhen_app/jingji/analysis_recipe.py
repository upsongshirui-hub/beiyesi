"""D-01 可复算的 Python 教学程序。仅用标准库，按时间顺序验证，不打乱训练集。"""
from statistics import fmean, median, pstdev
from math import sqrt


def segments(customers, k_count=3):
    # 用价值分位上不同的点初始化，无第三方模型、无联网。
    data = [r[1:4] for r in customers]
    cols = [(fmean(col), pstdev(col) or 1) for col in zip(*data)]
    points = [[(v - m) / sd for v, (m, sd) in zip(row, cols)] for row in data]
    ordered = sorted(points, key=lambda p: p[2])
    centers = [ordered[len(points) * (2*k+1) // (2*k_count)] for k in range(k_count)]
    for _ in range(40):
        groups = [
            min(range(k_count), key=lambda k: sum((a - b) ** 2 for a, b in zip(p, centers[k]))) for p in points
        ]
        updated = []
        for k in range(k_count):
            selected = [p for g, p in zip(groups, points) if g == k]
            updated.append([fmean(c) for c in zip(*selected)] if selected else centers[k])
        if centers == updated:
            break
        centers = updated
    inertia = sum(sum((a - b) ** 2 for a, b in zip(point, centers[g])) for point, g in zip(points, groups))
    return groups, round(inertia, 2)


def forecasts(y, alpha):
    """上周持平、趋势、指数平滑、两周交替的季节朴素模型。"""
    n = len(y)
    mid = (n-1)/2
    slope = sum((i-mid)*v for i,v in enumerate(y))/(sum((i-mid)**2 for i in range(n)) or 1)
    smooth = y[0]
    for value in y[1:]:
        smooth = alpha * value + (1-alpha)*smooth
    return [y[-1], max(0, fmean(y)+(n-mid)*slope), smooth, y[-2]]


def campaign(basket, design, coupon):
    """另取两组独立的合成样本。不能把商品共购率当成促销增量。"""
    # 对应专项训练的平日 + 节庆订单共 1,000 笔。A、B、两者同时出现的笔数。
    a, b, both = [(300,650,200), (300,225,110), (650,300,200)][basket]
    support, confidence, frequency = both/1000, both/a, b/1000
    # 两组各触达 500 人，平日自然转化 10%，节日 20%；每优惠 1 元假设多转化 1 个百分点。
    control, treatment = (10,20+coupon) if design else (15,15+coupon)
    gain = None if design else 5*coupon*12 - 5*treatment*coupon
    return dict(goods=['可颂 → 拿铁','可颂 → 美式','拿铁 → 可颂'][basket],
                counts=[a,b,both], support=round(100*support,2), confidence=round(100*confidence,2),
                base=round(100*frequency,2), lift=round(confidence/frequency,3),
                control=control, treatment=treatment, coupon=coupon, net=gain)


def run(customers, sales, k, alpha, model, clean, frequency, value, basket=0, design=0, coupon=3):
    # 只在采集副本模拟导入故障，不改变原始小票或企业销售额。
    imported = [row.copy() for row in customers]
    imported.append(imported[0].copy())
    imported[1][3] = None
    imported[2][3] = -1
    # 清洗副本，原值留给审计表，重复编号只采信首次出现的记录。
    unique = {}
    for row in imported:
        unique.setdefault(row[0], row.copy())
    center = median(r[3] for r in unique.values() if r[3] and r[3] > 0)
    data = []
    for row in unique.values():
        if row[3] is None or row[3] < 0:
            if clean == 1:
                continue
            row[3] = center
        data.append(row)
    # 记录导入时发生了什么，明确原始小票没有被改写。
    audit = [[imported[-1][0], '重复编号', imported[-1][3], '保留首条']]
    for r in imported[1:3]:
        audit.append([r[0], '缺失' if r[3] is None else '负值', r[3] if r[3] is not None else '空',
                      '删除整行' if clean else center])
    manual = [0 if f>=frequency and m>=value else 2 if v==f else 1 for _,_,f,m,v in data]
    comparison = []
    for size in range(2, 6):
        assignment, inertia = segments(data, size)
        counts = [[0] * 3 for _ in range(size)]
        for g, label in zip(assignment, manual):
            counts[g][label] += 1
        purity = sum(max(row) for row in counts) / len(data)
        comparison.append([size, inertia, min(map(sum, counts)), round(100*purity, 1)])
        if size == k:
            labels = assignment
    rows = [[name,manual.count(i), *[sum(a==i and b==g for a,b in zip(manual,labels)) for g in range(k)]]
            for i,name in enumerate(['高频高价值','低频偶尔','仅促销'])]
    clusters = []
    for g in range(k):
        group = [r for label,r in zip(labels,data) if label==g]
        centers = [round(fmean(col),2) for col in zip(*(r[1:4] for r in group))] if group else [0,0,0]
        clusters.append([g+1, len(group), *centers])
    # 纯度相对手工标签，并非无监督模型的准确率。
    purity_pct = comparison[k-2][-1]
    a = sum(r[4]>0 for r in data)
    b = sum(r[2]>=frequency for r in data)
    both = sum(r[4]>0 and r[2]>=frequency for r in data)
    assoc = [round(both/len(data),4),round(both/a,4) if a else None,
             round(both*len(data)/(a*b),4) if a and b else None]
    # 每个留出点只能使用其之前的数据。即使只有三期也保留最后一期作为测试。
    first = max(2, len(sales)-2)
    held = sales[first:]
    trials = [forecasts(sales[:i],alpha) for i in range(first,len(sales))]
    future = forecasts(sales,alpha)
    metrics=[]
    for i,name in enumerate(['上周持平','线性趋势','指数平滑','隔周季节']):
        errors=[p[i]-y for p,y in zip(trials,held)]
        metrics.append([name,round(fmean(map(abs,errors)),2),round(sqrt(fmean(x*x for x in errors)),2),round(future[i],2)])
    # 保留每个测试点的绝对误差，方便识别均值相似但波动不同的预测。
    stability = [[metrics[i][0], *[round(abs(p[i]-y), 2) for p, y in zip(trials, held)]] for i in range(len(metrics))]
    return dict(campaign=campaign(basket,design,coupon), rows=rows, clusters=clusters, purity=purity_pct, association=assoc,
                audit=audit, comparison=comparison, stability=stability,
                imported=len(imported), kept=len(data), median=center, metrics=metrics, held=held,
                predicted=[round(p[model],2) for p in trials], prediction=metrics[model][3],
                selected=metrics[model][0])


def price_test(heat, sensitive, prices, stress):
    """基准固定 18；另一个情景只改变敏感客群占比，不改本轮成交。"""
    def simulate(mix):
        slots = []
        total = volume = lost = 0
        for row, price_row in zip(heat, prices):
            sold = switched = 0
            for base, price in zip(row, price_row):
                cups = round(base * (mix * (price / 18) ** -2.5 + (1 - mix) * (price / 18) ** -1.5))
                total += price * cups
                sold += cups
                switched += max(0, base - cups)
            slots.append([sold, switched])
            volume += sold
            lost += switched
        return dict(cups=volume, revenue=total, lost=lost, slots=slots)

    return dict(baseline=sum(map(sum, heat))*18,
                observed=simulate(.5 if sensitive is None else sensitive),
                stress=simulate(stress / 100))


def dashboard(weeks, keys, window, method):
    """第 0 列为周次，其后是售价、销量、豆价、净利润、现金流、授信、销售额。"""
    from statistics import correlation

    def ranks(values):
        # 并列观测使用平均秩，不能把相同售价分成不同等级。
        return [sum(y < x for y in values) + (values.count(x)+1)/2 for x in values]

    def matrix(rows, ranked):
        series = [[row[i+1] for row in rows] for i in keys]
        if ranked:
            series = [ranks(col) for col in series]
        return [[max(-1.0, min(1.0, correlation(a, b))) if pstdev(a) and pstdev(b) else None
                 for b in series] for a in series]

    return dict(correlations=matrix(weeks[-window:], method == 1), baseline=matrix(weeks, False),
                prediction=round(2*fmean(row[-1] for row in weeks[-3:]), 2))
