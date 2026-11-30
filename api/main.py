import asyncio
from contextlib import asynccontextmanager, suppress
from datetime import datetime, timezone
import os
from pathlib import Path
from typing import Annotated
from uuid import UUID, uuid4

import httpx
from cryptography.fernet import Fernet
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import AsyncConnectionPool
from pydantic import ValidationError

from . import llm
from .extract import extract
from .jobs import BOT, hunt, validate
from .schemas import ApplicationInput, ApplicationOutput, Draft, Filters, Job, Profile, Targets

load_dotenv(Path(__file__).resolve().parents[1] / ".env")
AGENTS = ("Parser", "Matcher", "Hunter", "Validator", "Writer", "Apply & Tracker")


def cipher():
    return Fernet(os.environ["DATA_ENCRYPTION_KEY"].encode())


def encrypt(value):
    return cipher().encrypt(value.model_dump_json().encode())


def decrypt(schema, value):
    return schema.model_validate_json(cipher().decrypt(bytes(value)))


def network():
    return httpx.AsyncClient(timeout=httpx.Timeout(10), follow_redirects=False, trust_env=False, headers={"User-Agent": BOT})


async def progress(app, run, key, value):
    async with app.state.db.connection() as conn:
        await conn.execute("update resumes set progress = progress || %s where id=%s", (Jsonb({key: value}), run))


async def retry(operation):
    for attempt in range(2):
        try:
            return await operation()
        except (httpx.TransportError, TimeoutError):
            if attempt:
                raise
            await asyncio.sleep(1)


async def run_agents(app, row):
    run = row["id"]
    current = AGENTS[0]
    try:
        await progress(app, run, current, "Running")
        text = await asyncio.wait_for(asyncio.to_thread(extract, cipher().decrypt(bytes(row["source"])), row["media_type"]), 25)
        profile = await llm.parse(text)
        await progress(app, run, current, "Done")
        current = AGENTS[1]
        await progress(app, run, current, "Running")
        targets = await llm.match(profile)
        async with app.state.db.connection() as conn:
            await conn.execute("update resumes set profile=%s,targets=%s,source=%s where id=%s",
                               (encrypt(profile), encrypt(targets), b"", run))
        await progress(app, run, current, "Done")
        current = AGENTS[2]
        await progress(app, run, current, "Running")
        async with network() as client:
            found = await retry(lambda: hunt(client, targets, Filters.model_validate(row["filters"])))
            await progress(app, run, "sources", found.sources)
            await progress(app, run, current, "Done")
            current = AGENTS[3]
            await progress(app, run, current, "Running")
            result = await retry(lambda: validate(client, found.jobs))
        await progress(app, run, "rejected", result.rejected)
        async with app.state.db.connection() as conn:
            for job in result.jobs:
                job_id = uuid4()
                await conn.execute("insert into jobs (id,resume_id,job) values (%s,%s,%s)", (job_id, run, Jsonb(job.model_dump())))
                await conn.execute("insert into applications (id) values (%s)", (job_id,))
            await conn.execute("update resumes set phase='done',progress=progress || %s where id=%s", (Jsonb({current: "Done"}), run))
    except Exception:
        async with app.state.db.connection() as conn:
            await conn.execute("update resumes set phase='failed',source=%s,progress=progress || %s where id=%s",
                               (b"", Jsonb({current: "Failed"}), run))


async def worker(app):
    while True:
        try:
            async with app.state.db.connection() as conn:
                await conn.execute("""update resumes set phase='failed',source=%s,
                    progress=progress || '{"system":"The worker stopped. Upload again to retry."}'::jsonb
                    where phase='running' and started_at < now() - interval '15 minutes'""", (b"",))
                cursor = await conn.execute("""update resumes set phase='running',started_at=now()
                    where id=(select id from resumes where phase='queued' order by created_at limit 1 for update skip locked)
                    returning id,source,media_type,filters""")
                row = await cursor.fetchone()
            if row:
                await run_agents(app, row)
                continue
        except Exception as exc:
            print("Worker operation failed:", type(exc).__name__, flush=True)
        await asyncio.sleep(2)


@asynccontextmanager
async def lifespan(app):
    cipher()
    async with AsyncConnectionPool(os.environ["DATABASE_URL"], min_size=1, max_size=5, kwargs={"row_factory": dict_row}) as pool:
        app.state.db = pool
        task = asyncio.create_task(worker(app))
        try:
            yield
        finally:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task


app = FastAPI(title="Get Me a Job", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=[x.strip() for x in os.getenv("WEB_ORIGIN", "http://localhost:3000").split(",") if x.strip()],
                   allow_methods=["GET", "POST", "DELETE"], allow_headers=["Authorization", "Content-Type"])


async def authenticate(authorization: Annotated[str | None, Header()] = None):
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401, "Sign in first.")
    async with httpx.AsyncClient(timeout=8) as client:
        try:
            response = await client.get(os.environ["SUPABASE_URL"].rstrip("/") + "/auth/v1/user",
                                        headers={"apikey": os.environ["SUPABASE_ANON_KEY"], "Authorization": authorization})
            if response.status_code in (401, 403):
                raise HTTPException(401, "Your session expired.")
            response.raise_for_status()
            return UUID(response.json()["id"])
        except (httpx.HTTPError, KeyError, ValueError):
            raise HTTPException(503, "Sign-in verification unavailable.")


@app.middleware("http")
async def browser_cache_policy(request, call_next):
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    return response


Owner = Annotated[UUID, Depends(authenticate)]


@app.get("/health")
async def health():
    return {"ok": True}


@app.post("/runs", status_code=202)
async def upload(owner: Owner, file: Annotated[UploadFile, File()], filters: Annotated[str, Form()] = "{}"):
    if len(filters) > 2000:
        raise HTTPException(422, "Filters are too long.")
    try:
        options = Filters.model_validate_json(filters)
    except ValidationError:
        raise HTTPException(422, "Check the job filters.")
    data = await file.read(5 * 1024 * 1024 + 1)
    name = (file.filename or "").lower()
    if len(data) > 5 * 1024 * 1024:
        raise HTTPException(413, "Resume must be under 5 MB.")
    if name.endswith(".pdf") and data.startswith(b"%PDF-"):
        kind = "pdf"
    elif name.endswith(".docx") and data.startswith(b"PK\x03\x04"):
        kind = "docx"
    else:
        raise HTTPException(415, "Upload a PDF or DOCX.")
    run = uuid4()
    async with app.state.db.connection() as conn:
        await conn.execute("insert into users(id) values(%s) on conflict do nothing", (owner,))
        await conn.execute("select id from users where id=%s for update", (owner,))
        cursor = await conn.execute("""select count(*) as n, count(*) filter(where phase in ('queued','running')) as active
            from resumes where user_id=%s and created_at > now() - interval '1 day'""", (owner,))
        counts = await cursor.fetchone()
        if counts["active"] or counts["n"] >= 6:
            raise HTTPException(429, "Finish the current search or try again tomorrow.")
        await conn.execute("insert into resumes(id,user_id,source,media_type,filters) values(%s,%s,%s,%s,%s)",
                           (run, owner, cipher().encrypt(data), kind, Jsonb(options.model_dump())))
    return {"id": run}


@app.get("/runs")
async def runs(owner: Owner):
    async with app.state.db.connection() as conn:
        cursor = await conn.execute("select id,phase,created_at from resumes where user_id=%s order by created_at desc limit 30", (owner,))
        return await cursor.fetchall()


@app.get("/runs/{run}")
async def get_run(run: UUID, owner: Owner):
    async with app.state.db.connection() as conn:
        cursor = await conn.execute("select id,phase,progress,profile,targets from resumes where id=%s and user_id=%s", (run, owner))
        row = await cursor.fetchone()
        if not row:
            raise HTTPException(404, "Search not found.")
        cursor = await conn.execute("""select j.id,j.job,a.status,a.approved_at,a.follow_up_at from jobs j
            join applications a on a.id=j.id where j.resume_id=%s order by (j.job->>'score')::int desc,j.id""", (run,))
        jobs = await cursor.fetchall()
    row["profile"] = decrypt(Profile, row["profile"]) if row["profile"] else None
    if row["targets"]:
        row["targets"] = decrypt(Targets, row["targets"])
    row["jobs"] = jobs
    return row


@app.delete("/runs/{run}", status_code=204)
async def remove(run: UUID, owner: Owner):
    async with app.state.db.connection() as conn:
        await conn.execute("delete from resumes where id=%s and user_id=%s", (run, owner))


async def lookup(conn, job, owner, *, lock=False):
    query = """select j.job,r.profile,a.* from jobs j join resumes r on r.id=j.resume_id
        join applications a on a.id=j.id where j.id=%s and r.user_id=%s"""
    cursor = await conn.execute(query + (" for update of a" if lock else ""), (job, owner))
    row = await cursor.fetchone()
    if not row:
        raise HTTPException(404, "Job not found.")
    return row


@app.post("/jobs/{job}/draft")
async def draft_job(job: UUID, owner: Owner):
    async with app.state.db.connection() as conn:
        row = await lookup(conn, job, owner)
        if row["draft"]:
            return decrypt(Draft, row["draft"])
    try:
        draft = await llm.write(decrypt(Profile, row["profile"]), Job.model_validate(row["job"]))
    except Exception:
        raise HTTPException(503, "A grounded draft could not be generated. Try again.")
    async with app.state.db.connection() as conn:
        row = await lookup(conn, job, owner, lock=True)
        if row["draft"]:
            return decrypt(Draft, row["draft"])
        await conn.execute("update applications set draft=%s,status='Ready' where id=%s", (encrypt(draft), job))
    return draft


@app.post("/jobs/{job}/status", response_model=ApplicationOutput)
async def change_status(job: UUID, payload: ApplicationInput, owner: Owner):
    if payload.action == "approve":
        async with app.state.db.connection() as conn:
            row = await lookup(conn, job, owner)
        async with network() as client:
            if not (await validate(client, [Job.model_validate(row["job"])])).jobs:
                raise HTTPException(409, "This application link could no longer be verified.")
    async with app.state.db.connection() as conn:
        await conn.execute("select id from users where id=%s for update", (owner,))
        row = await lookup(conn, job, owner, lock=True)
        if payload.action == "approve":
            if not row["draft"] or row["status"] not in {"Ready", "Failed"}:
                raise HTTPException(409, "Prepare a draft before approval.")
            today = datetime.now(timezone.utc).date()
            if row["approved_day"] != today:
                cursor = await conn.execute("""select count(*) as n from applications a join jobs j on j.id=a.id
                    join resumes r on r.id=j.resume_id where r.user_id=%s and a.approved_day=%s""", (owner, today))
                if (await cursor.fetchone())["n"] >= payload.daily_limit:
                    raise HTTPException(429, "Daily approval limit reached.")
            await conn.execute("update applications set approved_day=%s,approved_at=now(),status='Ready' where id=%s", (today, job))
        elif payload.action == "applied" and row["approved_at"] and row["status"] == "Ready":
            await conn.execute("update applications set status='Applied',submitted_at=now(),follow_up_at=now()+interval '7 days' where id=%s", (job,))
        elif payload.action == "failed" and row["approved_at"] and row["status"] == "Ready":
            await conn.execute("update applications set status='Failed' where id=%s", (job,))
        elif payload.action == "interview" and row["status"] == "Applied":
            await conn.execute("update applications set status='Interview',follow_up_at=null where id=%s", (job,))
        else:
            raise HTTPException(409, "That action is unavailable for this application.")
        row = await lookup(conn, job, owner)
        return ApplicationOutput(status=row["status"], follow_up_at=row["follow_up_at"].isoformat() if row["follow_up_at"] else None)


@app.get("/jobs/{job}/handoff")
async def handoff(job: UUID, owner: Owner):
    async with app.state.db.connection() as conn:
        row = await lookup(conn, job, owner)
    if row["status"] != "Ready" or row["approved_day"] != datetime.now(timezone.utc).date():
        raise HTTPException(409, "Approve this application today before downloading its handoff.")
    profile = decrypt(Profile, row["profile"])
    return {"url": row["job"]["url"], "name": profile.name, "email": profile.email,
            "phone": profile.phone, "draft": decrypt(Draft, row["draft"])}
