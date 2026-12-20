"""Personal review snapshots. Only resolve marks against material the member can still read."""
from collections import defaultdict
from sqlalchemy import select

from app.courses import allowed_scenes
from .cuoti import collect_mistakes, graph_questions, site_questions
from app.models import AcademyMark, PublishedCourse, ReadingProgress

# Original worked examples. Stable identifiers keep personal marks independent
# of course editions and the tenant's published academy catalog.
CASES = [
    ('ratio', '百分比与百分点', '指标解读', '增长率 比率 指标 比例',
     '一项活动的到场率从 40% 提高到 50%。可以说到场率提高了 10% 吗？',
     '两次到场率相差 10 个百分点。若按原到场率计算相对增幅，(50% − 40%) ÷ 40% = 25%。写结论时要说清比较的基数。'),
    ('merge', '合并表格前检查重复键', '数据整理', 'pandas dataframe 合并 连接 数据清洗',
     '订单表有 2 笔订单，来自同一顾客。顾客表里这个编号重复了 3 次。按编号匹配所有记录，会得到几行？',
     '每笔订单都会匹配到 3 行，共 6 行。直接汇总会把订单金额放大 3 倍。先核对编号是否应该唯一，再决定按日期匹配，还是先汇总顾客表。'),
    ('weights', '加权平均与总体比例', '统计思维', '平均 均值 汇总 分组 权重 groupby',
     '甲班 10 人有 8 人参加，乙班 90 人有 45 人参加。两班总体参加率是 65% 吗？',
     '总体参加率为 (8 + 45) ÷ (10 + 90) = 53%。65% 是两个班级参加率的简单平均。要计算学生总体参加率，需要按各班人数加权。'),
    ('missing', '缺失值与真实的零', '数据整理', '缺失 填补 预处理 清洗 空值',
     '某店三天的销量依次为 8 件、未上报、4 件。能直接说日均销量是 4 件吗？',
     '已上报两天的均值是 6 件。把未上报当成零才会得到 4 件。先查当天是否停业，再决定如何处理，并在结果中写明口径。'),
    ('split', '预测时点与未来信息', '模型检验', '预测 时间序列 训练集 验证集 机器学习 数据泄漏',
     '在 3 月底预测 4 月销量，可以把 4 月实际客流量作为输入吗？',
     '3 月底还没有 4 月实际客流。把它用于评估会引入未来信息。可以改用当时已知的预约量，并以过去月份训练、之后月份验证。'),
    ('outlier', '极端值与典型水平', '统计思维', '异常值 离群 分布 中位数 描述统计',
     '五次送达分别用了 9、10、10、11、60 分钟。用哪个数描述一次通常的等待？',
     '均值为 20 分钟，中位数为 10 分钟。若想描述中间水平，可以报告中位数。评估总时间成本时也要保留那次 60 分钟，并查明原因。'),
    ('compare', '相关与共同因素', '因果思维', '相关 因果 回归 混杂 内生性',
     '发现冰饮销量越高，泳池客流越大。增加冰饮供应就能吸引更多人游泳吗？',
     '高温可能同时推高冰饮销量和游泳需求。先在气温相近、同为工作日的日期间比较，再考虑营销活动等因素。单靠同步变化无法确定因果方向。'),
    ('reproduce', '换一台电脑重跑分析', '研究方法', '复现 git python 环境 notebook quarto 版本',
     '同学拿到分析脚本却无法得到相同的图。你会先交给他哪些信息？',
     '准备同一版输入数据、依赖与版本清单、运行顺序和预期结果。若涉及随机抽样，再记录抽样方法与随机种子。在空目录重跑一次，逐步比对行数和汇总值。'),
    ('sample', '谁没有进入样本', '研究方法', '抽样 样本 调查 偏差 选择',
     '只在午餐高峰访问食堂里的同学，能估计全校同学对食堂的满意度吗？',
     '不去食堂和错峰用餐的同学更难被抽到。先确定目标人群，分时段、分地点邀请受访者，单独记录未用餐原因和未回答人数。'),
    ('scale', '图表纵轴与视觉差异', '图表阅读', '可视化 图表 绘图 matplotlib 图形',
     '销量从 98 增到 100，柱状图纵轴从 97 起。第二根柱子有第一根的三倍高，销量也翻了三倍吗？',
     '销量增加了 2，约为原来的 1.0204 倍。截断的纵轴把可见柱高变成了 1 和 3。可以让柱状图从零开始，并标注具体数值。'),
    ('baseline', '用简单基准检验预测', '模型检验', '模型 误差 评估 预测 准确率',
     '昨天卖出 100 件，今天实际卖出 106 件。模型预测 115 件。与沿用昨天销量相比，哪种方法这次更准？',
     '模型的绝对误差是 9 件，沿用昨天销量的误差是 6 件。这一次简单基准更准。再用相同的多个日期做比较，才能判断表现是否稳定。'),
    ('units', '先统一单位再比较', '指标解读', '金额 价格 单位 货币 标准化 量纲',
     '一张表写销售额 2.4 万元，另一张表写 18,000 元。合并后应记录多少元？',
     '2.4 万元等于 24,000 元。若两条记录互不重叠，合计 42,000 元。保留原始单位和换算规则，再确认币种与统计期间。'),
]
EXTENSIONS = {'extra_' + row[0] for row in CASES}


def build_review(db, actor, catalog, graph_for, storage):
    marks = defaultdict(dict)
    course_ids = set()
    for row in db.scalars(select(AcademyMark).where(
            AcademyMark.member_id == actor.id, AcademyMark.state.is_not(None))):
        marks[row.scope][row.concept] = row
        if row.scope.startswith('wrong:course:'):
            course_ids.add(row.scope.split(':', 2)[2])
        elif row.scope.startswith('course:'):
            course_ids.add(row.scope.split(':', 2)[1])
    progress = defaultdict(list)
    for row in db.scalars(select(ReadingProgress).where(ReadingProgress.member_id == actor.id,
                                                        ReadingProgress.tenant_id == actor.tenant_id)):
        course_ids.add(row.course_id)
        progress[row.course_id, row.version].append(row)
    items, records, explore, mistakes = [], [], [], []
    practice_counts = defaultdict(int)

    def add(scope, node, title, scene='', section='', mistakes_for_node=None):
        mark = marks[scope].get(node['id'])
        related_errors=mistakes_for_node or []
        if not mark and not related_errors:
            return
        if related_errors:
            scene=related_errors[0]['scene']
        items.append(dict(scope=scope, id=node['id'], title=title, scene=scene,
                          name=node['name'], english=node.get('english') or '', field=node.get('field') or '',
                          explanation=node.get('explanation') or node.get('summary') or '',
                          question=node.get('question') or '', anchor=node.get('anchor'),
                          section=section or node.get('section') or '', personal=bool(node.get('personal')),
                          wrongCount=len(related_errors),automatic=not bool(mark),
                          practiceCount=practice_counts.get(node['id'],0) if scope.startswith('course:') else 0,
                          state=mark.state if mark else 'review',
                          updated=mark.updated_at.isoformat() if mark else related_errors[0]['updated'],
                          related=node.get('related','')))

    if course_ids:
        courses = db.scalars(select(PublishedCourse).where(
            PublishedCourse.tenant_id == actor.tenant_id, PublishedCourse.status == 'published',
            PublishedCourse.course_id.in_(course_ids)))
        for course in courses:
            scenes = allowed_scenes(db, actor, course)
            if not scenes:
                continue
            lesson = course.lesson_json
            course_id, version = course.course_id, course.version
            scope = f'course:{course_id}:{version}'
            title = lesson['course']['title']
            anchors = {b['id']: s['title'] for s in lesson['sections'] for b in s['blocks']}
            rows = sorted((r for r in progress[course_id, version] if r.scene in scenes),
                          key=lambda r: r.updated_at, reverse=True)
            for row in rows:
                records.append(dict(scope=scope, title=title, scene=row.scene,
                                    label=lesson['course'].get('sceneLabels', {}).get(row.scene) or
                                          ('公开学习' if row.scene == 'gongkai' else '班级课'),
                                    section=anchors.get(row.resume, ''), done=len(row.completed_json),
                                    total=len(lesson['sections']), updated=row.updated_at.isoformat()))
            errors = marks.get('wrong:course:' + course_id)
            visible = graph_for(course).nodes if marks.get(scope) or errors else []
            by_node = defaultdict(list)
            from .shenhe import for_course
            bank = dict(for_course(db,course,storage)['bank']) if visible or errors else {}
            practice_counts = defaultdict(int)
            for q in bank.values():
                for concept in q.get('concepts',[]): practice_counts[concept]+=1
            if errors:
                if not (lesson.get('interactive') or {}).get('wordSite'):
                    bank.update(site_questions(lesson, storage))
                bank.update(graph_questions(n.model_dump() for n in visible))
                start=len(mistakes)
                points={n.id:n for n in visible}
                for scene in scenes:
                    label = lesson['course'].get('sceneLabels', {}).get(scene) or ('公开学习' if scene=='gongkai' else '班级课')
                    collect_mistakes(mistakes, errors, bank, scope, title, scene, label,points)
                for wrong in sorted(mistakes[start:], key=lambda m:m['updated'],reverse=True):
                    if not wrong['corrected']:
                        for ref in wrong['concepts']:by_node[ref['id']].append(wrong)
            if not marks.get(scope) and not by_node:
                continue
            # Resolve the current authorized edition with the same personal nodes
            # and anchor checks as the graph itself. Never expose a stale mark by ID.
            scene = rows[0].scene if rows else scenes[0]
            for node in visible:
                if node.id in marks[scope] or node.id in by_node:
                    add(scope, node.model_dump(), title, scene, anchors.get(node.anchor, ''),by_node.get(node.id))
    if catalog and marks.get('wrong:library'):
        collect_mistakes(mistakes, marks['wrong:library'], graph_questions(catalog.graph.get('nodes', [])),
                         'library', '学科知识图谱')
    if catalog and marks.get('library'):
        for node in catalog.graph.get('nodes', []):
            add('library', node, '学科知识图谱')
    interests = sorted(items, key=lambda x: (x['state'] != 'review', x['name']))
    for tag, name, field, keys, question, explanation in CASES:
        related = next((item['name'] for item in interests if any(
            key in (item['name']+' '+item['english']).casefold() for key in keys.split())), '')
        concept = 'extra_' + tag
        mark = marks['extension'].get(concept)
        card = dict(scope='extension', id=concept, name=name, field=field, question=question,
                    title='课外拓展', explanation=explanation, related=related,
                    state=mark.state if mark else None, updated=mark.updated_at.isoformat() if mark else '')
        explore.append(card)
        add('extension', card, '课外拓展')
    return dict(items=sorted(items, key=lambda x: x['updated'], reverse=True),
                mistakes=sorted(mistakes, key=lambda x: x['updated'], reverse=True),
                records=sorted(records, key=lambda x: x['updated'], reverse=True),
                explore=sorted(explore, key=lambda x: not x['related']))
