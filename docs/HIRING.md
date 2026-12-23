# Careers and Hiring (2026-12-23)

## Public site
- `/careers/` lists every job post that is **open** (and not past its last date). Paused, closed and filled posts disappear at once.
- `/careers/apply/?job=AG101` is the form for one post. This is the link to share on LinkedIn (Portal > Job posts > Copy link).
- Form steps: about you · education, experience and salary (₹ lakh per year) · screening (common + role questions) ·
  English test (12 questions, timed, scored on the server; the answer key never reaches the browser) · rapid round and assignment ·
  1-minute video (record in the browser, or upload; delete and redo allowed) and CV (PDF/Word, 5 MB) · declaration.
- The draft (not the files) is kept in the browser for 3 days, so a refresh does not lose answers.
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
| Rights | admin role | tick rights per employee |

Admins have every right. A post is marked **filled** automatically when the applications marked "selected" reach its openings.
Notifications (Portal > Notifications): new job posts go to every employee; new applications go to those with `hiring.view`.
Mail: the candidate gets an acknowledgement and `HR_NOTIFY_TO` (or `ATE_NOTIFY_TO`) gets the new application, when SMTP is set.

## Files and server
- CVs and videos: `backend/data/hr/applications/<reference>/` (next to the database, never in `public/`), served only to signed-in
  employees with `hiring.view`. The type is checked from the file's bytes, not its name. Video limit 95 MB (stays under Cloudflare's 100 MB).
- `deploy/deploy.sh` runs `deploy/nginx_update.py`: adds the `/api/(careers|hr)/` upload block (100 MB) and allows the camera
  (`Permissions-Policy: camera=(self)`) in the live nginx config, with a backup and automatic undo if `nginx -t` fails.
- Unfinished applications (form saved, files never sent) are deleted after 24 hours.
