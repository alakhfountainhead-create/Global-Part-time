import os
import asyncio
from datetime import datetime, timezone
from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command, CommandStart
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.fsm.state import StatesGroup, State
from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.memory import MemoryStorage
from sqlalchemy import String, Integer, DateTime, Text, ForeignKey, select
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
ADMIN_IDS = {int(x.strip()) for x in os.getenv("ADMIN_IDS", "").split(",") if x.strip()}
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite+aiosqlite:///./jobs.db")
# Railway may provide postgres:// or postgresql://; async SQLAlchemy needs asyncpg.
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql+asyncpg://", 1)
elif DATABASE_URL.startswith("postgresql://") and "+asyncpg" not in DATABASE_URL:
    DATABASE_URL = DATABASE_URL.replace("postgresql://", "postgresql+asyncpg://", 1)

engine = create_async_engine(DATABASE_URL, pool_pre_ping=True)
Session = async_sessionmaker(engine, expire_on_commit=False)

class Base(DeclarativeBase): pass

class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    telegram_id: Mapped[int] = mapped_column(Integer, unique=True, index=True)
    name: Mapped[str] = mapped_column(String(160))
    role: Mapped[str] = mapped_column(String(20))
    contact: Mapped[str] = mapped_column(String(160))
    status: Mapped[str] = mapped_column(String(20), default="pending")

class Job(Base):
    __tablename__ = "jobs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    employer_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    title: Mapped[str] = mapped_column(String(180))
    description: Mapped[str] = mapped_column(Text)
    location: Mapped[str] = mapped_column(String(160))
    status: Mapped[str] = mapped_column(String(20), default="pending")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))

class Application(Base):
    __tablename__ = "applications"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id"))
    worker_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    status: Mapped[str] = mapped_column(String(20), default="pending")

class Register(StatesGroup):
    name = State()
    role = State()
    contact = State()

class PostJob(StatesGroup):
    title = State()
    description = State()
    location = State()

dp = Dispatcher(storage=MemoryStorage())

async def db():
    return Session()

async def is_admin(tid: int) -> bool:
    return tid in ADMIN_IDS

@dp.message(CommandStart())
async def start(m: Message):
    await m.answer(
        "🌍 Welcome to Global Part-Time Jobs!\n\n"
        "Find part-time opportunities or hire globally.\n\n"
        "Commands:\n/register - create worker/employer profile\n/postjob - post a job (verified employers)\n/jobs - browse approved jobs\n/myapps - view your applications"
    )

@dp.message(Command("register"))
async def register(m: Message, state: FSMContext):
    await state.set_state(Register.name)
    await m.answer("Please enter your full name:")

@dp.message(Register.name)
async def reg_name(m: Message, state: FSMContext):
    await state.update_data(name=m.text[:160])
    await state.set_state(Register.role)
    kb = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="I'm looking for work", callback_data="role:worker"),
        InlineKeyboardButton(text="I'm hiring", callback_data="role:employer")
    ]])
    await m.answer("Choose your account type:", reply_markup=kb)

@dp.callback_query(F.data.startswith("role:"))
async def reg_role(c: CallbackQuery, state: FSMContext):
    await state.update_data(role=c.data.split(":")[1])
    await state.set_state(Register.contact)
    await c.message.answer("Enter your contact details (email, phone, or preferred contact):")
    await c.answer()

@dp.message(Register.contact)
async def reg_contact(m: Message, state: FSMContext):
    data = await state.get_data()
    async with Session() as s:
        existing = await s.scalar(select(User).where(User.telegram_id == m.from_user.id))
        if existing:
            existing.name, existing.role, existing.contact, existing.status = data["name"], data["role"], m.text[:160], "pending"
        else:
            s.add(User(telegram_id=m.from_user.id, name=data["name"], role=data["role"], contact=m.text[:160], status="pending"))
        await s.commit()
    await state.clear()
    await m.answer("Your registration has been submitted for verification. You can use the platform after admin approval.")
    for admin in ADMIN_IDS:
        try: await m.bot.send_message(admin, f"New registration awaiting review:\nUser ID: {m.from_user.id}\nName: {data['name']}\nRole: {data['role']}\nApprove with /approve {m.from_user.id}")
        except Exception: pass

@dp.message(Command("approve"))
async def approve(m: Message):
    if not await is_admin(m.from_user.id): return
    parts = (m.text or "").split()
    if len(parts) != 2 or not parts[1].isdigit():
        return await m.answer("Usage: /approve TELEGRAM_USER_ID")
    async with Session() as s:
        u = await s.scalar(select(User).where(User.telegram_id == int(parts[1])))
        if not u: return await m.answer("User not found.")
        u.status = "approved"
        await s.commit()
    await m.answer("User approved.")
    try: await m.bot.send_message(u.telegram_id, "Your Global Part-Time Jobs account is verified. You can now use the platform.")
    except Exception: pass

@dp.message(Command("pending"))
async def pending(m: Message):
    if not await is_admin(m.from_user.id): return
    async with Session() as s:
        users = (await s.scalars(select(User).where(User.status == "pending"))).all()
    if not users: return await m.answer("No pending registrations.")
    await m.answer("\n\n".join(f"{u.name} | {u.role} | Telegram ID: {u.telegram_id}" for u in users))

@dp.message(Command("postjob"))
async def postjob(m: Message, state: FSMContext):
    async with Session() as s:
        u = await s.scalar(select(User).where(User.telegram_id == m.from_user.id, User.status == "approved", User.role == "employer"))
    if not u: return await m.answer("Only verified employers can post jobs. Register with /register and wait for verification.")
    await state.set_state(PostJob.title)
    await m.answer("Enter the job title:")

@dp.message(PostJob.title)
async def job_title(m: Message, state: FSMContext):
    await state.update_data(title=m.text[:180])
    await state.set_state(PostJob.description)
    await m.answer("Describe the job, duties, pay (if applicable), and requirements:")

@dp.message(PostJob.description)
async def job_desc(m: Message, state: FSMContext):
    await state.update_data(description=m.text[:4000])
    await state.set_state(PostJob.location)
    await m.answer("Enter the city/country or write Remote:")

@dp.message(PostJob.location)
async def job_location(m: Message, state: FSMContext):
    d = await state.get_data()
    async with Session() as s:
        u = await s.scalar(select(User).where(User.telegram_id == m.from_user.id))
        job = Job(employer_id=u.id, title=d["title"], description=d["description"], location=m.text[:160])
        s.add(job); await s.commit(); jid = job.id
    await state.clear()
    await m.answer(f"Job #{jid} submitted for admin review.")
    for admin in ADMIN_IDS:
        try: await m.bot.send_message(admin, f"Job awaiting approval: #{jid}\n{d['title']}\nLocation: {m.text}\nApprove with /jobapprove {jid}")
        except Exception: pass

@dp.message(Command("jobapprove"))
async def jobapprove(m: Message):
    if not await is_admin(m.from_user.id): return
    p = (m.text or "").split()
    if len(p) != 2 or not p[1].isdigit(): return await m.answer("Usage: /jobapprove JOB_ID")
    async with Session() as s:
        j = await s.get(Job, int(p[1]))
        if not j: return await m.answer("Job not found.")
        j.status = "open"; await s.commit()
    await m.answer("Job approved and published.")

@dp.message(Command("jobs"))
async def jobs(m: Message):
    async with Session() as s:
        jobs = (await s.scalars(select(Job).where(Job.status == "open").order_by(Job.id.desc()).limit(10))).all()
    if not jobs: return await m.answer("No approved jobs are available yet.")
    for j in jobs:
        kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="Apply", callback_data=f"apply:{j.id}")]])
        await m.answer(f"🌍 Job #{j.id}: {j.title}\nLocation: {j.location}\n\n{j.description}", reply_markup=kb)

@dp.callback_query(F.data.startswith("apply:"))
async def apply(c: CallbackQuery):
    jid = int(c.data.split(":")[1])
    async with Session() as s:
        worker = await s.scalar(select(User).where(User.telegram_id == c.from_user.id, User.status == "approved", User.role == "worker"))
        job = await s.get(Job, jid)
        if not worker or not job or job.status != "open":
            await c.answer("You need an approved worker profile and an open job.", show_alert=True); return
        existing = await s.scalar(select(Application).where(Application.job_id == jid, Application.worker_id == worker.id))
        if existing:
            await c.answer("You have already applied.", show_alert=True); return
        s.add(Application(job_id=jid, worker_id=worker.id)); await s.commit()
        employer = await s.get(User, job.employer_id)
    try: await c.bot.send_message(employer.telegram_id, f"New application for job #{jid} ({job.title}). Review with /applicants {jid}")
    except Exception: pass
    await c.answer("Application submitted.")
    await c.message.answer("Your application has been submitted. Your contact details remain private until the employer accepts.")

@dp.message(Command("applicants"))
async def applicants(m: Message):
    p = (m.text or "").split()
    if len(p) != 2 or not p[1].isdigit(): return await m.answer("Usage: /applicants JOB_ID")
    async with Session() as s:
        employer = await s.scalar(select(User).where(User.telegram_id == m.from_user.id, User.status == "approved", User.role == "employer"))
        job = await s.get(Job, int(p[1]))
        if not employer or not job or job.employer_id != employer.id: return await m.answer("You cannot view applicants for this job.")
        apps = (await s.scalars(select(Application).where(Application.job_id == job.id))).all()
        details = []
        for a in apps:
            w = await s.get(User, a.worker_id)
            details.append((a.id, w.name, a.status))
    if not details: return await m.answer("No applications yet.")
    for aid, name, status in details:
        kb = InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="Accept", callback_data=f"decision:accept:{aid}"),
            InlineKeyboardButton(text="Reject", callback_data=f"decision:reject:{aid}")
        ]])
        await m.answer(f"Application #{aid}\nApplicant: {name}\nStatus: {status}", reply_markup=kb)

@dp.callback_query(F.data.startswith("decision:"))
async def decision(c: CallbackQuery):
    _, decision, aid_s = c.data.split(":")
    async with Session() as s:
        a = await s.get(Application, int(aid_s))
        if not a: await c.answer("Application not found.", show_alert=True); return
        j = await s.get(Job, a.job_id)
        employer = await s.scalar(select(User).where(User.telegram_id == c.from_user.id, User.id == j.employer_id))
        if not employer: await c.answer("Not authorized.", show_alert=True); return
        a.status = decision
        worker = await s.get(User, a.worker_id)
        await s.commit()
    if decision == "accept":
        await c.bot.send_message(worker.telegram_id, f"Your application for '{j.title}' was accepted.\nEmployer contact: {employer.contact}")
        await c.bot.send_message(employer.telegram_id, f"You accepted {worker.name}.\nWorker contact: {worker.contact}")
        await c.answer("Accepted. Contact details shared.")
    else:
        await c.bot.send_message(worker.telegram_id, f"Your application for '{j.title}' was not selected.")
        await c.answer("Application rejected.")

@dp.message(Command("myapps"))
async def myapps(m: Message):
    async with Session() as s:
        u = await s.scalar(select(User).where(User.telegram_id == m.from_user.id))
        if not u: return await m.answer("Register first with /register.")
        apps = (await s.scalars(select(Application).where(Application.worker_id == u.id))).all()
        lines = []
        for a in apps:
            j = await s.get(Job, a.job_id)
            lines.append(f"Job #{j.id}: {j.title} — {a.status}")
    await m.answer("\n".join(lines) if lines else "You have no applications yet.")

async def main():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    bot = Bot(TOKEN)
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
