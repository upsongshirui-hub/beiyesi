"""Export a clearly labeled, deterministic component gallery (no model calls)."""
from pathlib import Path
from types import SimpleNamespace
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
from app.lesson_export import export_html
from app.qmd import QmdBlock, QmdDocument


def main():
    titles = ['时间序列预测实验', '拖动样本点观察回归', '输入文本观察分词路径', 'SIR 传播机制实验']
    blocks = [QmdBlock(block_id=f'lab_{i}', block_type='heading', heading_level=2, content=t,
                       source_anchor=['component-fixture'], source_hash='0' * 64) for i, t in enumerate(titles)]
    dictionary = {'央行': 800, '宣布': 500, '下调': 400, '存款': 250, '准备': 300, '金率': 50,
                  '准备金': 200, '以': 2000, '稳定': 500, '市场': 800, '预期': 600,
                  '研究': 100, '研究生': 500, '生命': 200, '命': 10, '起源': 150,
                  '风险': 400, '下降': 450, '增长': 400, '亏损': 400, '公司': 900, '业绩': 600, '改善': 400}
    resources = [
        {'type': 'experiment', 'template_id': 'forecast-lab-v1',
         'title': '输入销量，比较预测、平滑与响应滞后',
         'params': {'values': [20, 24, 18, 28, 22, 30, 26, 34, 28, 36, 32, 40], 'window': 3, 'alpha': .3,
                    'horizon': 6, 'method': 'sma', 'presets': [
                        {'label': '稳定序列', 'values': [20, 21, 19, 20, 22, 18, 21, 20]},
                        {'label': '突然上升', 'values': [20, 20, 20, 20, 20, 40, 40, 40]}]}},
        {'type': 'experiment', 'template_id': 'regression-lab-v1', 'title': '拖动数据点，观察拟合与残差',
         'params': {'x': [1, 2, 3, 4, 5, 6], 'y': [3, 4, 7, 8, 11, 12], 'presets': [
             {'label': '强正相关', 'x': [1, 2, 3, 4, 5, 6], 'y': [3, 5, 7, 9, 11, 13]},
             {'label': '加入离群点', 'x': [1, 2, 3, 4, 5, 6], 'y': [3, 5, 7, 9, 11, 2]}]}},
        {'type': 'interactive_content', 'template_id': 'text-analysis-lab-v1',
         'title': '分词实验室：DAG 最优路径与词典贡献',
         'params': {'text': '央行宣布下调存款准备金率以稳定市场预期', 'dictionary': dictionary,
                    'custom_dictionary': {'存款准备金率': 5000, '研究生命': 3000},
                    'positive_words': ['稳定', '增长', '改善'], 'negative_words': ['风险', '亏损'], 'stopwords': ['以'],
                    'presets': [{'label': '政策句', 'text': '央行宣布下调存款准备金率以稳定市场预期'},
                                {'label': '歧义句', 'text': '研究生命起源'},
                                {'label': '正向文本', 'text': '公司业绩增长改善'},
                                {'label': '负向文本', 'text': '公司亏损风险增长'}]}},
        {'type': 'interactive_content', 'template_id': 'sir-v1', 'title': 'SIR 传播模拟：参数、峰值与阈值',
         'params': {'population': 10000, 'initial_infected': 10, 'beta': .54, 'gamma': .48, 'days': 60}},
    ]
    for i, resource in enumerate(resources):
        resource.update(id=f'fixture_{i}', source_block_id=f'lab_{i}', template_version='1', origin='template',
                        status='candidate', description='组件验收使用教学模拟数据。调整输入后由浏览器实际计算，结果不代表现实观测。')
    qmd = QmdDocument(source_document_version='0' * 64, chapter_title='交互组件验收 · 算法与输入联动',
                      blocks=blocks, learning_objectives=['修改输入，观察算法与中间过程', '此页是组件验收，非教材 AI 生成结果'])
    source = SimpleNamespace(source_document_id='component-fixture', filename='组件验收', model_dump=lambda **kwargs: {})
    item = {'source': source, 'qmd': qmd, 'resources': {'resources': resources}, 'path': 'component-fixture.docx', 'dry_run': True}
    output = ROOT / 'artifacts/interaction-labs-20260925/gallery.html'
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(export_html(item), encoding='utf-8')
    print('Exported component gallery; no model requests.')


if __name__ == '__main__':
    main()
