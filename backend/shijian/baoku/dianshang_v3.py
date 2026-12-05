"""Basket rule mining and a two-sided marketplace recommendation pilot."""
from copy import deepcopy
from random import Random

from ..yinqing import ActError, Package, log
from . import dianshang_v2 as prior


RULES = {
    "coffee": ("咖啡豆", "滤纸"),
    "popular": ("纸巾", "牛奶"),
    "rare": ("手冲壶", "清洁刷"),
}
RANKINGS = {"popular": "按历史热度排序", "coverage": "给小商家保留至少 25% 的推荐位"}


def order_items(seed, order_id):
    rng = Random(f"{seed}:{order_id}:basket")
    coffee = rng.random() < .23
    equipment = rng.random() < .018
    categories = {
        "咖啡豆": coffee, "滤纸": rng.random() < (.62 if coffee else .12),
        "纸巾": rng.random() < .35, "牛奶": rng.random() < .77,
        "手冲壶": equipment, "清洁刷": rng.random() < (.86 if equipment else .12),
    }
    return tuple(item for item, present in categories.items() if present) or ("其他商品",)


def pair_counts(baskets, first, second):
    total = first_count = second_count = both = 0
    for items in baskets:
        total += 1
        first_count += first in items
        second_count += second in items
        both += first in items and second in items
    return total, first_count, second_count, both


def populate_baskets(state, paid):
    data = state["data"]
    seed = state["seed"]
    baskets = [(order_id, order_items(seed, order_id)) for order_id, *_ in paid]
    counts = {key: pair_counts((items for _, items in baskets), *pair) for key, pair in RULES.items()}
    metrics = {}
    for key, (total, first, second, both) in counts.items():
        metrics[key] = (100 * both / max(1, total), 100 * both / max(1, first),
                        both * total / max(1, first * second))
    for name, value in zip(("basket_support", "basket_confidence", "basket_lift"), metrics["coffee"]):
        data[name] = round(value, 2)
    data["basket_counts"] = counts
    data["basket_metrics"] = metrics
    data["basket_sample"] = prior.table("清洗后购物篮样本", ["订单号", "同单商品"],
                                        [[order_id, "、".join(items)] for order_id, items in baskets[:6]])
    data["basket_table"] = prior.table("从本轮已清洗订单汇总", ["候选规则", "总单数", "含前件", "含后件", "同时含两件"],
                                       [[" → ".join(pair), *counts[key]] for key, pair in RULES.items()])


def recommendation_trial(seed, paid, users, rule, ranking):
    """Compare equal-sized randomized cohorts among opted-in antecedent buyers."""
    first, _ = RULES[rule]
    eligible = sorted({uid for order_id, uid, *_ in paid if users[uid][0] and first in order_items(seed, order_id)})
    rng = Random(seed ^ 0x2B57)
    rng.shuffle(eligible)
    size = len(eligible) // 2
    probability_bump = {"coffee": .17, "popular": .025, "rare": .20}[rule]
    purchase_draws = {uid: rng.random() for uid in sorted(users)}
    groups = []
    for treated, cohort in ((False, eligible[:size]), (True, eligible[size:2 * size])):
        purchases = 0
        gmv = 0
        small_slots = 0
        for index, uid in enumerate(cohort):
            small_slot = index % (4 if treated and ranking == "coverage" else 10) == 0
            small_slots += small_slot
            baseline = .12 + .20 * users[uid][2]
            effect = probability_bump if treated else 0
            if purchase_draws[uid] < baseline + effect:
                purchases += 1
                gmv += 48 if small_slot else 62
        groups.append((len(cohort), purchases, gmv, small_slots))
    return tuple(groups)


def settlement(treatment_gmv, control_gmv, operation_cost):
    commission = treatment_gmv * .08
    merchant_proceeds = treatment_gmv - commission
    delta_gmv = treatment_gmv - control_gmv
    platform_net = delta_gmv * (.08 - .02) - operation_cost
    return round(commission, 2), round(merchant_proceeds, 2), round(platform_net, 2)


def rule_pick(mode, sid, scene, state, payload):
    data = state["data"]
    if mode == "view":
        rows = []
        for key, pair in RULES.items():
            support, confidence, lift = data["basket_metrics"][key]
            rows.append([" → ".join(pair), f"{support:.2f}%", f"{confidence:.2f}%", f"{lift:.2f}"])
        comparison = prior.table("三个规则的挖掘结果", ["规则", "支持度", "置信度", "提升度"], rows)
        return dict(viz=[comparison], options=[dict(id=key, label=" → ".join(pair), code="")
                                               for key, pair in RULES.items()])
    key = payload.get("choice")
    if not isinstance(key, str) or key not in RULES:
        raise ActError("请选择一条候选规则。")
    support, _, lift = data["basket_metrics"][key]
    qualified = support >= 3 and lift >= 1.2
    data["recommend_rule"] = key
    state["vars"]["rule_qualified"] = int(qualified)
    label = " → ".join(RULES[key])
    message = f"支持度 {support:.2f}%，提升度 {lift:.2f}。"
    message += "两项均达试点门槛。" if qualified else "本轮门槛未达，先保留为小样本验证。"
    log(state, sid, scene, action="lab", choice=key, label=label, quality="good" if qualified else "risky", moment=message)
    return dict(feedback=dict(tone="good" if qualified else "warn", title=label, text=message))


def rank(mode, sid, scene, state, payload):
    if mode == "view":
        return dict(options=[dict(id=key, label=label, code="") for key, label in RANKINGS.items()])
    ranking = payload.get("choice")
    if not isinstance(ranking, str) or ranking not in RANKINGS:
        raise ActError("请选择一项推荐排序策略。")
    data = state["data"]
    seed = state["seed"]
    rows, users = prior.dataset(seed)
    control, treatment = recommendation_trial(seed, prior.clean(rows, data["method"]), users, data["recommend_rule"], ranking)
    size, orders, gmv, small_slots = treatment
    cost = 12 if ranking == "coverage" else 6
    commission, proceeds, net = settlement(gmv, control[2], cost)
    data.update(recommend_lift=round((orders - control[1]) * 100 / max(1, size), 2),
                platform_net=net, commission=commission, proceeds=proceeds, ranking_cost=cost)
    data["recommend_table"] = prior.table("推荐试点 · 等人数随机对照", ["分组", "入组用户", "下单人数", "GMV（元）", "小商家曝光"],
                                           [["对照组", *control], ["推荐组", *treatment]])
    state["vars"].update(small_exposure=round(small_slots * 100 / max(1, size), 2), recommendation_net=net,
                         recommendation_size=size)
    label = RANKINGS[ranking]
    message = f"本轮每组有 {size} 名已授权用户。推荐组小商家曝光占比为 {state['vars']['small_exposure']:g}%。"
    log(state, sid, scene, action="lab", choice=ranking, label=label, moment=message)
    return dict(feedback=dict(tone="neutral", title="推荐试点返回数据", text=message))


def lab(mode, pkg, sid, scene, state, payload):
    if sid in ("rule_pick", "ranking"):
        handler = rule_pick if sid == "rule_pick" else rank
        result = handler(mode, sid, scene, state, payload)
        if mode == "act":
            result["next"] = next(option["next"] for option in scene["choices"] if option["id"] == payload["choice"])
        return result
    result = prior.lab(mode, pkg, sid, scene, state, payload)
    if mode == "act" and sid == "clean":
        rows, _ = prior.dataset(state["seed"])
        populate_baskets(state, prior.clean(rows, state["data"]["method"]))
    return result


def mining_number(mode, pkg, sid, scene, state, payload):
    result = prior.finite_numeric(mode, pkg, sid, scene, state, payload)
    if mode == "view" and sid == "basket_support":
        result["viz"] = [state["data"]["basket_sample"]]
    return result


SPEC = deepcopy(prior.SPEC)
SPEC.update(id="ecommerce-rfm-v3", subtitle="拾光优选 · 从购物篮到平台决策", minutes=60,
            summary="清洗平台订单，做 RFM 分群和购物篮关联规则挖掘。用随机试验验证发券与推荐，核算佣金和商家结算，再决定平台怎样分配流量与补贴。")
SPEC["concepts"].extend(["ceteris", "marginal"])
SPEC["chapters"].insert(3, dict(id="mining", title="购物篮挖掘与平台推荐"))
SPEC["vars"].update(small_exposure=dict(label="推荐组小商家曝光占比", unit="%", initial=0, good="none"),
                    recommendation_net=dict(label="推荐平台净增量", unit="元", initial=0, good="up"))
SPEC["labels"].update(rule_qualified="关联规则达最低门槛", recommendation_size="推荐试点每组人数")
SPEC["assumptions"].extend([
    "购物篮由订单编号生成。同一笔订单重发时，购物篮完全相同。",
    "推荐试点在授权且有相关购买记录的人群中随机等分。模拟转化参数独立设定，购物篮提升度只用于挑选待验证的规则。",
    "每个入组用户对应一个曝光位。试点按 8% 计佣，按 2% 计支付成本，排序运营成本按方案单独计入。",
    "小商家曝光份额用于监控流量分配。商家结算额为成交金额扣佣后的回款，商家另有货品和履约成本。",
])
SCENES = SPEC["scenes"]
for branch in ("retention_check", "finance_check"):
    SCENES[branch]["next"] = "basket_support"
SCENES.update(
    basket_support=dict(type="numeric", chapter="mining", title="购物篮挖掘 · 算支持度",
                        lines=[("ops", "增长组还想上线搭配推荐。先看同一笔订单买了什么。咖啡豆和滤纸一起出现的订单占多少？")],
                        key="basket_support", table="basket_table", unit="%", tolerance=.11, relative=False,
                        prompt="计算咖啡豆和滤纸同时出现的订单占比，保留两位小数。",
                        retry="同时含两件的订单数 ÷ 总单数 × 100。", explain="支持度为 {basket_support}%，表示这对商品在全部订单中的覆盖。",
                        next="basket_confidence"),
    basket_confidence=dict(type="numeric", chapter="mining", title="购物篮挖掘 · 算置信度",
                           key="basket_confidence", table="basket_table", unit="%", tolerance=.11, relative=False,
                           prompt="在买了咖啡豆的订单中，有多少百分比也买了滤纸？保留两位小数。",
                           retry="同时含两件的订单数 ÷ 含前件的订单数 × 100。",
                           explain="置信度为 {basket_confidence}%。下一步用滤纸的整体购买率判断共购强弱。", next="basket_lift"),
    basket_lift=dict(type="numeric", chapter="mining", title="购物篮挖掘 · 算提升度",
                     key="basket_lift", table="basket_table", unit="倍", tolerance=.02, relative=False,
                     prompt="用咖啡豆 → 滤纸的置信度除以滤纸的整体购买率，保留两位小数。",
                     retry="（同时含两件 ÷ 含前件）÷（含后件 ÷ 总单数）。",
                     explain="提升度为 {basket_lift}。超过 1 表示两者在订单中更常一起出现，推荐带来的增量要用对照组再估计。",
                     next="rule_pick"),
    rule_pick=dict(type="lab", chapter="mining", title="用最低支持度和提升度筛规则",
                   lines=[("su", "本轮要求支持度至少 3%，提升度至少 1.20。三组候选里，常见商品可能置信度很高，稀有组合也可能因为样本少而显得很强。选一组进入试点。")],
                   choices=[prior.decision(key, " → ".join(pair), "ranking") for key, pair in RULES.items()]),
    ranking=dict(type="lab", chapter="mining", title="决定平台如何分配推荐曝光",
                 lines=[("ops", "买家需要有用的推荐，商家需要被看见。历史热度倾向把流量给头部商家。保留小商家席位需要额外运营成本。"),
                        ("su", "只有授权且购买过规则前件的人才进入实验。系统将同一批人等分成对照组和推荐组。")],
                 choices=[prior.decision(key, label, "recommend_lift") for key, label in RANKINGS.items()]),
    recommend_lift=dict(type="numeric", chapter="mining", title="用 A/B 试验估计推荐转化",
                        concept="ceteris", key="recommend_lift", table="recommend_table", unit="百分点", tolerance=.12, relative=False,
                        prompt="计算推荐组与对照组的下单率差，按百分点填写。每人一个曝光位。",
                        retry="（推荐组下单率 − 对照组下单率）× 100。若每组人数为零，填写 0 并在复盘记录样本不足。",
                        explain="本轮下单率差为 {recommend_lift} 个百分点。推荐组小商家曝光占比为 {small_exposure}%。",
                        next="platform_net"),
    platform_net=dict(type="numeric", chapter="mining", title="核算平台净增量与商家结算",
                      concept="marginal", key="platform_net", table="recommend_table", unit="元", tolerance=.11, relative=False,
                      prompt="平台佣金 8%，支付成本 2%，本方案另需 {ranking_cost} 元运营费。算推荐组相对对照组的净增量贡献。",
                      retry="（推荐组 GMV − 对照组 GMV）×（8% − 2%）− 运营费。",
                      explain="推荐组成交产生 {commission} 元平台佣金和 {proceeds} 元商家结算。对照后算出的平台净增量为 {platform_net} 元。",
                      next="decide"),
)
SCENES["guardrail"]["lines"].append(("he", "推荐每组 {recommendation_size} 人，平台净增量 {recommendation_net} 元，小商家曝光 {small_exposure}%。扩张前请同时检查样本、收益和流量分配。"))
SCENES["reflect"]["prompt"] = "引用一项购物篮证据及一项 A/B 或平台结算数据，说明你如何决定推荐和发券，以及触发暂停的条件。"
SPEC["endings"].insert(3, dict(id="traffic", title="小商家要求重审流量分配", tone="warn",
                               when=dict(var="small_exposure", lt=25),
                               text="试点的小商家曝光低于 25%。在放量前复查排序和商家覆盖。"))
SPEC["endings"].insert(4, dict(id="evidence", title="推荐样本需要复核", tone="warn",
                               when=dict(any=[dict(var="rule_qualified", eq=0), dict(var="recommendation_size", lt=30),
                                              dict(var="recommendation_net", lte=0)]),
                               text="规则门槛、试点样本或平台净增量尚未达到放量条件。保留对照并补充证据。"))


PACKAGE = Package(SPEC, handlers=dict(prior.PACKAGE.handlers, lab=lab, numeric=mining_number),
                  setup=prior.setup, dims=prior.dims)
