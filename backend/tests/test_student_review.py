"""Personal review: active editions, explicit marks and per-scene reading snapshots."""

from sqlalchemy import select

from app.course_publication import _import_lesson
from app.models import PublishedCourse, TenantMember
from lesson_fixtures import lesson_document
from test_m1 import setup, ok, student, teacher, error
from test_student_course_access import published


def test_review_extension_round_trip_and_isolation(published):
    app, pupil, scene, _ = published
    first = ok(pupil.get('/xueyuan/review'))
    assert first['items'] == [] and first['records'] == []
    assert len(first['explore']) == len({n['id'] for n in first['explore']}) == 12
    node = first['explore'][0]
    assert node['question'] and node['explanation']
    endpoint = '/xueyuan/marks?scope=extension'
    error(pupil.put(endpoint, dict(concept='unknown', state='review')), 422)
    for state in ['review', 'mastered', None]:
        ok(pupil.put(endpoint, dict(concept=node['id'], state=state)))
        data = ok(pupil.get('/xueyuan/review'))
        if state:
            assert [(item['scope'],item['state']) for item in data['items']] == [('extension',state)]
            assert next(n for n in data['explore'] if n['id']==node['id'])['state']==state
        else:
            assert not data['items']
        assert not data['records']
    assert not ok(pupil.get('/courses/linear/progress?scene='+scene))['done']


def test_review_uses_same_graph_preserves_scope_and_filters_inaccessible(published):
    app, pupil, scene, info = published
    doc = lesson_document(scene)
    doc['course']['id']='other'
    doc['course']['scenes']=[scene,'gongkai']
    doc['sections'][0]['blocks'][0]['text']='样本均值是指所有样本数值相加后除以样本数量。'
    with app.state.session_factory() as db:
        _import_lesson(db,db.get(TenantMember,info['member_id']),doc)
        db.commit()
    for course_id, status in [('linear','review'), ('other','mastered')]:
        path='/courses/'+course_id
        node = ok(pupil.write(path+'/graph/points?scene='+scene,dict(name='pandas',explanation='个人案例',anchor='block1')))
        ok(pupil.put('/xueyuan/marks?scope=course:'+course_id+':v1',dict(concept=node['id'],state=status)))
        ok(pupil.write(path+'/progress?scene='+scene,dict(version='v1',resume='block1',completed='section1')))
    ok(pupil.write('/courses/other/progress?scene=gongkai',dict(version='v1',resume='block1')))
    ok(pupil.put('/xueyuan/marks?scope=course:other:v1',dict(concept='ghost',state='review')))
    data=ok(pupil.get('/xueyuan/review'))
    assert {(x['scope'],x['state']) for x in data['items']}=={('course:other:v1','mastered'),('course:linear:v1','review')}
    assert all(x['personal'] and x['anchor']=='block1' for x in data['items'])
    assert len(data['records'])==3 and all(r['section']=='斜率' for r in data['records'])
    assert data['explore'][0]['related']=='pandas'
    with app.state.session_factory() as db:
        db.scalar(select(PublishedCourse).where(PublishedCourse.course_id=='other')).status='withdrawn'
        new=lesson_document(scene);new['version']=new['course']['revision']='v2'
        _import_lesson(db,db.get(TenantMember,info['member_id']),new);db.commit()
    data=ok(pupil.get('/xueyuan/review'))
    assert not data['items'] and not data['records'] and not any(n['related'] for n in data['explore'])


def test_shared_library_review_is_private(setup):
    app, settings, admin, factory = setup
    pupil, _ = student(admin,factory)
    settings.academy_examples=True
    node=ok(pupil.get('/xueyuan/graph'))['nodes'][0]
    ok(pupil.put('/xueyuan/marks?scope=library',dict(concept=node['id'],state='review')))
    result=ok(pupil.get('/xueyuan/review'))
    assert result['items'][0]['scope']=='library' and result['items'][0]['name']==node['name']
    error(admin.get('/xueyuan/review'),403)
    other, _=student(admin,factory,number='000002',name='李同学')
    assert not ok(other.get('/xueyuan/review'))['items']
    settings.academy_examples=False
    assert ok(pupil.get('/xueyuan/review'))['items']==[]


def test_library_mistake_retries_and_no_cross_user_leaks(setup):
    app, settings, admin, factory = setup
    pupil, member = student(admin,factory)
    other, other_id = student(admin,factory,number='000003',name='陈同学')
    settings.academy_examples = True
    node = next(n for n in ok(pupil.get('/xueyuan/graph'))['nodes'] if n['choices'] and n['answer'] is not None)
    endpoint = '/xueyuan/review/answer'
    answer = node['answer']
    wrong = (answer+1) % len(node['choices'])
    body = dict(memberId=member,scope='library',qid='graph:'+node['id'],selected=[answer])
    def mistakes():
        return ok(pupil.get('/xueyuan/review'))['mistakes']
    assert not ok(pupil.write(endpoint,body))['recorded'] and mistakes()==[]
    for invalid in [[],[answer,answer],[answer,wrong],[-1],[True],[99]]:
        error(pupil.write(endpoint,dict(body,selected=invalid)),422)
    error(pupil.write(endpoint,dict(body,memberId=other_id)),409)
    error(pupil.write(endpoint,dict(body,qid='graph:stale')),404)
    error(pupil.put('/xueyuan/marks?scope=wrong:library',dict(concept='ghost',state='mastered')),422)
    for _ in range(2):
        assert not ok(pupil.write(endpoint,dict(body,selected=[wrong])))['correct']
    row, = mistakes()
    assert not row['corrected'] and row['previous']==[wrong] and 'answers' not in row and 'explanation' not in row
    assert not ok(other.get('/xueyuan/review'))['mistakes']
    # Even a correct hint-assisted repeat must not change the wrong choice or
    # its timestamp. Only an independent retry can move it to corrected.
    assert ok(pupil.write(endpoint,body))['correct']
    assert mistakes()==[row]
    error(pupil.write(endpoint,dict(body,token='stale')),409)
    assert ok(pupil.write(endpoint,dict(body,token=row['token'])))['correct']
    assert mistakes()[0]['corrected'] and mistakes()[0]['previous']==[wrong]
    ok(pupil.write(endpoint,dict(body,selected=[wrong])))
    assert not mistakes()[0]['corrected'] and not ok(pupil.get('/xueyuan/review'))['items']
    settings.academy_examples = False
    assert not mistakes()


def test_course_mistake_version_scene_multiselect_and_membership(published,monkeypatch):
    from xueyuan import cuoti, fuxi
    app, pupil, scene, info = published
    member = ok(pupil.get('/auth/me'))['member_id']
    item = cuoti._problem('site:form:0','哪些属于数值？',['2','3','甲'],[0,1],'前两项为数值。',multiple=True)
    for module in (cuoti, fuxi):
        monkeypatch.setattr(module,'site_questions',lambda lesson,storage:{item['qid']:item})
    with app.state.session_factory() as db:
        for cid in ('other','math'):
            doc=lesson_document(scene);doc['course'].update(id=cid,scenes=[scene,'gongkai'])
            _import_lesson(db, db.get(TenantMember,info['member_id']), doc)
        db.commit()
    endpoint='/xueyuan/review/answer'
    def send(**fields):
        return pupil.write(endpoint,dict(dict(memberId=member,scope='course:other:v1',scene=scene,qid=item['qid'],selected=[0]),**fields))
    def mistakes():
        return ok(pupil.get('/xueyuan/review'))['mistakes']
    error(send(scene='banji:unknown'),404)
    error(send(scope='course:other:v0'),409)
    assert not ok(send())['correct'] and not ok(send(selected=[0,1,2]))['correct']
    ok(send(scene='gongkai'));ok(send(scope='course:math:v1'))
    assert len(mistakes())==3 and len({r['token'] for r in mistakes()})==3
    assert ok(send(selected=[1,0]))['correct']
    assert not any(x['corrected'] for x in mistakes())
    token = next(r['token'] for r in mistakes() if r['scene']==scene and r['scope']=='course:other:v1')
    assert ok(send(selected=[1,0],token=token))['correct']
    assert sum(x['corrected'] for x in mistakes())==1
    assert not ok(pupil.get('/xueyuan/review'))['records']
    with app.state.session_factory() as db:
        db.scalar(select(PublishedCourse).where(PublishedCourse.course_id=='math')).status='withdrawn'
        doc=lesson_document(scene);doc['course']['id']='other';doc['version']=doc['course']['revision']='v2'
        _import_lesson(db,db.get(TenantMember,info['member_id']),doc);db.commit()
    assert not mistakes()


def test_question_bank_rejects_expressions_and_malformed_items():
    from lxml import html
    from xueyuan.cuoti import _site_questions
    def parse(rows):
        doc = html.fromstring('<div id="sm-quiz-list"></div><script>const Q = ['+rows+'];</script>')
        return _site_questions(doc,lambda _:None)
    assert not parse('{q:eval("abc"),a:["a","b"],c:0}')
    assert not parse('{q:"prompt",a:["a","b"],c:3}')
    assert parse('{q:"题目",a:["A","B"],c:1,e:"分析"}')['site:quick:0']['answers']==[1]


def test_partial_inline_grade_and_grouped_retry(published, monkeypatch):
    from lxml import html
    from xueyuan import cuoti, fuxi
    app, pupil, scene, info = published
    bank = cuoti._site_questions(html.fromstring("""<section id="game"><script>
      const METHODS = ["查资料","猜测"];
      const JUDGES = ["是","否"];
      const GAME = [{q:"查证引文",method:0,judge:1}];
    </script></section>"""), lambda _: None)
    qid = 'site:audit:0'
    assert bank[qid]['answers'] == [0,3]
    for module in (cuoti, fuxi):
        monkeypatch.setattr(module, 'site_questions', lambda lesson,storage:bank)
    with app.state.session_factory() as db:
        doc = lesson_document(scene)
        doc['course'].update(id='grouped', scenes=[scene])
        _import_lesson(db, db.get(TenantMember,info['member_id']), doc)
        db.commit()
    member = ok(pupil.get('/auth/me'))['member_id']
    def send(picks, **kwargs):
        return pupil.write('/xueyuan/review/answer', dict(memberId=member,scope='course:grouped:v1',
                           scene=scene,qid=qid,selected=picks,**kwargs))
    def mistakes():
        return ok(pupil.get('/xueyuan/review'))['mistakes']
    assert not ok(send([0]))['recorded'] and not mistakes()
    assert ok(send([1]))['recorded']
    row, = mistakes()
    assert row['previous']==[1] and row['groups'][1]['start']==2
    assert ok(send([0,3]))['correct'] and mistakes()==[row]
    error(send([0],token=row['token']),422)
    error(send([0,1],token=row['token']),422)
    assert ok(send([3,0],token=row['token']))['correct'] and mistakes()[0]['corrected']
