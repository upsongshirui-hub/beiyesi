"""新版展示、学科和个人偏好的开发数据；不进入正式前端。"""
DISCIPLINES = [
 ('zhexue','哲学',[('zhexue_jichu','哲学基础'),('luojixue','逻辑学'),('lunjinke','伦理学')]),
 ('jingjixue','经济学',[('jingji_lilun','经济学理论'),('jinrongxue','金融学'),('caizhengxue','财政学'),('guoji_maoyi','国际贸易')]),
 ('faxue','法学',[('falv','法律'),('zhengjinkee','政治学'),('shehuixue','社会学'),('makesi','马克思主义理论')]),
 ('jiaoyuxue','教育学',[('jiaoyu_lilun','教育理论'),('jiaoyu_jishu','教育技术'),('tiyuxue','体育学')]),
 ('wenxue','文学',[('zhongwen','中国语言文学'),('waiyu','外国语言文学'),('xinwen','新闻传播')]),
 ('lishixue','历史学',[('zhongguoshi','中国史'),('shijieshi','世界史'),('kaoguxue','考古学')]),
 ('jinke','理学',[('shuxue','数学'),('wujinke','物理学'),('huaxue','化学'),('shengwuxue','生物学'),('tianwen','天文学'),('dili','地理科学'),('tongjixue','统计学')]),
 ('gongxue','工学',[('rengong_zhineng','人工智能'),('jisuanji','计算机与编程'),('xinxi','电子信息'),('jixie','机械工程'),('jianzhu','建筑与土木'),('cailiao','材料科学'),('nengyuan','能源与环境'),('jiaotong','交通运输')]),
 ('nongxue','农学',[('zuowu','作物与园艺'),('linxue','林学'),('xumu','畜牧与兽医'),('shuichan','水产科学')]),
 ('yixue','医学',[('jichu_yixue','基础医学'),('linchuang','临床医学'),('gonggong_weisheng','公共卫生'),('yaoxue','药学'),('huli','护理学')]),
 ('junshixue','军事学',[('junshi_lilun','军事理论'),('guofang','国防教育')]),
 ('guanjinke','管理学',[('gongshang','工商管理'),('gonggong_guanli','公共管理'),('guanli_kexue','管理科学'),('tushu_dangan','图书情报与档案')]),
 ('yishuxue','艺术学',[('yishu_lilun','艺术理论'),('yinyue','音乐与舞蹈'),('meishu','美术与设计'),('xiju','戏剧与影视')]),
 ('jiaocha','交叉学科',[('shuju_kexue','数据科学'),('renzhi','认知科学'),('shuzi_renwen','数字人文'),('jiaochuang','交叉创新')]),
]
CATALOG = {'revision':'demo-2026-09-20','disciplines':[{'id':i,'name':n,'children':[{'id':ci,'name':cn} for ci,cn in children]} for i,n,children in DISCIPLINES]}
SHOWCASE = [
 {'id':'tansuo','eyebrow':'01 / 看见知识','title':'让抽象的原理，\n成为眼前的风景。','description':'文字、图形与讲解融为一课。\n从读懂一个概念，到看见它如何发生。','visual':'curve'},
 {'id':'dongshou','eyebrow':'02 / 动手理解','title':'每一次尝试，\n都离理解更近。','description':'调节参数，观察变化，验证自己的猜想。\n让好奇心带着你，把知识真正学明白。','visual':'orbit'},
 {'id':'lianjie','eyebrow':'03 / 连接世界','title':'跨越学科边界，\n发现知识的联系。','description':'从科学的规律，到人文的思考。\n在多样的课堂里，找到属于你的探索方向。','visual':'timeline'},
]
DEFAULT_PREFERENCES = {'narrationRate':1,'textSize':'standard','reduceMotion':False}
AVATARS = {'ye','shan','hai','xing'}
