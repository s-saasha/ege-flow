"""Read-only GIAC export. The outbox is committed with the source attempt."""
import hashlib
import json
import os
import secrets
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import select

from .db import Session, Attempt, AnalyticsRecord, AnalyticsSetting, now
from .content import QUESTIONS
from .scales import official_scales, SCORES, THRESHOLDS

COLLECTIONS = ('sessions', 'answers', 'expert-reviews', 'proctoring-events',
               'live-status', 'dictionaries/regions', 'dictionaries/schools',
               'dictionaries/subjects', 'dictionaries/kim', 'dictionaries/scales')
SUBJECT_CODES = {1: '02', 2: '25'}
NAMESPACE = uuid.UUID('672d4e89-2701-4a49-a483-8f477ddbb758')


def setting(db, name):
    row = db.get(AnalyticsSetting, name)
    if row is None:
        row = AnalyticsSetting(name=name, value=secrets.token_hex(32))
        db.add(row)
        db.flush()
    return row.value


def config():
    path = Path(os.getenv('ANALYTICS_CONFIG', 'analytics-config.json'))
    return json.loads(path.read_text(encoding='utf-8-sig')) if path.exists() else {}


def record_id(collection, source):
    return str(uuid.uuid5(NAMESPACE, collection + ':' + source))


def source_key(a):
    return 'attempt:' + str(a.id) + ':' + a.created_at


def upsert(db, collection, source, payload):
    rid = record_id(collection, source)
    row = db.get(AnalyticsRecord, rid)
    data = {**payload, 'record_id': rid, 'deleted': False}
    old = {k: v for k, v in row.payload.items() if k != 'updated_at'} if row else None
    if data != old:
        data['updated_at'] = now()
        if row:
            row.payload = data
        else:
            db.add(AnalyticsRecord(record_id=rid, collection=collection, source=source, payload=data))
        db.flush()
    return rid


def sync_attempt(db, a):
    if a.kind != 'EXAM':
        return
    from .grading import correct, earned
    cfg = config()
    source = source_key(a)
    participant = 'p_' + hashlib.sha256((setting(db, 'identity-salt') + ':' + str(a.user_id)).encode()).hexdigest()[:24]
    variant = 'v-' + str(a.id)
    code = SUBJECT_CODES[a.subject_id]
    done = bool(a.finished_at)
    maximum = sum(q['points'] for q in a.questions)
    score = sum(earned(q, a.answers.get(str(q['id']), {}).get('answer')) for q in a.questions) if done else None
    stored_scales=[r.payload for r in db.scalars(select(AnalyticsRecord).where(AnalyticsRecord.collection=='dictionaries/scales')) if not r.payload['deleted']]
    applicable = [s for s in stored_scales+cfg.get('scales',official_scales())
        if s['subject_code']==code and s['exam_type']=='EGE' and s['scale_type']=='primary_to_test'
        and (s['exam_year']==datetime.fromisoformat(a.created_at).year or s['exam_year']==2026)
        and datetime.fromisoformat(s['valid_from'])<=datetime.fromisoformat(a.created_at)]
    scale = max(applicable,key=lambda s:(datetime.fromisoformat(s['valid_from']),s['scale_version']),default=None)
    test_score = next((p['test'] for p in scale['points'] if p['primary']==score),None) if done and scale else None
    upsert(db, 'sessions', source, dict(participant_id=participant, exam_type='EGE',
        subject_code=code, grade_level=11, variant_id=variant,
        region_code=None, school_code=None, room_code=None,
        status='finished' if done else ('in_progress' if a.answers else 'started'),
        started_at=a.created_at, finished_at=a.finished_at, primary_score=score,
        max_primary_score=maximum, result_status='final' if done else 'pending',
        ege={'test_score': test_score}))
    for number, q in enumerate(a.questions, 1):
        answer = a.answers.get(str(q['id']))
        if answer is not None or done:
            value = (answer or {}).get('answer', '')
            # Numeric input is kept verbatim (including comma and surrounding spaces).
            # Multiple choices use their selected IDs in submitted order.
            value = (json.dumps(value, ensure_ascii=False, separators=(',', ':')) if value else '') if isinstance(value, list) else value
            upsert(db, 'answers', source + ':q:' + str(number), dict(
                participant_id=participant, exam_type='EGE', task_number=number,
                answer=value, is_correct=correct(q, (answer or {}).get('answer')),
                score=earned(q, (answer or {}).get('answer')),
                max_score=q['points'], answered_at=(answer or {}).get('updated_at') or a.finished_at,
                time_spent_sec=None, audio_plays=None))
        if done:
            meta = cfg.get('kim', {}).get(str(q['id'])) or q.get('analytics_meta') or QUESTIONS.get(q['id'],{}).get('analytics_meta')
            if meta:
                upsert(db, 'dictionaries/kim', source + ':q:' + str(number), dict(
                    exam_type='EGE', subject_code=code, exam_year=datetime.fromisoformat(a.created_at).year,
                    variant_id=variant, task_number=number, part=1, check_type='auto',
                    max_score=q['points'], level=meta['level'], content_codes=meta['content_codes'],
                    skill_codes=meta.get('skill_codes', []), section=meta['section'], block=meta.get('block')))


def tombstone_attempt(db, attempt_id):
    source = 'attempt:' + str(attempt_id) + ':'
    for row in db.scalars(select(AnalyticsRecord).where(
            AnalyticsRecord.source.startswith(source))):
        if not row.payload['deleted']:
            row.payload = {**row.payload, 'deleted': True, 'updated_at': now()}


def refresh(db, backfill=True):
    # Backfill old versions too. Compare payloads so an unchanged record never gets a new timestamp.
    if backfill:
        for a in db.scalars(select(Attempt).where(Attempt.kind == 'EXAM').order_by(Attempt.id)):
            sync_attempt(db, a)
    active_sources = {source_key(a) for a in db.scalars(select(Attempt).where(Attempt.kind == 'EXAM'))}
    for row in db.scalars(select(AnalyticsRecord).where(AnalyticsRecord.collection == 'sessions')):
        if row.source not in active_sources:
            source=row.source
            for removed in db.scalars(select(AnalyticsRecord).where(
                    (AnalyticsRecord.source==source) | AnalyticsRecord.source.startswith(source+':q:'))):
                if not removed.payload['deleted']:
                    removed.payload={**removed.payload,'deleted':True,'updated_at':now()}
    sessions = [r.payload for r in db.scalars(select(AnalyticsRecord).where(AnalyticsRecord.collection == 'sessions')) if not r.payload['deleted']]
    counts = {s: sum(x['status'] == s for x in sessions) for s in ('in_progress', 'finished', 'annulled', 'absent')}
    counts['in_progress'] += sum(x['status'] == 'started' for x in sessions)
    existing = db.get(AnalyticsRecord, record_id('live-status', 'EGE'))
    old = existing.payload if existing else {}
    generated = old.get('generated_at') if all(old.get(k) == v for k, v in counts.items()) else now()
    upsert(db, 'live-status', 'EGE', dict(exam_type='EGE', **counts, generated_at=generated))
    for sid, name in ((1, 'Математика профильная'), (2, 'Информатика (КЕГЭ)')):
        upsert(db, 'dictionaries/subjects', str(sid), dict(exam_type='EGE', subject_code=SUBJECT_CODES[sid],
            name=name, grade_level=11, max_primary_score=len(SCORES[SUBJECT_CODES[sid]])-1,
            threshold_score=THRESHOLDS[SUBJECT_CODES[sid]]))
    # Scale records are append-only; a changed version must get a new version number.
    # With no finished exam, even dictionary structures remain hidden.
    finished=any(s['status']=='finished' for s in sessions)
    scales=config().get('scales',official_scales()) if finished else []
    for scale in scales:
        source = ':'.join(str(scale[k]) for k in ('exam_type', 'subject_code', 'exam_year', 'scale_version'))
        old = db.get(AnalyticsRecord, record_id('dictionaries/scales', source))
        if old and any(old.payload.get(k) != v for k, v in scale.items()):
            raise ValueError('Scale version is immutable; increase scale_version')
        upsert(db, 'dictionaries/scales', source, scale)


def initialize(db):
    setting(db, 'identity-salt')
    setting(db, 'access-token')
    refresh(db)


def authorize(request: Request):
    with Session() as db:
        expected = os.getenv('ANALYTICS_TOKEN') or setting(db, 'access-token')
        db.commit()
    value = request.headers.get('authorization', '')
    if not value.startswith('Bearer ') or not secrets.compare_digest(value[7:].encode(), expected.encode()):
        raise HTTPException(401, 'Требуется отдельный токен ГИАЦ', headers={'WWW-Authenticate': 'Bearer'})


router = APIRouter(prefix='/api/v1/analytics', dependencies=[Depends(authorize)], tags=['ГИАЦ'])


def list_records(collection: str, page: int, since: datetime | None):
    if since is not None and since.utcoffset() is None:
        raise HTTPException(422, 'since должен содержать часовой пояс, например Z или +03:00')
    with Session() as db:
        refresh(db, backfill=False)
        db.commit()
        rows = [r.payload for r in db.scalars(select(AnalyticsRecord).where(AnalyticsRecord.collection == collection).order_by(AnalyticsRecord.record_id))]
    if since is not None:
        rows = [r for r in rows if datetime.fromisoformat(r['updated_at']) > since]
    return {'page': page, 'total_pages': max(1, (len(rows) + 999) // 1000), 'items': rows[(page - 1) * 1000:page * 1000]}


def register(collection):
    def endpoint(page: int = Query(1, ge=1), since: datetime | None = None):
        return list_records(collection, page, since)
    endpoint.__name__ = 'analytics_' + collection.replace('/', '_').replace('-', '_')
    router.add_api_route('/' + collection, endpoint, methods=['GET'])


for collection in COLLECTIONS:
    register(collection)
