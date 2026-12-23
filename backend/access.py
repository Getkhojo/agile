"""Who may do what in the staff portal.

Rights are given per person (no fixed designation roles): the admin, or someone with users.manage, ticks the rights of
each employee when the account is made, and can change them any time. Admin always has every right.

Every employee also has their own things without any right (their profile, attendance, leave balance, payslips,
Form 16, their tasks and tickets) as those modules arrive.

Each employee can have a reporting manager (employees.reports_to). Requests from a person (leave and the like) go to
that manager; people with approvals.all can approve for anyone (management).

employees.role stays 'admin' or 'staff' (older modules and the admin lock use it).
"""
import contextvars
import json
import os
from contextlib import closing

# Who is making the current request (set by a middleware in app.py): used by the activity log.
REQ = contextvars.ContextVar("ate_req", default={})

# key: (group, what it allows). Order = order on screen.
PERMS = {
    "leads.view": ("Leads", "See website leads"),
    "leads.edit": ("Leads", "Change lead status and notes"),
    "leads.delete": ("Leads", "Delete leads"),
    "conversations.view": ("AI conversations", "Read website chats and voice calls"),
    "conversations.review": ("AI conversations", "Mark AI answers good or bad"),
    "conversations.delete": ("AI conversations", "Delete conversations"),
    "usage.view": ("AI conversations", "See AI usage and cost"),
    "billing.access": ("Accounts", "Billing, inventory, invoices and receipts"),
    "licenses.access": ("Accounts", "Product licenses and client accounts"),
    "docs.quotes": ("Documents", "Quotations and proposals"),
    "docs.letters": ("Documents", "Letters on the letterhead and blank letterhead"),
    "hiring.view": ("Hiring", "See job applications, answers, CVs and videos"),
    "hiring.manage": ("Hiring", "Shortlist, reject, rate and add notes on applications"),
    "hiring.delete": ("Hiring", "Remove applications (with their CV and video)"),
    "jobs.manage": ("Hiring", "Create, edit, pause and close job posts"),
    "hr.employees": ("HR", "Employee profiles, onboarding checklist and documents"),
    "hr.attendance": ("HR", "Everyone's attendance: view, correct, import from the biometric machine"),
    "hr.leave": ("HR", "Leave types, holidays, everyone's leave and balance changes"),
    "hr.payroll": ("HR", "Salaries, payslips and Form 16"),
    "hr.policies": ("HR", "Write and publish company, HR, POSH and compliance policies"),
    "tasks.manage": ("Work", "Give tasks to anyone and see all tasks"),
    "tickets.manage": ("Work", "See all support tickets, assign them, delete"),
    "approvals.all": ("Approvals", "Approve requests of any employee (management), not only own team"),
    "users.manage": ("Administration", "Create and edit team and client logins and their rights"),
    "activity.view": ("Administration", "See the activity log"),
}

# Rights people had before per-person rights (converted once, then edited per person).
LEGACY = {
    "staff": ["leads.view", "leads.edit", "conversations.view", "conversations.review"],
    "accounts": ["billing.access", "licenses.access"],
}


def init(db):
    with closing(db()) as conn:
        cols = [r[1] for r in conn.execute("PRAGMA table_info(employees)")]
        for col in ("perms TEXT", "role_id INTEGER", "designation TEXT", "reports_to INTEGER", "rights_v2 INTEGER", "is_owner INTEGER"):
            if col.split()[0] not in cols:
                conn.execute("ALTER TABLE employees ADD COLUMN " + col)
        has_roles = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='staff_roles'").fetchone()
        # one-time move to per-person rights: role rights (or the old fixed role) become the person's own ticks
        for e in conn.execute("SELECT id, role, role_id, perms FROM employees WHERE rights_v2 IS NULL").fetchall():
            own = set(_list(e["perms"], legacy_ok=True))
            if e["role_id"] and has_roles:
                r = conn.execute("SELECT perms FROM staff_roles WHERE id=?", (e["role_id"],)).fetchone()
                own |= set(_list(r[0], legacy_ok=True)) if r else set()
            elif e["role"] in LEGACY:
                own |= set(LEGACY[e["role"]])
            own.discard("docs.access")          # quotations and letterhead are admin-only until given again
            role = "admin" if e["role"] == "admin" else "staff"
            conn.execute("UPDATE employees SET perms=?, role=?, role_id=NULL, rights_v2=1 WHERE id=?",
                         (json.dumps([p for p in PERMS if p in own]), role, e["id"]))
        # The owner: the one admin nobody else can change. ATE_OWNER_USERNAME, else the first admin ever made.
        if not conn.execute("SELECT 1 FROM employees WHERE is_owner=1").fetchone():
            want = (os.environ.get("ATE_OWNER_USERNAME") or "").strip().lower()
            r = conn.execute("SELECT id FROM employees WHERE role='admin' AND lower(username)=?", (want,)).fetchone() if want else None
            r = r or conn.execute("SELECT id FROM employees WHERE role='admin' ORDER BY id LIMIT 1").fetchone()
            if r:
                conn.execute("UPDATE employees SET is_owner=1 WHERE id=?", (r[0],))
        conn.commit()


def owner_username(conn):
    r = conn.execute("SELECT username FROM employees WHERE is_owner=1").fetchone()
    return r[0] if r else ""


def _list(raw, legacy_ok=False):
    try:
        v = json.loads(raw or "[]")
    except ValueError:
        return []
    if not isinstance(v, list):
        return []
    return [p for p in v if p in PERMS or (legacy_ok and isinstance(p, str))]


def effective(conn, emp):
    """Sorted list of rights for an employee row (dict with role and perms)."""
    if emp.get("role") == "admin":
        return list(PERMS)
    own = set(_list(emp.get("perms")))
    return [p for p in PERMS if p in own]


def employee(db, get_session, request):
    """Signed-in active employee with 'perms', or None."""
    s = get_session(request.cookies.get("ate_emp"))
    if not s or s["user_type"] != "employee":
        return None
    with closing(db()) as conn:
        r = conn.execute("""SELECT e.id,e.username,e.name,e.role,e.active,e.perms,e.designation,e.reports_to,
                            COALESCE(e.is_owner,0) AS is_owner FROM employees e WHERE e.id=?""", (s["user_id"],)).fetchone()
        if not r or not r["active"]:
            return None
        e = dict(r)
        e["perms"] = effective(conn, e)
        e["team"] = [x[0] for x in conn.execute("SELECT id FROM employees WHERE reports_to=? AND active=1", (e["id"],))]
    e["role_name"] = "Admin" if e["role"] == "admin" else (e["designation"] or "Team member")
    return e


def require(db, get_session, request, *perms, any_of=False):
    """The employee, if they have the right(s); 401 when signed out, 403 when the right is missing."""
    from fastapi import HTTPException
    e = employee(db, get_session, request)
    if not e:
        raise HTTPException(status_code=401, detail="Please sign in.")
    have = set(e["perms"])
    ok = (any(p in have for p in perms) if any_of else all(p in have for p in perms)) if perms else True
    if not ok:
        raise HTTPException(status_code=403, detail="You don't have the right for this. Ask the admin.")
    return e


def can_approve(db, approver, employee_id):
    """Admin, people with approvals.all, or the employee's reporting manager."""
    if approver["role"] == "admin" or "approvals.all" in approver["perms"]:
        return True
    with closing(db()) as conn:
        r = conn.execute("SELECT reports_to FROM employees WHERE id=?", (employee_id,)).fetchone()
    return bool(r and r[0] == approver["id"])
