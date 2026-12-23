# HRMS in the staff portal (2026-12-23)

Code: `backend/hrms.py` (API under `/api/hrms/`), `src/assets/js/hrms.js` (screens). Rights: `backend/access.py`.

## Everyone (no right needed)
| Screen | What |
|---|---|
| My attendance | Check in / check out. Saves time, IP and browser location (if allowed) and labels it Office / Office (network) / Away from office (x km). Month view with hours, late marks and totals. |
| My leave | Balance per leave type, apply (full or half day, weekly offs and holidays are not counted), cancel. Goes to the reporting manager; notification + email both ways. |
| My pay | Published payslips (PDF on the letterhead) and Form 16. |
| My tasks | Own to-do list; tasks given by the manager. Start, comment, mark done. |
| Tickets | Raise a ticket; work on tickets assigned to you; resolving needs the fix written down. |
| Policies | Read and accept. A changed policy asks everyone to accept again. |
| My profile | Photo (upload, change, remove) and **Generate ID card**, who I report to, my team, details and documents; change own photo, mobile, address, emergency contact. |

## Managers (someone reports to them) and management (`approvals.all`)
- **My team**: everyone who reports to them (and the people under those), with photo, today's check-in, open and late
  tasks and leave waiting. Opening a person shows their photo, today, contact, leave left, month attendance, all their tasks
  (and "Give a task"), leave history and their own team.
- **Approvals**: leave requests of their team (management and admin: everyone). Nobody approves their own leave.
- **Team attendance**: who is in, late, on leave or absent on a day.
- Give tasks to their team.

## HR rights
| Right | Screen |
|---|---|
| `hr.employees` | Employees: code, work email, joining date, PAN, UAN, ESIC, bank, exit date, onboarding checklist, documents (PDF/JPG/PNG, checked). |
| `hr.attendance` | Team attendance for everyone: correct any day, import the biometric CSV (`code,date,in,out`), office location / IPs, shift time, weekly off, 2nd and 4th Saturday. |
| `hr.leave` | Leave setup: leave types (code, days a year, paid, half day, carry forward, active) add/edit/delete, holidays, everyone's balance, add/remove days with a reason, cancel any leave. |
| `hr.payroll` | Payroll: CTC per person (history kept, effective date) with live breakup, rates (basic %, HRA %, PF, ESI, professional tax), make payslips for a month from attendance and leave, edit paid days or any line, publish (notification + email), unpublish, delete drafts, Form 16 upload. |
| `hr.policies` | Write, publish, attach PDF, see who accepted. |
| `tasks.manage` | Give tasks to anyone, see all tasks. |
| `tickets.manage` | Ticket queue, assign, priority, delete. |

## Salary maths (all editable)
Monthly CTC = annual / 12. Basic = 50% of it, HRA = 40% of basic. Employer PF = 12% of basic up to the ₹15,000 wage limit,
inside CTC. If gross ≤ ₹21,000 and ESI is on, employer ESI 3.25% is also inside CTC. Special allowance = the rest.
Employee deductions: PF 12%, ESI 0.75%, professional tax (UP: none), TDS as set per person.
Paid days = days in month − loss of pay (unpaid leave + working days with no check-in and no leave, up to today);
days before joining or after exit are not paid. Earnings are prorated by paid days.

## Mail
Leave requests and decisions, task and ticket assignment, payslips and Form 16 send an email when the person has a
work email in Employees and SMTP works (`venv/bin/python manage.py test-mail you@example.com` shows the exact error).
Everything also shows in the portal's Notifications for that person only.

## ID card
**Generate ID card** on My profile (or on the person's profile for HR / admins) opens the card in the company lanyard design,
front and back, with buttons for front PNG, back PNG, a print PDF and Print. The card is drawn on the server
(`backend/idcard.py`, Pillow, Montserrat font in `backend/assets/fonts`, logo `backend/assets/logo-mark.png`), so the screen,
the downloads and the print are the same picture.
- Front: logo, the photo with its background removed (the person stands on the card, cut straight at the bottom over a
  thin cyan line; done offline with the small U^2-Net model in `backend/assets/models`, needs onnxruntime), name, designation, "Corporate ID details" with employee ID and mobile, and a QR code (name, designation,
  ID, mobile, email, website).
- Back: company branding only.
- Size 54 x 86 mm (standard PVC card, CR80). The PDF holds both sides at real size on A4 with cut marks; print at 100%.
- Who can open it: the person, HR (hr.employees), users.manage and admins.
- Name, designation, ID and mobile come from the profile; change them in Details and generate again.
- `GET /api/hrms/idcard/{employee id}/front.png | back.png | card.pdf` (add `?download=1` to download).

## Photos
Uploaded from My profile (own photo; also Remove photo), Users & rights (when the login is made or edited) or by HR. JPG, PNG or WebP up to
5 MB; the server redraws it as a 480x480 JPEG, which removes location data and anything hidden in the file.
Stored in `backend/data/hr/photos/<employee id>.jpg`, shown only to signed-in staff.

## Owner, activity log, employee IDs (2026-12-23)
- **Owner**: one admin account (env `ATE_OWNER_USERNAME`, else the first admin ever made). No other admin can change the
  owner's login, password, rights or delete it; HR can still edit the owner's HR profile like anyone's. The owner's own
  actions are not written to the activity log.
- **Activity log**: every line has the person's employee ID, IP address, browser and a device ID (a random ID saved in that
  browser). A browser cannot read a computer's MAC address, so the device ID is the closest reliable marker. Ticket creation
  and ticket close are logged without IP/device.
- **Employee IDs**: new logins get the next ID automatically from the format in Employees > Employee ID format
  (`ATE{NNNN}` by default; `{YYYY}`, `{YY}`, `{MM}`, `{NNNN}`). HR can change any ID in the profile. IDs are never reused.
- **Tasks and tickets**: edit, transfer (reason required for everyone but the owner; every transfer is kept in the history
  and counted), "not opened" until the assignee opens it, time since creation (or time taken) coloured green under 4 h,
  orange 4-8 h, brown 8-12 h, red over 12 h, plus a red flag over 12 h that only the owner can remove. Tracker tab:
  counts by status, not opened, flagged and by colour.
