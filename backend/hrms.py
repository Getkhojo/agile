"""HRMS for the staff portal: attendance, leave with approval, salary and payslips, Form 16, tasks, support tickets,
employee profiles with onboarding documents, and company policies.

Everyone signed in gets their own things without any right ("My ..." in the portal):
  attendance check-in/out (with IP and browser location), leave balance / apply / cancel, payslips, Form 16, tasks,
  tickets assigned to them, policies to read and acknowledge, own profile.
Managers (people others report to) approve their team's leave and see their team's attendance; approvals.all
(management) and admin approve anyone's.
HR rights: hr.attendance, hr.leave, hr.payroll, hr.employees, hr.policies; work rights: tasks.manage, tickets.manage.

Leave types, holidays, weekly off, office location and payroll rates are all data (HR can add, edit and delete them);
balances and payslips are worked out from that data, so a change shows everywhere at once.
"""
import calendar
import csv
import io
import json
import os
import re
import secrets
import shutil
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from fastapi import HTTPException, Request
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

import access
import hiring_mail as MAIL

IST = timezone(timedelta(hours=5, minutes=30))
SITE = "https://agiletechexpert.com"
DOC_MAX = 5 * 1024 * 1024

DEFAULT_SETTINGS = {
    "weekly_off": "6",              # Python weekday numbers, comma separated (6 = Sunday)
    "second_fourth_saturday": "0",  # 1 = 2nd and 4th Saturday off
    "office_lat": "", "office_lng": "", "office_radius_m": "200", "office_ips": "",
    "shift_start": "09:30", "late_after_min": "15", "half_day_hours": "4.5", "full_day_hours": "8",
    "pf_on": "1", "pf_rate": "12", "pf_wage_cap": "15000",
    "esi_on": "1", "esi_limit": "21000", "esi_emp_rate": "0.75", "esi_er_rate": "3.25",
    "pt_monthly": "0",              # Uttar Pradesh has no professional tax
    "basic_pct": "50", "hra_pct": "40",
    "emp_code_format": "ATE{NNNN}", "emp_code_next": "1",   # {YYYY} {YY} {MM} and {NNN...} (counter, zero-padded)
}
FLAG_HOURS = 12

DEFAULT_LEAVES = [("CL", "Casual leave", 12, 1, 0, 1), ("EL", "Earned leave", 15, 1, 30, 0),
                  ("SL", "Sick leave", 6, 1, 0, 1), ("LOP", "Leave without pay", 0, 0, 0, 1)]
DOC_TYPES = ["Offer letter", "Appointment letter", "Aadhaar", "PAN card", "Photo", "Education certificate",
             "Experience / relieving letter", "Previous payslips", "Bank proof (cancelled cheque)", "Signed NDA", "Other"]
ONBOARD_STEPS = ["Offer accepted", "Documents collected", "Login created", "Bank and PF details", "Policies acknowledged",
                 "System / email access", "Induction done"]
TASK_STATUS = ("open", "in_progress", "done", "cancelled")
TICKET_STATUS = ("open", "in_progress", "waiting", "resolved", "closed")
PRIORITY = ("low", "normal", "high", "urgent")


def _now():
    return datetime.now(timezone.utc)


def _iso(dt=None):
    return (dt or _now()).isoformat(timespec="seconds")


def today_ist():
    return datetime.now(IST).date()


def _d(s, what="date"):
    try:
        return date.fromisoformat(str(s)[:10])
    except Exception:
        raise HTTPException(status_code=422, detail="Enter a valid %s." % what)


def client_ip(request):
    return (request.headers.get("cf-connecting-ip") or request.headers.get("x-real-ip")
            or (request.client.host if request.client else ""))[:64]


# ------------------------------------------------------------------ request bodies
class CheckIn(BaseModel):
    lat: float | None = None
    lng: float | None = None
    accuracy: float | None = None
    note: str = Field(default="", max_length=200)


class AttendanceIn(BaseModel):
    employee_id: int
    day: str
    check_in: str = Field(default="", max_length=5)
    check_out: str = Field(default="", max_length=5)
    status: str = Field(default="", max_length=12)      # present | half_day | absent | leave | (blank = from hours)
    note: str = Field(default="", max_length=200)


class LeaveTypeIn(BaseModel):
    code: str = Field(min_length=1, max_length=8)
    name: str = Field(min_length=2, max_length=60)
    quota: float = Field(default=0, ge=0, le=366)
    paid: bool = True
    carry_max: float = Field(default=0, ge=0, le=366)
    half_day: bool = True
    active: bool = True


class LeaveApply(BaseModel):
    type_id: int
    start: str
    end: str
    half_day: bool = False
    reason: str = Field(default="", max_length=500)


class LeaveDecision(BaseModel):
    approve: bool
    note: str = Field(default="", max_length=300)


class AdjustIn(BaseModel):
    employee_id: int
    type_id: int
    year: int
    days: float = Field(ge=-366, le=366)
    note: str = Field(default="", max_length=200)


class HolidayIn(BaseModel):
    day: str
    name: str = Field(min_length=2, max_length=80)


class SettingsIn(BaseModel):
    values: dict


class SalaryIn(BaseModel):
    employee_id: int
    ctc_annual: float = Field(ge=0, le=1e9)
    basic_pct: float | None = Field(default=None, ge=10, le=100)
    hra_pct: float | None = Field(default=None, ge=0, le=100)
    pf: bool = True
    esi: bool = True
    pt_monthly: float | None = Field(default=None, ge=0, le=5000)
    tds_monthly: float = Field(default=0, ge=0, le=1e7)
    effective_from: str = ""
    note: str = Field(default="", max_length=200)


class PayrunIn(BaseModel):
    month: str = Field(pattern=r"^\d{4}-\d{2}$")
    employee_ids: list[int] | None = None


class PayslipEdit(BaseModel):
    paid_days: float | None = Field(default=None, ge=0, le=31)
    earnings: dict | None = None
    deductions: dict | None = None
    note: str | None = Field(default=None, max_length=300)


class TaskIn(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    details: str = Field(default="", max_length=4000)
    assignee_id: int | None = None
    due: str = ""
    priority: str = "normal"


class TaskPatch(BaseModel):
    status: str | None = None
    comment: str = Field(default="", max_length=2000)
    title: str | None = Field(default=None, max_length=200)
    details: str | None = Field(default=None, max_length=4000)
    assignee_id: int | None = None
    due: str | None = None
    priority: str | None = None
    reason: str = Field(default="", max_length=500)


class TicketIn(BaseModel):
    subject: str = Field(min_length=3, max_length=200)
    details: str = Field(default="", max_length=6000)
    customer: str = Field(default="", max_length=160)
    contact: str = Field(default="", max_length=160)
    category: str = Field(default="", max_length=60)
    priority: str = "normal"
    assignee_id: int | None = None


class TicketPatch(BaseModel):
    status: str | None = None
    comment: str = Field(default="", max_length=4000)
    internal: bool = False
    assignee_id: int | None = None
    priority: str | None = None
    reason: str = Field(default="", max_length=500)
    subject: str | None = Field(default=None, max_length=200)
    details: str | None = Field(default=None, max_length=6000)
    customer: str | None = Field(default=None, max_length=160)
    contact: str | None = Field(default=None, max_length=160)
    category: str | None = Field(default=None, max_length=60)


class ProfileIn(BaseModel):
    emp_code: str | None = Field(default=None, max_length=20)
    email: str | None = Field(default=None, max_length=160)
    phone: str | None = Field(default=None, max_length=20)
    department: str | None = Field(default=None, max_length=80)
    doj: str | None = None
    dob: str | None = None
    gender: str | None = Field(default=None, max_length=20)
    address: str | None = Field(default=None, max_length=400)
    emergency: str | None = Field(default=None, max_length=200)
    pan: str | None = Field(default=None, max_length=12)
    uan: str | None = Field(default=None, max_length=14)
    esic_no: str | None = Field(default=None, max_length=20)
    bank_name: str | None = Field(default=None, max_length=80)
    bank_account: str | None = Field(default=None, max_length=24)
    bank_ifsc: str | None = Field(default=None, max_length=11)
    exit_date: str | None = None
    onboarding: dict | None = None
    designation: str | None = Field(default=None, max_length=80)
    blood_group: str | None = Field(default=None, max_length=5)


class PolicyIn(BaseModel):
    title: str = Field(min_length=3, max_length=160)
    category: str = Field(default="Company", max_length=40)
    body: str = Field(default="", max_length=60000)
    ack_required: bool = True
    published: bool = True


SELF_PROFILE_FIELDS = ("phone", "address", "emergency", "blood_group")
PROFILE_FIELDS = ("emp_code", "email", "phone", "department", "doj", "dob", "gender", "address", "emergency", "pan", "uan",
                  "esic_no", "bank_name", "bank_account", "bank_ifsc", "exit_date", "blood_group")
BLOOD = ("A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-")


# ------------------------------------------------------------------ tables
def init_tables(db):
    with closing(db()) as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS hr_settings (key TEXT PRIMARY KEY, value TEXT);
        CREATE TABLE IF NOT EXISTS hr_holidays (id INTEGER PRIMARY KEY AUTOINCREMENT, day TEXT UNIQUE NOT NULL, name TEXT);
        CREATE TABLE IF NOT EXISTS hr_attendance (
            id INTEGER PRIMARY KEY AUTOINCREMENT, employee_id INTEGER NOT NULL, day TEXT NOT NULL,
            check_in TEXT, check_out TEXT, in_ip TEXT, out_ip TEXT, in_lat REAL, in_lng REAL, in_acc REAL,
            out_lat REAL, out_lng REAL, out_acc REAL, in_place TEXT, out_place TEXT, source TEXT, status TEXT,
            note TEXT, edited_by TEXT, updated_at TEXT, UNIQUE(employee_id, day));
        CREATE TABLE IF NOT EXISTS hr_leave_types (
            id INTEGER PRIMARY KEY AUTOINCREMENT, code TEXT UNIQUE NOT NULL, name TEXT NOT NULL, quota REAL NOT NULL DEFAULT 0,
            paid INTEGER NOT NULL DEFAULT 1, carry_max REAL NOT NULL DEFAULT 0, half_day INTEGER NOT NULL DEFAULT 1,
            active INTEGER NOT NULL DEFAULT 1);
        CREATE TABLE IF NOT EXISTS hr_leave_adjust (
            id INTEGER PRIMARY KEY AUTOINCREMENT, employee_id INTEGER, type_id INTEGER, year INTEGER, days REAL,
            note TEXT, by_user TEXT, at TEXT);
        CREATE TABLE IF NOT EXISTS hr_leaves (
            id INTEGER PRIMARY KEY AUTOINCREMENT, employee_id INTEGER NOT NULL, type_id INTEGER NOT NULL,
            start TEXT NOT NULL, end TEXT NOT NULL, half_day INTEGER NOT NULL DEFAULT 0, days REAL NOT NULL,
            reason TEXT, status TEXT NOT NULL DEFAULT 'pending', decided_by TEXT, decided_at TEXT, decision_note TEXT,
            created_at TEXT);
        CREATE INDEX IF NOT EXISTS ix_hrl_emp ON hr_leaves(employee_id, start);
        CREATE TABLE IF NOT EXISTS hr_salary (
            id INTEGER PRIMARY KEY AUTOINCREMENT, employee_id INTEGER NOT NULL, ctc_annual REAL NOT NULL,
            basic_pct REAL, hra_pct REAL, pf INTEGER NOT NULL DEFAULT 1, esi INTEGER NOT NULL DEFAULT 1,
            pt_monthly REAL, tds_monthly REAL NOT NULL DEFAULT 0, effective_from TEXT, note TEXT, by_user TEXT, at TEXT);
        CREATE TABLE IF NOT EXISTS hr_payslips (
            id INTEGER PRIMARY KEY AUTOINCREMENT, employee_id INTEGER NOT NULL, month TEXT NOT NULL, data TEXT NOT NULL,
            gross REAL, deductions REAL, net REAL, status TEXT NOT NULL DEFAULT 'draft', note TEXT,
            created_by TEXT, created_at TEXT, published_at TEXT, UNIQUE(employee_id, month));
        CREATE TABLE IF NOT EXISTS hr_form16 (
            id INTEGER PRIMARY KEY AUTOINCREMENT, employee_id INTEGER NOT NULL, fy TEXT NOT NULL, part TEXT NOT NULL,
            file TEXT NOT NULL, size INTEGER, by_user TEXT, at TEXT, UNIQUE(employee_id, fy, part));
        CREATE TABLE IF NOT EXISTS hr_profiles (
            employee_id INTEGER PRIMARY KEY, emp_code TEXT UNIQUE, email TEXT, phone TEXT, department TEXT, doj TEXT, dob TEXT,
            gender TEXT, address TEXT, emergency TEXT, pan TEXT, uan TEXT, esic_no TEXT, bank_name TEXT, bank_account TEXT,
            bank_ifsc TEXT, exit_date TEXT, onboarding TEXT, updated_by TEXT, updated_at TEXT);
        CREATE TABLE IF NOT EXISTS hr_docs (
            id INTEGER PRIMARY KEY AUTOINCREMENT, employee_id INTEGER NOT NULL, doc_type TEXT, name TEXT, file TEXT,
            size INTEGER, by_user TEXT, at TEXT);
        CREATE TABLE IF NOT EXISTS hr_tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, details TEXT, assignee_id INTEGER, created_by_id INTEGER,
            due TEXT, priority TEXT, status TEXT NOT NULL DEFAULT 'open', created_at TEXT, updated_at TEXT, done_at TEXT);
        CREATE TABLE IF NOT EXISTS hr_task_notes (
            id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER NOT NULL, by_id INTEGER, by_name TEXT, text TEXT, at TEXT);
        CREATE TABLE IF NOT EXISTS hr_tickets (
            id INTEGER PRIMARY KEY AUTOINCREMENT, number TEXT UNIQUE, subject TEXT NOT NULL, details TEXT, customer TEXT,
            contact TEXT, category TEXT, priority TEXT, status TEXT NOT NULL DEFAULT 'open', assignee_id INTEGER,
            created_by_id INTEGER, created_at TEXT, updated_at TEXT, resolved_at TEXT);
        CREATE TABLE IF NOT EXISTS hr_ticket_notes (
            id INTEGER PRIMARY KEY AUTOINCREMENT, ticket_id INTEGER NOT NULL, by_id INTEGER, by_name TEXT, text TEXT,
            internal INTEGER NOT NULL DEFAULT 0, at TEXT);
        CREATE TABLE IF NOT EXISTS hr_policies (
            id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, category TEXT, body TEXT, file TEXT, version INTEGER NOT NULL DEFAULT 1,
            ack_required INTEGER NOT NULL DEFAULT 1, published INTEGER NOT NULL DEFAULT 1, updated_by TEXT, updated_at TEXT);
        CREATE TABLE IF NOT EXISTS hr_policy_acks (
            policy_id INTEGER NOT NULL, employee_id INTEGER NOT NULL, version INTEGER NOT NULL, at TEXT,
            PRIMARY KEY (policy_id, employee_id, version));
        """)
        for k, v in DEFAULT_SETTINGS.items():
            conn.execute("INSERT OR IGNORE INTO hr_settings (key, value) VALUES (?, ?)", (k, v))
        if not conn.execute("SELECT 1 FROM hr_leave_types LIMIT 1").fetchone():
            for code, name, quota, paid, carry, half in DEFAULT_LEAVES:
                conn.execute("INSERT INTO hr_leave_types (code,name,quota,paid,carry_max,half_day) VALUES (?,?,?,?,?,?)",
                             (code, name, quota, paid, carry, half))
        for table, cols in (("hr_tasks", ("seen_at TEXT", "transfers INTEGER NOT NULL DEFAULT 0", "flag_cleared INTEGER NOT NULL DEFAULT 0")),
                            ("hr_tickets", ("seen_at TEXT", "transfers INTEGER NOT NULL DEFAULT 0", "flag_cleared INTEGER NOT NULL DEFAULT 0"))):
            have = [r[1] for r in conn.execute("PRAGMA table_info(%s)" % table)]
            for col in cols:
                if col.split()[0] not in have:
                    conn.execute("ALTER TABLE %s ADD COLUMN %s" % (table, col))
        pcols = [r[1] for r in conn.execute("PRAGMA table_info(hr_profiles)")]
        if "photo" not in pcols:
            conn.execute("ALTER TABLE hr_profiles ADD COLUMN photo TEXT")
        if "blood_group" not in pcols:
            conn.execute("ALTER TABLE hr_profiles ADD COLUMN blood_group TEXT")
        cols = [r[1] for r in conn.execute("PRAGMA table_info(staff_notifications)")]
        if cols and "to_emp" not in cols:
            conn.execute("ALTER TABLE staff_notifications ADD COLUMN to_emp INTEGER")
        conn.commit()
        for (eid,) in conn.execute("""SELECT e.id FROM employees e LEFT JOIN hr_profiles p ON p.employee_id=e.id
                                      WHERE p.emp_code IS NULL OR p.emp_code='' ORDER BY e.id""").fetchall():
            assign_code(conn, eid)
        conn.commit()


def make_code(fmt, n, when=None):
    when = when or datetime.now(IST)
    out = fmt.replace("{YYYY}", when.strftime("%Y")).replace("{YY}", when.strftime("%y")).replace("{MM}", when.strftime("%m"))
    m = re.search(r"\{(N+)\}", out)
    num = str(n).zfill(len(m.group(1))) if m else str(n)
    return (out[:m.start()] + num + out[m.end():]) if m else out + num


def assign_code(conn, emp_id):
    """Give an employee the next employee ID from the HR format (if they have none). HR can edit it later."""
    conn.execute("INSERT OR IGNORE INTO hr_profiles (employee_id) VALUES (?)", (emp_id,))
    cur = conn.execute("SELECT emp_code FROM hr_profiles WHERE employee_id=?", (emp_id,)).fetchone()
    if cur and cur[0]:
        return cur[0]
    S = settings(conn)
    fmt = S.get("emp_code_format") or "ATE{NNNN}"
    n = int(fnum(S, "emp_code_next", 1)) or 1
    for _ in range(10000):
        code = make_code(fmt, n).upper()
        n += 1
        if not conn.execute("SELECT 1 FROM hr_profiles WHERE upper(emp_code)=?", (code,)).fetchone():
            break
    conn.execute("UPDATE hr_profiles SET emp_code=? WHERE employee_id=?", (code, emp_id))
    conn.execute("INSERT OR REPLACE INTO hr_settings (key, value) VALUES ('emp_code_next', ?)", (str(n),))
    return code


def age_hours(created, end=None):
    try:
        a = datetime.fromisoformat(created)
        b = datetime.fromisoformat(end) if end else _now()
        if a.tzinfo is None:
            a = a.replace(tzinfo=timezone.utc)
        if b.tzinfo is None:
            b = b.replace(tzinfo=timezone.utc)
        return round(max(0.0, (b - a).total_seconds() / 3600), 2)
    except Exception:
        return 0.0


def settings(conn):
    s = dict(DEFAULT_SETTINGS)
    s.update({r[0]: r[1] for r in conn.execute("SELECT key, value FROM hr_settings")})
    return s


def fnum(s, k, default=0.0):
    try:
        return float(s.get(k) or default)
    except ValueError:
        return default


# ------------------------------------------------------------------ calendar maths
def is_off(day, S, holidays):
    offs = {int(x) for x in (S.get("weekly_off") or "").split(",") if x.strip().isdigit()}
    if day.weekday() in offs or day.isoformat() in holidays:
        return True
    if S.get("second_fourth_saturday") == "1" and day.weekday() == 5 and (day.day - 1) // 7 in (1, 3):
        return True
    return False


def holiday_set(conn, year=None):
    q = "SELECT day FROM hr_holidays" + (" WHERE substr(day,1,4)=?" if year else "")
    return {r[0] for r in conn.execute(q, (str(year),) if year else ())}


def leave_days(conn, start, end, half):
    if end < start:
        raise HTTPException(status_code=422, detail="The end date is before the start date.")
    if (end - start).days > 120:
        raise HTTPException(status_code=422, detail="A single leave can be at most 120 days.")
    S, hol = settings(conn), holiday_set(conn)
    n, d = 0.0, start
    while d <= end:
        if not is_off(d, S, hol):
            n += 1
        d += timedelta(days=1)
    if half:
        if start != end:
            raise HTTPException(status_code=422, detail="A half day is for one date only.")
        n = 0.5 if n else 0
    if n == 0:
        raise HTTPException(status_code=422, detail="These dates are all weekly offs or holidays.")
    return n


def balances(conn, emp_id, year):
    out = []
    for t in conn.execute("SELECT * FROM hr_leave_types ORDER BY active DESC, id"):
        adj = conn.execute("SELECT COALESCE(SUM(days),0) FROM hr_leave_adjust WHERE employee_id=? AND type_id=? AND year=?",
                           (emp_id, t["id"], year)).fetchone()[0]
        used = conn.execute("SELECT COALESCE(SUM(days),0) FROM hr_leaves WHERE employee_id=? AND type_id=? AND status='approved' "
                            "AND substr(start,1,4)=?", (emp_id, t["id"], str(year))).fetchone()[0]
        pend = conn.execute("SELECT COALESCE(SUM(days),0) FROM hr_leaves WHERE employee_id=? AND type_id=? AND status='pending' "
                            "AND substr(start,1,4)=?", (emp_id, t["id"], str(year))).fetchone()[0]
        total = (t["quota"] or 0) + adj
        out.append({"type_id": t["id"], "code": t["code"], "name": t["name"], "paid": bool(t["paid"]), "active": bool(t["active"]),
                    "half_day": bool(t["half_day"]), "quota": t["quota"], "adjusted": adj, "total": total, "used": used,
                    "pending": pend, "left": round(total - used - pend, 2), "limited": bool(t["paid"])})
    return out


# ------------------------------------------------------------------ payroll maths
def structure(conn, emp_id, month=None):
    q = "SELECT * FROM hr_salary WHERE employee_id=?"
    args = [emp_id]
    if month:
        q += " AND (effective_from IS NULL OR effective_from='' OR substr(effective_from,1,7)<=?)"
        args.append(month)
    r = conn.execute(q + " ORDER BY effective_from DESC, id DESC LIMIT 1", args).fetchone()
    return dict(r) if r else None


def compute_pay(S, st, month_days, paid_days):
    """Monthly payslip numbers from a salary structure. Everything is prorated by paid days."""
    r2 = lambda x: round(x + 1e-9, 2)
    monthly_ctc = (st["ctc_annual"] or 0) / 12.0
    basic_pct = st["basic_pct"] if st.get("basic_pct") is not None else fnum(S, "basic_pct", 50)
    hra_pct = st["hra_pct"] if st.get("hra_pct") is not None else fnum(S, "hra_pct", 40)
    pf_on = bool(st.get("pf")) and S.get("pf_on") == "1"
    pf_rate, cap = fnum(S, "pf_rate", 12) / 100, fnum(S, "pf_wage_cap", 15000)
    basic = monthly_ctc * basic_pct / 100
    er_pf = min(basic, cap) * pf_rate if pf_on else 0
    gross_full = monthly_ctc - er_pf
    esi_on = bool(st.get("esi")) and S.get("esi_on") == "1" and gross_full <= fnum(S, "esi_limit", 21000)
    if esi_on:      # CTC also holds the employer's ESI share
        gross_full = gross_full / (1 + fnum(S, "esi_er_rate", 3.25) / 100)
    hra = basic * hra_pct / 100
    special = max(0.0, gross_full - basic - hra)
    f = (paid_days / month_days) if month_days else 0
    earn = {"Basic": r2(basic * f), "HRA": r2(hra * f), "Special allowance": r2(special * f)}
    gross = r2(sum(earn.values()))
    ded = {}
    if pf_on:
        ded["Provident fund (PF)"] = r2(min(earn["Basic"], cap * f if f < 1 else cap) * pf_rate)
    if esi_on:
        ded["ESI"] = r2(gross * fnum(S, "esi_emp_rate", 0.75) / 100)
    pt = st["pt_monthly"] if st.get("pt_monthly") is not None else fnum(S, "pt_monthly", 0)
    if pt:
        ded["Professional tax"] = r2(pt if paid_days else 0)
    if st.get("tds_monthly"):
        ded["Income tax (TDS)"] = r2(st["tds_monthly"])
    return {"earnings": earn, "deductions": ded, "employer": {"Employer PF": r2(er_pf * f),
            **({"Employer ESI": r2(gross * fnum(S, "esi_er_rate", 3.25) / 100)} if esi_on else {})}}


def month_attendance(conn, emp_id, month):
    """Working days, present days, paid leave, unpaid leave and absent days of an employee in a month."""
    y, m = int(month[:4]), int(month[5:])
    days = calendar.monthrange(y, m)[1]
    S, hol = settings(conn), holiday_set(conn, y)
    prof = conn.execute("SELECT doj, exit_date FROM hr_profiles WHERE employee_id=?", (emp_id,)).fetchone()
    doj = date.fromisoformat(prof["doj"]) if prof and prof["doj"] else None
    exit_d = date.fromisoformat(prof["exit_date"]) if prof and prof["exit_date"] else None
    att = {r["day"]: r for r in conn.execute("SELECT * FROM hr_attendance WHERE employee_id=? AND substr(day,1,7)=?", (emp_id, month))}
    leaves = conn.execute("""SELECT l.*, t.paid FROM hr_leaves l JOIN hr_leave_types t ON t.id=l.type_id
                             WHERE l.employee_id=? AND l.status='approved' AND l.start<=? AND l.end>=?""",
                          (emp_id, "%s-%02d" % (month, days), month + "-01")).fetchall()
    on_leave = {}
    for l in leaves:
        d = date.fromisoformat(l["start"])
        while d <= date.fromisoformat(l["end"]):
            if d.strftime("%Y-%m") == month and not is_off(d, S, hol):
                on_leave[d.isoformat()] = (0.5 if l["half_day"] else 1.0, bool(l["paid"]))
            d += timedelta(days=1)
    working = present = paid_leave = unpaid_leave = absent = not_joined = 0.0
    full_h, half_h = fnum(S, "full_day_hours", 8), fnum(S, "half_day_hours", 4.5)
    today = today_ist()
    for i in range(1, days + 1):
        d = date(y, m, i)
        if (doj and d < doj) or (exit_d and d > exit_d):
            not_joined += 1
            continue
        if is_off(d, S, hol):
            continue
        working += 1
        k = d.isoformat()
        if k in on_leave:
            amt, paid = on_leave[k]
            if paid:
                paid_leave += amt
            else:
                unpaid_leave += amt
            if amt == 0.5:
                present += 0.5 if k in att else 0
                if k not in att and d <= today:
                    absent += 0.5
            continue
        a = att.get(k)
        st = day_status(a, full_h, half_h)
        if st == "present":
            present += 1
        elif st == "half_day":
            present += 0.5
            absent += 0.5
        elif d <= today:
            absent += 1
    lop = unpaid_leave + absent
    return {"month_days": days, "working_days": working, "present": present, "paid_leave": paid_leave,
            "unpaid_leave": unpaid_leave, "absent": absent, "not_joined": not_joined, "lop_days": lop,
            "paid_days": max(0.0, days - not_joined - lop)}


def day_status(a, full_h=8, half_h=4.5):
    if not a:
        return "absent"
    if a["status"] in ("present", "half_day", "absent", "leave"):
        return a["status"]
    if a["check_in"] and a["check_out"]:
        h = hours(a["check_in"], a["check_out"])
        return "present" if h >= half_h + (full_h - half_h) * 0.5 else ("half_day" if h > 0 else "absent")
    return "present" if a["check_in"] else "absent"


def hours(a, b):
    try:
        t1 = datetime.strptime(a[:5], "%H:%M")
        t2 = datetime.strptime(b[:5], "%H:%M")
        return max(0.0, (t2 - t1).total_seconds() / 3600)
    except Exception:
        return 0.0


def inr(n):
    return "Rs " + format(round(n or 0, 2), ",.2f")


# ------------------------------------------------------------------ payslip PDF
def payslip_pdf(company, emp, prof, slip):
    import docs as DOCS
    from reportlab.lib import colors
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, Spacer, Table, TableStyle
    st = DOCS._styles()
    buf = io.BytesIO()
    doc = DOCS._doc(buf, "Payslip %s" % slip["month"])
    d = slip["data"]
    month_name = datetime.strptime(slip["month"] + "-01", "%Y-%m-%d").strftime("%B %Y")
    P = lambda t, s="base": Paragraph(t, st[s])
    prof = prof or {}
    info = [["Employee", emp["name"] or emp["username"], "Employee code", prof.get("emp_code") or "-"],
            ["Designation", emp.get("designation") or "-", "Department", prof.get("department") or "-"],
            ["Date of joining", prof.get("doj") or "-", "PAN", prof.get("pan") or "-"],
            ["Bank account", ("XXXX" + prof["bank_account"][-4:]) if prof.get("bank_account") else "-", "UAN", prof.get("uan") or "-"],
            ["Days in month", "%g" % d["month_days"], "Paid days", "%g" % d["paid_days"]],
            ["Loss of pay days", "%g" % d.get("lop_days", 0), "Pay month", month_name]]
    t1 = Table([[P("<b>%s</b>" % a) if i % 2 == 0 else P(str(a)) for i, a in enumerate(row)] for row in info],
               colWidths=[32 * mm, 57 * mm, 32 * mm, 57 * mm])
    t1.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cfe1df")),
                            ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#f1faf8")),
                            ("BACKGROUND", (2, 0), (2, -1), colors.HexColor("#f1faf8")),
                            ("VALIGN", (0, 0), (-1, -1), "MIDDLE")]))
    earn, ded = list(d["earnings"].items()), list(d["deductions"].items())
    from reportlab.lib.styles import ParagraphStyle
    wh = ParagraphStyle("wh", parent=st["base"], textColor=colors.white)
    whr = ParagraphStyle("whr", parent=st["right"], textColor=colors.white)
    rows = [[Paragraph("<b>Earnings</b>", wh), Paragraph("<b>Amount</b>", whr), Paragraph("<b>Deductions</b>", wh), Paragraph("<b>Amount</b>", whr)]]
    for i in range(max(len(earn), len(ded))):
        e = earn[i] if i < len(earn) else ("", None)
        x = ded[i] if i < len(ded) else ("", None)
        rows.append([P(e[0]), P(inr(e[1]) if e[1] is not None else "", "right"), P(x[0]), P(inr(x[1]) if x[1] is not None else "", "right")])
    rows.append([P("<b>Gross earnings</b>"), P("<b>%s</b>" % inr(slip["gross"]), "right"),
                 P("<b>Total deductions</b>"), P("<b>%s</b>" % inr(slip["deductions"]), "right")])
    t2 = Table(rows, colWidths=[57 * mm, 32 * mm, 57 * mm, 32 * mm])
    t2.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cfe1df")),
                            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0b6f6a")),
                            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                            ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#f1faf8"))]))
    net = Table([[P("<b>Net pay</b>"), P("<b>%s</b>" % inr(slip["net"]), "right")],
                 [P(words(slip["net"]), "small"), ""]], colWidths=[120 * mm, 58 * mm])
    net.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#effcfa")),
                             ("BOX", (0, 0), (-1, -1), 0.8, colors.HexColor("#0b6f6a")), ("SPAN", (0, 1), (1, 1))]))
    story = [P("Payslip for %s" % month_name, "title"),
             Spacer(1, 8), t1, Spacer(1, 10), t2, Spacer(1, 10), net]
    if d.get("employer"):
        story += [Spacer(1, 8), P("Paid by the company on top (part of CTC): " +
                                  ", ".join("%s %s" % (k, inr(v)) for k, v in d["employer"].items() if v), "small")]
    if slip.get("note"):
        story += [Spacer(1, 6), P("Note: " + DOCS.B._esc(slip["note"]), "small")]
    story += [Spacer(1, 14), P("This is a computer-generated payslip and does not need a signature.", "small")]
    deco = DOCS._letterhead(company, "Payslip %s | %s" % (slip["month"], prof.get("emp_code") or emp["username"]))
    doc.build(story, onFirstPage=deco, onLaterPages=deco)
    return buf.getvalue()


ONES = ["", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten", "Eleven", "Twelve", "Thirteen",
        "Fourteen", "Fifteen", "Sixteen", "Seventeen", "Eighteen", "Nineteen"]
TENS = ["", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety"]


def _w(n):
    if n < 20:
        return ONES[n]
    if n < 100:
        return (TENS[n // 10] + " " + ONES[n % 10]).strip()
    if n < 1000:
        return (ONES[n // 100] + " Hundred " + _w(n % 100)).strip()
    for div, name in ((10000000, "Crore"), (100000, "Lakh"), (1000, "Thousand")):
        if n >= div:
            return (_w(n // div) + " " + name + " " + _w(n % div)).strip()
    return ""


def words(amount):
    rupees = int(round(amount or 0))
    return "Rupees " + (_w(rupees) or "Zero") + " only"


# ------------------------------------------------------------------ API
def register(app, db, get_session, audit, data_dir):
    init_tables(db)
    root = Path(data_dir) / "hr"
    (root / "form16").mkdir(parents=True, exist_ok=True)
    (root / "docs").mkdir(parents=True, exist_ok=True)
    (root / "policies").mkdir(parents=True, exist_ok=True)
    (root / "photos").mkdir(parents=True, exist_ok=True)

    def me(request, *perms, any_of=False):
        return access.require(db, get_session, request, *perms, any_of=any_of)

    def has(e, p):
        return p in e["perms"]

    def emp_row(conn, emp_id):
        r = conn.execute("SELECT id, username, name, designation, reports_to, active, role FROM employees WHERE id=?", (emp_id,)).fetchone()
        if not r:
            raise HTTPException(status_code=404, detail="Employee not found.")
        return dict(r)

    def name_of(x):
        return (x["name"] or x["username"]) if x else ""

    def emp_email(conn, emp_id):
        r = conn.execute("SELECT email FROM hr_profiles WHERE employee_id=?", (emp_id,)).fetchone()
        return r[0] if r and r[0] else ""

    def team_ids(conn, e):
        return [r[0] for r in conn.execute("SELECT id FROM employees WHERE reports_to=?", (e["id"],))]

    def can_see_emp(conn, e, emp_id, hr_perm):
        if emp_id == e["id"] or e["role"] == "admin" or has(e, hr_perm) or has(e, "approvals.all"):
            return True
        return emp_id in subtree(conn, e["id"])

    def notify_to(emp_id, title, body="", link=""):
        if not emp_id:
            return
        with closing(db()) as conn:
            conn.execute("INSERT INTO staff_notifications (at,kind,title,body,link,perm,to_emp) VALUES (?,?,?,?,?,?,?)",
                         (_iso(), "hr", title[:200], body[:500], link[:200], "", emp_id))
            conn.commit()

    def mail_to(emp_id, subject, text):
        with closing(db()) as conn:
            to = emp_email(conn, emp_id)
        if to:
            MAIL.send(to, subject, text + "\n\nOpen the staff portal: %s/portal/admin/\n\nAgile Tech Experts HR" % SITE)

    def approvers(conn, emp_id):
        """Who approves this person's requests: their manager, else admins and people with approvals.all."""
        r = conn.execute("SELECT reports_to FROM employees WHERE id=?", (emp_id,)).fetchone()
        if r and r[0]:
            m = conn.execute("SELECT id FROM employees WHERE id=? AND active=1", (r[0],)).fetchone()
            if m:
                return [m[0]]
        out = []
        for x in conn.execute("SELECT id, role, perms FROM employees WHERE active=1 AND id!=?", (emp_id,)):
            if x["role"] == "admin" or "approvals.all" in access._list(x["perms"]):
                out.append(x["id"])
        return out

    # ================================================================ who am I (for the menu)
    @app.get("/api/hrms/me")
    def hrms_me(request: Request):
        e = me(request)
        with closing(db()) as conn:
            team = team_ids(conn, e)
            pend = 0
            if team or e["role"] == "admin" or has(e, "approvals.all"):
                pend = len(pending_for(conn, e))
            prof = conn.execute("SELECT * FROM hr_profiles WHERE employee_id=?", (e["id"],)).fetchone()
            below = len(subtree(conn, e["id"]))
        return {"id": e["id"], "is_owner": bool(e.get("is_owner")), "team_size": len(team), "team_all": below, "approvals_pending": pend, "manager": bool(team),
                "can_approve_all": e["role"] == "admin" or has(e, "approvals.all"), "profile": dict(prof) if prof else {}}

    # ================================================================ settings, holidays
    @app.get("/api/hrms/settings")
    def get_settings(request: Request):
        me(request)
        with closing(db()) as conn:
            S = settings(conn)
            hol = [dict(r) for r in conn.execute("SELECT * FROM hr_holidays ORDER BY day")]
        return {"settings": S, "holidays": hol}

    @app.put("/api/hrms/settings")
    def put_settings(b: SettingsIn, request: Request):
        e = me(request, "hr.attendance", "hr.leave", "hr.payroll", "hr.employees", any_of=True)
        allowed = set(DEFAULT_SETTINGS)
        payroll_keys = {"pf_on", "pf_rate", "pf_wage_cap", "esi_on", "esi_limit", "esi_emp_rate", "esi_er_rate", "pt_monthly",
                        "basic_pct", "hra_pct"}
        code_keys = {"emp_code_format", "emp_code_next"}
        with closing(db()) as conn:
            for k, v in b.values.items():
                if k not in allowed:
                    continue
                if k in payroll_keys and not has(e, "hr.payroll"):
                    raise HTTPException(status_code=403, detail="Payroll settings need the Payroll right.")
                if k in code_keys:
                    if not has(e, "hr.employees"):
                        raise HTTPException(status_code=403, detail="Employee ID format needs the Employees right.")
                    if k == "emp_code_format" and not re.fullmatch(r"[A-Za-z0-9/_\-{}]{1,30}", str(v)):
                        raise HTTPException(status_code=422, detail="Format may use letters, numbers, - / _ and {YYYY} {YY} {MM} {NNNN}.")
                    if k == "emp_code_next" and not str(v).isdigit():
                        raise HTTPException(status_code=422, detail="Next number must be a number.")
                elif k not in payroll_keys and not (has(e, "hr.attendance") or has(e, "hr.leave")):
                    raise HTTPException(status_code=403, detail="You don't have the right for this setting.")
                conn.execute("INSERT OR REPLACE INTO hr_settings (key, value) VALUES (?, ?)", (k, str(v)[:200].strip()))
            conn.commit()
        audit(e["username"], "hr.settings", ", ".join("%s=%s" % (k, v) for k, v in b.values.items())[:400])
        return {"ok": True}

    @app.post("/api/hrms/holidays")
    def add_holiday(b: HolidayIn, request: Request):
        e = me(request, "hr.leave", "hr.attendance", any_of=True)
        d = _d(b.day)
        try:
            with closing(db()) as conn:
                conn.execute("INSERT INTO hr_holidays (day, name) VALUES (?, ?)", (d.isoformat(), b.name.strip()))
                conn.commit()
        except Exception:
            raise HTTPException(status_code=409, detail="There is already a holiday on that date.")
        audit(e["username"], "hr.holiday.add", "%s %s" % (d, b.name))
        return {"ok": True}

    @app.delete("/api/hrms/holidays/{hid}")
    def del_holiday(hid: int, request: Request):
        e = me(request, "hr.leave", "hr.attendance", any_of=True)
        with closing(db()) as conn:
            conn.execute("DELETE FROM hr_holidays WHERE id=?", (hid,))
            conn.commit()
        audit(e["username"], "hr.holiday.delete", str(hid))
        return {"ok": True}

    # ================================================================ attendance
    def place(conn, ip, lat, lng):
        S = settings(conn)
        ips = [x.strip() for x in (S.get("office_ips") or "").split(",") if x.strip()]
        if ip and any(ip == x or (x.endswith(".") and ip.startswith(x)) for x in ips):
            return "Office (network)"
        try:
            olat, olng, rad = float(S["office_lat"]), float(S["office_lng"]), float(S.get("office_radius_m") or 200)
        except (ValueError, KeyError, TypeError):
            olat = None
        if lat is not None and lng is not None and olat is not None:
            from math import asin, cos, radians, sin, sqrt
            dlat, dlng = radians(lat - olat), radians(lng - olng)
            a = sin(dlat / 2) ** 2 + cos(radians(olat)) * cos(radians(lat)) * sin(dlng / 2) ** 2
            dist = 2 * 6371000 * asin(sqrt(a))
            return "Office" if dist <= rad else "Away from office (%.1f km)" % (dist / 1000)
        return "Location not shared" if lat is None else "Location shared"

    @app.post("/api/hrms/attendance/check-in")
    def check_in(b: CheckIn, request: Request):
        e = me(request)
        now = datetime.now(IST)
        day = now.date().isoformat()
        ip = client_ip(request)
        with closing(db()) as conn:
            r = conn.execute("SELECT * FROM hr_attendance WHERE employee_id=? AND day=?", (e["id"], day)).fetchone()
            if r and r["check_in"]:
                raise HTTPException(status_code=409, detail="You already checked in today at %s." % r["check_in"])
            pl = place(conn, ip, b.lat, b.lng)
            conn.execute("""INSERT INTO hr_attendance (employee_id, day, check_in, in_ip, in_lat, in_lng, in_acc, in_place, source, note, updated_at)
                            VALUES (?,?,?,?,?,?,?,?,'portal',?,?)
                            ON CONFLICT(employee_id, day) DO UPDATE SET check_in=excluded.check_in, in_ip=excluded.in_ip,
                            in_lat=excluded.in_lat, in_lng=excluded.in_lng, in_acc=excluded.in_acc, in_place=excluded.in_place,
                            updated_at=excluded.updated_at""",
                         (e["id"], day, now.strftime("%H:%M"), ip, b.lat, b.lng, b.accuracy, pl, b.note.strip(), _iso()))
            conn.commit()
        return {"ok": True, "time": now.strftime("%H:%M"), "place": pl, "ip": ip}

    @app.post("/api/hrms/attendance/check-out")
    def check_out(b: CheckIn, request: Request):
        e = me(request)
        now = datetime.now(IST)
        day = now.date().isoformat()
        ip = client_ip(request)
        with closing(db()) as conn:
            r = conn.execute("SELECT * FROM hr_attendance WHERE employee_id=? AND day=?", (e["id"], day)).fetchone()
            if not r or not r["check_in"]:
                raise HTTPException(status_code=409, detail="Check in first.")
            pl = place(conn, ip, b.lat, b.lng)
            conn.execute("UPDATE hr_attendance SET check_out=?, out_ip=?, out_lat=?, out_lng=?, out_acc=?, out_place=?, updated_at=? WHERE id=?",
                         (now.strftime("%H:%M"), ip, b.lat, b.lng, b.accuracy, pl, _iso(), r["id"]))
            conn.commit()
        return {"ok": True, "time": now.strftime("%H:%M"), "place": pl, "ip": ip}

    def att_rows(conn, emp_id, month):
        S = settings(conn)
        full_h, half_h = fnum(S, "full_day_hours", 8), fnum(S, "half_day_hours", 4.5)
        out = []
        for r in conn.execute("SELECT * FROM hr_attendance WHERE employee_id=? AND substr(day,1,7)=? ORDER BY day", (emp_id, month)):
            d = dict(r)
            d["hours"] = round(hours(r["check_in"], r["check_out"]), 2) if r["check_in"] and r["check_out"] else None
            d["day_status"] = day_status(r, full_h, half_h)
            late = None
            if r["check_in"] and S.get("shift_start"):
                late = hours(S["shift_start"], r["check_in"]) * 60 > fnum(S, "late_after_min", 15)
            d["late"] = bool(late)
            out.append(d)
        return out

    @app.get("/api/hrms/attendance")
    def attendance(request: Request, month: str = "", employee_id: int = 0):
        e = me(request)
        month = month if re.fullmatch(r"\d{4}-\d{2}", month or "") else today_ist().strftime("%Y-%m")
        emp_id = employee_id or e["id"]
        with closing(db()) as conn:
            if not can_see_emp(conn, e, emp_id, "hr.attendance"):
                raise HTTPException(status_code=403, detail="You can see only your own and your team's attendance.")
            today = conn.execute("SELECT * FROM hr_attendance WHERE employee_id=? AND day=?", (emp_id, today_ist().isoformat())).fetchone()
            summary = month_attendance(conn, emp_id, month)
            hol = [dict(r) for r in conn.execute("SELECT * FROM hr_holidays WHERE substr(day,1,7)=? ORDER BY day", (month,))]
            return {"employee": emp_row(conn, emp_id), "month": month, "rows": att_rows(conn, emp_id, month),
                    "today": dict(today) if today else None, "summary": summary, "holidays": hol}

    @app.get("/api/hrms/attendance/day")
    def attendance_day(request: Request, day: str = ""):
        """Everyone (HR) or my team (manager) on one day."""
        e = me(request)
        d = _d(day) if day else today_ist()
        with closing(db()) as conn:
            if e["role"] == "admin" or has(e, "hr.attendance") or has(e, "approvals.all"):
                emps = conn.execute("SELECT id, username, name, designation FROM employees WHERE active=1 ORDER BY name").fetchall()
            else:
                emps = conn.execute("SELECT id, username, name, designation FROM employees WHERE active=1 AND reports_to=? ORDER BY name",
                                    (e["id"],)).fetchall()
                if not emps:
                    raise HTTPException(status_code=403, detail="No team reports to you.")
            S = settings(conn)
            full_h, half_h = fnum(S, "full_day_hours", 8), fnum(S, "half_day_hours", 4.5)
            off = is_off(d, S, holiday_set(conn))
            out = []
            for x in emps:
                a = conn.execute("SELECT * FROM hr_attendance WHERE employee_id=? AND day=?", (x["id"], d.isoformat())).fetchone()
                lv = conn.execute("""SELECT t.code, l.half_day, l.status FROM hr_leaves l JOIN hr_leave_types t ON t.id=l.type_id
                                     WHERE l.employee_id=? AND l.status IN ('approved','pending') AND l.start<=? AND l.end>=?""",
                                  (x["id"], d.isoformat(), d.isoformat())).fetchone()
                row = {"employee": dict(x), "att": dict(a) if a else None, "leave": dict(lv) if lv else None,
                       "status": "off" if off else ("leave" if lv and lv["status"] == "approved" and not lv["half_day"] else day_status(a, full_h, half_h))}
                if a and a["check_in"] and a["check_out"]:
                    row["hours"] = round(hours(a["check_in"], a["check_out"]), 2)
                out.append(row)
        return {"day": d.isoformat(), "off": off, "rows": out, "hr": e["role"] == "admin" or has(e, "hr.attendance")}

    @app.put("/api/hrms/attendance")
    def set_attendance(b: AttendanceIn, request: Request):
        e = me(request, "hr.attendance")
        d = _d(b.day)
        for t in (b.check_in, b.check_out):
            if t and not re.fullmatch(r"[0-2]\d:[0-5]\d", t):
                raise HTTPException(status_code=422, detail="Time must be HH:MM (24-hour).")
        if b.status and b.status not in ("present", "half_day", "absent", "leave"):
            raise HTTPException(status_code=422, detail="Unknown status.")
        with closing(db()) as conn:
            emp_row(conn, b.employee_id)
            if not (b.check_in or b.check_out or b.status):
                conn.execute("DELETE FROM hr_attendance WHERE employee_id=? AND day=?", (b.employee_id, d.isoformat()))
            else:
                conn.execute("""INSERT INTO hr_attendance (employee_id, day, check_in, check_out, status, note, source, edited_by, updated_at)
                                VALUES (?,?,?,?,?,?,'hr',?,?) ON CONFLICT(employee_id, day) DO UPDATE SET check_in=excluded.check_in,
                                check_out=excluded.check_out, status=excluded.status, note=excluded.note, edited_by=excluded.edited_by,
                                updated_at=excluded.updated_at, source=CASE WHEN hr_attendance.source='portal' THEN 'portal+hr' ELSE 'hr' END""",
                             (b.employee_id, d.isoformat(), b.check_in or None, b.check_out or None, b.status or None,
                              b.note.strip(), e["username"], _iso()))
            conn.commit()
        audit(e["username"], "hr.attendance.edit", "emp %d %s %s-%s %s" % (b.employee_id, d, b.check_in, b.check_out, b.status))
        return {"ok": True}

    @app.post("/api/hrms/attendance/import")
    async def import_attendance(request: Request):
        """CSV from the biometric machine: employee code, date, in time, out time (header row optional)."""
        e = me(request, "hr.attendance")
        raw = (await request.body())[:2_000_000]
        text = raw.decode("utf-8-sig", "ignore")
        done, skipped, errs = 0, 0, []
        with closing(db()) as conn:
            codes = {r[0].strip().upper(): r[1] for r in conn.execute("SELECT emp_code, employee_id FROM hr_profiles WHERE emp_code IS NOT NULL AND emp_code!=''")}
            for i, row in enumerate(csv.reader(io.StringIO(text)), 1):
                if not row or not any(c.strip() for c in row):
                    continue
                code = row[0].strip().upper()
                if i == 1 and not re.search(r"\d", "".join(row[1:2])):
                    continue        # header
                if code not in codes:
                    skipped += 1
                    if len(errs) < 10:
                        errs.append("Line %d: no employee with code %s (set it in Employees)" % (i, row[0].strip()))
                    continue
                try:
                    ds = row[1].strip()
                    d = date.fromisoformat(ds) if "-" in ds and len(ds.split("-")[0]) == 4 else datetime.strptime(ds.replace("-", "/"), "%d/%m/%Y").date()
                    tin = (row[2].strip()[:5] if len(row) > 2 else "") or None
                    tout = (row[3].strip()[:5] if len(row) > 3 else "") or None
                    for t in (tin, tout):
                        if t and not re.fullmatch(r"\d{1,2}:\d{2}", t):
                            raise ValueError
                    tin = tin.zfill(5) if tin else None
                    tout = tout.zfill(5) if tout else None
                except Exception:
                    skipped += 1
                    if len(errs) < 10:
                        errs.append("Line %d: date must be YYYY-MM-DD or DD/MM/YYYY and times HH:MM" % i)
                    continue
                conn.execute("""INSERT INTO hr_attendance (employee_id, day, check_in, check_out, source, edited_by, updated_at)
                                VALUES (?,?,?,?,'biometric',?,?) ON CONFLICT(employee_id, day) DO UPDATE SET
                                check_in=COALESCE(hr_attendance.check_in, excluded.check_in), check_out=COALESCE(excluded.check_out, hr_attendance.check_out),
                                source=hr_attendance.source || '+biometric', updated_at=excluded.updated_at""",
                             (codes[code], d.isoformat(), tin, tout, e["username"], _iso()))
                done += 1
            conn.commit()
        audit(e["username"], "hr.attendance.import", "%d rows, %d skipped" % (done, skipped))
        return {"ok": True, "imported": done, "skipped": skipped, "errors": errs}

    # ================================================================ leave
    @app.get("/api/hrms/leave-types")
    def leave_types(request: Request):
        me(request)
        with closing(db()) as conn:
            rows = [dict(r) for r in conn.execute("""SELECT t.*, (SELECT COUNT(*) FROM hr_leaves l WHERE l.type_id=t.id) AS used_in
                                                     FROM hr_leave_types t ORDER BY t.active DESC, t.id""")]
        return {"items": rows}

    @app.post("/api/hrms/leave-types")
    def add_leave_type(b: LeaveTypeIn, request: Request):
        e = me(request, "hr.leave")
        try:
            with closing(db()) as conn:
                conn.execute("INSERT INTO hr_leave_types (code,name,quota,paid,carry_max,half_day,active) VALUES (?,?,?,?,?,?,?)",
                             (b.code.strip().upper(), b.name.strip(), b.quota, int(b.paid), b.carry_max, int(b.half_day), int(b.active)))
                conn.commit()
        except Exception:
            raise HTTPException(status_code=409, detail="A leave type with this code already exists.")
        audit(e["username"], "hr.leave_type.add", "%s %s quota %s" % (b.code, b.name, b.quota))
        return {"ok": True}

    @app.patch("/api/hrms/leave-types/{tid}")
    def edit_leave_type(tid: int, b: LeaveTypeIn, request: Request):
        e = me(request, "hr.leave")
        try:
            with closing(db()) as conn:
                cur = conn.execute("UPDATE hr_leave_types SET code=?, name=?, quota=?, paid=?, carry_max=?, half_day=?, active=? WHERE id=?",
                                   (b.code.strip().upper(), b.name.strip(), b.quota, int(b.paid), b.carry_max, int(b.half_day), int(b.active), tid))
                conn.commit()
        except Exception:
            raise HTTPException(status_code=409, detail="A leave type with this code already exists.")
        if not cur.rowcount:
            raise HTTPException(status_code=404, detail="Leave type not found.")
        audit(e["username"], "hr.leave_type.edit", "%s %s quota %s active %s" % (b.code, b.name, b.quota, b.active))
        return {"ok": True}

    @app.delete("/api/hrms/leave-types/{tid}")
    def del_leave_type(tid: int, request: Request):
        e = me(request, "hr.leave")
        with closing(db()) as conn:
            if conn.execute("SELECT 1 FROM hr_leaves WHERE type_id=? LIMIT 1", (tid,)).fetchone():
                raise HTTPException(status_code=409, detail="Leaves of this type exist. Turn it off (Active) instead of deleting.")
            conn.execute("DELETE FROM hr_leave_adjust WHERE type_id=?", (tid,))
            conn.execute("DELETE FROM hr_leave_types WHERE id=?", (tid,))
            conn.commit()
        audit(e["username"], "hr.leave_type.delete", str(tid))
        return {"ok": True}

    @app.get("/api/hrms/leave")
    def my_leave(request: Request, year: int = 0, employee_id: int = 0):
        e = me(request)
        year = year or today_ist().year
        emp_id = employee_id or e["id"]
        with closing(db()) as conn:
            if not can_see_emp(conn, e, emp_id, "hr.leave"):
                raise HTTPException(status_code=403, detail="Not allowed.")
            rows = [dict(r) for r in conn.execute("""SELECT l.*, t.code, t.name AS type_name FROM hr_leaves l JOIN hr_leave_types t ON t.id=l.type_id
                                                     WHERE l.employee_id=? AND substr(l.start,1,4)=? ORDER BY l.start DESC""", (emp_id, str(year)))]
            adj = [dict(r) for r in conn.execute("""SELECT a.*, t.code FROM hr_leave_adjust a JOIN hr_leave_types t ON t.id=a.type_id
                                                    WHERE a.employee_id=? AND a.year=? ORDER BY a.id DESC""", (emp_id, year))]
            return {"employee": emp_row(conn, emp_id), "year": year, "balances": balances(conn, emp_id, year), "items": rows,
                    "adjustments": adj, "approvers": [emp_row(conn, x)["name"] or emp_row(conn, x)["username"] for x in approvers(conn, emp_id)]}

    @app.post("/api/hrms/leave")
    def apply_leave(b: LeaveApply, request: Request):
        e = me(request)
        s, en = _d(b.start, "start date"), _d(b.end, "end date")
        if s < today_ist() - timedelta(days=60):
            raise HTTPException(status_code=422, detail="Leave older than 60 days must be added by HR.")
        with closing(db()) as conn:
            t = conn.execute("SELECT * FROM hr_leave_types WHERE id=? AND active=1", (b.type_id,)).fetchone()
            if not t:
                raise HTTPException(status_code=422, detail="Choose a leave type.")
            if b.half_day and not t["half_day"]:
                raise HTTPException(status_code=422, detail="%s cannot be taken as a half day." % t["name"])
            days = leave_days(conn, s, en, b.half_day)
            if s.year != en.year:
                raise HTTPException(status_code=422, detail="Apply separately for each calendar year.")
            clash = conn.execute("SELECT 1 FROM hr_leaves WHERE employee_id=? AND status IN ('pending','approved') AND start<=? AND end>=?",
                                 (e["id"], en.isoformat(), s.isoformat())).fetchone()
            if clash:
                raise HTTPException(status_code=409, detail="You already have leave on some of these dates.")
            if t["paid"]:
                bal = [x for x in balances(conn, e["id"], s.year) if x["type_id"] == t["id"]][0]
                if days > bal["left"]:
                    raise HTTPException(status_code=422, detail="Not enough %s: %g day(s) left, you asked for %g. Choose Leave without pay for the rest."
                                        % (t["name"], max(0, bal["left"]), days))
            cur = conn.execute("INSERT INTO hr_leaves (employee_id,type_id,start,end,half_day,days,reason,status,created_at) VALUES (?,?,?,?,?,?,?,'pending',?)",
                               (e["id"], t["id"], s.isoformat(), en.isoformat(), int(b.half_day), days, b.reason.strip(), _iso()))
            lid = cur.lastrowid
            conn.commit()
            who = approvers(conn, e["id"])
        text = "%s applied for %g day(s) of %s: %s to %s.%s" % (e["name"] or e["username"], days, t["name"], s.strftime("%d %b"),
                                                               en.strftime("%d %b %Y"), (" Reason: " + b.reason.strip()) if b.reason.strip() else "")
        for a in who:
            notify_to(a, "Leave request: %s" % (e["name"] or e["username"]), text, "#approvals")
            mail_to(a, "Leave request from %s" % (e["name"] or e["username"]), text + "\n\nApprove or reject it in Portal > Approvals.")
        audit(e["username"], "hr.leave.apply", "%d %s %s..%s %g" % (lid, t["code"], s, en, days))
        return {"ok": True, "id": lid, "days": days}

    @app.post("/api/hrms/leave/{lid}/cancel")
    def cancel_leave(lid: int, request: Request):
        e = me(request)
        with closing(db()) as conn:
            l = conn.execute("SELECT * FROM hr_leaves WHERE id=?", (lid,)).fetchone()
            if not l:
                raise HTTPException(status_code=404, detail="Not found.")
            mine = l["employee_id"] == e["id"]
            if not (mine or has(e, "hr.leave") or e["role"] == "admin"):
                raise HTTPException(status_code=403, detail="Not allowed.")
            if l["status"] not in ("pending", "approved"):
                raise HTTPException(status_code=409, detail="This leave is already %s." % l["status"])
            if mine and l["status"] == "approved" and date.fromisoformat(l["start"]) <= today_ist() and not has(e, "hr.leave"):
                raise HTTPException(status_code=409, detail="This leave has started. Ask HR to change it.")
            conn.execute("UPDATE hr_leaves SET status='cancelled', decided_by=?, decided_at=? WHERE id=?", (e["username"], _iso(), lid))
            conn.commit()
        audit(e["username"], "hr.leave.cancel", str(lid))
        return {"ok": True}

    def pending_for(conn, e):
        rows = conn.execute("""SELECT l.*, t.code, t.name AS type_name, em.name AS emp_name, em.username AS emp_username, em.designation
                               FROM hr_leaves l JOIN hr_leave_types t ON t.id=l.type_id JOIN employees em ON em.id=l.employee_id
                               WHERE l.status='pending' AND l.employee_id!=? ORDER BY l.start""", (e["id"],)).fetchall()
        all_ok = e["role"] == "admin" or has(e, "approvals.all")
        out = []
        for r in rows:
            mgr = conn.execute("SELECT reports_to FROM employees WHERE id=?", (r["employee_id"],)).fetchone()[0]
            if mgr == e["id"] or all_ok:
                d = dict(r)
                d["balance_left"] = [x for x in balances(conn, r["employee_id"], int(r["start"][:4])) if x["type_id"] == r["type_id"]][0]["left"]
                out.append(d)
        return out

    @app.get("/api/hrms/approvals")
    def approvals(request: Request):
        e = me(request)
        with closing(db()) as conn:
            items = pending_for(conn, e)
            recent = [dict(r) for r in conn.execute("""SELECT l.*, t.code, em.name AS emp_name, em.username AS emp_username FROM hr_leaves l
                         JOIN hr_leave_types t ON t.id=l.type_id JOIN employees em ON em.id=l.employee_id
                         WHERE l.decided_by=? ORDER BY l.decided_at DESC LIMIT 20""", (e["username"],))]
        return {"items": items, "recent": recent}

    @app.post("/api/hrms/leave/{lid}/decide")
    def decide_leave(lid: int, b: LeaveDecision, request: Request):
        e = me(request)
        with closing(db()) as conn:
            l = conn.execute("SELECT l.*, t.name AS type_name FROM hr_leaves l JOIN hr_leave_types t ON t.id=l.type_id WHERE l.id=?", (lid,)).fetchone()
            if not l:
                raise HTTPException(status_code=404, detail="Not found.")
            if l["employee_id"] == e["id"]:
                raise HTTPException(status_code=403, detail="You cannot approve your own leave.")
            if not access.can_approve(db, e, l["employee_id"]):
                raise HTTPException(status_code=403, detail="Only this person's manager or management can decide.")
            if l["status"] != "pending":
                raise HTTPException(status_code=409, detail="Already %s." % l["status"])
            st = "approved" if b.approve else "rejected"
            conn.execute("UPDATE hr_leaves SET status=?, decided_by=?, decided_at=?, decision_note=? WHERE id=?",
                         (st, e["username"], _iso(), b.note.strip(), lid))
            conn.commit()
        text = "Your %s from %s to %s (%g day(s)) was %s by %s.%s" % (l["type_name"], l["start"], l["end"], l["days"], st,
                                                                      e["name"] or e["username"], (" Note: " + b.note.strip()) if b.note.strip() else "")
        notify_to(l["employee_id"], "Leave %s" % st, text, "#myleave")
        mail_to(l["employee_id"], "Your leave was %s" % st, text)
        audit(e["username"], "hr.leave.%s" % st, "%d" % lid)
        return {"ok": True, "status": st}

    @app.post("/api/hrms/leave/adjust")
    def adjust(b: AdjustIn, request: Request):
        e = me(request, "hr.leave")
        with closing(db()) as conn:
            emp_row(conn, b.employee_id)
            conn.execute("INSERT INTO hr_leave_adjust (employee_id,type_id,year,days,note,by_user,at) VALUES (?,?,?,?,?,?,?)",
                         (b.employee_id, b.type_id, b.year, b.days, b.note.strip(), e["username"], _iso()))
            conn.commit()
        audit(e["username"], "hr.leave.adjust", "emp %d type %d %d %+g %s" % (b.employee_id, b.type_id, b.year, b.days, b.note))
        return {"ok": True}

    @app.delete("/api/hrms/leave/adjust/{aid}")
    def del_adjust(aid: int, request: Request):
        e = me(request, "hr.leave")
        with closing(db()) as conn:
            conn.execute("DELETE FROM hr_leave_adjust WHERE id=?", (aid,))
            conn.commit()
        audit(e["username"], "hr.leave.adjust.delete", str(aid))
        return {"ok": True}

    @app.get("/api/hrms/leave/all")
    def all_leave(request: Request, year: int = 0):
        e = me(request, "hr.leave")
        year = year or today_ist().year
        with closing(db()) as conn:
            emps = conn.execute("SELECT id, username, name, designation FROM employees WHERE active=1 ORDER BY name").fetchall()
            out = [{"employee": dict(x), "balances": balances(conn, x["id"], year)} for x in emps]
            reqs = [dict(r) for r in conn.execute("""SELECT l.*, t.code, em.name AS emp_name, em.username AS emp_username FROM hr_leaves l
                        JOIN hr_leave_types t ON t.id=l.type_id JOIN employees em ON em.id=l.employee_id
                        WHERE substr(l.start,1,4)=? ORDER BY l.start DESC LIMIT 300""", (str(year),))]
        return {"year": year, "people": out, "requests": reqs}

    # ================================================================ salary and payslips
    def slip_out(r):
        d = dict(r)
        d["data"] = json.loads(d["data"] or "{}")
        return d

    @app.get("/api/hrms/payroll")
    def payroll(request: Request, month: str = ""):
        e = me(request, "hr.payroll")
        month = month if re.fullmatch(r"\d{4}-\d{2}", month or "") else today_ist().strftime("%Y-%m")
        with closing(db()) as conn:
            out = []
            for x in conn.execute("SELECT id, username, name, designation, active FROM employees ORDER BY active DESC, name"):
                stc = structure(conn, x["id"])
                slip = conn.execute("SELECT * FROM hr_payslips WHERE employee_id=? AND month=?", (x["id"], month)).fetchone()
                out.append({"employee": dict(x), "structure": stc, "payslip": slip_out(slip) if slip else None})
            S = settings(conn)
        return {"month": month, "people": out, "settings": {k: S[k] for k in S if k in DEFAULT_SETTINGS}}

    @app.get("/api/hrms/salary/{emp_id}")
    def salary_history(emp_id: int, request: Request):
        me(request, "hr.payroll")
        with closing(db()) as conn:
            rows = [dict(r) for r in conn.execute("SELECT * FROM hr_salary WHERE employee_id=? ORDER BY effective_from DESC, id DESC", (emp_id,))]
            S = settings(conn)
            preview = compute_pay(S, rows[0], 30, 30) if rows else None
        return {"items": rows, "preview": preview}

    @app.post("/api/hrms/salary")
    def set_salary(b: SalaryIn, request: Request):
        e = me(request, "hr.payroll")
        eff = _d(b.effective_from).isoformat() if b.effective_from else today_ist().replace(day=1).isoformat()
        with closing(db()) as conn:
            emp_row(conn, b.employee_id)
            conn.execute("""INSERT INTO hr_salary (employee_id, ctc_annual, basic_pct, hra_pct, pf, esi, pt_monthly, tds_monthly,
                            effective_from, note, by_user, at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                         (b.employee_id, b.ctc_annual, b.basic_pct, b.hra_pct, int(b.pf), int(b.esi), b.pt_monthly, b.tds_monthly,
                          eff, b.note.strip(), e["username"], _iso()))
            conn.commit()
            S = settings(conn)
        audit(e["username"], "hr.salary.set", "emp %d CTC %.0f from %s" % (b.employee_id, b.ctc_annual, eff))
        return {"ok": True, "preview": compute_pay(S, b.model_dump(), 30, 30)}

    @app.post("/api/hrms/salary/preview")
    def preview_salary(b: SalaryIn, request: Request):
        me(request, "hr.payroll")
        with closing(db()) as conn:
            S = settings(conn)
        return compute_pay(S, b.model_dump(), 30, 30)

    def build_slip(conn, emp_id, month, by):
        stc = structure(conn, emp_id, month)
        if not stc:
            return None, "no salary set"
        S = settings(conn)
        att = month_attendance(conn, emp_id, month)
        pay = compute_pay(S, stc, att["month_days"], att["paid_days"])
        data = {**att, **pay, "ctc_annual": stc["ctc_annual"]}
        gross = round(sum(pay["earnings"].values()), 2)
        ded = round(sum(pay["deductions"].values()), 2)
        conn.execute("""INSERT INTO hr_payslips (employee_id, month, data, gross, deductions, net, status, created_by, created_at)
                        VALUES (?,?,?,?,?,?,'draft',?,?) ON CONFLICT(employee_id, month) DO UPDATE SET data=excluded.data,
                        gross=excluded.gross, deductions=excluded.deductions, net=excluded.net, created_by=excluded.created_by,
                        created_at=excluded.created_at WHERE hr_payslips.status='draft'""",
                     (emp_id, month, json.dumps(data), gross, ded, round(gross - ded, 2), by, _iso()))
        return True, ""

    @app.post("/api/hrms/payroll/run")
    def payrun(b: PayrunIn, request: Request):
        e = me(request, "hr.payroll")
        made, skipped = 0, []
        with closing(db()) as conn:
            ids = b.employee_ids or [r[0] for r in conn.execute("SELECT id FROM employees WHERE active=1")]
            for i in ids:
                pub = conn.execute("SELECT status FROM hr_payslips WHERE employee_id=? AND month=?", (i, b.month)).fetchone()
                if pub and pub[0] == "published":
                    skipped.append({"id": i, "why": "already published"})
                    continue
                ok, why = build_slip(conn, i, b.month, e["username"])
                if ok:
                    made += 1
                else:
                    skipped.append({"id": i, "why": why})
            conn.commit()
        audit(e["username"], "hr.payroll.run", "%s: %d made" % (b.month, made))
        return {"ok": True, "made": made, "skipped": skipped}

    @app.patch("/api/hrms/payslips/{sid}")
    def edit_slip(sid: int, b: PayslipEdit, request: Request):
        e = me(request, "hr.payroll")
        with closing(db()) as conn:
            r = conn.execute("SELECT * FROM hr_payslips WHERE id=?", (sid,)).fetchone()
            if not r:
                raise HTTPException(status_code=404, detail="Not found.")
            if r["status"] == "published":
                raise HTTPException(status_code=409, detail="Published payslips cannot be changed. Unpublish it first.")
            d = json.loads(r["data"])
            if b.paid_days is not None:     # recalculate from the structure with HR's paid days
                stc = structure(conn, r["employee_id"], r["month"])
                if stc:
                    pd = min(b.paid_days, d["month_days"])
                    pay = compute_pay(settings(conn), stc, d["month_days"], pd)
                    d.update(pay)
                    d["paid_days"] = pd
                    d["lop_days"] = round(d["month_days"] - d.get("not_joined", 0) - pd, 2)
            for key, part in (("earnings", b.earnings), ("deductions", b.deductions)):
                if part is not None:
                    clean = {}
                    for k, v in part.items():
                        k = str(k).strip()[:60]
                        try:
                            v = round(float(v), 2)
                        except (TypeError, ValueError):
                            raise HTTPException(status_code=422, detail="Amounts must be numbers.")
                        if k and v >= 0:
                            clean[k] = v
                    d[key] = clean
            gross, ded = round(sum(d["earnings"].values()), 2), round(sum(d["deductions"].values()), 2)
            conn.execute("UPDATE hr_payslips SET data=?, gross=?, deductions=?, net=?, note=COALESCE(?, note) WHERE id=?",
                         (json.dumps(d), gross, ded, round(gross - ded, 2), b.note, sid))
            conn.commit()
        audit(e["username"], "hr.payslip.edit", str(sid))
        return {"ok": True}

    @app.post("/api/hrms/payslips/{sid}/{action}")
    def publish_slip(sid: int, action: str, request: Request):
        e = me(request, "hr.payroll")
        if action not in ("publish", "unpublish"):
            raise HTTPException(status_code=404, detail="Not found.")
        with closing(db()) as conn:
            r = conn.execute("SELECT * FROM hr_payslips WHERE id=?", (sid,)).fetchone()
            if not r:
                raise HTTPException(status_code=404, detail="Not found.")
            conn.execute("UPDATE hr_payslips SET status=?, published_at=? WHERE id=?",
                         ("published" if action == "publish" else "draft", _iso() if action == "publish" else None, sid))
            conn.commit()
        if action == "publish":
            m = datetime.strptime(r["month"] + "-01", "%Y-%m-%d").strftime("%B %Y")
            notify_to(r["employee_id"], "Payslip for %s is ready" % m, "Download it from My pay.", "#mypay")
            mail_to(r["employee_id"], "Your payslip for %s" % m, "Your payslip for %s is ready. Download it from My pay in the staff portal." % m)
        audit(e["username"], "hr.payslip.%s" % action, str(sid))
        return {"ok": True}

    @app.delete("/api/hrms/payslips/{sid}")
    def del_slip(sid: int, request: Request):
        e = me(request, "hr.payroll")
        with closing(db()) as conn:
            r = conn.execute("SELECT status FROM hr_payslips WHERE id=?", (sid,)).fetchone()
            if r and r[0] == "published":
                raise HTTPException(status_code=409, detail="Unpublish it before deleting.")
            conn.execute("DELETE FROM hr_payslips WHERE id=?", (sid,))
            conn.commit()
        audit(e["username"], "hr.payslip.delete", str(sid))
        return {"ok": True}

    @app.get("/api/hrms/mypay")
    def my_pay(request: Request):
        e = me(request)
        with closing(db()) as conn:
            slips = [slip_out(r) for r in conn.execute("SELECT * FROM hr_payslips WHERE employee_id=? AND status='published' ORDER BY month DESC", (e["id"],))]
            f16 = [dict(r) for r in conn.execute("SELECT id, fy, part, size, at FROM hr_form16 WHERE employee_id=? ORDER BY fy DESC, part", (e["id"],))]
            stc = structure(conn, e["id"])
        return {"payslips": slips, "form16": f16, "ctc_annual": stc["ctc_annual"] if stc else None}

    @app.get("/api/hrms/payslips/{sid}/pdf")
    def slip_pdf(sid: int, request: Request):
        e = me(request)
        with closing(db()) as conn:
            r = conn.execute("SELECT * FROM hr_payslips WHERE id=?", (sid,)).fetchone()
            if not r:
                raise HTTPException(status_code=404, detail="Not found.")
            if not (has(e, "hr.payroll") or (r["employee_id"] == e["id"] and r["status"] == "published")):
                raise HTTPException(status_code=403, detail="Not allowed.")
            import billing as B
            company = B.settings(conn)
            emp = emp_row(conn, r["employee_id"])
            prof = conn.execute("SELECT * FROM hr_profiles WHERE employee_id=?", (r["employee_id"],)).fetchone()
            slip = slip_out(r)
        pdf = payslip_pdf(company, emp, dict(prof) if prof else {}, slip)
        name = "Payslip-%s-%s" % (r["month"], re.sub(r"[^A-Za-z0-9]+", "-", emp["name"] or emp["username"]).strip("-"))
        return Response(pdf, media_type="application/pdf", headers={"Content-Disposition": 'inline; filename="%s.pdf"' % name,
                                                                   "Cache-Control": "private, no-store"})

    # ---------------- Form 16 (HR uploads the PDF from TRACES / the tax consultant)
    @app.put("/api/hrms/form16/{emp_id}")
    async def upload_form16(emp_id: int, request: Request, fy: str = "", part: str = "A"):
        e = me(request, "hr.payroll")
        if not re.fullmatch(r"20\d{2}-\d{2}", fy):
            raise HTTPException(status_code=422, detail="Financial year like 2025-26.")
        if part not in ("A", "B", "AB"):
            raise HTTPException(status_code=422, detail="Part A, B or AB.")
        data = await read_upload(request)
        if not data.startswith(b"%PDF"):
            raise HTTPException(status_code=415, detail="Form 16 must be a PDF.")
        with closing(db()) as conn:
            emp_row(conn, emp_id)
            name = "%d-%s-%s-%s.pdf" % (emp_id, fy, part, secrets.token_hex(4))
            (root / "form16" / name).write_bytes(data)
            old = conn.execute("SELECT file FROM hr_form16 WHERE employee_id=? AND fy=? AND part=?", (emp_id, fy, part)).fetchone()
            conn.execute("""INSERT INTO hr_form16 (employee_id, fy, part, file, size, by_user, at) VALUES (?,?,?,?,?,?,?)
                            ON CONFLICT(employee_id, fy, part) DO UPDATE SET file=excluded.file, size=excluded.size,
                            by_user=excluded.by_user, at=excluded.at""", (emp_id, fy, part, name, len(data), e["username"], _iso()))
            conn.commit()
        if old:
            (root / "form16" / old[0]).unlink(missing_ok=True)
        notify_to(emp_id, "Form 16 for FY %s is ready" % fy, "Download it from My pay.", "#mypay")
        mail_to(emp_id, "Your Form 16 for FY %s" % fy, "Your Form 16 (Part %s) for FY %s is ready in My pay." % (part, fy))
        audit(e["username"], "hr.form16.upload", "emp %d %s %s" % (emp_id, fy, part))
        return {"ok": True}

    @app.get("/api/hrms/form16")
    def list_form16(request: Request, fy: str = ""):
        me(request, "hr.payroll")
        with closing(db()) as conn:
            q = "SELECT f.id, f.employee_id, f.fy, f.part, f.size, f.at, e.name, e.username FROM hr_form16 f JOIN employees e ON e.id=f.employee_id"
            rows = conn.execute(q + (" WHERE f.fy=?" if fy else "") + " ORDER BY f.fy DESC, e.name", (fy,) if fy else ()).fetchall()
        return {"items": [dict(r) for r in rows]}

    @app.get("/api/hrms/form16/{fid}/file")
    def form16_file(fid: int, request: Request):
        e = me(request)
        with closing(db()) as conn:
            r = conn.execute("SELECT * FROM hr_form16 WHERE id=?", (fid,)).fetchone()
        if not r or not (r["employee_id"] == e["id"] or has(e, "hr.payroll")):
            raise HTTPException(status_code=404, detail="Not found.")
        return FileResponse(root / "form16" / r["file"], media_type="application/pdf", filename="Form16-FY%s-Part%s.pdf" % (r["fy"], r["part"]),
                            headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})

    @app.delete("/api/hrms/form16/{fid}")
    def del_form16(fid: int, request: Request):
        e = me(request, "hr.payroll")
        with closing(db()) as conn:
            r = conn.execute("SELECT * FROM hr_form16 WHERE id=?", (fid,)).fetchone()
            if r:
                conn.execute("DELETE FROM hr_form16 WHERE id=?", (fid,))
                conn.commit()
                (root / "form16" / r["file"]).unlink(missing_ok=True)
        audit(e["username"], "hr.form16.delete", str(fid))
        return {"ok": True}

    async def read_upload(request):
        if int(request.headers.get("content-length") or 0) > DOC_MAX:
            raise HTTPException(status_code=413, detail="File is larger than 5 MB.")
        buf = bytearray()
        async for chunk in request.stream():
            buf += chunk
            if len(buf) > DOC_MAX:
                raise HTTPException(status_code=413, detail="File is larger than 5 MB.")
        if not buf:
            raise HTTPException(status_code=422, detail="The file is empty.")
        return bytes(buf)

    # ================================================================ tasks
    def task_out(conn, r):
        d = dict(r)
        d["hours"] = age_hours(r["created_at"], r["done_at"] or (r["updated_at"] if r["status"] == "cancelled" else None))
        d["flagged"] = d["hours"] > FLAG_HOURS and not r["flag_cleared"]
        for k, col in (("assignee", "assignee_id"), ("creator", "created_by_id")):
            x = conn.execute("SELECT name, username FROM employees WHERE id=?", (r[col],)).fetchone() if r[col] else None
            d[k] = (x["name"] or x["username"]) if x else ""
        return d

    def can_assign(conn, e, assignee):
        if not assignee or assignee == e["id"] or e["role"] == "admin" or has(e, "tasks.manage"):
            return True
        return assignee in subtree(conn, e["id"])

    @app.get("/api/hrms/tasks")
    def tasks(request: Request, scope: str = "mine", status: str = ""):
        e = me(request)
        where, args = [], []
        if scope == "all":
            if not (e["role"] == "admin" or has(e, "tasks.manage")):
                raise HTTPException(status_code=403, detail="You can see only your own and your team's tasks.")
        elif scope == "given":
            where.append("t.created_by_id=? AND (t.assignee_id IS NULL OR t.assignee_id!=?)")
            args += [e["id"], e["id"]]
        elif scope == "team":
            with closing(db()) as conn:
                team = subtree(conn, e["id"])
            where.append("t.assignee_id IN (%s)" % ",".join("?" * len(team)) if team else "0")
            args += team
        else:
            where.append("t.assignee_id=?")
            args.append(e["id"])
        if status in TASK_STATUS:
            where.append("t.status=?")
            args.append(status)
        elif status == "active":
            where.append("t.status IN ('open','in_progress')")
        with closing(db()) as conn:
            rows = conn.execute("SELECT t.* FROM hr_tasks t WHERE %s ORDER BY CASE t.status WHEN 'in_progress' THEN 0 WHEN 'open' THEN 1 ELSE 2 END, "
                                "COALESCE(t.due,'9999'), t.id DESC LIMIT 300" % (" AND ".join(where) or "1=1"), args).fetchall()
            sub = subtree(conn, e["id"])
            team = [dict(x) for x in conn.execute("SELECT id, name, username FROM employees WHERE active=1 AND id IN (%s) ORDER BY name"
                                                  % (",".join("?" * len(sub)) or "NULL"), sub)] if sub else []
            everyone = [dict(x) for x in conn.execute("SELECT id, name, username FROM employees WHERE active=1 ORDER BY name")] \
                if (e["role"] == "admin" or has(e, "tasks.manage")) else []
            return {"items": [task_out(conn, r) for r in rows], "team": team, "everyone": everyone}

    @app.post("/api/hrms/tasks")
    def add_task(b: TaskIn, request: Request):
        e = me(request)
        if b.priority not in PRIORITY:
            raise HTTPException(status_code=422, detail="Unknown priority.")
        with closing(db()) as conn:
            who = b.assignee_id or e["id"]
            emp_row(conn, who)
            if not can_assign(conn, e, who):
                raise HTTPException(status_code=403, detail="You can give tasks only to yourself and people who report to you.")
            cur = conn.execute("INSERT INTO hr_tasks (title, details, assignee_id, created_by_id, due, priority, status, created_at, updated_at) "
                               "VALUES (?,?,?,?,?,?,'open',?,?)", (b.title.strip(), b.details.strip(), who, e["id"],
                                                                     _d(b.due).isoformat() if b.due else None, b.priority, _iso(), _iso()))
            tid = cur.lastrowid
            conn.commit()
        if who != e["id"]:
            notify_to(who, "New task: %s" % b.title.strip(), "From %s%s" % (e["name"] or e["username"], (", due " + b.due) if b.due else ""), "#mytasks")
            mail_to(who, "New task: %s" % b.title.strip(), "%s gave you a task: %s\n\n%s" % (e["name"] or e["username"], b.title.strip(), b.details.strip()))
        audit(e["username"], "task.add", "%d -> %d %s" % (tid, who, b.title[:80]))
        return {"ok": True, "id": tid}

    @app.get("/api/hrms/tasks/{tid}")
    def task(tid: int, request: Request):
        e = me(request)
        with closing(db()) as conn:
            r = conn.execute("SELECT * FROM hr_tasks WHERE id=?", (tid,)).fetchone()
            if not r or not task_visible(conn, e, r):
                raise HTTPException(status_code=404, detail="Not found.")
            if r["assignee_id"] == e["id"] and not r["seen_at"]:
                conn.execute("UPDATE hr_tasks SET seen_at=? WHERE id=?", (_iso(), tid))
                conn.commit()
                r = conn.execute("SELECT * FROM hr_tasks WHERE id=?", (tid,)).fetchone()
            notes = [dict(x) for x in conn.execute("SELECT * FROM hr_task_notes WHERE task_id=? ORDER BY id", (tid,))]
            return {"task": task_out(conn, r), "notes": notes}

    def task_visible(conn, e, r):
        return (r["assignee_id"] == e["id"] or r["created_by_id"] == e["id"] or e["role"] == "admin" or has(e, "tasks.manage")
                or r["assignee_id"] in subtree(conn, e["id"]))

    @app.patch("/api/hrms/tasks/{tid}")
    def edit_task(tid: int, b: TaskPatch, request: Request):
        e = me(request)
        with closing(db()) as conn:
            r = conn.execute("SELECT * FROM hr_tasks WHERE id=?", (tid,)).fetchone()
            if not r or not task_visible(conn, e, r):
                raise HTTPException(status_code=404, detail="Not found.")
            boss = r["created_by_id"] == e["id"] or e["role"] == "admin" or has(e, "tasks.manage") or r["assignee_id"] in subtree(conn, e["id"])
            sets, args = [], []
            if b.status is not None:
                if b.status not in TASK_STATUS:
                    raise HTTPException(status_code=422, detail="Unknown status.")
                if b.status == "cancelled" and not boss:
                    raise HTTPException(status_code=403, detail="Only the person who gave the task can cancel it.")
                sets += ["status=?", "done_at=?"]
                args += [b.status, _iso() if b.status == "done" else None]
            for k in ("title", "details", "priority", "due"):
                v = getattr(b, k)
                if v is not None:
                    if not boss:
                        raise HTTPException(status_code=403, detail="Only the person who gave the task can change it.")
                    if k == "priority" and v not in PRIORITY:
                        raise HTTPException(status_code=422, detail="Unknown priority.")
                    sets.append(k + "=?")
                    args.append(_d(v).isoformat() if k == "due" and v else (v.strip() if isinstance(v, str) else v) or None)
            moved = ""
            if "assignee_id" in b.model_fields_set and b.assignee_id and b.assignee_id != r["assignee_id"]:
                if not boss or not can_assign(conn, e, b.assignee_id):
                    raise HTTPException(status_code=403, detail="You cannot give this task to that person.")
                if not e.get("is_owner") and len(b.reason.strip()) < 5:
                    raise HTTPException(status_code=422, detail="Write the reason for the transfer.")
                old, new = emp_row(conn, r["assignee_id"]) if r["assignee_id"] else None, emp_row(conn, b.assignee_id)
                sets += ["assignee_id=?", "transfers=transfers+1", "seen_at=NULL"]
                args.append(b.assignee_id)
                moved = "Transferred from %s to %s.%s" % (name_of(old), name_of(new), (" Reason: " + b.reason.strip()) if b.reason.strip() else "")
            if sets:
                conn.execute("UPDATE hr_tasks SET %s, updated_at=? WHERE id=?" % ",".join(sets), (*args, _iso(), tid))
            text = (moved + " " + b.comment.strip()).strip()
            if b.status:
                text = ("Status: %s. " % b.status.replace("_", " ") + text).strip()
            if text:
                conn.execute("INSERT INTO hr_task_notes (task_id, by_id, by_name, text, at) VALUES (?,?,?,?,?)",
                             (tid, e["id"], e["name"] or e["username"], text, _iso()))
            conn.commit()
        if moved:
            notify_to(b.assignee_id, "Task given to you: %s" % r["title"], moved[:200], "#mytasks")
            mail_to(b.assignee_id, "Task given to you: %s" % r["title"], moved)
            audit(e["username"], "task.transfer", "%d %s: %s" % (tid, r["title"][:60], moved[:300]))
        other = r["created_by_id"] if e["id"] == r["assignee_id"] else r["assignee_id"]
        if other and other != e["id"] and (b.status or b.comment.strip()):
            notify_to(other, "Task update: %s" % r["title"], text[:200], "#mytasks")
        return {"ok": True}

    @app.post("/api/hrms/tasks/{tid}/unflag")
    def unflag_task(tid: int, request: Request):
        e = me(request)
        if not e.get("is_owner"):
            raise HTTPException(status_code=403, detail="Only the owner can remove a flag.")
        with closing(db()) as conn:
            conn.execute("UPDATE hr_tasks SET flag_cleared=1 WHERE id=?", (tid,))
            conn.commit()
        return {"ok": True}

    @app.delete("/api/hrms/tasks/{tid}")
    def del_task(tid: int, request: Request):
        e = me(request)
        with closing(db()) as conn:
            r = conn.execute("SELECT * FROM hr_tasks WHERE id=?", (tid,)).fetchone()
            if not r:
                raise HTTPException(status_code=404, detail="Not found.")
            if not (r["created_by_id"] == e["id"] or e["role"] == "admin" or has(e, "tasks.manage")):
                raise HTTPException(status_code=403, detail="Only the person who gave the task can delete it.")
            conn.execute("DELETE FROM hr_task_notes WHERE task_id=?", (tid,))
            conn.execute("DELETE FROM hr_tasks WHERE id=?", (tid,))
            conn.commit()
        audit(e["username"], "task.delete", "%d %s" % (tid, r["title"][:80]))
        return {"ok": True}

    # ================================================================ support tickets
    def ticket_visible(e, r):
        return r["assignee_id"] == e["id"] or r["created_by_id"] == e["id"] or e["role"] == "admin" or has(e, "tickets.manage")

    @app.get("/api/hrms/tickets")
    def tickets(request: Request, scope: str = "mine", status: str = "", q: str = ""):
        e = me(request)
        where, args = [], []
        allt = e["role"] == "admin" or has(e, "tickets.manage")
        if scope == "all" and allt:
            pass
        elif scope == "queue" and allt:
            where.append("t.assignee_id IS NULL")
        elif scope == "raised":
            where.append("t.created_by_id=?")
            args.append(e["id"])
        else:
            where.append("t.assignee_id=?")
            args.append(e["id"])
        if status in TICKET_STATUS:
            where.append("t.status=?")
            args.append(status)
        elif status == "active":
            where.append("t.status IN ('open','in_progress','waiting')")
        if q.strip():
            where.append("(t.number LIKE ? OR t.subject LIKE ? OR t.customer LIKE ? OR t.contact LIKE ?)")
            args += ["%" + q.strip()[:60] + "%"] * 4
        with closing(db()) as conn:
            rows = conn.execute("""SELECT t.*, a.name AS assignee, a.username AS assignee_username, c.name AS creator,
                                   (SELECT MIN(n.at) FROM hr_ticket_notes n WHERE n.ticket_id=t.id AND n.by_id!=t.created_by_id) AS first_reply
                                   FROM hr_tickets t LEFT JOIN employees a ON a.id=t.assignee_id LEFT JOIN employees c ON c.id=t.created_by_id
                                   WHERE %s ORDER BY CASE t.status WHEN 'open' THEN 0 WHEN 'in_progress' THEN 1 WHEN 'waiting' THEN 2 ELSE 3 END,
                                   CASE t.priority WHEN 'urgent' THEN 0 WHEN 'high' THEN 1 WHEN 'normal' THEN 2 ELSE 3 END, t.id DESC LIMIT 300"""
                                % (" AND ".join(where) or "1=1"), args).fetchall()
            people = [dict(x) for x in conn.execute("SELECT id, name, username FROM employees WHERE active=1 ORDER BY name")] if allt else []
            counts = {}
            if allt:
                for s, n in conn.execute("SELECT status, COUNT(*) FROM hr_tickets GROUP BY status"):
                    counts[s] = n
                counts["queue"] = conn.execute("SELECT COUNT(*) FROM hr_tickets WHERE assignee_id IS NULL AND status NOT IN ('resolved','closed')").fetchone()[0]
        items = []
        for r in rows:
            d = dict(r)
            d["hours"] = age_hours(r["created_at"], r["resolved_at"] if r["status"] in ("resolved", "closed") else None)
            d["flagged"] = d["hours"] > FLAG_HOURS and not r["flag_cleared"]
            items.append(d)
        if not people:
            with closing(db()) as conn:
                people = [dict(x) for x in conn.execute("SELECT id, name, username FROM employees WHERE active=1 ORDER BY name")]
        return {"items": items, "people": people, "manage": allt, "counts": counts, "owner": bool(e.get("is_owner"))}

    @app.post("/api/hrms/tickets")
    def add_ticket(b: TicketIn, request: Request):
        e = me(request)
        if b.priority not in PRIORITY:
            raise HTTPException(status_code=422, detail="Unknown priority.")
        allt = e["role"] == "admin" or has(e, "tickets.manage")
        assignee = b.assignee_id if allt else None
        with closing(db()) as conn:
            if assignee:
                emp_row(conn, assignee)
            y = today_ist().year
            n = conn.execute("SELECT COUNT(*) FROM hr_tickets WHERE number LIKE ?", ("TKT-%d-%%" % y,)).fetchone()[0] + 1
            number = "TKT-%d-%04d" % (y, n)
            cur = conn.execute("""INSERT INTO hr_tickets (number, subject, details, customer, contact, category, priority, status, assignee_id,
                                  created_by_id, created_at, updated_at) VALUES (?,?,?,?,?,?,?,'open',?,?,?,?)""",
                               (number, b.subject.strip(), b.details.strip(), b.customer.strip(), b.contact.strip(), b.category.strip(),
                                b.priority, assignee, e["id"], _iso(), _iso()))
            tid = cur.lastrowid
            conn.commit()
        if assignee and assignee != e["id"]:
            notify_to(assignee, "Ticket %s assigned to you" % number, b.subject.strip(), "#tickets")
            mail_to(assignee, "Ticket %s assigned to you" % number, "%s\n\n%s\nCustomer: %s %s" % (b.subject, b.details, b.customer, b.contact))
        audit(e["username"], "ticket.add", "%s %s" % (number, b.subject[:80]))
        return {"ok": True, "id": tid, "number": number}

    @app.get("/api/hrms/tickets/{tid}")
    def ticket(tid: int, request: Request):
        e = me(request)
        with closing(db()) as conn:
            r = conn.execute("""SELECT t.*, a.name AS assignee, c.name AS creator FROM hr_tickets t LEFT JOIN employees a ON a.id=t.assignee_id
                                LEFT JOIN employees c ON c.id=t.created_by_id WHERE t.id=?""", (tid,)).fetchone()
            if not r or not ticket_visible(e, r):
                raise HTTPException(status_code=404, detail="Not found.")
            if r["assignee_id"] == e["id"] and not r["seen_at"]:
                conn.execute("UPDATE hr_tickets SET seen_at=? WHERE id=?", (_iso(), tid))
                conn.commit()
                r = conn.execute("""SELECT t.*, a.name AS assignee, c.name AS creator FROM hr_tickets t LEFT JOIN employees a ON a.id=t.assignee_id
                                    LEFT JOIN employees c ON c.id=t.created_by_id WHERE t.id=?""", (tid,)).fetchone()
            notes = [dict(x) for x in conn.execute("SELECT * FROM hr_ticket_notes WHERE ticket_id=? ORDER BY id", (tid,))]
        d = dict(r)
        d["hours"] = age_hours(r["created_at"], r["resolved_at"] if r["status"] in ("resolved", "closed") else None)
        d["flagged"] = d["hours"] > FLAG_HOURS and not r["flag_cleared"]
        return {"ticket": d, "notes": notes, "can_edit": e["role"] == "admin" or has(e, "tickets.manage") or r["created_by_id"] == e["id"],
                "can_transfer": e["role"] == "admin" or has(e, "tickets.manage") or r["assignee_id"] == e["id"], "owner": bool(e.get("is_owner"))}

    @app.patch("/api/hrms/tickets/{tid}")
    def edit_ticket(tid: int, b: TicketPatch, request: Request):
        e = me(request)
        allt = e["role"] == "admin" or has(e, "tickets.manage")
        with closing(db()) as conn:
            r = conn.execute("SELECT * FROM hr_tickets WHERE id=?", (tid,)).fetchone()
            if not r or not ticket_visible(e, r):
                raise HTTPException(status_code=404, detail="Not found.")
            if r["status"] == "closed" and not allt:
                raise HTTPException(status_code=409, detail="This ticket is closed.")
            sets, args, log = [], [], []
            if b.status is not None:
                if b.status not in TICKET_STATUS:
                    raise HTTPException(status_code=422, detail="Unknown status.")
                if b.status == "resolved" and not b.comment.strip():
                    raise HTTPException(status_code=422, detail="Write how it was resolved.")
                sets += ["status=?", "resolved_at=?"]
                args += [b.status, _iso() if b.status in ("resolved", "closed") else None]
                log.append("Status: %s." % b.status.replace("_", " "))
            if "assignee_id" in b.model_fields_set and (b.assignee_id or None) != r["assignee_id"]:
                if not (allt or r["assignee_id"] == e["id"]):
                    raise HTTPException(status_code=403, detail="Only support managers or the person working on it can transfer a ticket.")
                if r["assignee_id"] and not e.get("is_owner") and len(b.reason.strip()) < 5:
                    raise HTTPException(status_code=422, detail="Write the reason for the transfer.")
                a = emp_row(conn, b.assignee_id) if b.assignee_id else None
                old = emp_row(conn, r["assignee_id"]) if r["assignee_id"] else None
                if old:
                    log.append("Transferred from %s to %s.%s" % (name_of(old), name_of(a) or "nobody",
                                                                 (" Reason: " + b.reason.strip()) if b.reason.strip() else ""))
                    sets.append("transfers=transfers+1")
                else:
                    log.append("Assigned to %s." % name_of(a))
                sets += ["assignee_id=?", "seen_at=NULL"]
                args.append(b.assignee_id or None)
            edits = [k for k in ("subject", "details", "customer", "contact", "category") if getattr(b, k) is not None]
            if edits:
                if not (allt or r["created_by_id"] == e["id"]):
                    raise HTTPException(status_code=403, detail="Only support managers or the person who raised it can edit it.")
                for k in edits:
                    v = getattr(b, k).strip()
                    if k == "subject" and len(v) < 3:
                        raise HTTPException(status_code=422, detail="Subject is too short.")
                    sets.append(k + "=?")
                    args.append(v)
                log.append("Edited: %s." % ", ".join(edits))
            if b.priority is not None:
                if b.priority not in PRIORITY:
                    raise HTTPException(status_code=422, detail="Unknown priority.")
                sets.append("priority=?")
                args.append(b.priority)
                log.append("Priority: %s." % b.priority)
            if sets:
                conn.execute("UPDATE hr_tickets SET %s, updated_at=? WHERE id=?" % ",".join(sets), (*args, _iso(), tid))
            text = (" ".join(log) + " " + b.comment.strip()).strip()
            if text:
                conn.execute("INSERT INTO hr_ticket_notes (ticket_id, by_id, by_name, text, internal, at) VALUES (?,?,?,?,?,?)",
                             (tid, e["id"], e["name"] or e["username"], text, int(b.internal), _iso()))
            conn.commit()
        if "assignee_id" in b.model_fields_set and b.assignee_id and b.assignee_id != e["id"] and b.assignee_id != r["assignee_id"]:
            notify_to(b.assignee_id, "Ticket %s assigned to you" % r["number"], r["subject"], "#tickets")
            mail_to(b.assignee_id, "Ticket %s assigned to you" % r["number"], "%s\n\n%s" % (r["subject"], text))
        elif r["created_by_id"] and r["created_by_id"] != e["id"] and b.status:
            notify_to(r["created_by_id"], "Ticket %s: %s" % (r["number"], b.status.replace("_", " ")), r["subject"], "#tickets")
        audit(e["username"], "ticket.close" if b.status in ("resolved", "closed") else
              ("ticket.transfer" if "Transferred" in text else "ticket.update"), "%s %s" % (r["number"], text[:200]))
        return {"ok": True}

    @app.post("/api/hrms/tickets/{tid}/unflag")
    def unflag_ticket(tid: int, request: Request):
        e = me(request)
        if not e.get("is_owner"):
            raise HTTPException(status_code=403, detail="Only the owner can remove a flag.")
        with closing(db()) as conn:
            conn.execute("UPDATE hr_tickets SET flag_cleared=1 WHERE id=?", (tid,))
            conn.commit()
        return {"ok": True}

    @app.delete("/api/hrms/tickets/{tid}")
    def del_ticket(tid: int, request: Request):
        e = me(request, "tickets.manage")
        with closing(db()) as conn:
            r = conn.execute("SELECT number FROM hr_tickets WHERE id=?", (tid,)).fetchone()
            conn.execute("DELETE FROM hr_ticket_notes WHERE ticket_id=?", (tid,))
            conn.execute("DELETE FROM hr_tickets WHERE id=?", (tid,))
            conn.commit()
        audit(e["username"], "ticket.delete", r[0] if r else str(tid))
        return {"ok": True}

    # ================================================================ photo (ID card)
    def subtree(conn, boss_id):
        """Everyone below a manager: direct reports, their reports, and so on."""
        out, todo = [], [boss_id]
        while todo:
            cur = todo.pop()
            for r in conn.execute("SELECT id FROM employees WHERE reports_to=? AND active=1", (cur,)):
                if r[0] not in out and r[0] != boss_id:
                    out.append(r[0])
                    todo.append(r[0])
        return out

    def can_manage_photo(e, emp_id):
        return emp_id == e["id"] or has(e, "hr.employees") or has(e, "users.manage") or e["role"] == "admin"

    @app.put("/api/hrms/photo/{emp_id}")
    async def upload_photo(emp_id: int, request: Request):
        e = me(request)
        if not can_manage_photo(e, emp_id):
            raise HTTPException(status_code=403, detail="Not allowed.")
        data = await read_upload(request)
        if not (data[:3] == b"\xff\xd8\xff" or data[:8] == b"\x89PNG\r\n\x1a\n" or (data[:4] == b"RIFF" and data[8:12] == b"WEBP")):
            raise HTTPException(status_code=415, detail="Photo must be JPG, PNG or WebP.")

        def clean():
            # re-draw the picture into a new 800x800 JPEG (sharp enough for a printed ID card): drops EXIF/location and anything hidden in the file
            from PIL import Image, ImageOps
            Image.MAX_IMAGE_PIXELS = 40_000_000
            im = Image.open(io.BytesIO(data))
            im = ImageOps.exif_transpose(im).convert("RGB")
            im = ImageOps.fit(im, (800, 800), method=Image.LANCZOS, centering=(0.5, 0.4))
            out = io.BytesIO()
            im.save(out, "JPEG", quality=86)
            return out.getvalue()
        try:
            jpg = await run_in_threadpool(clean)
        except Exception:
            raise HTTPException(status_code=415, detail="This picture could not be read. Try another photo.")
        with closing(db()) as conn:
            emp_row(conn, emp_id)
            (root / "photos" / ("%d.jpg" % emp_id)).write_bytes(jpg)
            (root / "photos" / ("%d_cut.png" % emp_id)).unlink(missing_ok=True)
            conn.execute("INSERT OR IGNORE INTO hr_profiles (employee_id) VALUES (?)", (emp_id,))
            conn.execute("UPDATE hr_profiles SET photo=?, updated_by=?, updated_at=? WHERE employee_id=?",
                         (_iso(), e["username"], _iso(), emp_id))
            conn.commit()
        audit(e["username"], "hr.photo", "emp %d" % emp_id)
        await run_in_threadpool(photo_cut, emp_id, jpg)   # make the ID-card cut-out now, so the card opens fast
        return {"ok": True}

    @app.delete("/api/hrms/photo/{emp_id}")
    def delete_photo(emp_id: int, request: Request):
        e = me(request)
        if not can_manage_photo(e, emp_id):
            raise HTTPException(status_code=403, detail="Not allowed.")
        (root / "photos" / ("%d.jpg" % emp_id)).unlink(missing_ok=True)
        (root / "photos" / ("%d_cut.png" % emp_id)).unlink(missing_ok=True)
        with closing(db()) as conn:
            conn.execute("UPDATE hr_profiles SET photo=NULL WHERE employee_id=?", (emp_id,))
            conn.commit()
        return {"ok": True}

    @app.get("/api/hrms/photo/{emp_id}")
    def photo(emp_id: int, request: Request):
        me(request)
        f = root / "photos" / ("%d.jpg" % emp_id)
        if not f.is_file():
            raise HTTPException(status_code=404, detail="No photo.")
        return FileResponse(f, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=300", "X-Content-Type-Options": "nosniff"})

    def id_info(emp_id):
        with closing(db()) as conn:
            emp = emp_row(conn, emp_id)
            p = conn.execute("SELECT emp_code, phone, email FROM hr_profiles WHERE employee_id=?", (emp_id,)).fetchone()
        p = dict(p) if p else {}
        info = {"name": name_of(emp), "designation": emp.get("designation") or "", "emp_code": p.get("emp_code") or "",
                "phone": p.get("phone") or ""}
        qr = "\n".join(x for x in ("AGILE TECH EXPERTS", info["name"], info["designation"],
                                     ("Employee ID: " + info["emp_code"]) if info["emp_code"] else "", info["phone"],
                                     p.get("email") or "", "agiletechexpert.com") if x)
        return info, qr

    @app.get("/api/hrms/idqr/{emp_id}")
    def id_qr(emp_id: int, request: Request):
        """QR code for the ID card as an SVG (shows the person's ID details when scanned)."""
        me(request)
        info, text = id_info(emp_id)
        from reportlab.graphics import renderSVG
        from reportlab.graphics.barcode.qr import QrCodeWidget
        from reportlab.graphics.shapes import Drawing
        w = QrCodeWidget(text)
        w.barLevel = "M"
        w.barBorder = 1
        x1, y1, x2, y2 = w.getBounds()
        size = 200
        d = Drawing(size, size, transform=[size / (x2 - x1), 0, 0, size / (y2 - y1), 0, 0])
        d.add(w)
        svg = renderSVG.drawToString(d)
        return Response(svg, media_type="image/svg+xml", headers={"Cache-Control": "private, max-age=300", "X-Content-Type-Options": "nosniff"})

    def card_files(emp_id):
        import idcard
        info, qr = id_info(emp_id)
        f = root / "photos" / ("%d.jpg" % emp_id)
        photo_bytes = f.read_bytes() if f.is_file() else None
        return info, idcard.front(info, photo_bytes, qr, photo_cut(emp_id, photo_bytes)), idcard.back()

    def photo_cut(emp_id, photo_bytes):
        """The photo with its background removed, made once and kept next to the photo."""
        if not photo_bytes:
            return None
        c = root / "photos" / ("%d_cut.png" % emp_id)
        if c.is_file() and c.stat().st_mtime >= (root / "photos" / ("%d.jpg" % emp_id)).stat().st_mtime:
            return c.read_bytes()
        import idcard
        png = idcard.cutout(photo_bytes)
        if png:
            c.write_bytes(png)
        return png

    @app.get("/api/hrms/idcard/{emp_id}/{part}")
    async def id_card(emp_id: int, part: str, request: Request):
        """The ID card drawn on the server in the company design: front.png, back.png or card.pdf (both sides, print size)."""
        e = me(request)
        if not can_manage_photo(e, emp_id):
            raise HTTPException(status_code=403, detail="Not allowed.")
        if part not in ("front.png", "back.png", "card.pdf"):
            raise HTTPException(status_code=404, detail="Not found.")
        info, front_png, back_png = await run_in_threadpool(card_files, emp_id)
        h = {"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"}
        slug = re.sub(r"[^A-Za-z0-9-]+", "-", (info["emp_code"] or info["name"] or "employee")).strip("-") or "employee"
        if request.query_params.get("download"):
            h["Content-Disposition"] = 'attachment; filename="ID-card-%s-%s"' % (slug, {"front.png": "front.png", "back.png": "back.png", "card.pdf": "front-back.pdf"}[part])
        if part == "front.png":
            return Response(front_png, media_type="image/png", headers=h)
        if part == "back.png":
            return Response(back_png, media_type="image/png", headers=h)
        import idcard
        pdf_bytes = await run_in_threadpool(idcard.pdf, front_png, back_png)
        return Response(pdf_bytes, media_type="application/pdf", headers=h)

    # ================================================================ my team (manager view)
    TEAM_FIELDS = ("emp_code", "email", "phone", "department", "doj", "photo")

    def member_card(conn, emp_id, S, full_h, half_h, hol, today):
        x = conn.execute("""SELECT e.id, e.username, e.name, e.designation, e.reports_to, m.name AS manager
                            FROM employees e LEFT JOIN employees m ON m.id=e.reports_to WHERE e.id=?""", (emp_id,)).fetchone()
        p = conn.execute("SELECT %s FROM hr_profiles WHERE employee_id=?" % ",".join(TEAM_FIELDS), (emp_id,)).fetchone()
        a = conn.execute("SELECT * FROM hr_attendance WHERE employee_id=? AND day=?", (emp_id, today.isoformat())).fetchone()
        lv = conn.execute("""SELECT t.code, l.half_day FROM hr_leaves l JOIN hr_leave_types t ON t.id=l.type_id
                             WHERE l.employee_id=? AND l.status='approved' AND l.start<=? AND l.end>=?""",
                          (emp_id, today.isoformat(), today.isoformat())).fetchone()
        st = "off" if is_off(today, S, hol) else ("leave" if lv and not lv["half_day"] else day_status(a, full_h, half_h))
        if st == "absent" and not a and datetime.now(IST).strftime("%H:%M") < (S.get("shift_start") or "09:30"):
            st = "not_yet"
        tasks = conn.execute("SELECT status, due FROM hr_tasks WHERE assignee_id=? AND status IN ('open','in_progress')", (emp_id,)).fetchall()
        return {"employee": dict(x), "profile": dict(p) if p else {}, "today": dict(a) if a else None, "status": st,
                "leave_today": lv["code"] if lv else None,
                "open_tasks": len(tasks), "late_tasks": sum(1 for t in tasks if t["due"] and t["due"] < today.isoformat()),
                "pending_leave": conn.execute("SELECT COUNT(*) FROM hr_leaves WHERE employee_id=? AND status='pending'", (emp_id,)).fetchone()[0],
                "team_size": conn.execute("SELECT COUNT(*) FROM employees WHERE reports_to=? AND active=1", (emp_id,)).fetchone()[0]}

    def team_access(conn, e, emp_id):
        if e["role"] == "admin" or has(e, "hr.employees") or has(e, "approvals.all"):
            return True
        return emp_id in subtree(conn, e["id"])

    @app.get("/api/hrms/team")
    def my_team(request: Request):
        e = me(request)
        with closing(db()) as conn:
            S = settings(conn)
            full_h, half_h = fnum(S, "full_day_hours", 8), fnum(S, "half_day_hours", 4.5)
            hol, today = holiday_set(conn), today_ist()
            direct = [r[0] for r in conn.execute("SELECT id FROM employees WHERE reports_to=? AND active=1 ORDER BY name", (e["id"],))]
            below = [x for x in subtree(conn, e["id"]) if x not in direct]
            mgr = conn.execute("SELECT reports_to FROM employees WHERE id=?", (e["id"],)).fetchone()[0]
            return {"direct": [member_card(conn, i, S, full_h, half_h, hol, today) for i in direct],
                    "below": [member_card(conn, i, S, full_h, half_h, hol, today) for i in below],
                    "manager": member_card(conn, mgr, S, full_h, half_h, hol, today) if mgr else None}

    @app.get("/api/hrms/team/{emp_id}")
    def team_member(emp_id: int, request: Request, month: str = ""):
        e = me(request)
        month = month if re.fullmatch(r"\d{4}-\d{2}", month or "") else today_ist().strftime("%Y-%m")
        with closing(db()) as conn:
            if not team_access(conn, e, emp_id):
                raise HTTPException(status_code=403, detail="This person is not in your team.")
            S = settings(conn)
            card = member_card(conn, emp_id, S, fnum(S, "full_day_hours", 8), fnum(S, "half_day_hours", 4.5), holiday_set(conn), today_ist())
            tasks = [task_out(conn, r) for r in conn.execute(
                "SELECT * FROM hr_tasks WHERE assignee_id=? ORDER BY CASE status WHEN 'in_progress' THEN 0 WHEN 'open' THEN 1 ELSE 2 END, "
                "COALESCE(due,'9999'), id DESC LIMIT 100", (emp_id,))]
            leaves = [dict(r) for r in conn.execute("""SELECT l.*, t.code, t.name AS type_name FROM hr_leaves l JOIN hr_leave_types t ON t.id=l.type_id
                                                       WHERE l.employee_id=? ORDER BY l.start DESC LIMIT 30""", (emp_id,))]
            p = conn.execute("SELECT address, emergency, dob FROM hr_profiles WHERE employee_id=?", (emp_id,)).fetchone()
            return {"card": card, "contact": dict(p) if p else {}, "month": month, "attendance": att_rows(conn, emp_id, month),
                    "summary": month_attendance(conn, emp_id, month), "tasks": tasks, "leaves": leaves,
                    "balances": balances(conn, emp_id, today_ist().year),
                    "team": [member_card(conn, i, S, fnum(S, "full_day_hours", 8), fnum(S, "half_day_hours", 4.5), holiday_set(conn), today_ist())
                             for i in [r[0] for r in conn.execute("SELECT id FROM employees WHERE reports_to=? AND active=1 ORDER BY name", (emp_id,))]],
                    "can_give_task": can_assign(conn, e, emp_id)}

    # ================================================================ employees: profile, onboarding, documents
    @app.get("/api/hrms/employees")
    def employees(request: Request):
        e = me(request, "hr.employees")
        with closing(db()) as conn:
            out = []
            for x in conn.execute("""SELECT e.id, e.username, e.name, e.designation, e.active, e.reports_to, m.name AS manager
                                     FROM employees e LEFT JOIN employees m ON m.id=e.reports_to ORDER BY e.active DESC, e.name"""):
                p = conn.execute("SELECT emp_code, email, phone, department, doj, exit_date, onboarding, photo FROM hr_profiles WHERE employee_id=?", (x["id"],)).fetchone()
                ob = json.loads(p["onboarding"] or "{}") if p else {}
                docs_n = conn.execute("SELECT COUNT(*) FROM hr_docs WHERE employee_id=?", (x["id"],)).fetchone()[0]
                out.append({**dict(x), "profile": {k: p[k] for k in p.keys() if k != "onboarding"} if p else {},
                            "onboarding_done": sum(1 for s in ONBOARD_STEPS if ob.get(s)), "docs": docs_n})
            S = settings(conn)
        return {"items": out, "steps": ONBOARD_STEPS, "doc_types": DOC_TYPES,
                "code_format": S.get("emp_code_format"), "code_next": S.get("emp_code_next")}

    @app.get("/api/hrms/profile")
    def profile(request: Request, employee_id: int = 0):
        e = me(request)
        emp_id = employee_id or e["id"]
        if emp_id != e["id"] and not has(e, "hr.employees"):
            raise HTTPException(status_code=403, detail="Not allowed.")
        with closing(db()) as conn:
            emp = emp_row(conn, emp_id)
            p = conn.execute("SELECT * FROM hr_profiles WHERE employee_id=?", (emp_id,)).fetchone()
            docs = [dict(r) for r in conn.execute("SELECT id, doc_type, name, size, by_user, at FROM hr_docs WHERE employee_id=? ORDER BY id DESC", (emp_id,))]
            mgr = emp_row(conn, emp["reports_to"]) if emp["reports_to"] else None
            team = [dict(r) for r in conn.execute("""SELECT e.id, e.name, e.username, e.designation, p.photo FROM employees e
                        LEFT JOIN hr_profiles p ON p.employee_id=e.id WHERE e.reports_to=? AND e.active=1 ORDER BY e.name""", (emp_id,))]
            if mgr:
                mp = conn.execute("SELECT photo FROM hr_profiles WHERE employee_id=?", (mgr["id"],)).fetchone()
                mgr["photo"] = mp[0] if mp else None
            try:
                cs = {r[0]: r[1] for r in conn.execute("SELECT key, value FROM bill_settings WHERE key IN ('company_name','address','phone','email')")}
            except Exception:
                cs = {}
            company = (cs.get("company_name"),)
        prof = dict(p) if p else {}
        prof["onboarding"] = json.loads(prof.get("onboarding") or "{}")
        return {"employee": emp, "manager": mgr, "team": team, "company": company[0] or "Agile Tech Experts",
                "company_info": {"address": cs.get("address") or "", "phone": cs.get("phone") or "", "email": cs.get("email") or "",
                                 "web": "agiletechexpert.com"}, "blood_groups": BLOOD,
                "profile": prof, "docs": docs, "steps": ONBOARD_STEPS, "doc_types": DOC_TYPES,
                "can_edit_all": has(e, "hr.employees"), "self_fields": SELF_PROFILE_FIELDS}

    @app.put("/api/hrms/profile/{emp_id}")
    def save_profile(emp_id: int, b: ProfileIn, request: Request):
        e = me(request)
        full = has(e, "hr.employees")
        if emp_id != e["id"] and not full:
            raise HTTPException(status_code=403, detail="Not allowed.")
        data = {k: getattr(b, k) for k in b.model_fields_set}
        if not full:
            bad = [k for k in data if k not in SELF_PROFILE_FIELDS]
            if bad:
                raise HTTPException(status_code=403, detail="Only HR can change: " + ", ".join(bad))
        for k in ("doj", "dob", "exit_date"):
            if data.get(k):
                data[k] = _d(data[k]).isoformat()
        if data.get("blood_group") and data["blood_group"].strip().upper() not in BLOOD:
            raise HTTPException(status_code=422, detail="Blood group must be one of " + ", ".join(BLOOD) + ".")
        desig = data.pop("designation", None)
        if desig is not None and not full:
            raise HTTPException(status_code=403, detail="Only HR can change the designation.")
        if data.get("email") and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[A-Za-z]{2,}", data["email"].strip()):
            raise HTTPException(status_code=422, detail="Enter a valid email.")
        if data.get("pan") and not re.fullmatch(r"[A-Z]{5}\d{4}[A-Z]", data["pan"].strip().upper()):
            raise HTTPException(status_code=422, detail="PAN looks wrong (like ABCDE1234F).")
        if data.get("bank_ifsc") and not re.fullmatch(r"[A-Z]{4}0[A-Z0-9]{6}", data["bank_ifsc"].strip().upper()):
            raise HTTPException(status_code=422, detail="IFSC looks wrong (like KKBK0005032).")
        with closing(db()) as conn:
            emp_row(conn, emp_id)
            conn.execute("INSERT OR IGNORE INTO hr_profiles (employee_id) VALUES (?)", (emp_id,))
            if desig is not None:
                conn.execute("UPDATE employees SET designation=? WHERE id=?", (desig.strip() or None, emp_id))
            sets, args = [], []
            for k, v in data.items():
                if k == "onboarding":
                    v = json.dumps({s: bool((v or {}).get(s)) for s in ONBOARD_STEPS})
                elif isinstance(v, str):
                    v = v.strip()
                    if k in ("pan", "bank_ifsc", "emp_code", "blood_group"):
                        v = v.upper()
                    v = v or None
                sets.append(k + "=?")
                args.append(v)
            if not sets and desig is not None:
                conn.commit()
            if sets:
                try:
                    conn.execute("UPDATE hr_profiles SET %s, updated_by=?, updated_at=? WHERE employee_id=?" % ",".join(sets),
                                 (*args, e["username"], _iso(), emp_id))
                except Exception:
                    raise HTTPException(status_code=409, detail="That employee code is already used.")
                conn.commit()
        audit(e["username"], "hr.profile.save", "emp %d: %s" % (emp_id, ", ".join(sorted(k for k in data if k not in ("bank_account", "pan")))))
        return {"ok": True}

    @app.put("/api/hrms/docs/{emp_id}")
    async def upload_doc(emp_id: int, request: Request, doc_type: str = "Other", name: str = ""):
        e = me(request)
        if emp_id != e["id"] and not has(e, "hr.employees"):
            raise HTTPException(status_code=403, detail="Not allowed.")
        if doc_type not in DOC_TYPES:
            raise HTTPException(status_code=422, detail="Unknown document type.")
        data = await read_upload(request)
        head = data[:16]
        if head.startswith(b"%PDF"):
            ext = ".pdf"
            import hiring_safety as SAFE
            tmp = root / "docs" / ("chk-" + secrets.token_hex(6) + ".pdf")
            tmp.write_bytes(data)
            try:
                problem = await run_in_threadpool(SAFE.check_pdf, tmp)
            finally:
                tmp.unlink(missing_ok=True)
            if problem:
                raise HTTPException(status_code=415, detail=problem.replace("CV", "document"))
        elif head.startswith(b"\xff\xd8\xff"):
            ext = ".jpg"
        elif head.startswith(b"\x89PNG\r\n\x1a\n"):
            ext = ".png"
        else:
            raise HTTPException(status_code=415, detail="Upload a PDF, JPG or PNG.")
        fname = "%d-%s%s" % (emp_id, secrets.token_hex(8), ext)
        (root / "docs" / fname).write_bytes(data)
        label = (re.sub(r"[^\w .()-]+", "", name)[:80] or doc_type).strip()
        with closing(db()) as conn:
            emp_row(conn, emp_id)
            conn.execute("INSERT INTO hr_docs (employee_id, doc_type, name, file, size, by_user, at) VALUES (?,?,?,?,?,?,?)",
                         (emp_id, doc_type, label, fname, len(data), e["username"], _iso()))
            conn.commit()
        audit(e["username"], "hr.doc.upload", "emp %d %s" % (emp_id, doc_type))
        return {"ok": True}

    @app.get("/api/hrms/docs/file/{did}")
    def doc_file(did: int, request: Request):
        e = me(request)
        with closing(db()) as conn:
            r = conn.execute("SELECT * FROM hr_docs WHERE id=?", (did,)).fetchone()
        if not r or not (r["employee_id"] == e["id"] or has(e, "hr.employees")):
            raise HTTPException(status_code=404, detail="Not found.")
        ext = Path(r["file"]).suffix
        mime = {".pdf": "application/pdf", ".jpg": "image/jpeg", ".png": "image/png"}.get(ext, "application/octet-stream")
        return FileResponse(root / "docs" / r["file"], media_type=mime, filename=re.sub(r"[^\w.-]+", "-", r["name"]) + ext,
                            headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff",
                                     "Content-Security-Policy": "sandbox; default-src 'none'; img-src 'self'"})

    @app.delete("/api/hrms/docs/{did}")
    def del_doc(did: int, request: Request):
        e = me(request, "hr.employees")
        with closing(db()) as conn:
            r = conn.execute("SELECT * FROM hr_docs WHERE id=?", (did,)).fetchone()
            if r:
                conn.execute("DELETE FROM hr_docs WHERE id=?", (did,))
                conn.commit()
                (root / "docs" / r["file"]).unlink(missing_ok=True)
        audit(e["username"], "hr.doc.delete", str(did))
        return {"ok": True}

    # ================================================================ policies
    @app.get("/api/hrms/policies")
    def policies(request: Request):
        e = me(request)
        manage = has(e, "hr.policies")
        with closing(db()) as conn:
            rows = conn.execute("SELECT * FROM hr_policies %s ORDER BY category, title" % ("" if manage else "WHERE published=1")).fetchall()
            n_emp = conn.execute("SELECT COUNT(*) FROM employees WHERE active=1").fetchone()[0]
            out = []
            for r in rows:
                d = dict(r)
                d["acked"] = bool(conn.execute("SELECT 1 FROM hr_policy_acks WHERE policy_id=? AND employee_id=? AND version=?",
                                               (r["id"], e["id"], r["version"])).fetchone())
                if manage:
                    d["acks"] = conn.execute("SELECT COUNT(*) FROM hr_policy_acks a JOIN employees m ON m.id=a.employee_id "
                                             "WHERE a.policy_id=? AND a.version=? AND m.active=1", (r["id"], r["version"])).fetchone()[0]
                    d["staff"] = n_emp
                out.append(d)
        return {"items": out, "manage": manage, "pending": sum(1 for x in out if x["published"] and x["ack_required"] and not x["acked"])}

    @app.post("/api/hrms/policies")
    def add_policy(b: PolicyIn, request: Request):
        e = me(request, "hr.policies")
        with closing(db()) as conn:
            cur = conn.execute("INSERT INTO hr_policies (title, category, body, ack_required, published, updated_by, updated_at) VALUES (?,?,?,?,?,?,?)",
                               (b.title.strip(), b.category.strip(), b.body.strip(), int(b.ack_required), int(b.published), e["username"], _iso()))
            pid = cur.lastrowid
            conn.commit()
        if b.published:
            with closing(db()) as conn:
                conn.execute("INSERT INTO staff_notifications (at,kind,title,body,link,perm) VALUES (?,?,?,?,?,?)",
                             (_iso(), "policy", "New policy: %s" % b.title.strip(), "Please read%s." % (" and accept" if b.ack_required else ""), "#policies", ""))
                conn.commit()
        audit(e["username"], "hr.policy.add", b.title[:100])
        return {"ok": True, "id": pid}

    @app.patch("/api/hrms/policies/{pid}")
    def edit_policy(pid: int, b: PolicyIn, request: Request):
        e = me(request, "hr.policies")
        with closing(db()) as conn:
            r = conn.execute("SELECT * FROM hr_policies WHERE id=?", (pid,)).fetchone()
            if not r:
                raise HTTPException(status_code=404, detail="Not found.")
            changed = (r["body"] or "") != b.body.strip() or r["title"] != b.title.strip()
            conn.execute("UPDATE hr_policies SET title=?, category=?, body=?, ack_required=?, published=?, version=version+?, updated_by=?, updated_at=? WHERE id=?",
                         (b.title.strip(), b.category.strip(), b.body.strip(), int(b.ack_required), int(b.published), 1 if changed else 0,
                          e["username"], _iso(), pid))
            if changed and b.published:
                conn.execute("INSERT INTO staff_notifications (at,kind,title,body,link,perm) VALUES (?,?,?,?,?,?)",
                             (_iso(), "policy", "Policy updated: %s" % b.title.strip(), "Please read the new version.", "#policies", ""))
            conn.commit()
        audit(e["username"], "hr.policy.edit", "%d %s%s" % (pid, b.title[:80], " (new version)" if changed else ""))
        return {"ok": True}

    @app.delete("/api/hrms/policies/{pid}")
    def del_policy(pid: int, request: Request):
        e = me(request, "hr.policies")
        with closing(db()) as conn:
            r = conn.execute("SELECT * FROM hr_policies WHERE id=?", (pid,)).fetchone()
            conn.execute("DELETE FROM hr_policy_acks WHERE policy_id=?", (pid,))
            conn.execute("DELETE FROM hr_policies WHERE id=?", (pid,))
            conn.commit()
        if r and r["file"]:
            (root / "policies" / r["file"]).unlink(missing_ok=True)
        audit(e["username"], "hr.policy.delete", r["title"] if r else str(pid))
        return {"ok": True}

    @app.put("/api/hrms/policies/{pid}/file")
    async def policy_file_up(pid: int, request: Request):
        e = me(request, "hr.policies")
        data = await read_upload(request)
        if not data.startswith(b"%PDF"):
            raise HTTPException(status_code=415, detail="Attach a PDF.")
        name = "policy-%d-%s.pdf" % (pid, secrets.token_hex(4))
        with closing(db()) as conn:
            r = conn.execute("SELECT file FROM hr_policies WHERE id=?", (pid,)).fetchone()
            if not r:
                raise HTTPException(status_code=404, detail="Not found.")
            (root / "policies" / name).write_bytes(data)
            conn.execute("UPDATE hr_policies SET file=?, version=version+1, updated_by=?, updated_at=? WHERE id=?", (name, e["username"], _iso(), pid))
            conn.commit()
        if r["file"]:
            (root / "policies" / r["file"]).unlink(missing_ok=True)
        audit(e["username"], "hr.policy.file", str(pid))
        return {"ok": True}

    @app.get("/api/hrms/policies/{pid}/file")
    def policy_file(pid: int, request: Request):
        e = me(request)
        with closing(db()) as conn:
            r = conn.execute("SELECT * FROM hr_policies WHERE id=?", (pid,)).fetchone()
        if not r or not r["file"] or not (r["published"] or has(e, "hr.policies")):
            raise HTTPException(status_code=404, detail="Not found.")
        return FileResponse(root / "policies" / r["file"], media_type="application/pdf",
                            filename=re.sub(r"[^\w.-]+", "-", r["title"]) + ".pdf", headers={"Cache-Control": "private, no-store"})

    @app.post("/api/hrms/policies/{pid}/ack")
    def ack_policy(pid: int, request: Request):
        e = me(request)
        with closing(db()) as conn:
            r = conn.execute("SELECT * FROM hr_policies WHERE id=? AND published=1", (pid,)).fetchone()
            if not r:
                raise HTTPException(status_code=404, detail="Not found.")
            conn.execute("INSERT OR IGNORE INTO hr_policy_acks (policy_id, employee_id, version, at) VALUES (?,?,?,?)",
                         (pid, e["id"], r["version"], _iso()))
            conn.commit()
        return {"ok": True}

    @app.get("/api/hrms/policies/{pid}/acks")
    def policy_acks(pid: int, request: Request):
        me(request, "hr.policies")
        with closing(db()) as conn:
            r = conn.execute("SELECT version FROM hr_policies WHERE id=?", (pid,)).fetchone()
            if not r:
                raise HTTPException(status_code=404, detail="Not found.")
            rows = conn.execute("""SELECT e.id, e.name, e.username, a.at FROM employees e LEFT JOIN hr_policy_acks a
                                   ON a.employee_id=e.id AND a.policy_id=? AND a.version=? WHERE e.active=1 ORDER BY a.at IS NULL DESC, e.name""",
                                (pid, r["version"])).fetchall()
        return {"items": [dict(x) for x in rows]}
