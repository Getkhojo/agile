# Careers and Hiring (2026-12-23)

## Public site
- `/careers/` lists every job post that is **open** (and not past its last date). Paused, closed and filled posts disappear at once.
- `/careers/apply/?job=AG101` is the form for one post. This is the link to share on LinkedIn (Portal > Job posts > Copy link).
- Form steps: about you · education, experience and salary (₹ lakh per year) · screening (common + role questions) ·
  English test (12 questions, 5 minutes on the server's clock, scored on the server; the answer key never reaches the browser;
  over time = answers cleared and the test starts again; a reload does not reset the clock; answers are signed by the server
  and cannot be changed later) · rapid round and assignment ·
  1-minute video (record in the browser, or upload; delete and redo allowed) and CV (PDF or .docx, 5 MB) · declaration ·
  "I am not a robot".
- The draft (not the files) is kept in the browser for 3 days, so a refresh does not lose answers. Steps already reached can be
  opened again from the step bar; Back never clears anything. If the server finds a problem on submit, the form opens that step,
  marks the field and shows a pop-up. The CV is checked on the server as soon as it is chosen (pop-up if refused).
- One application per email per post in 60 days; 6 applications per hour per connection.
- Questions live in `backend/hiring_questions.py` (one set per profile: AG100 HR Executive, AG101 Digital Marketing & Freelance BD,
  AG102 IT Sales, AG103 Business Executive). A new post can reuse any set, or use the common questions only.

## Staff portal
| Section | Right needed | What it does |
|---|---|---|
| Hiring | `hiring.view` | list, filter, sort, CSV; open an application: answers, English test with right/wrong, rapid round, assignment, video, CV |
| (inside Hiring) | `hiring.manage` | status (new, shortlisted, interview, selected, on hold, rejected), 1–5 stars, notes |
| (inside Hiring) | `hiring.delete` | remove an application with its CV and video |
| Job posts | `jobs.manage` | create, edit, pause, mark filled, close, open again; copy the LinkedIn link |
| Users & rights | `users.manage` | rights ticked per person, reports-to manager (see BACKEND.md) |

Admins have every right. A post is marked **filled** automatically when the applications marked "selected" reach its openings.
Notifications (Portal > Notifications): new job posts go to every employee; new applications go to those with `hiring.view`.
## Emails to candidates (`backend/hiring_mail.py`, SMTP from `backend/.env`)
| When | Mail | Recorded in |
|---|---|---|
| Right after submit | Thank you, with the reference and "we will connect with you as soon as possible if your profile is shortlisted" | `ack_sent_at` |
| 7 days with no HR action (still "New", no rating, no notes) | Polite update: not taken further for this opening, profile kept in the talent pool | `followup_sent_at` |
| HR sets "Rejected" and keeps the email tick (OK in the prompt) | Polite regret | `regret_sent_at` |
Each mail goes once per application. HR also gets each new application at `HR_NOTIFY_TO` (or `ATE_NOTIFY_TO`).
The application drawer shows which mails went out. Settings: `CAREERS_MAIL_FROM`, `HR_REPLY_TO`, `HIRING_FOLLOWUP_DAYS`
(0 = off). The API checks for due 7-day mails every hour. Check SMTP with `venv/bin/python manage.py test-mail you@example.com`.

## Safety of uploads and the form
- CV: PDF or .docx only (old .doc is refused). PDFs with JavaScript, launch actions, attachments, forms that submit, or a password
  are refused; .docx with macros, embedded objects, ActiveX or outside templates are refused. Zip bombs are refused.
- Video: `ffprobe` must find a real video stream (MP4, MOV or WebM, 5–90 seconds); `ffmpeg` then copies only the first video and
  audio stream into a new file, dropping metadata, attachments and anything else. `deploy.sh` installs ffmpeg once.
- Files are served with `nosniff`, a sandbox CSP and no caching, CV always as a download.
- "I am not a robot": Cloudflare Turnstile when `TURNSTILE_SITE_KEY` and `TURNSTILE_SECRET` are set (free at
  dash.cloudflare.com > Turnstile, add the domain agiletechexpert.com). Without keys, a built-in check: a signed one-time challenge,
  a small proof-of-work the browser solves when the box is ticked, and at least 45 seconds on the form. Plus the hidden honeypot field
  and the rate limits.

## Files and server
- CVs and videos: `backend/data/hr/applications/<reference>/` (next to the database, never in `public/`), served only to signed-in
  employees with `hiring.view`. The type is checked from the file's bytes, not its name. Video limit 95 MB (stays under Cloudflare's 100 MB).
- `deploy/deploy.sh` runs `deploy/nginx_update.py`: adds the `/api/(careers|hr)/` upload block (100 MB) and allows the camera
  (`Permissions-Policy: camera=(self)`) in the live nginx config, with a backup and automatic undo if `nginx -t` fails.
- Unfinished applications (form saved, files never sent) are deleted after 24 hours.
