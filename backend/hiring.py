"""Careers (public job posts + application form) and Hiring (staff portal), with per-employee rights.

Public (no login)
  GET  /api/careers/jobs                        open posts shown on the site
  GET  /api/careers/jobs/{code}                 one post + its form (no answer keys)
  POST /api/careers/apply                       answers -> {ref, token}; application is "incomplete"
  PUT  /api/careers/apply/{ref}/{cv|video}      file body (streamed, size and type checked)
  POST /api/careers/apply/{ref}/finish          needs the CV and the video; marks it complete, sends mails

Staff portal (employee login + rights below; role 'admin' has every right)
  /api/hr/me, /api/hr/notifications, /api/hr/jobs, /api/hr/applications..., /api/hr/rights

A post leaves the site the moment it is paused, closed or filled. It is filled automatically when the
number of applications marked "selected" reaches its openings.

Files live in <data dir>/hr/applications/<ref>/ (next to the database, outside the web root) and are
only ever served to a signed-in employee with the hiring.view right.
"""
import csv
import io
import json
import os
import re
import secrets
import shutil
import time
from collections import defaultdict, deque
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import HTTPException, Request
from fastapi.responses import FileResponse, Response
from starlette.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

import access
import hiring_mail as MAIL
import hiring_questions as HQ
import hiring_safety as SAFE
import threading

PERMS = {k: v[1] for k, v in access.PERMS.items() if k.startswith(("hiring.", "jobs."))}

STATUSES = ("new", "shortlisted", "interview", "selected", "on_hold", "rejected")
JOB_STATUSES = ("open", "paused", "filled", "closed")
QUALIFICATIONS = ("10th", "12th", "Diploma", "Graduate", "Post-graduate", "Doctorate", "Other")

CV_MAX = 5 * 1024 * 1024
VIDEO_MAX = 95 * 1024 * 1024  # stays under the 100 MB request limit of a Cloudflare proxy
EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]+\.[A-Za-z]{2,}$")
URL_RE = re.compile(r"^https?://[^\s]{3,300}$")
CODE_RE = re.compile(r"^[A-Z]{2,4}\d{2,4}$")

_hits = defaultdict(deque)


def _now():
    return datetime.now(timezone.utc)


def _iso(dt=None):
    return (dt or _now()).isoformat(timespec="seconds")


def _rate(key, limit, window):
    now = time.time()
    q = _hits[key]
    while q and now - q[0] > window:
        q.popleft()
    if len(q) >= limit:
        return False
    q.append(now)
    return True


def _lines(text):
    return [l.strip(" -•\t") for l in (text or "").splitlines() if l.strip(" -•\t")]


def _sniff(kind, head):
    """File type from its first bytes (never trust the name the browser sends)."""
    if kind == "cv":
        if head.startswith(b"%PDF"):
            return ".pdf", "application/pdf"
        if head.startswith(b"PK\x03\x04"):
            return ".docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        return None
    if head.startswith(b"\x1a\x45\xdf\xa3"):
        return ".webm", "video/webm"
    if head[4:8] == b"ftyp":
        brand = head[8:12]
        if brand.startswith(b"qt"):
            return ".mov", "video/quicktime"
        return ".mp4", "video/mp4"
    return None


MIME = {".pdf": "application/pdf", ".doc": "application/msword",
        ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        ".webm": "video/webm", ".mp4": "video/mp4", ".mov": "video/quicktime"}


def send_mail(to, subject, body):
    return MAIL.send(to, subject, body)


# ------------------------------------------------------------------ request bodies
class ApplyIn(BaseModel):
    job: str = Field(max_length=12)
    name: str = Field(default="", max_length=80)
    email: str = Field(default="", max_length=160)
    phone: str = Field(default="", max_length=20)
    city: str = Field(default="", max_length=80)
    qualification: str = Field(default="", max_length=30)
    degree: str = Field(default="", max_length=120)
    institute: str = Field(default="", max_length=160)
    passing_year: int | None = None
    grade: str = Field(default="", max_length=30)
    total_exp: float | None = None
    relevant_exp: float | None = None
    current_ctc: float | None = None
    expected_ctc: float | None = None
    notice_days: int | None = None
    current_company: str = Field(default="", max_length=120)
    linkedin: str = Field(default="", max_length=300)
    answers: dict = Field(default_factory=dict)
    grammar: dict = Field(default_factory=dict)
    grammar_seconds: int | None = None
    rapid: dict = Field(default_factory=dict)
    assignment: str = Field(default="", max_length=4000)
    consent: bool = False
    website: str = Field(default="", max_length=200)  # honeypot
    captcha: str = Field(default="", max_length=2048)
    test_result: str = Field(default="", max_length=4000)


class AppPatch(BaseModel):
    status: str | None = None
    send_regret: bool = True
    rating: int | None = None
    notes: str | None = Field(default=None, max_length=4000)


class JobIn(BaseModel):
    code: str = Field(default="", max_length=12)
    title: str = Field(default="", max_length=120)
    department: str = Field(default="", max_length=80)
    location: str = Field(default="", max_length=120)
    work_mode: str = Field(default="", max_length=40)
    job_type: str = Field(default="", max_length=40)
    experience: str = Field(default="", max_length=60)
    openings: int | None = None
    salary_note: str = Field(default="", max_length=120)
    summary: str = Field(default="", max_length=600)
    responsibilities: str = Field(default="", max_length=4000)
    requirements: str = Field(default="", max_length=4000)
    question_set: str = Field(default="", max_length=12)
    status: str | None = None
    closes_on: str = Field(default="", max_length=10)


class RightsIn(BaseModel):
    perms: list[str] = Field(default_factory=list)


# ------------------------------------------------------------------ module
def register(app, db, get_session, audit, data_dir):
    files_root = Path(data_dir) / "hr" / "applications"
    files_root.mkdir(parents=True, exist_ok=True)

    with closing(db()) as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS jobs (
            id INTEGER PRIMARY KEY AUTOINCREMENT, code TEXT UNIQUE NOT NULL, title TEXT NOT NULL,
            department TEXT, location TEXT, work_mode TEXT, job_type TEXT, experience TEXT,
            openings INTEGER NOT NULL DEFAULT 1, salary_note TEXT, summary TEXT, responsibilities TEXT,
            requirements TEXT, question_set TEXT, status TEXT NOT NULL DEFAULT 'open', closes_on TEXT,
            created_by TEXT, created_at TEXT, updated_at TEXT, opened_at TEXT);
        CREATE TABLE IF NOT EXISTS job_applications (
            id INTEGER PRIMARY KEY AUTOINCREMENT, ref TEXT UNIQUE NOT NULL, job_id INTEGER NOT NULL,
            job_code TEXT, name TEXT, email TEXT, phone TEXT, city TEXT, qualification TEXT, degree TEXT,
            institute TEXT, passing_year INTEGER, grade TEXT, total_exp REAL, relevant_exp REAL,
            current_ctc REAL, expected_ctc REAL, notice_days INTEGER, current_company TEXT, linkedin TEXT,
            answers TEXT, grammar TEXT, grammar_score INTEGER, grammar_total INTEGER, grammar_seconds INTEGER,
            rapid TEXT, assignment TEXT, cv_file TEXT, cv_size INTEGER, video_file TEXT, video_size INTEGER,
            status TEXT NOT NULL DEFAULT 'new', rating INTEGER, notes TEXT, complete INTEGER NOT NULL DEFAULT 0,
            upload_token TEXT, ip TEXT, user_agent TEXT, created_at TEXT, submitted_at TEXT,
            updated_at TEXT, updated_by TEXT);
        CREATE INDEX IF NOT EXISTS ix_app_job ON job_applications(job_id, complete, status);
        CREATE INDEX IF NOT EXISTS ix_app_email ON job_applications(email);
        CREATE TABLE IF NOT EXISTS staff_notifications (
            id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT, kind TEXT, title TEXT, body TEXT, link TEXT, perm TEXT);
        CREATE TABLE IF NOT EXISTS staff_notification_reads (
            notif_id INTEGER NOT NULL, employee_id INTEGER NOT NULL, PRIMARY KEY (notif_id, employee_id));
        """)
        have = [r[1] for r in conn.execute("PRAGMA table_info(job_applications)")]
        for col in ("ack_sent_at TEXT", "followup_sent_at TEXT", "regret_sent_at TEXT", "video_seconds REAL"):
            if col.split()[0] not in have:
                conn.execute("ALTER TABLE job_applications ADD COLUMN " + col)
        if not conn.execute("SELECT 1 FROM jobs LIMIT 1").fetchone():
            for j in HQ.SEED_JOBS:
                conn.execute(
                    """INSERT INTO jobs (code,title,department,location,work_mode,job_type,experience,openings,summary,
                       responsibilities,requirements,question_set,status,created_by,created_at,updated_at,opened_at)
                       VALUES (?,?,?,?,?,?,?,?,?,?,?,?,'open','system',?,?,?)""",
                    (j["code"], j["title"], j["department"], "Greater Noida West, Uttar Pradesh", "Office",
                     "Full-time", j["experience"], 1, j["summary"], j["responsibilities"], j["requirements"],
                     j["code"], _iso(), _iso(), _iso()))
        conn.commit()

    # ---------------- who is asking
    def employee(request):
        return access.employee(db, get_session, request)

    def need(request, perm=None):
        e = employee(request)
        if not e:
            raise HTTPException(status_code=401, detail="Please sign in.")
        if perm and perm not in e["perms"]:
            raise HTTPException(status_code=403, detail="You don't have the right for this. Ask the admin.")
        return e

    def need_any(request, *perms):
        e = need(request)
        if not any(p in e["perms"] for p in perms):
            raise HTTPException(status_code=403, detail="You don't have the right for this. Ask the admin.")
        return e

    def notify(kind, title, body="", link="", perm=""):
        with closing(db()) as conn:
            conn.execute("INSERT INTO staff_notifications (at,kind,title,body,link,perm) VALUES (?,?,?,?,?,?)",
                         (_iso(), kind, title[:200], body[:500], link[:200], perm))
            conn.commit()

    # ---------------- jobs helpers
    def job_public(r):
        return {"code": r["code"], "title": r["title"], "department": r["department"], "location": r["location"],
                "work_mode": r["work_mode"], "job_type": r["job_type"], "experience": r["experience"],
                "openings": r["openings"], "salary_note": r["salary_note"] or "", "summary": r["summary"] or "",
                "responsibilities": _lines(r["responsibilities"]), "requirements": _lines(r["requirements"]),
                "posted_at": r["opened_at"] or r["created_at"], "closes_on": r["closes_on"] or ""}

    def is_open(r):
        if r["status"] != "open":
            return False
        if r["closes_on"]:
            try:
                return datetime.fromisoformat(r["closes_on"]).date() >= _now().date()
            except ValueError:
                return True
        return True

    def form_spec(r):
        return HQ.form_for(r["question_set"] or r["code"])

    def cleanup_incomplete():
        cutoff = _iso(_now() - timedelta(hours=24))
        with closing(db()) as conn:
            rows = conn.execute("SELECT id,ref FROM job_applications WHERE complete=0 AND created_at<?", (cutoff,)).fetchall()
            for r in rows:
                shutil.rmtree(files_root / r["ref"], ignore_errors=True)
                conn.execute("DELETE FROM job_applications WHERE id=?", (r["id"],))
            conn.commit()

    # ================================================================ public
    @app.get("/api/careers/jobs")
    def careers_jobs():
        with closing(db()) as conn:
            rows = conn.execute("SELECT * FROM jobs ORDER BY code").fetchall()
        return {"jobs": [job_public(r) for r in rows if is_open(r)]}

    @app.get("/api/careers/jobs/{code}")
    def careers_job(code: str):
        with closing(db()) as conn:
            r = conn.execute("SELECT * FROM jobs WHERE code=?", (code.upper()[:12],)).fetchone()
        if not r:
            raise HTTPException(status_code=404, detail="This job post does not exist.")
        if not is_open(r):
            return {"open": False, "job": {"code": r["code"], "title": r["title"]}}
        return {"open": True, "job": job_public(r), "form": form_spec(r), "qualifications": QUALIFICATIONS}

    def check_answers(spec, body, spec_job):
        errs = []

        def bad(msg, step=0, field=""):
            errs.append({"msg": msg, "step": step, "field": field})

        name = body.name.strip()
        if len(name) < 2:
            bad("Enter your full name.", 0, "name")
        if not EMAIL_RE.match(body.email.strip()):
            bad("Enter a valid email address.", 0, "email")
        digits = re.sub(r"\D", "", body.phone)
        if digits.startswith("91") and len(digits) == 12:
            digits = digits[2:]
        if not re.fullmatch(r"[6-9]\d{9}", digits):
            bad("Enter a valid 10-digit mobile number.", 0, "phone")
        if len(body.city.strip()) < 2:
            bad("Enter your current city.", 0, "city")
        if body.qualification not in QUALIFICATIONS:
            bad("Choose your highest qualification.", 1, "qualification")
        if not body.grade.strip():
            bad("Enter your grade or percentage.", 1, "grade")
        if body.passing_year is not None and not (1970 <= body.passing_year <= _now().year + 1):
            bad("Passing year looks wrong.", 1, "passing_year")
        for label, v, hi, key in (("Total experience", body.total_exp, 45, "total_exp"),
                                  ("Relevant experience", body.relevant_exp, 45, "relevant_exp"),
                                  ("Current salary", body.current_ctc, 500, "current_ctc"),
                                  ("Expected salary", body.expected_ctc, 500, "expected_ctc")):
            if v is None or v < 0 or v > hi:
                bad(label + " is missing or looks wrong.", 1, key)
        if body.notice_days is None or not (0 <= body.notice_days <= 180):
            bad("Enter your notice period in days (0 if you can join now).", 1, "notice_days")
        if body.linkedin and not URL_RE.match(body.linkedin.strip()):
            bad("LinkedIn link must start with https://", 0, "linkedin")
        if not body.consent:
            bad("Please accept the declaration at the end of the form.", 5, "consent")

        clean = {}
        for q in spec["common"] + spec["questions"]:
            a = body.answers.get(q["id"])
            t = q["type"]
            if t == "yesno":
                v = (a or {}).get("v") if isinstance(a, dict) else None
                if v not in ("yes", "no"):
                    bad("Answer: " + q["q"], 2, "q:" + q["id"])
                    continue
                d = str((a or {}).get("detail") or "")[:300].strip()
                clean[q["id"]] = {"v": v, "detail": d if v == "yes" else ""}
            elif t == "select":
                if a not in q["options"]:
                    bad("Choose an answer: " + q["q"], 2, "q:" + q["id"])
                    continue
                clean[q["id"]] = a
            elif t == "multi":
                vals = [x for x in (a or []) if x in q["options"]] if isinstance(a, list) else []
                if not vals:
                    bad("Pick at least one: " + q["q"], 2, "q:" + q["id"])
                    continue
                clean[q["id"]] = vals
            elif t == "number":
                try:
                    n = float(a)
                except (TypeError, ValueError):
                    bad("Enter a number: " + q["q"], 2, "q:" + q["id"])
                    continue
                if n < q.get("min", 0) or n > q.get("max", 1e9):
                    bad("Number out of range: " + q["q"], 2, "q:" + q["id"])
                    continue
                clean[q["id"]] = n
            elif t == "url":
                v = str(a or "").strip()
                if v and not URL_RE.match(v):
                    bad("Link must start with https://  (" + q["q"] + ")", 2, "q:" + q["id"])
                    continue
                clean[q["id"]] = v
            else:
                v = str(a or "").strip()
                if len(v) < 2:
                    bad("Answer: " + q["q"], 2, "q:" + q["id"])
                    continue
                clean[q["id"]] = v[:1500 if t == "long" else 300]

        grammar = {}
        res = SAFE.read_result(body.test_result, spec_job)
        if not res:
            bad("Please take the English test again (it was not finished in time or the page was reopened).", 3, "")
        else:
            for g in spec["grammar"]:
                v = res[0].get(g["id"])
                if not isinstance(v, int) or not (0 <= v < len(g["options"])):
                    bad("Finish the English test (every question).", 3, "")
                    break
                grammar[g["id"]] = v
            body.grammar_seconds = res[1]

        rapid = {}
        for r in spec["rapid"]:
            v = str(body.rapid.get(r["id"]) or "").strip()
            if len(v) < 2:
                bad("Answer every rapid-round question.", 4, "")
                break
            rapid[r["id"]] = v[:400]

        if len(body.assignment.strip()) < 80:
            bad("Write the assignment (at least a few lines).", 4, "assignment")
        return errs, clean, grammar, rapid, digits

    # ---------------- timed English test: the clock runs on the server, the result is signed
    class TestIn(BaseModel):
        job: str = Field(max_length=12)
        token: str = Field(default="", max_length=200)
        grammar: dict = Field(default_factory=dict)

    def open_job(code):
        with closing(db()) as conn:
            job = conn.execute("SELECT * FROM jobs WHERE code=?", (code.upper()[:12],)).fetchone()
        if not job or not is_open(job):
            raise HTTPException(status_code=410, detail="This position is closed.")
        return job

    @app.post("/api/careers/test/start")
    def test_start(b: TestIn, request: Request):
        ip = (request.headers.get("x-real-ip") or (request.client.host if request.client else ""))[:64]
        if not _rate("test:" + ip, 30, 3600):
            raise HTTPException(status_code=429, detail="Too many tries. Try again in an hour.")
        job = open_job(b.job)
        if b.token:                       # page reopened: keep the same clock if it is still running
            ts = SAFE.test_started(b.token, job["code"])
            if ts and time.time() - ts < SAFE.TEST_SECONDS:
                return {"token": b.token, "started": ts, "now": int(time.time()), "limit": SAFE.TEST_SECONDS}
        return SAFE.test_start(job["code"])

    @app.post("/api/careers/test/submit")
    def test_submit(b: TestIn):
        job = open_job(b.job)
        ts = SAFE.test_started(b.token, job["code"])
        if not ts:
            raise HTTPException(status_code=410, detail="The test has to be started again.")
        secs = int(time.time() - ts)
        if secs > SAFE.TEST_SECONDS + SAFE.TEST_GRACE:
            raise HTTPException(status_code=410, detail="Time is over (5 minutes). The English test starts again.")
        spec = form_spec(job)
        g = {}
        for q in spec["grammar"]:
            v = b.grammar.get(q["id"])
            if not isinstance(v, int) or not (0 <= v < len(q["options"])):
                raise HTTPException(status_code=422, detail="Answer every question of the English test.")
            g[q["id"]] = v
        return {"result": SAFE.test_result(job["code"], g, min(secs, SAFE.TEST_SECONDS)), "seconds": min(secs, SAFE.TEST_SECONDS)}

    # ---------------- check a CV as soon as it is chosen (nothing is stored)
    @app.post("/api/careers/check-cv")
    async def check_cv_now(request: Request):
        ip = (request.headers.get("x-real-ip") or (request.client.host if request.client else ""))[:64]
        if not _rate("cvchk:" + ip, 40, 3600):
            raise HTTPException(status_code=429, detail="Too many files checked. Try again in an hour.")
        if int(request.headers.get("content-length") or 0) > CV_MAX:
            raise HTTPException(status_code=413, detail="Your CV is larger than 5 MB. Please make it smaller (save as PDF) and choose it again.")
        import tempfile
        size, head = 0, b""
        with tempfile.NamedTemporaryFile(prefix="cvchk-", delete=True) as tmp:
            async for chunk in request.stream():
                size += len(chunk)
                if size > CV_MAX:
                    raise HTTPException(status_code=413, detail="Your CV is larger than 5 MB. Please make it smaller (save as PDF) and choose it again.")
                if len(head) < 16:
                    head += chunk[:16 - len(head)]
                tmp.write(chunk)
            tmp.flush()
            kind = _sniff("cv", head)
            if not size or not kind:
                raise HTTPException(status_code=415, detail="This file is not a PDF or Word .docx. Old .doc files: open in Word and save as PDF.")
            problem = await run_in_threadpool(SAFE.check_cv, tmp.name, kind[0])
        if problem:
            raise HTTPException(status_code=415, detail=problem)
        return {"ok": True, "size": size}

    @app.get("/api/careers/challenge")
    def careers_challenge(request: Request):
        ip = (request.headers.get("x-real-ip") or (request.client.host if request.client else ""))[:64]
        if not _rate("chal:" + ip, 60, 3600):
            raise HTTPException(status_code=429, detail="Too many requests. Try again later.")
        cfg = SAFE.config()
        if cfg["provider"] == "builtin":
            cfg.update(SAFE.new_challenge())
        return cfg

    @app.post("/api/careers/apply")
    def apply(body: ApplyIn, request: Request):
        ip = (request.headers.get("x-real-ip") or (request.client.host if request.client else ""))[:64]
        if body.website:
            raise HTTPException(status_code=400, detail="Could not submit.")
        if not _rate("apply:" + ip, 6, 3600):
            raise HTTPException(status_code=429, detail="Too many applications from this connection. Try again in an hour.")
        bad = SAFE.verify(body.captcha, ip)
        if bad:
            raise HTTPException(status_code=400, detail=bad)
        cleanup_incomplete()
        with closing(db()) as conn:
            job = conn.execute("SELECT * FROM jobs WHERE code=?", (body.job.upper()[:12],)).fetchone()
        if not job or not is_open(job):
            raise HTTPException(status_code=410, detail="This position is closed.")
        spec = form_spec(job)
        errs, answers, grammar, rapid, phone = check_answers(spec, body, job["code"])
        if errs:
            raise HTTPException(status_code=422, detail=errs[0]["msg"],
                                headers={"X-Errors": str(len(errs)), "X-Form-Step": str(errs[0]["step"]),
                                         "X-Form-Field": errs[0]["field"]})
        email = body.email.strip().lower()
        since = _iso(_now() - timedelta(days=60))
        with closing(db()) as conn:
            dup = conn.execute("SELECT ref FROM job_applications WHERE job_id=? AND email=? AND complete=1 AND submitted_at>?",
                               (job["id"], email, since)).fetchone()
            if dup:
                raise HTTPException(status_code=409, detail="You have already applied for this position (reference %s). "
                                                            "We will contact you if your profile is shortlisted." % dup["ref"])
            score, total, _ = HQ.grade_grammar(grammar)
            token = secrets.token_urlsafe(24)
            now = _iso()
            cur = conn.execute(
                """INSERT INTO job_applications (ref,job_id,job_code,name,email,phone,city,qualification,degree,institute,
                   passing_year,grade,total_exp,relevant_exp,current_ctc,expected_ctc,notice_days,current_company,linkedin,
                   answers,grammar,grammar_score,grammar_total,grammar_seconds,rapid,assignment,status,complete,upload_token,
                   ip,user_agent,created_at,updated_at)
                   VALUES ('',?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,'new',0,?,?,?,?,?)""",
                (job["id"], job["code"], body.name.strip()[:80], email, "+91" + phone, body.city.strip()[:80],
                 body.qualification, body.degree.strip()[:120], body.institute.strip()[:160], body.passing_year,
                 body.grade.strip()[:30], body.total_exp, body.relevant_exp, body.current_ctc, body.expected_ctc,
                 body.notice_days, body.current_company.strip()[:120], body.linkedin.strip()[:300],
                 json.dumps(answers), json.dumps(grammar), score, total,
                 body.grammar_seconds if body.grammar_seconds and 0 < body.grammar_seconds < 36000 else None,
                 json.dumps(rapid), body.assignment.strip()[:4000], token, ip,
                 (request.headers.get("user-agent") or "")[:300], now, now))
            ref = "AGL-%s-%05d" % (job["code"], cur.lastrowid)
            conn.execute("UPDATE job_applications SET ref=? WHERE id=?", (ref, cur.lastrowid))
            conn.commit()
        return {"ref": ref, "token": token}

    def app_by_token(ref, token):
        with closing(db()) as conn:
            r = conn.execute("SELECT * FROM job_applications WHERE ref=?", (ref[:40],)).fetchone()
        if not r or not token or not secrets.compare_digest(r["upload_token"] or "", token):
            raise HTTPException(status_code=403, detail="This upload link is not valid. Please fill the form again.")
        if r["complete"]:
            raise HTTPException(status_code=409, detail="This application is already submitted.")
        return r

    @app.put("/api/careers/apply/{ref}/{kind}")
    async def upload(ref: str, kind: str, request: Request, token: str = ""):
        if kind not in ("cv", "video"):
            raise HTTPException(status_code=404, detail="Not found.")
        r = app_by_token(ref, token)
        limit = CV_MAX if kind == "cv" else VIDEO_MAX
        if int(request.headers.get("content-length") or 0) > limit:
            raise HTTPException(status_code=413, detail="File is too large (CV up to 5 MB, video up to 95 MB).")
        folder = files_root / r["ref"]
        folder.mkdir(parents=True, exist_ok=True)
        tmp = folder / (kind + ".part")
        size, head = 0, b""
        try:
            with open(tmp, "wb") as f:
                async for chunk in request.stream():
                    size += len(chunk)
                    if size > limit:
                        raise HTTPException(status_code=413, detail="File is too large (CV up to 5 MB, video up to 95 MB).")
                    if len(head) < 16:
                        head += chunk[:16 - len(head)]
                    f.write(chunk)
            kindinfo = _sniff(kind, head)
            if size == 0 or not kindinfo:
                raise HTTPException(status_code=415, detail="CV must be a PDF or a Word .docx file."
                                    if kind == "cv" else "Video must be MP4, MOV or WebM.")
            ext = kindinfo[0]
            seconds = None
            if kind == "cv":
                problem = await run_in_threadpool(SAFE.check_cv, tmp, ext)
                if problem:
                    raise HTTPException(status_code=415, detail=problem)
                clean = tmp
            else:
                try:
                    clean, seconds = await run_in_threadpool(SAFE.clean_video, tmp)
                except ValueError as ex:
                    raise HTTPException(status_code=415, detail=str(ex))
                except Exception:
                    raise HTTPException(status_code=415, detail="This video could not be processed. Please record it again.")
                if clean != tmp:
                    ext = clean.suffix
                    size = clean.stat().st_size
            for old in folder.glob(kind + ".*"):
                if old.suffix != ".part" and old != clean:
                    old.unlink()
            final = folder / (kind + ext)
            os.replace(clean, final)
        finally:
            for t in (tmp, folder / "video.clean.webm", folder / "video.clean.mp4"):
                t.unlink(missing_ok=True)
        with closing(db()) as conn:
            conn.execute("UPDATE job_applications SET %s_file=?, %s_size=?, updated_at=? WHERE id=?" % (kind, kind),
                         (final.name, size, _iso(), r["id"]))
            if kind == "video":
                conn.execute("UPDATE job_applications SET video_seconds=? WHERE id=?", (seconds, r["id"]))
            conn.commit()
        return {"ok": True, "size": size, "seconds": seconds}

    @app.post("/api/careers/apply/{ref}/finish")
    def finish(ref: str, token: str = ""):
        r = app_by_token(ref, token)
        if not r["cv_file"]:
            raise HTTPException(status_code=422, detail="Upload your CV.")
        if not r["video_file"]:
            raise HTTPException(status_code=422, detail="Add your 1-minute video introduction.")
        now = _iso()
        with closing(db()) as conn:
            conn.execute("UPDATE job_applications SET complete=1, submitted_at=?, upload_token=NULL, updated_at=? WHERE id=?",
                         (now, now, r["id"]))
            job = conn.execute("SELECT title,code FROM jobs WHERE id=?", (r["job_id"],)).fetchone()
            conn.commit()
        title = "%s (%s)" % (job["title"], job["code"])
        notify("application", "New application: %s" % r["name"], "%s · English %s/%s" % (title, r["grammar_score"], r["grammar_total"]),
               "#hiring/%d" % r["id"], "hiring.view")
        with closing(db()) as conn:
            full = conn.execute("SELECT * FROM job_applications WHERE id=?", (r["id"],)).fetchone()
        if MAIL.thank_you(full, title):
            with closing(db()) as conn:
                conn.execute("UPDATE job_applications SET ack_sent_at=? WHERE id=?", (_iso(), r["id"]))
                conn.commit()
        MAIL.hr_alert(os.environ.get("HR_NOTIFY_TO") or os.environ.get("ATE_NOTIFY_TO", ""), full, title)
        return {"ok": True, "ref": r["ref"]}

    # ================================================================ staff: me + notifications
    @app.get("/api/hr/me")
    def hr_me(request: Request):
        e = need(request)
        return {"id": e["id"], "username": e["username"], "name": e["name"], "role": e["role"],
                "role_name": e["role_name"], "perms": e["perms"]}

    def visible_notifs(conn, e, limit=30):
        rows = conn.execute(
            """SELECT n.*, (SELECT 1 FROM staff_notification_reads r WHERE r.notif_id=n.id AND r.employee_id=?) AS seen
               FROM staff_notifications n ORDER BY n.id DESC LIMIT 200""", (e["id"],)).fetchall()
        out = [dict(r) for r in rows if (not r["perm"] or r["perm"] in e["perms"])
               and (not dict(r).get("to_emp") or dict(r)["to_emp"] == e["id"])]
        return out[:limit]

    @app.get("/api/hr/notifications")
    def notifications(request: Request):
        e = need(request)
        with closing(db()) as conn:
            items = visible_notifs(conn, e)
        return {"items": items, "unread": sum(1 for i in items if not i["seen"])}

    @app.post("/api/hr/notifications/read")
    def notifications_read(request: Request):
        e = need(request)
        with closing(db()) as conn:
            for i in visible_notifs(conn, e, 200):
                if not i["seen"]:
                    conn.execute("INSERT OR IGNORE INTO staff_notification_reads (notif_id,employee_id) VALUES (?,?)", (i["id"], e["id"]))
            conn.commit()
        return {"ok": True}

    # ================================================================ staff: job posts
    def job_row(r, counts):
        d = dict(r)
        d.update(counts.get(r["id"], {"total": 0, "new": 0, "selected": 0}))
        d["on_site"] = is_open(r)
        return d

    @app.get("/api/hr/jobs")
    def hr_jobs(request: Request):
        need_any(request, "jobs.manage", "hiring.view")
        with closing(db()) as conn:
            rows = conn.execute("SELECT * FROM jobs ORDER BY (status='open') DESC, code").fetchall()
            counts = {}
            for c in conn.execute("""SELECT job_id, COUNT(*) total, SUM(status='new') new, SUM(status='selected') selected
                                     FROM job_applications WHERE complete=1 GROUP BY job_id"""):
                counts[c["job_id"]] = {"total": c["total"], "new": c["new"] or 0, "selected": c["selected"] or 0}
        return {"jobs": [job_row(r, counts) for r in rows], "question_sets": {k: v["label"] for k, v in HQ.SETS.items()},
                "statuses": JOB_STATUSES}

    def check_job(b, partial=False):
        if not partial or b.title:
            if len(b.title.strip()) < 3:
                raise HTTPException(status_code=422, detail="Enter the job title.")
        if b.openings is not None and not (1 <= b.openings <= 500):
            raise HTTPException(status_code=422, detail="Openings must be between 1 and 500.")
        if b.status is not None and b.status not in JOB_STATUSES:
            raise HTTPException(status_code=422, detail="Unknown status.")
        if b.closes_on:
            try:
                datetime.fromisoformat(b.closes_on)
            except ValueError:
                raise HTTPException(status_code=422, detail="Last date must be YYYY-MM-DD.")

    @app.post("/api/hr/jobs")
    def hr_job_create(b: JobIn, request: Request):
        e = need(request, "jobs.manage")
        check_job(b)
        with closing(db()) as conn:
            code = b.code.strip().upper()
            if not code:
                nums = [int(m.group(1)) for (c,) in conn.execute("SELECT code FROM jobs")
                        for m in [re.match(r"^AG(\d+)$", c)] if m]
                code = "AG%d" % (max(nums) + 1 if nums else 100)
            if not CODE_RE.match(code):
                raise HTTPException(status_code=422, detail="Job code: 2-4 capital letters then digits, e.g. AG104.")
            if conn.execute("SELECT 1 FROM jobs WHERE code=?", (code,)).fetchone():
                raise HTTPException(status_code=409, detail="Job code %s is already used." % code)
            qset = b.question_set.strip().upper() or (code if code in HQ.SETS else "")
            status = b.status or "open"
            now = _iso()
            conn.execute(
                """INSERT INTO jobs (code,title,department,location,work_mode,job_type,experience,openings,salary_note,summary,
                   responsibilities,requirements,question_set,status,closes_on,created_by,created_at,updated_at,opened_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (code, b.title.strip(), b.department.strip(), b.location.strip() or "Greater Noida West, Uttar Pradesh",
                 b.work_mode.strip() or "Office", b.job_type.strip() or "Full-time", b.experience.strip(), b.openings or 1,
                 b.salary_note.strip(), b.summary.strip(), b.responsibilities.strip(), b.requirements.strip(), qset, status,
                 b.closes_on or None, e["username"], now, now, now if status == "open" else None))
            conn.commit()
        audit(e["username"], "job_created", code)
        if status == "open":
            notify("job", "New opening: %s (%s)" % (b.title.strip(), code), "Share the link or refer someone you know.",
                   "/careers/apply/?job=" + code, "")
        return {"ok": True, "code": code}

    @app.patch("/api/hr/jobs/{job_id}")
    def hr_job_update(job_id: int, b: JobIn, request: Request):
        e = need(request, "jobs.manage")
        check_job(b, partial=True)
        sets, vals = [], []
        given = b.model_fields_set
        for f in ("title", "department", "location", "work_mode", "job_type", "experience", "salary_note", "summary",
                  "responsibilities", "requirements"):
            v = getattr(b, f)
            if f in given and (v.strip() or f not in ("title", "location", "work_mode", "job_type")):
                sets.append(f + "=?")
                vals.append(v.strip())
        if b.question_set:
            sets.append("question_set=?")
            vals.append(b.question_set.strip().upper())
        if b.openings is not None:
            sets.append("openings=?")
            vals.append(b.openings)
        if "closes_on" in given:
            sets.append("closes_on=?")
            vals.append(b.closes_on or None)
        with closing(db()) as conn:
            r = conn.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
            if not r:
                raise HTTPException(status_code=404, detail="Job post not found.")
            if b.status and b.status != r["status"]:
                sets.append("status=?")
                vals.append(b.status)
                if b.status == "open":
                    sets.append("opened_at=?")
                    vals.append(_iso())
            if not sets:
                return {"ok": True}
            sets.append("updated_at=?")
            vals.append(_iso())
            conn.execute("UPDATE jobs SET %s WHERE id=?" % ", ".join(sets), (*vals, job_id))
            conn.commit()
        audit(e["username"], "job_updated", "%s %s" % (r["code"], b.status or ""))
        if b.status == "open" and r["status"] != "open":
            notify("job", "New opening: %s (%s)" % (b.title or r["title"], r["code"]), "Share the link or refer someone you know.",
                   "/careers/apply/?job=" + r["code"], "")
        return {"ok": True}

    # ================================================================ staff: applications
    def parse_app(r, full=False):
        d = dict(r)
        for k in ("upload_token", "ip", "user_agent"):
            d.pop(k, None)
        for k in ("answers", "grammar", "rapid"):
            try:
                d[k] = json.loads(d[k] or "{}")
            except ValueError:
                d[k] = {}
        if not full:
            for k in ("answers", "grammar", "rapid", "assignment", "notes"):
                d.pop(k, None)
        return d

    @app.get("/api/hr/applications")
    def hr_apps(request: Request, job: str = "", status: str = "", q: str = "", sort: str = "new"):
        need(request, "hiring.view")
        where, vals = ["complete=1"], []
        if job:
            where.append("job_code=?")
            vals.append(job.upper()[:12])
        if status in STATUSES:
            where.append("status=?")
            vals.append(status)
        if q.strip():
            where.append("(name LIKE ? OR email LIKE ? OR phone LIKE ? OR city LIKE ? OR ref LIKE ?)")
            vals += ["%" + q.strip()[:60] + "%"] * 5
        order = {"new": "submitted_at DESC", "old": "submitted_at ASC", "english": "grammar_score DESC, submitted_at DESC",
                 "exp": "total_exp DESC", "salary": "expected_ctc ASC"}.get(sort, "submitted_at DESC")
        with closing(db()) as conn:
            rows = conn.execute("SELECT * FROM job_applications WHERE %s ORDER BY %s LIMIT 500" % (" AND ".join(where), order),
                                vals).fetchall()
            counts = {s: 0 for s in STATUSES}
            for c in conn.execute("SELECT status, COUNT(*) n FROM job_applications WHERE complete=1 %s GROUP BY status"
                                  % ("AND job_code=?" if job else ""), [job.upper()[:12]] if job else []):
                counts[c["status"]] = c["n"]
        return {"items": [parse_app(r) for r in rows], "counts": counts, "statuses": STATUSES}

    def get_app(conn, app_id):
        r = conn.execute("SELECT * FROM job_applications WHERE id=? AND complete=1", (app_id,)).fetchone()
        if not r:
            raise HTTPException(status_code=404, detail="Application not found.")
        return r

    @app.get("/api/hr/applications/{app_id}")
    def hr_app(app_id: int, request: Request):
        need(request, "hiring.view")
        with closing(db()) as conn:
            r = get_app(conn, app_id)
            job = conn.execute("SELECT * FROM jobs WHERE id=?", (r["job_id"],)).fetchone()
        d = parse_app(r, full=True)
        spec = form_spec(job) if job else None
        _, _, detail = HQ.grade_grammar(d["grammar"])
        d["grammar_detail"] = detail
        d["form"] = spec
        d["job_title"] = job["title"] if job else ""
        return d

    @app.get("/api/hr/applications/{app_id}/file/{kind}")
    def hr_app_file(app_id: int, kind: str, request: Request, download: int = 0):
        e = need(request, "hiring.view")
        if kind not in ("cv", "video"):
            raise HTTPException(status_code=404, detail="Not found.")
        with closing(db()) as conn:
            r = get_app(conn, app_id)
        name = r[kind + "_file"]
        path = files_root / r["ref"] / (name or "")
        if not name or not path.is_file():
            raise HTTPException(status_code=404, detail="File not found.")
        safe = re.sub(r"[^A-Za-z0-9]+", "-", r["name"] or "candidate").strip("-")[:40]
        nice = "%s-%s-%s%s" % (r["ref"], safe, "CV" if kind == "cv" else "video", path.suffix)
        if kind == "cv" or download:
            audit(e["username"], "application_file", "%s %s" % (r["ref"], kind))
        return FileResponse(path, media_type=MIME.get(path.suffix, "application/octet-stream"), filename=nice,
                            content_disposition_type="attachment" if (kind == "cv" or download) else "inline",
                            headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff",
                                     "Content-Security-Policy": "sandbox; default-src 'none'; media-src 'self'",
                                     "Cross-Origin-Resource-Policy": "same-origin"})

    @app.patch("/api/hr/applications/{app_id}")
    def hr_app_update(app_id: int, b: AppPatch, request: Request):
        e = need(request, "hiring.manage")
        sets, vals = [], []
        if b.status is not None:
            if b.status not in STATUSES:
                raise HTTPException(status_code=422, detail="Unknown status.")
            sets.append("status=?")
            vals.append(b.status)
        if b.rating is not None:
            if not 0 <= b.rating <= 5:
                raise HTTPException(status_code=422, detail="Rating is 0 to 5.")
            sets.append("rating=?")
            vals.append(b.rating)
        if b.notes is not None:
            sets.append("notes=?")
            vals.append(b.notes.strip())
        if not sets:
            return {"ok": True}
        with closing(db()) as conn:
            r = get_app(conn, app_id)
            conn.execute("UPDATE job_applications SET %s, updated_at=?, updated_by=? WHERE id=?" % ", ".join(sets),
                         (*vals, _iso(), e["username"], app_id))
            filled = None
            if b.status == "selected":
                job = conn.execute("SELECT * FROM jobs WHERE id=?", (r["job_id"],)).fetchone()
                sel = conn.execute("SELECT COUNT(*) FROM job_applications WHERE job_id=? AND complete=1 AND status='selected'",
                                   (r["job_id"],)).fetchone()[0]
                if job and job["status"] == "open" and sel >= job["openings"]:
                    conn.execute("UPDATE jobs SET status='filled', updated_at=? WHERE id=?", (_iso(), job["id"]))
                    filled = job
            conn.commit()
        audit(e["username"], "application_updated", "%s %s" % (r["ref"], b.status or "notes"))
        regret_sent = False
        if b.status == "rejected" and b.send_regret and r["status"] != "rejected" and not r["regret_sent_at"] \
                and not r["followup_sent_at"]:
            with closing(db()) as conn:
                job = conn.execute("SELECT title, code FROM jobs WHERE id=?", (r["job_id"],)).fetchone()
            if job and MAIL.regret(r, "%s (%s)" % (job["title"], job["code"])):
                regret_sent = True
                with closing(db()) as conn:
                    conn.execute("UPDATE job_applications SET regret_sent_at=? WHERE id=?", (_iso(), app_id))
                    conn.commit()
        if filled:
            notify("job", "Position filled: %s (%s)" % (filled["title"], filled["code"]),
                   "Removed from the careers page. Reopen it from Job posts if you need more people.", "#jobs", "jobs.manage")
        return {"ok": True, "job_filled": bool(filled), "regret_sent": regret_sent}

    @app.delete("/api/hr/applications/{app_id}")
    def hr_app_delete(app_id: int, request: Request):
        e = need(request, "hiring.delete")
        with closing(db()) as conn:
            r = get_app(conn, app_id)
            conn.execute("DELETE FROM job_applications WHERE id=?", (app_id,))
            conn.commit()
        shutil.rmtree(files_root / r["ref"], ignore_errors=True)
        audit(e["username"], "application_deleted", "%s %s" % (r["ref"], r["name"]))
        return {"ok": True}

    @app.get("/api/hr/applications.csv")
    def hr_apps_csv(request: Request, job: str = ""):
        e = need(request, "hiring.view")
        with closing(db()) as conn:
            rows = conn.execute("SELECT * FROM job_applications WHERE complete=1 %s ORDER BY submitted_at DESC"
                                % ("AND job_code=?" if job else ""), [job.upper()[:12]] if job else []).fetchall()
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["Reference", "Job", "Name", "Email", "Phone", "City", "Qualification", "Grade", "Total exp (yrs)",
                    "Current CTC (LPA)", "Expected CTC (LPA)", "Notice (days)", "English test", "Status", "Rating", "Submitted"])
        for r in rows:
            w.writerow([r["ref"], r["job_code"], r["name"], r["email"], r["phone"], r["city"], r["qualification"], r["grade"],
                        r["total_exp"], r["current_ctc"], r["expected_ctc"], r["notice_days"],
                        "%s/%s" % (r["grammar_score"], r["grammar_total"]), r["status"], r["rating"] or "", r["submitted_at"]])
        audit(e["username"], "applications_exported", job or "all")
        return Response(buf.getvalue(), media_type="text/csv",
                        headers={"Content-Disposition": 'attachment; filename="applications%s.csv"' % ("-" + job.upper() if job else "")})

    # Rights and roles are managed on the Users & accounts page (portal.py, access.py).

    # ================================================================ 7-day automatic update mail
    def followup_due():
        """Applications nobody in HR has touched for FOLLOWUP_DAYS days get one polite update mail."""
        if MAIL.FOLLOWUP_DAYS <= 0 or not MAIL.smtp_ready():
            return 0
        cutoff = _iso(_now() - timedelta(days=MAIL.FOLLOWUP_DAYS))
        sent = 0
        with closing(db()) as conn:
            rows = conn.execute("""SELECT a.*, j.title, j.code FROM job_applications a JOIN jobs j ON j.id=a.job_id
                                   WHERE a.complete=1 AND a.status='new' AND a.updated_by IS NULL AND a.rating IS NULL
                                   AND a.followup_sent_at IS NULL AND a.regret_sent_at IS NULL AND a.submitted_at<?
                                   ORDER BY a.id LIMIT 50""", (cutoff,)).fetchall()
        for r in rows:
            with closing(db()) as conn:   # claim it first so two workers never mail twice
                got = conn.execute("UPDATE job_applications SET followup_sent_at=? WHERE id=? AND followup_sent_at IS NULL",
                                   (_iso(), r["id"])).rowcount
                conn.commit()
            if not got:
                continue
            if MAIL.followup(r, "%s (%s)" % (r["title"], r["code"])):
                sent += 1
                audit("system", "application_followup", r["ref"])
            else:
                with closing(db()) as conn:   # mail failed: try again next round
                    conn.execute("UPDATE job_applications SET followup_sent_at=NULL WHERE id=?", (r["id"],))
                    conn.commit()
        return sent

    register.followup_due = followup_due

    def loop():
        time.sleep(120)
        while True:
            try:
                followup_due()
            except Exception as ex:
                print("hiring follow-up failed:", ex.__class__.__name__, flush=True)
            time.sleep(3600)

    if os.environ.get("HIRING_FOLLOWUP_THREAD", "1") != "0":
        threading.Thread(target=loop, name="hiring-followup", daemon=True).start()
