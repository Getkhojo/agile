"""Product licenses: client accounts, payments and signed license keys for Agile's own products.

The first product is webco (code "webco"), the WebRTC dialer. A license key is an Ed25519-signed text
that webco checks offline against the public key built into it.

    WEBCO1.<base64url(payload json)>.<base64url(signature)>

Who can use it: employees with role 'admin' or 'accounts' (same as billing).

The PRIVATE signing key never goes into git or this database. Put it on the web server only:
    WEBCO_LICENSE_PRIVATE_KEY_FILE=/etc/agile/webco_license_private.pem   (chmod 600, owner = app user)
Without it the portal still keeps accounts and payments; only "Generate key" is off.

Two kinds of key:
    client  for a customer's own server (bound to that server's ID, the seats/modules sold)
    master  for Agile's own cloud server (features "all" + "cloud"). Issue it for 6 or 12 months and
            make a new one before it ends; customers on the cloud are not touched by the change, and
            webco gives a master key 15 days of grace after it ends.

Optional link to a webco cloud server (reads usage, can suspend a customer):
    WEBCO_API_BASE=https://cloud.example.com/api/platform
    WEBCO_API_TOKEN=<same value as WEBCO_PLATFORM_TOKEN on that server>
"""
import base64
import json
import os
import re
import secrets
import urllib.error
import urllib.request
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import access
from fastapi import HTTPException, Request
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field

import billing

PRODUCTS = {
    "webco": {
        "name": "webco — WebRTC dialer",
        "prefix": "WEBCO1",
        "pq_prefix": "WEBCO2",  # Ed25519 + ML-DSA-65, webco v0.36+
        # must match webco's entitlements.MODULES keys exactly
        # must match webco's entitlements.MODULES keys exactly. Without any module the client gets the basic WebRTC
        # dialer only: users & roles, campaigns, data upload, preview calling, dispositions, callbacks, lead history,
        # live agent board, DNC, calling hours. Each module is paid for separately.
        "basic": "Users & roles, campaigns, data upload, preview calling from the browser (WebRTC), dispositions, "
                 "callbacks, lead history, live agent board, DNC, calling hours",
        "groups": {"Calling": ["predictive", "manual_dial", "call_waiting", "recording", "live", "cloud_api"],
                   "Reports & quality": ["reports", "quality", "forms", "ai_audit"],
                   "Team": ["chat", "intercom", "assist", "hrms", "screen_rec"],
                   "Integrations": ["tickets", "payment_links", "sms", "whatsapp", "email", "zoho", "webhook", "sftp",
                                    "meetings", "google_meet", "ms_teams", "shopify", "rcs"],
                   "AI": ["ai_voice", "ai_live", "ai_meet"]},
        "modules": {
            "predictive": "Progressive & predictive dialing", "manual_dial": "Keypad dialing & inbound calls",
            "call_waiting": "Call waiting & missed customer calls", "recording": "Call recording",
            "live": "Live calls: listen, whisper, barge", "reports": "Reports & exports", "quality": "Quality audit",
            "forms": "Webco Forms", "ai_audit": "AI call audit (speech to text, summary, score)",
            "chat": "Team chat (files, screenshots)", "intercom": "Internal calls, departments & internal recordings",
            "assist": "Help assistant & knowledge base (with training)", "tickets": "Tickets (report an issue)",
            "payment_links": "Payment links", "sms": "SMS", "whatsapp": "WhatsApp", "email": "Email",
            "zoho": "Zoho CRM", "hrms": "HRMS: attendance, leave, holidays (+ outside HRMS)", "webhook": "Webhook & custom add-ons", "sftp": "File import & exchange",
            "ai_voice": "AI voice agents (inbound & outbound calls, several agents that hand over to each other)",
            "ai_live": "AI live assist (live transcript and next reply for agents, supervisor alerts)",
            "meetings": "Meetings: video meetings on this server (works offline), outside guests by link or e-mail, recording",
            "google_meet": "Google Meet links for meetings", "ms_teams": "Microsoft Teams links for meetings",
            "cloud_api": "Cloud Calling API: click-to-call from any CRM / app, own trunk and caller ID, webhooks",
            "shopify": "Shopify: COD confirmation, abandoned cart and failed delivery calls, results back to the order",
            "rcs": "RCS messages: rich messages with pictures and buttons, delivered / read / replies, SMS when no RCS",
            "screen_rec": "Screen recording: the whole screen, a window, a tab or one part of the panel, kept on this server",
            "ai_meet": "AI Meet: an AI agent with a real face attends meetings (Agile Meeting, Google Meet, Teams), report after",
            "cloud": "Cloud (many customers) — master only",
        },
    },
}
PAY_MODES = {
    "upi": "UPI", "neft": "NEFT", "rtgs": "RTGS", "imps": "IMPS", "online": "Online / card / gateway",
    "cheque": "Cheque", "cash": "Cash", "none": "No payment (trial / internal)",
}
# billing receipt mode for each payment mode
RECEIPT_MODE = {"upi": "upi", "neft": "bank", "rtgs": "bank", "imps": "bank", "online": "card", "cheque": "cheque", "cash": "cash"}
SERVER_RE = re.compile(r"^WBC-[0-9A-F]{4}-[0-9A-F]{4}-[0-9A-F]{4}-[0-9A-F]{4}$")
PAN_RE = re.compile(r"^[A-Z]{5}[0-9]{4}[A-Z]$")
MSME_RE = re.compile(r"^UDYAM-[A-Z]{2}-\d{2}-\d{7}$")
UTR_RE = re.compile(r"^[A-Za-z0-9/-]{6,40}$")


def b64u(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _private_key():
    path = os.environ.get("WEBCO_LICENSE_PRIVATE_KEY_FILE", "").strip()
    if not path:
        return None, "WEBCO_LICENSE_PRIVATE_KEY_FILE is not set on this server."
    p = Path(path)
    if not p.is_file():
        return None, "The private key file is missing on this server."
    try:
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

        key = serialization.load_pem_private_key(p.read_bytes(), password=None)
    except Exception:
        return None, "The private key file could not be read."
    if not isinstance(key, Ed25519PrivateKey):
        return None, "The private key is not an Ed25519 key."
    return key, ""


def _pq_key():
    """The post-quantum ML-DSA-65 signing key (webco v0.36+ keys are signed with both). Default place: next to the
    Ed25519 key, webco_license_mldsa.pem (deploy/webco-pq-key.sh makes it); WEBCO_LICENSE_MLDSA_KEY_FILE overrides."""
    path = os.environ.get("WEBCO_LICENSE_MLDSA_KEY_FILE", "").strip()
    if not path:
        ed = os.environ.get("WEBCO_LICENSE_PRIVATE_KEY_FILE", "").strip()
        if not ed:
            return None, "WEBCO_LICENSE_PRIVATE_KEY_FILE is not set on this server."
        path = str(Path(ed).with_name("webco_license_mldsa.pem"))
    p = Path(path)
    if not p.is_file():
        return None, "No post-quantum key yet: run sudo bash deploy/webco-pq-key.sh on the server."
    try:
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric.mldsa import MLDSA65PrivateKey

        key = serialization.load_pem_private_key(p.read_bytes(), password=None)
    except Exception:
        return None, "The post-quantum key file could not be read."
    if not isinstance(key, MLDSA65PrivateKey):
        return None, "The post-quantum key is not an ML-DSA-65 key."
    return key, ""


def pq_public():
    key, _ = _pq_key()
    if not key:
        return ""
    from cryptography.hazmat.primitives import serialization

    return base64.b64encode(key.public_key().public_bytes(serialization.Encoding.Raw,
                                                          serialization.PublicFormat.Raw)).decode("ascii")


def signed_text(key, prefix, pq_prefix, body, pq=True):
    """prefix.body.ed25519, or with the post-quantum key pq_prefix.body.ed25519.ml-dsa (both over prefix + body)."""
    pqk = _pq_key()[0] if pq else None
    head = pq_prefix if pqk is not None else prefix
    signed = ("%s.%s" % (head, body)).encode("ascii")
    text = "%s.%s.%s" % (head, body, b64u(key.sign(signed)))
    return text + ("." + b64u(pqk.sign(signed)) if pqk is not None else "")


def public_fingerprint():
    key, _ = _private_key()
    if not key:
        return ""
    from cryptography.hazmat.primitives import serialization

    raw = key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return base64.b64encode(raw).decode("ascii")


def sign_key(product, payload, pq=True):
    key, why = _private_key()
    if not key:
        raise HTTPException(status_code=503, detail="Key signing is off: " + why)
    prefix = PRODUCTS[product]["prefix"]
    body = b64u(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8"))
    return signed_text(key, prefix, PRODUCTS[product].get("pq_prefix", prefix), body, pq)


def init_tables(db):
    with closing(db()) as conn:
        billing._add_columns(conn, "bill_parties", [("msme", "TEXT DEFAULT ''"), ("pan", "TEXT DEFAULT ''"),
                                                    ("contact_name", "TEXT DEFAULT ''")])
        billing._add_columns(conn, "bill_items", [("product_code", "TEXT")])
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS lic_licenses (
            id INTEGER PRIMARY KEY AUTOINCREMENT, license_id TEXT UNIQUE NOT NULL, product TEXT NOT NULL,
            kind TEXT NOT NULL DEFAULT 'client', party_id INTEGER NOT NULL, server_id TEXT NOT NULL,
            valid_from TEXT NOT NULL, valid_till TEXT NOT NULL, seats INTEGER NOT NULL, channels INTEGER,
            features TEXT NOT NULL DEFAULT '[]', key_text TEXT NOT NULL,
            pay_mode TEXT, pay_amount REAL DEFAULT 0, pay_date TEXT, pay_ref TEXT, pay_utr TEXT, pay_cheque TEXT,
            pay_bank TEXT, pay_notes TEXT, receipt_id INTEGER, replaces_id INTEGER,
            status TEXT NOT NULL DEFAULT 'active', revoked_reason TEXT,
            created_by TEXT, created_at TEXT, revoked_by TEXT, revoked_at TEXT);
        CREATE INDEX IF NOT EXISTS ix_lic_party ON lic_licenses(party_id);
        CREATE INDEX IF NOT EXISTS ix_lic_server ON lic_licenses(server_id);
        """)
        # the product appears in inventory with its unique code
        for code, p in PRODUCTS.items():
            if not conn.execute("SELECT 1 FROM bill_items WHERE product_code=?", (code,)).fetchone():
                item_code = billing.next_code(conn, "bill_items", "SW")
                conn.execute("INSERT INTO bill_items (code,name,category,hsn,unit,price,gst_rate,track_stock,stock,active,"
                             "created_at,created_by,description,product_code) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                             (item_code, p["name"], "software", "997331", "license", 0, 18, 0, 0, 1,
                              billing.now_iso(), "system", "Licensed software. Product code: " + code, code))
        conn.commit()


class ClientIn(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    phone: str = Field(min_length=6, max_length=25)
    email: str = Field(min_length=5, max_length=160)
    contact_name: str = Field(default="", max_length=120)
    gstin: str = Field(default="", max_length=15)
    msme: str = Field(default="", max_length=25)
    pan: str = Field(default="", max_length=10)
    address: str = Field(default="", max_length=600)
    state_code: str = Field(default="", max_length=2)


class PaymentIn(BaseModel):
    mode: str = "none"
    amount: float = Field(default=0, ge=0)
    date: str = ""
    txn_ref: str = Field(default="", max_length=60)   # UPI transaction ID / gateway ref
    utr: str = Field(default="", max_length=40)       # NEFT / RTGS / IMPS UTR
    cheque_no: str = Field(default="", max_length=20)
    bank: str = Field(default="", max_length=80)
    notes: str = Field(default="", max_length=300)
    record_receipt: bool = True


class LicenseIn(BaseModel):
    party_id: int
    product: str = "webco"
    kind: str = "client"
    server_id: str
    valid_from: str
    valid_till: str
    seats: int = Field(ge=1, le=100000)
    channels: int | None = Field(default=None, ge=1, le=100000)
    features: list[str] = []
    payment: PaymentIn = PaymentIn()
    replaces_id: int | None = None
    pq: bool = True  # post-quantum key (webco v0.36+); off only for a server still on an older webco


class RecoveryIn(BaseModel):
    username: str = Field(min_length=2, max_length=80)
    owner: bool = False
    pq: bool = True
    hours: int = Field(default=24, ge=1, le=48)
    reason: str = Field(min_length=10, max_length=300)  # who asked and how it was checked


class RevokeIn(BaseModel):
    reason: str = Field(min_length=3, max_length=200)


class StatusIn(BaseModel):
    status: str
    valid_till: str | None = None


def register(app, db, get_session, audit):
    init_tables(db)

    def staff(request, roles=("admin", "accounts")):
        s = get_session(request.cookies.get("ate_emp"))
        if not s or s["user_type"] != "employee":
            raise HTTPException(status_code=401, detail="Please sign in.")
        with closing(db()) as conn:
            u = conn.execute("SELECT id, username, role, role_id, perms, active FROM employees WHERE id=?", (s["user_id"],)).fetchone()
            ok = u and (u["role"] == "admin" if roles == ("admin",) else "licenses.access" in access.effective(conn, dict(u)))
        if not u or not u["active"]:
            raise HTTPException(status_code=401, detail="Please sign in.")
        if not ok:
            raise HTTPException(status_code=403, detail="Only an admin can do this." if roles == ("admin",) else
                                "You don't have the Licenses right. Ask the admin.")
        return {k: u[k] for k in ("id", "username", "role", "active")}

    def valid_date(s, what):
        try:
            return date.fromisoformat((s or "")[:10])
        except ValueError:
            raise HTTPException(status_code=422, detail="%s must be a date (YYYY-MM-DD)." % what)

    def lic_row(r):
        d = dict(r)
        d["features"] = json.loads(d.get("features") or "[]")
        d["days_left"] = (date.fromisoformat(d["valid_till"]) - billing.today_ist()).days
        return d

    # ---------------------------------------------------------------- meta
    @app.get("/api/licenses/meta")
    def meta(request: Request):
        staff(request)
        key, why = _private_key()
        with closing(db()) as conn:
            items = [dict(r) for r in conn.execute("SELECT id, code, name, product_code FROM bill_items WHERE product_code IS NOT NULL")]
        return {"products": [{"code": c, "name": p["name"], "modules": p["modules"], "basic": p.get("basic", ""),
                              "groups": p.get("groups", {}),
                              "item": next((i for i in items if i["product_code"] == c), None)} for c, p in PRODUCTS.items()],
                "pay_modes": PAY_MODES, "signing": bool(key), "signing_problem": why,
                "pq": bool(_pq_key()[0]), "pq_problem": _pq_key()[1], "pq_public": pq_public(),
                "public_key": public_fingerprint() if key else "", "cloud_link": bool(os.environ.get("WEBCO_API_BASE")),
                "today": billing.today_ist().isoformat()}

    # ---------------------------------------------------------------- client accounts (bill_parties)
    def client_values(b):
        gstin = b.gstin.strip().upper()
        if gstin and not re.match(r"^[0-9]{2}[A-Z0-9]{13}$", gstin):
            raise HTTPException(status_code=422, detail="GSTIN must be 15 characters (starts with the 2-digit state code).")
        pan = b.pan.strip().upper()
        if pan and not PAN_RE.match(pan):
            raise HTTPException(status_code=422, detail="PAN must look like ABCDE1234F.")
        if gstin and pan and gstin[2:12] != pan:
            raise HTTPException(status_code=422, detail="The PAN does not match the PAN inside the GSTIN.")
        msme = b.msme.strip().upper()
        if msme and not MSME_RE.match(msme):
            raise HTTPException(status_code=422, detail="MSME (Udyam) number must look like UDYAM-UP-00-0000000.")
        email = b.email.strip()
        if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
            raise HTTPException(status_code=422, detail="Enter a valid email.")
        phone = re.sub(r"[^\d+]", "", b.phone)
        if len(phone.lstrip("+")) < 6:
            raise HTTPException(status_code=422, detail="Enter a valid phone number.")
        sc = b.state_code.strip() or (gstin[:2] if gstin else "")
        return dict(name=b.name.strip(), phone=phone, email=email, contact_name=b.contact_name.strip(), gstin=gstin,
                    msme=msme, pan=pan or (gstin[2:12] if gstin else ""), address=b.address.strip(), state_code=sc,
                    state=billing.STATES.get(sc, ""))

    @app.get("/api/licenses/clients")
    def list_clients(request: Request):
        staff(request)
        with closing(db()) as conn:
            rows = [dict(r) for r in conn.execute(
                "SELECT p.*, (SELECT COUNT(*) FROM lic_licenses l WHERE l.party_id=p.id AND l.status='active') AS licenses, "
                "(SELECT MAX(valid_till) FROM lic_licenses l WHERE l.party_id=p.id AND l.status='active') AS valid_till "
                "FROM bill_parties p WHERE p.active=1 ORDER BY p.name")]
        return {"items": rows}

    @app.post("/api/licenses/clients")
    def create_client(body: ClientIn, request: Request):
        u = staff(request)
        v = client_values(body)
        with closing(db()) as conn:
            if conn.execute("SELECT 1 FROM bill_parties WHERE lower(name)=lower(?)", (v["name"],)).fetchone():
                raise HTTPException(status_code=409, detail="An account with this name already exists.")
            code = billing.next_code(conn, "bill_parties", "ACC")
            cur = conn.execute("INSERT INTO bill_parties (code,name,gstin,state,state_code,address,phone,email,msme,pan,contact_name,"
                               "opening_balance,created_at,created_by) VALUES (?,?,?,?,?,?,?,?,?,?,?,0,?,?)",
                               (code, v["name"], v["gstin"], v["state"], v["state_code"], v["address"], v["phone"], v["email"],
                                v["msme"], v["pan"], v["contact_name"], billing.now_iso(), u["username"]))
            conn.commit()
        audit(u["username"], "licenses.client.create", "%s %s" % (code, v["name"]))
        return {"ok": True, "id": cur.lastrowid, "code": code}

    @app.patch("/api/licenses/clients/{pid}")
    def update_client(pid: int, body: ClientIn, request: Request):
        u = staff(request)
        v = client_values(body)
        with closing(db()) as conn:
            cur = conn.execute("UPDATE bill_parties SET name=?, gstin=?, state=?, state_code=?, address=?, phone=?, email=?, msme=?, "
                               "pan=?, contact_name=? WHERE id=?",
                               (v["name"], v["gstin"], v["state"], v["state_code"], v["address"], v["phone"], v["email"], v["msme"],
                                v["pan"], v["contact_name"], pid))
            conn.commit()
        if not cur.rowcount:
            raise HTTPException(status_code=404, detail="Account not found.")
        audit(u["username"], "licenses.client.update", "account %d" % pid)
        return {"ok": True}

    # ---------------------------------------------------------------- licenses
    @app.get("/api/licenses")
    def list_licenses(request: Request, party_id: int | None = None):
        staff(request)
        q = ("SELECT l.*, p.name AS client, p.code AS client_code FROM lic_licenses l JOIN bill_parties p ON p.id=l.party_id")
        args = ()
        if party_id:
            q += " WHERE l.party_id=?"
            args = (party_id,)
        with closing(db()) as conn:
            rows = [lic_row(r) for r in conn.execute(q + " ORDER BY l.id DESC LIMIT 1000", args)]
        for r in rows:
            r.pop("key_text", None)
        return {"items": rows}

    def check_payment(p, today):
        mode = p.mode if p.mode in PAY_MODES else None
        if not mode:
            raise HTTPException(status_code=422, detail="Choose how the client paid.")
        if mode == "none":
            return mode, None
        if p.amount <= 0:
            raise HTTPException(status_code=422, detail="Enter the amount received.")
        pdate = valid_date(p.date or today.isoformat(), "Payment date")
        if mode == "upi" and not p.txn_ref.strip():
            raise HTTPException(status_code=422, detail="Enter the UPI transaction ID.")
        if mode in ("neft", "rtgs", "imps") and not UTR_RE.match(p.utr.strip()):
            raise HTTPException(status_code=422, detail="Enter the UTR number (6–40 letters or digits).")
        if mode == "cheque" and not (p.cheque_no.strip() and p.bank.strip()):
            raise HTTPException(status_code=422, detail="Enter the cheque number and bank.")
        if mode == "online" and not p.txn_ref.strip():
            raise HTTPException(status_code=422, detail="Enter the payment / gateway reference.")
        return mode, pdate

    @app.post("/api/licenses")
    def issue(body: LicenseIn, request: Request):
        u = staff(request)
        if body.product not in PRODUCTS:
            raise HTTPException(status_code=422, detail="Unknown product.")
        if body.kind not in ("client", "master"):
            raise HTTPException(status_code=422, detail="Kind must be client or master.")
        server = body.server_id.strip().upper()
        if not SERVER_RE.match(server):
            raise HTTPException(status_code=422, detail="Server ID must look like WBC-XXXX-XXXX-XXXX-XXXX (shown on the webco lock screen).")
        start = valid_date(body.valid_from, "Valid from")
        end = valid_date(body.valid_till, "Valid till")
        if end < start:
            raise HTTPException(status_code=422, detail="Valid till is before valid from.")
        if (end - start).days > 3 * 366:
            raise HTTPException(status_code=422, detail="A key can be valid for 3 years at most. Issue a new one later.")
        mods = PRODUCTS[body.product]["modules"]
        feats = sorted({f for f in body.features if f in mods})
        if body.kind == "master":
            feats = ["all", "cloud"]
            if (end - start).days > 372:
                raise HTTPException(status_code=422, detail="Keep a master key to 12 months or less, then make a new one.")
        elif "cloud" in feats:
            raise HTTPException(status_code=422, detail="The cloud module is only for a master key.")
        today = billing.today_ist()
        mode, pdate = check_payment(body.payment, today)
        p = body.payment
        lid = "L-" + secrets.token_hex(4).upper()
        with closing(db()) as conn:
            party = conn.execute("SELECT id, name FROM bill_parties WHERE id=? AND active=1", (body.party_id,)).fetchone()
            if not party:
                raise HTTPException(status_code=404, detail="Account not found.")
            payload = {"v": 1, "lid": lid, "client": party["name"], "plan": body.kind, "seats": body.seats,
                       "issued": start.isoformat(), "expires": end.isoformat(), "server": server, "features": feats}
            if body.channels:
                payload["channels"] = body.channels
            key_text = sign_key(body.product, payload, body.pq)
            receipt_id = None
            if mode != "none" and p.record_receipt:
                S = billing.settings(conn)
                fy = billing.fy_of(pdate)
                seq = billing.next_seq(conn, "bill_receipts", fy)
                number = "%s/%s/%04d" % (S.get("receipt_prefix") or "RCP", fy, seq)
                ref = p.utr.strip() or p.txn_ref.strip() or (("Chq %s %s" % (p.cheque_no.strip(), p.bank.strip())).strip() if mode == "cheque" else "")
                cur = conn.execute("INSERT INTO bill_receipts (number,fy,seq,party_id,invoice_id,rcp_date,amount,mode,reference,notes,"
                                   "created_by,created_at) VALUES (?,?,?,?,NULL,?,?,?,?,?,?,?)",
                                   (number, fy, seq, party["id"], pdate.isoformat(), float(billing.D(p.amount)), RECEIPT_MODE[mode],
                                    "%s %s" % (PAY_MODES[mode], ref), ("License %s. " % lid) + p.notes.strip(), u["username"], billing.now_iso()))
                receipt_id = cur.lastrowid
            cur = conn.execute(
                "INSERT INTO lic_licenses (license_id,product,kind,party_id,server_id,valid_from,valid_till,seats,channels,features,key_text,"
                "pay_mode,pay_amount,pay_date,pay_ref,pay_utr,pay_cheque,pay_bank,pay_notes,receipt_id,replaces_id,created_by,created_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (lid, body.product, body.kind, party["id"], server, start.isoformat(), end.isoformat(), body.seats, body.channels,
                 json.dumps(feats), key_text, mode, float(p.amount or 0), pdate.isoformat() if pdate else None, p.txn_ref.strip(),
                 p.utr.strip(), p.cheque_no.strip(), p.bank.strip(), p.notes.strip(), receipt_id, body.replaces_id,
                 u["username"], billing.now_iso()))
            if body.replaces_id:
                conn.execute("UPDATE lic_licenses SET status='replaced', revoked_by=?, revoked_at=?, revoked_reason=? "
                             "WHERE id=? AND status='active'", (u["username"], billing.now_iso(), "Replaced by " + lid, body.replaces_id))
            conn.commit()
        audit(u["username"], "licenses.issue", "%s %s %s %s→%s" % (lid, body.kind, server, start, end))
        return {"ok": True, "id": cur.lastrowid, "license_id": lid, "key": key_text, "receipt_id": receipt_id}

    @app.get("/api/licenses/{lic}/key")
    def get_key(lic: int, request: Request):
        u = staff(request)
        with closing(db()) as conn:
            r = conn.execute("SELECT l.*, p.name AS client FROM lic_licenses l JOIN bill_parties p ON p.id=l.party_id WHERE l.id=?", (lic,)).fetchone()
        if not r:
            raise HTTPException(status_code=404, detail="License not found.")
        audit(u["username"], "licenses.key.view", r["license_id"])
        text = ("# webco license %s\n# Client: %s\n# Server: %s\n# Valid: %s to %s\n# Apply: webco panel > License > paste the key\n\n%s\n"
                % (r["license_id"], r["client"], r["server_id"], r["valid_from"], r["valid_till"], r["key_text"]))
        return PlainTextResponse(text, headers={"Content-Disposition": 'attachment; filename="webco-%s.txt"' % r["license_id"],
                                                "Cache-Control": "no-store"})

    @app.post("/api/licenses/{lic}/revoke")
    def revoke(lic: int, body: RevokeIn, request: Request):
        u = staff(request, ("admin",))
        with closing(db()) as conn:
            cur = conn.execute("UPDATE lic_licenses SET status='revoked', revoked_by=?, revoked_at=?, revoked_reason=? WHERE id=? AND status='active'",
                               (u["username"], billing.now_iso(), body.reason.strip(), lic))
            conn.commit()
        if not cur.rowcount:
            raise HTTPException(status_code=404, detail="No active license with that number.")
        audit(u["username"], "licenses.revoke", "license %d: %s" % (lic, body.reason))
        return {"ok": True, "note": "Marked revoked here. A key works offline until its end date, so also lock or reinstall that server if needed."}

    @app.post("/api/licenses/{lic}/recovery")
    def recovery_key(lic: int, body: RecoveryIn, request: Request):
        """One-time admin recovery key for a client whose admins are all locked out (webco: login page ->
        "Admin locked out?"). Bound to the licence's server and one admin username; 1 to 48 hours; used once.
        Give it only after checking the request with the client's director: the reason is kept in the audit log."""
        u = staff(request, ("admin",))
        with closing(db()) as conn:
            r = conn.execute("SELECT l.*, p.name AS client FROM lic_licenses l JOIN bill_parties p ON p.id=l.party_id WHERE l.id=?", (lic,)).fetchone()
        if not r or r["status"] != "active" or r["kind"] != "client":
            raise HTTPException(status_code=404, detail="No active client license with that number.")
        user = body.username.strip().lower()
        if not re.fullmatch(r"[a-z0-9._@-]{2,80}", user):
            raise HTTPException(status_code=422, detail="Username looks wrong.")
        key, why = _private_key()
        if not key:
            raise HTTPException(status_code=503, detail="Key signing is off: " + why)
        now = datetime.now(timezone.utc).replace(microsecond=0)
        payload = {"v": 1, "rid": "R-" + secrets.token_hex(6).upper(), "server": r["server_id"], "user": user,
                   "owner": bool(body.owner), "issued": now.isoformat(),
                   "expires": (now + timedelta(hours=body.hours)).isoformat()}
        # webco license.parse_recovery; the signature covers the prefix, so a licence key never passes
        part = b64u(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8"))
        # post-quantum only when that server already took a post-quantum licence (its webco can read it)
        pq = body.pq and str(r["key_text"] or "").startswith("WEBCO2.")
        text = signed_text(key, "WEBCOREC1", "WEBCOREC2", part, pq)
        audit(u["username"], "licenses.recovery", "%s %s user=%s owner=%s hours=%d reason=%s" % (
            r["license_id"], payload["rid"], user, payload["owner"], body.hours, body.reason.strip()))
        return {"ok": True, "key": text, "id": payload["rid"], "expires": payload["expires"], "server": r["server_id"]}

    # ---------------------------------------------------------------- link to a webco cloud server
    def cloud(method, path, body=None):
        base = os.environ.get("WEBCO_API_BASE", "").rstrip("/")
        token = os.environ.get("WEBCO_API_TOKEN", "")
        if not base or len(token) < 32:
            raise HTTPException(status_code=503, detail="Set WEBCO_API_BASE and WEBCO_API_TOKEN on this server first.")
        req = urllib.request.Request(base + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                     headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=15) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            raise HTTPException(status_code=502, detail="webco server said %s." % e.code)
        except (urllib.error.URLError, TimeoutError):
            raise HTTPException(status_code=502, detail="webco server is not reachable.")

    @app.get("/api/licenses/cloud/usage")
    def cloud_usage(request: Request, month: str = ""):
        staff(request)
        if month and not re.match(r"^\d{4}-\d{2}$", month):
            raise HTTPException(status_code=422, detail="Month must be YYYY-MM.")
        return cloud("GET", "/usage" + ("?month=" + month if month else ""))

    @app.post("/api/licenses/cloud/customers/{code}/status")
    def cloud_status(code: str, body: StatusIn, request: Request):
        u = staff(request, ("admin",))
        if not re.match(r"^[a-z0-9-]{2,40}$", code) or body.status not in ("active", "suspended"):
            raise HTTPException(status_code=422, detail="Bad customer code or status.")
        out = cloud("POST", "/customers/%s/status" % code, {"status": body.status, "valid_till": body.valid_till})
        audit(u["username"], "licenses.cloud.status", "%s %s %s" % (code, body.status, body.valid_till or ""))
        return out
