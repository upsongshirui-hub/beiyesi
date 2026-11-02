"""开发教材与题库。仅供独立模拟服务使用，不进入学生端源码或构建包。"""
from copy import deepcopy

COURSES = [
    dict(id="huigui", subject="机器学习基础", title="第 3 章 · 线性回归", subtitle="从数据中，找到那条最合适的线", teacher="张老师", category="人工智能", disciplineId="gongxue", categoryId="rengong_zhineng", level="基础", cover="regression", duration=45, points=5, learners=128, description="让抽象的公式变成看得见的变化。从一组真实的观测出发，通过调节参数、观察残差，理解模型如何从数据中学习。", goals=["理解线性模型中斜率与截距的含义", "观察残差，解释最小二乘法", "动手拟合数据并分析模型误差"], scenes=["banji:jike2401","gongkai"], download=True, revision="v1.0"),
    dict(id="shujufenxi", subject="Python 数据分析", title="第 2 章 · 数据与拟合", subtitle="把数据变成可以解释的结果", teacher="李老师", category="编程实践", disciplineId="gongxue", categoryId="jisuanji", level="入门", cover="python", duration=35, points=5, learners=86, description="从散点图到简单拟合，在参数实验中理解数据、预测与误差之间的联系。", goals=["阅读散点图中的变化趋势", "用模型生成预测", "理解均方误差的计算"], scenes=["gongkai"], download=False, revision="v1.0"),
    dict(id="tongji", subject="概率与统计", title="第 5 章 · 相关与回归", subtitle="在变化之中，看见数据的关系", teacher="王老师", category="数学基础", disciplineId="jinke", categoryId="tongjixue", level="基础", cover="statistics", duration=40, points=5, learners=96, description="通过线性回归认识变量关系，用残差理解观测与预测的差异，并辨别相关和因果。", goals=["描述两个变量的线性趋势", "比较不同拟合结果", "认识相关关系的解释边界"], scenes=["gongkai"], download=False, revision="v1.0"),
]
CLASSES = [dict(id="jike2401",name="计算机科学 2401 班",teacher="张老师",members=42,courses=["huigui"],term="2026 — 2027 秋季学期"),dict(id="shuju2402",name="数据科学 2402 班",teacher="李老师",members=36,courses=["shujufenxi"],term="2026 — 2027 秋季学期")]
POINTS = [[0.5,1.8],[1,2.1],[1.5,2.6],[2,3.9],[2.5,3.7],[3,4.9],[3.5,4.6],[4,6.1],[4.5,6.4],[5,6.6]]
TEMPLATE = "import numpy as np\n\nx = np.array([0.5, 1, 1.5, 2, 2.5, 3, 3.5, 4, 4.5, 5])\ny = np.array([1.8, 2.1, 2.6, 3.9, 3.7, 4.9, 4.6, 6.1, 6.4, 6.6])\nw, b = 1.20, 0.80\ny_hat = w * x + b\nmse = np.mean((y - y_hat) ** 2)\nprint(f'均方误差：{mse:.4f}')"
SECTIONS = [
    dict(id="daoru",number="01",title="从一个问题开始",summary="为什么需要一条拟合直线？",minutes=5,blocks=[dict(id="daoru-wen",type="text",text="如果知道一位同学的学习时长，能否估计他在练习中的表现？我们把观测画成散点，寻找一种简洁的关系来描述整体趋势。模型提供的是基于数据的估计，不是对个人的确定判断。"),dict(id="daoru-ti",type="callout",title="带着问题学习",text="在图中想象一条直线：它需要经过每一个点吗？当数据存在波动时，我们该怎样定义一条线的好坏？")]),
    dict(id="xianxing",number="3.1",title="认识线性关系",summary="两个参数，决定一条直线",minutes=7,blocks=[dict(id="xianxing-wen",type="text",text="线性模型用斜率和截距描述输入与预测值之间的关系。斜率决定输入增加一个单位时预测值的变化，截距是输入为零时的预测值。"),dict(id="xianxing-gongshi",type="formula",formula="\\hat{y} = wx + b",text="预测值等于斜率乘以输入，再加上截距。这里的 w 是斜率，b 是截距。"),dict(id="xianxing-ti",type="callout",title="先建立直觉",text="只改变斜率，直线会旋转；只改变截距，直线会平行移动。接下来试着用两个滑块观察它们的作用。")]),
    dict(id="zuixiao",number="3.2",title="最小二乘法",summary="找到最贴近数据的那条线",minutes=12,blocks=[dict(id="zuixiao-wen",type="text",text="一条直线很难经过所有观测点。残差是观测值与预测值之差，它沿纵坐标方向度量。最小二乘法寻找一组参数，使所有残差的平方和最小。"),dict(id="zuixiao-gongshi",type="formula",formula="\\hat{y} = wx + b \\qquad e_i = y_i - \\hat{y}_i",text="每个点的残差，是它的观测值减去模型的预测值。残差可以为正，也可以为负。"),dict(id="zuixiao-shiyan",type="experiment",title="让直线靠近数据",text="调节斜率与截距，观察拟合直线的变化。进入实验后，可以运行计算、比较均方误差，并把本次结果附给助教。"),dict(id="zuixiao-shipin",type="video",title="用动画理解拟合",text="这段预制短片演示拟合直线随参数变化的过程。",url="/api/media/huigui.webm"),dict(id="zuixiao-ti",type="callout",title="为什么要将残差平方？",text="正负残差相加可能相互抵消。平方使它们都贡献非负值，也让较大的偏差获得更大的权重。平方和最小，并不意味着每个点的误差都同时最小。")]),
    dict(id="wucha",number="3.3",title="理解模型误差",summary="结果变好了，意味着什么？",minutes=8,blocks=[dict(id="wucha-wen",type="text",text="均方误差是残差平方的平均值。比较同一批数据上的两个模型时，较小的均方误差表示它们对这批数据的拟合更接近，但不能据此保证对新数据也同样准确。"),dict(id="wucha-gongshi",type="formula",formula="\\operatorname{MSE}=\\frac{1}{n}\\sum_{i=1}^{n}(y_i-\\hat{y}_i)^2",text="均方误差等于每个观测值与预测值之差的平方相加，再除以观测个数。"),dict(id="wucha-ti",type="callout",title="谨慎解释数据",text="较大的残差提示我们进一步检查模型与数据。它不自动说明某个样本是错误的，也不是直接删除观测值的理由。相关关系本身不能证明因果关系。")]),
    dict(id="xiaojie",number="3.4",title="把知识连起来",summary="用自己的话解释一次拟合",minutes=5,blocks=[dict(id="xiaojie-wen",type="text",text="现在你可以用输入、参数、预测和残差描述一次拟合了。回到实验，先作出预测，再改变一个参数，比较结果，最后用教材里的概念解释观察到的变化。"),dict(id="xiaojie-ti",type="callout",title="准备完成本章",text="完成配套实验，并作答本章的选择题和思考题。提交前可以继续修改；两部分全部完成并最终提交后，将开放参考答案与解析。思考题用于整理理解，不作自动评分。")]),
]

def lesson(course):
    return dict(course=course,sections=deepcopy(SECTIONS),version=course['revision'],source=dict(title=course['subject']+' · 本章讲义',page=8),experiment=dict(id='xianxing-nihe',title='调整一条线，观察误差怎样变化',points=POINTS,datasetId='guance-v1',template=TEMPLATE))

CONCEPTS = [
 ('在线性模型中，斜率 w 描述什么？',['输入为零时的预测值','输入增加一个单位时预测值的变化','样本数量','所有残差的总和'],['B'],'斜率表示输入每变化一个单位，预测值对应的变化。','xianxing'),
 ('截距 b 对应哪一个量？',['输入为零时的预测值','所有点的平均残差','直线与纵轴的夹角','数据的个数'],['A'],'将 x=0 代入预测公式，得到预测值 b。','xianxing'),
 ('残差应如何计算？',['观测值减去预测值','预测值乘以观测值','横坐标减去纵坐标','斜率减去截距'],['A'],'本章使用 e=y−ŷ 定义残差。','zuixiao'),
 ('最小二乘法最小化的是什么？',['参数个数','残差绝对值中的最大值','残差的平方和','所有预测值的和'],['C'],'最小二乘法的目标是残差平方和最小。','zuixiao'),
 ('为什么不直接最小化残差之和？',['计算太慢','正负残差可能抵消','残差不能相加','残差总为正'],['B'],'正负残差会相互抵消，不能可靠反映整体拟合误差。','zuixiao'),
 ('均方误差 MSE 是什么？',['残差平方的平均值','残差之和','残差绝对值的最大值','预测值的平均数'],['A'],'先对每个残差平方，再对样本取平均。','wucha'),
 ('其他条件相同，只增大截距会怎样？',['直线平行上移','直线平行下移','斜率变大','所有残差一定减小'],['A'],'所有预测值增加相同的量，斜率保持不变。','xianxing'),
 ('训练数据上的误差更小，是否保证新数据预测更好？',['保证','不保证','说明所有点都在直线上','说明没有噪声'],['B'],'对已有数据的拟合不能直接保证对新数据的预测。','wucha'),
 ('发现一个较大的残差，合理的下一步是什么？',['立即删除该样本','直接认定数据造假','结合资料检查数据与模型','忽略所有其他样本'],['C'],'残差较大是检查线索，不是自动删除数据的依据。','wucha'),
 ('当每个预测值都等于观测值时，MSE 为多少？',['−1','0','1','样本数'],['B'],'全部残差为零，因此它们平方的平均值也是零。','wucha'),
 ('以下哪些表述正确？',['残差可以为正','残差可以为负','残差平方可能为负','残差可以为零'],['A','B','D'],'残差有正、负、零三种可能，其平方始终非负。','zuixiao'),
 ('对同一批数据比较 MSE 时，应保持哪些条件清楚？',['数据和目标变量一致','明确所比较的预测值','任意修改观测值使结果变好','记录使用的参数'],['A','B','D'],'可比较的结果需要明确一致的数据依据和对应参数。','wucha'),
 ('线性相关关系本身能证明因果关系吗？',['能','不能','仅当点很多时能','只要斜率为正就能'],['B'],'相关描述共同变化，不能单独证明因果关系。','wucha'),
 ('本章普通最小二乘法中的残差沿哪个方向度量？',['纵坐标方向','沿拟合直线方向','横坐标方向','直线的最短法向距离'],['A'],'残差在相同 x 处比较观测 y 和预测 y，沿纵坐标方向。','zuixiao'),
 ('增大斜率是否必然让所有点的误差减小？',['必然','不一定','与截距完全无关','会使所有残差为零'],['B'],'不同位置的观测点会产生不同变化，需要实际比较。','zuixiao'),
]
QUESTIONS = []
for i,(text,options,correct,explanation,point) in enumerate(CONCEPTS):
    QUESTIONS.append(dict(id=f'q{i+1}',text=text,type='multiple' if len(correct)>1 else 'single',options=[dict(id=chr(65+j),text=o) for j,o in enumerate(options)],correct=correct,explanation=explanation,point=point))
for i in range(15):
    x=i+1; w=(i%3)+1; b=i%4; predicted=w*x+b
    if i<8:
        text=f'模型的斜率为 {w}、截距为 {b}。输入 x={x} 时，预测值是多少？'; correct=predicted; point='xianxing'; explanation=f'代入 ŷ=wx+b，得到 {w}×{x}+{b}={predicted}。'
    else:
        y=predicted+(i-6); correct=y-predicted; point='zuixiao'; text=f'观测值为 {y}，模型预测值为 {predicted}。该点的残差是多少？'; explanation=f'残差等于观测值减去预测值：{y}−{predicted}={correct}。'
    answers=[correct+2,correct-1,correct,correct+1]; shift=i%4; answers=answers[shift:]+answers[:shift]
    QUESTIONS.append(dict(id=f'q{i+16}',text=text,type='single',options=[dict(id=chr(65+j),text=str(a)) for j,a in enumerate(answers)],correct=[chr(65+answers.index(correct))],explanation=explanation,point=point))
THINKING = [
 dict(id='s1',text='用自己的话解释斜率与截距，并给出一个生活中的例子。',hint='从输入变化与预测值变化的关系出发。',point='xianxing',reference='斜率表示输入每增加一个单位时预测值的变化，截距表示输入为零时的预测值。例子应说明变量及其单位，同时注意外推的限制。'),
 dict(id='s2',text='为什么最小二乘法使用残差平方和，而不直接使用残差之和？',hint='考虑正负残差是否会相互抵消。',point='zuixiao',reference='正负残差可能相互抵消。平方使每个残差贡献非负值，并对大偏差施加更大权重；也应认识它对大残差较敏感。'),
 dict(id='s3',text='描述一次实验：改变了哪个参数，观察到了什么，如何解释？',hint='可以参考你保存的实验结果。',point='zuixiao',reference='说明参数变化前后数值，比较直线、残差和MSE，解释观察到的关系；实验记录是解释依据，不要求预设结论。'),
 dict(id='s4',text='当某个观测的残差很大时，可以立即删除它吗？为什么？',hint='区分检查线索与确定结论。',point='wucha',reference='不能仅凭大残差删除。应检查采集质量、样本背景和模型假设，必要时咨询教师，并记录处理依据。'),
 dict(id='s5',text='已有数据上误差很小，为什么仍需谨慎对待新数据的预测？',hint='思考数据范围、噪声和模型适用条件。',point='wucha',reference='模型可能只适合当前数据，新的输入范围或数据规律可能不同。需要区分拟合效果与对新数据的预测能力，避免把相关当作因果。'),
]
