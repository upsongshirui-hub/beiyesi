"""Teacher reading and assessment analytics, scoped exactly like the student player."""
from collections import defaultdict

from sqlalchemy import and_, or_, select

from .core import AppError
from .experiment_catalog import course_has_experiment, resolve_experiment_spec
from .models import (AssessmentSubmission, ClassroomMember, ExperimentNotebookState,
                     ExperimentSubmission, PublishedAssessmentItem,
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
                          experiments=any(course_has_experiment(course.lesson_json) for course in courses)))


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


def _quality_tier_for_avg(score):
    if score is None:
        return 'not_started'
    if score >= 85:
        return 'excellent'
    if score >= 65:
        return 'good'
    return 'needs_work'


def _course_experiment_spec(course):
    meta = course.lesson_json.get('course') or {}
    sections = course.lesson_json.get('sections') or []
    section_titles = [str(s.get('title') or '') for s in sections if isinstance(s, dict)]
    return resolve_experiment_spec(
        course_title=str(meta.get('title') or ''),
        subject=str(meta.get('subject') or ''),
        section_titles=section_titles,
    )


def classroom_experiment_analytics(db, actor, classroom, course_id=None, chapter_no=None):
    """Teacher-only experiment progress and quality analytics across chapters 1-8 and lab courses."""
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

    covered_entries = []
    uncovered = []
    for course in courses:
        title = str(course.lesson_json.get('course', {}).get('title') or '')
        if not course_has_experiment(course.lesson_json):
            uncovered.append(dict(id=course.course_id, title=title, version=course.version))
            continue
        spec = _course_experiment_spec(course)
        if chapter_no is not None and int(spec.get('chapter_no') or 0) != chapter_no:
            continue
        covered_entries.append((course, spec, title))

    # Order chapters naturally: 1..8 first, then generic experiments by title.
    covered_entries.sort(key=lambda pair: (
        int(pair[1].get('chapter_no') or 999) if int(pair[1].get('chapter_no') or 0) > 0 else 999,
        pair[2],
        pair[0].course_id,
    ))

    versions = {course.course_id: course.version for course, _, _ in covered_entries}
    member_ids = [student.id for _, student in memberships]
    states = {}
    historical = set()
    if member_ids and versions:
        for rec in db.scalars(select(ExperimentNotebookState).where(
            ExperimentNotebookState.tenant_id == actor.tenant_id,
            ExperimentNotebookState.member_id.in_(member_ids),
            ExperimentNotebookState.scene == scene,
            ExperimentNotebookState.course_id.in_(list(versions)),
        )):
            key = (rec.member_id, rec.course_id)
            if rec.version == versions[rec.course_id]:
                states[key] = rec
            else:
                historical.add(rec.member_id)

    member_count = len(memberships)
    chapters = []
    for course, spec, title in covered_entries:
        started_count = in_progress_count = submitted_count = 0
        progress_values = []
        quality_values = []
        tier_counts = dict(excellent=0, good=0, needs_work=0, not_started=0)
        total_runs = 0
        total_subs = 0
        cp_pass_counts = defaultdict(int)
        for _, student in memberships:
            rec = states.get((student.id, course.course_id))
            if rec is None:
                tier_counts['not_started'] += 1
                continue
            started_count += 1
            if rec.status == 'submitted':
                submitted_count += 1
            elif rec.status == 'in_progress':
                in_progress_count += 1
            progress_values.append(int(rec.progress_percent or 0))
            if rec.quality_score is not None:
                quality_values.append(int(rec.quality_score))
            tier_counts[rec.quality_tier if rec.quality_tier in tier_counts else 'not_started'] += 1
            total_runs += int(rec.run_count or 0)
            total_subs += int(rec.submission_count or 0)
            for cp in rec.checkpoint_results_json or []:
                if isinstance(cp, dict) and cp.get('passed'):
                    cp_pass_counts[str(cp.get('id') or '')] += 1

        checkpoints_summary = [
            dict(
                id=cp['id'],
                label=cp['label'],
                passed_learners=cp_pass_counts.get(cp['id'], 0),
                pass_rate=percentage(cp_pass_counts.get(cp['id'], 0), started_count) if started_count else None,
            )
            for cp in spec.get('checkpoints') or []
        ]
        chapters.append(dict(
            course_id=course.course_id,
            course_title=title,
            version=course.version,
            chapter_no=int(spec.get('chapter_no') or 0),
            chapter_label=str(spec.get('chapter_label') or '课程实验'),
            experiment_id=spec['experiment_id'],
            experiment_title=spec['title'],
            required_cells=sum(1 for c in spec.get('cells', []) if c.get('cell_type') == 'code' and c.get('required')),
            total_checkpoints=len(spec.get('checkpoints') or []),
            members=member_count,
            started_count=started_count,
            in_progress_count=in_progress_count,
            submitted_count=submitted_count,
            not_started_count=max(0, member_count - started_count),
            participation_rate=percentage(started_count, member_count) if member_count else None,
            submission_rate=percentage(submitted_count, member_count) if member_count else None,
            avg_progress=round(sum(progress_values) / len(progress_values)) if progress_values else None,
            avg_quality_score=round(sum(quality_values) / len(quality_values)) if quality_values else None,
            quality_distribution=tier_counts,
            total_runs=total_runs,
            total_submissions=total_subs,
            checkpoints_summary=checkpoints_summary,
        ))

    rows = []
    all_progress_scores = []
    all_quality_scores = []
    overall_tiers = dict(excellent=0, good=0, needs_work=0, not_started=0)
    participants = 0
    submitted_learners = 0
    completed_all_learners = 0
    total_runs_all = 0
    total_subs_all = 0
    total_experiments = len(covered_entries)

    for membership, student in memberships:
        exp_list = []
        started_n = submitted_n = 0
        progress_sum = 0
        q_scores = []
        stu_runs = stu_ok = 0
        latest_at = ''
        for course, spec, title in covered_entries:
            rec = states.get((student.id, course.course_id))
            req_cells = sum(1 for c in spec.get('cells', []) if c.get('cell_type') == 'code' and c.get('required'))
            total_cps = len(spec.get('checkpoints') or [])
            if rec is None:
                exp_list.append(dict(
                    course_id=course.course_id,
                    course_title=title,
                    chapter_no=int(spec.get('chapter_no') or 0),
                    chapter_label=str(spec.get('chapter_label') or '课程实验'),
                    experiment_id=spec['experiment_id'],
                    experiment_title=spec['title'],
                    status='not_started',
                    progress_percent=0,
                    completed_cells=0,
                    required_cells=req_cells,
                    passed_checkpoints=0,
                    total_checkpoints=total_cps,
                    quality_score=None,
                    quality_tier='not_started',
                    run_count=0,
                    success_run_count=0,
                    submission_count=0,
                    last_run_at='',
                    submitted_at='',
                    student_note='',
                ))
                continue
            started_n += 1
            if rec.status == 'submitted':
                submitted_n += 1
            prog = int(rec.progress_percent or 0)
            progress_sum += prog
            all_progress_scores.append(prog)
            if rec.quality_score is not None:
                q_scores.append(int(rec.quality_score))
                all_quality_scores.append(int(rec.quality_score))
            stu_runs += int(rec.run_count or 0)
            stu_ok += int(rec.success_run_count or 0)
            total_runs_all += int(rec.run_count or 0)
            total_subs_all += int(rec.submission_count or 0)
            ts = (rec.submitted_at or rec.last_run_at or rec.updated_at)
            ts_iso = ts.isoformat() if ts else ''
            if ts_iso > latest_at:
                latest_at = ts_iso
            exp_list.append(dict(
                course_id=course.course_id,
                course_title=title,
                chapter_no=int(spec.get('chapter_no') or 0),
                chapter_label=str(spec.get('chapter_label') or '课程实验'),
                experiment_id=spec['experiment_id'],
                experiment_title=spec['title'],
                status=rec.status,
                progress_percent=prog,
                completed_cells=int(rec.completed_cells or 0),
                required_cells=int(rec.required_cells or req_cells),
                passed_checkpoints=int(rec.passed_checkpoints or 0),
                total_checkpoints=int(rec.total_checkpoints or total_cps),
                quality_score=rec.quality_score,
                quality_tier=rec.quality_tier,
                run_count=int(rec.run_count or 0),
                success_run_count=int(rec.success_run_count or 0),
                submission_count=int(rec.submission_count or 0),
                last_run_at=rec.last_run_at.isoformat() if rec.last_run_at else '',
                submitted_at=rec.submitted_at.isoformat() if rec.submitted_at else '',
                student_note=rec.student_note or '',
            ))

        if started_n > 0:
            participants += 1
        if submitted_n > 0:
            submitted_learners += 1
        if total_experiments > 0 and submitted_n == total_experiments:
            completed_all_learners += 1

        overall_progress = round(progress_sum / total_experiments) if total_experiments else 0
        avg_q = round(sum(q_scores) / len(q_scores)) if q_scores else None
        stu_tier = _quality_tier_for_avg(avg_q) if started_n > 0 else 'not_started'
        overall_tiers[stu_tier] += 1
        rows.append(dict(
            member_id=student.id,
            display_name=student.display_name,
            student_number=student.student_number,
            started_experiments=started_n,
            submitted_experiments=submitted_n,
            total_experiments=total_experiments,
            overall_progress=overall_progress,
            avg_quality_score=avg_q,
            quality_tier=stu_tier,
            total_runs=stu_runs,
            run_success_rate=percentage(stu_ok, stu_runs) if stu_runs else None,
            last_activity_at=latest_at,
            has_previous_version=student.id in historical,
            experiments=exp_list,
        ))

    return dict(
        classroom=dict(id=classroom.id, name=classroom.name, term=classroom.term),
        selection=dict(course_id=course_id or '', chapter_no=chapter_no),
        covered_courses=[dict(id=c.course_id, title=t, version=c.version, chapter_no=int(s.get('chapter_no') or 0))
                         for c, s, t in covered_entries],
        uncovered_courses=uncovered,
        summary=dict(
            members=member_count,
            total_experiments=total_experiments,
            participants=participants,
            participation_rate=percentage(participants, member_count) if member_count and total_experiments else None,
            submitted_learners=submitted_learners,
            completed_all_learners=completed_all_learners,
            avg_progress=round(sum(all_progress_scores) / len(all_progress_scores)) if all_progress_scores else None,
            avg_quality_score=round(sum(all_quality_scores) / len(all_quality_scores)) if all_quality_scores else None,
            quality_distribution=overall_tiers,
            total_runs=total_runs_all,
            total_submissions=total_subs_all,
        ),
        chapters=chapters,
        items=rows,
        checked_at=utcnow().isoformat(),
    )


def classroom_experiment_student_detail(db, actor, classroom, member_id: str, course_id: str):
    """Return one active classroom student's experiment cells, outputs, checkpoints and submissions."""
    scene = f'banji:{classroom.id}'
    membership = db.execute(
        select(ClassroomMember, TenantMember).join(TenantMember,
            (TenantMember.id == ClassroomMember.member_id) &
            (TenantMember.tenant_id == ClassroomMember.tenant_id))
        .where(ClassroomMember.tenant_id == actor.tenant_id,
               ClassroomMember.classroom_id == classroom.id,
               ClassroomMember.member_id == member_id,
               ClassroomMember.status == 'active')
    ).first()
    if not membership:
        raise AppError(404, 'MEMBER_NOT_FOUND', '该学生不在当前活跃班级名单中。')
    _, student = membership
    course = db.scalar(select(PublishedCourse).where(
        PublishedCourse.tenant_id == actor.tenant_id,
        PublishedCourse.teacher_member_id == actor.id,
        PublishedCourse.course_id == course_id,
        PublishedCourse.status == 'published',
    ))
    if not course or scene not in course.lesson_json.get('course', {}).get('scenes', []):
        raise AppError(404, 'ANALYTICS_COURSE_NOT_FOUND', '课程已撤回或未发布到当前班级。')
    spec = _course_experiment_spec(course)
    state = db.scalar(select(ExperimentNotebookState).where(
        ExperimentNotebookState.tenant_id == actor.tenant_id,
        ExperimentNotebookState.member_id == student.id,
        ExperimentNotebookState.course_id == course.course_id,
        ExperimentNotebookState.scene == scene,
        ExperimentNotebookState.version == course.version,
    ))
    submissions = list(db.scalars(select(ExperimentSubmission).where(
        ExperimentSubmission.tenant_id == actor.tenant_id,
        ExperimentSubmission.member_id == student.id,
        ExperimentSubmission.course_id == course.course_id,
        ExperimentSubmission.scene == scene,
        ExperimentSubmission.version == course.version,
    ).order_by(ExperimentSubmission.submission_no.desc()).limit(10)))
    return dict(
        member=dict(member_id=student.id, display_name=student.display_name, student_number=student.student_number),
        course=dict(id=course.course_id, title=str(course.lesson_json.get('course', {}).get('title') or ''),
                    version=course.version, chapter_no=int(spec.get('chapter_no') or 0)),
        experiment=dict(id=spec['experiment_id'], title=spec['title'], chapter_label=spec.get('chapter_label', '')),
        status=state.status if state else 'not_started',
        progress_percent=int(state.progress_percent or 0) if state else 0,
        completed_cells=int(state.completed_cells or 0) if state else 0,
        required_cells=int(state.required_cells or 0) if state else sum(
            1 for c in spec.get('cells', []) if c.get('cell_type') == 'code' and c.get('required')),
        quality_score=state.quality_score if state else None,
        quality_tier=state.quality_tier if state else 'not_started',
        run_count=int(state.run_count or 0) if state else 0,
        success_run_count=int(state.success_run_count or 0) if state else 0,
        student_note=(state.student_note or '') if state else '',
        last_run_at=state.last_run_at.isoformat() if state and state.last_run_at else '',
        submitted_at=state.submitted_at.isoformat() if state and state.submitted_at else '',
        checkpoints=list(state.checkpoint_results_json or []) if state else [
            dict(id=cp['id'], label=cp['label'], hint=cp['hint'], passed=False, detail='尚未开始')
            for cp in spec.get('checkpoints') or []
        ],
        cells=list(state.cells_json or []) if state else [],
        submissions=[
            dict(
                submission_no=sub.submission_no,
                submitted_at=sub.created_at.isoformat(),
                progress_percent=sub.progress_percent,
                quality_score=sub.quality_score,
                quality_tier=sub.quality_tier,
                passed_checkpoints=sub.passed_checkpoints,
                total_checkpoints=sub.total_checkpoints,
                student_note=sub.student_note or '',
            )
            for sub in submissions
        ],
    )
