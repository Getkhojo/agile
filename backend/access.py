"""Who may do what in the staff portal (2026-12-23).

Every section of the portal is a right (key below). An employee's rights are:
  role 'admin'                    -> every right, always
  otherwise                       -> the rights of their portal role (staff_roles, made by the admin, e.g. "HR Executive")
                                     + any extra rights ticked for that one person
Employees created before roles existed have no role yet: they keep what they had (LEGACY), so nothing changes
for them until the admin picks a role.

employees.role stays 'admin' / 'staff' / 'accounts' (older modules and the admin lock use it); the portal role
the admin picks sets it to 'staff' (or 'admin' for the Admin role).
"""
import json
from contextlib import closing

# key: (group, what it allows). Order = order on the Rights screen.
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
    "docs.access": ("Documents", "Quotations, proposals and letters"),
    "hiring.view": ("Hiring", "See job applications, answers, CVs and videos"),
    "hiring.manage": ("Hiring", "Shortlist, reject, rate and add notes on applications"),
    "hiring.delete": ("Hiring", "Remove applications (with their CV and video)"),
    "jobs.manage": ("Hiring", "Create, edit, pause and close job posts"),
    "users.manage": ("Administration", "Create and edit staff and client logins (not roles or rights)"),
    "activity.view": ("Administration", "See the activity log"),
}

LEGACY = {
    "staff": ["leads.view", "leads.edit", "conversations.view", "conversations.review", "docs.access"],
    "accounts": ["billing.access", "licenses.access", "docs.access"],
}

# Roles offered on a fresh install (the admin can edit, add or remove them).
DEFAULT_ROLES = [
    ("Staff", "Sales and support team: leads, AI conversations, documents", LEGACY["staff"]),
    ("Accounts", "Billing, inventory, licenses and documents", LEGACY["accounts"]),
    ("HR Executive", "Hiring: applications and job posts", ["hiring.view", "hiring.manage", "jobs.manage"]),
    ("Sr HR Manager", "Hiring with removal rights, staff logins, activity log",
     ["hiring.view", "hiring.manage", "hiring.delete", "jobs.manage", "users.manage", "activity.view"]),
]


def init(db):
    with closing(db()) as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS staff_roles (
            id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT UNIQUE NOT NULL, description TEXT,
            perms TEXT NOT NULL DEFAULT '[]', created_at TEXT, updated_at TEXT)""")
        cols = [r[1] for r in conn.execute("PRAGMA table_info(employees)")]
        if "perms" not in cols:
            conn.execute("ALTER TABLE employees ADD COLUMN perms TEXT")
        if "role_id" not in cols:
            conn.execute("ALTER TABLE employees ADD COLUMN role_id INTEGER")
        if not conn.execute("SELECT 1 FROM staff_roles LIMIT 1").fetchone():
            for name, desc, perms in DEFAULT_ROLES:
                conn.execute("INSERT INTO staff_roles (name,description,perms,created_at) VALUES (?,?,?,datetime('now'))",
                             (name, desc, json.dumps(perms)))
        conn.commit()


def _list(raw):
    try:
        v = json.loads(raw or "[]")
    except ValueError:
        return []
    return [p for p in v if p in PERMS] if isinstance(v, list) else []


def effective(conn, emp):
    """Sorted list of rights for an employee row (dict with role, role_id, perms)."""
    if emp.get("role") == "admin":
        return list(PERMS)
    base = []
    if emp.get("role_id"):
        r = conn.execute("SELECT perms FROM staff_roles WHERE id=?", (emp["role_id"],)).fetchone()
        base = _list(r[0]) if r else []
    else:
        base = LEGACY.get(emp.get("role") or "staff", [])
    out = set(base) | set(_list(emp.get("perms")))
    return [p for p in PERMS if p in out]


def employee(db, get_session, request):
    """Signed-in active employee with 'perms' and 'role_name', or None."""
    s = get_session(request.cookies.get("ate_emp"))
    if not s or s["user_type"] != "employee":
        return None
    with closing(db()) as conn:
        r = conn.execute("""SELECT e.id,e.username,e.name,e.role,e.role_id,e.active,e.perms AS extra,r.name AS role_name
                            FROM employees e LEFT JOIN staff_roles r ON r.id=e.role_id WHERE e.id=?""", (s["user_id"],)).fetchone()
        if not r or not r["active"]:
            return None
        e = dict(r)
        e["perms"] = effective(conn, {"role": e["role"], "role_id": e["role_id"], "perms": e["extra"]})
    if not e["role_name"]:
        e["role_name"] = {"admin": "Admin", "accounts": "Accounts"}.get(e["role"], "Staff")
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
