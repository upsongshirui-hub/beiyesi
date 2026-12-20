"""Private, ungraded practice. Rebuild questions from authorized immutable sources.

A separate AcademyMark namespace stores only a content/scene fingerprint and
last wrong choice indices. Marks endpoints cannot write or enumerate this scope.
"""
from hashlib import sha256
import json
import re

from lxml import etree, html
from pydantic import BaseModel, Field, StrictInt
from sqlalchemy.exc import IntegrityError

from app.core import AppError
from app.courses import authorized_course
from app.models import AcademyMark, utcnow
from app.word_course_bridge import resolve_snapshot_file
from .neizhi_tupu import _literal, _locations


class Answer(BaseModel):
    memberId: str = Field(min_length=1, max_length=64)
    scope: str = Field(min_length=1, max_length=330)
    scene: str = Field(default='', max_length=160)
    qid: str = Field(min_length=1, max_length=168)
    selected: list[StrictInt] = Field(min_length=1, max_length=10)
    token: str | None = Field(default=None, max_length=64)


def _problem(qid, question, choices, answers, explanation, anchor='', section='', node='', multiple=False):
    if not (isinstance(choices, list) and 2 <= len(choices) <= 10 and
            all(isinstance(s, str) and 0 < len(s.strip()) <= 1500 for s in [question, *choices]) and
            isinstance(answers, list) and answers and
            all(type(n) is int and 0 <= n < len(choices) for n in answers) and
            len(set(answers)) == len(answers) and (multiple or len(answers) == 1)):
        return None
    return dict(qid=qid, question=question.strip(), choices=choices, answers=sorted(answers),
                explanation=explanation[:2500] if isinstance(explanation, str) else '',
                anchor=anchor, section=section, node=node, multiple=multiple)


def graph_questions(nodes):
    questions = {}
    for node in nodes:
        key = 'graph:' + node['id']
        item = _problem(key, node.get('question'), node.get('choices'), [node.get('answer')],
                        node.get('feedback') or node.get('explanation'), node.get('anchor'), node['name'], node['id'])
        if item:
            questions[key] = item
    return questions


_BANK = re.compile(r'(?m)^\s*(?:const|let|var)\s+(quizData|Q|questions|QUIZ)\s*=\s*(?=\[)')



# These courseware widgets grade every choice, including those that remain
# clickable while feedback is visible. Keep the same question ID on retries.
_INTERACTIVE = re.compile(r'(?m)^[ \t]*const\s+(ITEMS|SCENES|SCEN|GAME|METHODS|JUDGES|cases|actions|QUIZ|JUDGE|MISS|CLASS_DATA|cpQuizReasons)\s*=\s*(?=[\[{])')


def _inline_questions(page, add):
    def text(value):
        return re.sub(r'<[^>]{1,120}>', '', value).strip() if isinstance(value, str) else ''

    def location(el):
        return next((a.get('id') for a in el.iterancestors('section') if a.get('id')), '')

    def string(el, path):
        return ' '.join(' '.join(el.xpath(path)).split())

    def data(el, kind, i, prompt, attr, answer, explanation):
        buttons = el.xpath(f'.//button[@{attr}]')
        add(kind, i, prompt, [' '.join(b.text_content().split()) for b in buttons],
            [j for j,b in enumerate(buttons) if b.get(attr)==answer], text(explanation), location(el))

    for script in page.xpath('//script[not(@src) and not(ancestor::template)]'):
        source = script.text or ''
        values = {}
        for match in _INTERACTIVE.finditer(source):
            try:
                values[match[1]] = _literal(source, match.end())
            except ValueError:
                continue
        if not values:
            continue
        href = location(script)
        for name, entries in values.items():
            if not isinstance(entries, list) or len(entries)>200:
                continue
            for i, row in enumerate(entries):
                if not isinstance(row, dict):
                    continue
                def pair(kind, prompt, a, b, key1, key2, reason):
                    if not isinstance(a, list) or not isinstance(b, list) or not all(isinstance(t,str) for t in a+b):
                        return
                    if type(key1)!=int or type(key2)!=int or not (0<=key1<len(a) and 0<=key2<len(b)):
                        return
                    labels = {'finder': ('问题代码', '错误原因'), 'audit': ('核查方法', '论文处理方式'),
                              'diagnose': ('问题原因', '修正方法')}
                    first, second = labels[kind]
                    groups = [{'label': first, 'start': 0}, {'label': second, 'start': len(a)}]
                    add(kind, i, prompt, [text(t) for t in a+b], [key1,len(a)+key2], text(reason), href, True, groups)
                if name=='ITEMS' and row.get('ans') in ('commit','ignore') and isinstance(row.get('f'),str):
                    add('git',i, f'Git 文件分拣 · {row["f"]}（{text(row.get("note"))}）应该如何处理？',
                        ['提交','忽略'],[int(row['ans']=='ignore')],text(row.get('reason')),href)
                elif name=='SCEN' and isinstance(row.get('lines'), list):
                    pair('finder', '找出问题代码，并选出原因（各选一项）',row['lines'],row.get('reasons'),
                         row.get('answer'),row.get('answerReason'),row.get('why'))
                elif name=='GAME' and 'method' in row and 'judge' in row:
                    pair('audit', text(row.get('q'))+' 选择核查方法和论文处理方式（各选一项）。',
                         values.get('METHODS'),values.get('JUDGES'),row['method'],row['judge'],
                         text(row.get('methodOk'))+' '+text(row.get('judgeOk')))
                elif name=='SCENES' and 'causeAns' in row:
                    pair('diagnose',text(row.get('sym'))+' 选择原因与修法（各选一项）。',row.get('causes'),
                         row.get('fixes'),row.get('causeAns'),row.get('fixAns'), row.get('expl'))
                elif name=='cases' and isinstance(values.get('actions'),list) and row.get('correct') in values['actions']:
                    add('outlier',i,text(row.get('context'))+' 该如何处理？',values['actions'],
                        [values['actions'].index(row['correct'])],text(row.get('reason')),href)
                elif name=='QUIZ' and row.get('answer') in ('predict','causal','none') and 'sentence' in row:
                    add('shap',i,'判断句式 · '+text(row['sentence']),['预测句式','因果句式','都不成立'],
                        [['predict','causal','none'].index(row['answer'])],text(row.get('why')),href)
                elif name=='JUDGE' and row.get('answer') in ('pred','cause'):
                    add('judge',i,'判断表述 · '+text(row.get('q')),['可写的预测 / 模型内归因','须标注：因果 / 干预断言'],
                        [int(row['answer']=='cause')],text(row.get('why')),href)
        if isinstance(values.get('MISS'),dict):
            for i, el in enumerate(page.xpath('//*[@class="lab-miss-row" and @data-field]')):
                spec = values['MISS'].get(el.get('data-field'))
                if isinstance(spec,dict):
                    data(el,'fill',i,'如何处理缺失值 · '+text(spec.get('name'))+'（'+el.get('data-field')+'）',
                         'data-choice',spec.get('correct'),spec.get('why'))
        if isinstance(values.get('QUIZ'),dict) and isinstance(values['QUIZ'].get('why'),dict):
            for i, el in enumerate(page.xpath('//button[@class="cs-qz-chip" and @data-answer]')):
                if el.get('data-answer') in ('leading','sync','lag'):
                    add('cycle',i,'经济周期中的时序关系 · '+el.text_content().strip(),['领先','同步','滞后'],
                        [['leading','sync','lag'].index(el.get('data-answer'))],values['QUIZ']['why'].get(el.get('data-key')),location(el))
        if isinstance(values.get('CLASS_DATA'),list):
            for i, el in enumerate(page.xpath('//*[@class="px-class__card" and @data-answer]')):
                if i<len(values['CLASS_DATA']) and isinstance(values['CLASS_DATA'][i],dict):
                    data(el,'role',i,string(el,'.//p[@class="px-class__q"]//text()')+' 在此分析中扮演什么角色？',
                         'data-opt',el.get('data-answer'),values['CLASS_DATA'][i].get('ok'))
        if isinstance(values.get('cpQuizReasons'),list):
            for i, el in enumerate(page.xpath('//*[@data-cp-quiz-item]')):
                if i<len(values['cpQuizReasons']):
                    data(el,'source',i,'数据使用分级 · '+string(el,'.//p[@class="cp-quiz-q"]/text()'),
                         'data-cp-opt',el.get('data-cp-answer'),values['cpQuizReasons'][i])
    for i, el in enumerate(page.xpath('//*[@class="tc-quiz__item" and @data-answer]')):
        data(el,'target',i,string(el,'.//p[@class="tc-quiz__q"]/text()'),'data-choice',el.get('data-answer'),el.get('data-fb-ok'))
    for i, el in enumerate(page.xpath('//*[@class="pc-triage-card" and @data-answer]')):
        data(el,'triage',i,string(el,'.//p[@class="pc-triage-card__q"]//text()'),'data-choice',el.get('data-answer'),
             string(el,'.//p[@class="pc-feedback__why"]//text()'))
    for i, el in enumerate(page.xpath('//*[@class="ms-q" and @data-answer]')):
        data(el,'measure',i,'判断测量误差类型 · '+string(el,'./p[1]//text()'),'data-opt',el.get('data-answer'),
             string(el,'.//p[@class="ms-q__exp"]//text()'))
    for i, el in enumerate(page.xpath('//*[@class="fc-quiz__item" and @data-answer]')):
        data(el,'factor',i,'经济活动指数是否应纳入下列指标？'+string(el,'.//*[@class="fc-quiz__q"]//text()'),
             'data-pick',el.get('data-answer'),el.get('data-why'))


def _site_questions(page, locate):
    """Explicit adapters for known self-check layouts. Never evaluate lesson JS."""
    result = {}
    def add(kind, i, prompt, choices, answers, feedback, href='summary', multiple=False, groups=None):
        section = locate(href) or locate('summary') or {}
        key = f'site:{kind}:{i}'
        anchor = section['blocks'][0]['id'] if section else ''
        item = _problem(key, prompt, choices, answers, feedback, anchor, section.get('title', ''), multiple=multiple)
        if item:
            if groups:
                item['groups'] = groups
            result[key] = item

    def strings(nodes):
        return [' '.join(el.text_content().split()) for el in nodes]

    fields = page.xpath('//fieldset[@data-sm-q]')
    standard = page.xpath('//*[@id="sm-quiz-list"]')
    summary = page.xpath('//*[@id="summary-quiz"]//*[@data-quiz-list]')
    ch8 = page.xpath('//*[@id="ch8-quiz"]')
    static = page.xpath('//*[@id="sm-quiz"]//div[@class="quiz__q"]')
    feedback = {}
    for script in page.xpath('//script[not(@src) and not(ancestor::template)]'):
        source = script.text or ''
        if static and 'quiz__opts' in source:
            for k, text in re.findall(r'(?m)^\s*(\d+):\s*("(?:[^"\\\r\n]|\\.)*")\s*,?\s*$', source):
                try:
                    feedback[k] = json.loads(text)
                except ValueError:
                    pass
        if 'lda-blind-submit' in source:
            correct = re.search(r'const\s+correct\s*=\s*blind\.pick\s*===\s*(\d+)\s*;', source)
            options = page.xpath('//*[@id="lda-blind-options"]//button[@data-lda-blind]')
            words = strings(page.xpath('//*[@class="lda-blind-words"]/span'))
            if correct and words and all(b.get('data-lda-blind') == str(i) for i, b in enumerate(options)):
                add('lda', 0, '根据表 7-3，哪一项概括了这组共现词？' + '、'.join(words),
                    strings(options), [int(correct[1])], '请对照表 7-3 的人工概括。模型给出共现词，主题名称由研究者归纳。', 's724')
        for match in _BANK.finditer(source):
            try:
                rows = _literal(source, match.end())
            except ValueError:
                continue
            if not isinstance(rows, list) or not 1 <= len(rows) <= 200:
                continue
            for i, row in enumerate(rows):
                if not isinstance(row, dict):
                    continue
                if match[1] == 'Q' and standard:
                    add('quick', i, row.get('q'), row.get('a'), [row.get('c')], row.get('e'), row.get('s') or 'summary')
                elif match[1] == 'quizData' and standard and row.get('a') in ('prediction', 'causal'):
                    add('quick', i, row.get('q'), ['预测问题', '因果问题'], [int(row['a']=='causal')], row.get('why'))
                elif match[1] == 'questions' and summary:
                    add('summary', i, row.get('q'), row.get('opts'), [row.get('a')], row.get('e'))
                elif match[1] == 'QUIZ' and ch8:
                    add('check', i, row.get('q'), row.get('options'), [row.get('answer')], row.get('explain'))
                elif match[1] == 'QUIZ' and fields and len(fields) == len(rows) and 'correct' in row:
                    field = fields[i]
                    opts = field.xpath('.//label/input')
                    if not opts or any(x.get('value') != str(j) for j, x in enumerate(opts)):
                        continue
                    add('form', i, ''.join(field.xpath('./legend/text()')), strings(field.xpath('.//label')),
                        row['correct'], row.get('explain'), row.get('href') or 'summary', opts[0].get('type')=='checkbox')
    for i, field in enumerate(static):
        buttons = field.xpath('.//button[@data-ok]')
        add('static', i, ''.join(field.xpath('./p[@class="quiz__stem"]/text()')), strings(buttons),
            [j for j, b in enumerate(buttons) if b.get('data-ok')=='1'], feedback.get(field.get('data-q')))
    _inline_questions(page, add)
    return result


def site_questions(lesson, storage):
    site = (lesson.get('interactive') or {}).get('wordSite')
    if not storage or not site:
        return {}
    try:
        path = resolve_snapshot_file(storage, site['snapshotId'], site['entry'])
        if path.stat().st_size > 16 * 1024 * 1024:
            return {}
        page = html.fromstring(path.read_text(encoding='utf-8-sig'), parser=html.HTMLParser(no_network=True))
        parents = {child.get('id'): section.get('id') for section in page.xpath('//section[@id][not(ancestor::section)]')
                   for child in section.xpath('.//*[@id]')}
        return _site_questions(page, _locations(lesson, site, {}, parents))
    except (AppError, OSError, ValueError, TypeError, KeyError, AttributeError, etree.Error):
        return {}


def fingerprint(scope, scene, item):
    raw = [scope, scene, item['qid'], item['question'], item['choices'], item['answers'], item['multiple']]
    return sha256(json.dumps(raw, ensure_ascii=True).encode()).hexdigest()


def save_answer(db, actor, body, catalog, graph_for, storage):
    if body.memberId != actor.id:
        raise AppError(409, 'SESSION_CHANGED', '账号已切换，请刷新页面。')
    if body.scope == 'library' and not body.scene and catalog:
        bucket = 'wrong:library'
        bank = graph_questions(catalog.graph.get('nodes', []))
    elif body.scope.startswith('course:') and body.scope.count(':') >= 2:
        _, cid, version = body.scope.split(':', 2)
        course = authorized_course(db, actor, cid, body.scene, version)
        bucket = 'wrong:course:' + cid
        if body.qid.startswith('graph:'):
            bank = graph_questions(n.model_dump() for n in graph_for(course).nodes)
        else:
            from .shenhe import for_course
            bank = for_course(db,course,storage)['bank']
            if body.qid.startswith('site:') and not (course.lesson_json.get('interactive') or {}).get('wordSite'):
                bank = site_questions(course.lesson_json,storage)
    else:
        raise AppError(404, 'NO_SOURCE', '题目来源已不可用。')
    item = bank.get(body.qid)
    if not item:
        raise AppError(404, 'NO_QUESTION', '此题暂不支持自动订正，请返回原课件。')
    token = fingerprint(body.scope, body.scene, item)
    if body.token is not None and body.token != token:
        raise AppError(409, 'QUESTION_CHANGED', '题目已更新，请刷新复习中心。')
    picks = sorted(body.selected)
    if (len(set(picks)) != len(picks) or picks[0] < 0 or picks[-1] >= len(item['choices']) or
            (not item['multiple'] and len(picks) != 1)):
        raise AppError(422, 'BAD_SELECTION', '请检查所选答案。')
    if item.get('groups'):
        split = item['groups'][1]['start']
        if body.token is None and body.qid.startswith('site:audit:') and len(picks) == 1:
            # Live feedback grades each half independently. A correct first
            # choice by itself cannot be treated as an incomplete wrong answer.
            if picks[0] in item['answers']:
                return dict(correct=True, recorded=False, answers=[], explanation='')
        elif len(picks) != 2 or not picks[0] < split <= picks[1]:
            raise AppError(422, 'BAD_SELECTION', '请从每组各选一项。')
    correct = picks == item['answers']
    row = db.get(AcademyMark, (actor.id, bucket, token))
    if row is None and not correct:
        row = AcademyMark(member_id=actor.id, scope=bucket, concept=token, practiced=False)
        db.add(row)
    # A hint may reveal the answer. Only an independent retry from the wrong
    # book carries the current fingerprint and may close a pending mistake.
    if correct and body.token is None:
        return dict(correct=True, recorded=False, answers=item['answers'], explanation=item['explanation'])
    if row:
        # Up to ten choices. Retain the last incorrect selection after correction.
        row.state = 'fixed:' + row.state.split(':')[1] if correct else 'miss:' + ''.join(map(str, picks))
        row.updated_at = utcnow()
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            raise AppError(409, 'ANSWER_CHANGED', '另一个页面刚刚提交了此题，请重试。') from None
    return dict(correct=correct, recorded=row is not None, answers=item['answers'], explanation=item['explanation'])


def collect_mistakes(out, marks, bank, scope, title, scene='', label='', points=None):
    for item in bank.values():
        token = fingerprint(scope, scene, item)
        row = marks.get(token)
        if not row or not re.fullmatch(r'(?:miss|fixed):[0-9]{1,10}', row.state or ''):
            continue
        state, picks = row.state.split(':')
        ids=item.get('concepts') or ([item['node']] if item.get('node') else [])
        linked=[dict(id=code,name=points[code].name) for code in ids if points and code in points]
        out.append(dict(scope=scope, title=title, scene=scene, label=label, token=token,concepts=linked,
                        updated=row.updated_at.isoformat(), corrected=state=='fixed', previous=list(map(int, picks)),
                        **{k:v for k,v in item.items() if k not in ('answers', 'explanation', 'concepts')}))
