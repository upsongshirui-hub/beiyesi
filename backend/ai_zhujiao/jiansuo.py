"""检索整份课件；问题的明确主题优先于当前位置和历史问答。"""
from collections import Counter
from bisect import bisect_left
import math
import re


def compact(value):
    return re.sub(r'\s+', '', value).casefold()


FILLER = re.compile(r'请问|请你|帮我|给我|什么是|是什么|为什么|怎么|如何|哪些|什么|一下|一个|可以|能否|简单一点|简单些|上面的回答|上面的例子|刚才|继续|接着|然后|详细|简单|通俗|例子|回答|讲解|解释|介绍|总结|概括|梳理|比较|联系|区别|关系|本节|本章|课件|这里|这段')
WHOLE_LESSON = re.compile(r'整[份个本门]|全[部篇文课]|所有|各[个章节]|通篇|整体|总体|(?:总结|概括|梳理|概览).{0,6}(?:这份|本|当前)?课件|(?:这份|本|当前)课件.{0,6}(?:讲了什么|讲什么|主要内容|知识点)')
DETAIL = re.compile(r'详细|系统|完整|逐[步段节章]|从头|讲解|推导|总结|概括|梳理')
FOLLOWUP = re.compile(r'再(?:简单|详细|说|讲|解释)|刚才|上面(?:的)?(?:回答|例子)|继续|接着|为什么呢|然后呢|例子呢')
CURRENT_REFERENCE = re.compile(r'这段|这里|当前|眼前|这句话|选中|本节|这一节')


def query_terms(value):
    text = FILLER.sub(' ', value.casefold())
    result = set(re.findall(r'[a-z][a-z0-9_]{1,}', text))
    for word in re.findall(r'[\u3400-\u9fff]+', text):
        result.update(word[index:index + 2] for index in range(len(word) - 1))
    return result


def wants_overview(message):
    return bool(WHOLE_LESSON.search(message))


def wants_detail(message):
    return wants_overview(message) or bool(DETAIL.search(message))


def section_numbers(value):
    number = str(value)
    variants = {number}
    if number.isdecimal() and 0 < int(number) < 100:
        value = int(number)
        digits = '零一二三四五六七八九'
        variants.add(digits[value] if value < 10 else
                     (digits[value // 10] if value >= 20 else '') + '十' +
                     (digits[value % 10] if value % 10 else ''))
        variants.add(str(value))
    return variants


def excerpt(text, terms, limit):
    """返回连续原文，并保留长知识块后半部分命中的主题。"""
    if len(text) <= limit:
        return text
    matches = sorted({match.start() for term in terms for match in re.finditer(re.escape(term), text, re.IGNORECASE)})
    # 取命中最密集的窗口，避免多个无关的开场词遮住后面的关键定义。
    start = max((max(0, position - limit // 4) for position in matches),
                key=lambda offset: bisect_left(matches, offset + limit) - bisect_left(matches, offset), default=0)
    start = min(start, max(0, len(text) - limit))
    return text[start:start + limit]


def retrieve(lesson, question, selection=None):
    blocks = []
    for section in lesson['sections']:
        for block in section['blocks']:
            text = '\n'.join(str(block.get(name, '')) for name in ('title', 'text', 'formula')).strip()
            if text:
                blocks.append({'blockId': block['id'], 'section': section['title'],
                               'sectionId': section['id'], 'text': text})
    if not blocks:
        return []
    query = compact(question.message)
    terms = query_terms(question.message)
    if selection:
        terms |= query_terms(selection)
    documents = [compact(block['section'] + '\n' + block['text']) for block in blocks]
    followup = bool(question.history and not selection and FOLLOWUP.search(question.message)
                    and not CURRENT_REFERENCE.search(question.message))
    # 只有无明确新主题的追问才回看上一问；“这段”始终以新的阅读位置为准。
    if followup and not any(any(term in text for term in terms) for text in documents):
        terms = query_terms(question.history[-1].question)
    frequency = Counter(term for text in documents for term in terms if term in text)
    weights = {term: 1 + math.log((len(blocks) + 1) / (count + 1)) for term, count in frequency.items()}
    named_sections = set()
    for section in lesson['sections']:
        title, number = compact(section['title']), str(section.get('number', ''))
        if (len(title) >= 2 and title in query) or (number and any(
                marker in query for label in section_numbers(number) for marker in (f'第{label}节', f'第{label}章'))):
            named_sections.add(section['id'])
    selection_text = compact(selection) if selection else None
    relevance = [sum(weights[term] for term in weights if term in text)
                 + (8 if block['sectionId'] in named_sections else 0)
                 + (50 if selection_text and selection_text in text else 0)
                 for block, text in zip(blocks, documents)]
    current_section = next((block['sectionId'] for block in blocks if block['blockId'] == question.currentBlock), '')
    context_blocks = {turn.currentBlock for turn in question.history}
    overview = wants_overview(question.message)
    detailed = wants_detail(question.message) or getattr(question, 'mode', 'auto') == 'jiangjie'
    budget, max_blocks = (18000, 24) if overview else (16000, 10) if detailed else (12000, 8)
    ranked = sorted(range(len(blocks)), key=lambda index: (
        relevance[index], blocks[index]['blockId'] == question.currentBlock,
        blocks[index]['blockId'] in context_blocks, blocks[index]['sectionId'] == current_section), reverse=True)
    relevant = [index for index in ranked if relevance[index] > 0]
    if relevant:
        candidates = relevant
    elif followup:
        previous_block = question.history[-1].currentBlock
        candidates = sorted((index for index in ranked if blocks[index]['blockId'] == previous_block
                             or blocks[index]['sectionId'] == current_section),
                            key=lambda index: blocks[index]['blockId'] == previous_block, reverse=True)
    else:
        candidates = [index for index in ranked if blocks[index]['sectionId'] == current_section]
    # 跨章节问题先保留每个相关章节最匹配的知识块；当前位置不会挤掉其它章节。
    representatives, seen_sections = [], set()
    for index in (range(len(blocks)) if overview else candidates):
        section = blocks[index]['sectionId']
        if section not in seen_sections:
            representatives.append(index)
            seen_sections.add(section)
    if overview:
        candidates = list(range(len(blocks)))
        max_blocks = max(max_blocks, len(representatives))
    ordered = list(dict.fromkeys(representatives + candidates))
    per_block = min(2500 if detailed else 1800, max(1 if overview else 400, budget // max(1, len(representatives))))
    selected, size = [], 0
    for index in ordered:
        if len(selected) >= max_blocks or budget - size <= 0:
            break
        block = blocks[index]
        text = excerpt(block['text'], terms, min(per_block, budget - size))
        selected.append({'blockId': block['blockId'], 'section': block['section'], 'text': text})
        size += len(text)
    return selected
