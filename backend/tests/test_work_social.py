"""Site-wide reader interactions (likes, saves, comments) on approved public student works."""
import json

from app.models import TenantMember
from test_m1 import ORIGIN, PREFIX, error, ok, setup, student, teacher  # noqa: F401
from test_student_works import classroom, work


def _publish_sample_work(app, admin, factory):
    instructor, tprofile = teacher(admin, factory, 'lin_social')
    with app.state.session_factory() as db:
        db.get(TenantMember, tprofile['member_id']).display_name = '林老师'
        db.commit()
    pupil, _ = student(admin, factory, '000201', '陈子涵')
    room = classroom(instructor, [pupil], name='金融2401')
    created = ok(pupil.write('/student/works', work(room), key='social-work-1'))
    approved = ok(
        instructor.write(
            f"/teacher/works/{created['id']}/review",
            {'decision': 'approve', 'revision': 1, 'highlight': '思路清晰'},
        )
    )
    return instructor, pupil, created, approved


def test_social_hidden_until_approved_and_after_hide(setup):
    app, _, admin, factory = setup
    instructor, profile = teacher(admin, factory, 'xu_social')
    with app.state.session_factory() as db:
        db.get(TenantMember, profile['member_id']).display_name = '徐老师'
        db.commit()
    pupil, _ = student(admin, factory, '000202', '周佳')
    room = classroom(instructor, [pupil], name='会计2401')
    created = ok(pupil.write('/student/works', work(room), key='social-hidden-1'))

    visitor = factory()
    error(visitor.get(f"/public/gallery/{created['id']}/social"), 404, 'WORK_NOT_FOUND')
    error(
        visitor.http.post(
            f"{PREFIX}/public/gallery/{created['id']}/reactions",
            headers={'Origin': ORIGIN},
            json={'kind': 'like'},
        ),
        404,
        'WORK_NOT_FOUND',
    )

    ok(
        instructor.write(
            f"/teacher/works/{created['id']}/review",
            {'decision': 'approve', 'revision': 1, 'highlight': '结构规范'},
        )
    )
    social = ok(visitor.get(f"/public/gallery/{created['id']}/social"))
    assert social['like_count'] == 0 and social['comment_count'] == 0

    ok(
        instructor.write(
            f"/teacher/works/{created['id']}/review",
            {'decision': 'hide', 'revision': 2},
        )
    )
    error(visitor.get(f"/public/gallery/{created['id']}/social"), 404, 'WORK_NOT_FOUND')


def test_site_wide_reactions_comments_persistence_and_permissions(setup):
    app, _, admin, factory = setup
    instructor, pupil, created, _ = _publish_sample_work(app, admin, factory)
    work_id = created['id']

    visitor_a = factory()
    visitor_b = factory()
    vid_a = 'visitor_token_aaaaaaaa1111'
    vid_b = 'visitor_token_bbbbbbbb2222'

    # Origin enforcement on mutations
    error(
        visitor_a.http.post(
            f"{PREFIX}/public/gallery/{work_id}/reactions",
            headers={'Origin': 'https://evil.example', 'X-Gallery-Visitor': vid_a},
            json={'kind': 'like'},
        ),
        403,
        'ORIGIN_REJECTED',
    )

    # Visitor A likes & saves
    r1 = ok(
        visitor_a.http.post(
            f"{PREFIX}/public/gallery/{work_id}/reactions",
            headers={'Origin': ORIGIN, 'X-Gallery-Visitor': vid_a},
            json={'kind': 'like'},
        )
    )
    assert r1['liked'] is True and r1['like_count'] == 1 and r1['save_count'] == 0

    r2 = ok(
        visitor_a.http.post(
            f"{PREFIX}/public/gallery/{work_id}/reactions",
            headers={'Origin': ORIGIN, 'X-Gallery-Visitor': vid_a},
            json={'kind': 'save'},
        )
    )
    assert r2['liked'] is True and r2['saved'] is True and r2['save_count'] == 1

    # Visitor A posts comment
    c_resp = visitor_a.http.post(
        f"{PREFIX}/public/gallery/{work_id}/comments",
        headers={'Origin': ORIGIN, 'X-Gallery-Visitor': vid_a},
        json={'content': '第三部分的图表很直观', 'author_name': '热心读者'},
    )
    assert c_resp.status_code == 201, c_resp.text
    c_data = c_resp.json()
    comment_id = c_data['comment']['id']
    assert c_data['comment_count'] == 1
    assert c_data['comment']['author_name'] == '热心读者'
    assert c_data['comment']['can_delete'] is True

    # Duplicate comment within 60s from same client rejected cleanly
    dup_resp = visitor_a.http.post(
        f"{PREFIX}/public/gallery/{work_id}/comments",
        headers={'Origin': ORIGIN, 'X-Gallery-Visitor': vid_a},
        json={'content': '第三部分的图表很直观', 'author_name': '热心读者'},
    )
    error(dup_resp, 409, 'DUPLICATE_COMMENT')

    # Logged-in student posts comment: displays surname + 同学, never full name or student number
    s_resp = pupil.http.post(
        f"{PREFIX}/public/gallery/{work_id}/comments",
        headers={'Origin': ORIGIN},
        json={'content': '谢谢大家阅读指正！', 'author_name': ''},
    )
    assert s_resp.status_code == 201, s_resp.text
    s_data = s_resp.json()
    assert s_data['comment']['author_name'] == '陈同学'
    assert s_data['comment']['author_role'] == 'student'
    assert '陈子涵' not in json.dumps(s_data, ensure_ascii=False)
    assert '000201' not in json.dumps(s_data, ensure_ascii=False)

    # Independent Visitor B sees site-wide counts and both comments, cannot delete A's comment
    gallery_items = ok(visitor_b.get('/public/gallery'))['items']
    assert gallery_items[0]['social'] == {'likes': 1, 'saves': 1, 'comments': 2}

    social_b = ok(
        visitor_b.http.get(
            f"{PREFIX}/public/gallery/{work_id}/social",
            headers={'X-Gallery-Visitor': vid_b},
        )
    )
    assert social_b['like_count'] == 1 and social_b['save_count'] == 1 and social_b['comment_count'] == 2
    assert social_b['liked'] is False and social_b['saved'] is False
    assert all(c['can_delete'] is False for c in social_b['comments'])

    error(
        visitor_b.http.delete(
            f"{PREFIX}/public/gallery/{work_id}/comments/{comment_id}",
            headers={'Origin': ORIGIN, 'X-Gallery-Visitor': vid_b},
        ),
        403,
        'COMMENT_DELETE_FORBIDDEN',
    )

    # Visitor A can delete their own comment
    del_a = ok(
        visitor_a.http.delete(
            f"{PREFIX}/public/gallery/{work_id}/comments/{comment_id}",
            headers={'Origin': ORIGIN, 'X-Gallery-Visitor': vid_a},
        )
    )
    assert del_a['deleted'] is True and del_a['comment_count'] == 1

    # Teacher can moderate (delete) remaining comment
    student_comment_id = s_data['comment']['id']
    del_t = ok(
        instructor.http.delete(
            f"{PREFIX}/public/gallery/{work_id}/comments/{student_comment_id}",
            headers={'Origin': ORIGIN},
        )
    )
    assert del_t['deleted'] is True and del_t['comment_count'] == 0

    # Toggle like off returns count to 0
    unlike = ok(
        visitor_a.http.post(
            f"{PREFIX}/public/gallery/{work_id}/reactions",
            headers={'Origin': ORIGIN, 'X-Gallery-Visitor': vid_a},
            json={'kind': 'like'},
        )
    )
    assert unlike['liked'] is False and unlike['like_count'] == 0


def test_social_validation_and_rate_limit(setup):
    app, _, admin, factory = setup
    _, _, created, _ = _publish_sample_work(app, admin, factory)
    work_id = created['id']
    visitor = factory()

    error(
        visitor.http.post(
            f"{PREFIX}/public/gallery/{work_id}/comments",
            headers={'Origin': ORIGIN, 'X-Gallery-Visitor': 'visitor_val_11112222'},
            json={'content': '   '},
        ),
        422,
        'INVALID_SOCIAL_INPUT',
    )
    error(
        visitor.http.post(
            f"{PREFIX}/public/gallery/{work_id}/comments",
            headers={'Origin': ORIGIN, 'X-Gallery-Visitor': 'visitor_val_11112222'},
            json={'content': '正常内容\x00注入'},
        ),
        422,
        'INVALID_SOCIAL_INPUT',
    )

    # Exceed comment rate limit (15 / 10min)
    for i in range(15):
        resp = visitor.http.post(
            f"{PREFIX}/public/gallery/{work_id}/comments",
            headers={'Origin': ORIGIN, 'X-Gallery-Visitor': 'visitor_rate_33334444'},
            json={'content': f'测试评论 {i}'},
        )
        assert resp.status_code == 201, resp.text
    limited = visitor.http.post(
        f"{PREFIX}/public/gallery/{work_id}/comments",
        headers={'Origin': ORIGIN, 'X-Gallery-Visitor': 'visitor_rate_33334444'},
        json={'content': '第 16 条评论'},
    )
    error(limited, 429, 'SOCIAL_RATE_LIMITED')
