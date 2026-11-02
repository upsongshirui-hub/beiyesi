"""发布课件、学习进度与 AI 助教测试共用的最小课件。"""


def lesson_document(scene='gongkai'):
    return dict(course=dict(id='linear', subject='数学', title='线性关系', subtitle='', teacher='', category='数学',
        level='基础', cover='regression', duration=10, points=1, learners=0, description='直线的变化', goals=[],
        scenes=[scene], sceneLabels={}, download=False, revision='v1'), version='v1',
        source=dict(title='教师课件', page=1),
        sections=[dict(id='section1', number='1', title='斜率', summary='', minutes=3,
            blocks=[dict(id='block1', type='text', text='斜率表示输入每增加一单位时输出的变化量。')])],
        experiment=dict(id='experiment1', title='直线', points=[[0, 0], [1, 1]], datasetId='data1', template=''))
