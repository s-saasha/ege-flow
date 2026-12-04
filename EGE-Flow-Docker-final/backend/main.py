import asyncio
import copy
import os
import random
import secrets
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Literal

import jwt
from fastapi import Depends, FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, update, func
from sqlalchemy.exc import IntegrityError

from .content import SUBJECTS, TOPICS, QUESTIONS, CARDS, number_text, EXAM_LENGTHS
from .grading import valid_answer, correct, earned
from .db import Base, engine, Session, User, Attempt, Progress, Game, Audit, now, PERFORMANCE_INDEXES
from .analytics import router as analytics_router, initialize as analytics_initialize, sync_attempt

DEMO=os.getenv('DEMO_AUTH','true').lower()=='true'
SECRET=os.getenv('JWT_SECRET','')
if DEMO and not SECRET:
    secret_file=Path('.demo-secret')
    if not secret_file.exists(): secret_file.write_text(secrets.token_hex(48))
    SECRET=secret_file.read_text().strip()
if not DEMO and not SECRET: raise RuntimeError('Set JWT_SECRET to the external authentication service verification key')
ALGORITHM=os.getenv('JWT_ALGORITHM','HS256')
ISSUER=os.getenv('JWT_ISSUER','egeflow-demo' if DEMO else '')
AUDIENCE=os.getenv('JWT_AUDIENCE','egeflow')
if not ISSUER: raise RuntimeError('JWT_ISSUER must be configured')

@asynccontextmanager
async def lifespan(app):
    Base.metadata.create_all(engine)
    for index in PERFORMANCE_INDEXES:
        index.create(engine, checkfirst=True)
    with Session() as db:
        analytics_initialize(db)
        db.commit()
    yield

app=FastAPI(title='EGE-Flow API',version='0.1.0',lifespan=lifespan)
PREFIX='/api/v1'
app.include_router(analytics_router)

def session():
    with Session() as db:
        try: yield db; db.commit()
        except Exception: db.rollback(); raise

def audit(db, event, uid=None, request=None, **details):
    db.add(Audit(event=event,user_id=uid,details=details,
        ip_address=(request.client.host if request and request.client else ''),
        user_agent=(request.headers.get('user-agent','')[:500] if request else '')))

def claims(token):
    try:
        return jwt.decode(token,SECRET,algorithms=[ALGORITHM],issuer=ISSUER,audience=AUDIENCE,
            options={'require':['sub','exp','iat','iss','aud']})
    except jwt.InvalidTokenError:
        raise HTTPException(401,'Сессия закончилась. Войдите снова')

def identify(token, db, request=None):
    try: data=claims(token)
    except HTTPException:
        audit(db,'AUTH_FAILED',request=request);db.commit();raise
    subject=data['sub']
    if not isinstance(subject,str) or not 0<len(subject)<=180: raise HTTPException(401,'Некорректный идентификатор')
    user=db.scalar(select(User).where(User.subject==subject))
    if not user:
        user=User(subject=subject)
        db.add(user)
        try: db.commit()
        except IntegrityError:
            db.rollback();user=db.scalar(select(User).where(User.subject==subject))
    # Persist only a hash of token id for login audit, never credentials/tokens.
    import hashlib
    fingerprint=hashlib.sha256(token.encode()).hexdigest()
    logged=db.scalar(select(Audit.id).where(Audit.user_id==user.id,Audit.event=='LOGIN',Audit.details['token_hash'].as_string()==fingerprint))
    if not logged:
        user.last_login=now();audit(db,'LOGIN',user.id,request,token_hash=fingerprint);db.commit()
    return user

def current(request:Request, db=Depends(session)):
    h=request.headers.get('authorization','')
    if not h.startswith('Bearer '): raise HTTPException(401,'Войдите в аккаунт')
    return identify(h[7:],db,request)

def allowed(user=Depends(current)):
    if not user.consent_at: raise HTTPException(403,'CONSENT_REQUIRED')
    return user

def own(db,model,id,uid,lock=False):
    stmt=select(model).where(model.id==id,model.user_id==uid)
    if lock: stmt=stmt.with_for_update()
    item=db.scalar(stmt)
    if not item: raise HTTPException(404,'Объект не найден')
    return item

class StrictModel(BaseModel): model_config=ConfigDict(extra='forbid')
class DemoInput(StrictModel): profile: str=Field(default='student',pattern=r'^[a-zA-Z0-9_-]{1,40}$')
class ConsentInput(StrictModel): accepted: Literal[True]
class CountInput(StrictModel): count:int=Field(default=10,ge=1,le=30)
class AnswerInput(StrictModel):
    attempt_id:int
    answer:str|list[str]
    status:Literal['DRAFT','SAVED','FINAL']='DRAFT'
class ReviewInput(StrictModel): known:bool
class GameInput(StrictModel): topic_id:int
class FinishGame(StrictModel): status:Literal['FINISHED']='FINISHED'

@app.get('/health')
@app.get(PREFIX+'/health')
def health(): return {'app':'egeflow','status':'ok','mode':'demo' if DEMO else 'external-auth'}

@app.get(PREFIX+'/config')
def config(): return {'demo_auth':DEMO,'auth_url':os.getenv('AUTH_URL',''),'content':'Учебный банк: 12 демонстрационных позиций на предмет. Не полный официальный вариант ЕГЭ.'}

@app.post(PREFIX+'/demo/token',include_in_schema=DEMO)
def demo_token(body:DemoInput):
    if not DEMO: raise HTTPException(404)
    t=datetime.now(timezone.utc)
    token=jwt.encode({'sub':'demo:'+body.profile,'iss':ISSUER,'aud':AUDIENCE,'iat':t,'exp':t+timedelta(hours=4),'jti':secrets.token_hex(12)},SECRET,algorithm=ALGORITHM)
    return {'access_token':token,'token_type':'bearer'}

@app.get(PREFIX+'/users/me')
def me(user=Depends(current)): return {'id':user.id,'consent_at':user.consent_at,'demo':DEMO}

@app.post(PREFIX+'/users/me/consent')
def consent(body:ConsentInput,request:Request,user=Depends(current),db=Depends(session)):
    if not user.consent_at:
        user.consent_at=now();audit(db,'CONSENT_ACCEPTED',user.id,request,version='demo-v1')
    return {'consent_at':user.consent_at}

@app.get(PREFIX+'/subjects')
def subjects(user=Depends(allowed)): return SUBJECTS

@app.get(PREFIX+'/subjects/{id}/topics')
def topics(id:int,user=Depends(allowed)):
    if id not in [s['id'] for s in SUBJECTS]: raise HTTPException(404,'Предмет не найден')
    return [{**t,'question_count':sum(q['topic_id']==t['id'] for q in QUESTIONS.values()),'game_count':sum(q['topic_id']==t['id'] and q['type']=='single' for q in QUESTIONS.values())} for t in TOPICS if t['subject_id']==id and not t.get('exam_only')]

def public_question(q, completed=False):
    result={k:copy.deepcopy(v) for k,v in q.items() if k not in ('analytics_meta', 'grading') and (completed or k not in ('correct_answer','explanation'))}
    # Old attempts store immutable question snapshots. Fix only display labels,
    # never question IDs, option IDs, selected answers or grading keys.
    import re
    for option in result.get('options',[]):
        text=option['text']
        if re.fullmatch(r'[+-]?(?:\d+(?:[.,]\d*)?|[.,]\d+)',text.strip()):
            option['text']=number_text(text.strip().replace(',','.'))
    return result

def attempt_view(a):
    done=bool(a.finished_at)
    qs=[];score=0
    for q in a.questions:
        ans=a.answers.get(str(q['id']),{'answer':[] if q['type']=='multiple' else '','status':'EMPTY','updated_at':None})
        row={**public_question(q,done),'response':ans}
        if done:
            row['correct']=correct(q,ans['answer']);row['earned']=earned(q,ans['answer']);score+=row['earned']
        qs.append(row)
    maximum=sum(q['points'] for q in a.questions)
    from .scales import SCORES
    conversion={'year':2026,'test_score':SCORES[{1:'02',2:'25'}[a.subject_id]][score], 'reference_only':a.subject_id==1 or len(a.questions)!=27} if done and a.kind=='EXAM' and score<len(SCORES[{1:'02',2:'25'}[a.subject_id]]) else None
    return dict(correct_count=sum(q.get('correct',False) for q in qs) if done else None,total_questions=len(qs),id=a.id,kind=a.kind,subject_id=a.subject_id,topic_id=a.topic_id,created_at=a.created_at,finished_at=a.finished_at,score_conversion=conversion,
        questions=qs,primary_score=score if done else None,max_score=maximum,percent=round(score/maximum*100) if done and maximum else None)

def create_attempt(db,user,kind,subject_id,topic_id,count,request):
    bank=[q for q in QUESTIONS.values() if q['subject_id']==subject_id and (topic_id is None or q['topic_id']==topic_id)]
    seen={q['id'] for a in db.scalars(select(Attempt).where(Attempt.user_id==user.id)) for q in a.questions}
    selected=[]
    if kind=='EXAM':
        bank=[q for q in bank if q.get('exam_only')]
        for n in range(1,EXAM_LENGTHS[subject_id]+1):
            pool=[q for q in bank if q['exam_number']==n]
            if not pool: raise HTTPException(409,'В банке не хватает заданий для структуры варианта')
            fresh=[q for q in pool if q['id'] not in seen]
            selected.append(random.choice(fresh or pool))
    else:
        bank=[q for q in bank if not q.get('exam_only')]
        if not bank: raise HTTPException(409,'В теме пока нет заданий')
        fresh=[q for q in bank if q['id'] not in seen]
        selected=random.sample(fresh if len(fresh)>=min(count,len(bank)) else bank,min(count,len(bank)))
    a=Attempt(user_id=user.id,kind=kind,subject_id=subject_id,topic_id=topic_id,questions=copy.deepcopy(selected),answers={})
    db.add(a);db.flush();audit(db,'TEST_STARTED',user.id,request,attempt_id=a.id,kind=kind)
    sync_attempt(db,a)
    return attempt_view(a)

@app.post(PREFIX+'/topics/{id}/attempts')
def topic_attempt(id:int,body:CountInput,request:Request,user=Depends(allowed),db=Depends(session)):
    t=next((t for t in TOPICS if t['id']==id),None)
    if not t: raise HTTPException(404,'Тема не найдена')
    return create_attempt(db,user,'TOPIC',t['subject_id'],id,body.count,request)

@app.post(PREFIX+'/subjects/{id}/attempts')
def exam_attempt(id:int,request:Request,user=Depends(allowed),db=Depends(session)):
    if id not in [s['id'] for s in SUBJECTS]: raise HTTPException(404,'Предмет не найден')
    return create_attempt(db,user,'EXAM',id,None,12,request)

@app.get(PREFIX+'/attempts/{id}')
def get_attempt(id:int,user=Depends(allowed),db=Depends(session)): return attempt_view(own(db,Attempt,id,user.id))

@app.post(PREFIX+'/questions/{id}/answers')
def answer(id:int,body:AnswerInput,request:Request,user=Depends(allowed),db=Depends(session)):
    a=own(db,Attempt,body.attempt_id,user.id,True)
    if a.finished_at: raise HTTPException(409,'Попытка завершена')
    q=next((q for q in a.questions if q['id']==id),None)
    if not q: raise HTTPException(404,'Задание не входит в попытку')
    old=a.answers.get(str(id),{})
    if old.get('status')=='FINAL': raise HTTPException(409,'Ответ уже отправлен')
    value=valid_answer(q,body.answer)
    if body.status=='FINAL' and (value=='' or value==[]): raise HTTPException(422,'Сначала введите ответ')
    answers=copy.deepcopy(a.answers)
    timestamp=now();answers[str(id)]={'answer':value,'status':body.status,'updated_at':timestamp}
    result=db.execute(update(Attempt).where(Attempt.id==a.id,Attempt.revision==a.revision,Attempt.finished_at.is_(None)).values(answers=answers,revision=a.revision+1).execution_options(synchronize_session=False))
    if result.rowcount!=1: raise HTTPException(409,'Данные обновились. Повторите сохранение')
    db.refresh(a);sync_attempt(db,a)
    if body.status=='FINAL': audit(db,'ANSWER_SUBMITTED',user.id,request,attempt_id=a.id,question_id=id,old_status=old.get('status','EMPTY'),new_status='FINAL')
    return {'question_id':id,'status':body.status,'updated_at':timestamp}

@app.post(PREFIX+'/attempts/{id}/finish')
def finish(id:int,request:Request,user=Depends(allowed),db=Depends(session)):
    a=own(db,Attempt,id,user.id,True)
    if a.finished_at: return attempt_view(a)
    answers=copy.deepcopy(a.answers)
    for q in a.questions:
        ans=answers.setdefault(str(q['id']),{'answer':[] if q['type']=='multiple' else '','updated_at':now()})
        ans['status']='FINAL'
    timestamp=now()
    result=db.execute(update(Attempt).where(Attempt.id==a.id,Attempt.revision==a.revision,Attempt.finished_at.is_(None)).values(answers=answers,finished_at=timestamp,revision=a.revision+1).execution_options(synchronize_session=False))
    if result.rowcount!=1: raise HTTPException(409,'Ответы обновились. Повторите завершение')
    db.refresh(a);view=attempt_view(a)
    sync_attempt(db,a)
    audit(db,'TEST_FINISHED',user.id,request,attempt_id=id,kind=a.kind,score=view['primary_score'])
    return view

@app.get(PREFIX+'/users/me/attempts')
def history(limit:int=Query(20,ge=1,le=100),offset:int=Query(0,ge=0),user=Depends(allowed),db=Depends(session)):
    stmt=select(Attempt).where(Attempt.user_id==user.id)
    items=db.scalars(stmt.order_by(Attempt.id.desc()).offset(offset).limit(limit)).all()
    return {'total':db.scalar(select(func.count()).select_from(Attempt).where(Attempt.user_id==user.id)),
        'items':[{k:v for k,v in attempt_view(a).items() if k!='questions'} for a in items]}

@app.get(PREFIX+'/topics/{id}/flashcards')
def cards(id:int,user=Depends(allowed),db=Depends(session)):
    if id not in [t['id'] for t in TOPICS]: raise HTTPException(404,'Тема не найдена')
    progress={p.card_id:p for p in db.scalars(select(Progress).where(Progress.user_id==user.id))}
    queue=[]
    for c in CARDS.values():
        if c['topic_id']!=id: continue
        p=progress.get(c['id'])
        if not p or p.next_review<=now(): queue.append({**c,'new':not bool(p),'next_review':p.next_review if p else None})
    queue.sort(key=lambda c:(c['new'],c['next_review'] or ''))
    return {'items':queue,'due_count':len(queue)}

@app.post(PREFIX+'/flashcards/{id}/progress')
def review(id:int,body:ReviewInput,user=Depends(allowed),db=Depends(session)):
    if id not in CARDS: raise HTTPException(404,'Карточка не найдена')
    p=db.scalar(select(Progress).where(Progress.user_id==user.id,Progress.card_id==id).with_for_update())
    if not p:
        p=Progress(user_id=user.id,card_id=id,days=0,reviews=0);db.add(p)
        try: db.flush()
        except IntegrityError:
            db.rollback();raise HTTPException(409,'Карточка уже обновлена. Обновите очередь')
    if p.reviews and p.next_review>now(): raise HTTPException(409,'Эта карточка уже оценена. Дождитесь следующего повторения')
    days=min(30,max(1,p.days*2)) if body.known else 0
    next_review=(datetime.now(timezone.utc)+(timedelta(days=days) if body.known else timedelta(minutes=10))).isoformat()
    changed=db.execute(update(Progress).where(Progress.id==p.id,Progress.reviews==p.reviews).values(days=days,reviews=p.reviews+1,next_review=next_review).execution_options(synchronize_session=False))
    if changed.rowcount!=1: raise HTTPException(409,'Карточка уже обновлена. Обновите очередь')
    db.refresh(p)
    return {'days':p.days,'next_review':p.next_review,'reviews':p.reviews}

def game_result(db,g):
    best=db.scalar(select(func.max(Game.score)).where(Game.user_id==g.user_id,Game.topic_id==g.topic_id,Game.finished_at.is_not(None))) or 0
    return dict(id=g.id,score=g.score,correct_count=g.score//10,total=len(g.questions),record=max(best,g.score),finished_at=g.finished_at)

@app.post(PREFIX+'/game/sessions')
def start_game(body:GameInput,request:Request,user=Depends(allowed),db=Depends(session)):
    if body.topic_id not in [t['id'] for t in TOPICS]: raise HTTPException(404,'Тема не найдена')
    pool=[q for q in QUESTIONS.values() if q['topic_id']==body.topic_id and q['type']=='single']
    if not pool: raise HTTPException(409,'В теме нет вопросов для игры')
    g=Game(user_id=user.id,topic_id=body.topic_id,questions=random.sample(pool,min(10,len(pool))))
    db.add(g);db.flush();audit(db,'GAME_STARTED',user.id,request,game_id=g.id)
    return {'id':g.id,'total':len(g.questions)}

@app.patch(PREFIX+'/game/sessions/{id}')
def end_game(id:int,body:FinishGame,request:Request,user=Depends(allowed),db=Depends(session)):
    g=own(db,Game,id,user.id,True)
    if not g.finished_at:
        g.finished_at=now();audit(db,'GAME_FINISHED',user.id,request,game_id=id,score=g.score)
    db.flush();return game_result(db,g)

@app.websocket(PREFIX+'/ws/game/sessions/{id}')
async def game_socket(ws:WebSocket,id:int):
    await ws.accept()
    uid=None
    try:
        auth=await asyncio.wait_for(ws.receive_json(),timeout=5)
        if auth.get('type')!='auth': raise HTTPException(401,'Требуется авторизация')
        with Session() as db:
            u=identify(auth.get('payload',{}).get('token',''),db)
            if not u.consent_at: raise HTTPException(403,'CONSENT_REQUIRED')
            uid=u.id;g=own(db,Game,id,uid)
            if g.finished_at:
                await ws.send_json({'type':'finished','payload':game_result(db,g)});await ws.close();return
            await ws.send_json({'type':'question','payload':{'number':g.cursor+1,'total':len(g.questions),**public_question(g.questions[g.cursor])}})
        while True:
            msg=await ws.receive_json()
            payload=msg.get('payload',{})
            if msg.get('type')!='answer' or set(payload)!={'number','option_id'}: raise HTTPException(422,'Некорректное событие игры')
            with Session.begin() as db:
                g=own(db,Game,id,uid,True)
                if g.finished_at: raise HTTPException(409,'Игра уже окончена')
                if payload['number']!=g.cursor+1: raise HTTPException(409,'Номер вопроса устарел')
                q=g.questions[g.cursor]
                if payload['option_id'] not in [o['id'] for o in q['options']]: raise HTTPException(422,'Вариант не найден')
                ok=correct(q,payload['option_id']);cursor=g.cursor
                score=g.score+(10 if ok else 0)
                finished=not ok or cursor+1==len(g.questions)
                change=db.execute(update(Game).where(Game.id==id,Game.cursor==cursor,Game.finished_at.is_(None)).values(cursor=cursor+1,score=score,finished_at=now() if finished else None).execution_options(synchronize_session=False))
                if change.rowcount!=1: raise HTTPException(409,'Вопрос уже обработан')
                db.refresh(g)
                if finished: audit(db,'GAME_FINISHED',uid,game_id=id,score=g.score)
                result={'correct':ok,'points':10 if ok else 0,'score':score}
                ending=game_result(db,g) if finished else None
                next_q={'number':g.cursor+1,'total':len(g.questions),**public_question(g.questions[g.cursor])} if not finished else None
            await ws.send_json({'type':'result','payload':result})
            if ending:
                await ws.send_json({'type':'finished','payload':ending});await ws.close();return
            await ws.send_json({'type':'question','payload':next_q})
    except WebSocketDisconnect: pass
    except (HTTPException,asyncio.TimeoutError,ValueError,KeyError,TypeError) as e:
        try:
            await ws.send_json({'type':'error','payload':{'detail':getattr(e,'detail','Соединение прервано. Запустите игру снова')}})
            await ws.close(code=1008)
        except RuntimeError: pass

@app.get(PREFIX+'/users/me/statistics')
def statistics(user=Depends(allowed),db=Depends(session)):
    attempts=db.scalars(select(Attempt).where(Attempt.user_id==user.id)).all()
    totals={t['id']:{**t,'solved':0,'correct':0} for t in TOPICS}
    for a in attempts:
        for q in a.questions:
            ans=a.answers.get(str(q['id']),{})
            if a.finished_at and ans.get('answer') not in (None,'',[]):
                totals[q['topic_id']]['solved']+=1
                totals[q['topic_id']]['correct']+=int(correct(q,ans['answer']))
    games=db.scalars(select(Game).where(Game.user_id==user.id,Game.finished_at.is_not(None)).order_by(Game.id.desc())).all()
    return {'topics':[{**t,'percent':round(t['correct']/t['solved']*100) if t['solved'] else 0} for t in totals.values()],
        'games':[{'topic_id':t['id'],'name':t['name'],'record':max((g.score for g in games if g.topic_id==t['id']),default=0),'last_score':next((g.score for g in games if g.topic_id==t['id']),None)} for t in TOPICS if not t.get('exam_only')],
        'completed':sum(bool(a.finished_at) for a in attempts),'game_count':len(games)}

# Serve the built client from the same origin. Unknown API paths remain API 404s.
DIST=Path(__file__).resolve().parent.parent/'frontend'/'dist'
if DIST.exists():
    if (DIST/'exam-assets').exists():
        app.mount('/exam-assets',StaticFiles(directory=DIST/'exam-assets'),name='exam-assets')
    app.mount('/assets',StaticFiles(directory=DIST/'assets'),name='assets')
    @app.get('/')
    def index(): return FileResponse(DIST/'index.html')
