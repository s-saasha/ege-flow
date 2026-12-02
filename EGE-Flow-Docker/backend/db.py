import os
from datetime import datetime, timezone
from pathlib import Path
from sqlalchemy import create_engine, String, Text, Integer, JSON, ForeignKey, UniqueConstraint, event
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker
from dotenv import load_dotenv

load_dotenv(Path(os.getenv('EGEFLOW_ENV_FILE','.env')).resolve())
def now(): return datetime.now(timezone.utc).isoformat()
DATABASE_URL=os.getenv('DATABASE_URL','sqlite:///./egeflow.db')
engine=create_engine(DATABASE_URL,connect_args={'check_same_thread':False,'timeout':20} if DATABASE_URL.startswith('sqlite') else {})
if DATABASE_URL.startswith('sqlite'):
    @event.listens_for(engine,'connect')
    def pragmas(conn, _):
        conn.execute('PRAGMA foreign_keys=ON');conn.execute('PRAGMA journal_mode=WAL')
Session=sessionmaker(engine,expire_on_commit=False)
class Base(DeclarativeBase): pass
class User(Base):
    __tablename__='users'
    id:Mapped[int]=mapped_column(primary_key=True)
    subject:Mapped[str]=mapped_column(String(180),unique=True)
    consent_at:Mapped[str|None]=mapped_column(String(50),nullable=True)
    last_login:Mapped[str]=mapped_column(String(50),default=now)
class Attempt(Base):
    __tablename__='attempts'
    id:Mapped[int]=mapped_column(primary_key=True)
    user_id:Mapped[int]=mapped_column(ForeignKey('users.id'))
    kind:Mapped[str]=mapped_column(String(10))
    subject_id:Mapped[int]=mapped_column(Integer)
    topic_id:Mapped[int|None]=mapped_column(Integer,nullable=True)
    created_at:Mapped[str]=mapped_column(String(50),default=now)
    finished_at:Mapped[str|None]=mapped_column(String(50),nullable=True)
    questions:Mapped[list]=mapped_column(JSON)
    answers:Mapped[dict]=mapped_column(JSON,default=dict)
    revision:Mapped[int]=mapped_column(Integer,default=0)
class Progress(Base):
    __tablename__='card_progress'
    __table_args__=(UniqueConstraint('user_id','card_id'),)
    id:Mapped[int]=mapped_column(primary_key=True)
    user_id:Mapped[int]=mapped_column(ForeignKey('users.id'))
    card_id:Mapped[int]=mapped_column(Integer)
    days:Mapped[int]=mapped_column(Integer,default=0)
    reviews:Mapped[int]=mapped_column(Integer,default=0)
    next_review:Mapped[str]=mapped_column(String(50),default=now)
class Game(Base):
    __tablename__='games'
    id:Mapped[int]=mapped_column(primary_key=True)
    user_id:Mapped[int]=mapped_column(ForeignKey('users.id'))
    topic_id:Mapped[int]=mapped_column(Integer)
    questions:Mapped[list]=mapped_column(JSON)
    cursor:Mapped[int]=mapped_column(Integer,default=0)
    score:Mapped[int]=mapped_column(Integer,default=0)
    finished_at:Mapped[str|None]=mapped_column(String(50),nullable=True)
    created_at:Mapped[str]=mapped_column(String(50),default=now)
class Audit(Base):
    __tablename__='audit_log'
    id:Mapped[int]=mapped_column(primary_key=True)
    user_id:Mapped[int|None]=mapped_column(Integer,nullable=True)
    event:Mapped[str]=mapped_column(String(40))
    at:Mapped[str]=mapped_column(String(50),default=now)
    ip_address:Mapped[str]=mapped_column(String(80),default='')
    user_agent:Mapped[str]=mapped_column(Text,default='')
    details:Mapped[dict]=mapped_column(JSON,default=dict)
