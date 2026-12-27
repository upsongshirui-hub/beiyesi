"""对话：NPC 之间的闲聊 + 玩家与 NPC 的对话。大模型优先，离线话题库兜底。"""
from __future__ import annotations


import random


TOPICS_GENERIC = [
    ("今天{weather}，{place}这边人{crowd}。", "是啊，{season}天就是这样。你在忙什么？", "{act_a}。你呢？", "我{act_b}，等会儿还得回去。"),
    ("听说最近{rumor}。", "真的假的？我还没听说。", "我也是从{source}那儿听来的。", "那我得留意一下。"),
    ("你看这天，明天会下雨吗？", "我觉得有六成可能吧。", "你这数字哪来的？", "凭感觉……好吧，回头问问罗老师。"),
]
RUMORS = ["咖啡豆又要涨价了", "拍卖行下周有件老船钟", "港口的货船晚到了两天", "学苑要办统计竞赛", "沙漠那边又起沙尘了",
          "集市新来了个卖蜂蜜的", "雪山上发现了雪莲", "银行在给小店放低息贷款"]


def _fill(s, ctx):
    try:
        return s.format(**ctx)
    except Exception:
        return s


def offline_convo(a, b, ctx, rng: random.Random):
    """离线闲聊：根据双方兴趣、关系、天气拼出 4 句。"""
    rel = a.d.get("relations", {}).get(b.id)
    lines = []
    if rel and rng.random() < .5:
        interest = rng.choice(b.d["interests"])
        lines = [(a, f"{b.name}！正想找你呢。最近{interest}怎么样？"),
                 (b, rng.choice([f"还不错，就是有点忙。你那边{rng.choice(a.d['interests'])}呢？",
                                 f"别提了，{interest}这事比我想的复杂。"])),
                 (a, rng.choice(["慢慢来嘛。", "改天细说，我请你喝咖啡。", "有需要帮忙的就说。"])),
                 (b, rng.choice(["好，一言为定。", "那先这样，回头见！", "谢啦，你也注意休息。"]))]
    else:
        t = rng.choice(TOPICS_GENERIC)
        ctx = dict(ctx, rumor=rng.choice(RUMORS), source=rng.choice(["陈姐", "小谭", "周伯", "老顾"]),
                   crowd=rng.choice(["挺多", "不多", "刚好"]), act_a=a.view()["activity"], act_b=b.view()["activity"])
        lines = [(a, _fill(t[0], ctx)), (b, _fill(t[1], ctx)), (a, _fill(t[2], ctx)), (b, _fill(t[3], ctx))]
    return [dict(speaker=s.id, name=s.name, text=x) for s, x in lines]


ECON_NPCS = {"laogu", "heming", "zhoubo"}  # P0/P1 经济 NPC 集合


def persona(n):
    d = n.d
    rel = "；".join(f"{k}：{v}" for k, v in d.get("relations", {}).items())
    base = (f"{d['name']}，{d['age']}岁，{d['job']}。性格：{d['personality']} 说话方式：{d['speech']} "
            f"兴趣：{'、'.join(d['interests'])}。人际：{rel}")
    # 经济状态注入（终稿 §9.3 第二层：只对经济 NPC 追加）
    econ = d.get("econ")
    if n.id in ECON_NPCS and econ:
        ann = econ.get("announcement", "")
        if ann:
            base += f" 【当前经济状态】{ann}"
    return base


async def llm_convo(llm, a, b, ctx):
    mem_a = "；".join(m.text for m in a.retrieve(f"{b.name} {ctx['place']}", 4))
    mem_b = "；".join(m.text for m in b.retrieve(f"{a.name} {ctx['place']}", 4))
    sys_ = ("你是小镇模拟游戏的对白编剧。根据两位居民的人设、记忆和当下情境，写一段自然的中文闲聊。"
            "要求：4 到 7 句，两人交替；每句不超过 30 字；口语化、符合各自说话方式；可以聊近况、兴趣、天气、小镇八卦；"
            "不要旁白，不要编造具体数字统计。只输出 JSON：{\"lines\":[{\"speaker\":\"A或B\",\"text\":\"...\"}],\"summary\":\"一句话概括\"}")
    user = (f"A：{persona(a)}\nA 的相关记忆：{mem_a}\nA 正在：{a.activity}\n\n"
            f"B：{persona(b)}\nB 的相关记忆：{mem_b}\nB 正在：{b.activity}\n\n"
            f"情境：{ctx['season']}季，{ctx['phase']}{ctx['hhmm']}，天气{ctx['weather']}，地点：{ctx['place']}。A 先开口。")
    res = await llm.chat_json(sys_, user, 600)
    if not res or "lines" not in res:
        return None, None
    out = []
    for ln in res["lines"][:8]:
        sp = a if str(ln.get("speaker", "A")).upper().startswith("A") else b
        txt = str(ln.get("text", "")).strip()
        if txt:
            out.append(dict(speaker=sp.id, name=sp.name, text=txt[:60]))
    return (out or None), res.get("summary")


async def player_reply(llm, npc, player_name, text, history, ctx):
    """玩家对 NPC 说话。返回 NPC 回复文本。"""
    # ── 结构化经济问答（终稿 §9.3）：数字由 econ 字段读取，大模型不可修改 ──
    econ = npc.d.get("econ") or {}
    if econ and npc.id == "laogu" and any(k in text for k in ("价", "库存", "涨了", "降了", "豆子", "可售")):
        reason = ("开局按补货成本加价 25%。" if econ["round_no"] == 1 else
                  f"上轮剩 {econ['end_stock']} 公斤，安全库存 10 公斤，缺单 {econ['unsatisfied_orders']} 公斤。")
        return (f"第 {econ['round_no']} 轮挂牌 {econ['price']:g} 小镇币/公斤，可售 {econ['avail']} 公斤。"
                f"{reason}补货成本 {econ['restock_cost']:g}，调价每轮最多 15。")
    if econ and npc.id == "heming" and any(k in text for k in ("借", "额度", "利率", "不批", "覆盖", "信贷")):
        return (f"{econ['announcement']} 本轮周转额度 {econ['credit']:g}。"
                "经营现金流除以到期款，达到 1.10、1.00、0.80，分别授信 5000、3000、1800，低于 0.80 给 1000。")
    if econ and npc.id == "zhoubo" and any(k in text for k in ("价", "卖", "出售", "收购", "天气", "多少钱", "几块")):
        board = econ.get('by_name', {})
        names = [name for name in board if name in text] or ['鲤鱼', '鲈鱼']
        prices = '、'.join(f'{name} {board[name]} 小镇币/条' for name in names if name in board)
        return econ['announcement'] + prices + '。打开背包点“去周伯渔市”就能自动带路，每轮限售一次。'
    if any(word in text for word in ('卖鱼', '鱼去哪卖', '哪里卖鱼', '渔市在哪')):
        return '港湾的周伯收鱼。背包里有“去周伯渔市”按钮时就能查看单价、自动带路；没有按钮时暂未开放收购。'
    if any(word in text for word in ("哪里可以做实验", "实验在哪", "实验地点")):
        if npc.id == "linxiao":
            return "来栖木咖啡找我吧。下一批牛奶该订多少，得请你看看店里的销量账本。银行的何经理也在招信贷实习生。"
        if npc.id == "heming":
            return "银行柜台正好有几份贷款申请，想试着签一单吗？要做销量预测的话，林晓在栖木咖啡等你。"
        return "想帮林晓算销量，就去栖木咖啡；想试试批贷款，就去小镇银行。小地图上的“找实验”能带你到门口。"
    if any(word in text for word in ("领鱼竿", "哪里钓鱼", "钓点在哪")):
        if npc.id == "zhoubo":
            return "我的竿架就在港口小渔房。头一回用谷物饵就行，顺栈道找到鱼篓，把漂抛到海里，等它一沉再提竿。"
        return "去港口的小渔房挑根手竿吧。周伯在栈道边搁了个鱼篓，站在那儿就够得着海水。"
    mems = "；".join(m.text for m in npc.retrieve(text + " " + player_name, 6))
    if llm.enabled:
        sys_ = (f"你在扮演小镇居民。{persona(npc)}\n"
                f"现在：{ctx['season']}季{ctx['phase']}{ctx['hhmm']}，天气{ctx['weather']}，你在{ctx['place']}，正在{npc.view()['activity']}。\n"
                f"你的相关记忆：{mems}\n"
                f"和你说话的是智商博学学苑的学生「{player_name}」，你们的熟悉度 {npc.friendship.get('player', 0)}/100。\n"
                "要求：用角色口吻回答，1–3 句，不超过 80 字；可以提到你的工作、日程、小镇的人和事；"
                "不知道的事就说不知道，不要编造统计数据；不要说自己是 AI。")
        msgs = "\n".join(f"{'学生' if h['role'] == 'user' else npc.name}：{h['text']}" for h in history[-6:])
        r = await llm.chat(sys_, f"{msgs}\n学生：{text}\n{npc.name}：", max_tokens=200)
        if r:
            return r.strip().removeprefix(f"{npc.name}：").strip()
    return offline_reply(npc, text, ctx)


def offline_reply(npc, text, ctx):
    d = npc.d
    rng = random.Random(hash(text) ^ hash(npc.id))
    if any(k in text for k in ("你好", "嗨", "在吗", "hello", "hi")):
        return rng.choice([f"你好呀！我是{d['name']}，{d['job']}。", f"哟，是学苑的同学吧？我是{d['name']}。"])
    if any(k in text for k in ("做什么", "忙什么", "在干", "干嘛")):
        return f"我现在{npc.view()['activity']}。{rng.choice(['有空可以来找我聊聊。', '忙完这阵就轻松了。'])}"
    if any(k in text for k in ("天气", "下雨", "下雪")):
        return f"今天{ctx['weather']}。{rng.choice(['罗老师说明天还得看云。', '周伯说看晚霞就知道了。'])}"
    if any(k in text for k in ("喜欢", "爱好", "兴趣")):
        return f"我平时喜欢{'、'.join(d['interests'][:3])}。"
    for k, v in d.get("relations", {}).items():
        if k in text:
            return f"你说{k}啊？{v}。"
    return rng.choice([f"嗯……这个我得想想。说起来，你知道{rng.choice(RUMORS)}吗？",
                       f"哈哈，有意思。我得去{npc._pname(npc.target_place)}了，回头聊！",
                       f"{d['speech'][:12]}……总之，常来坐坐吧。"])
