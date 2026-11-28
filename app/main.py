import os
import secrets
from datetime import datetime, timedelta
from typing import Optional

from fastapi import FastAPI, Depends, HTTPException, Header
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from sqlalchemy import create_engine, String, Integer, Text, DateTime, ForeignKey, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker, Session
from werkzeug.security import generate_password_hash, check_password_hash
from celery import Celery

DATABASE_URL = os.getenv("DATABASE_URL", "postgresql+psycopg://lms:lms_password@db:5432/lms")
REDIS_URL = os.getenv("REDIS_URL", "redis://redis:6379/0")
engine = create_engine(DATABASE_URL, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)

celery = Celery("lms", broker=REDIS_URL, backend=REDIS_URL)

class Base(DeclarativeBase):
    pass

class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(20), default="student")

class LoginSession(Base):
    __tablename__ = "login_sessions"
    id: Mapped[int] = mapped_column(primary_key=True)
    token: Mapped[str] = mapped_column(String(128), unique=True, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    expires_at: Mapped[datetime] = mapped_column(DateTime)

class Course(Base):
    __tablename__ = "courses"
    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text)
    teacher: Mapped[str] = mapped_column(String(100), default="Преподаватель")

class Lesson(Base):
    __tablename__ = "lessons"
    id: Mapped[int] = mapped_column(primary_key=True)
    course_id: Mapped[int] = mapped_column(ForeignKey("courses.id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(String(200))
    content: Mapped[str] = mapped_column(Text)
    position: Mapped[int] = mapped_column(Integer, default=1)

class Enrollment(Base):
    __tablename__ = "enrollments"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    course_id: Mapped[int] = mapped_column(ForeignKey("courses.id"))
    __table_args__ = (UniqueConstraint("user_id", "course_id"),)

class LessonProgress(Base):
    __tablename__ = "lesson_progress"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    lesson_id: Mapped[int] = mapped_column(ForeignKey("lessons.id"))
    completed_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    __table_args__ = (UniqueConstraint("user_id", "lesson_id"),)

class RegisterIn(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    email: str
    password: str = Field(min_length=8)

class LoginIn(BaseModel):
    email: str
    password: str

class CourseIn(BaseModel):
    title: str
    description: str
    teacher: str = "Преподаватель"

class LessonIn(BaseModel):
    title: str
    content: str
    position: int = 1

app = FastAPI(title="Cloud LMS API", version="1.0.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

def current_user(authorization: Optional[str] = Header(default=None), db: Session = Depends(get_db)):
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401, "Требуется авторизация")
    token = authorization[7:]
    session = db.query(LoginSession).filter(LoginSession.token == token).first()
    if not session or session.expires_at < datetime.utcnow():
        raise HTTPException(401, "Сессия недействительна или истекла")
    user = db.get(User, session.user_id)
    if not user:
        raise HTTPException(401, "Пользователь не найден")
    return user

def admin_only(user: User = Depends(current_user)):
    if user.role != "admin":
        raise HTTPException(403, "Требуются права администратора")
    return user

@app.on_event("startup")
def startup():
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        admin_email = os.getenv("ADMIN_EMAIL", "admin@lms.local")
        admin_password = os.getenv("ADMIN_PASSWORD", "ChangeMe123!")
        if not db.query(User).filter_by(email=admin_email).first():
            db.add(User(name="Администратор", email=admin_email,
                        password_hash=generate_password_hash(admin_password), role="admin"))
        if db.query(Course).count() == 0:
            c1 = Course(title="Основы Python", description="Базовый синтаксис, типы данных и функции.", teacher="Иван Петров")
            c2 = Course(title="Веб-разработка", description="Основы HTTP, HTML, CSS и REST API.", teacher="Анна Смирнова")
            db.add_all([c1, c2]); db.flush()
            db.add_all([
                Lesson(course_id=c1.id, title="Переменные и типы данных", content="Переменная — именованная область для хранения значения. В Python тип определяется автоматически.", position=1),
                Lesson(course_id=c1.id, title="Условия и циклы", content="Условия if/elif/else и циклы for/while управляют ходом выполнения программы.", position=2),
                Lesson(course_id=c2.id, title="Как работает HTTP", content="HTTP — протокол обмена запросами и ответами между клиентом и сервером.", position=1),
            ])
        db.commit()

@app.get("/api/health")
def health():
    return {"status": "ok", "service": "lms-api"}

@app.post("/api/register")
def register(data: RegisterIn, db: Session = Depends(get_db)):
    email = data.email.lower().strip()
    if db.query(User).filter_by(email=email).first():
        raise HTTPException(409, "Пользователь с таким email уже существует")
    user = User(name=data.name.strip(), email=email, password_hash=generate_password_hash(data.password), role="student")
    db.add(user); db.commit()
    return {"message": "Регистрация выполнена"}

@app.post("/api/login")
def login(data: LoginIn, db: Session = Depends(get_db)):
    user = db.query(User).filter_by(email=data.email.lower().strip()).first()
    if not user or not check_password_hash(user.password_hash, data.password):
        raise HTTPException(401, "Неверный email или пароль")
    token = secrets.token_urlsafe(40)
    db.add(LoginSession(token=token, user_id=user.id, expires_at=datetime.utcnow()+timedelta(hours=12)))
    db.commit()
    return {"token": token, "name": user.name, "role": user.role}

@app.post("/api/logout")
def logout(authorization: Optional[str] = Header(default=None), db: Session = Depends(get_db)):
    if authorization and authorization.startswith("Bearer "):
        db.query(LoginSession).filter_by(token=authorization[7:]).delete()
        db.commit()
    return {"message": "Выход выполнен"}

@app.get("/api/me")
def me(user: User = Depends(current_user)):
    return {"id": user.id, "name": user.name, "email": user.email, "role": user.role}

@app.get("/api/courses")
def courses(db: Session = Depends(get_db), user: User = Depends(current_user)):
    result = []
    for c in db.query(Course).order_by(Course.id).all():
        lessons = db.query(Lesson).filter_by(course_id=c.id).order_by(Lesson.position).all()
        enrolled = db.query(Enrollment).filter_by(user_id=user.id, course_id=c.id).first() is not None
        result.append({"id": c.id, "title": c.title, "description": c.description, "teacher": c.teacher,
                       "enrolled": enrolled, "lessons": [{"id": l.id, "title": l.title, "position": l.position} for l in lessons]})
    return result

@app.post("/api/courses")
def create_course(data: CourseIn, db: Session = Depends(get_db), user: User = Depends(admin_only)):
    c = Course(title=data.title, description=data.description, teacher=data.teacher)
    db.add(c); db.commit(); db.refresh(c)
    return {"id": c.id, "title": c.title}

@app.post("/api/courses/{course_id}/lessons")
def create_lesson(course_id: int, data: LessonIn, db: Session = Depends(get_db), user: User = Depends(admin_only)):
    if not db.get(Course, course_id):
        raise HTTPException(404, "Курс не найден")
    lesson = Lesson(course_id=course_id, title=data.title, content=data.content, position=data.position)
    db.add(lesson); db.commit(); db.refresh(lesson)
    return {"id": lesson.id, "title": lesson.title}

@app.post("/api/courses/{course_id}/enroll")
def enroll(course_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    if not db.get(Course, course_id):
        raise HTTPException(404, "Курс не найден")
    exists = db.query(Enrollment).filter_by(user_id=user.id, course_id=course_id).first()
    if not exists:
        db.add(Enrollment(user_id=user.id, course_id=course_id)); db.commit()
        try:
            celery.send_task("tasks.enrollment_notice", args=[user.email, course_id])
        except Exception:
            pass
    return {"message": "Запись на курс оформлена"}

@app.get("/api/courses/{course_id}/lessons/{lesson_id}")
def get_lesson(course_id: int, lesson_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    if not db.query(Enrollment).filter_by(user_id=user.id, course_id=course_id).first():
        raise HTTPException(403, "Сначала запишитесь на курс")
    lesson = db.query(Lesson).filter_by(id=lesson_id, course_id=course_id).first()
    if not lesson:
        raise HTTPException(404, "Урок не найден")
    done = db.query(LessonProgress).filter_by(user_id=user.id, lesson_id=lesson.id).first() is not None
    return {"id": lesson.id, "title": lesson.title, "content": lesson.content, "completed": done}

@app.post("/api/lessons/{lesson_id}/complete")
def complete_lesson(lesson_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    lesson = db.get(Lesson, lesson_id)
    if not lesson:
        raise HTTPException(404, "Урок не найден")
    if not db.query(Enrollment).filter_by(user_id=user.id, course_id=lesson.course_id).first():
        raise HTTPException(403, "Нет записи на курс")
    if not db.query(LessonProgress).filter_by(user_id=user.id, lesson_id=lesson_id).first():
        db.add(LessonProgress(user_id=user.id, lesson_id=lesson_id)); db.commit()
    return {"message": "Урок отмечен как завершённый"}

@app.get("/api/progress")
def progress(db: Session = Depends(get_db), user: User = Depends(current_user)):
    rows = db.query(Enrollment).filter_by(user_id=user.id).all()
    result = []
    for row in rows:
        total = db.query(Lesson).filter_by(course_id=row.course_id).count()
        done = db.query(LessonProgress).join(Lesson, Lesson.id == LessonProgress.lesson_id).filter(
            LessonProgress.user_id == user.id, Lesson.course_id == row.course_id).count()
        course = db.get(Course, row.course_id)
        result.append({"course": course.title, "completed": done, "total": total,
                       "percent": round(done * 100 / total) if total else 0})
    return result
