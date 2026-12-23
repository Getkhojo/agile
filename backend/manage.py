"""Create and manage portal users.

Run with the backend venv, from the backend folder:

  venv/bin/python manage.py add-employee <username> <password> ["Full Name"] [role]
  venv/bin/python manage.py add-client   <username> <password> ["Company"]
  venv/bin/python manage.py set-password  employee|client <username> <password>
  venv/bin/python manage.py deactivate    employee|client <username>
  venv/bin/python manage.py list
  venv/bin/python manage.py billing-reset transactions|all --yes
  venv/bin/python manage.py test-mail you@example.com
  venv/bin/python manage.py hiring-followup

test-mail sends one sample candidate "thank you" mail so you can check SMTP and how it looks.
hiring-followup sends the 7-day update mails now (the API also does this by itself every hour).

billing-reset clears test billing data. "transactions" deletes invoices, receipts, stock moves and serial
numbers (keeps accounts, items and company settings). "all" also deletes accounts and items.

Usernames are stored lowercase. Re-adding an existing username updates it.
"""
import os
import sys
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

# Read backend/.env when the variables are not already set (the service gets them from systemd).
_env = Path(__file__).with_name(".env")
if _env.is_file():
    for _line in _env.read_text().splitlines():
        _line = _line.strip()
        if _line and not _line.startswith("#") and "=" in _line:
            _k, _v = _line.split("=", 1)
            os.environ.setdefault(_k.strip(), _v.strip().strip('"').strip("'"))
os.environ["HIRING_FOLLOWUP_THREAD"] = "0"

from app import db, hash_pw  # reuses the same DB path and hashing


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def add(kind, username, password, extra="", role="staff"):
    table = "employees" if kind == "employee" else "clients"
    u = username.strip().lower()
    with closing(db()) as conn:
        if table == "employees":
            conn.execute(
                "INSERT INTO employees (username,password_hash,name,role,active,created_at) VALUES (?,?,?,?,1,?) "
                "ON CONFLICT(username) DO UPDATE SET password_hash=excluded.password_hash,"
                "name=excluded.name,role=excluded.role,active=1",
                (u, hash_pw(password), extra, role, _now()))
        else:
            conn.execute(
                "INSERT INTO clients (username,password_hash,company,active,created_at) VALUES (?,?,?,1,?) "
                "ON CONFLICT(username) DO UPDATE SET password_hash=excluded.password_hash,"
                "company=excluded.company,active=1",
                (u, hash_pw(password), extra, _now()))
        conn.commit()
    print("Saved %s: %s" % (kind, u))


def set_password(kind, username, password):
    table = "employees" if kind == "employee" else "clients"
    with closing(db()) as conn:
        cur = conn.execute("UPDATE %s SET password_hash=? WHERE username=?" % table,
                           (hash_pw(password), username.strip().lower()))
        conn.commit()
    print("Updated" if cur.rowcount else "No such user", username)


def deactivate(kind, username):
    table = "employees" if kind == "employee" else "clients"
    with closing(db()) as conn:
        cur = conn.execute("UPDATE %s SET active=0 WHERE username=?" % table, (username.strip().lower(),))
        conn.commit()
    print("Deactivated" if cur.rowcount else "No such user", username)


def listing():
    with closing(db()) as conn:
        print("Employees:")
        for r in conn.execute("SELECT username,name,role,active FROM employees ORDER BY username"):
            print("  %s  (%s, %s)%s" % (r["username"], r["name"] or "-", r["role"], "" if r["active"] else "  [inactive]"))
        print("Clients:")
        for r in conn.execute("SELECT username,company,active FROM clients ORDER BY username"):
            print("  %s  (%s)%s" % (r["username"], r["company"] or "-", "" if r["active"] else "  [inactive]"))


def main(argv):
    if not argv:
        print(__doc__)
        return
    cmd = argv[0]
    try:
        if cmd == "add-employee":
            add("employee", argv[1], argv[2], argv[3] if len(argv) > 3 else "", argv[4] if len(argv) > 4 else "staff")
        elif cmd == "add-client":
            add("client", argv[1], argv[2], argv[3] if len(argv) > 3 else "")
        elif cmd == "set-password":
            set_password(argv[1], argv[2], argv[3])
        elif cmd == "deactivate":
            deactivate(argv[1], argv[2])
        elif cmd == "list":
            listing()
        elif cmd == "billing-reset":
            scope = argv[1]
            if scope not in ("transactions", "all") or "--yes" not in argv:
                print("Usage: manage.py billing-reset transactions|all --yes")
                return
            import billing
            with closing(db()) as conn:
                billing.reset_billing(conn, scope)
            print("Billing data cleared (%s). Company settings kept." % scope)
        elif cmd == "test-mail":
            import hiring_mail
            if not hiring_mail.smtp_ready():
                print("SMTP_HOST is not set in backend/.env")
                return
            sample = {"name": "Test Candidate", "email": argv[1], "ref": "AGL-TEST-00000"}
            ok = hiring_mail.thank_you(sample, "HR Executive (AG100)")
            print("Mail sent to %s" % argv[1] if ok else "Mail NOT sent: %s\nSMTP_HOST=%s SMTP_PORT=%s SMTP_USER=%s SMTP_FROM=%s"
                  % (hiring_mail.last_error, os.environ.get("SMTP_HOST"), os.environ.get("SMTP_PORT"),
                     os.environ.get("SMTP_USER"), os.environ.get("SMTP_FROM")))
        elif cmd == "hiring-followup":
            import app as _app
            import hiring
            print("Update mails sent: %d" % hiring.register.followup_due())
        else:
            print(__doc__)
    except IndexError:
        print("Missing arguments.\n")
        print(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
