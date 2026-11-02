"""Teacher reading analytics, scoped exactly like the student course player."""
from sqlalchemy import select

from .core import AppError
from .models import ClassroomMember, PublishedCourse, ReadingProgress, TenantMember, utcnow


def percentage(done, total):
    # Match Math.round in the student UI, including 1/8 -> 13%.
    return (done * 200 + total) // (total * 2) if total else 0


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
                updated_at=record.updated_at.isoformat() if record else '',
                has_previous_version=key in historical, sections=details))
        done, total = sum(item['completed'] for item in summaries), sum(item['total'] for item in summaries)
        latest = max(summaries, key=lambda item: item['updated_at'], default={})
        # With a section filter, activity elsewhere must not count as starting this section.
        started = any(item['completed'] or (item['updated_at'] and (
            not section_id or item['current_section_id'] == section_id)) for item in summaries)
        rows.append(dict(
            member_id=student.id, display_name=student.display_name, student_number=student.student_number,
            joined_at=membership.joined_at.isoformat(), completed=done, total=total,
            percent=percentage(done, total), started=bool(started),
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
        capabilities=dict(reading=True, assessments=False, experiments=False))
