"""Teacher reading and assessment analytics, scoped exactly like the student player."""
from collections import defaultdict

from sqlalchemy import and_, or_, select

from .core import AppError
from .models import (AssessmentSubmission, ClassroomMember, PublishedAssessmentItem,
                     PublishedCourse, ReadingProgress, TenantMember, utcnow)


def percentage(done, total):
    # Match Math.round in the student UI, including 1/8 -> 13%.
    return (done * 200 + total) // (total * 2) if total else 0


def _accuracy(correct, total):
    return percentage(correct, total) if total else None


def _has_assessment_items(db, actor, courses, section_id=None):
    clauses = [and_(PublishedAssessmentItem.course_id == course.course_id,
                    PublishedAssessmentItem.version == course.version) for course in courses]
    if not clauses:
        return False
    statement = select(PublishedAssessmentItem.id).where(
        PublishedAssessmentItem.tenant_id == actor.tenant_id, or_(*clauses))
    if section_id:
        statement = statement.where(PublishedAssessmentItem.section_id == section_id)
    return db.scalar(statement.limit(1)) is not None


def classroom_learning_analytics(db, actor, classroom, course_id=None, section_id=None):
    scene = f'banji:{classroom.id}'
    memberships = list(db.execute(
        select(ClassroomMember, TenantMember).join(TenantMember,
            (TenantMember.id == ClassroomMember.member_id) &
            (TenantMember.tenant_id == ClassroomMember.tenant_id))
        .where(ClassroomMember.tenant_id == actor.tenant_id,
               ClassroomMember.classroom_id == classroom.id,
               ClassroomMember.status == 'active')
        .order_by(ClassroomMember.joined_at, ClassroomMember.id)
    ))
    available = [course for course in db.scalars(select(PublishedCourse).where(
        PublishedCourse.tenant_id == actor.tenant_id,
        PublishedCourse.teacher_member_id == actor.id,
        PublishedCourse.status == 'published',
    ).order_by(PublishedCourse.updated_at.desc(), PublishedCourse.course_id))
        if scene in course.lesson_json.get('course', {}).get('scenes', [])]
    courses = [course for course in available if not course_id or course.course_id == course_id]
    if course_id and not courses:
        raise AppError(404, 'ANALYTICS_COURSE_NOT_FOUND', '课程已撤回或未发布到当前班级，请重新选择。')
    if section_id and (not course_id or not any(
        section['id'] == section_id for section in courses[0].lesson_json.get('sections', [])
    )):
        raise AppError(404, 'ANALYTICS_SECTION_NOT_FOUND', '小节不属于当前课程版本，请重新选择。')

    member_ids = [student.id for _, student in memberships]
    versions = {course.course_id: course.version for course in courses}
    records, historical = {}, set()
    if member_ids and versions:
        # Other classrooms and public reading are independent student contexts.
        for record in db.scalars(select(ReadingProgress).where(
            ReadingProgress.tenant_id == actor.tenant_id,
            ReadingProgress.member_id.in_(member_ids),
            ReadingProgress.course_id.in_(versions),
            ReadingProgress.scene == scene,
        )):
            key = (record.member_id, record.course_id)
            if record.version == versions[record.course_id]:
                records[key] = record
            else:
                historical.add(key)

    rows = []
    distribution = {}
    for course in courses:
        for section in course.lesson_json.get('sections', []):
            if not section_id or section['id'] == section_id:
                distribution[(course.course_id, section['id'])] = dict(
                    course_id=course.course_id, course_title=course.lesson_json['course']['title'],
                    section_id=section['id'], title=section['title'], number=section.get('number', ''),
                    completed=0, total=len(memberships), percent=0)
    for membership, student in memberships:
        summaries = []
        for course in courses:
            sections = course.lesson_json.get('sections', [])
            key = (student.id, course.course_id)
            record = records.get(key)
            completed_ids = set(record.completed_json or []) if record else set()
            resume = record.resume if record else ''
            current_section = next((section for section in sections
                if any(block['id'] == resume for block in section.get('blocks', []))), None)
            # A position is overwritten on every move. It isn't a visit log, and
            # neither course timestamp is a completion time for some other section.
            if section_id and (not current_section or current_section['id'] != section_id):
                current_section, resume = None, ''
            refreshed = record and (not section_id or current_section)
            details = [dict(id=section['id'], title=section['title'], number=section.get('number', ''),
                            completed=section['id'] in completed_ids)
                       for section in sections if not section_id or section['id'] == section_id]
            for detail in details:
                distribution[(course.course_id, detail['id'])]['completed'] += int(detail['completed'])
            done, total = sum(item['completed'] for item in details), len(details)
            summaries.append(dict(
                course_id=course.course_id, title=course.lesson_json['course']['title'],
                version=course.version, completed=done, total=total, percent=percentage(done, total),
                resume=resume, current_section=current_section['title'] if current_section else '',
                current_section_id=current_section['id'] if current_section else '',
                updated_at=record.updated_at.isoformat() if refreshed else '',
                first_record_at=record.created_at.isoformat() if record and not section_id else '',
                has_previous_version=key in historical, sections=details))
        done, total = sum(item['completed'] for item in summaries), sum(item['total'] for item in summaries)
        latest = max((item for item in summaries if item['updated_at']),
                     key=lambda item: item['updated_at'], default={})
        first = min((item['first_record_at'] for item in summaries if item['first_record_at']), default='')
        # With a section filter, activity elsewhere must not count as starting this section.
        started = any(item['completed'] or (item['updated_at'] and (
            not section_id or item['current_section_id'] == section_id)) for item in summaries)
        rows.append(dict(
            member_id=student.id, display_name=student.display_name, student_number=student.student_number,
            joined_at=membership.joined_at.isoformat(), completed=done, total=total,
            percent=percentage(done, total), started=bool(started), first_record_at=first,
            resume=latest.get('resume', ''), current_section=latest.get('current_section', ''),
            current_course=latest.get('title', ''), updated_at=latest.get('updated_at', ''),
            has_previous_version=any(item['has_previous_version'] for item in summaries), courses=summaries))

    done, total = sum(row['completed'] for row in rows), sum(row['total'] for row in rows)
    for item in distribution.values():
        item['percent'] = percentage(item['completed'], item['total'])
    return dict(
        classroom=dict(id=classroom.id, name=classroom.name, term=classroom.term),
        selection=dict(course_id=course_id or '', section_id=section_id or ''),
        # Keep the full catalog when filtering so the UI can switch to another course.
        courses=[dict(id=course.course_id, title=course.lesson_json['course']['title'], version=course.version,
                      sections=[dict(id=section['id'], title=section['title'], number=section.get('number', ''))
                                for section in course.lesson_json.get('sections', [])]) for course in available],
        summary=dict(members=len(rows), active_learners=sum(row['started'] for row in rows),
                     finished_learners=sum(row['total'] > 0 and row['completed'] == row['total'] for row in rows),
                     completed_sections=done, total_sections=total,
                     content_completion_rate=percentage(done, total) if total else None,
                     last_activity_at=max((row['updated_at'] for row in rows), default='')),
        sections=list(distribution.values()), items=rows, checked_at=utcnow().isoformat(),
        capabilities=dict(reading=True,
                          assessments=_has_assessment_items(db, actor, courses, section_id),
                          experiments=False))


def classroom_assessment_analytics(db, actor, classroom, course_id=None, section_id=None,
                                   knowledge_point=None):
    """Teacher-only, per-question assessment evidence with explicit denominators."""

    scene = f'banji:{classroom.id}'
    memberships = list(db.execute(
        select(ClassroomMember, TenantMember).join(TenantMember,
            (TenantMember.id == ClassroomMember.member_id) &
            (TenantMember.tenant_id == ClassroomMember.tenant_id))
        .where(ClassroomMember.tenant_id == actor.tenant_id,
               ClassroomMember.classroom_id == classroom.id,
               ClassroomMember.status == 'active')
        .order_by(ClassroomMember.joined_at, ClassroomMember.id)
    ))
    available = [course for course in db.scalars(select(PublishedCourse).where(
        PublishedCourse.tenant_id == actor.tenant_id,
        PublishedCourse.teacher_member_id == actor.id,
        PublishedCourse.status == 'published',
    ).order_by(PublishedCourse.updated_at.desc(), PublishedCourse.course_id))
        if scene in course.lesson_json.get('course', {}).get('scenes', [])]
    courses = [course for course in available if not course_id or course.course_id == course_id]
    if course_id and not courses:
        raise AppError(404, 'ANALYTICS_COURSE_NOT_FOUND', '课程已撤回或未发布到当前班级，请重新选择。')
    if section_id and (not course_id or not any(
        section['id'] == section_id for section in courses[0].lesson_json.get('sections', [])
    )):
        raise AppError(404, 'ANALYTICS_SECTION_NOT_FOUND', '小节不属于当前课程版本，请重新选择。')

    versions = {course.course_id: course.version for course in courses}
    titles = {course.course_id: course.lesson_json.get('course', {}).get('title', '')
              for course in courses}
    course_order = {course.course_id: index for index, course in enumerate(courses)}
    section_orders = {
        course.course_id: {str(section['id']): index
                           for index, section in enumerate(course.lesson_json.get('sections', []))}
        for course in courses
    }
    bank = []
    if courses:
        clauses = [and_(PublishedAssessmentItem.course_id == course.course_id,
                        PublishedAssessmentItem.version == course.version) for course in courses]
        bank = list(db.scalars(select(PublishedAssessmentItem).where(
            PublishedAssessmentItem.tenant_id == actor.tenant_id, or_(*clauses))))
    bank_by_course = defaultdict(list)
    for item in bank:
        bank_by_course[item.course_id].append(item)
    covered, uncovered = [], []
    for course in courses:
        entry = dict(id=course.course_id, title=titles[course.course_id], version=course.version)
        (covered if bank_by_course[course.course_id] else uncovered).append(entry)

    effective = [item for item in bank
                 if (not section_id or item.section_id == section_id)
                 and (not knowledge_point or item.knowledge_point == knowledge_point)]
    effective.sort(key=lambda item: (
        course_order.get(item.course_id, 10 ** 9),
        section_orders.get(item.course_id, {}).get(item.section_id, 10 ** 9),
        item.resource_index, item.question_index, item.question_id,
    ))
    item_keys = {(item.course_id, item.question_id) for item in effective}

    member_ids = [student.id for _, student in memberships]
    records = []
    if member_ids and versions:
        records = list(db.scalars(select(AssessmentSubmission).where(
            AssessmentSubmission.tenant_id == actor.tenant_id,
            AssessmentSubmission.member_id.in_(member_ids),
            AssessmentSubmission.scene == scene,
            AssessmentSubmission.course_id.in_(list(versions)),
        )))
    historical = set()
    grouped = defaultdict(list)
    for record in records:
        if record.version != versions.get(record.course_id):
            historical.add(record.member_id)
            continue
        if (record.course_id, record.question_id) not in item_keys:
            continue
        grouped[(record.member_id, record.course_id, record.question_id)].append(record)
    first_by_key, latest_by_key = {}, {}
    for key, attempts in grouped.items():
        attempts.sort(key=lambda record: (record.attempt_no, record.created_at, record.id))
        latest_by_key[key] = attempts[-1]
        first = next((record for record in attempts if record.attempt_no == 1), None)
        if first is not None:
            first_by_key[key] = first

    participants = len({member_id for member_id, _, _ in grouped})
    first_records = list(first_by_key.values())
    latest_records = list(latest_by_key.values())
    member_count = len(memberships)
    total_questions = len(effective)
    last_by_member = {}
    for (member_id, _, _), attempts in grouped.items():
        latest = max(attempts, key=lambda record: (record.created_at, record.attempt_no, record.id))
        if member_id not in last_by_member or latest.created_at > last_by_member[member_id]:
            last_by_member[member_id] = latest.created_at

    knowledge_points = []
    point_items = defaultdict(list)
    for item in effective:
        point_items[(item.course_id, item.section_id, item.knowledge_point)].append(item)
    for (point_course_id, section_id_value, point), items in point_items.items():
        keys = [key for key in grouped
                if key[1] == point_course_id and key[2] in {item.question_id for item in items}]
        firsts = [first_by_key[key] for key in keys if key in first_by_key]
        latests = [latest_by_key[key] for key in keys]
        answered_learners = len({key[0] for key in keys})
        accuracy = _accuracy(sum(record.is_correct for record in firsts), len(firsts))
        knowledge_points.append(dict(
            knowledge_point=point, knowledge_point_source=items[0].knowledge_point_source,
            course_id=point_course_id, course_title=titles.get(point_course_id, ''),
            section_id=section_id_value, question_count=len(items),
            answered_learners=answered_learners,
            first_try_correct=sum(record.is_correct for record in firsts), first_try_total=len(firsts),
            first_try_accuracy=accuracy,
            latest_accuracy=_accuracy(sum(record.is_correct for record in latests), len(latests)),
            low_sample=answered_learners < 3,
        ))
    knowledge_points.sort(key=lambda row: (
        row['first_try_accuracy'] is None,
        row['first_try_accuracy'] if row['first_try_accuracy'] is not None else 101,
        row['course_id'], row['section_id'], row['knowledge_point'],
    ))

    questions = []
    for item in effective:
        keys = [key for key in grouped if key[1] == item.course_id and key[2] == item.question_id]
        firsts = [first_by_key[key] for key in keys if key in first_by_key]
        latests = [latest_by_key[key] for key in keys]
        options = list(item.options_json or [])
        option_counts = [dict(option_index=index, option_text=text, count=0)
                         for index, text in enumerate(options)]
        for record in firsts:
            if 0 <= record.selected_index < len(option_counts):
                option_counts[record.selected_index]['count'] += 1
        questions.append(dict(
            question_id=item.question_id, course_id=item.course_id,
            course_title=titles.get(item.course_id, ''), section_id=item.section_id,
            knowledge_point=item.knowledge_point, stem_summary=item.stem_summary,
            options=options, answered_learners=len({key[0] for key in keys}),
            first_try_accuracy=_accuracy(sum(record.is_correct for record in firsts), len(firsts)),
            latest_accuracy=_accuracy(sum(record.is_correct for record in latests), len(latests)),
            option_counts=option_counts,
        ))

    rows = []
    for membership, student in memberships:
        keys = [key for key in grouped if key[0] == student.id]
        firsts = [first_by_key[key] for key in keys if key in first_by_key]
        latests = [latest_by_key[key] for key in keys]
        weak_points, details = [], []
        for item in effective:
            attempts = grouped.get((student.id, item.course_id, item.question_id), [])
            first = first_by_key.get((student.id, item.course_id, item.question_id))
            latest = latest_by_key.get((student.id, item.course_id, item.question_id))
            if first is not None and not first.is_correct and item.knowledge_point not in weak_points:
                weak_points.append(item.knowledge_point)
            details.append(dict(
                question_id=item.question_id, course_id=item.course_id,
                section_id=item.section_id, knowledge_point=item.knowledge_point,
                stem_summary=item.stem_summary, answered=bool(attempts),
                first_is_correct=first.is_correct if first else None,
                latest_selected_index=latest.selected_index if latest else None,
                latest_is_correct=latest.is_correct if latest else None,
                attempt_count=len(attempts),
                last_submitted_at=latest.created_at.isoformat() if latest else '',
            ))
        rows.append(dict(
            member_id=student.id, display_name=student.display_name,
            student_number=student.student_number,
            answered_questions=len(keys), total_questions=total_questions,
            first_try_accuracy=_accuracy(sum(record.is_correct for record in firsts), len(firsts)),
            latest_accuracy=_accuracy(sum(record.is_correct for record in latests), len(latests)),
            weak_points=weak_points,
            last_submitted_at=last_by_member[student.id].isoformat() if student.id in last_by_member else '',
            has_previous_version=student.id in historical, question_details=details,
        ))

    # Read-only per-course weighted accuracy for the multi-class chart. Each course
    # aggregates raw first/latest records across its effective questions, so a
    # question with more attempts never dominates and an unanswered course stays null.
    course_accuracy = []
    for entry in covered:
        items = [item for item in effective if item.course_id == entry['id']]
        question_ids = {item.question_id for item in items}
        keys = [key for key in grouped
                if key[1] == entry['id'] and key[2] in question_ids]
        firsts = [first_by_key[key] for key in keys if key in first_by_key]
        latests = [latest_by_key[key] for key in keys]
        course_accuracy.append(dict(
            course_id=entry['id'], title=entry['title'], question_count=len(items),
            answered_learners=len({key[0] for key in keys}),
            first_try_correct=sum(record.is_correct for record in firsts),
            first_try_total=len(firsts),
            first_try_accuracy=_accuracy(sum(record.is_correct for record in firsts), len(firsts)),
            latest_correct=sum(record.is_correct for record in latests),
            latest_total=len(latests),
            latest_accuracy=_accuracy(sum(record.is_correct for record in latests), len(latests)),
        ))

    return dict(
        classroom=dict(id=classroom.id, name=classroom.name, term=classroom.term),
        selection=dict(course_id=course_id or '', section_id=section_id or '',
                       knowledge_point=knowledge_point or ''),
        covered_courses=covered, uncovered_courses=uncovered,
        course_accuracy=course_accuracy,
        summary=dict(
            members=member_count, total_questions=total_questions, participants=participants,
            participation_rate=percentage(participants, member_count)
            if member_count and total_questions else None,
            completed_all_learners=sum(
                1 for row in rows if total_questions > 0
                and row['answered_questions'] == total_questions),
            first_try_accuracy=_accuracy(
                sum(record.is_correct for record in first_records), len(first_records)),
            latest_accuracy=_accuracy(
                sum(record.is_correct for record in latest_records), len(latest_records)),
            total_submissions=sum(len(attempts) for attempts in grouped.values()),
        ),
        knowledge_points=knowledge_points, questions=questions, items=rows,
        checked_at=utcnow().isoformat(),
    )
