# Backend

The backend is a small FastAPI + SQLite service (`backend/app.py`) run by systemd
(`agile-api.service`) on `127.0.0.1:8000`, proxied by nginx under `/api/`.

## Endpoints (live now)

| Method | Path | Auth | Purpose |
|--------|------|------|---------|
| GET | `/api/health` | — | Health check → `{"status":"ok"}` |
| POST | `/api/leads` | — | Save an inquiry from the form or chat |
| GET | `/api/leads` | `X-Admin-Token` header | List inquiries (JSON, newest 500) |
| GET | `/api/leads.csv` | `X-Admin-Token` header | Export all inquiries as CSV |

`POST /api/leads` body:
```json
{"name":"...", "phone":"...", "email":"", "company":"", "service":"", "mode":"", "message":"", "source":"contact-form|chat", "page":"/contact/"}
```
- Validates name + phone; returns `201 {"ok":true,"id":N}`, or `422` (bad input), `429` (rate limited).
- Hidden `website` field is a honeypot — if filled, the request is dropped silently.
- A failed POST makes the website offer a WhatsApp fallback, so no lead is lost.

## First-time server setup

Repo already live at `/var/www/agiletechexpert`. After the backend files are in `main`:

```bash
cd /var/www/agiletechexpert
sudo git pull
sudo apt -y install python3-venv
sudo python3 -m venv backend/venv
sudo backend/venv/bin/pip install -r backend/requirements.txt
sudo mkdir -p backend/data

# create .env with a random admin token
sudo cp backend/.env.example backend/.env
TOKEN=$(openssl rand -hex 24)
sudo sed -i "s/^ATE_ADMIN_TOKEN=.*/ATE_ADMIN_TOKEN=$TOKEN/" backend/.env
echo "Your admin token: $TOKEN"     # save this to read leads later
sudo chown -R www-data:www-data backend

# systemd service
sudo cp deploy/agile-api.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now agile-api

# nginx: updated config has the /api/ proxy + full SSL
sudo cp deploy/nginx-agiletechexpert.conf /etc/nginx/sites-available/agiletechexpert.conf
sudo nginx -t && sudo systemctl reload nginx

# test
curl -s https://agiletechexpert.com/api/health
```

## Reading the leads

```bash
# JSON
curl -s https://agiletechexpert.com/api/leads -H "X-Admin-Token: <your token>"
# CSV (save to a file)
curl -s https://agiletechexpert.com/api/leads.csv -H "X-Admin-Token: <your token>" -o leads.csv
```
Or read the SQLite file directly on the server: `sudo sqlite3 /var/www/agiletechexpert/backend/data/leads.db "SELECT * FROM leads;"`

## Lead alerts (optional)

Leads are always saved and appended to `backend/data/leads.log`. To be notified instantly:

- **Telegram (easiest, free):** create a bot with `@BotFather`, copy the token; message the bot
  once, then get your numeric chat id from `@userinfobot`. Put both in `backend/.env`
  (`TG_BOT_TOKEN`, `TG_CHAT_ID`) and `sudo systemctl restart agile-api`.
- **Email:** fill the `SMTP_*` and `ATE_NOTIFY_TO` values and restart.
- **WhatsApp:** no official free server API; the website already offers a WhatsApp fallback link
  on the form when the server is unreachable. Proper WhatsApp alerts need the WhatsApp Business API.

## AI assistant (Gemini)

`POST /api/assistant` powers the chat + voice assistant.
Request `{message, lang, page}` → `{reply: "..."}`, or `{reply: null}` when no key is set
(the website then falls back to its built-in answers, so it always works).

To turn on the real AI:
1. Get a key at https://aistudio.google.com/apikey
2. Put it in `backend/.env` as `GEMINI_API_KEY=...` (optionally set `GEMINI_MODEL`, default `gemini-flash-latest`).
3. `sudo systemctl restart agile-api`. Check: `curl -s https://agiletechexpert.com/api/health` shows `"assistant": true`.

The key stays on the server (never in the browser). A short system prompt + a fact sheet built
from `content/*.json` keep it on Agile topics only, in Hindi/English/Hinglish, with no prices.
Cost is capped by a per-IP rate limit (`ATE_ASSIST_MAX`/`ATE_ASSIST_WINDOW`) and a short reply length.

## Real-time voice (Gemini Live)

`WS /api/voice?gender=female|male` streams the visitor's mic (16 kHz PCM16) to Gemini Live and plays the
reply audio (24 kHz PCM16) in the browser. This is audio-to-audio, like the FreeSWITCH bridge, so the voice
is natural and the visitor can interrupt. The Female/Male toggle on the home page picks `VOICE_FEMALE` /
`VOICE_MALE`; the voice comes from the server, so every device hears the same voice.

Barge-in: while Agile speaks, the browser sends no mic audio unless the mic level stays above the barge
threshold for ~120 ms; then playback stops and the visitor's audio goes through. Echo cannot interrupt Agile.

Cost guards (`.env`): `VOICE_MAX_SECONDS` per call, `VOICE_IDLE_SECONDS` silence cut-off,
`VOICE_MAX_CONCURRENT`, `VOICE_PER_IP_HOUR`, `VOICE_DAILY_MINUTES`. When a limit is hit (or the voice
server is down) the site falls back to the free browser voice automatically.

Usage for billing: `GET /api/voice/status` (minutes today), or
`sudo sqlite3 backend/data/leads.db "SELECT date(started_at), COUNT(*), ROUND(SUM(seconds)/60,1) AS minutes, SUM(in_tokens), SUM(out_tokens) FROM voice_sessions GROUP BY 1;"`

nginx needs the `location = /api/voice` block from `deploy/nginx-agiletechexpert.conf` (WebSocket upgrade).

## Updating the backend later

Push changes, then on the server: `sudo bash /var/www/agiletechexpert/deploy/deploy.sh`
(pulls, reinstalls deps, restarts `agile-api`, reloads nginx).

## Portals & users

Separate logins for staff and clients, with session cookies (HttpOnly, Secure, SameSite=Lax):

| Endpoint | Who |
|----------|-----|
| `POST /api/auth/employee/login` | staff → redirects to `/portal/leads/` |
| `POST /api/auth/client/login` | clients → redirects to `/portal/client/home/` |
| `POST /api/auth/logout` | clears the session |
| `GET /api/me` | `{employee}` and/or `{client}` from cookies |

Employee and client sessions are isolated: a client session can never open `/api/leads`.
The leads page uses the employee session (no token needed once signed in); the admin token still works as a fallback.

**Create users** with `manage.py` on the server (run as the service user):
```bash
cd /var/www/agiletechexpert/backend
sudo -u www-data venv/bin/python manage.py add-employee <username> <password> "Full Name" admin
sudo -u www-data venv/bin/python manage.py add-client   <username> <password> "Company"
sudo -u www-data venv/bin/python manage.py list
```
Usernames are lowercase; re-running updates the user. Passwords are stored as salted PBKDF2 hashes.

## Staff / admin portal (`/portal/admin/`)

Employees sign in at `/portal/employee/` and land on `/portal/admin/` (the old `/portal/leads/` redirects there).
Code: `backend/portal.py` (APIs) and `src/assets/js/admin.js` + `src/assets/css/admin.css` (UI).

| Tab | Right | What |
|-----|-----|------|
| Overview | everyone | only the numbers of their own sections; admins also see AI cost, clients, unpaid invoices |
| Leads | `leads.view` (+ `leads.edit`, `leads.delete`) | search, filter, status (new/contacted/qualified/won/lost), notes, CSV; delete one or selected |
| AI conversations | `conversations.view` (+ `.review`, `.delete`) | every chat and voice call word for word; off-topic flag; rate good/bad; delete one or selected |
| AI usage & cost | `usage.view` | per day: voice calls/minutes, chat requests by provider, tokens, estimated and billed rupees |
| Billing & inventory, Product licenses | `billing.access`, `licenses.access` | as before |
| Quotations & letters | `docs.access` | as before |
| Hiring, Job posts | `hiring.*`, `jobs.manage` | see HIRING.md |
| Users & rights | `users.manage` | Team, Roles & rights, Clients (details below) |
| Activity log | `activity.view` | who changed what, including deletes and role changes |

### Rights per person (`backend/access.py`)
- No fixed designation roles. When a login is made (Users & rights > Team > Add a team member) the rights of that person are
  ticked one by one, grouped as Leads, AI conversations, Accounts, Documents, Hiring, Approvals, Administration ("Copy rights from"
  fills the ticks from another person). Designation is only a label. One person can have HR and accounts rights together.
- **Admin** has every right, always. Only an admin can make someone admin or delete a login.
- Documents: quotations and proposals (`docs.quotes`) and letterhead letters (`docs.letters`) are two rights; nobody but the
  admin has them until ticked.
- **Reports to**: each person can have a reporting manager. Requests that need approval (leave and similar, coming with HRMS) go to
  that manager; people with `approvals.all` (management) can approve anyone's. `access.can_approve()` decides.
- Someone with `users.manage` can create and edit logins, but only with rights they have themselves; they cannot touch admins or
  people with rights they lack, and nobody can change their own rights.
- Upgrade: people's old access is copied into their own ticks once; quotation/letter access is removed (admin gives it again).
- Every employee will see their own attendance, leave, payslips, Form 16, tasks and tickets without any right (HRMS).
- Staff sign-in: browser-session cookie, signed out after 30 minutes without activity (`ATE_IDLE_MINUTES`, warning 1 minute
  before) and after 12 hours at most (`ATE_EMP_SESSION_HOURS`). The bell's background check does not count as activity.
- Rights are checked on the server for every request; the menu only hides what someone cannot open.

Clients sign in at `/portal/client/` and see their amount due and invoices.

Make the first admin with
`manage.py add-employee <username> <password> "Name" admin`; after that use the portal.
Changing a password or disabling an account signs that user out immediately.

"Possibly off-topic" means none of the visitor's words matched Agile's service vocabulary
(`TOPIC_WORDS` in `portal.py`); it is a hint for a human, not a verdict.

Cost estimates use `.env`: `AI_BILLING` (free|paid), `USD_INR`, `VOICE_INR_PER_MIN`, `PRICE_*`.
While `AI_BILLING=free` the portal shows "billed now ₹0". Google's billing page is the final word.

New tables (created automatically): `conversations`, `conversation_turns`, `invoices`, `audit_log`;
new columns: `clients.contact_name/phone/email/notes`, `leads.notes/updated_by`, `voice_sessions.stats`.

## Still to build

- Voice WebSocket for real-time audio (reuse the FreeSWITCH↔Gemini bridge) — the current voice uses
  browser speech-to-text/text-to-speech plus the text `/api/assistant`.
- Client dashboard content (campaigns, reports) — ships with the reseller platform on the demo server.
